/* Indexed BAM access for a browser worker. Offline and read-only.
 *
 * RPBam.open(bam, index, limits?)               -> {contigs, fetch}
 * instance.fetch(contig, lo, hi, eligible?)     -> raw reads overlapping [lo, hi)
 * RPBam.gunzip(blob, limit)                     -> Uint8Array
 *
 * Coordinates are 0-based half-open. Only the header, the index and the BGZF
 * blocks that the index names for a window are read, through Blob.slice.
 */
(() => {
  "use strict";

  const MIB = 1024 ** 2;
  const BLOCK = 65536; // Largest BGZF block, compressed or expanded.
  const WINDOW = 512 * 1024;
  const BATCH = 64;
  const LIMITS = Object.freeze({
    header: 64 * MIB, // Expanded header text and dictionary.
    index: 256 * MIB, // Index, as a file and once expanded.
    compressed: 256 * MIB, // Read by one fetch.
    expanded: 1024 * MIB, // Decompressed by one fetch, block by block.
    retained: 256 * MIB, // Kept in the reads that one fetch returns.
    record: 64 * MIB, // One alignment.
    reads: 100_000, // Returned by one fetch.
  });
  // The EOF marker is a fixed empty block. HTSlib uses it to detect truncation.
  const EOF_MARKER = [
    31, 139, 8, 4, 0, 0, 0, 0, 0, 255, 6, 0, 66, 67, 2, 0, 27, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  ];
  const BASES = "=ACMGRSVTWYHKDBN";
  const PAIRS = new Uint16Array(256);
  for (let i = 0; i < 256; i++) {
    PAIRS[i] = (BASES.charCodeAt(i >> 4) << 8) | BASES.charCodeAt(i & 15);
  }
  const OPS = "MIDNSHP=X";
  const ON_QUERY = [1, 1, 0, 0, 1, 0, 0, 1, 1];
  const ON_REFERENCE = [1, 0, 1, 1, 0, 0, 0, 1, 1];
  const TAG_SIZES = { A: 1, c: 1, C: 1, s: 2, S: 2, i: 4, I: 4, f: 4 };
  const UTF8 = new TextDecoder("utf-8");

  const fail = (message) => {
    throw new Error(message);
  };
  const malformed = (detail) => fail(`Malformed BAM: ${detail}.`);
  const badIndex = (detail) => fail(`Malformed BAM index: ${detail}.`);
  const FOREIGN = "The index points outside the BAM data. Use the index made for this BAM.";
  const viewOf = (bytes) => new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const startsWith = (bytes, text) =>
    bytes.length >= text.length && [...text].every((c, i) => bytes[i] === c.charCodeAt(0));

  function requireBlob(value, label) {
    if (!value || typeof value.slice !== "function" || !Number.isSafeInteger(value.size)) {
      fail(`${label} file missing. Select a local file.`);
    }
  }

  async function readBytes(file, start, end) {
    let buffer;
    try {
      buffer = await file.slice(start, end).arrayBuffer();
    } catch {
      fail("A source file is no longer accessible. Select it again.");
    }
    if (buffer.byteLength !== end - start) fail("A source file changed while it was being read.");
    return new Uint8Array(buffer);
  }

  async function endsWithMarker(file) {
    const tail = await readBytes(file, Math.max(0, file.size - EOF_MARKER.length), file.size);
    return tail.length === EOF_MARKER.length && tail.every((byte, i) => byte === EOF_MARKER[i]);
  }

  /* Decompress one gzip member and stop as soon as it exceeds its limit. */
  async function collect(stream, limit, tooLarge) {
    const reader = stream.getReader();
    const parts = [];
    let size = 0;
    for (;;) {
      let step;
      try {
        step = await reader.read();
      } catch {
        fail("Corrupt or truncated gzip data.");
      }
      if (step.done) break;
      size += step.value.length;
      if (size > limit) {
        reader.cancel().catch(() => {});
        fail(tooLarge);
      }
      parts.push(step.value);
    }
    if (parts.length === 1) return parts[0];
    const out = new Uint8Array(size);
    let at = 0;
    for (const part of parts) {
      out.set(part, at);
      at += part.length;
    }
    return out;
  }

  async function inflateBlock(bytes, expected) {
    const gzip = new DecompressionStream("gzip");
    const writer = gzip.writable.getWriter();
    // A corrupt block also rejects these promises. The reader reports it once.
    writer.write(bytes).catch(() => {});
    writer.close().catch(() => {});
    const data = await collect(gzip.readable, expected, "A BGZF block exceeds its declared size.");
    if (data.length !== expected) fail("A BGZF block does not match its declared size.");
    return data;
  }

  /* Compressed size of the BGZF block at `at`: 0 if cut short, -1 if not BGZF. */
  function blockSize(bytes, at) {
    if (bytes.length - at < 18) return 0;
    if (bytes[at] !== 31 || bytes[at + 1] !== 139 || bytes[at + 2] !== 8 || !(bytes[at + 3] & 4)) {
      return -1;
    }
    const end = at + 12 + bytes[at + 10] + 256 * bytes[at + 11];
    if (end > bytes.length) return 0;
    for (let p = at + 12; p + 4 <= end; ) {
      const size = bytes[p + 2] + 256 * bytes[p + 3];
      if (bytes[p] === 66 && bytes[p + 1] === 67 && size === 2 && p + 6 <= end) {
        const total = bytes[p + 4] + 256 * bytes[p + 5] + 1;
        return total >= end - at + 10 ? total : -1;
      }
      p += 4 + size;
    }
    return -1;
  }

  /* Sequential BGZF reader. A position is {c, u}: the file offset of a block
     and an offset in its expanded data. Keeping the two halves apart stays
     exact at any file size, unlike a 64-bit virtual offset in one Number. */
  class Bgzf {
    constructor(file, limits, what) {
      Object.assign(this, { file, what, blocks: [], passed: [], offset: 0, next: 0, available: 0 });
      this.compressed = limits.compressed;
      this.expanded = limits.expanded;
      this.stop = Infinity;
    }

    async seek({ c, u }) {
      Object.assign(this, { blocks: [], offset: 0, next: c, available: 0 });
      if (!u) return;
      if (!(await this.load()) || u > this.blocks[0].data.length) {
        fail(FOREIGN);
      }
      this.offset = u;
      this.available -= u;
    }

    /* The start of the next block replaces the end of the current one. */
    tell() {
      while (this.blocks.length && this.offset === this.blocks[0].data.length) {
        if (this.offset) this.passed = [];
        this.passed.push({ c: this.blocks[0].at, u: this.offset });
        this.blocks.shift();
        this.offset = 0;
      }
      return this.blocks.length ? { c: this.blocks[0].at, u: this.offset } : { c: this.next, u: 0 };
    }

    /* True if the data just read went past `to`. The end of a block, the empty
       blocks after it and the start of the next one are the same place. */
    overshoots(to) {
      const now = this.tell();
      if (!before(to, now)) return false;
      return now.u > 0 || !this.passed.some((at) => at.c === to.c && at.u === to.u);
    }

    /* Read ahead up to `stop`, and at least one block. False at end of file. */
    async load() {
      const start = this.next;
      if (start >= this.file.size) return false;
      const wanted = Math.min(start + WINDOW, Math.max(this.stop, start + BLOCK));
      const bytes = await readBytes(this.file, start, Math.min(this.file.size, wanted));
      const view = viewOf(bytes);
      const jobs = [];
      let p = 0;
      while (p < bytes.length && jobs.length < BATCH) {
        if (jobs.length && start + p >= this.stop) break;
        const size = blockSize(bytes, p);
        if (size < 0) fail(`${this.what}: invalid BGZF block. The file is corrupt or not BGZF.`);
        if (!size || p + size > bytes.length) {
          if (jobs.length) break;
          fail(`${this.what}: truncated BGZF block.`);
        }
        const expected = view.getUint32(p + size - 4, true);
        if (expected > BLOCK) fail(`${this.what}: invalid BGZF block size.`);
        this.compressed -= size;
        this.expanded -= expected;
        if (this.compressed < 0 || this.expanded < 0) {
          fail(`${this.what}: too much data to read safely. Narrow the window or reduce the depth.`);
        }
        jobs.push({ at: start + p, bytes: bytes.subarray(p, p + size), expected });
        p += size;
      }
      const data = await Promise.all(jobs.map((job) => inflateBlock(job.bytes, job.expected)));
      data.forEach((part, i) => {
        this.blocks.push({ at: jobs[i].at, data: part });
        this.available += part.length;
      });
      this.next = start + p;
      return true;
    }

    async fill(size) {
      while (this.available < size) {
        if (!(await this.load())) fail(`${this.what}: unexpected end of file.`);
      }
    }

    /* Call fill first. The result can share memory with a block. */
    take(size) {
      this.tell();
      this.available -= size;
      const first = this.blocks[0];
      if (!size || first.data.length - this.offset >= size) {
        const part = size ? first.data.subarray(this.offset, this.offset + size) : new Uint8Array(0);
        this.offset += size;
        return part;
      }
      const out = new Uint8Array(size);
      for (let at = 0; at < size; ) {
        this.tell();
        const part = this.blocks[0].data.subarray(this.offset, this.offset + size - at);
        out.set(part, at);
        at += part.length;
        this.offset += part.length;
      }
      return out;
    }

    async read(size) {
      if (this.available < size) await this.fill(size);
      return this.take(size);
    }
  }

  async function gunzip(blob, limit = 64 * MIB) {
    requireBlob(blob, "Gzip");
    if (!Number.isSafeInteger(limit) || limit < 0) fail("Invalid size limit.");
    const tooLarge = `The expanded file exceeds the limit of ${limit} bytes.`;
    // Browsers accept a single gzip member, so BGZF is expanded block by block.
    if (blockSize(await readBytes(blob, 0, Math.min(blob.size, BLOCK)), 0) <= 0) {
      return collect(blob.stream().pipeThrough(new DecompressionStream("gzip")), limit, tooLarge);
    }
    // A file cut between two blocks is still valid gzip, but it has lost data.
    if (!(await endsWithMarker(blob))) {
      fail("Truncated BGZF file: the end-of-file marker is missing.");
    }
    const source = new Bgzf(blob, { compressed: Infinity, expanded: Infinity }, "Gzip");
    const parts = [];
    let size = 0;
    while (await source.load()) {
      size += source.available;
      if (size > limit) fail(tooLarge);
      if (source.available) parts.push(source.take(source.available));
    }
    const out = new Uint8Array(size);
    let at = 0;
    for (const part of parts) {
      out.set(part, at);
      at += part.length;
    }
    return out;
  }

  /* BAI or CSI. Records where each contig starts, then reads one on demand. */
  class Index {
    constructor(bytes, contigs, fileSize) {
      this.view = viewOf(bytes);
      this.csi = startsWith(bytes, "CSI\x01");
      if (!this.csi && !startsWith(bytes, "BAI\x01")) fail("Expected a BAI or CSI index.");
      this.shift = 14;
      this.depth = 5;
      let p = 4;
      if (this.csi) {
        this.need(p, 12);
        this.shift = this.view.getInt32(4, true);
        this.depth = this.view.getInt32(8, true);
        const aux = this.view.getInt32(12, true);
        // Bin numbers are 32-bit, which leaves at most 10 levels below the root.
        if (this.shift < 1 || this.shift > 40 || this.depth < 0 || this.depth > 10 || aux < 0) {
          badIndex("invalid CSI header");
        }
        p = 16 + aux;
      }
      this.span = 2 ** this.shift * 8 ** this.depth;
      this.first = Array.from({ length: this.depth + 2 }, (_, level) => (8 ** level - 1) / 7);
      this.need(p, 4);
      if (this.view.getInt32(p, true) !== contigs) {
        fail("The index and the BAM list different contigs. Use the index made for this BAM.");
      }
      p += 4;
      this.starts = [];
      for (let i = 0; i < contigs; i++) {
        this.starts.push(p);
        // An offset past the end of the BAM proves that the index is not its own.
        const inside = (at) => this.offset(at).c <= fileSize || fail(FOREIGN);
        p = this.walk(p, (bin, at, chunks) => {
          if (bin >= this.first[this.depth + 1]) return; // Metadata, not alignments.
          if (this.csi) inside(at - 12);
          for (let end = at + 16 * chunks; at < end; at += 8) inside(at);
        });
        if (!this.csi) {
          const end = p + 8 * this.count(p) + 4;
          this.need(end, 0);
          for (p += 4; p < end; p += 8) inside(p);
        }
      }
      // An optional count of unplaced reads ends the file.
      if (bytes.length !== p && bytes.length !== p + 8) badIndex("unexpected length");
    }

    need(p, size) {
      if (p + size > this.view.byteLength) badIndex("truncated data");
    }

    count(p) {
      this.need(p, 4);
      const n = this.view.getInt32(p, true);
      if (n < 0) badIndex("negative count");
      return n;
    }

    offset(p) {
      const low = this.view.getUint32(p, true);
      return { c: this.view.getUint32(p + 4, true) * 65536 + (low >>> 16), u: low & 65535 };
    }

    /* Visit (bin, position of its first chunk, chunks). Return the end. */
    walk(p, visit) {
      const bins = this.count(p);
      const head = this.csi ? 16 : 8;
      p += 4;
      for (let i = 0; i < bins; i++) {
        this.need(p, head);
        const chunks = this.count(p + head - 4);
        this.need(p + head, 16 * chunks);
        visit(this.view.getUint32(p, true), p + head, chunks);
        p += head + 16 * chunks;
      }
      return p;
    }

    /* Merged chunks that can hold overlaps with [lo, hi), in file order. */
    chunks(contig, lo, hi) {
      if (hi > this.span) {
        fail(`This index stops at ${this.span} bp. Use a CSI index for longer contigs.`);
      }
      const found = [];
      const lowest = new Map();
      const pseudo = this.first[this.depth + 1] + 1; // Metadata, not alignments.
      const end = this.walk(this.starts[contig], (bin, p, chunks) => {
        if (bin === pseudo) return;
        if (bin >= pseudo - 1) badIndex("invalid bin number");
        if (this.csi) lowest.set(bin, this.offset(p - 12));
        let level = 0;
        while (bin >= this.first[level + 1]) level++;
        const width = 2 ** this.shift * 8 ** (this.depth - level);
        const start = (bin - this.first[level]) * width;
        if (start >= hi || start + width <= lo) return;
        for (let i = 0; i < chunks; i++) {
          const chunk = { from: this.offset(p + 16 * i), to: this.offset(p + 16 * i + 8) };
          if (before(chunk.to, chunk.from)) badIndex("invalid chunk");
          found.push(chunk);
        }
      });
      const floor = this.csi ? this.csiFloor(lowest, lo) : this.baiFloor(end, lo);
      const merged = [];
      for (const chunk of found
        .filter((item) => before(floor, item.to))
        .sort((a, b) => a.from.c - b.from.c || a.from.u - b.from.u)) {
        const last = merged[merged.length - 1];
        // Chunks that share a block are read together, then filtered.
        if (last && chunk.from.c <= last.to.c) {
          if (before(last.to, chunk.to)) last.to = chunk.to;
        } else {
          merged.push(chunk);
        }
      }
      return merged;
    }

    /* No overlap starts before this offset. An unset (0) entry gives no bound. */
    baiFloor(p, lo) {
      const windows = this.count(p);
      for (let i = Math.min(Math.floor(lo / 16384), windows - 1); i >= 0; i--) {
        const offset = this.offset(p + 4 + 8 * i);
        if (offset.c || offset.u) return offset;
      }
      return { c: 0, u: 0 };
    }

    /* Same search as HTSlib: the nearest indexed bin at or before the start. */
    csiFloor(lowest, lo) {
      let bin = this.first[this.depth] + Math.floor(lo / 2 ** this.shift);
      while (bin && !lowest.has(bin)) {
        const parent = Math.floor((bin - 1) / 8);
        bin = bin > 8 * parent + 1 ? bin - 1 : parent;
      }
      return lowest.get(bin) || { c: 0, u: 0 };
    }
  }

  const before = (a, b) => a.c < b.c || (a.c === b.c && a.u < b.u);

  async function readIndex(file, limit, contigs, fileSize) {
    if (file.size > limit) fail("The BAM index is too large to open safely.");
    const magic = await readBytes(file, 0, Math.min(2, file.size));
    const packed = magic[0] === 31 && magic[1] === 139;
    const bytes = packed ? await gunzip(file, limit) : await readBytes(file, 0, file.size);
    return new Index(bytes, contigs, fileSize);
  }

  async function readHeader(file, limit) {
    const source = new Bgzf(file, { compressed: limit + MIB, expanded: limit + MIB }, "BAM header");
    const int = async () => viewOf(await source.read(4)).getInt32(0, true);
    if (!startsWith(await source.read(4), "BAM\x01")) fail("Expected a BAM file.");
    const size = await int();
    if (size < 0 || size > limit) malformed("invalid header length");
    const text = UTF8.decode(await source.read(size)).replace(/\0+$/, "");
    const total = await int();
    if (total < 0) malformed("invalid contig count");
    const contigs = [];
    const ids = new Map();
    for (let i = 0; i < total; i++) {
      const bytes = await int();
      if (bytes < 2 || bytes > BLOCK) malformed("invalid contig name");
      const raw = await source.read(bytes);
      if (raw.indexOf(0) !== bytes - 1) malformed("invalid contig name");
      const name = UTF8.decode(raw.subarray(0, -1));
      const length = await int();
      if (length < 0) malformed("invalid contig length");
      if (ids.has(name)) malformed("duplicate contig name");
      ids.set(name, i);
      contigs.push({ name, length });
    }
    return { contigs, ids, samples: readGroups(text) };
  }

  /* A repeated read-group ID keeps every sample it names, so that a conflict
     cannot make a mixed window look like a single sample. */
  function readGroups(text) {
    const groups = new Map();
    for (const line of text.split(/\r?\n/)) {
      if (!line.startsWith("@RG\t")) continue;
      const fields = line.split("\t");
      const value = (key) => fields.find((field) => field.startsWith(key))?.slice(3) || "";
      const id = value("ID:");
      if (!id) malformed("read group without ID");
      if (!groups.has(id)) groups.set(id, new Set());
      if (value("SM:")) groups.get(id).add(value("SM:"));
    }
    return groups;
  }

  /* First occurrence of each wanted tag, as {type, at}. Checks every boundary. */
  function findTags(bytes, view, start, wanted) {
    const found = {};
    const end = bytes.length;
    for (let p = start; p < end; ) {
      if (p + 3 > end) malformed("truncated tag");
      const name = String.fromCharCode(bytes[p], bytes[p + 1]);
      const type = String.fromCharCode(bytes[p + 2]);
      const at = p + 3;
      if (type === "Z" || type === "H") {
        const stop = bytes.indexOf(0, at);
        if (stop < 0) malformed("unterminated text tag");
        p = stop + 1;
      } else if (type === "B") {
        if (at + 5 > end) malformed("truncated tag");
        const size = TAG_SIZES[String.fromCharCode(bytes[at])];
        if (!size || bytes[at] === 65) malformed("invalid array tag");
        p = at + 5 + size * view.getUint32(at + 1, true);
      } else {
        if (!TAG_SIZES[type]) malformed("invalid tag type");
        p = at + TAG_SIZES[type];
      }
      if (p > end) malformed("truncated tag");
      if (wanted.includes(name) && !found[name]) found[name] = { type, at, end: p };
    }
    return found;
  }

  function tagValue(bytes, view, tag) {
    if (!tag) return null;
    const { type, at, end } = tag;
    if (type === "Z" || type === "H") return UTF8.decode(bytes.subarray(at, end - 1));
    if (type === "A") return String.fromCharCode(bytes[at]);
    if (type === "c") return view.getInt8(at);
    if (type === "C") return view.getUint8(at);
    if (type === "s") return view.getInt16(at, true);
    if (type === "S") return view.getUint16(at, true);
    if (type === "i") return view.getInt32(at, true);
    if (type === "I") return view.getUint32(at, true);
    return null; // Floats and arrays never identify a haplotype or a group.
  }

  /* HP must be an integer tag, as in the engine. Text HP counts as unassigned. */
  const integer = (value) => (Number.isInteger(value) ? value : null);

  function phaseSet(value) {
    // Keep distinct PS encodings separate until the worker assigns local aliases.
    if (typeof value === "string" && value !== "" && value !== ".") return value;
    return Number.isSafeInteger(value) ? value : null;
  }

  /* Layout and extent only. The text fields are decoded for overlaps alone. */
  function layout(bytes) {
    const view = viewOf(bytes);
    const flag = view.getUint16(14, true);
    const length = view.getInt32(16, true);
    const cigarAt = 32 + bytes[8];
    let ops = view.getUint16(12, true);
    const seqAt = cigarAt + 4 * ops;
    const qualAt = seqAt + Math.ceil(length / 2);
    const tagsAt = qualAt + length;
    if (length < 0 || !bytes[8] || tagsAt > bytes.length || bytes[cigarAt - 1]) {
      malformed("inconsistent alignment record");
    }
    const read = { bytes, view, flag, length, seqAt, qualAt, tagsAt, cigarAt, ops };
    // More than 65,535 operations are stored in CG behind a clip placeholder.
    // The clip has length 0 when the sequence is absent.
    if (ops && view.getUint32(cigarAt, true) === ((length << 4) | 4) >>> 0) {
      const { CG } = findTags(bytes, view, tagsAt, ["CG"]);
      if (CG && CG.type === "B" && "iI".includes(String.fromCharCode(bytes[CG.at]))) {
        const real = view.getUint32(CG.at + 1, true);
        if (real >= ops) Object.assign(read, { cigarAt: CG.at + 5, ops: (ops = real) });
      }
    }
    let query = 0;
    let span = 0;
    for (let i = 0; i < ops; i++) {
      const word = view.getUint32(read.cigarAt + 4 * i, true);
      const op = word & 15;
      if (op > 8) malformed("unsupported CIGAR operation");
      if (ON_QUERY[op]) query += word >>> 4;
      if (ON_REFERENCE[op]) span += word >>> 4;
    }
    if (ops && length && !(flag & 4) && query !== length) {
      malformed("CIGAR and sequence lengths differ");
    }
    read.start = view.getInt32(4, true);
    // As in HTSlib, a placed read without an aligned base covers one position.
    read.end = read.start + ((flag & 4 ? 0 : span) || 1);
    return read;
  }

  function decode({ bytes, view, flag, length, seqAt, qualAt, tagsAt, cigarAt, ops, start }) {
    const cigar = new Array(ops);
    for (let i = 0; i < ops; i++) {
      const word = view.getUint32(cigarAt + 4 * i, true);
      cigar[i] = (word >>> 4) + OPS[word & 15];
    }
    const text = new Uint8Array(length + (length & 1));
    for (let i = 0; i < text.length; i += 2) {
      const pair = PAIRS[bytes[seqAt + i / 2]];
      text[i] = pair >> 8;
      text[i + 1] = pair & 255;
    }
    const tags = findTags(bytes, view, tagsAt, ["HP", "PS", "RG"]);
    const value = (name) => tagValue(bytes, view, tags[name]);
    const hp = integer(value("HP"));
    return {
      name: UTF8.decode(bytes.subarray(32, bytes.indexOf(0, 32))), // Can be padded with NUL.
      flag,
      mapq: bytes[9],
      start,
      cigar: cigar.join(""),
      hp,
      // Preserve presence for the warning count without passing an arbitrary tag value on.
      ...(tags.HP && hp === null ? { invalidHp: true } : {}),
      ps: phaseSet(value("PS")),
      rg: String(value("RG") ?? ""),
      seq: UTF8.decode(text.subarray(0, length)),
      // A copy, so that the whole record can be released.
      qual: length && bytes[qualAt] !== 255 ? bytes.slice(qualAt, qualAt + length) : null,
    };
  }

  /* Records that some ReadPlate settings could count, whatever the filters. */
  const countable = (read) => !(read.flag & (4 | 256)) && read.cigar !== "";

  async function open(bam, index, limits = {}) {
    requireBlob(bam, "BAM");
    requireBlob(index, "BAM index");
    for (const [name, value] of Object.entries(limits)) {
      if (!(name in LIMITS) || !Number.isSafeInteger(value) || value < 1) {
        fail(`Invalid limit: ${name}.`);
      }
    }
    limits = { ...LIMITS, ...limits };
    const magic = await readBytes(bam, 0, Math.min(4, bam.size));
    if (startsWith(magic, "CRAM")) fail("This is a CRAM. Select it with its .cram extension and matching CRAI, FASTA and FAI.");
    if (magic[0] !== 31 || magic[1] !== 139) fail("Expected a BAM file.");
    if (!(await endsWithMarker(bam))) fail("Truncated BAM: the end-of-file marker is missing.");
    const { contigs, ids, samples } = await readHeader(bam, limits.header);
    const map = await readIndex(index, limits.index, contigs.length, bam.size);

    async function fetch(contig, lo, hi, eligible = countable) {
      if (!ids.has(contig)) {
        fail("Contig absent from BAM. Use the exact name, including any chr prefix.");
      }
      if (![lo, hi].every(Number.isSafeInteger) || lo < 0 || hi <= lo) {
        fail("Invalid region. Use 0-based half-open coordinates.");
      }
      const id = ids.get(contig);
      if (hi > contigs[id].length) fail("The requested end exceeds the contig length.");
      const source = new Bgzf(bam, limits, "BAM");
      const reads = [];
      const names = new Set();
      let retained = 0;
      let previous = -1;
      let started = false;
      for (const { from, to } of map.chunks(id, lo, hi)) {
        source.stop = to.u ? to.c + BLOCK : to.c;
        // Never go back, so no record is returned twice even by a bad index.
        if (!started || before(source.tell(), from)) await source.seek(from);
        while (before(source.tell(), to)) {
          const size = viewOf(await source.read(4)).getInt32(0, true);
          if (size < 33 || size > limits.record) malformed("invalid alignment size");
          const bytes = await source.read(size);
          const reference = viewOf(bytes).getInt32(0, true);
          const start = viewOf(bytes).getInt32(4, true);
          if (reference < -1 || reference >= contigs.length) malformed("invalid contig number");
          // A chunk always ends between two records.
          if (source.overshoots(to)) {
            fail("The index does not match the alignments. Use the index made for this BAM.");
          }
          if (started && (reference > id || reference === -1)) return reads;
          if (reference !== id || start < previous) {
            fail("The BAM is not sorted by coordinate or the index belongs to another BAM.");
          }
          started = true;
          previous = start;
          if (start >= hi) return reads;
          const found = layout(bytes);
          if (found.end <= lo) continue;
          retained += 2 * found.length + 4 * found.ops + 256;
          if (reads.length >= limits.reads || retained > limits.retained) {
            fail("Too many reads in this window. Narrow the window or reduce the depth.");
          }
          const read = decode(found);
          if (samples.get(read.rg)?.size && eligible(read)) {
            for (const name of samples.get(read.rg)) names.add(name);
            if (names.size > 1) {
              fail("Multiple samples (SM) in this window. Split the BAM by sample.");
            }
          }
          reads.push(read);
        }
      }
      return reads;
    }

    return { contigs, fetch };
  }

  globalThis.RPBam = Object.freeze({ open, gunzip });
})();
