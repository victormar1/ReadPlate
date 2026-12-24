/* Print renderer checks. Synthetic data only. Run with: node --test tests/web_plot.cjs */
const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const file = path.join(__dirname, "..", "web", "plot.js");
const source = readFileSync(file, "utf8");
vm.runInThisContext(source, { filename: file });
const { RPPlot } = globalThis;

const row = (extra = {}) => ({
  hp: 1, ps: 7, start: 1000, end: 1100, blocks: [[1000, 1100]],
  clips: [], ins: [], dels: [], skips: [], mismatches: [], ...extra,
});
const panel = (extra = {}) => ({
  title: "Synthetic", contig: "chr1", lo: 1000, hi: 1100, depth: new Array(100).fill(10),
  rows: [row()], target: null, features: [], sites: [], ...extra,
});
const layer = (svg, name) => [...svg.matchAll(new RegExp(`<path data-layer="${name}"[^>]* d="([^"]*)"`, "g"))].map((m) => m[1]).join("");
const rects = (svg, name) =>
  [...layer(svg, name).matchAll(/M([\d.-]+) ([\d.-]+)h([\d.]+)v([\d.]+)h-[\d.]+z/g)].map((m) => m.slice(1).map(Number));
const segments = (svg, name) =>
  [...layer(svg, name).matchAll(/M([\d.-]+) ([\d.-]+)L([\d.-]+) ([\d.-]+)/g)].map((m) => m.slice(1).map(Number));
const texts = (svg, name) =>
  [...svg.matchAll(new RegExp(`<text data-layer="${name}"[^>]*>([^<]*)</text>`, "g"))].map((m) => m[1]);
/** Convert a page position back to a genomic boundary, using the full-width depth axis. */
const genome = (svg, at, lo = 1000, hi = 1100) => {
  const [[left, , right]] = segments(svg, "depth-axis");
  return lo + ((at - left) / (right - left)) * (hi - lo);
};
const near = (a, b, tolerance = 0.01) => assert.ok(Math.abs(a - b) <= tolerance, `${a} differs from ${b}`);
const code = (name) => (error) => error.code === name && error.message.startsWith("RPPlot: ");
const latin = (bytes) => Buffer.from(bytes).toString("latin1");

test("draws exact blocks, real gaps and 80% rows", () => {
  const svg = RPPlot.svg([panel({ rows: [row({ blocks: [[900, 1020], [1020, 1030], [1050, 1200]], dels: [[1030, 1050]] }), row()] })]);
  const reads = rects(svg, "reads-hp1");
  assert.equal(reads.length, 3); // The touching runs are joined and the gap stays open.
  const expected = [[1000, 1030], [1050, 1100], [1000, 1100]];
  reads.forEach(([x, , w], i) => {
    near(genome(svg, x), expected[i][0]);
    near(genome(svg, x + w), expected[i][1]);
  });
  near(reads[0][3] / (reads[2][1] - reads[0][1]), 0.8, 0.002);
  assert.match(svg, /data-layer="reads-hp1" fill="#1F77B4"/);
  assert.doesNotMatch(svg, /data-layer="reads-hp1"[^>]*stroke/);
});

test("clips every mark to the window and distinguishes them", () => {
  const svg = RPPlot.svg([panel({
    rows: [row({
      blocks: [[1010, 1040], [1060, 1090]], skips: [[1040, 1060]], clips: [[800, 1010], [1090, 1300]],
      ins: [[1020, 3], [1050, 9], [2000, 1]], mismatches: [[1039, "g"], [1050, "A"], [5000, "T"]],
    })],
  })]);
  const at = (name) => segments(svg, name).map(([a, , b]) => [genome(svg, a), genome(svg, b)]);
  near(at("skips")[0][0], 1040);
  near(at("skips")[0][1], 1060);
  near(at("clips")[0][0], 1000);
  near(at("clips")[1][1], 1100);
  assert.match(svg, /data-layer="clips"[^>]*stroke-dasharray/);
  assert.doesNotMatch(svg, /data-layer="skips"[^>]*stroke-dasharray/);
  // Marks reported inside the gap are not painted over it.
  assert.equal(rects(svg, "insertions").length, 1);
  assert.equal(rects(svg, "base-A").length, 0);
  const [[x, , w]] = rects(svg, "base-G");
  near(genome(svg, x), 1039);
  near(genome(svg, x + w), 1040);
  assert.deepEqual(texts(svg, "legend-label"), ["G", "Insertion", "Reference skip (N)", "Soft clip"]);
});

test("keeps the supplied depth, even without rows", () => {
  const depth = new Uint16Array(100).fill(1200);
  depth.fill(300, 40, 60);
  const svg = RPPlot.svg([panel({ depth, rows: [] })]);
  assert.deepEqual(texts(svg, "depth-max"), ["1,200×"]);
  assert.deepEqual(texts(svg, "empty"), ["No alignments"]);
  const points = [...layer(svg, "depth-line").matchAll(/[ML]([\d.]+) ([\d.]+)/g)].map((m) => [genome(svg, +m[1]), +m[2]]);
  assert.deepEqual(points.map((p) => Math.round(p[0])), [1000, 1040, 1040, 1060, 1060, 1100]);
  const base = segments(svg, "depth-axis")[0][1];
  near((base - points[2][1]) / (base - points[0][1]), 0.25, 0.001);
});

test("prints 1-based inclusive positions over the centre of each base", () => {
  const svg = RPPlot.svg([panel()]);
  assert.deepEqual(texts(svg, "locus"), ["chr1:1,001–1,100"]);
  const ticks = [...svg.matchAll(/data-layer="tick" x="([\d.]+)"[^>]*>([\d,]+)</g)];
  assert.ok(ticks.length >= 2);
  for (const [, x, label] of ticks) near(genome(svg, +x), Number(label.replace(/,/g, "")) - 0.5);
  for (const span of [1, 2, 3, 100000]) {
    const small = RPPlot.svg([panel({ hi: 1000 + span, depth: new Array(span).fill(1) })]);
    assert.ok(texts(small, "tick").length >= 1);
  }
});

test("draws target guides only at edges inside the window", () => {
  const inside = RPPlot.svg([panel({ target: [1030, 1050] })]);
  assert.deepEqual(segments(inside, "target-guides").map(([x]) => Math.round(genome(inside, x))), [1030, 1050]);
  assert.deepEqual(texts(inside, "target-label"), ["20 bp"]);
  assert.match(inside, /data-layer="target-guides"[^>]*stroke-dasharray/);
  assert.equal(segments(RPPlot.svg([panel({ target: [900, 1050] })]), "target-guides").length, 1);
  assert.equal(texts(RPPlot.svg([panel({ target: [10, 20] })]), "target-label").length, 0);
});

test("separates haplotypes by phase set only when there are several", () => {
  const one = RPPlot.svg([panel({ rows: [row(), row({ hp: 2 }), row({ hp: 0, ps: null })] })]);
  assert.deepEqual(texts(one, "group-label"), ["HP1", "HP2", "Unph."]);
  assert.deepEqual(texts(one, "phase-set"), []);
  assert.deepEqual(texts(one, "phase-note"), []);
  const many = RPPlot.svg([panel({ rows: [row(), row({ hp: 2 }), row({ ps: 9 }), row({ hp: 2, ps: null })] })]);
  assert.deepEqual(texts(many, "phase-set"), ["PS 7", "PS 7", "PS 9", "PS n/a"]);
  assert.deepEqual(texts(many, "phase-note"), ["HP labels are local to each phase set"]);
  assert.equal(segments(many, "phase-rules").length, 2);
  const narrow = RPPlot.svg([panel({ rows: [row(), row({ ps: 1234567890 })] })], { widthMm: 60 });
  assert.equal(texts(narrow, "phase-note").join(" "), "HP labels are local to each phase set");
  const none = RPPlot.svg([panel({ rows: [row({ ps: null })] })]);
  assert.deepEqual(texts(none, "phase-note"), ["Phase set unavailable"]);
});

test("reports labels that do not fit and keeps their marks", () => {
  const sites = Array.from({ length: 100 }, (_, i) => [1000 + i, `rs${i}`]);
  const svg = RPPlot.svg([panel({ sites, features: [[900, 1020, "Exon 1"], [1050, 1060, ""], [3000, 4000, "Far"]] })]);
  assert.equal(layer(svg, "sites").split("z").length - 1, 100);
  assert.equal(rects(svg, "features").length, 2);
  assert.deepEqual(texts(svg, "feature-label"), ["Exon 1"]);
  assert.deepEqual(texts(svg, "omitted-labels"), [`${100 - texts(svg, "site-label").length} labels omitted`]);
});

test("reports annotation marks that have no free lane", () => {
  // Seven nested features need seven lanes and four exist. Equal sites hide each other completely.
  const features = Array.from({ length: 7 }, (_, i) => [1000 + i * 5, 1100 - i * 5, ""]);
  const nested = RPPlot.svg([panel({ features })]);
  assert.equal(rects(nested, "features").length, 7);
  assert.deepEqual(texts(nested, "overlapped-marks"), ["3 marks overlap"]);
  const same = RPPlot.svg([panel({ sites: new Array(3).fill([1050, ""]) })]);
  assert.deepEqual(texts(same, "overlapped-marks"), ["1 mark overlaps"]);
  assert.deepEqual(texts(RPPlot.svg([panel({ features: features.slice(0, 4) })]), "overlapped-marks"), []);
  // A mark without a lane still occupies the one it is drawn in.
  const later = RPPlot.svg([panel({ features: [...new Array(4).fill([1000, 1020, ""]), [1010, 1090, ""], ...new Array(4).fill([1030, 1040, ""])] })]);
  assert.deepEqual(texts(later, "overlapped-marks"), ["2 marks overlap"]);
  // Both notes have their own line, even in the narrowest figure.
  const sites = Array.from({ length: 100 }, (_, i) => [1000 + i, `rs${i}`]);
  const both = RPPlot.svg([panel({ sites })], { widthMm: 60 });
  const at = (name) => Number(both.match(new RegExp(`data-layer="${name}" x="[\\d.]+" y="([\\d.]+)"`))[1]);
  assert.ok(at("overlapped-marks") - at("omitted-labels") >= 8);
});

test("keeps wide characters from other scripts inside the panel", () => {
  // Advances in thousandths of an em, read from Arial Bold and Segoe UI Emoji.
  for (const [char, advance] of [["\u0416", 904], ["\u0429", 1020], ["\u03a9", 802], ["\u{1f9ec}", 1373]]) {
    const svg = RPPlot.svg([panel({ title: char.repeat(40) })], { widthMm: 85 });
    const [[left, , right]] = segments(svg, "depth-axis");
    for (const line of texts(svg, "title")) {
      assert.ok(([...line].length * advance * 8.5) / 1000 <= right - left, `${char} overflows`);
    }
  }
});

test("keeps phase sets that only the hidden reads reveal", () => {
  const rows = [row(), row({ hp: 2 })];
  assert.deepEqual(texts(RPPlot.svg([panel({ rows, multiplePs: false })]), "phase-set"), []);
  const svg = RPPlot.svg([panel({ rows, multiplePs: true })]);
  assert.deepEqual(texts(svg, "phase-set"), ["PS 7", "PS 7"]);
  assert.deepEqual(texts(svg, "phase-note"), ["HP labels are local to each phase set"]);
});

test("keeps marks at the window edges inside the panel", () => {
  // The run ends exactly at lo in the first row and starts exactly at hi in the second.
  const outside = [row({ blocks: [[900, 1000]], ins: [[1000, 4]], clips: [[1000, 1000]] }), row({ blocks: [[1100, 1200]], ins: [[1100, 4]] })];
  const empty = RPPlot.svg([panel({ rows: outside })]);
  for (const name of ["reads-hp1", "insertions", "clips", "skips"]) assert.equal(layer(empty, name), "");
  const svg = RPPlot.svg([panel({
    rows: [row({
      blocks: [[900, 1010], [1090, 1200]], skips: [[1010, 1090]],
      ins: [[1000, 4], [1100, 4]], mismatches: [[999, "A"], [1000, "A"], [1099, "A"], [1100, "A"]],
    })],
  })]);
  const [[left, , right]] = segments(svg, "depth-axis");
  assert.equal(rects(svg, "base-A").length, 2);
  assert.equal(rects(svg, "insertions").length, 2);
  for (const [x, , w] of [...rects(svg, "insertions"), ...rects(svg, "base-A")]) {
    assert.ok(w > 0 && x >= left && x + w <= right + 0.001);
  }
});

test("escapes every untrusted name", () => {
  const evil = `</text><script>alert(1)</script>"'&`;
  const svg = RPPlot.svg([panel({ title: evil, contig: evil, features: [[1000, 1100, evil]], sites: [[1050, evil]] })]);
  assert.doesNotMatch(svg, /<script|<\/text><script/);
  assert.match(svg, /&lt;script&gt;alert\(1\)&lt;\/script&gt;&quot;&#39;&amp;/);
  assert.doesNotMatch(svg.replace('xmlns="http://www.w3.org/2000/svg"', ""), /https?:|href|url\(|<style| style=|<foreignObject|\son\w+=/i);
  const names = new Set([...svg.matchAll(/<\/?([a-zA-Z]+)/g)].map((m) => m[1]));
  assert.deepEqual([...names].sort(), ["g", "path", "rect", "svg", "text"]);
  const hidden = RPPlot.svg([panel({ title: "a\u0000b\u202ec\ud800d" })]);
  assert.deepEqual(texts(hidden, "title"), ["a\ufffdb\ufffdc\ufffdd"]);
});

test("changes the palette but not the geometry in dark mode", () => {
  const panels = [panel({ rows: [row(), row({ hp: 2 }), row({ hp: 0 })], target: [1030, 1050] })];
  const light = RPPlot.svg(panels);
  const dark = RPPlot.svg(panels, { dark: true });
  assert.match(dark, /<rect [^>]*fill="#14191C"/);
  assert.match(light, /<rect [^>]*fill="#FFFFFF"/);
  assert.match(light, /reads-hp2" fill="#E86825"/);
  const plain = (svg) => svg.replace(/#[0-9A-F]{6}/g, "#");
  assert.equal(plain(dark), plain(light));
  assert.deepEqual(RPPlot.pdf(panels, { dark: true }), RPPlot.pdf(panels));
});

test("lines up two columns and letters the panels", () => {
  const long = "A much longer synthetic title that needs a second line in a narrow column";
  const svg = RPPlot.svg([panel(), panel({ title: long, sites: [[1010, "A>G"]] }), panel()], { columns: 2 });
  assert.deepEqual(texts(svg, "letter"), ["A", "B", "C"]);
  const axes = segments(svg, "depth-axis");
  assert.equal(axes[0][1], axes[1][1]);
  assert.ok(axes[2][1] > axes[0][1]);
  assert.ok(axes[1][0] > axes[0][2]);
  assert.match(svg, /^<svg [^>]*width="180mm" height="[\d.]+mm" viewBox="0 0 510.236 [\d.]+"/);
});

test("writes a structurally valid PDF with the SVG geometry", () => {
  const panels = [panel({ title: "Étude (A) \\ µ – 5 €", rows: [row({ blocks: [[1000, 1030], [1050, 1100]] }), row({ hp: 2 })] })];
  const bytes = RPPlot.pdf(panels);
  assert.ok(bytes instanceof Uint8Array);
  const pdf = latin(bytes);
  assert.ok(pdf.startsWith("%PDF-1.4\n") && pdf.endsWith("%%EOF\n"));
  const start = Number(pdf.match(/startxref\n(\d+)/)[1]);
  assert.equal(pdf.slice(start, start + 4), "xref");
  const offsets = [...pdf.slice(start).matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
  assert.equal(offsets.length, 7);
  offsets.forEach((offset, i) => assert.ok(pdf.startsWith(`${i + 1} 0 obj\n`, offset)));
  const length = Number(pdf.match(/\/Length (\d+)/)[1]);
  assert.equal(pdf.indexOf("\nendstream") - (pdf.indexOf("stream\n") + 7), length);
  assert.doesNotMatch(pdf, /\/(Image|JavaScript|JS|URI|OpenAction)\b/);
  assert.ok(pdf.includes("(\\311tude \\(A\\) \\\\ \\265 \\226 5 \\200)"));
  for (const box of rects(RPPlot.svg(panels), "reads-hp1")) assert.ok(pdf.includes(`${box.join(" ")} re`));
});

test("refuses text that the PDF fonts cannot draw", () => {
  const panels = [panel({ title: "遺伝子" })];
  assert.ok(RPPlot.svg(panels).includes("遺伝子"));
  assert.throws(() => RPPlot.pdf(panels), code("UNSUPPORTED_TEXT"));
  assert.throws(() => RPPlot.pdf(panels), /U\+907A/);
});

test("rejects invalid input", () => {
  const cases = [
    [], [null], [panel({ lo: 1.5 })], [panel({ hi: 1000 })], [panel({ depth: [1] })],
    [panel({ depth: new Array(100).fill(NaN) })], [panel({ rows: [row({ hp: 3 })] })],
    [panel({ rows: [row({ blocks: [[5, 1]] })] })], [panel({ rows: [row({ blocks: [["1", 2]] })] })],
    [panel({ target: [5, 5] })], [panel({ title: {} })],
  ];
  for (const panels of cases) assert.throws(() => RPPlot.svg(panels), code("INVALID_INPUT"));
  for (const options of [{ widthMm: 10 }, { widthMm: "180" }, { columns: 3 }, { columns: 2, widthMm: 85 }]) {
    assert.throws(() => RPPlot.svg([panel()], options), code("INVALID_INPUT"));
  }
});

test("stops before the figure becomes too large", () => {
  const cases = [
    new Array(25).fill(panel()),
    [panel({ hi: 200000 })],
    [panel({ rows: new Array(2001).fill(row()) })],
    [panel({ title: "x".repeat(301) })],
    [panel({ rows: new Array(1000).fill(row({ blocks: new Array(700).fill([1000, 1001]) })) })],
  ];
  for (const panels of cases) assert.throws(() => RPPlot.svg(panels), code("LIMIT_EXCEEDED"));
});

test("simplifies only very dense depth and keeps its extremes", () => {
  const depth = Array.from({ length: 100000 }, (_, i) => 50 + (i % 7));
  depth[54321] = 500;
  const svg = RPPlot.svg([panel({ hi: 101000, depth })]);
  const [[left, base]] = segments(svg, "depth-axis");
  assert.ok(left > 0);
  const heights = [...layer(svg, "depth-line").matchAll(/[ML][\d.]+ ([\d.]+)/g)].map((m) => base - Number(m[1]));
  assert.ok(heights.length < 80000);
  near(Math.min(...heights) / Math.max(...heights), 0.1, 0.001);
});

test("is deterministic and leaves its input unchanged", () => {
  const freeze = (value) => {
    if (value && typeof value === "object") Object.values(value).forEach(freeze);
    return Object.freeze(value);
  };
  const panels = freeze([panel({ rows: [row({ blocks: [[1050, 1100], [1000, 1030]], ins: [[1080, 2], [1010, 1]] })] })]);
  assert.equal(RPPlot.svg(panels), RPPlot.svg(panels));
  assert.deepEqual(RPPlot.pdf(panels), RPPlot.pdf(panels));
});

test("runs offline as a strict script with one frozen global", () => {
  assert.doesNotMatch(source, /\b(eval|fetch|import|require|Function|XMLHttpRequest)\s*\(|\b(document|globalThis)\.|innerHTML/);
  const context = vm.createContext({});
  vm.runInContext(source, context);
  assert.deepEqual(Object.keys(context), ["RPPlot"]);
  assert.ok(Object.isFrozen(RPPlot));
  assert.deepEqual(Object.keys(RPPlot), ["svg", "pdf"]);
});
