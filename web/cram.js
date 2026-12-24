// Bundled separately so that opening BAM files never initializes the CRAM codecs.
import CramFile from "@gmod/cram";

const MiB = 1024 * 1024;
const endMarkers = {
    2: "0b000000ffffffff0fe0454f460000000001000001000606010001000100",
    3: "0f000000ffffffff0fe0454f4600000000010005bdd94f0001000606010001000100ee63014b",
};
class InputError extends Error {}
function requireInput(ok, message) {
    if (!ok) throw new InputError(message);
}
const wrongIndex = "The CRAI does not match the CRAM. Select the index built for this exact file.";
const badIndex = "Invalid CRAI. Choose a complete CRAM index in plain or gzip format.";
const smaller = "CRAM window exceeds the browser limit. Narrow the window or use local conversion.";
const wrongRef = "CRAM reference mismatch. Select the original FASTA and its matching FAI.";

// ReadPlate supplies a real File over HTTPS and a range proxy for file://.
// The decoder can only request bounded ranges of that handle.
function handle(file) {
    let remaining = 256 * MiB;
    return {
        async read(length, position) {
            requireInput(
                Number.isSafeInteger(length) &&
                    length >= 0 &&
                    Number.isSafeInteger(position) &&
                    position >= 0 &&
                    position < file.size,
                wrongIndex,
            );
            remaining -= length;
            requireInput(remaining >= 0 && length <= 64 * MiB, smaller);
            const end = Math.min(file.size, position + length);
            const bytes = new Uint8Array(await file.slice(position, end).arrayBuffer());
            requireInput(
                bytes.length === end - position,
                "Could not read the selected CRAM. Reopen the files.",
            );
            return bytes;
        },
    };
}

async function endCheck(file) {
    const magic = new Uint8Array(await file.slice(0, 6).arrayBuffer());
    requireInput(
        magic.length === 6 && String.fromCharCode(...magic.subarray(0, 4)) === "CRAM",
        "Expected a CRAM file.",
    );
    const version = magic[4] + "." + magic[5];
    requireInput(["2.1", "3.0", "3.1"].includes(version), "Use CRAM 2.1, 3.0 or 3.1.");
    const marker = endMarkers[magic[4]];
    const offset = file.size - marker.length / 2;
    const tail = offset >= 26 ? new Uint8Array(await file.slice(offset, file.size).arrayBuffer()) : [];
    requireInput(
        Array.from(tail, (b) => b.toString(16).padStart(2, "0")).join("") === marker,
        "Truncated CRAM or missing end marker. Check the original file.",
    );
    return offset;
}

// Parse only six-column CRAI. Retain the requested slices, in physical order,
// without building a genome-wide object tree or truncating offsets to 32 bits.
async function select(index, end, contigs, id, lo, hi) {
    requireInput(index.size > 0 && index.size <= 32 * MiB, "Choose a nonempty CRAI up to 32 MiB.");
    const entries = [];
    let text;
    try {
        const magic = new Uint8Array(await index.slice(0, 2).arrayBuffer());
        const bytes =
            magic[0] === 31 && magic[1] === 139
                ? await RPBam.gunzip(index, 64 * MiB)
                : await index.arrayBuffer();
        text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
        throw new InputError(badIndex);
    }
    let n = 0,
        bytes = 0;
    for (const [line] of text.matchAll(/[^\r\n]+/g)) {
        requireInput(line.length <= 128 && /^-?\d+(\t\d+){5}$/.test(line), badIndex);
        const values = line.split("\t").map(Number);
        const [seq, pos, span, offset, relative, size] = values;
        requireInput(
            values.every(Number.isSafeInteger) &&
                seq >= -1 &&
                seq < contigs.length &&
                offset >= 26 &&
                relative > 0 &&
                size > 0,
            badIndex,
        );
        requireInput(offset + relative + size <= end, wrongIndex);
        n++;
        if (seq !== id || pos > hi || pos - 1 + Math.max(1, span) <= lo) continue;
        bytes += size;
        requireInput(entries.length < 512 && bytes <= 192 * MiB, smaller);
        entries.push({ pos, span, offset, relative, size });
    }
    requireInput(n > 0, badIndex);
    entries.sort((a, b) => a.offset - b.offset || a.relative - b.relative);
    return entries;
}

function readGroups(header) {
    const groups = [];
    const samples = new Map();
    for (const line of header) {
        const field = (key) => line.data.find((item) => item.tag === key)?.value;
        if (line.tag === "HD")
            requireInput(!["queryname", "unsorted"].includes(field("SO")), "Use a coordinate-sorted CRAM.");
        if (line.tag !== "RG") continue;
        const id = field("ID"),
            sample = field("SM");
        requireInput(id, "Missing read group ID in CRAM.");
        groups.push(id);
        if (!samples.has(id)) samples.set(id, new Set());
        if (sample) samples.get(id).add(sample);
    }
    return { groups, samples };
}

function normalize(r, groups) {
    const hp = r.getTag("HP"),
        ps = r.getTag("PS");
    const cigar = r.getCigarString();
    const seq = r.getReadBases() ?? "";
    const qual = r.qualityScores;
    requireInput(r.readGroupId === -1 || groups[r.readGroupId] !== undefined, "Invalid CRAM read group.");
    requireInput(
        r.flags & 4 || r.isUnknownBases() || seq.length === r.readLength,
        "Could not reconstruct CRAM bases. Check the reference and CRAM.",
    );
    return {
        name: r.readName ?? "",
        flag: r.flags,
        start: r.start,
        mapq: r.mappingQuality ?? 0,
        cigar: cigar === "*" ? "" : cigar,
        seq,
        qual: qual?.length && qual[0] !== 255 ? qual.slice() : null,
        hp: Number.isInteger(hp) ? hp : null,
        invalidHp: r.getTag("HPf") !== undefined || (hp !== undefined && !Number.isInteger(hp)),
        ps: Number.isSafeInteger(ps) || (typeof ps === "string" && ps && ps !== ".") ? ps : null,
        rg: groups[r.readGroupId] ?? String(r.getTag("RG") ?? ""),
    };
}

async function open(files, referenceWindow) {
    const { cram, crai, fasta, fai } = files;
    requireInput(
        cram && crai && fasta && fai,
        "CRAM requires its CRAI and the original uncompressed FASTA + FAI.",
    );
    const end = await endCheck(cram);
    let refBudget = 64 * MiB;
    async function reference(id, lo, hi) {
        const c = contigs[id];
        requireInput(
            c &&
                Number.isSafeInteger(lo) &&
                Number.isSafeInteger(hi) &&
                lo >= 0 &&
                hi > lo &&
                hi <= c.length,
            wrongRef,
        );
        refBudget -= hi - lo;
        requireInput(hi - lo <= 8 * MiB && refBudget >= 0, smaller);
        try {
            return await referenceWindow(files, c.name, c.length, lo, hi);
        } catch {
            throw new InputError(wrongRef);
        }
    }
    const file = new CramFile({
        filehandle: handle(cram),
        fetchReferenceSequence: reference,
        checkSequenceMD5: true,
        validateChecksums: true,
        useSliceWorkerPool: false,
        maxCacheBytes: 16 * MiB,
    });
    const contigs = (await file.getReferenceInfo()).map(({ name, length }) => ({ name, length }));
    requireInput(
        contigs.length &&
            new Set(contigs.map((c) => c.name)).size === contigs.length &&
            contigs.every((c) => c.name && Number.isSafeInteger(c.length) && c.length > 0),
        "Invalid reference dictionary in CRAM.",
    );
    const { groups, samples } = readGroups(await file.getSamHeader());
    const warnings = new Set();

    async function query(contig, lo, hi, eligible) {
        const id = contigs.findIndex((c) => c.name === contig);
        const entries = await select(crai, end, contigs, id, lo, hi);
        const names = new Set(),
            reads = [];
        let previous = -1,
            lastByte = 0,
            retained = 0;
        for (const { offset, relative, size, pos, span } of entries) {
            requireInput(offset + relative >= lastByte, wrongIndex);
            lastByte = offset + relative + size;
            const container = file.getContainerAtPosition(offset);
            requireInput((await container.getSliceSize(relative)) === size, wrongIndex);
            const slice = container.getSlice(relative, size);
            const { parsedContent: h } = await slice.getHeader();
            requireInput(
                h.refSeqId === -2 ||
                    (h.refSeqId === id && h.refSeqStart === pos - 1 && h.refSeqSpan === span),
                wrongIndex,
            );
            requireInput(
                h.numRecords > 0 && h.numRecords <= 250000 && h.numBlocks > 0 && h.numBlocks <= 65536,
                smaller,
            );
            const scheme = await container.getCompressionScheme();
            requireInput(scheme, "Missing CRAM compression header.");
            if (!scheme.readNamesIncluded)
                warnings.add(
                    "CRAM omits read names. Synthesized names can change the sample relative to a BAM.",
                );
            if (h.refSeqId === -2 || !h.md5.some((b) => b !== 0))
                warnings.add("Some CRAM slices lack a reference checksum. Verify the assembly and FASTA.");
            if (h.refBaseBlockId >= 0 && h.refSeqId === id) {
                const external = await reference(id, h.refSeqStart, h.refSeqStart + h.refSeqSpan);
                const embedded = await slice.getReferenceRegion();
                requireInput(embedded?.seq.toUpperCase() === external, wrongRef);
            }
            const records = await slice.getRecordsOverlapping(id, lo, hi);
            requireInput(
                reads.length + records.length <= 20000,
                "More than 20,000 overlapping records. Narrow the window or convert locally.",
            );
            for (const record of records) {
                retained += record.readLength * 2 + record.readFeatureCount * 16 + 256;
                requireInput(retained <= 256 * MiB, smaller);
                const read = normalize(record, groups);
                requireInput(read.start >= previous, "Unsorted CRAM or mismatched CRAI.");
                previous = read.start;
                if (eligible(read)) {
                    for (const sample of samples.get(read.rg) ?? []) names.add(sample);
                    requireInput(
                        names.size <= 1,
                        "Multiple samples (SM) in this window. Split the CRAM by sample.",
                    );
                }
                reads.push(read);
            }
        }
        return reads;
    }
    return { contigs, warnings, fetch: protect(query) };
}

// Never show raw decoder errors: they can include read names, hashes or tags.
function protect(fn) {
    return async (...args) => {
        try {
            return await fn(...args);
        } catch (e) {
            if (e instanceof InputError) throw e;
            if (/MD5|reference mismatch/i.test(e.message)) throw new InputError(wrongRef);
            if (/wasm|WebAssembly/i.test(e.message))
                throw new InputError("CRAM requires WebAssembly in this browser.");
            throw new InputError(
                "Could not decode CRAM. Verify file integrity, CRAI and FASTA, or convert locally.",
            );
        }
    };
}
globalThis.RPCram = Object.freeze({ open: protect(open) });
