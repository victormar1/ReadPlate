/* ReadPlate print figure. One display list in points feeds both the SVG and the PDF writer.
   Input coordinates are zero-based and half-open. Printed coordinates are 1-based and inclusive. */
(() => {
  "use strict";

  const LIMITS = {
    panels: 24,
    span: 100000,
    rows: 2000,
    marks: 600000,
    annotations: 20000,
    text: 300,
    height: 14400, // Largest page side that every PDF reader accepts, in points.
  };
  const PT_PER_MM = 72 / 25.4;
  const ROW_FILL = 0.8;
  const FONT = "Helvetica, Arial, 'Liberation Sans', sans-serif";
  const PAPER = {
    paper: "#FFFFFF",
    ink: "#1F2D3D",
    axis: "#596676",
    hp: ["#8D969F", "#1F77B4", "#E86825"],
    depth: "#CBD5E1",
    depthLine: "#64748B",
    feature: "#1C5CAB",
    site: "#00796B",
    guide: "#26323F",
    skip: "#63788C",
    clip: "#B2182B",
    note: "#874402",
    insertion: "#5B1A78",
    base: { A: "#0B7A43", C: "#10296B", G: "#FFD23F", T: "#A8002F", N: "#1B1B1B" },
  };
  const GRAPHITE = {
    paper: "#14191C",
    ink: "#E8EDF0",
    axis: "#9AA8B0",
    hp: ["#8E9BA3", "#4FB0FF", "#FF9A4D"],
    depth: "#34424B",
    depthLine: "#90A4B0",
    feature: "#7FB4FF",
    site: "#4CD3BE",
    guide: "#F4F7F9",
    skip: "#8CA0AC",
    clip: "#FF6B7A",
    note: "#FFC078",
    insertion: "#4A148C",
    base: { A: "#0B6B3A", C: "#0A2A8C", G: "#FFE45C", T: "#B0003A", N: "#101010" },
  };

  // Adobe advance widths for Windows-1252 codes 32 to 255, in thousandths of an em.
  const WIDTHS = [
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584 0 556 0 222 556 333 1000 556 556 333 1000 667 333 1000 0 611 0 0 222 222 333 333 350 556 1000 333 1000 500 333 944 0 500 667 278 333 556 556 556 556 260 556 333 737 370 556 584 333 737 333 400 584 333 333 333 556 537 278 333 333 365 556 834 834 834 611 667 667 667 667 667 667 1000 722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889 500 556 556 556 556 278 278 278 278 556 556 556 556 556 556 556 584 611 556 556 556 556 500 556 500",
    "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584 0 556 0 278 556 500 1000 556 556 333 1000 667 333 1000 0 611 0 0 278 278 500 500 350 556 1000 333 1000 556 333 944 0 500 667 278 333 556 556 556 556 280 556 333 737 370 556 584 333 737 333 400 584 333 333 333 611 556 278 333 333 365 556 834 834 834 611 722 722 722 722 722 722 1000 722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889 556 556 556 556 556 278 278 278 278 611 611 611 611 611 611 611 584 611 611 611 611 611 556 611 556",
  ].map((list) => list.split(" ").map(Number));
  // Codes 128 to 159. A space marks the five codes that Windows-1252 leaves undefined.
  const CP1252 = new Map(
    Array.from("\u20ac \u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152 \u017d  \u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153 \u017e\u0178")
      .map((char, i) => [char, 128 + i])
      .filter(([char]) => char !== " "),
  );

  const WIDE = /[\p{Extended_Pictographic}\p{Regional_Indicator}]/u;

  const fail = (Type, code, message) => {
    const error = new Type(`RPPlot: ${message}`);
    error.code = code;
    throw error;
  };
  const bad = (message) => fail(TypeError, "INVALID_INPUT", message);
  const tooMuch = (message) => fail(RangeError, "LIMIT_EXCEEDED", message);

  const byteOf = (char) => {
    const code = char.codePointAt(0);
    return (code >= 32 && code < 127) || (code >= 160 && code < 256) ? code : CP1252.get(char);
  };
  const textWidth = (text, size, bold) => {
    let total = 0;
    for (const char of text) {
      const byte = byteOf(char);
      // Other scripts are only drawn in SVG. Their width is a cautious estimate, wider for emoji.
      total += byte === undefined ? (WIDE.test(char) ? 1400 : 1050) : WIDTHS[bold ? 1 : 0][byte - 32];
    }
    return (total * size) / 1000;
  };
  const isList = (value) => Array.isArray(value) || (ArrayBuffer.isView(value) && !(value instanceof DataView));
  const integer = (value, name) => (Number.isSafeInteger(value) ? value : bad(`${name} must be an integer.`));
  const list = (value, name) =>
    value === undefined || value === null ? [] : isList(value) ? value : bad(`${name} must be an array.`);
  const grouped = (n) => String(n).replace(/\B(?=(\d{3})+$)/g, ",");

  /** Make untrusted text printable. Invisible or illegal characters become a visible mark. */
  function clean(value, name) {
    if (value === undefined || value === null) return "";
    if (typeof value !== "string" && typeof value !== "number") bad(`${name} must be text.`);
    const raw = String(value);
    if (raw.length > LIMITS.text) tooMuch(`${name} is longer than ${LIMITS.text} characters.`);
    return raw
      .normalize("NFC")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/(?![\u200c\u200d])[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Cn}]/gu, "\ufffd");
  }

  function wrap(text, size, bold, limit, name) {
    const lines = [];
    let line = "";
    for (const word of text.split(" ")) {
      const joined = line ? `${line} ${word}` : word;
      if (textWidth(joined, size, bold) <= limit) {
        line = joined;
        continue;
      }
      if (line) lines.push(line);
      line = "";
      for (const char of word) {
        if (line && textWidth(line + char, size, bold) > limit) {
          lines.push(line);
          line = "";
        }
        line += char;
      }
    }
    if (line) lines.push(line);
    if (lines.length > 3) tooMuch(`${name} does not fit on three lines. Shorten it or widen the figure.`);
    return lines;
  }

  function intervals(value, name) {
    const result = [];
    let sorted = true;
    for (const pair of list(value, name)) {
      if (!isList(pair)) bad(`${name} must contain [start, end] pairs.`);
      const a = integer(pair[0], name);
      const b = integer(pair[1], name);
      if (b < a) bad(`${name} contains an interval that ends before it starts.`);
      if (b === a) continue;
      if (result.length && a < result[result.length - 1][0]) sorted = false;
      result.push([a, b]);
    }
    return sorted ? result : result.sort((p, q) => p[0] - q[0]);
  }
  /** Join touching M, = and X runs, then keep the part inside the window. */
  function clipped(pairs, lo, hi, join) {
    const result = [];
    for (const [a, b] of pairs) {
      const last = result[result.length - 1];
      if (join && last && a <= last[1]) last[1] = Math.max(last[1], b);
      else result.push([a, b]);
    }
    return result.filter(([a, b]) => b > lo && a < hi).map(([a, b]) => [Math.max(a, lo), Math.min(b, hi)]);
  }
  function points(value, name, lo, hi, second) {
    const result = [];
    for (const item of list(value, name)) {
      if (!isList(item)) bad(`${name} must contain [position, value] pairs.`);
      const at = integer(item[0], name);
      if (at >= lo && at <= hi) result.push([at, second(item[1])]);
    }
    return result.sort((p, q) => p[0] - q[0]);
  }

  function readPanel(source, index, budget) {
    const where = `Panel ${index + 1}`;
    if (!source || typeof source !== "object") bad(`${where} must be an object.`);
    const lo = integer(source.lo, `${where} lo`);
    const hi = integer(source.hi, `${where} hi`);
    if (lo < 0 || hi <= lo) bad(`${where} needs 0 <= lo < hi.`);
    if (hi - lo > LIMITS.span) tooMuch(`${where} is wider than ${grouped(LIMITS.span)} bp.`);

    if (!isList(source.depth) || source.depth.length !== hi - lo) bad(`${where} needs one depth value per base.`);
    let peak = 0;
    for (const value of source.depth) {
      if (typeof value !== "number" || !Number.isFinite(value) || value < 0) bad(`${where} has an invalid depth.`);
      if (value > peak) peak = value;
    }

    let target = null;
    if (source.target !== undefined && source.target !== null) {
      [target] = intervals([source.target], `${where} target`);
      if (!target) bad(`${where} target is empty.`);
    }

    const rowsIn = list(source.rows, `${where} rows`);
    if (rowsIn.length > LIMITS.rows) tooMuch(`${where} has more than ${grouped(LIMITS.rows)} rows.`);
    const rows = Array.from(rowsIn, (row, i) => {
      const name = `${where} row ${i + 1}`;
      if (!row || typeof row !== "object") bad(`${name} must be an object.`);
      const hp = row.hp;
      if (hp !== 0 && hp !== 1 && hp !== 2) bad(`${name} hp must be 0, 1 or 2.`);
      const ps = row.ps === undefined || row.ps === null ? null : integer(row.ps, `${name} ps`);
      for (const key of ["blocks", "clips", "ins", "skips", "mismatches"]) {
        budget.marks += list(row[key], `${name} ${key}`).length;
      }
      if (budget.marks > LIMITS.marks) {
        tooMuch(`The figure has more than ${grouped(LIMITS.marks)} marks. Narrow the window or show fewer rows.`);
      }
      return {
        hp,
        ps,
        runs: clipped(intervals(row.blocks, `${name} blocks`), lo, hi, true),
        skips: clipped(intervals(row.skips, `${name} skips`), lo, hi, false),
        clips: clipped(intervals(row.clips, `${name} clips`), lo, hi, false),
        ins: points(row.ins, `${name} ins`, lo, hi, (n) =>
          integer(n, `${name} insertion length`) > 0 ? n : bad(`${name} has an empty insertion.`),
        ),
        mismatches: points(row.mismatches, `${name} mismatches`, lo, hi - 1, (base) => {
          if (typeof base !== "string") bad(`${name} mismatch base must be text.`);
          const letter = base.toUpperCase();
          return "ACGT".includes(letter) && letter.length === 1 ? letter : "N";
        }),
      };
    });

    // HP numbers are local to a phase set, so blocks are kept apart when there are several.
    const sets = new Set(rows.filter((row) => row.hp).map((row) => row.ps));
    const split = source.multiplePs === true || sets.size > 1;
    const groups = [];
    for (const row of rows) {
      const ps = split && row.hp ? row.ps : undefined;
      const last = groups[groups.length - 1];
      if (last && last.hp === row.hp && last.ps === ps) last.rows.push(row);
      else groups.push({ hp: row.hp, ps, rows: [row] });
    }
    for (const group of groups) {
      group.label = group.hp ? `HP${group.hp}` : "Unph.";
      group.detail = group.ps === undefined ? "" : group.ps === null ? "PS n/a" : `PS ${group.ps}`;
    }

    const annotations = (value, name, read) => {
      const items = list(value, name);
      if (items.length > LIMITS.annotations) tooMuch(`${name} has more than ${grouped(LIMITS.annotations)} items.`);
      const result = [];
      for (const item of items) {
        if (!isList(item)) bad(`${name} must contain arrays.`);
        const next = read(item);
        if (next.b > lo && next.a < hi) result.push({ ...next, a: Math.max(next.a, lo), b: Math.min(next.b, hi) });
      }
      return result.sort((p, q) => p.a - q.a || q.b - p.b);
    };
    const contig = clean(source.contig, `${where} contig`);
    return {
      lo,
      hi,
      depth: source.depth,
      peak,
      target: target && target[1] > lo && target[0] < hi ? target : null,
      groups,
      note: split
        ? "HP labels are local to each phase set"
        : sets.has(null)
          ? "Phase set unavailable"
          : "",
      title: clean(source.title, `${where} title`),
      locus: `${contig ? `${contig}:` : ""}${grouped(lo + 1)}\u2013${grouped(hi)}`,
      features: annotations(source.features, `${where} features`, (item) => {
        const a = integer(item[0], `${where} feature`);
        const b = integer(item[1], `${where} feature`);
        if (b < a) bad(`${where} has a feature that ends before it starts.`);
        return { a, b, label: clean(item[2], `${where} feature label`) };
      }),
      sites: annotations(source.sites, `${where} sites`, (item) => {
        const a = integer(item[0], `${where} site`);
        return { a, b: a + 1, label: clean(item[1], `${where} site label`) };
      }),
    };
  }

  /** Give each mark a lane. A label that cannot fit is dropped and counted, never overlapped.
      A mark without a free lane is still drawn, in the lane that clears first, and counted. */
  function pack(items, x, left, right, maxLanes, minimum) {
    const ends = [];
    let omitted = 0;
    let overlapped = 0;
    let labelled = false;
    const placed = items.map((item) => {
      const middle = (x(item.a) + x(item.b)) / 2;
      const half = Math.max(minimum, x(item.b) - x(item.a)) / 2;
      const text = item.label ? textWidth(item.label, 6, false) : 0;
      const start = Math.max(left, Math.min(middle - half, right - 2 * half));
      const stop = Math.min(right, start + 2 * half);
      const claim = (from, to, gap) => {
        let lane = ends.findIndex((end) => end + gap <= from + 1e-6);
        if (lane < 0 && ends.length < maxLanes) lane = ends.length;
        if (lane >= 0) ends[lane] = to;
        return lane;
      };
      if (text && text <= right - left) {
        const center = Math.max(left + text / 2, Math.min(middle, right - text / 2));
        const lane = claim(Math.min(start, center - text / 2), Math.max(stop, center + text / 2), 3);
        if (lane >= 0) {
          labelled = true;
          return { start, stop, middle, center, lane, label: item.label };
        }
      }
      if (text) omitted += 1;
      let lane = claim(start, stop, 0);
      if (lane < 0) {
        overlapped += 1;
        lane = ends.indexOf(Math.min(...ends));
        ends[lane] = Math.max(ends[lane], stop);
      }
      return { start, stop, middle, lane };
    });
    return { placed, omitted, overlapped, lanes: ends.length, pitch: labelled ? 11.5 : 5.5 };
  }

  /** Exact steps. Above 12,000 changes, keep first, last and extreme values of each 0.06 pt column. */
  function depthSteps(depth, width) {
    const at = [0];
    for (let i = 1; i < depth.length; i += 1) if (depth[i] !== depth[i - 1]) at.push(i);
    if (at.length <= 12000) return at;
    const column = (i) => Math.floor(((i / depth.length) * width) / 0.06);
    const kept = [];
    for (let i = 0; i < at.length; ) {
      let stop = i;
      let low = i;
      let high = i;
      while (stop < at.length && column(at[stop]) === column(at[i])) {
        if (depth[at[stop]] < depth[at[low]]) low = stop;
        if (depth[at[stop]] > depth[at[high]]) high = stop;
        stop += 1;
      }
      for (const j of [...new Set([i, low, high, stop - 1])].sort((p, q) => p - q)) kept.push(at[j]);
      i = stop;
    }
    return kept;
  }

  function axisTicks(lo, hi, width) {
    const span = hi - lo;
    const spacing = textWidth(grouped(hi), 6.5, false) + 12;
    const ideal = Math.max(1, (spacing * span) / width);
    const power = 10 ** Math.floor(Math.log10(ideal));
    const step = [1, 2, 5, 10].map((k) => k * power).find((k) => k >= ideal - 1e-9);
    const fits = (p) => {
      const at = ((p - lo - 0.5) / span) * width;
      const half = textWidth(grouped(p), 6.5, false) / 2;
      return at - half >= -10 && at + half <= width + 6;
    };
    const ticks = [];
    for (let p = Math.ceil((lo + 1) / step) * step; p <= hi; p += step) if (fits(p)) ticks.push(p);
    if (ticks.length > 1) return ticks;
    const quarter = Math.floor((span - 1) / 4);
    return span >= 3 && width / 2 >= spacing ? [lo + 1 + quarter, hi - quarter] : [lo + 1 + Math.floor((span - 1) / 2)];
  }

  /** Build the display list. Every number is in points, with y pointing down. */
  function compose(panelsIn, options, colors) {
    if (!Array.isArray(panelsIn) || !panelsIn.length) bad("Expected at least one panel.");
    if (panelsIn.length > LIMITS.panels) tooMuch(`The figure has more than ${LIMITS.panels} panels.`);
    const widthMm = options.widthMm === undefined ? 180 : options.widthMm;
    const columns = options.columns === undefined ? 1 : options.columns;
    if (typeof widthMm !== "number" || !(widthMm >= 60 && widthMm <= 420)) bad("widthMm must be from 60 to 420.");
    if (columns !== 1 && columns !== 2) bad("columns must be 1 or 2.");
    if (columns === 2 && widthMm < 120) bad("Two columns need widthMm of at least 120.");

    const budget = { marks: 0 };
    const panels = Array.from(panelsIn, (panel, i) => readPanel(panel, i, budget));
    const items = [];
    let panelIndex = 0;
    const add = (type, layer, data, paint) => {
      if (data.length) items.push({ type, layer, data, panel: panelIndex, ...paint });
    };
    const write = (layer, x, y, text, size, paint = {}) =>
      items.push({ type: "text", layer, x, y, text, size, bold: false, anchor: "start", fill: colors.ink, panel: panelIndex, ...paint });

    const page = widthMm * PT_PER_MM;
    const margin = 9;
    const between = 18;
    const cell = (page - 2 * margin - between * (columns - 1)) / columns;
    const depthLabel = (panel) => `${grouped(Math.round(panel.peak * 10) / 10)}\u00d7`;
    let gutter = 20;
    for (const panel of panels) {
      gutter = Math.max(gutter, textWidth(depthLabel(panel), 6, false) + 5);
      for (const { label, detail } of panel.groups) {
        gutter = Math.max(gutter, textWidth(label, 7, true) + 8, textWidth(detail, 5.5, false) + 8);
      }
    }
    const width = cell - gutter;
    if (width < 90) tooMuch("The panel is too narrow. Increase widthMm or use one column.");
    const most = panels.reduce((n, panel) => Math.max(n, panel.groups.reduce((m, g) => m + g.rows.length, 0)), 1);
    const pitch = Math.min(4, Math.max(0.72, Math.min(200, Math.max(100, width * 0.42)) / most));
    const depthHeight = Math.min(46, Math.max(28, width * 0.11));

    const used = new Set();
    const letters = panels.length > 1;

    for (const panel of panels) {
      const scale = width / (panel.hi - panel.lo);
      panel.x = (at) => (at - panel.lo) * scale; // Relative to the plot area until it is placed.
      panel.titleLines = panel.title ? wrap(panel.title, 8.5, true, width, "The title") : [];
      panel.locusLines = wrap(panel.locus, 6.5, false, width, "The contig name");
      const lastLocus = textWidth(panel.locusLines[panel.locusLines.length - 1], 6.5, false);
      panel.noteInline = lastLocus + textWidth(panel.note, 6.5, true) + 12 <= width;
      panel.noteLines = panel.note && !panel.noteInline ? wrap(panel.note, 6.5, true, width, "The phase note") : [];
      panel.siteTrack = pack(panel.sites, panel.x, 0, width, 2, 4);
      panel.featureTrack = pack(panel.features, panel.x, 0, width, 4, 0.6);
      panel.omitted = panel.siteTrack.omitted + panel.featureTrack.omitted;
      panel.overlapped = panel.siteTrack.overlapped + panel.featureTrack.overlapped;
      panel.header =
        panel.titleLines.length * 10.5 +
        (panel.locusLines.length + panel.noteLines.length) * 8.5 +
        (panel.omitted ? 8 : 0) +
        (panel.overlapped ? 8 : 0);
      panel.tracks =
        panel.siteTrack.lanes * panel.siteTrack.pitch +
        panel.featureTrack.lanes * panel.featureTrack.pitch +
        (panel.target ? 11 : 0);
      let height = 0;
      panel.groups.forEach((group, i) => {
        const previous = panel.groups[i - 1];
        group.rule = Boolean(previous) && group.ps !== previous.ps;
        height += previous ? (group.rule ? 7 : 3.5) : 0;
        const slot = Math.max(group.rows.length * pitch, group.detail ? 15 : 9);
        group.top = height + (slot - group.rows.length * pitch) / 2;
        group.slotTop = height;
        height += slot;
      });
      panel.rowsHeight = Math.max(height, 24);
    }

    let top = margin;
    for (let first = 0; first < panels.length; first += columns) {
      const line = panels.slice(first, first + columns);
      const above = Math.max(...line.map((panel) => panel.header + panel.tracks)) + 9;
      line.forEach((panel, column) => {
        panelIndex = first + column;
        drawPanel(panel, margin + column * (cell + between) + gutter, top, top + above);
      });
      top += above + depthHeight + 5 + Math.max(...line.map((panel) => panel.rowsHeight)) + 15;
      if (first + columns < panels.length) top += 14;
      if (top > LIMITS.height) tooMuch("The figure is too tall. Use fewer panels or rows.");
    }
    panelIndex = -1;
    const bottom = drawLegend(top + 7);
    if (bottom > LIMITS.height) tooMuch("The figure is too tall. Use fewer panels or rows.");
    return { width: page, height: bottom, widthMm, items, colors, count: panels.length,
      plotWidth: width, rowGap: pitch * (1 - ROW_FILL) };

    function drawPanel(panel, left, y, depthTop) {
      const x = (at) => left + panel.x(at);
      const right = left + width;
      if (letters) {
        write("letter", left - gutter, y + 8.5, String.fromCharCode(65 + panelIndex), 10.5, { bold: true });
      }
      for (const text of panel.titleLines) {
        write("title", left, y + 8, text, 8.5, { bold: true });
        y += 10.5;
      }
      for (const text of panel.locusLines) {
        write("locus", left, y + 6.5, text, 6.5, { fill: colors.axis });
        y += 8.5;
      }
      if (panel.note && panel.noteInline) {
        write("phase-note", right, y - 2, panel.note, 6.5, { bold: true, anchor: "end", fill: colors.note });
      }
      for (const text of panel.noteLines) {
        write("phase-note", left, y + 6.5, text, 6.5, { bold: true, fill: colors.note });
        y += 8.5;
      }
      if (panel.omitted) {
        const text = `${grouped(panel.omitted)} label${panel.omitted > 1 ? "s" : ""} omitted`;
        write("omitted-labels", left, y + 6, text, 6, { fill: colors.note });
        y += 8;
      }
      if (panel.overlapped) {
        const text = `${grouped(panel.overlapped)} ${panel.overlapped > 1 ? "marks overlap" : "mark overlaps"}`;
        write("overlapped-marks", left, y + 6, text, 6, { fill: colors.note });
      }

      // Annotation tracks sit directly above the depth, so that panels in a row line up.
      y = depthTop - 5 - panel.tracks;
      const diamonds = [];
      for (const mark of panel.siteTrack.placed) {
        const middle = y + (mark.lane + 1) * panel.siteTrack.pitch - 3;
        const at = left + mark.middle;
        diamonds.push([at, middle - 2.1, at + 2.1, middle, at, middle + 2.1, at - 2.1, middle]);
        if (mark.label) {
          write("site-label", left + mark.center, middle - 3.4, mark.label, 6, { anchor: "middle", fill: colors.ink });
        }
      }
      add("shape", "sites", diamonds, { fill: colors.site });
      if (diamonds.length) used.add("site");
      y += panel.siteTrack.lanes * panel.siteTrack.pitch;
      const bars = [];
      for (const mark of panel.featureTrack.placed) {
        const base = y + (mark.lane + 1) * panel.featureTrack.pitch - 1.6;
        bars.push(left + mark.start, base - 3, mark.stop - mark.start, 3);
        if (mark.label) {
          write("feature-label", left + mark.center, base - 4.4, mark.label, 6, { anchor: "middle", fill: colors.ink });
        }
      }
      add("rects", "features", bars, { fill: colors.feature });
      y += panel.featureTrack.lanes * panel.featureTrack.pitch;

      const depthBottom = depthTop + depthHeight;
      const rowsTop = depthBottom + 5;
      const rowsBottom = rowsTop + panel.rowsHeight;

      const level = (value) => depthBottom - (panel.peak ? value / panel.peak : 0) * depthHeight;
      const outline = [];
      const steps = depthSteps(panel.depth, width);
      steps.forEach((from, i) => {
        const to = i + 1 < steps.length ? steps[i + 1] : panel.depth.length;
        const height = level(panel.depth[from]);
        outline.push(x(panel.lo + from), height, x(panel.lo + to), height);
      });
      add("shape", "depth", [[left, depthBottom].concat(outline, [right, depthBottom])], { fill: colors.depth });
      add("shape", "depth-line", [outline], { stroke: colors.depthLine, line: 0.45, open: true });
      add("lines", "depth-axis", [left, depthBottom, right, depthBottom], { stroke: colors.axis, line: 0.5 });
      const scaleText = { anchor: "end", fill: colors.axis };
      if (panel.peak) write("depth-max", left - 3, depthTop + 4.4, depthLabel(panel), 6, scaleText);
      write("depth-name", left - 3, (depthTop + depthBottom) / 2 + 2.2, "Depth", 6, scaleText);
      write("depth-zero", left - 3, depthBottom, "0", 6, scaleText);

      drawRows(panel, x, left, right, rowsTop);

      if (panel.target) {
        const [a, b] = panel.target;
        const from = x(Math.max(a, panel.lo));
        const to = x(Math.min(b, panel.hi));
        const bar = y + 8.6;
        const edges = [a, b].filter((edge) => edge >= panel.lo && edge <= panel.hi).map(x);
        add("lines", "target-guides", edges.flatMap((at) => [at, bar + 1.6, at, rowsBottom]), {
          stroke: colors.guide,
          line: 0.5,
          dash: [2.2, 1.7],
        });
        add("lines", "target-span", [from, bar, to, bar, ...edges.flatMap((at) => [at, bar - 1.6, at, bar + 1.6])], {
          stroke: colors.guide,
          line: 0.6,
        });
        const text = `${grouped(b - a)} bp`;
        const half = textWidth(text, 6, false) / 2;
        const center = Math.max(left + half, Math.min((from + to) / 2, right - half));
        write("target-label", center, bar - 2.6, text, 6, { anchor: "middle" });
        used.add("target");
      }

      const axis = rowsBottom + 2;
      const ticks = axisTicks(panel.lo, panel.hi, width);
      const marks = [left, axis, right, axis];
      for (const p of ticks) {
        marks.push(x(p - 0.5), axis, x(p - 0.5), axis + 2.4);
        write("tick", x(p - 0.5), axis + 9.2, grouped(p), 6.5, { anchor: "middle", fill: colors.axis });
      }
      add("lines", "axis", marks, { stroke: colors.axis, line: 0.5 });
    }

    function drawRows(panel, x, left, right, rowsTop) {
      const reads = [[], [], []];
      const extents = [[], [], []];
      const skips = [];
      const clips = [];
      const insertions = [];
      const bases = { A: [], C: [], G: [], T: [], N: [] };
      const rules = [];
      const thick = pitch * ROW_FILL;
      if (!panel.groups.length) {
        write("empty", (left + right) / 2, rowsTop + 14, "No alignments", 7, { anchor: "middle", fill: colors.axis });
      }
      for (const group of panel.groups) {
        const groupTop = rowsTop + group.top;
        const size = group.rows.length * pitch;
        const inset = (pitch - thick) / 2;
        if (group.rule) rules.push(left - gutter, rowsTop + group.slotTop - 3.5, right, rowsTop + group.slotTop - 3.5);
        extents[group.hp].push(left - 4, groupTop + inset, 1.5, size - 2 * inset);
        const middle = groupTop + size / 2;
        const label = { anchor: "end", bold: true };
        write("group-label", left - 7, middle + (group.detail ? -0.6 : 2.5), group.label, 7, label);
        if (group.detail) {
          write("phase-set", left - 7, middle + 5.6, group.detail, 5.5, { anchor: "end", fill: colors.axis });
        }
        group.rows.forEach((row, i) => {
          const y = groupTop + i * pitch + inset;
          const center = y + thick / 2;
          const edges = row.runs.map(([a, b]) => [x(a), x(b)]);
          for (const [a, b] of edges) reads[group.hp].push(a, y, b - a, thick);
          for (const [a, b] of row.skips) skips.push(x(a), center, x(b), center);
          for (const [a, b] of row.clips) clips.push(x(a), center, x(b), center);

          // Enlarged marks stay inside their aligned run, so they never cover a real gap.
          let run = 0;
          row.mismatches.forEach(([at, base], j) => {
            while (run < row.runs.length && row.runs[run][1] <= at) run += 1;
            if (run === row.runs.length || row.runs[run][0] > at) return;
            const middleX = x(at + 0.5);
            const half = Math.max(0.45, (x(at + 1) - x(at)) / 2);
            const before = j ? (x(row.mismatches[j - 1][0] + 0.5) + middleX) / 2 : -Infinity;
            const after = j + 1 < row.mismatches.length ? (x(row.mismatches[j + 1][0] + 0.5) + middleX) / 2 : Infinity;
            const a = Math.max(edges[run][0], before, middleX - half);
            const b = Math.min(edges[run][1], after, middleX + half);
            if (b > a) bases[base].push(a, y, b - a, thick);
          });
          run = 0;
          for (const [at, length] of row.ins) {
            while (run < row.runs.length && row.runs[run][1] < at) run += 1;
            if (run === row.runs.length || row.runs[run][0] > at) continue;
            const half = Math.min(1.6, 0.7 + 0.12 * Math.log2(length)) / 2;
            const a = Math.max(edges[run][0], x(at) - half);
            const b = Math.min(edges[run][1], x(at) + half);
            if (b > a) insertions.push(a, y, b - a, thick);
          }
        });
      }
      add("lines", "phase-rules", rules, { stroke: colors.axis, line: 0.4 });
      for (const hp of [1, 2, 0]) {
        add("rects", `group-hp${hp}`, extents[hp], { fill: colors.hp[hp] });
        add("rects", `reads-hp${hp}`, reads[hp], { fill: colors.hp[hp] });
      }
      add("lines", "skips", skips, { stroke: colors.skip, line: Math.min(0.5, pitch * 0.34) });
      add("lines", "clips", clips, { stroke: colors.clip, line: Math.min(0.7, pitch * 0.55), dash: [0.8, 1.5] });
      for (const base of Object.keys(bases)) {
        add("rects", `base-${base}`, bases[base], { fill: colors.base[base] });
        if (bases[base].length) used.add(base);
      }
      add("rects", "insertions", insertions, { fill: colors.insertion });
      if (insertions.length) used.add("insertion");
      if (skips.length) used.add("skip");
      if (clips.length) used.add("clip");
    }

    /** Explain only the marks that are present. */
    function drawLegend(start) {
      const names = [
        ["A", "A"],
        ["C", "C"],
        ["G", "G"],
        ["T", "T"],
        ["N", "Other base"],
        ["insertion", "Insertion"],
        ["skip", "Reference skip (N)"],
        ["clip", "Soft clip"],
        ["site", "VCF site"],
        ["target", "Target boundary"],
      ].filter(([key]) => used.has(key));
      const left = margin + gutter;
      let x = left;
      let y = start;
      for (const [key, name] of names) {
        const length = 13 + textWidth(name, 6, false);
        if (x > left && x + length > page - margin) {
          x = left;
          y += 9;
        }
        const middle = y + 3;
        if (key === "skip") add("lines", "legend", [x, middle, x + 10, middle], { stroke: colors.skip, line: 0.5 });
        else if (key === "clip") {
          add("lines", "legend", [x, middle, x + 10, middle], { stroke: colors.clip, line: 0.7, dash: [0.8, 1.5] });
        } else if (key === "target") {
          add("lines", "legend", [x + 5, middle - 3.4, x + 5, middle + 3.4], { stroke: colors.guide, line: 0.5, dash: [2.2, 1.7] });
        } else if (key === "site") {
          add("shape", "legend", [[x + 5, middle - 2.1, x + 7.1, middle, x + 5, middle + 2.1, x + 2.9, middle]], { fill: colors.site });
        } else {
          add("rects", "legend", [x, middle - 1.6, 10, 3.2], { fill: colors.hp[0] });
          add("rects", "legend", [x + 4.2, middle - 1.6, 1.6, 3.2], { fill: key === "insertion" ? colors.insertion : colors.base[key] });
        }
        write("legend-label", x + 13, middle + 2.1, name, 6, { fill: colors.axis });
        x += length + 11;
      }
      return names.length ? y + 7 + margin : start - 7 + margin;
    }
  }

  const number = (value) => String(Math.round(value * 1000) / 1000 || 0);
  const escapes = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const escapeXml = (text) => text.replace(/[&<>"']/g, (char) => escapes[char]);

  /** Turn one geometry item into path operators. The caller supplies the target syntax. */
  function trace(item, rect, move, line, close) {
    const out = [];
    const { data } = item;
    if (item.type === "rects") {
      for (let i = 0; i < data.length; i += 4) {
        out.push(rect(number(data[i]), number(data[i + 1]), number(data[i + 2]), number(data[i + 3])));
      }
    } else if (item.type === "lines") {
      for (let i = 0; i < data.length; i += 4) {
        out.push(move(number(data[i]), number(data[i + 1])), line(number(data[i + 2]), number(data[i + 3])));
      }
    } else {
      for (const shape of data) {
        out.push(move(number(shape[0]), number(shape[1])));
        for (let i = 2; i < shape.length; i += 2) out.push(line(number(shape[i]), number(shape[i + 1])));
        if (!item.open) out.push(close);
      }
    }
    return out;
  }

  /** Return a standalone SVG document as a string. */
  function svg(panels, options) {
    const settings = options || {};
    const scene = compose(panels, settings, settings.dark === true ? GRAPHITE : PAPER);
    const w = number(scene.width);
    const h = number(scene.height);
    const out = [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${number(scene.widthMm)}mm" height="${number(scene.height / PT_PER_MM)}mm" viewBox="0 0 ${w} ${h}" data-plot-width="${number(scene.plotWidth)}" data-row-gap="${number(scene.rowGap)}" role="img" aria-label="ReadPlate alignment figure, ${scene.count} panel${scene.count > 1 ? "s" : ""}" font-family="${FONT}">`,
      `<rect width="${w}" height="${h}" fill="${scene.colors.paper}"/>`,
    ];
    let open = null;
    for (const item of scene.items) {
      if (item.panel !== open) {
        if (open !== null) out.push("</g>");
        out.push(item.panel < 0 ? '<g data-legend="true">' : `<g data-panel="${item.panel + 1}">`);
        open = item.panel;
      }
      if (item.type === "text") {
        const anchor = item.anchor === "start" ? "" : ` text-anchor="${item.anchor}"`;
        const weight = item.bold ? ' font-weight="700"' : "";
        out.push(
          `<text data-layer="${item.layer}" x="${number(item.x)}" y="${number(item.y)}" font-size="${number(item.size)}"${weight}${anchor} fill="${item.fill}">${escapeXml(item.text)}</text>`,
        );
        continue;
      }
      const path = trace(
        item,
        (x, y, dx, dy) => `M${x} ${y}h${dx}v${dy}h-${dx}z`,
        (x, y) => `M${x} ${y}`,
        (x, y) => `L${x} ${y}`,
        "z",
      ).join("");
      const dash = item.dash ? ` stroke-dasharray="${item.dash.join(" ")}"` : "";
      const paint = item.stroke
        ? `fill="none" stroke="${item.stroke}" stroke-width="${number(item.line)}"${dash}`
        : `fill="${item.fill}"`;
      out.push(`<path data-layer="${item.layer}" ${paint} d="${path}"/>`);
    }
    if (open !== null) out.push("</g>");
    out.push("</svg>");
    return out.join("\n");
  }

  function pdfText(text) {
    let out = "";
    for (const char of text) {
      const byte = byteOf(char);
      if (byte === undefined) {
        const code = char.codePointAt(0).toString(16).toUpperCase().padStart(4, "0");
        fail(
          RangeError,
          "UNSUPPORTED_TEXT",
          `The PDF fonts cannot draw U+${code} in "${text}". Use Western European characters or export the SVG.`,
        );
      }
      if (byte > 126) out += `\\${byte.toString(8)}`;
      else out += "()\\".includes(char) ? `\\${char}` : char;
    }
    return `(${out})`;
  }

  /** Return a one-page vector PDF 1.4. It is always drawn on white. */
  function pdf(panels, options) {
    const scene = compose(panels, options || {}, PAPER);
    const w = number(scene.width);
    const h = number(scene.height);
    const rgb = (hex) => [1, 3, 5].map((i) => number(parseInt(hex.slice(i, i + 2), 16) / 255)).join(" ");
    // Flip the page once, so that the PDF uses the same numbers as the SVG.
    const body = [`1 0 0 -1 0 ${h} cm`, `${rgb(scene.colors.paper)} rg 0 0 ${w} ${h} re f`];
    for (const item of scene.items) {
      if (item.type === "text") {
        const shift = { start: 0, middle: 0.5, end: 1 }[item.anchor] * textWidth(item.text, item.size, item.bold);
        body.push(
          `${rgb(item.fill)} rg BT /${item.bold ? "F2" : "F1"} ${number(item.size)} Tf 1 0 0 -1 ${number(item.x - shift)} ${number(item.y)} Tm ${pdfText(item.text)} Tj ET`,
        );
        continue;
      }
      body.push(
        item.stroke
          ? `${rgb(item.stroke)} RG ${number(item.line)} w [${(item.dash || []).join(" ")}] 0 d`
          : `${rgb(item.fill)} rg`,
      );
      const path = trace(
        item,
        (x, y, dx, dy) => `${x} ${y} ${dx} ${dy} re`,
        (x, y) => `${x} ${y} m`,
        (x, y) => `${x} ${y} l`,
        "h",
      );
      body.push(path.join("\n"), item.stroke ? "S" : "f");
    }
    const stream = body.join("\n");
    const font = (name) => `<< /Type /Font /Subtype /Type1 /BaseFont /${name} /Encoding /WinAnsiEncoding >>`;
    const objects = [
      "<< /Type /Catalog /Pages 2 0 R >>",
      "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>`,
      font("Helvetica"),
      font("Helvetica-Bold"),
      `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
      "<< /Title (ReadPlate alignment figure) /Creator (ReadPlate) >>",
    ];
    const parts = ["%PDF-1.4\n%\u00e2\u00e3\u00cf\u00d3\n"];
    let offset = parts[0].length;
    const offsets = objects.map((object, i) => {
      const at = offset;
      parts.push(`${i + 1} 0 obj\n${object}\nendobj\n`);
      offset += parts[parts.length - 1].length;
      return at;
    });
    parts.push(
      `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`,
      ...offsets.map((at) => `${String(at).padStart(10, "0")} 00000 n \n`),
      `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R /Info 7 0 R >>\nstartxref\n${offset}\n%%EOF\n`,
    );
    // Every part is Latin-1, so one character is one byte and the offsets hold.
    const bytes = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
    let at = 0;
    for (const part of parts) for (let i = 0; i < part.length; i += 1) bytes[at++] = part.charCodeAt(i);
    return bytes;
  }

  Object.defineProperty(globalThis, "RPPlot", { value: Object.freeze({ svg, pdf }), enumerable: true });
})();
