/* Local single-window alignment analysis for a dedicated Web Worker.
 *
 * Offline, CSP-safe, zero dependencies. Scientific parity with ReadPlate's
 * alignments.py, observations.py and inspection.py (excluding split-read
 * joining and WhatsHap haplotagging).
 *
 * Exposes: globalThis.RPAnalyze = async function(reads, options) -> result
 */
(function () {
    "use strict";

    const MAX_WINDOW = 100_000;
    const MIN_GAP = 20;
    const MAX_HP_ROWS = 500;
    const MAX_UNASSIGNED_ROWS = 1000;
    const MAX_SIGNATURES = 4096;
    const MAX_MARKS = 1_000_000;
    const MAX_RAW_MISMATCHES = 16_000_000;
    const HASH_BATCH = 256;
    const GROUPS = [1, 2, 0];
    const BASE_CHARS = ["A", "C", "G", "T"];
    const PHASE_UNPHASED = "\u2014";
    const PHASE_UNKNOWN = "?";
    const UTF8 = new TextEncoder();

    function isNumericList(value) {
        return Array.isArray(value) || (ArrayBuffer.isView(value) && !(value instanceof DataView));
    }

    function check(condition, message) {
        if (!condition) {
            throw new Error(message);
        }
    }

    function parseOptions(raw) {
        check(raw !== null && typeof raw === "object", "Options must be an object.");
        const lo = raw.lo;
        const hi = raw.hi;
        check(
            Number.isSafeInteger(lo) && Number.isSafeInteger(hi) && lo >= 0 && hi > lo,
            "Invalid region. Use 0-based half-open coordinates."
        );
        const winLen = hi - lo;
        check(winLen <= MAX_WINDOW, "Window too wide. Select at most 100,000 bp per panel.");

        let target = null;
        if (raw.target !== null && raw.target !== undefined) {
            check(
                Array.isArray(raw.target) &&
                    raw.target.length === 2 &&
                    Number.isSafeInteger(raw.target[0]) &&
                    Number.isSafeInteger(raw.target[1]) &&
                    raw.target[0] >= lo &&
                    raw.target[1] > raw.target[0] &&
                    raw.target[1] <= hi,
                "Deletion outside the window. Correct or clear the interval."
            );
            target = [raw.target[0], raw.target[1]];
        }

        const mapq = raw.mapq === undefined ? 20 : raw.mapq;
        const seed = raw.seed === undefined ? 0 : raw.seed;
        const perHp = raw.perHp === undefined ? 45 : raw.perHp;
        const unphased = raw.unphased === undefined ? null : raw.unphased;
        const anchor = raw.anchor === undefined ? 0 : raw.anchor;
        const tolerance = raw.tolerance === undefined ? 0 : raw.tolerance;
        const minClip = raw.minClip === undefined ? 30 : raw.minClip;
        const minIns = raw.minIns === undefined ? 5 : raw.minIns;
        const minBaseq = raw.minBaseq === undefined ? 0 : raw.minBaseq;
        const all = raw.all === undefined ? false : raw.all;

        const minDepth = raw.minDepth === undefined ? 20 : raw.minDepth;
        const minAlt = raw.minAlt === undefined ? 5 : raw.minAlt;
        const minFraction = raw.minFraction === undefined ? 0.1 : raw.minFraction;
        const excludeDuplicates = raw.excludeDuplicates === undefined ? false : raw.excludeDuplicates;
        const excludeQcfail = raw.excludeQcfail === undefined ? false : raw.excludeQcfail;
        const excludeMapq255 = raw.excludeMapq255 === undefined ? false : raw.excludeMapq255;
        const mismatches = raw.mismatches === undefined ? true : raw.mismatches;
        const clips = raw.clips === undefined ? true : raw.clips;
        const insertions = raw.insertions === undefined ? true : raw.insertions;

        check(
            Number.isSafeInteger(mapq) && mapq >= 0 && mapq <= 255 &&
                Number.isSafeInteger(minBaseq) && minBaseq >= 0 && minBaseq <= 254,
            "MAPQ or base quality out of range."
        );
        check(Number.isSafeInteger(seed), "Seed must be an integer.");
        check(
            Number.isSafeInteger(perHp) && perHp >= 1 && perHp <= MAX_HP_ROWS &&
                (unphased === null ||
                    (Number.isSafeInteger(unphased) && unphased >= 0 && unphased <= MAX_UNASSIGNED_ROWS)),
            "Invalid display limits."
        );
        check(
            Number.isSafeInteger(anchor) && anchor >= 0 && anchor <= MAX_WINDOW &&
                Number.isSafeInteger(tolerance) && tolerance >= 0 && tolerance <= MAX_WINDOW,
            "Anchor and tolerance must be between 0 and 100,000 bp."
        );
        check(
            Number.isSafeInteger(minDepth) && minDepth >= 0 &&
                Number.isSafeInteger(minAlt) && minAlt >= 0 &&
                Number.isSafeInteger(minClip) && minClip >= 1 &&
                Number.isSafeInteger(minIns) && minIns >= 1,
            "Invalid depth, support or length thresholds."
        );
        check(
            typeof minFraction === "number" && Number.isFinite(minFraction) &&
                minFraction >= 0 && minFraction <= 1,
            "Non-reference fraction must be between 0 and 1."
        );
        check(
            typeof all === "boolean" &&
                typeof excludeDuplicates === "boolean" &&
                typeof excludeQcfail === "boolean" &&
                typeof excludeMapq255 === "boolean" &&
                typeof mismatches === "boolean" &&
                typeof clips === "boolean" &&
                typeof insertions === "boolean",
            "Boolean flags must have boolean values."
        );

        let reference = null;
        if (raw.reference !== null && raw.reference !== undefined) {
            check(typeof raw.reference === "string", "Reference must be a string or null.");
            reference = raw.reference.toUpperCase();
            check(reference.length === winLen, "Incomplete reference sequence for this window.");
        }

        return {
            lo,
            hi,
            winLen,
            target,
            mapq,
            seed,
            perHp,
            unphased,
            anchor,
            tolerance,
            minClip,
            minIns,
            minBaseq,
            reference,
            all,
            minDepth,
            minAlt,
            minFraction,
            excludeDuplicates,
            excludeQcfail,
            excludeMapq255,
            mismatches,
            clips,
            insertions,
        };
    }

    function exclusionReason(read, opts) {
        const flag = read.flag;
        const cigar = read.cigar;
        const hasCigar = typeof cigar === "string" && cigar.length > 0 && cigar !== "*";
        if ((flag & 0x4) !== 0 || !hasCigar) {
            return "unmapped_or_no_cigar";
        }
        if ((flag & 0x100) !== 0) {
            return "secondary";
        }
        if (read.mapq < opts.mapq) {
            return "low_mapq";
        }
        if (opts.excludeMapq255 && read.mapq === 255) {
            return "mapq255";
        }
        if (opts.excludeDuplicates && (flag & 0x400) !== 0) {
            return "duplicate";
        }
        if (opts.excludeQcfail && (flag & 0x200) !== 0) {
            return "qcfail";
        }
        if ((flag & 0x800) !== 0) {
            return "supplementary";
        }
        return null;
    }

    function parseCigar(cigar) {
        const ops = [];
        const len = cigar.length;
        let i = 0;
        while (i < len) {
            const numStart = i;
            while (i < len) {
                const code = cigar.charCodeAt(i);
                if (code < 48 || code > 57) {
                    break;
                }
                i++;
            }
            if (i === numStart || i >= len) {
                throw new Error("Invalid CIGAR string.");
            }
            const size = Number(cigar.slice(numStart, i));
            const op = cigar[i++];
            if (!Number.isSafeInteger(size) || size <= 0) {
                throw new Error("Invalid CIGAR length or clipping order.");
            }
            if (
                op !== "M" &&
                op !== "I" &&
                op !== "D" &&
                op !== "N" &&
                op !== "S" &&
                op !== "H" &&
                op !== "P" &&
                op !== "=" &&
                op !== "X"
            ) {
                throw new Error("Unsupported CIGAR operation.");
            }
            ops.push([op, size]);
        }
        if (ops.length === 0) {
            throw new Error("Invalid CIGAR string.");
        }
        return ops;
    }

    function walkRead(read, ops, opts, depthDelta, counts) {
        const lo = opts.lo;
        const hi = opts.hi;
        const ref = opts.reference;
        const minBaseq = opts.minBaseq;
        const minClip = opts.minClip;
        const minIns = opts.minIns;
        const showClips = opts.clips;
        const showIns = opts.insertions;
        const hasTarget = opts.target !== null;

        const refStart = read.start;
        check(Number.isSafeInteger(refStart) && refStart >= 0, "Invalid alignment start coordinate.");

        const rawSeq = read.seq;
        const hasSeq = typeof rawSeq === "string" && rawSeq.length > 0 && rawSeq !== "*";
        const seq = counts && hasSeq ? rawSeq.toUpperCase() : null;
        const rawQual = read.qual;
        const hasQual =
            isNumericList(rawQual) &&
            rawQual.length > 0 &&
            (!hasSeq || rawQual.length >= rawSeq.length);
        const qual = seq && minBaseq > 0 && hasQual ? rawQual : null;
        const canCompareBases = counts !== null && seq !== null && (minBaseq === 0 || qual !== null);
        const missingBases = counts !== null && (!hasSeq || (minBaseq > 0 && !hasQual));

        const blocks = [];
        const clips = [];
        const ins = [];
        const dels = [];
        const skips = [];
        const rawMismatches = [];
        const fullDels = [];
        const fullSkips = [];
        const targetInsertions = hasTarget ? [] : null;
        const auditInsertions = [];
        const auditSoft = [];

        let pos = refStart;
        let query = 0;
        const last = ops.length - 1;

        for (let iOp = 0; iOp <= last; iOp++) {
            const op = ops[iOp][0];
            const size = ops[iOp][1];

            if (op === "H" && iOp !== 0 && iOp !== last) {
                throw new Error("Invalid CIGAR length or clipping order.");
            }

            if (op === "M" || op === "=" || op === "X") {
                const a = pos > lo ? pos : lo;
                const endPos = pos + size;
                const b = endPos < hi ? endPos : hi;
                if (a < b) {
                    blocks.push([a, b]);
                    depthDelta[a - lo] += 1;
                    depthDelta[b - lo] -= 1;
                    if (canCompareBases) {
                        let q = query + (a - pos);
                        const iEnd = b - lo;
                        for (let i = a - lo; i < iEnd; i++, q++) {
                            if (q >= seq.length) {
                                break;
                            }
                            const rb = ref[i];
                            if (rb !== "A" && rb !== "C" && rb !== "G" && rb !== "T") {
                                continue;
                            }
                            if (qual === null || qual[q] >= minBaseq) {
                                let base = seq[q];
                                if (base === "=") {
                                    base = rb;
                                }
                                if (base === "A") {
                                    counts.A[i] += 1;
                                    if (rb !== "A") {
                                        rawMismatches.push(i << 2);
                                    }
                                } else if (base === "C") {
                                    counts.C[i] += 1;
                                    if (rb !== "C") {
                                        rawMismatches.push((i << 2) | 1);
                                    }
                                } else if (base === "G") {
                                    counts.G[i] += 1;
                                    if (rb !== "G") {
                                        rawMismatches.push((i << 2) | 2);
                                    }
                                } else if (base === "T") {
                                    counts.T[i] += 1;
                                    if (rb !== "T") {
                                        rawMismatches.push((i << 2) | 3);
                                    }
                                }
                            }
                        }
                    }
                }
                pos = endPos;
                query += size;
            } else if (op === "D" || op === "N") {
                const a = pos > lo ? pos : lo;
                const endPos = pos + size;
                const b = endPos < hi ? endPos : hi;
                if (a < b) {
                    if (op === "D") {
                        dels.push([a, b]);
                        fullDels.push([pos, endPos]);
                    } else {
                        skips.push([a, b]);
                        fullSkips.push([pos, endPos]);
                    }
                }
                pos = endPos;
            } else if (op === "I") {
                if (targetInsertions !== null) {
                    targetInsertions.push([pos, size]);
                }
                if (size >= minIns && pos >= lo && pos <= hi) {
                    auditInsertions.push([pos, size]);
                    if (showIns) {
                        ins.push([pos, size]);
                    }
                }
                query += size;
            } else if (op === "S") {
                const left = iOp === 0 || (iOp === 1 && ops[0][0] === "H");
                const right = iOp === last || (iOp === last - 1 && ops[last][0] === "H");
                if (!left && !right) {
                    throw new Error("Invalid internal soft clip in CIGAR.");
                }
                if (size >= minClip) {
                    let a;
                    let b;
                    let side;
                    if (left) {
                        a = pos - size > lo ? pos - size : lo;
                        b = pos < hi ? pos : hi;
                        side = "left";
                    } else {
                        a = pos > lo ? pos : lo;
                        b = pos + size < hi ? pos + size : hi;
                        side = "right";
                    }
                    // Outward-facing clips at window edges have no positive drawable extent.
                    if (a < b) {
                        auditSoft.push([pos, size, side]);
                        if (showClips) {
                            clips.push([a, b]);
                        }
                    }
                }
                query += size;
            }
            // H and P consume neither query nor reference.
        }

        if (pos === refStart) {
            throw new Error("The alignment CIGAR consumes no reference bases.");
        }

        return {
            start: refStart,
            end: pos,
            blocks,
            clips,
            ins,
            dels,
            skips,
            rawMismatches,
            fullDels,
            fullSkips,
            targetInsertions,
            auditInsertions,
            auditSoft,
            missingBases,
        };
    }

    function hasFlanks(refStart, ops, left, right, anchor) {
        if (!anchor) {
            return true;
        }
        let before = false;
        let after = false;
        let pos = refStart;
        let runStart = pos;
        for (let i = 0; i < ops.length; i++) {
            const op = ops[i][0];
            const size = ops[i][1];
            if (op === "M" || op === "=" || op === "X") {
                pos += size;
                if (runStart <= left - anchor && pos >= left) {
                    before = true;
                }
                if (runStart <= right && pos >= right + anchor) {
                    after = true;
                }
            } else {
                // I and P consume no reference; at a breakpoint they interrupt the flank.
                if ((op === "I" || op === "P") && (pos === left || pos === right)) {
                    return false;
                }
                if (op === "D" || op === "N") {
                    pos += size;
                }
                runStart = pos;
            }
            if (before && after) {
                return true;
            }
        }
        return false;
    }

    // Real reads have indels of a few bases in any long interval. They say nothing about a
    // target of at least twice MIN_GAP, unless they add up to half of it.
    function targetIndels(walked, start, end) {
        let dels = walked.fullDels.filter((d) => d[0] < end && d[1] > start);
        let insertions = walked.targetInsertions;
        if (end - start >= 2 * MIN_GAP) {
            let small = 0;
            for (const d of dels) {
                if (d[1] - d[0] < MIN_GAP) {
                    small += Math.min(d[1], end) - Math.max(d[0], start);
                }
            }
            for (const [pos, size] of insertions) {
                if (size < MIN_GAP && pos >= start && pos <= end) {
                    small += size;
                }
            }
            if (2 * small < end - start) {
                dels = dels.filter((d) => d[1] - d[0] >= MIN_GAP);
                insertions = insertions.filter((item) => item[1] >= MIN_GAP);
            }
        }
        return [dels, insertions.map((item) => item[0])];
    }

    function classifyTarget(refStart, refEnd, ops, walked, target, anchor, tolerance) {
        const start = target[0];
        const end = target[1];
        if (refEnd <= start || refStart >= end) {
            return "outside";
        }
        const [dels, insertions] = targetIndels(walked, start, end);
        let hasSkip = false;
        for (let i = 0; i < walked.fullSkips.length; i++) {
            const s = walked.fullSkips[i];
            if (s[0] < end && s[1] > start) {
                hasSkip = true;
                break;
            }
        }
        if (dels.length > 1 || (hasSkip && dels.length > 0)) {
            return "complex";
        }
        if (hasSkip) {
            return "skip";
        }
        if (refStart > start || refEnd < end) {
            return "partial";
        }
        if (dels.length === 0) {
            for (let i = 0; i < insertions.length; i++) {
                if (insertions[i] > start && insertions[i] < end) {
                    return "complex";
                }
            }
        }
        const a = dels.length > 0 ? dels[0][0] : start;
        const b = dels.length > 0 ? dels[0][1] : end;
        if (!hasFlanks(refStart, ops, a, b, anchor)) {
            return "unanchored";
        }
        for (let i = 0; i < insertions.length; i++) {
            const p = insertions[i];
            if ((p >= start && p <= end) || p === a || p === b) {
                return "complex";
            }
        }
        if (dels.length === 0) {
            return "continuous";
        }
        const diff = Math.max(Math.abs(a - start), Math.abs(b - end));
        if (diff === 0) {
            return "exact";
        }
        return diff <= tolerance ? "near" : "other";
    }

    function buildSiteMask(ref, counts, winLen, minDepth, minAlt, minFraction) {
        const mask = new Uint8Array(winLen);
        const cA = counts.A;
        const cC = counts.C;
        const cG = counts.G;
        const cT = counts.T;
        for (let i = 0; i < winLen; i++) {
            const rb = ref[i];
            if (rb !== "A" && rb !== "C" && rb !== "G" && rb !== "T") {
                continue;
            }
            const depth = cA[i] + cC[i] + cG[i] + cT[i];
            const alt = depth - counts[rb][i];
            if (alt > 0 && depth >= minDepth && alt >= minAlt && alt / depth >= minFraction) {
                mask[i] = 1;
            }
        }
        return mask;
    }

    async function computeDigests(items, seed) {
        const subtle = globalThis.crypto && globalThis.crypto.subtle;
        check(subtle && typeof subtle.digest === "function", "Web Crypto SHA-256 (crypto.subtle) is required.");
        const seedText = String(seed);
        const digests = new Array(items.length);
        for (let start = 0; start < items.length; start += HASH_BATCH) {
            const end = Math.min(start + HASH_BATCH, items.length);
            const batch = new Array(end - start);
            for (let i = start; i < end; i++) {
                const item = items[i];
                const key = seedText + "\0" + item.rg + "\0" + item.rankName + "\0" + item.mateBits;
                batch[i - start] = subtle.digest("SHA-256", UTF8.encode(key));
            }
            const resolved = await Promise.all(batch);
            for (let i = 0; i < resolved.length; i++) {
                digests[start + i] = new Uint8Array(resolved[i]);
            }
        }
        return digests;
    }

    function compareRank(a, b) {
        const da = a.digest;
        const db = b.digest;
        for (let i = 0; i < 32; i++) {
            if (da[i] !== db[i]) {
                return da[i] - db[i];
            }
        }
        return a.ordinal - b.ordinal;
    }

    function uniqueRowSignatures(item) {
        const hp = item.row.hp;
        const seen = new Map();
        const add = function (kind, left, length, side) {
            const key = kind + "\0" + hp + "\0" + left + "\0" + length + "\0" + (side || "");
            if (!seen.has(key)) {
                seen.set(key, { key, kind, hp, left, length, side });
            }
        };
        for (let i = 0; i < item.fullDels.length; i++) {
            const d = item.fullDels[i];
            add("D", d[0], d[1] - d[0], null);
        }
        for (let i = 0; i < item.fullSkips.length; i++) {
            const s = item.fullSkips[i];
            add("N", s[0], s[1] - s[0], null);
        }
        for (let i = 0; i < item.auditInsertions.length; i++) {
            const ins = item.auditInsertions[i];
            add("I", ins[0], ins[1], null);
        }
        for (let i = 0; i < item.auditSoft.length; i++) {
            const sc = item.auditSoft[i];
            add("S", sc[0], sc[1], sc[2]);
        }
        return seen;
    }

    function roundHalfToEven2(diff, denom) {
        // Match Python round(float, 2) after the same binary64 division. Only
        // odd eighths are exact binary midpoints between adjacent hundredths.
        // For those, toFixed would round away from zero instead of to even.
        const value = Number(100n * diff) / Number(denom);
        const abs = Math.abs(value);
        const out = abs * 8 % 2 === 1 ? 2 * Math.round(abs * 50) / 100 : Number(abs.toFixed(2));
        return value < 0 && out !== 0 ? -out : out;
    }

    function makeFlag(kind, hp, left, length, side, full, eligible, selected, shown) {
        if (!full || eligible === shown) {
            return null;
        }
        // Integer cross-products match Python's inclusive 10 percentage point cutoff.
        const diff = BigInt(selected) * BigInt(eligible) - BigInt(full) * BigInt(shown);
        const absDiff = diff < 0n ? -diff : diff;
        const denom = BigInt(eligible) * BigInt(shown);
        let reason;
        if (selected === 0) {
            reason = "omitted";
        } else if (shown > 0 && 10n * absDiff >= denom) {
            reason = "shift";
        } else {
            return null;
        }
        const event = {
            kind,
            hp,
            length,
            full,
            eligible,
            selected,
            shown,
            delta_pp: shown > 0 ? roundHalfToEven2(diff, denom) : null,
            reason,
        };
        if (kind === "D" || kind === "N" || kind === "J" || kind === "target") {
            event.start = left + 1;
            event.end = left + length;
        } else {
            event.after = left;
            if (side) {
                event.side = side;
            }
        }
        return event;
    }

    function matchesTargetFlag(delFlag, targetFlags) {
        for (let i = 0; i < targetFlags.length; i++) {
            const tf = targetFlags[i];
            if (
                delFlag.hp === tf.hp &&
                delFlag.length === tf.length &&
                delFlag.full === tf.full &&
                delFlag.eligible === tf.eligible &&
                delFlag.selected === tf.selected &&
                delFlag.shown === tf.shown &&
                delFlag.delta_pp === tf.delta_pp &&
                delFlag.reason === tf.reason &&
                delFlag.start === tf.start &&
                delFlag.end === tf.end
            ) {
                return true;
            }
        }
        return false;
    }

    function scopeFlags(selectedItems, available, shown, signatures, target, targetFull, targetShown, ps) {
        const selectedCounts = new Map();
        for (let i = 0; i < selectedItems.length; i++) {
            const sigs = selectedItems[i].signatures;
            for (const key of sigs.keys()) {
                if (signatures.has(key)) {
                    selectedCounts.set(key, (selectedCounts.get(key) || 0) + 1);
                }
            }
        }

        const emitted = [];
        const targetFlags = [];
        if (target !== null && targetFull) {
            const left = target[0];
            const length = target[1] - target[0];
            for (let g = 0; g < GROUPS.length; g++) {
                const hp = GROUPS[g];
                const fullBlock = targetFull[hp];
                if (!fullBlock) {
                    continue;
                }
                const shownBlock = targetShown && targetShown[hp] ? targetShown[hp] : { eligible: 0, exact: 0 };
                const event = makeFlag(
                    "target",
                    hp,
                    left,
                    length,
                    null,
                    fullBlock.exact,
                    fullBlock.eligible,
                    shownBlock.exact,
                    shownBlock.eligible
                );
                if (event !== null) {
                    targetFlags.push(event);
                    emitted.push(ps !== null ? Object.assign({}, event, { ps }) : event);
                }
            }
        }

        for (const [key, entry] of signatures.entries()) {
            const hp = entry.hp;
            const sel = selectedCounts.get(key) || 0;
            const event = makeFlag(
                entry.kind,
                hp,
                entry.left,
                entry.length,
                entry.side,
                entry.count,
                available[hp],
                sel,
                shown[hp]
            );
            if (event !== null) {
                if (entry.kind === "D" && matchesTargetFlag(event, targetFlags)) {
                    continue;
                }
                emitted.push(ps !== null ? Object.assign({}, event, { ps }) : event);
            }
        }
        return emitted;
    }

    function compareFlagPriority(a, b) {
        const aNotTarget = a.kind !== "target" ? 1 : 0;
        const bNotTarget = b.kind !== "target" ? 1 : 0;
        if (aNotTarget !== bNotTarget) {
            return aNotTarget - bNotTarget;
        }
        const aOmitted = a.reason === "omitted";
        const bOmitted = b.reason === "omitted";
        const aSingleton = aOmitted && a.full === 1 ? 1 : 0;
        const bSingleton = bOmitted && b.full === 1 ? 1 : 0;
        if (aSingleton !== bSingleton) {
            return aSingleton - bSingleton;
        }
        const aShift = aOmitted ? 0 : 1;
        const bShift = bOmitted ? 0 : 1;
        if (aShift !== bShift) {
            return aShift - bShift;
        }
        if (a.full !== b.full) {
            return b.full - a.full;
        }
        if (a.length !== b.length) {
            return b.length - a.length;
        }
        return 0;
    }

    function emptyTargetCounts() {
        return {
            1: { eligible: 0, exact: 0 },
            2: { eligible: 0, exact: 0 },
            0: { eligible: 0, exact: 0 },
        };
    }

    globalThis.RPAnalyze = async function RPAnalyze(reads, options) {
        check(
            reads !== null && reads !== undefined && typeof reads[Symbol.iterator] === "function",
            "Reads must be an iterable."
        );
        const opts = parseOptions(options);

        const excluded = {
            unmapped_or_no_cigar: 0,
            secondary: 0,
            low_mapq: 0,
            mapq255: 0,
            duplicate: 0,
            qcfail: 0,
            supplementary: 0,
        };
        const eligible = { 0: 0, 1: 0, 2: 0 };
        const shown = { 0: 0, 1: 0, 2: 0 };
        const warnings = [];

        if (opts.mismatches && opts.reference === null) {
            warnings.push("Without FASTA, base differences are hidden.");
        }

        const counts =
            opts.reference !== null && opts.mismatches
                ? {
                      A: new Int32Array(opts.winLen),
                      C: new Int32Array(opts.winLen),
                      G: new Int32Array(opts.winLen),
                      T: new Int32Array(opts.winLen),
                  }
                : null;
        const depthDelta = new Int32Array(opts.winLen + 1);

        let firstPsKey = null;
        let multiplePs = false;
        let missingPs = 0;
        let invalidHp = 0;
        let missingId = 0;
        let missingBases = 0;
        let unavailableMapq = 0;

        const psLabels = new Map();
        const phaseSetMap = new Map();

        const targetByHp = opts.target !== null ? emptyTargetCounts() : null;
        const targetByPs = opts.target !== null ? new Map() : null;
        let targetEligibleTotal = 0;

        const allSignatures = new Map();
        let auditOverflow = false;
        const psSignatures = new Map();
        let psSignatureCount = 0;
        let psAuditOverflow = false;

        const eligibleItems = [];
        let ordinal = 0;
        let marks = 0;
        let rawMismatchCount = 0;

        for (const read of reads) {
            const currentOrdinal = ordinal++;
            check(read !== null && typeof read === "object", "Each read must be an object.");
            check(
                Number.isSafeInteger(read.flag) && read.flag >= 0 && read.flag <= 0xffff,
                "Invalid alignment flag."
            );
            check(
                Number.isSafeInteger(read.mapq) && read.mapq >= 0 && read.mapq <= 255,
                "Invalid alignment MAPQ."
            );

            const reason = exclusionReason(read, opts);
            if (reason !== null) {
                excluded[reason] += 1;
                continue;
            }

            let hp = 0;
            if (read.invalidHp === true) {
                invalidHp += 1;
            } else if (read.hp !== null && read.hp !== undefined) {
                if (typeof read.hp === "number" && Number.isInteger(read.hp) && (read.hp === 0 || read.hp === 1 || read.hp === 2)) {
                    hp = read.hp === 0 ? 0 : read.hp;
                } else {
                    invalidHp += 1;
                    hp = 0;
                }
            }

            let rowPs = null;
            let psAlias = PHASE_UNPHASED;
            if (hp !== 0) {
                const rawPs = read.ps;
                let psKey = null;
                if (typeof rawPs === "number" && Number.isSafeInteger(rawPs)) {
                    rowPs = rawPs === 0 ? 0 : rawPs;
                    psKey = "i:" + rowPs;
                } else if (typeof rawPs === "string" && rawPs !== "" && rawPs !== ".") {
                    rowPs = null;
                    psKey = "s:" + rawPs;
                }
                if (psKey !== null) {
                    if (firstPsKey === null) {
                        firstPsKey = psKey;
                    } else if (psKey !== firstPsKey) {
                        multiplePs = true;
                    }
                    if (!psLabels.has(psKey)) {
                        psLabels.set(psKey, "P" + (psLabels.size + 1));
                    }
                    psAlias = psLabels.get(psKey);
                } else {
                    missingPs += 1;
                    psAlias = PHASE_UNKNOWN;
                }
            }

            eligible[hp] += 1;
            if (read.mapq === 255) {
                unavailableMapq += 1;
            }

            const rawName = read.name;
            let rankName;
            if (typeof rawName !== "string" || rawName === "" || rawName === "*") {
                missingId += 1;
                rankName = "\0" + currentOrdinal;
            } else {
                rankName = rawName;
            }
            const rg = typeof read.rg === "string" ? read.rg : read.rg == null ? "" : String(read.rg);
            const mateBits = read.flag & 192;

            const ops = parseCigar(read.cigar);
            const walked = walkRead(read, ops, opts, depthDelta, counts);
            marks += walked.blocks.length + walked.dels.length +
                walked.skips.length + walked.ins.length + walked.clips.length;
            check(marks <= MAX_MARKS, "Too many alignment marks. Narrow the window or use the installed CLI.");
            rawMismatchCount += walked.rawMismatches.length;
            check(
                rawMismatchCount <= MAX_RAW_MISMATCHES,
                "Too many alignment marks. Narrow the window or use the installed CLI."
            );
            if (walked.missingBases) {
                missingBases += 1;
            }

            let targetClass = null;
            if (opts.target !== null) {
                targetClass = classifyTarget(
                    walked.start,
                    walked.end,
                    ops,
                    walked,
                    opts.target,
                    opts.anchor,
                    opts.tolerance
                );
            }

            let phaseEntry = phaseSetMap.get(psAlias);
            if (!phaseEntry) {
                phaseEntry = {
                    ps: psAlias,
                    available: { 0: 0, 1: 0, 2: 0 },
                    shown: { 0: 0, 1: 0, 2: 0 },
                };
                phaseSetMap.set(psAlias, phaseEntry);
            }
            phaseEntry.available[hp] += 1;

            if (opts.target !== null && targetClass !== "outside") {
                targetEligibleTotal += 1;
                targetByHp[hp].eligible += 1;
                if (targetClass === "exact") {
                    targetByHp[hp].exact += 1;
                }
                let psTarget = targetByPs.get(psAlias);
                if (!psTarget) {
                    psTarget = emptyTargetCounts();
                    targetByPs.set(psAlias, psTarget);
                }
                psTarget[hp].eligible += 1;
                if (targetClass === "exact") {
                    psTarget[hp].exact += 1;
                }
            }

            const row = {
                start: walked.start,
                end: walked.end,
                cigar: read.cigar,
                mapq: read.mapq,
                reverse: (read.flag & 0x10) !== 0,
                hp,
                ps: rowPs,
                blocks: walked.blocks,
                clips: walked.clips,
                ins: walked.ins,
                dels: walked.dels,
                skips: walked.skips,
                mismatches: [],
                targetClass,
                display: 0,
            };

            const item = {
                ordinal: currentOrdinal,
                rg,
                rankName,
                mateBits,
                psAlias,
                row,
                rawMismatches: walked.rawMismatches,
                fullDels: walked.fullDels,
                fullSkips: walked.fullSkips,
                auditInsertions: walked.auditInsertions,
                auditSoft: walked.auditSoft,
                signatures: null,
                digest: null,
            };

            const sigs = uniqueRowSignatures(item);
            item.signatures = sigs;
            for (const [key, entry] of sigs.entries()) {
                const existing = allSignatures.get(key);
                if (existing) {
                    existing.count += 1;
                } else if (allSignatures.size < MAX_SIGNATURES) {
                    allSignatures.set(key, {
                        kind: entry.kind,
                        hp: entry.hp,
                        left: entry.left,
                        length: entry.length,
                        side: entry.side,
                        count: 1,
                    });
                } else {
                    auditOverflow = true;
                }

                if (hp !== 0) {
                    let psMap = psSignatures.get(psAlias);
                    const psExisting = psMap ? psMap.get(key) : null;
                    if (psExisting) {
                        psExisting.count += 1;
                    } else if (psSignatureCount < MAX_SIGNATURES) {
                        if (!psMap) {
                            psMap = new Map();
                            psSignatures.set(psAlias, psMap);
                        }
                        psMap.set(key, {
                            kind: entry.kind,
                            hp: entry.hp,
                            left: entry.left,
                            length: entry.length,
                            side: entry.side,
                            count: 1,
                        });
                        psSignatureCount += 1;
                    } else {
                        psAuditOverflow = true;
                    }
                }
            }

            eligibleItems.push(item);
        }

        const depth = new Array(opts.winLen);
        let runningDepth = 0;
        let anyAlignedBase = false;
        for (let i = 0; i < opts.winLen; i++) {
            runningDepth += depthDelta[i];
            depth[i] = runningDepth;
            if (runningDepth > 0) {
                anyAlignedBase = true;
            }
        }

        if (eligibleItems.length === 0) {
            return {
                rows: [],
                depth,
                eligible,
                shown,
                excluded,
                flags: [],
                warnings,
            };
        }

        // Filter mismatches to callable sites passing depth, alt and fraction thresholds.
        if (counts !== null) {
            const siteMask = buildSiteMask(
                opts.reference,
                counts,
                opts.winLen,
                opts.minDepth,
                opts.minAlt,
                opts.minFraction
            );
            const lo = opts.lo;
            for (let i = 0; i < eligibleItems.length; i++) {
                const rawMm = eligibleItems[i].rawMismatches;
                if (rawMm.length > 0) {
                    const kept = [];
                    for (let j = 0; j < rawMm.length; j++) {
                        const packed = rawMm[j];
                        const offset = packed >> 2;
                        if (siteMask[offset] === 1) {
                            kept.push([lo + offset, BASE_CHARS[packed & 3]]);
                        }
                    }
                    marks += kept.length;
                    check(
                        marks <= MAX_MARKS,
                        "Too many alignment marks. Narrow the window or use the installed CLI."
                    );
                    eligibleItems[i].row.mismatches = kept;
                }
                eligibleItems[i].rawMismatches = null;
            }
        }

        const digests = await computeDigests(eligibleItems, opts.seed);
        for (let i = 0; i < eligibleItems.length; i++) {
            eligibleItems[i].digest = digests[i];
        }

        const cap = opts.all
            ? { 1: MAX_HP_ROWS, 2: MAX_HP_ROWS, 0: MAX_UNASSIGNED_ROWS }
            : {
                  1: opts.perHp,
                  2: opts.perHp,
                  0:
                      opts.unphased !== null
                          ? opts.unphased
                          : eligible[1] + eligible[2] >= 20
                            ? 10
                            : 2 * opts.perHp,
              };

        const pools = { 1: [], 2: [], 0: [] };
        for (let i = 0; i < eligibleItems.length; i++) {
            pools[eligibleItems[i].row.hp].push(eligibleItems[i]);
        }

        const selectedItems = [];
        for (let g = 0; g < GROUPS.length; g++) {
            const hp = GROUPS[g];
            const pool = pools[hp];
            pool.sort(compareRank);
            const take = Math.min(pool.length, cap[hp]);
            shown[hp] = take;
            for (let i = 0; i < take; i++) {
                selectedItems.push(pool[i]);
            }
        }

        const psOrder = [...psLabels.values(), PHASE_UNKNOWN, PHASE_UNPHASED];
        const phaseSets = [];
        for (let i = 0; i < psOrder.length; i++) {
            const entry = phaseSetMap.get(psOrder[i]);
            if (entry) {
                phaseSets.push(entry);
            }
        }

        if (phaseSets.length > 1) {
            const psRank = new Map();
            for (let i = 0; i < psOrder.length; i++) {
                psRank.set(psOrder[i], i);
            }
            // Stable sort preserves HP order and sampling rank within each phase set.
            selectedItems.sort(function (a, b) {
                return psRank.get(a.psAlias) - psRank.get(b.psAlias);
            });
        }

        for (let i = 0; i < selectedItems.length; i++) {
            const item = selectedItems[i];
            item.row.display = i + 1;
            phaseSetMap.get(item.psAlias).shown[item.row.hp] += 1;
        }

        const targetShownByHp = opts.target !== null ? emptyTargetCounts() : null;
        if (opts.target !== null) {
            for (let i = 0; i < selectedItems.length; i++) {
                const row = selectedItems[i].row;
                if (row.targetClass !== "outside") {
                    targetShownByHp[row.hp].eligible += 1;
                    if (row.targetClass === "exact") {
                        targetShownByHp[row.hp].exact += 1;
                    }
                }
            }
        }

        let nonUnphasedBlocks = 0;
        for (let i = 0; i < phaseSets.length; i++) {
            if (phaseSets[i].ps !== PHASE_UNPHASED) {
                nonUnphasedBlocks += 1;
            }
        }
        const mixedPs = nonUnphasedBlocks > 1;

        const flags = scopeFlags(
            selectedItems,
            eligible,
            shown,
            allSignatures,
            opts.target,
            targetByHp,
            targetShownByHp,
            null
        );

        if (mixedPs) {
            const selectedByPs = new Map();
            const targetShownByPs = opts.target !== null ? new Map() : null;
            if (opts.target !== null) {
                for (const ps of targetByPs.keys()) {
                    targetShownByPs.set(ps, emptyTargetCounts());
                }
            }
            for (let i = 0; i < selectedItems.length; i++) {
                const item = selectedItems[i];
                let list = selectedByPs.get(item.psAlias);
                if (!list) {
                    list = [];
                    selectedByPs.set(item.psAlias, list);
                }
                list.push(item);
                if (opts.target !== null && item.row.targetClass !== "outside") {
                    const countsForPs = targetShownByPs.get(item.psAlias)[item.row.hp];
                    countsForPs.eligible += 1;
                    if (item.row.targetClass === "exact") {
                        countsForPs.exact += 1;
                    }
                }
            }

            const emptyMap = new Map();
            for (let i = 0; i < phaseSets.length; i++) {
                const block = phaseSets[i];
                if (block.ps === PHASE_UNPHASED) {
                    continue;
                }
                const blockFlags = scopeFlags(
                    selectedByPs.get(block.ps) || [],
                    block.available,
                    block.shown,
                    psSignatures.get(block.ps) || emptyMap,
                    opts.target,
                    targetByPs ? targetByPs.get(block.ps) : null,
                    targetShownByPs ? targetShownByPs.get(block.ps) : null,
                    block.ps
                );
                for (let j = 0; j < blockFlags.length; j++) {
                    flags.push(blockFlags[j]);
                }
            }
        }

        flags.sort(compareFlagPriority);

        let omittedCount = 0;
        for (let i = 0; i < flags.length; i++) {
            if (flags[i].reason === "omitted") {
                omittedCount += 1;
            }
        }
        const auditIncomplete = auditOverflow || (mixedPs && psAuditOverflow);

        if (omittedCount > 0) {
            warnings.push(
                "At least one group lost every row showing a pattern. Depth and counts include all eligible rows."
            );
        }
        if (auditIncomplete) {
            warnings.push("Sampling audit limited to 4,096 distinct event signatures.");
        }
        if (opts.target !== null && targetEligibleTotal === 0) {
            warnings.push("No eligible alignment overlaps the target.");
        }
        if (multiplePs) {
            warnings.push("Multiple phase sets (PS). HP1 and HP2 can switch between blocks.");
        }
        if (missingPs > 0) {
            warnings.push(missingPs + " HP alignments have no PS. Phase continuity is unknown.");
        }
        if (invalidHp > 0) {
            warnings.push(invalidHp + " unrecognized HP tags were classified as unphased.");
        }
        if (unavailableMapq > 0) {
            warnings.push(unavailableMapq + " alignments with MAPQ 255 (quality unavailable) were included.");
        }
        if (missingId > 0) {
            warnings.push("Unnamed reads were encountered. Their selection depends on BAM order.");
        }
        if (missingBases > 0) {
            warnings.push(
                missingBases + " reads excluded from base comparisons due to missing sequence or required quality."
            );
        }
        if (!anyAlignedBase) {
            warnings.push("No aligned bases in this window. Check deletions and reference skips.");
        }

        // Preserve fetch order for all eligible rows; never expose read names, hashes, sequences or qualities.
        const rows = new Array(eligibleItems.length);
        for (let i = 0; i < eligibleItems.length; i++) {
            rows[i] = eligibleItems[i].row;
        }

        return {
            rows,
            depth,
            eligible,
            shown,
            excluded,
            flags,
            warnings,
        };
    };
})();
