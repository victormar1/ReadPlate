/* Synthetic-only Node test suite for web/analysis.js (RPAnalyze). */
"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const ANALYSIS_PATH = path.join(ROOT, "web", "analysis.js");
const ANALYSIS_SRC = fs.readFileSync(ANALYSIS_PATH, "utf8");

require(ANALYSIS_PATH);
const RPAnalyze = globalThis.RPAnalyze;
assert.equal(typeof RPAnalyze, "function", "globalThis.RPAnalyze must be exported");

const TOP_KEYS = ["depth", "eligible", "excluded", "flags", "rows", "shown", "warnings"];
const ROW_KEYS = [
    "blocks",
    "cigar",
    "clips",
    "dels",
    "display",
    "end",
    "hp",
    "ins",
    "mapq",
    "mismatches",
    "ps",
    "reverse",
    "skips",
    "start",
    "targetClass",
];

function inferQueryLength(cigar) {
    let total = 0;
    for (const match of cigar.matchAll(/(\d+)([MIDNSHP=X])/g)) {
        const op = match[2];
        if (op === "M" || op === "I" || op === "S" || op === "=" || op === "X") {
            total += Number(match[1]);
        }
    }
    return total;
}

function makeRead(overrides = {}, idx = 0) {
    const cigar = overrides.cigar !== undefined ? overrides.cigar : "40M";
    const qlen = cigar && cigar !== "*" ? inferQueryLength(cigar) : 0;
    const seq = overrides.seq !== undefined ? overrides.seq : "A".repeat(qlen);
    const qual =
        overrides.qual !== undefined
            ? overrides.qual
            : seq && seq !== "*"
              ? new Array(seq.length).fill(32)
              : null;
    return {
        name: overrides.name !== undefined ? overrides.name : "synthetic-" + idx,
        flag: overrides.flag !== undefined ? overrides.flag : 0,
        mapq: overrides.mapq !== undefined ? overrides.mapq : 60,
        start: overrides.start !== undefined ? overrides.start : 10,
        cigar,
        hp: overrides.hp !== undefined ? overrides.hp : 0,
        ps: overrides.ps !== undefined ? overrides.ps : null,
        rg: overrides.rg !== undefined ? overrides.rg : "rg1",
        seq,
        qual,
    };
}

function assertContract(result, winLen) {
    assert.deepEqual(Object.keys(result).sort(), TOP_KEYS);
    assert.equal(Array.isArray(result.rows), true);
    assert.equal(Array.isArray(result.depth), true);
    assert.equal(result.depth.length, winLen);
    assert.deepEqual(Object.keys(result.eligible).sort(), ["0", "1", "2"]);
    assert.deepEqual(Object.keys(result.shown).sort(), ["0", "1", "2"]);
    assert.equal(Array.isArray(result.flags), true);
    assert.equal(Array.isArray(result.warnings), true);
    for (const row of result.rows) {
        assert.deepEqual(Object.keys(row).sort(), ROW_KEYS);
        assert.equal(typeof row.start, "number");
        assert.equal(typeof row.end, "number");
        assert.equal(typeof row.cigar, "string");
        assert.equal(typeof row.mapq, "number");
        assert.equal(typeof row.reverse, "boolean");
        assert.ok(row.hp === 0 || row.hp === 1 || row.hp === 2);
        assert.ok(row.ps === null || Number.isInteger(row.ps));
        assert.equal(typeof row.display, "number");
    }
}

function displayed(result) {
    return result.rows.filter((r) => r.display > 0).sort((a, b) => a.display - b.display);
}

const tests = [];
function test(name, fn) {
    tests.push({ name, fn });
}

test("CSP-safe strict IIFE runs inside a minimal dedicated-Worker sandbox", async () => {
    assert.doesNotMatch(
        ANALYSIS_SRC,
        /(?:^|\W)(?:import\s+[\w*{]|export\s+(?:default|const|let|var|function|class|\{)|eval\s*\(|new\s+Function\b|window\.[A-Za-z_$]|document\.[A-Za-z_$]|fetch\s*\(|XMLHttpRequest\b|require\s*\()/
    );
    const sandbox = {
        TextEncoder,
        crypto: globalThis.crypto,
    };
    sandbox.self = sandbox;
    sandbox.globalThis = sandbox;
    const ctx = vm.createContext(sandbox);
    vm.runInContext(ANALYSIS_SRC, ctx, { filename: "web/analysis.js" });
    assert.equal(typeof ctx.RPAnalyze, "function");
    const out = await ctx.RPAnalyze([makeRead({ cigar: "20M", start: 10, hp: 1, ps: 100 })], {
        lo: 10,
        hi: 30,
        target: null,
        reference: "A".repeat(20),
    });
    assert.equal(out.rows.length, 1);
    assert.equal(out.rows[0].display, 1);
    assert.equal(out.depth.length, 20);
    assert.equal(out.depth[0], 1);
});

test("exclusions follow exact ReadPlate precedence and flags", async () => {
    const reads = [
        makeRead({ flag: 4 | 256, mapq: 0, cigar: "10M" }, 0), // unmapped beats secondary/low_mapq
        makeRead({ flag: 0, mapq: 60, cigar: "" }, 1), // empty cigar -> unmapped_or_no_cigar
        makeRead({ flag: 0, mapq: 60, cigar: "*" }, 2), // '*' cigar -> unmapped_or_no_cigar
        makeRead({ flag: 256 | 1024, mapq: 0 }, 3), // secondary beats low_mapq/dup
        makeRead({ flag: 1024 | 2048, mapq: 19 }, 4), // low_mapq beats dup/supp
        makeRead({ flag: 1024 | 512, mapq: 255 }, 5), // mapq255 when excluded
        makeRead({ flag: 1024 | 512, mapq: 60 }, 6), // duplicate beats qcfail
        makeRead({ flag: 512 | 2048, mapq: 60 }, 7), // qcfail beats supplementary
        makeRead({ flag: 2048, mapq: 60 }, 8), // supplementary
        makeRead({ flag: 16, mapq: 20, cigar: "20M" }, 9), // eligible
    ];
    const strict = await RPAnalyze(reads, {
        lo: 10,
        hi: 30,
        mapq: 20,
        excludeDuplicates: true,
        excludeQcfail: true,
        excludeMapq255: true,
        reference: null,
    });
    assertContract(strict, 20);
    assert.deepEqual(strict.excluded, {
        unmapped_or_no_cigar: 3,
        secondary: 1,
        low_mapq: 1,
        mapq255: 1,
        duplicate: 1,
        qcfail: 1,
        supplementary: 1,
    });
    assert.deepEqual(strict.eligible, { 0: 1, 1: 0, 2: 0 });
    assert.deepEqual(strict.shown, { 0: 1, 1: 0, 2: 0 });
    assert.equal(strict.rows.length, 1);
    assert.equal(strict.rows[0].reverse, true);

    // Default policies retain duplicates, qcfail and MAPQ 255 (with warning); read 7 falls through to supplementary.
    const permissive = await RPAnalyze(reads, { lo: 10, hi: 30, mapq: 20, reference: null });
    assert.equal(permissive.eligible[0], 3);
    assert.equal(permissive.excluded.supplementary, 2);
    assert.ok(permissive.warnings.some((w) => w.includes("MAPQ 255")));
});

test("CIGAR blocks, deletions, skips, soft clips, insertions, mismatches and depth", async () => {
    const ref = "A".repeat(37); // [5, 42)
    const read = makeRead({
        start: 10,
        cigar: "4H7S5M3D4=2X6I3M8N4M8S6H",
        flag: 16,
        seq: "A".repeat(16) + "TT" + "A".repeat(21),
    });
    const res = await RPAnalyze([read], {
        lo: 5,
        hi: 42,
        reference: ref,
        minClip: 7,
        minIns: 5,
        minDepth: 1,
        minAlt: 1,
    });
    assertContract(res, 37);
    assert.equal(res.rows.length, 1);
    const row = res.rows[0];
    assert.equal(row.start, 10);
    assert.equal(row.end, 39);
    assert.equal(row.reverse, true);
    assert.deepEqual(row.blocks, [
        [10, 15],
        [18, 22],
        [22, 24],
        [24, 27],
        [35, 39],
    ]);
    assert.deepEqual(row.dels, [[15, 18]]);
    assert.deepEqual(row.skips, [[27, 35]]);
    assert.deepEqual(row.clips, [
        [5, 10],
        [39, 42],
    ]);
    assert.deepEqual(row.ins, [[24, 6]]);
    assert.deepEqual(row.mismatches, [
        [22, "T"],
        [23, "T"],
    ]);
    assert.deepEqual(
        res.depth,
        [].concat(
            new Array(5).fill(0),
            new Array(5).fill(1),
            new Array(3).fill(0),
            new Array(9).fill(1),
            new Array(8).fill(0),
            new Array(4).fill(1),
            new Array(3).fill(0)
        )
    );

    const cropped = await RPAnalyze([read], { lo: 13, hi: 36, minIns: 7, reference: null });
    assert.deepEqual(cropped.rows[0].blocks[0], [13, 15]);
    assert.deepEqual(cropped.rows[0].blocks[cropped.rows[0].blocks.length - 1], [35, 36]);
    assert.deepEqual(cropped.rows[0].ins, []);
    assert.deepEqual(cropped.rows[0].mismatches, []);
    assert.ok(cropped.warnings.some((w) => w.includes("Without FASTA")));

    const singleGap = await RPAnalyze(
        [makeRead({ cigar: "3M101D2M", start: 10 }, 0), makeRead({ cigar: "3M101N2M", start: 10 }, 1)],
        { lo: 13, hi: 14, reference: null }
    );
    assert.deepEqual(singleGap.depth, [0]);
    assert.deepEqual(singleGap.rows[0].dels, [[13, 14]]);
    assert.deepEqual(singleGap.rows[1].skips, [[13, 14]]);
    assert.ok(singleGap.warnings.some((w) => w.includes("No aligned bases")));
});

test("invalid CIGARs and zero-reference alignments fail explicitly", async () => {
    for (const cigar of ["10S", "30I", "2H3S7H", "2M1S4M", "3I2S5M", "5M2S3I", "4M3H5M", "10M0D5M", "5Q", "bad"]) {
        await assert.rejects(
            () => RPAnalyze([makeRead({ cigar, start: 10 })], { lo: 10, hi: 20, minClip: 30, clips: false }),
            /CIGAR|reference/i,
            "Expected rejection for CIGAR: " + cigar
        );
    }
    const valid = await RPAnalyze([makeRead({ cigar: "2H3S4M5S2H", start: 10 })], {
        lo: 7,
        hi: 19,
        minClip: 3,
    });
    assert.deepEqual(valid.rows[0].clips, [
        [7, 10],
        [14, 19],
    ]);
});

test("mismatch thresholds apply across all callable A/C/G/T bases with Uint8Array qual", async () => {
    const reads = [
        ..."ATTGN".split("").map((b, i) => makeRead({ cigar: "1M", start: 10, seq: b, qual: new Uint8Array([32]) }, i)),
        makeRead({ cigar: "1M", start: 10, seq: "C", qual: new Uint8Array([9]) }, 5),
        makeRead({ cigar: "1M", start: 10, seq: "", qual: null }, 6),
        makeRead({ cigar: "1M", start: 10, seq: "C", qual: null }, 7),
        makeRead({ cigar: "1M", start: 10, seq: "=", qual: new Uint8Array([32]) }, 8),
        makeRead({ cigar: "1M", start: 10, seq: "C", mapq: 1 }, 9),
    ];
    // Callable at pos 10: A(1) + =(A,1) = 2 A, 2 T, 1 G => depth=5, alt=3, frac=0.6
    const res = await RPAnalyze(reads, {
        lo: 10,
        hi: 11,
        reference: "A",
        minDepth: 5,
        minAlt: 3,
        minFraction: 0.6,
        minBaseq: 10,
        unphased: 1,
    });
    assert.deepEqual(res.depth, [9]); // all 9 eligible reads (mapq=1 excluded)
    assert.equal(res.shown[0], 1);
    const totalMm = res.rows.reduce((n, r) => n + r.mismatches.length, 0);
    assert.equal(totalMm, 3);
    assert.ok(res.warnings.some((w) => w.includes("2 reads excluded from base comparisons")));

    // Raising any threshold removes the site even across all rows.
    for (const override of [{ minDepth: 6 }, { minAlt: 4 }, { minFraction: 0.601 }]) {
        const filtered = await RPAnalyze(reads, {
            lo: 10,
            hi: 11,
            reference: "A",
            minDepth: 5,
            minAlt: 3,
            minFraction: 0.6,
            minBaseq: 10,
            ...override,
        });
        assert.equal(filtered.rows.reduce((n, r) => n + r.mismatches.length, 0), 0);
    }

    // Reference N never generates a mismatch site.
    const refN = await RPAnalyze([makeRead({ cigar: "1M", start: 10, seq: "T" })], {
        lo: 10,
        hi: 11,
        reference: "N",
        minDepth: 1,
        minAlt: 1,
        minFraction: 0,
    });
    assert.deepEqual(refN.rows[0].mismatches, []);
});

test("SHA-256 ranking matches Python formula, ignores CIGAR/order, honors mate bits and ordinals", async () => {
    const mk = (tail) =>
        Array.from({ length: 101 }, (_, k) => {
            const i = k + 1;
            return makeRead({ name: "synthetic-" + i, cigar: "3M" + i + "I" + tail, start: 10 }, k);
        });
    const plain = await RPAnalyze(mk("37M"), { lo: 10, hi: 50, perHp: 4, minIns: 1, seed: 12 });
    const altered = await RPAnalyze(mk("2M20D3M").reverse(), { lo: 10, hi: 50, perHp: 4, minIns: 1, seed: 12 });
    const insOrder = (r) => displayed(r).map((row) => row.ins[0][1]);
    assert.equal(insOrder(plain).length, 8);
    assert.deepEqual(insOrder(plain), insOrder(altered));

    // Independently verify exact SHA-256 sort order with node:crypto.
    const expected = Array.from({ length: 101 }, (_, k) => {
        const i = k + 1;
        const digest = crypto
            .createHash("sha256")
            .update(`12\x00rg1\x00synthetic-${i}\x000`, "utf8")
            .digest();
        return { i, digest };
    })
        .sort((a, b) => Buffer.compare(a.digest, b.digest))
        .slice(0, 8)
        .map((x) => x.i);
    assert.deepEqual(insOrder(plain), expected);

    // Fetch order in result.rows is preserved even when display order is permuted.
    assert.deepEqual(
        plain.rows.map((r) => r.ins[0][1]),
        Array.from({ length: 101 }, (_, k) => k + 1)
    );

    const smaller = await RPAnalyze(mk("37M"), { lo: 10, hi: 50, perHp: 4, unphased: 3, minIns: 1, seed: 12 });
    assert.deepEqual(insOrder(smaller), expected.slice(0, 3));

    const diffSeed = await RPAnalyze(mk("37M"), { lo: 10, hi: 50, perHp: 4, minIns: 1, seed: 13 });
    assert.notDeepEqual(insOrder(diffSeed), expected);

    // Anonymous reads use physical fetch ordinal (including excluded reads before them).
    const anonReads = [
        makeRead({ name: "excl", mapq: 1, cigar: "20M" }, 0), // ordinal 0 (excluded)
        makeRead({ name: "*", cigar: "3M1I20M", mapq: 255 }, 1), // ordinal 1
        makeRead({ name: "", cigar: "3M2I20M", mapq: 255 }, 2), // ordinal 2
        makeRead({ name: "same", flag: 64, cigar: "3M3I20M" }, 3), // read1
        makeRead({ name: "same", flag: 128, cigar: "3M4I20M" }, 4), // read2
        makeRead({ name: "same", flag: 64, cigar: "3M5I20M" }, 5), // exact tie with ordinal 3 -> ordinal 3 wins
    ];
    const anonRes = await RPAnalyze(anonReads, { lo: 10, hi: 50, minIns: 1, seed: 0 });
    assert.ok(anonRes.warnings.some((w) => w.includes("Unnamed reads")));
    assert.ok(anonRes.warnings.some((w) => w.includes("MAPQ 255")));
    const expectedAnon = [
        { ins: 1, key: "0\x00rg1\x00\x001\x000", ord: 1 },
        { ins: 2, key: "0\x00rg1\x00\x002\x000", ord: 2 },
        { ins: 3, key: "0\x00rg1\x00same\x0064", ord: 3 },
        { ins: 4, key: "0\x00rg1\x00same\x00128", ord: 4 },
        { ins: 5, key: "0\x00rg1\x00same\x0064", ord: 5 },
    ]
        .map((x) => ({ ...x, digest: crypto.createHash("sha256").update(x.key, "utf8").digest() }))
        .sort((a, b) => Buffer.compare(a.digest, b.digest) || a.ord - b.ord)
        .map((x) => x.ins);
    assert.deepEqual(insOrder(anonRes), expectedAnon);
});

test("automatic unphased cap, all-reads limits and HP/PS grouping", async () => {
    const reads = [];
    for (let i = 0; i < 60; i++) reads.push(makeRead({ hp: 1, ps: 10 }, reads.length));
    for (let i = 0; i < 60; i++) reads.push(makeRead({ hp: 2, ps: 10 }, reads.length));
    for (let i = 0; i < 80; i++) reads.push(makeRead({ hp: 0, ps: 999 }, reads.length)); // stray PS ignored for HP0
    reads.push(makeRead({ hp: 3, ps: 10 }, reads.length)); // invalid HP -> unphased + warning
    reads.push(makeRead({ hp: 0, mapq: 19 }, reads.length));

    const res = await RPAnalyze(reads, { lo: 10, hi: 50 });
    assert.deepEqual(res.eligible, { 0: 81, 1: 60, 2: 60 });
    assert.deepEqual(res.shown, { 0: 10, 1: 45, 2: 45 });
    assert.deepEqual(res.depth, new Array(40).fill(201));
    assert.deepEqual(
        displayed(res).map((r) => r.hp),
        [].concat(new Array(45).fill(1), new Array(45).fill(2), new Array(10).fill(0))
    );
    assert.ok(res.rows.filter((r) => r.hp === 0).every((r) => r.ps === null));
    assert.ok(res.warnings.some((w) => w.includes("unrecognized HP")));

    // all: true displays every eligible row when within 500/500/1000 limits.
    const full = await RPAnalyze(reads, { lo: 10, hi: 50, perHp: 2, unphased: 0, all: true });
    assert.deepEqual(full.shown, full.eligible);
    assert.ok(full.rows.every((r) => r.display > 0));

    // all: true caps at 500 per HP (so caller can detect rows.every(r => r.display) is false).
    const overLimit = Array.from({ length: 501 }, (_, i) => makeRead({ hp: 1, ps: 10 }, i));
    const capped = await RPAnalyze(overLimit, { lo: 10, hi: 50, all: true });
    assert.equal(capped.eligible[1], 501);
    assert.equal(capped.shown[1], 500);
    assert.equal(capped.rows.every((r) => r.display > 0), false);
});

test("target classification matches all ReadPlate classes, anchors, tolerance and 1-bp targets", async () => {
    // Target [15, 18) with tolerance=1, anchor=2.
    const reads = [
        makeRead({ cigar: "3M", start: 10 }, 0), // outside
        makeRead({ cigar: "7M", start: 10 }, 1), // partial
        makeRead({ cigar: "5M3D5M", start: 10 }, 2), // exact
        makeRead({ cigar: "5M3D1M", start: 10 }, 3), // unanchored
        makeRead({ cigar: "6M2D5M", start: 10 }, 4), // near (diff=1 <= tol=1)
        makeRead({ cigar: "5M6D5M", start: 10 }, 5), // other (diff=3 > tol=1)
        makeRead({ cigar: "5M3N5M", start: 10 }, 6), // skip
        makeRead({ cigar: "5M1D1M1D5M", start: 10 }, 7), // complex (2 dels)
        makeRead({ cigar: "15M", start: 10 }, 8), // continuous
        makeRead({ cigar: "12M", start: 20 }, 9), // outside
    ];
    const res = await RPAnalyze(reads, { lo: 10, hi: 25, target: [15, 18], tolerance: 1, anchor: 2 });
    assert.deepEqual(
        res.rows.map((r) => r.targetClass),
        ["outside", "partial", "exact", "unanchored", "near", "other", "skip", "complex", "continuous", "outside"]
    );

    // Insertions at actual or requested breakpoints, with and without anchor=1.
    const insCases = [
        ["5M4D5M", "exact", "exact"],
        ["5M2D8M", "near", "near"],
        ["5M2I4D5M", "complex", "unanchored"],
        ["5M4D2I5M", "complex", "unanchored"],
        ["6M1I3D8M", "complex", "unanchored"],
        ["5M3D1I8M", "complex", "unanchored"],
        ["4M1I5D8M", "complex", "unanchored"],
        ["5M5D1I7M", "complex", "unanchored"],
        ["5M1I1M3D5M", "complex", "complex"],
        ["5M3D1M1I5M", "complex", "complex"],
        ["5M2D1M20I5M", "complex", "complex"],
        ["4M1I1M4D1M1I4M", "exact", "exact"],
    ];
    const insReads = insCases.map(([cigar], i) => makeRead({ cigar, start: 10, hp: 1, ps: 100 }, i));
    for (const anchor of [0, 1]) {
        for (const [lo, hi] of [
            [15, 19],
            [10, 27],
        ]) {
            const out = await RPAnalyze(insReads, {
                lo,
                hi,
                target: [15, 19],
                tolerance: 2,
                anchor,
                minIns: 100,
            });
            assert.deepEqual(
                out.rows.map((r) => r.targetClass),
                insCases.map((c) => c[anchor + 1]),
                `anchor=${anchor} window=${lo}-${hi}`
            );
        }
    }

    // Small indels of real reads do not hide a target of at least 40 bases.
    const noiseCases = {
        "200M": "continuous",
        "120M1I80M": "continuous",
        "110M1D10M2D20M1I60M": "continuous",
        "120M19D61M": "continuous",
        "120M20D60M": "other",
        "120M20I80M": "complex",
        "100M60D40M": "exact",
        "100M3I60D40M": "exact",
        "100M20I60D40M": "complex",
        "100M3D2M55D40M": "other",
        "100M15D5M15D65M": "complex",
    };
    const noisy = Object.keys(noiseCases).map((cigar, i) => makeRead({ cigar, start: 10, hp: 1, ps: 100 }, i));
    const noise = await RPAnalyze(noisy, { lo: 100, hi: 200, target: [110, 170], minIns: 100 });
    assert.deepEqual(
        noise.rows.map((r) => r.targetClass),
        Object.values(noiseCases)
    );
    const shortTarget = await RPAnalyze([noisy[1]], { lo: 100, hi: 200, target: [110, 149], minIns: 100 });
    assert.equal(shortTarget.rows[0].targetClass, "complex");

    // Padding and mixed M/=/X operations at flanks outside display window.
    const flankReads = [
        "5M2I3D5M",
        "5M3D2I5M",
        "5M1P3D5M",
        "5M3D1P5M",
        "3M1=1X3D1X1=3M",
        "2M1I3M3D3M2I2M",
    ].map((cigar, i) => makeRead({ cigar, start: 10, hp: 1, ps: 123 }, i));
    const plainFlank = await RPAnalyze(flankReads, { lo: 15, hi: 18, target: [15, 18], anchor: 0 });
    assert.deepEqual(
        plainFlank.rows.map((r) => r.targetClass),
        ["complex", "complex", "exact", "exact", "exact", "exact"]
    );
    const strictFlank = await RPAnalyze(flankReads, { lo: 15, hi: 18, target: [15, 18], anchor: 3 });
    assert.deepEqual(
        strictFlank.rows.map((r) => r.targetClass),
        ["unanchored", "unanchored", "unanchored", "unanchored", "exact", "exact"]
    );

    // One-base target [15, 16) has two insertion boundaries.
    const oneBaseReads = ["5M1I1D5M", "5M1D1I5M", "5M1I6M", "6M1I5M", "5M1D5M", "11M"].map((cigar, i) =>
        makeRead({ cigar, start: 10, hp: 1, ps: 1 }, i)
    );
    for (const [anchor, expectedBad] of [
        [0, "complex"],
        [1, "unanchored"],
    ]) {
        const out = await RPAnalyze(oneBaseReads, { lo: 15, hi: 16, target: [15, 16], anchor });
        assert.deepEqual(
            out.rows.map((r) => r.targetClass),
            [expectedBad, expectedBad, expectedBad, expectedBad, "exact", "continuous"]
        );
        assert.deepEqual(out.depth, [3]);
    }
});

test("sampling audit: omissions, shifts, soft-clip edge projections, deduplication and PS scopes", async () => {
    // Outward-facing clips at window edges do not enter audit; widening by 1 bp catches both.
    const edgeReads = [
        makeRead({ start: 100, cigar: "50M", hp: 1, ps: 5001 }, 0),
        makeRead({ start: 100, cigar: "50S50M", hp: 0 }, 1),
        makeRead({ start: 100, cigar: "50S50M", hp: 0 }, 2),
        makeRead({ start: 100, cigar: "50M50S", hp: 0 }, 3),
        makeRead({ start: 100, cigar: "50M50S", hp: 0 }, 4),
    ];
    const tight = await RPAnalyze(edgeReads, { lo: 100, hi: 150, unphased: 0 });
    assert.deepEqual(tight.flags, []);
    const wide = await RPAnalyze(edgeReads, { lo: 99, hi: 151, unphased: 0, clips: false });
    assert.equal(wide.flags.length, 2);
    assert.deepEqual(
        wide.flags.map((f) => [f.kind, f.after, f.length, f.side, f.full, f.eligible, f.selected, f.shown, f.delta_pp, f.reason]),
        [
            ["S", 100, 50, "left", 2, 4, 0, 0, null, "omitted"],
            ["S", 150, 50, "right", 2, 4, 0, 0, null, "omitted"],
        ]
    );

    // Omitted D, N, I, S across hidden HP0 group with 1-based coordinates.
    const omitReads = [
        makeRead({ hp: 1, ps: 1, cigar: "40M", start: 10 }, 0),
        ...["5M20D8M", "5M20N8M", "5M8I8M", "9S15M", "5M20D8M", "5M20N8M", "5M8I8M", "9S15M"].map((cigar, i) =>
            makeRead({ hp: 0, cigar, start: 10 }, i + 1)
        ),
    ];
    const omitRes = await RPAnalyze(omitReads, { lo: 7, hi: 24, unphased: 0, minClip: 5 });
    assert.equal(omitRes.flags.length, 4);
    const byKind = Object.fromEntries(omitRes.flags.map((f) => [f.kind, f]));
    assert.equal(byKind.D.start, 16);
    assert.equal(byKind.D.end, 35);
    assert.equal(byKind.N.start, 16);
    assert.equal(byKind.N.end, 35);
    assert.equal(byKind.I.after, 15);
    assert.equal(byKind.I.length, 8);
    assert.equal(byKind.S.after, 10);
    assert.equal(byKind.S.length, 9);
    assert.equal(byKind.S.side, "left");
    assert.ok(omitRes.warnings.some((w) => w.includes("lost every row")));

    // Inclusive 10 pp cutoff: exact 10.0 pp triggers shift; 9.09 pp does not.
    const cutoffReads = Array.from({ length: 10 }, (_, i) =>
        makeRead({ name: "c" + i, rg: "", start: 10, cigar: i < 5 ? "5M3D10M" : "18M", hp: 1, ps: 1 }, i)
    );
    let exactTenSeed = null;
    for (let s = 0; s < 50; s++) {
        const probe = await RPAnalyze(cutoffReads, { lo: 0, hi: 50, perHp: 5, seed: s, target: [15, 18] });
        const selExact = probe.rows.filter((r) => r.display > 0 && r.targetClass === "exact").length;
        if (selExact === 2) {
            exactTenSeed = s;
            assert.equal(probe.flags.length, 1);
            assert.equal(probe.flags[0].kind, "target");
            assert.equal(probe.flags[0].reason, "shift");
            assert.equal(probe.flags[0].delta_pp, -10);
            break;
        }
    }
    assert.notEqual(exactTenSeed, null, "Expected a seed yielding 2/5 exact (exact -10 pp shift)");

    // 11 eligible, 5 exact (45.45%), 2/5 shown (40%): delta = -5.45 pp (< 10 pp) -> no shift flag.
    const belowCutoff = cutoffReads.concat([
        makeRead({ name: "c10", rg: "", start: 10, cigar: "18M", hp: 1, ps: 1 }, 10),
    ]);
    for (let s = 0; s < 50; s++) {
        const probe = await RPAnalyze(belowCutoff, { lo: 0, hi: 50, perHp: 5, seed: s, target: [15, 18] });
        const selExact = probe.rows.filter((r) => r.display > 0 && r.targetClass === "exact").length;
        if (selExact === 2) {
            assert.deepEqual(probe.flags, []);
            break;
        }
    }

    // Duplicate identical operations on one alignment count once per alignment.
    const dupOps = Array.from({ length: 10 }, (_, i) => makeRead({ hp: 1, ps: 1, cigar: "40M", start: 10 }, i));
    const probeFirst = await RPAnalyze(dupOps, { lo: 0, hi: 60, perHp: 1 });
    const firstIdx = probeFirst.rows.findIndex((r) => r.display === 1);
    dupOps[firstIdx] = makeRead({ hp: 1, ps: 1, cigar: "5S5M6I6I5M", start: 10 }, firstIdx);
    const dupRes = await RPAnalyze(dupOps, { lo: 0, hi: 60, perHp: 1, minClip: 5 });
    assert.equal(dupRes.flags.length, 2);
    for (const f of dupRes.flags) {
        assert.equal(f.full, 1);
        assert.equal(f.selected, 1);
        assert.equal(f.delta_pp, 90);
        assert.equal(f.reason, "shift");
    }

    // Opposing within-phase-set shifts survive equal pooled totals (exact parity with test_ps_sampling.py).
    const psReads = Array.from({ length: 40 }, (_, i) =>
        makeRead(
            {
                name: "r" + i,
                rg: "",
                start: 10,
                cigar: i % 20 < 10 ? "5M3D10M" : "18M",
                hp: 1,
                ps: i < 20 ? 100 : 200,
            },
            i
        )
    );
    const psRes = await RPAnalyze(psReads, { lo: 0, hi: 50, perHp: 4, seed: 7, target: [15, 18] });
    assert.equal(psRes.flags.length, 2);
    assert.deepEqual(
        psRes.flags.map((f) => [f.kind, f.ps, f.full, f.eligible, f.selected, f.shown, f.delta_pp, f.reason]),
        [
            ["target", "P2", 10, 20, 0, 2, -50, "omitted"],
            ["target", "P1", 10, 20, 2, 2, 50, "shift"],
        ]
    );

    const psRes81 = await RPAnalyze(psReads, { lo: 0, hi: 50, perHp: 4, seed: 81, target: [15, 18] });
    const byPs = Object.fromEntries(psRes81.flags.map((f) => [f.ps, f]));
    assert.deepEqual([byPs.P1.selected, byPs.P1.shown, byPs.P1.delta_pp], [1, 1, 50]);
    assert.deepEqual([byPs.P2.selected, byPs.P2.shown, byPs.P2.delta_pp], [1, 3, -16.67]);

    // Overlap denominator vs window denominator remain distinct (generic D not suppressed).
    const distinctDenomReads = Array.from({ length: 40 }, (_, i) =>
        makeRead(
            {
                name: "r" + i,
                rg: "",
                start: 10,
                cigar: i % 20 < 10 ? "5M3D10M" : "4M",
                hp: 1,
                ps: i < 20 ? 100 : 200,
            },
            i
        )
    );
    const distinctRes = await RPAnalyze(distinctDenomReads, { lo: 0, hi: 50, perHp: 4, seed: 7, target: [15, 18] });
    const keys = new Set(distinctRes.flags.map((f) => f.kind + ":" + f.ps));
    assert.deepEqual(keys, new Set(["target:P2", "D:P1", "D:P2"]));
    const namedTarget = distinctRes.flags.find((f) => f.kind === "target");
    assert.deepEqual([namedTarget.eligible, namedTarget.shown, namedTarget.delta_pp], [10, 0, null]);

    // Single PS (including PS=0) and unphased reads do NOT create PS-scoped flags.
    const singlePsReads = Array.from({ length: 20 }, (_, i) =>
        makeRead({ name: "z" + i, start: 10, cigar: i < 10 ? "5M3D10M" : "18M", hp: 1, ps: 0 }, i)
    );
    const singlePsRes = await RPAnalyze(singlePsReads, { lo: 0, hi: 50, perHp: 2, seed: 0, target: [15, 18] });
    assert.ok(singlePsRes.rows.every((r) => r.ps === 0));
    assert.ok(singlePsRes.flags.every((f) => !Object.hasOwn(f, "ps")));
    assert.ok(!singlePsRes.warnings.some((w) => w.includes("no PS")));

    // Exact parity with test_ps_sampling.py missing PS + string PS with balanced pooled total.
    const missingPsReads = Array.from({ length: 40 }, (_, i) =>
        makeRead(
            {
                name: "r" + i,
                rg: "",
                start: 10,
                cigar: i % 20 < 10 ? "5M8I13M" : "18M",
                hp: 1,
                ps: i < 20 ? "private_ps_token" : null,
            },
            i
        )
    );
    const missingPsRes = await RPAnalyze(missingPsReads, { lo: 0, hi: 50, perHp: 4, seed: 7 });
    assert.deepEqual(new Set(missingPsRes.flags.map((f) => f.ps)), new Set(["P1", "?"]));
    assert.ok(missingPsRes.flags.every((f) => f.kind === "I" && f.after === 15 && f.length === 8));
    assert.equal(JSON.stringify(missingPsRes).includes("private_ps_token"), false);

    // Private read names, RG, sequence, quality and string PS tags never leak into result.
    const secretPsReads = Array.from({ length: 40 }, (_, i) =>
        makeRead(
            {
                name: "secret_read_" + i,
                rg: "secret_rg",
                start: 10,
                cigar: i % 20 < 10 ? "5M8I13M" : "18M",
                hp: 1,
                ps: i < 20 ? "private_ps_token" : null,
            },
            i
        )
    );
    const secretRes = await RPAnalyze(secretPsReads, { lo: 0, hi: 50, perHp: 4, seed: 7 });
    const dumped = JSON.stringify(secretRes);
    for (const secret of ["secret_read_", "secret_rg", "private_ps_token", "AAAA"]) {
        assert.equal(dumped.includes(secret), false, "Secret leaked in result: " + secret);
    }
    assert.deepEqual(
        new Set(secretRes.flags.filter((f) => Object.hasOwn(f, "ps")).map((f) => f.ps)),
        new Set(["P1", "?"])
    );
    assert.ok(secretRes.rows.every((r) => r.ps === null));
});

test("all sampling flags are returned untruncated and overflow sets incomplete warning", async () => {
    // 30 distinct omitted singletons -> all 30 returned (no 25-item truncation).
    const many = [makeRead({ hp: 1, ps: 1, cigar: "50M", start: 0 }, 0)];
    for (let i = 1; i <= 30; i++) {
        many.push(makeRead({ hp: 0, cigar: `${i}M5I${50 - i}M`, start: 0 }, i));
    }
    const allFlagsRes = await RPAnalyze(many, { lo: 0, hi: 50, unphased: 0, minIns: 5 });
    assert.equal(allFlagsRes.flags.length, 30);

    // >4,096 distinct signatures triggers overflow warning while target flag still survives.
    const overflowReads = [makeRead({ hp: 1, ps: 1, cigar: "20M", start: 0 }, 0)];
    let idx = 1;
    for (let pos = 1; pos <= 65 && idx <= 4100; pos++) {
        for (let len = 5; len <= 70 && idx <= 4100; len++) {
            overflowReads.push(makeRead({ hp: 0, cigar: `${pos}M${len}I10M`, start: 0 }, idx++));
        }
    }
    overflowReads.push(makeRead({ hp: 0, cigar: "5M3D15M", start: 0 }, idx++));
    const overRes = await RPAnalyze(overflowReads, {
        lo: 0,
        hi: 100,
        target: [5, 8],
        unphased: 0,
        minIns: 5,
    });
    assert.ok(overRes.warnings.some((w) => w.includes("4,096")));
    assert.equal(overRes.flags[0].kind, "target");
    assert.equal(overRes.flags[0].reason, "omitted");
    assert.equal(overRes.flags[0].start, 6);
    assert.equal(overRes.flags[0].end, 8);
});

test("empty input, all-excluded reads and invalid options behave cleanly", async () => {
    const empty = await RPAnalyze([], { lo: 0, hi: 10, reference: null });
    assertContract(empty, 10);
    assert.deepEqual(empty.rows, []);
    assert.deepEqual(empty.depth, new Array(10).fill(0));
    assert.deepEqual(empty.eligible, { 0: 0, 1: 0, 2: 0 });
    assert.deepEqual(empty.shown, { 0: 0, 1: 0, 2: 0 });
    assert.deepEqual(empty.flags, []);

    const allExcl = await RPAnalyze([makeRead({ mapq: 5 }), makeRead({ flag: 256 })], { lo: 10, hi: 20, mapq: 20 });
    assert.equal(allExcl.rows.length, 0);
    assert.equal(allExcl.excluded.low_mapq, 1);
    assert.equal(allExcl.excluded.secondary, 1);

    const badOptions = [
        { lo: -1, hi: 10 },
        { lo: 10, hi: 10 },
        { lo: 0, hi: 100001 },
        { lo: 10, hi: 20, target: [9, 15] },
        { lo: 10, hi: 20, target: [15, 15] },
        { lo: 10, hi: 20, target: [15, 21] },
        { lo: 10, hi: 20, perHp: 0 },
        { lo: 10, hi: 20, perHp: 501 },
        { lo: 10, hi: 20, unphased: 1001 },
        { lo: 10, hi: 20, mapq: 256 },
        { lo: 10, hi: 20, minBaseq: 255 },
        { lo: 10, hi: 20, minClip: 0 },
        { lo: 10, hi: 20, minIns: 0 },
        { lo: 10, hi: 20, reference: "AAA" },
    ];
    for (const bad of badOptions) {
        await assert.rejects(() => RPAnalyze([], bad), Error);
    }
});

test("bundled synthetic examples match CLI report.json, depth.tsv, mismatches.tsv and sampling.tsv", async () => {
    const bamJsPath = path.join(ROOT, "web", "bam.js");
    require(bamJsPath);
    const RPBam = globalThis.RPBam;

    const readFastaWindow = (fastaPath, contig, lo, hi) => {
        const lines = fs.readFileSync(fastaPath, "utf8").split(/\r?\n/);
        let inside = false;
        let seq = "";
        for (const line of lines) {
            if (line.startsWith(">")) {
                inside = line.slice(1).split(/\s+/)[0] === contig;
            } else if (inside) {
                seq += line.trim();
            }
        }
        return seq.slice(lo, hi).toUpperCase();
    };

    const loadBlob = (p) => new Blob([fs.readFileSync(p)]);
    const demoDir = path.join(ROOT, "examples", "data");
    const refPath = path.join(demoDir, "reference.fa");

    const panels = [
        { name: "del64", bam: "demo.bam", contig: "syn1", lo: 1000, hi: 1360, target: [1156, 1220] },
        { name: "del4", bam: "demo.bam", contig: "syn1", lo: 3000, hi: 3096, target: [3051, 3055] },
        { name: "clips", bam: "demo.bam", contig: "syn1", lo: 5000, hi: 5420, target: null },
        { name: "unphased", bam: "untagged.bam", contig: "syn1", lo: 5000, hi: 5420, target: null },
    ];

    for (const panel of panels) {
        const bam = await RPBam.open(
            loadBlob(path.join(demoDir, panel.bam)),
            loadBlob(path.join(demoDir, panel.bam + ".bai"))
        );
        const reads = await bam.fetch(panel.contig, panel.lo, panel.hi);
        const settings = JSON.parse(
            fs.readFileSync(path.join(ROOT, "examples", panel.name, "settings.json"), "utf8")
        );
        const report = JSON.parse(
            fs.readFileSync(path.join(ROOT, "examples", panel.name, "report.json"), "utf8")
        );
        const depthLines = fs
            .readFileSync(path.join(ROOT, "examples", panel.name, "depth.tsv"), "utf8")
            .trim()
            .split(/\r?\n/)
            .slice(1);
        const expectedDepth = depthLines.map((line) => {
            const cols = line.split("\t");
            return Number(cols[cols.length - 1]);
        });
        const samplingLines = fs
            .readFileSync(path.join(ROOT, "examples", panel.name, "sampling.tsv"), "utf8")
            .trim()
            .split(/\r?\n/)
            .slice(1);
        const mmLines = fs
            .readFileSync(path.join(ROOT, "examples", panel.name, "mismatches.tsv"), "utf8")
            .trim()
            .split(/\r?\n/)
            .slice(1);
        const expectedSitePos = new Set(mmLines.map((line) => Number(line.split("\t")[1]) - 1));

        const res = await RPAnalyze(reads, {
            lo: panel.lo,
            hi: panel.hi,
            target: panel.target,
            mapq: settings.mapq,
            seed: settings.seed,
            perHp: settings.per_hp,
            unphased: settings.unphased,
            anchor: settings.anchor,
            tolerance: settings.tolerance,
            minClip: settings.min_clip,
            minIns: settings.min_ins,
            minBaseq: settings.min_baseq,
            minDepth: settings.min_depth,
            minAlt: settings.min_alt,
            minFraction: settings.min_fraction,
            reference: readFastaWindow(refPath, panel.contig, panel.lo, panel.hi),
            all: settings.all_reads,
        });

        assertContract(res, panel.hi - panel.lo);
        assert.deepEqual(res.depth, expectedDepth, `${panel.name}: depth mismatch`);
        assert.deepEqual(
            { 1: res.eligible[1], 2: res.eligible[2], 0: res.eligible[0] },
            { 1: report.available["1"], 2: report.available["2"], 0: report.available["0"] },
            `${panel.name}: eligible mismatch`
        );
        assert.deepEqual(
            { 1: res.shown[1], 2: res.shown[2], 0: res.shown[0] },
            { 1: report.shown["1"], 2: report.shown["2"], 0: report.shown["0"] },
            `${panel.name}: shown mismatch`
        );
        assert.deepEqual(res.excluded, report.excluded, `${panel.name}: excluded mismatch`);

        // Target class counts (all eligible and displayed) match report.json exactly.
        if (panel.target) {
            const countsByHp = { 1: {}, 2: {}, 0: {} };
            const shownCountsByHp = { 1: {}, 2: {}, 0: {} };
            for (const row of res.rows) {
                if (row.targetClass !== "outside") {
                    countsByHp[row.hp][row.targetClass] = (countsByHp[row.hp][row.targetClass] || 0) + 1;
                    if (row.display > 0) {
                        shownCountsByHp[row.hp][row.targetClass] =
                            (shownCountsByHp[row.hp][row.targetClass] || 0) + 1;
                    }
                }
            }
            for (const hp of [1, 2, 0]) {
                const expectedFull = report.analysis.target.by_hp[String(hp)];
                const expectedShown = report.analysis.target.shown_by_hp[String(hp)];
                for (const cls of ["exact", "near", "other", "continuous", "skip", "partial", "complex", "unanchored"]) {
                    assert.equal(countsByHp[hp][cls] || 0, expectedFull[cls], `${panel.name} hp=${hp} full ${cls}`);
                    assert.equal(
                        shownCountsByHp[hp][cls] || 0,
                        expectedShown[cls],
                        `${panel.name} hp=${hp} shown ${cls}`
                    );
                }
            }
        }

        // Mismatch site positions across all eligible rows match mismatches.tsv.
        const actualSitePos = new Set();
        for (const row of res.rows) {
            for (const [pos] of row.mismatches) {
                actualSitePos.add(pos);
            }
        }
        assert.deepEqual(actualSitePos, expectedSitePos, `${panel.name}: mismatch sites`);

        // Sampling flags match every single row of sampling.tsv and top-25 priority flags match report.json!
        const parseTsvFlag = (line) => {
            const [reason, kind, hp, ps, start, end, after, length, side, full, eligible, selected, shown, delta] =
                line.split("\t");
            const obj = {
                kind,
                hp: Number(hp),
                length: Number(length),
                full: Number(full),
                eligible: Number(eligible),
                selected: Number(selected),
                shown: Number(shown),
                delta_pp: delta === "" ? null : Number(delta),
                reason,
            };
            if (start !== "") obj.start = Number(start);
            if (end !== "") obj.end = Number(end);
            if (after !== "") obj.after = Number(after);
            if (side !== "") obj.side = side;
            if (ps !== "") obj.ps = ps;
            return obj;
        };
        const canon = (f) => JSON.stringify(Object.keys(f).sort().map((k) => [k, f[k]]));
        const expectedAllFlags = samplingLines.map(parseTsvFlag).map(canon).sort();
        const actualAllFlags = res.flags.map(canon).sort();
        assert.deepEqual(actualAllFlags, expectedAllFlags, `${panel.name}: all sampling.tsv rows`);
        assert.deepEqual(
            res.flags.slice(0, 25),
            report.analysis.sampling.flags,
            `${panel.name}: top-25 sampling flags`
        );
    }
});

test("N-masked windows and transient raw sequencing errors do not falsely trip the alignment-marks cap", async () => {
    // 30 reads across a 60 kb N-masked assembly gap inside a 100 kb window (1.8M A-vs-N bases, 0 real sites).
    const nRef = "A".repeat(20_000) + "N".repeat(60_000) + "C".repeat(20_000);
    const nSeq = "A".repeat(60_020);
    const nReads = Array.from({ length: 30 }, (_, i) =>
        makeRead({ start: 19_990, cigar: "60020M", seq: nSeq, qual: null, hp: i < 15 ? 1 : 2, ps: 1 }, i)
    );
    const nRes = await RPAnalyze(nReads, {
        lo: 0,
        hi: 100_000,
        reference: nRef,
        minDepth: 5,
        minAlt: 3,
        minFraction: 0.1,
        perHp: 5,
    });
    assert.equal(nRes.rows.length, 30);
    assert.equal(nRes.depth[20_000], 30);
    assert.equal(nRes.depth[0], 0);
    // Only the 10 C->A bases at [80000, 80010) are callable mismatch sites; all 60,000 N bases produce zero marks.
    const expectedTail = Array.from({ length: 10 }, (_, k) => [80_000 + k, "A"]);
    assert.ok(nRes.rows.every((r) => JSON.stringify(r.mismatches) === JSON.stringify(expectedTail)));

    // >1.1M transient single-read errors across 20 kb x 240 reads filter cleanly to 2 true SNP sites.
    const winLen = 20_000;
    const baseRef = "ACGT".repeat(winLen / 4);
    const altOf = { A: "T", C: "G", G: "A", T: "C" };
    const snps = [1000, 15000];
    const noisyReads = Array.from({ length: 240 }, (_, i) => {
        const hp = i < 120 ? 1 : 2;
        const arr = baseRef.split("");
        // ~4,800 scattered single-read errors per read (~1.15M raw mismatches total; <10% at any single site).
        for (let pos = i % 16; pos < winLen; pos += 4) {
            if ((pos + i) % 16 === 0) {
                arr[pos] = altOf[baseRef[pos]];
            }
        }
        for (const p of snps) {
            arr[p] = hp === 1 ? altOf[baseRef[p]] : baseRef[p];
        }
        return makeRead({ start: 0, cigar: `${winLen}M`, seq: arr.join(""), qual: null, hp, ps: 1 }, i);
    });
    const noisyRes = await RPAnalyze(noisyReads, {
        lo: 0,
        hi: winLen,
        reference: baseRef,
        minDepth: 20,
        minAlt: 15,
        minFraction: 0.25,
        perHp: 10,
    });
    const foundSites = [...new Set(noisyRes.rows.flatMap((r) => r.mismatches.map((m) => m[0])))].sort((a, b) => a - b);
    assert.deepEqual(foundSites, snps);
    assert.equal(
        noisyRes.rows.reduce((n, r) => n + r.mismatches.length, 0),
        240
    );

    // Genuine >1,000,000 retained mismatch marks after site filtering still fails explicitly.
    const denseRef = "A".repeat(10_000);
    const denseSeq = "T".repeat(10_000);
    const denseReads = Array.from({ length: 101 }, (_, i) =>
        makeRead({ start: 0, cigar: "10000M", seq: denseSeq, qual: null, hp: 1, ps: 1 }, i)
    );
    await assert.rejects(
        () =>
            RPAnalyze(denseReads, {
                lo: 0,
                hi: 10_000,
                reference: denseRef,
                minDepth: 1,
                minAlt: 1,
                minFraction: 0.1,
            }),
        /Too many alignment marks/
    );
});

test("malformed read flag/mapq fail explicitly, string qual is treated as missing, and hp/ps edge values normalize", async () => {
    for (const badRead of [
        { ...makeRead(), flag: undefined },
        makeRead({ flag: NaN }),
        makeRead({ flag: -1 }),
        makeRead({ flag: 65536 }),
        makeRead({ flag: 1.5 }),
        { ...makeRead(), mapq: undefined },
        makeRead({ mapq: NaN }),
        makeRead({ mapq: -1 }),
        makeRead({ mapq: 256 }),
        makeRead({ mapq: "60" }),
    ]) {
        await assert.rejects(() => RPAnalyze([badRead], { lo: 10, hi: 30 }), /Invalid alignment (flag|MAPQ)/);
    }

    // String qual must not pass hasQual and silently fail every base comparison without warning.
    const strQualRes = await RPAnalyze(
        [
            makeRead({ start: 10, cigar: "4M", seq: "TTTT", qual: "IIII" }, 0),
            makeRead({ start: 10, cigar: "4M", seq: "TTTT", qual: new Uint8Array([30, 30, 30, 30]) }, 1),
        ],
        { lo: 10, hi: 14, reference: "AAAA", minBaseq: 10, minDepth: 1, minAlt: 1, minFraction: 0 }
    );
    assert.ok(strQualRes.warnings.some((w) => w.includes("1 reads excluded from base comparisons")));
    assert.deepEqual(strQualRes.rows[0].mismatches, []);
    assert.equal(strQualRes.rows[1].mismatches.length, 4);

    // -0 hp/ps normalize to +0; unsafe integer ps counts as missing PS; non-integer hp triggers invalidHp warning.
    const edgeTags = [
        makeRead({ start: 10, cigar: "10M", hp: -0, ps: 100 }, 0),
        makeRead({ start: 10, cigar: "10M", hp: 1, ps: -0 }, 1),
        makeRead({ start: 10, cigar: "10M", hp: 1, ps: Number.MAX_SAFE_INTEGER + 2 }, 2),
        makeRead({ start: 10, cigar: "10M", hp: "1", ps: 100 }, 3),
        makeRead({ start: 10, cigar: "10M", hp: true, ps: 100 }, 4),
        makeRead({ start: 10, cigar: "10M", hp: 1.5, ps: 100 }, 5),
        makeRead({ start: 10, cigar: "10M", hp: NaN, ps: 100 }, 6),
    ];
    const edgeRes = await RPAnalyze(edgeTags, { lo: 10, hi: 20, reference: null });
    assert.equal(Object.is(edgeRes.rows[0].hp, 0), true);
    assert.equal(Object.is(edgeRes.rows[1].ps, 0), true);
    assert.equal(edgeRes.rows[2].ps, null);
    assert.deepEqual(edgeRes.eligible, { 0: 5, 1: 2, 2: 0 });
    assert.ok(edgeRes.warnings.some((w) => w.includes("4 unrecognized HP tags")));
    assert.ok(edgeRes.warnings.some((w) => w.includes("1 HP alignments have no PS")));
});

test("full counts, pure D/N CIGARs, 19/20 unphased threshold, PS switch and audit edges", async () => {
    // 1. Pure D/N CIGARs, cropped deletion (never exact), and N vs D vs D+N target classification.
    const dnReads = [
        makeRead({ start: 10, cigar: "10D", seq: "", qual: null, hp: 1, ps: 1 }, 0),
        makeRead({ start: 10, cigar: "10N", seq: "", qual: null, hp: 1, ps: 1 }, 1),
        makeRead({ start: 10, cigar: "5S10D5S", hp: 1, ps: 1 }, 2),
        makeRead({ start: 10, cigar: "4I10D4I", hp: 1, ps: 1 }, 3),
        makeRead({ start: 10, cigar: "2P10D2P", seq: "", qual: null, hp: 1, ps: 1 }, 4),
        makeRead({ start: 10, cigar: "5D5N", seq: "", qual: null, hp: 1, ps: 1 }, 5),
    ];
    const dnAnchor0 = await RPAnalyze(dnReads, { lo: 5, hi: 25, target: [10, 20], anchor: 0, minClip: 5, minIns: 4 });
    assert.deepEqual(
        dnAnchor0.rows.map((r) => r.targetClass),
        ["exact", "skip", "exact", "complex", "exact", "complex"]
    );
    assert.deepEqual(dnAnchor0.depth, new Array(20).fill(0));
    const dnAnchor1 = await RPAnalyze(dnReads, { lo: 5, hi: 25, target: [10, 20], anchor: 1, minClip: 5, minIns: 4 });
    assert.deepEqual(
        dnAnchor1.rows.map((r) => r.targetClass),
        ["unanchored", "skip", "unanchored", "unanchored", "unanchored", "complex"]
    );
    // Cropped 4-bp window strictly inside the 10-bp deletion must classify as 'other', never 'exact'.
    const croppedDel = await RPAnalyze([dnReads[0]], { lo: 13, hi: 17, target: [13, 17] });
    assert.equal(croppedDel.rows[0].targetClass, "other");

    // 2. Automatic unphased cap switches at 19 vs 20 HP-tagged eligible reads when perHp < 5.
    for (const [nHp, expectedUnp] of [
        [19, 4],
        [20, 10],
    ]) {
        const capReads = [
            ...Array.from({ length: nHp }, (_, i) => makeRead({ hp: i % 2 === 0 ? 1 : 2, ps: 1 }, i)),
            ...Array.from({ length: 15 }, (_, i) => makeRead({ hp: 0 }, nHp + i)),
        ];
        const capRes = await RPAnalyze(capReads, { lo: 10, hi: 50, perHp: 2, unphased: null });
        assert.equal(capRes.shown[0], expectedUnp, `nHp=${nHp}`);
        assert.equal(capRes.shown[1], 2);
        assert.equal(capRes.shown[2], 2);
    }

    // 3. Full counts, depth, target classes and mismatch sites are invariant across seed, perHp, all and visual toggles.
    const invRef = "A".repeat(40);
    const invReads = Array.from({ length: 40 }, (_, i) => {
        const hp = i < 20 ? 1 : 2;
        const ps = i % 2 === 0 ? 100 : "100"; // int 100 vs string "100" must remain distinct blocks!
        const cigar = (hp === 1) === (ps === 100) ? "10S10M6D10M" : "10S26M";
        const qlen = inferQueryLength(cigar);
        const seq = "A".repeat(12) + "G" + "A".repeat(qlen - 13);
        return makeRead({ name: "inv_" + i, start: 10, cigar, seq, hp, ps }, i);
    });
    const base = await RPAnalyze(invReads, {
        lo: 5,
        hi: 45,
        target: [20, 26],
        reference: invRef,
        minDepth: 10,
        minAlt: 5,
        minFraction: 0.2,
        minClip: 10,
        perHp: 4,
        seed: 0,
    });
    assert.ok(base.warnings.some((w) => w.includes("Multiple phase sets")));
    for (const override of [
        { seed: 77, perHp: 2 },
        { seed: 99, all: true },
        { clips: false, insertions: false, perHp: 4, seed: 0 },
    ]) {
        const variant = await RPAnalyze(invReads, {
            lo: 5,
            hi: 45,
            target: [20, 26],
            reference: invRef,
            minDepth: 10,
            minAlt: 5,
            minFraction: 0.2,
            minClip: 10,
            perHp: 4,
            seed: 0,
            ...override,
        });
        assert.deepEqual(variant.eligible, base.eligible);
        assert.deepEqual(variant.depth, base.depth);
        assert.deepEqual(
            variant.rows.map((r) => r.targetClass),
            base.rows.map((r) => r.targetClass)
        );
        assert.deepEqual(
            variant.rows.map((r) => r.mismatches),
            base.rows.map((r) => r.mismatches)
        );
        if (override.clips === false) {
            assert.ok(variant.rows.every((r) => r.clips.length === 0));
            assert.deepEqual(variant.flags, base.flags);
        }
    }

    // 4. Target-vs-D deduplication keeps both flags when a complex read shares the target D (different numerators).
    const dedupReads = [
        ...Array.from({ length: 6 }, (_, i) => makeRead({ name: "ex_" + i, start: 10, cigar: "5M4D11M", hp: 1, ps: 1 }, i)),
        ...Array.from({ length: 4 }, (_, i) => makeRead({ name: "cx_" + i, start: 10, cigar: "5M1I4D11M", hp: 1, ps: 1 }, 6 + i)),
        ...Array.from({ length: 10 }, (_, i) => makeRead({ name: "ct_" + i, start: 10, cigar: "20M", hp: 1, ps: 1 }, 10 + i)),
    ];
    let verifiedDistinctNumerator = false;
    for (let s = 0; s < 20; s++) {
        const out = await RPAnalyze(dedupReads, { lo: 5, hi: 35, target: [15, 19], perHp: 4, seed: s, minIns: 1 });
        const hasTarget = out.flags.find((f) => f.kind === "target");
        const hasD = out.flags.find((f) => f.kind === "D" && f.start === 16 && f.end === 19);
        if (hasTarget && hasD) {
            assert.equal(hasTarget.full, 6);
            assert.equal(hasD.full, 10);
            assert.equal(out.flags[0].kind, "target");
            verifiedDistinctNumerator = true;
            break;
        }
    }
    assert.equal(verifiedDistinctNumerator, true);

    // 5. PS-scoped signature overflow alone sets the 4,096 incomplete warning when mixed PS exist.
    const psOvfReads = [];
    let ovIdx = 0;
    for (const ps of [100, 200]) {
        let added = 0;
        for (let pos = 1; pos <= 55 && added < 2100; pos++) {
            for (let len = 5; len <= 45 && added < 2100; len++) {
                psOvfReads.push(makeRead({ name: "ov_" + ovIdx++, start: 0, cigar: `${pos}M${len}I10M`, hp: 1, ps }, ovIdx));
                added += 1;
            }
        }
    }
    const psOvfRes = await RPAnalyze(psOvfReads, { lo: 0, hi: 100, perHp: 2, minIns: 5 });
    assert.ok(psOvfRes.warnings.some((w) => w.includes("4,096")));

});

test("sampling delta_pp matches Python binary64 rounding, including positive and negative ties", async () => {
    const options = { lo: 5, hi: 35, target: [15, 19], perHp: 32 };
    for (const [eligible, full, selected, expected] of [
        [125, 7, 5, 10.03],    // 10.025 rounds up after binary division
        [125, 118, 27, -10.03],
        [800, 44, 5, 10.12],   // exactly 10.125
        [800, 42, 5, 10.38],   // exactly 10.375
        [800, 756, 27, -10.12],
    ]) {
        const reads = Array.from({length: eligible}, (_, i) => makeRead({hp: 1, ps: 1, cigar: "20M"}, i));
        const {rows} = await RPAnalyze(reads, options);
        let hidden = full - selected;
        rows.forEach((row, i) => {
            if (row.display ? row.display <= selected : hidden-- > 0) {
                reads[i] = makeRead({hp: 1, ps: 1, cigar: "5M4D11M"}, i);
            }
        });
        const {flags} = await RPAnalyze(reads, options);
        assert.equal(flags.length, 1);
        assert.deepEqual([flags[0].full, flags[0].selected, flags[0].delta_pp], [full, selected, expected]);
    }
});

(async () => {
    let passed = 0;
    for (const { name, fn } of tests) {
        await fn();
        passed += 1;
        console.log("PASS", name);
    }
    console.log(`All ${passed} tests passed.`);
})().catch((err) => {
    console.error("FAIL", err);
    process.exitCode = 1;
});
