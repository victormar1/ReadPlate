/* Synthetic checks of the browser BAM reader. Run: node tests/web_bam.cjs
   BAM, BAI and CSI bytes are written here from plain records, so every expected
   result comes from those records and not from the reader. */
"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const { gzipSync } = require("node:zlib");
require("../web/bam.js");

const { open, gunzip } = globalThis.RPBam;
const EOF = Buffer.from("1f8b08040000000000ff0600424302001b0003000000000000000000", "hex");
const CONTIGS = [
  ["chrA", 1_000_000],
  ["chrB", 500_000],
  ["chrLong", 2_000_000_000],
];
const HEADER = "@HD\tVN:1.6\tSO:coordinate\n@RG\tID:one\tSM:S1\n@RG\tID:two\tSM:S2\n@RG\tID:also\tSM:S1\n";

const i32 = (...values) => {
  const out = Buffer.alloc(4 * values.length);
  values.forEach((value, i) => out.writeInt32LE(value, 4 * i));
  return out;
};
const u32 = (value) => i32(value | 0);
const voffset = ({ c, u }) => {
  const out = Buffer.alloc(8);
  out.writeBigUInt64LE((BigInt(c) << 16n) | BigInt(u));
  return out;
};

function bgzfBlock(data) {
  const gz = gzipSync(data);
  const body = gz.subarray(10);
  const head = Buffer.from([31, 139, 8, 4, 0, 0, 0, 0, 0, 255, 6, 0, 66, 67, 2, 0, 0, 0]);
  head.writeUInt16LE(head.length + body.length - 1, 16);
  return Buffer.concat([head, body]);
}

const operations = (cigar) =>
  [...cigar.matchAll(/(\d+)([MIDNSHP=X])/g)].map(([, size, op]) => [+size, "MIDNSHP=X".indexOf(op)]);
const words = (ops) => Buffer.concat(ops.map(([size, op]) => u32((size << 4) | op)));
const span = (cigar) =>
  operations(cigar).reduce((sum, [size, op]) => sum + ([0, 2, 3, 7, 8].includes(op) ? size : 0), 0);

const tag = {
  C: (name, value) => Buffer.concat([Buffer.from(name + "C"), Buffer.from([value])]),
  i: (name, value) => Buffer.concat([Buffer.from(name + "i"), i32(value)]),
  f: (name) => Buffer.concat([Buffer.from(name + "f"), Buffer.alloc(4)]),
  Z: (name, value) => Buffer.from(`${name}Z${value}\0`),
  B: (name, data) => Buffer.concat([Buffer.from(name + "BI"), i32(data.length / 4), data]),
};

function record(read) {
  const { name = "r", flag = 0, mapq = 60, tid = 0, start, cigar = "20M", tags = [], raw } = read;
  const seq = read.seq ?? "ACGT".repeat(5);
  const qual = read.qual ? Buffer.from(read.qual) : Buffer.alloc(seq.length, 255);
  const ops = raw ?? operations(cigar);
  const packed = Buffer.alloc(Math.ceil(seq.length / 2));
  [...seq].forEach((base, i) => {
    packed[i >> 1] |= "=ACMGRSVTWYHKDBN".indexOf(base) << (i & 1 ? 0 : 4);
  });
  const fixed = Buffer.alloc(32);
  fixed.writeInt32LE(tid, 0);
  fixed.writeInt32LE(start, 4);
  fixed[8] = name.length + 1;
  fixed[9] = mapq;
  fixed.writeUInt16LE(ops.length, 12);
  fixed.writeUInt16LE(flag, 14);
  fixed.writeInt32LE(seq.length, 16);
  fixed.writeInt32LE(-1, 20);
  fixed.writeInt32LE(-1, 24);
  const body = Buffer.concat([fixed, Buffer.from(name + "\0"), words(ops), packed, qual, ...tags]);
  return Buffer.concat([i32(body.length), body]);
}

function binOf(start, end, shift, depth) {
  for (let level = depth; level > 0; level--) {
    const width = 2 ** shift * 8 ** (depth - level);
    const bin = Math.floor(start / width);
    if (bin === Math.floor((end - 1) / width)) return (8 ** level - 1) / 7 + bin;
  }
  return 0;
}

/* `block` splits the data anywhere, including inside a record. `base` moves the
   alignments to a distant file offset, leaving a hole after the header. */
function build(reads, { header = HEADER, block = 300, base = 0, contigs = CONTIGS } = {}) {
  const top = Buffer.concat([
    Buffer.from("BAM\x01"),
    i32(header.length),
    Buffer.from(header),
    i32(contigs.length),
    ...contigs.flatMap(([name, size]) => [i32(name.length + 1), Buffer.from(name + "\0"), i32(size)]),
  ]);
  const cut = (data, at) => {
    const blocks = [];
    for (let i = 0; i < data.length; i += block) {
      const bytes = bgzfBlock(data.subarray(i, i + block));
      blocks.push({ at, bytes });
      at += bytes.length;
    }
    return { blocks, end: at };
  };
  const head = cut(top, 0);
  const records = reads.map((read) => read.bytes ?? record(read));
  const body = cut(Buffer.concat(records), base || head.end);
  const offsets = [0];
  for (const bytes of records) offsets.push(offsets.at(-1) + bytes.length);
  const position = (at) => {
    const found = body.blocks[Math.floor(at / block)];
    return found ? { c: found.at, u: at % block } : { c: body.end, u: 0 };
  };
  const pieces = [...head.blocks, ...body.blocks, { at: body.end, bytes: EOF }];
  const placed = reads.map((read, i) => ({
    tid: read.tid ?? 0,
    start: read.start,
    end: read.start + (((read.flag ?? 0) & 4 ? 0 : span(read.cigar ?? "20M")) || 1),
    from: position(offsets[i]),
    to: position(offsets[i + 1]),
  }));
  return { pieces, placed, contigs, bam: new Blob(pieces.map((p) => p.bytes)) };
}

function index({ placed, contigs }, { csi = false, shift = 14, depth = 5 } = {}) {
  const out = [Buffer.from(csi ? "CSI\x01" : "BAI\x01")];
  if (csi) out.push(i32(shift, depth, 0));
  out.push(i32(contigs.length));
  contigs.forEach((_, tid) => {
    const own = placed.filter((read) => read.tid === tid);
    const bins = new Map();
    const lowest = new Map(); // First alignment over each smallest window.
    for (const read of own) {
      const bin = binOf(read.start, read.end, shift, depth);
      bins.set(bin, [...(bins.get(bin) ?? []), read]);
      const last = Math.floor((read.end - 1) / 2 ** shift);
      for (let w = Math.floor(read.start / 2 ** shift); w <= last; w++) {
        if (!lowest.has(w)) lowest.set(w, read.from);
      }
    }
    const none = { c: 0, u: 0 };
    const pseudo = own.length ? 1 : 0;
    out.push(i32(bins.size + pseudo));
    for (const [bin, members] of bins) {
      let level = 0;
      while (bin >= (8 ** (level + 1) - 1) / 7) level++;
      const window = (bin - (8 ** level - 1) / 7) * 8 ** (depth - level);
      out.push(i32(bin));
      if (csi) {
        // HTSlib fills an empty window from the next one that has alignments.
        const next = [...lowest.keys()].filter((w) => w >= window).sort((a, b) => a - b)[0];
        out.push(voffset(lowest.get(next) ?? none));
      }
      out.push(i32(members.length), ...members.flatMap((r) => [voffset(r.from), voffset(r.to)]));
    }
    if (pseudo) {
      out.push(i32((8 ** (depth + 1) - 1) / 7 + 1), ...(csi ? [voffset(none)] : []), i32(2));
      out.push(Buffer.alloc(32, 255)); // Counts, which must never be read as offsets.
    }
    if (!csi) {
      const windows = Math.max(-1, ...lowest.keys()) + 1;
      out.push(i32(windows));
      for (let w = 0; w < windows; w++) out.push(voffset(lowest.get(w) ?? none));
    }
  });
  out.push(Buffer.alloc(8));
  const bytes = Buffer.concat(out);
  return new Blob(csi ? [bgzfBlock(bytes.subarray(0, 50)), bgzfBlock(bytes.subarray(50)), EOF] : [bytes]);
}

const names = (reads) => reads.map((read) => read.name);
const expected = (file, reads, tid, lo, hi) =>
  reads.filter((_, i) => {
    const read = file.placed[i];
    return read.tid === tid && read.start < hi && read.end > lo;
  });
async function loaded(reads, options, limits) {
  const file = build(reads, options);
  return open(file.bam, index(file), limits);
}
const one = async (read, options) => (await (await loaded([read], options)).fetch("chrA", 0, 1000))[0];

test("returns the documented fields", async () => {
  const read = await one({
    name: "molecule/1",
    flag: 16,
    mapq: 42,
    start: 99,
    cigar: "2S3M1I4D4M",
    seq: "ACGTN=RYKM",
    qual: [0, 1, 2, 3, 4, 5, 6, 7, 40, 93],
    tags: [tag.Z("RG", "one"), tag.C("HP", 2), tag.i("PS", 123456), tag.f("de")],
  });
  assert.deepEqual(Object.keys(read), "name flag mapq start cigar hp ps rg seq qual".split(" "));
  assert.deepEqual(
    { ...read, qual: [...read.qual] },
    {
      name: "molecule/1",
      flag: 16,
      mapq: 42,
      start: 99,
      cigar: "2S3M1I4D4M",
      hp: 2,
      ps: 123456,
      rg: "one",
      seq: "ACGTN=RYKM",
      qual: [0, 1, 2, 3, 4, 5, 6, 7, 40, 93],
    },
  );
});

test("represents absent values without inventing them", async () => {
  const bare = await one({ start: 5, seq: "" });
  assert.deepEqual([bare.hp, bare.ps, bare.rg, bare.seq, bare.qual], [null, null, "", "", null]);
  assert.equal((await one({ start: 5 })).qual, null);
  const text = await one({ start: 5, tags: [tag.Z("HP", "1"), tag.Z("PS", "77")] });
  assert.deepEqual([text.hp, text.ps], [null, "77"]);
  const odd = await one({ start: 5, tags: [tag.f("HP"), tag.Z("PS", "block")] });
  assert.deepEqual([odd.hp, odd.ps], [null, "block"]);
  assert.equal((await one({ start: 5, tags: [tag.i("HP", -3)] })).hp, -3);
});

test("counts noninteger HP warnings without treating missing tags as malformed", async () => {
  require("../web/analysis.js");
  const reads = await Promise.all([
    [], [tag.Z("HP", "1")], [tag.f("HP")], [tag.B("HP", u32(1))], [tag.i("HP", 3)], [tag.i("HP", 1)]
  ].map(tags => one({start: 5, tags})));
  const result = await globalThis.RPAnalyze(reads, {lo: 0, hi: 30});
  assert.deepEqual(result.eligible, {0: 5, 1: 1, 2: 0});
  assert.ok(result.warnings.includes("4 unrecognized HP tags were classified as unphased."));
  assert.ok(result.rows.every(row => !Object.hasOwn(row, "invalidHp")));
});

test("uses half-open overlap, with deletions and skips inside the extent", async () => {
  const reads = [
    { name: "ends-at-lo", start: 80 },
    { name: "last-base", start: 81 },
    { name: "spans-by-deletion", start: 82, cigar: "10M500D10M" },
    { name: "clip-only-reaches", start: 83, cigar: "10M10S" },
    { name: "unmapped-placed", start: 105, flag: 4, cigar: "" },
    { name: "first-base", start: 109 },
    { name: "starts-at-hi", start: 110 },
  ];
  const wanted = ["last-base", "spans-by-deletion", "unmapped-placed", "first-base"];
  const file = build(reads);
  for (const map of [index(file), index(file, { csi: true })]) {
    const bam = await open(file.bam, map);
    assert.deepEqual(names(await bam.fetch("chrA", 100, 110)), wanted);
    assert.deepEqual(await bam.fetch("chrB", 100, 110), []);
    assert.deepEqual(await bam.fetch("chrA", 900_000, 1_000_000), []);
  }
});

test("matches a scan of all records in 600 windows, for BAI and three CSI layouts", async () => {
  let state = 7;
  const random = (n) => (state = (state * 48271) % 2147483647) % n;
  const reads = Array.from({ length: 1500 }, (_, i) => {
    const gap = random(20) ? random(300) : random(400_000);
    return { name: `r${i}`, tid: random(2), start: random(499_000), cigar: `10M${gap}D10M` };
  }).sort((a, b) => a.tid - b.tid || a.start - b.start);
  const file = build(reads, { block: 3001 });
  const layouts = [{}, { csi: true }, { csi: true, shift: 10, depth: 7 }, { csi: true, shift: 16, depth: 5 }];
  const windows = Array.from({ length: 600 }, (_, i) => {
    const lo = random(498_000);
    return [random(2), lo, Math.min(500_000, lo + 1 + random(i % 3 ? 2_000 : 100_000))];
  });
  const check = async (layout, part) => {
    const bam = await open(file.bam, index(file, layout));
    for (const [tid, lo, hi] of windows.slice(150 * part, 150 * (part + 1))) {
      const got = await bam.fetch(CONTIGS[tid][0], lo, hi);
      assert.deepEqual(names(got), names(expected(file, reads, tid, lo, hi)));
    }
  };
  await Promise.all(layouts.map(check));
});

test("keeps real duplicates and returns no record twice", async () => {
  const twin = { name: "same", start: 16_380, cigar: "20M" };
  const reads = [twin, twin, { ...twin, flag: 1024 }, { ...twin, start: 16_390 }];
  const got = await (await loaded(reads)).fetch("chrA", 16_000, 17_000);
  assert.deepEqual(got.map((read) => read.flag), [0, 0, 1024, 0]);
});

test("reads a CSI contig beyond the BAI limit", async () => {
  const reads = [{ name: "far", tid: 2, start: 1_500_000_000 }];
  const file = build(reads);
  const bam = await open(file.bam, index(file, { csi: true, depth: 6 }));
  assert.deepEqual(names(await bam.fetch("chrLong", 1_500_000_000, 1_500_000_001)), ["far"]);
  const short = await open(file.bam, index(build([])));
  await assert.rejects(short.fetch("chrLong", 1_500_000_000, 1_500_000_001), /Use a CSI index/);
});

test("handles file offsets above 4 GiB and reads only what it needs", async () => {
  const reads = Array.from({ length: 4000 }, (_, i) => ({ name: `r${i}`, start: i * 200 }));
  const file = build(reads, { base: 2 ** 40 + 12_345, block: 5000 });
  const last = file.pieces.at(-1);
  let read = 0;
  const sparse = {
    size: last.at + last.bytes.length,
    slice(start, end) {
      assert.ok(end - start <= 512 * 1024);
      read += end - start;
      const out = Buffer.alloc(end - start);
      for (const { at, bytes } of file.pieces) {
        if (at < end && at + bytes.length > start) {
          const from = Math.max(at, start);
          bytes.copy(out, from - start, from - at, end - at);
        }
      }
      return new Blob([out]);
    },
  };
  // Opening reads ahead past the header, so empty blocks fill that part.
  const header = build([]);
  const top = Buffer.concat([...header.pieces.map((p) => p.bytes), ...Array(40_000).fill(EOF)]);
  const swap = {
    size: sparse.size,
    slice: (a, b) => (b <= top.length ? new Blob([top.subarray(a, b)]) : sparse.slice(a, b)),
  };
  for (const csi of [false, true]) {
    const bam = await open(swap, index(file, { csi }));
    read = 0;
    assert.deepEqual(names(await bam.fetch("chrA", 400_000, 400_400)), ["r2000", "r2001"]);
    assert.ok(read < 140_000, `${read} bytes read`);
  }
});

test("restores a CIGAR stored in the CG tag", async () => {
  const ops = Array.from({ length: 70_001 }, (_, i) => [1, i % 2 ? 2 : 0]);
  const seq = "A".repeat(35_001);
  const long = { start: 10, seq, cigar: "35001S70001N", tags: [tag.C("HP", 1), tag.B("CG", words(ops))] };
  const file = build([long], { block: 60_000 });
  const [read] = await (await open(file.bam, index(file))).fetch("chrA", 70_000, 70_001);
  assert.equal(read.cigar, "1M1D".repeat(35_000) + "1M");
  assert.deepEqual([read.hp, read.seq.length], [1, 35_001]);
});

test("rejects several samples among countable reads only", async () => {
  const pair = (extra) => [
    { name: "a", start: 10, tags: [tag.Z("RG", "one")] },
    { name: "b", start: 20, tags: [tag.Z("RG", "two")], ...extra },
  ];
  const fetch = async (reads, eligible, options) =>
    (await loaded(reads, options)).fetch("chrA", 0, 1000, eligible);
  await assert.rejects(fetch(pair()), /Multiple samples/);
  await assert.rejects(fetch(pair({ mapq: 0 })), /Multiple samples/);
  assert.equal((await fetch(pair({ mapq: 0 }), (read) => read.mapq >= 20)).length, 2);
  assert.equal((await fetch(pair({ flag: 256 }))).length, 2);
  assert.equal((await fetch(pair({ tags: [tag.Z("RG", "also")] }))).length, 2);
  assert.equal((await fetch(pair({ tags: [] }))).length, 2);
  // The other sample is outside the window.
  assert.equal((await (await loaded(pair({ start: 5000 }))).fetch("chrA", 0, 1000)).length, 1);
  const conflict = { header: "@RG\tID:one\tSM:S1\n@RG\tID:one\tSM:S2\n" };
  await assert.rejects(fetch(pair().slice(0, 1), undefined, conflict), /Multiple samples/);
});

test("stops at each limit", async () => {
  const reads = Array.from({ length: 50 }, (_, i) => ({ start: i }));
  const cases = [
    [{ reads: 49 }, /Too many reads/],
    [{ retained: 5000 }, /Too many reads/],
    [{ expanded: 1000 }, /too much data/],
    [{ compressed: 200 }, /too much data/],
    [{ record: 60 }, /invalid alignment size/],
  ];
  for (const [limits, message] of cases) {
    await assert.rejects((await loaded(reads, {}, limits)).fetch("chrA", 0, 1000), message);
  }
  assert.equal((await (await loaded(reads, {}, { reads: 50 })).fetch("chrA", 0, 1000)).length, 50);
  await assert.rejects(loaded(reads, {}, { header: 10 }), /header length/);
  await assert.rejects(loaded(reads, {}, { index: 10 }), /too large/);
  await assert.rejects(loaded(reads, {}, { typo: 10 }), /Invalid limit/);
});

test("rejects invalid requests", async () => {
  const bam = await loaded([{ start: 5 }]);
  assert.deepEqual(bam.contigs, CONTIGS.map(([name, length]) => ({ name, length })));
  await assert.rejects(bam.fetch("A", 0, 10), /Contig absent/);
  for (const [lo, hi] of [[-1, 5], [5, 5], [6, 5], [0.5, 5], ["0", 5], [0, NaN]]) {
    await assert.rejects(bam.fetch("chrA", lo, hi), /Invalid region/);
  }
  await assert.rejects(bam.fetch("chrA", 0, 1_000_001), /exceeds the contig/);
  await assert.rejects(open(null, null), /BAM file missing/);
});

test("rejects malformed files with a clear message", async () => {
  const good = build([{ start: 5 }, { start: 9 }]);
  const map = index(good);
  const bytes = Buffer.from(await good.bam.arrayBuffer());
  const indexBytes = Buffer.from(await map.arrayBuffer());
  await assert.rejects(open(new Blob([bytes.subarray(0, -1)]), map), /Truncated BAM/);
  await assert.rejects(open(new Blob(["CRAM", bytes]), map), /CRAM/);
  await assert.rejects(open(new Blob(["@HD\tVN:1.6"]), map), /Expected a BAM/);
  await assert.rejects(open(new Blob([gzipSync("text"), EOF]), map), /not BGZF/);
  await assert.rejects(open(new Blob([bgzfBlock(Buffer.from("text")), EOF]), map), /Expected a BAM/);
  await assert.rejects(open(good.bam, new Blob(["not an index"])), /Expected a BAI or CSI/);
  for (let n = 5; n < indexBytes.length; n++) {
    if (n === indexBytes.length - 8) continue; // The final count is optional.
    await assert.rejects(open(good.bam, new Blob([indexBytes.subarray(0, n)])), /Malformed BAM index/);
  }
  const other = index(build([], { contigs: CONTIGS.slice(1) }));
  await assert.rejects(open(good.bam, other), /different contigs/);

  // One damaged byte in the alignment block.
  const damaged = Buffer.from(bytes);
  damaged[good.pieces.at(-2).at + 40] ^= 255;
  const fetchDamaged = async () => (await open(new Blob([damaged]), map)).fetch("chrA", 0, 100);
  await assert.rejects(fetchDamaged(), /Corrupt or truncated gzip|BGZF/);
  // Offsets from another BAM.
  const foreign = index(build(Array.from({ length: 99 }, (_, i) => ({ start: i }))));
  await assert.rejects(open(good.bam, foreign), /made for this BAM/);

  const broken = async (read, message) => {
    const bam = await loaded([read]);
    await assert.rejects(bam.fetch("chrA", 0, 1000), message);
  };
  await broken({ start: 5, cigar: "19M" }, /lengths differ/);
  await broken({ start: 5, raw: [[20, 9]] }, /unsupported CIGAR/);
  await broken({ start: 5, tags: [Buffer.from("HPi\0")] }, /truncated tag/);
  await broken({ start: 5, tags: [Buffer.from("RGZone")] }, /unterminated/);
  await broken({ start: 5, tags: [Buffer.from("XXq\0")] }, /invalid tag type/);
  const lying = record({ start: 5 });
  lying.writeInt32LE(1 << 20, 20);
  await broken({ start: 5, bytes: lying }, /inconsistent/);
  const unsorted = await loaded([{ start: 50 }, { start: 5 }]);
  await assert.rejects(unsorted.fetch("chrA", 0, 1000), /not sorted/);
  await assert.rejects(loaded([], { header: "@RG\tSM:S1\n" }), /without ID/);
  await assert.rejects(loaded([], { contigs: [["x", 5], ["x", 5]] }), /duplicate contig/);
});

test("expands small text files within a limit", async () => {
  const text = Buffer.from("chrA\t1\t20\texon\n".repeat(500));
  const half = text.length / 2;
  const blocks = [bgzfBlock(text.subarray(0, half)), bgzfBlock(text.subarray(half)), EOF];
  for (const parts of [[gzipSync(text)], blocks]) {
    assert.deepEqual(Buffer.from(await gunzip(new Blob(parts), text.length)), text);
    await assert.rejects(gunzip(new Blob(parts), text.length - 1), /exceeds the limit/);
  }
  await assert.rejects(gunzip(new Blob([text])), /Corrupt or truncated gzip/);
  await assert.rejects(gunzip(new Blob([gzipSync(text).subarray(0, 40)])), /Corrupt or truncated gzip/);
});

test("restores a CG CIGAR when the sequence is absent", async () => {
  // Secondary alignments often omit SEQ, so the placeholder clip has length 0.
  const ops = Array.from({ length: 70_001 }, (_, i) => [1, i % 2 ? 2 : 0]);
  const long = { start: 10, flag: 256, seq: "", cigar: "0S70001N", tags: [tag.B("CG", words(ops))] };
  const file = build([long], { block: 60_000 });
  const [read] = await (await open(file.bam, index(file))).fetch("chrA", 70_000, 70_001);
  assert.equal(read.cigar, "1M1D".repeat(35_000) + "1M");
  assert.deepEqual([read.seq, read.qual], ["", null]);
});

test("ends a read name at its first NUL, as HTSlib does", async () => {
  assert.equal((await one({ name: "padded\0\0", start: 5 })).name, "padded");
});

test("never drops reads after an impossible contig number", async () => {
  for (const tid of [CONTIGS.length, 65_281, -2]) {
    const bad = record({ start: 8 });
    bad.writeInt32LE(tid, 4);
    const bam = await loaded([{ start: 5 }, { start: 8, bytes: bad }, { start: 9 }]);
    await assert.rejects(bam.fetch("chrA", 0, 1000), /invalid contig number/);
  }
});

test("refuses indexes that cannot belong to the BAM", async () => {
  const many = Array.from({ length: 400 }, (_, i) => ({ start: i * 50, name: `r${i}` }));
  const long = build(many);
  const short = build(many.slice(0, 40));
  for (const csi of [false, true]) {
    // Offsets beyond the file fail at once, even if the window would look empty.
    await assert.rejects(open(short.bam, index(long, { csi })), /outside the BAM data/);
    // Same first records, but a chunk now ends inside one of them.
    const last = short.placed.at(-1);
    const cut = { ...short, placed: [...short.placed.slice(0, -1), { ...last, to: { ...last.from, u: last.from.u + 9 } }] };
    const bam = await open(long.bam, index(cut, { csi }));
    await assert.rejects(bam.fetch("chrA", 0, 10_000), /made for this BAM/);
    // The same when the record fills its block, as HTSlib often arranges.
    const whole = build(many, { block: record(many[0]).length * 2 });
    const [first, second] = whole.placed;
    // Inside the second record, then inside the compressed bytes of its block.
    for (const to of [{ c: first.from.c, u: second.from.u + 9 }, { c: first.from.c + 9, u: 0 }]) {
      const inner = { ...whole, placed: [{ ...first, to }] };
      const aligned = await open(whole.bam, index(inner, { csi }));
      await assert.rejects(aligned.fetch("chrA", 0, 10_000), /made for this BAM/);
    }
  }
  // Some writers give a chunk end as the end of its block, not the next start.
  const reads = Array.from({ length: 6 }, (_, i) => ({ start: 10 + i, name: `r${i}` }));
  const size = record(reads[0]).length;
  const file = build(reads, { block: size });
  for (const read of file.placed) read.to = { c: read.from.c, u: size };
  assert.equal((await (await open(file.bam, index(file))).fetch("chrA", 0, 1000)).length, 6);
  // A chunk can also end at an empty block, as in concatenated files.
  const header = build([]).pieces.slice(0, -1).map((p) => p.bytes);
  const block = bgzfBlock(record(reads[0]));
  const from = Buffer.concat(header).length;
  const placed = [0, 1].map((i) => {
    const c = from + i * (block.length + EOF.length);
    return { tid: 0, start: 10, end: 30, from: { c, u: 0 }, to: { c: c + block.length, u: 0 } };
  });
  const joined = new Blob([...header, block, EOF, block, EOF]);
  const both = await open(joined, index({ placed, contigs: CONTIGS }));
  assert.equal((await both.fetch("chrA", 0, 1000)).length, 2);
});

test("reads any valid BGZF layout and refuses a file cut between blocks", async () => {
  const text = Buffer.from("chrA\t1\t20\texon\n".repeat(4000));
  const plain = bgzfBlock(text);
  // Another extra subfield comes before the BGZF one.
  const extra = Buffer.concat([plain.subarray(0, 12), Buffer.from("XY\x03\0abc"), plain.subarray(12)]);
  extra.writeUInt16LE(6 + 7, 10);
  extra.writeUInt16LE(extra.length - 1, 23);
  const full = bgzfBlock(Buffer.alloc(65_536, 65));
  const out = Buffer.from(await gunzip(new Blob([EOF, extra, EOF, EOF, full, EOF]), 1e6));
  assert.deepEqual(out, Buffer.concat([text, Buffer.alloc(65_536, 65)]));
  await assert.rejects(gunzip(new Blob([plain, full]), 1e6), /end-of-file marker is missing/);
});

test("serves overlapping fetches independently", async () => {
  const reads = Array.from({ length: 900 }, (_, i) => ({ name: `r${i}`, start: i * 40 }));
  const file = build(reads, { block: 777 });
  const bam = await open(file.bam, index(file));
  const windows = Array.from({ length: 40 }, (_, i) => [i * 800, i * 800 + 5000]);
  const got = await Promise.all(windows.map(([lo, hi]) => bam.fetch("chrA", lo, hi)));
  got.forEach((part, i) => assert.deepEqual(names(part), names(expected(file, reads, 0, ...windows[i]))));
});
