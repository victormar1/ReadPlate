"""Publication panel. Coordinates on the x axis are zero-based base boundaries."""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path

import matplotlib as mpl

from .events import Event
from .fidelity import audit_svg
from .inspection import layers
from .messages import tr

mpl.use("Agg")
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextToPath

from .observations import mixed_phase_sets
from .settings import Settings, region_parts

INK = "#26384F"
AXIS = "#596676"
EXON = "#1C5CAB"
CLIP = "#B2182B"
SPLIT_LINK = "#66727F"
BASE = {"A": "#168751", "C": "#17489D", "G": "#D86600", "T": "#BF1746"}
INSERTION = "#762A83"
JOIN = "#16202B"
VCF = "#7F3096"
GENE = "#2F5D50"
PT_PER_MM = 72 / 25.4
FORMATS = ("pdf", "svg", "png")


def style():
    """Keep vector paths and text editable, with stable IDs for a fixed input."""
    return mpl.rc_context(
        {
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "svg.hashsalt": "readplate",
            "font.family": ["DejaVu Sans", "sans-serif"],
            "text.parse_math": False,
            "path.simplify": False,
            "path.snap": False,
            "axes.linewidth": 0.52,
            "axes.edgecolor": AXIS,
            "savefig.facecolor": "white",
        }
    )


def formats_for_export(formats):
    if isinstance(formats, str):
        formats = (formats,)
    if not isinstance(formats, (tuple, list)) or not formats or any(f not in FORMATS for f in formats):
        raise ValueError(tr("Expected pdf, svg or png."))
    return tuple(dict.fromkeys(formats))


def save_figure(fig, folder, name, formats, dpi):
    from .audit import file_digest
    from .proof import inspect_exports

    metadata = {
        "svg": {"Date": None, "Creator": "ReadPlate"},
        "pdf": {"CreationDate": None, "Creator": "ReadPlate"},
        "png": {"Software": "ReadPlate"},
    }
    formats = formats_for_export(formats)
    for fmt in formats:
        fig.savefig(Path(folder) / f"{name}.{fmt}", dpi=dpi, metadata=metadata[fmt])
    w, h = fig.get_size_inches()
    proofs = inspect_exports(folder, name, float(w * 25.4), float(h * 25.4), dpi, formats)
    for fmt in formats:
        proofs[fmt]["sha256"] = file_digest(Path(folder) / f"{name}.{fmt}")
    return proofs


def palette(s):
    if s.grayscale:
        return {1: "#303030", 2: "#8A8A8A", 0: "#C2C2C2"}
    return {1: s.hp1, 2: s.hp2, 0: s.grey}


def inverted(color):
    """A lighter tint of the group color marks a segment aligned on the other strand."""
    return "#" + "".join(f"{round(255 - (1 - c) * 255 * 0.5):02X}" for c in to_rgb(color))


def _shade(s, col):
    if not s.grayscale:
        return col
    r, g, b = to_rgb(col)
    return f"{0.299 * r + 0.587 * g + 0.114 * b:.6f}"


def _crop_row(row, left, end):
    """Clip geometry, never choosing new rows or changing the supporting counts."""
    result = dict(row)
    if "layers" in row:
        result["layers"] = [_crop_row(layer, left, end) for layer in row["layers"]]
    if "joins" in row:
        result["joins"] = [e for e in row["joins"] if left <= e[0] <= end]
    for key in ("blocks", "dels", "skips", "splits", "clips"):
        result[key] = [[max(left, a), min(b, end)] for a, b in row[key] if b > left and a < end]
    result["ins"] = [e for e in row["ins"] if left <= e[0] <= end]
    result["mm"] = [e for e in row["mm"] if left <= e[0] < end]
    return result


@dataclass
class Panel:
    settings: Settings
    pile: dict
    features: list
    variants: list
    region: str
    zoom: bool
    depth_fallback: bool = False
    event: Event | None = None
    genes: tuple = ()
    partner: Panel | None = None  # Second window of the same rows, on the same page rectangle.
    linked: bool = False

    @property
    def peak(self):
        return max(max(view.pile["coverage"]) for view in self.views)

    @property
    def views(self):
        return [self, self.partner] if self.partner else [self]

    @property
    def contig(self):
        return region_parts(self.region)[0]

    def edges(self):
        """Boundaries of the marked event on this contig."""
        if self.event is None:
            return []
        return sorted({pos for contig, pos in self.event.boundaries if contig == self.contig})

    @property
    def scale(self):
        limit = self.settings.depth_max
        if limit is not None and limit < self.peak:
            raise ValueError(tr("Depth ceiling would hide data. Set it to at least {}×.", self.peak))
        return max(1, limit or self.peak)

    @property
    def phase_note(self):
        if self.pile.get("multiple_ps"):
            return "Independent phase sets"
        if self.pile.get("missing_ps"):
            return (
                "Phase set unavailable"
                if not any(r.get("ps") not in (None, "?", "—") for r in self.pile["rows"])
                else "Incomplete phase sets"
            )
        return ""


def prepare_panel(settings, pile, features=(), variants=(), zoom=None):
    s = Settings(**settings) if isinstance(settings, dict) else replace(settings)
    chrom, start, end = s.validate()
    if len(pile["coverage"]) != end - start + 1 or not pile["rows"]:
        raise ValueError(tr("Drawing data do not match the selected window."))
    # Keep the requested settings for replay. Only the effective plotting copy
    # falls back to total depth, because HP numbers are local to each block.
    fallback = s.depth_by_hp and mixed_phase_sets(pile.get("analysis", {}).get("phase_sets", []))
    if fallback:
        s = replace(s, depth_by_hp=False)
    event, _ = s.target()
    genes = pile.get("genes", ())
    if not zoom:
        panel = Panel(s, pile, features, variants, s.region, False, fallback, event, genes)
        if s.partner:
            panel.partner = _second_window(panel, pile["partner"], pile["rows"])
        return panel
    if s.partner:
        raise ValueError(tr("A linked detail needs a panel with a single window."))
    zchrom, first, last = region_parts(zoom)
    if zchrom != chrom or first < start or last > end:
        raise ValueError(tr("The zoom must fit within the original region."))
    left = first - 1
    cut = slice(first - start, last - start + 1)
    cropped = dict(
        pile,
        coverage=pile["coverage"][cut],
        rows=[_crop_row(r, left, last) for r in pile["rows"]],
        sites=[site for site in pile["sites"] if left <= site["pos0"] < last],
    )
    if "coverage_hp" in pile:
        cropped["coverage_hp"] = {hp: values[cut] for hp, values in pile["coverage_hp"].items()}
    return Panel(
        s,
        cropped,
        [(max(a, left), min(b, last), label) for a, b, label in features if a < last and b > left],
        [x for x in variants if left <= x < last],
        f"{chrom}:{first}-{last}",
        True,
        fallback,
        event,
        [_crop_gene(gene, left, last) for gene in genes if gene["start"] < last and gene["end"] > left],
    )


def _second_window(panel, data, rows):
    """The other end of the same reads. A row stays empty if its read is absent there."""
    pile = dict(
        coverage=data["coverage"],
        coverage_hp=data["coverage_hp"],
        sites=data["sites"],
        rows=[dict(row["partner"], hp=row["hp"], ps=row["ps"]) for row in rows],
        **{key: panel.pile.get(key) for key in ("multiple_ps", "missing_ps")},
    )
    return replace(
        panel,
        pile=pile,
        features=data.get("features", ()),
        variants=data.get("variants", ()),
        region=data["region"],
        genes=data.get("genes", ()),
        partner=None,
        linked=True,
    )


def _crop_gene(gene, left, end):
    result = dict(gene, start=max(left, gene["start"]), end=min(end, gene["end"]))
    for key in ("exons", "coding"):
        result[key] = [[max(left, a), min(b, end)] for a, b in gene[key] if a < end and b > left]
    return result


def _rect(a, b, y, h):
    return [(a, y - h / 2), (b, y - h / 2), (b, y + h / 2), (a, y + h / 2)]


def _patches(ax, polys, colors, layer=1, gid=None):
    if polys:
        ax.add_collection(
            PolyCollection(
                polys, facecolors=colors, edgecolors="none", lw=0, snap=False, zorder=layer, gid=gid
            ),
            autolim=False,
        )


def _ticks(ax, start, end, width, size, requested):
    def label(n):
        return f"{n:,}".replace(",", " ")

    span = end - start + 1
    spacing = (len(label(end)) * 0.61 + 1.15) * size
    step = requested
    if not step:
        ideal = spacing * span / width
        mag = 10 ** max(0, math.floor(math.log10(ideal)))
        step = next(mag * factor for factor in (1, 2, 5, 10) if mag * factor >= ideal)
    if step * width / span < spacing and span > step:
        raise ValueError(tr("Tick marks too close. Increase spacing or use automatic ticks."))
    ticks = []
    for pos in range(((start + step - 1) // step) * step, end + 1, step):
        margin = size * 0.29 * len(label(pos))
        dist = (pos - start + 0.5) / span * width
        if min(dist, width - dist) + width * 0.032 >= margin:
            ticks.append(pos)
    if not requested and len(ticks) < 2 and span >= 3 and width / 2 >= spacing:
        # Two readable labels near the quarters of a narrow window.
        unit = 10 ** max(0, math.floor(math.log10(span / 8)))
        ticks = [round(x / unit) * unit for x in (start + (span - 1) // 4, end - (span - 1) // 4)]
    if not ticks:
        ticks = [(start + end) // 2]
    ax.set_xticks([x - 0.5 for x in ticks], [label(x) for x in ticks])
    ax.tick_params(
        axis="x",
        labelsize=size,
        length=size * 0.20,
        pad=size * 0.19,
        color=AXIS,
        labelcolor=AXIS,
        width=0.48,
    )


def _text_width(text, size):
    prop = FontProperties(weight="bold", size=size)
    return TextToPath().get_text_width_height_descent(text, prop, False)[0]


def _site_bounds(sites, left, span, breakpoints):
    """Keep enlarged marks away from neighbours and depth discontinuities."""
    bounds = {}
    centers = [s["pos0"] + 0.5 for s in sites]
    for i, x in enumerate(centers):
        j = bisect_right(breakpoints, x - left)
        lo = max(left + breakpoints[j - 1], (centers[i - 1] + x) / 2 if i else left)
        hi = min(left + breakpoints[j], (centers[i + 1] + x) / 2 if i + 1 < len(centers) else left + span)
        bounds[sites[i]["pos0"]] = lo, hi
    return bounds


def _continuous(blocks):
    """Adjacent M, = or X runs share an edge. A query insertion consumes no reference."""
    merged = []
    for a, b in blocks:
        if merged and merged[-1][1] == a:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return merged


def _insertion_bounds(x, blocks, half):
    # Never paint a marker on top of a deletion or a skipped interval.
    j = bisect_right(blocks, x, key=lambda pair: pair[0]) - 1
    if j >= 0:
        a, b = blocks[j]
        if x <= b:
            yield max(a, x - half), min(b, x + half)


def draw(folder, settings, pile, features, variants, *, formats=FORMATS, zoom=None):
    """Render a panel from a single immutable selection; publish normalized viewport coordinates."""
    p = prepare_panel(settings, pile, features, variants, zoom)
    s = p.settings
    w, h = s.width_mm * PT_PER_MM, s.height_mm * PT_PER_MM
    with style():
        fig = Figure(figsize=(w / 72, h / 72))
        info = paint(fig, p, (0, 0, w, h), dpi=s.dpi)
        info["exports"] = save_figure(fig, folder, "figure", formats, s.dpi)
        fig.clear()
    audit_svg(Path(folder) / "figure.svg", info["exports"], [pile], [info])
    pile["preflight"] = info
    for message in info["warnings"]:
        if message not in pile["warnings"]:
            pile["warnings"].append(message)
    return info


def _preflight(p, box, page, frame, footer, rows_h, nlines, dpi, size, depth):
    ox, oy, w, h = box
    W, H = page
    inset, width = frame
    _, start, end = region_parts(p.region)
    position_mm = width / PT_PER_MM / (end - start + 1)
    row_pixels = rows_h / nlines * dpi / 72
    warnings = []
    left, right = (ox + inset) / W, (ox + inset + width) / W
    info = dict(
        region=p.region,
        parent=p.region if p.linked else p.settings.region,
        linked_zoom=p.zoom,
        x0=left,
        x1=round(right, 12),
        y0=1 - (oy + footer + rows_h) / H,
        y1=1 - (oy + footer) / H,
        nlines=nlines,
        width_mm=round(w / PT_PER_MM, 4),
        height_mm=round(h / PT_PER_MM, 4),
        max_depth=max(p.pile["coverage"]),
        depth_limit=depth,
        depth_by_hp=p.settings.depth_by_hp,
        font_pt=round(size, 3),
        dpi=dpi,
        row_px=round(row_pixels, 3),
        row_fill=p.settings.row_fill,
        base_mm=position_mm,
        base_px=position_mm * dpi / 25.4,
        target_mm=None,
        target_px=None,
        suggested_window_bp=None,
        warnings=warnings,
        phase_note=p.phase_note,
        omitted_features=0,
        omitted_badges=[],
        moved_badges=[],
        nrows=len(p.pile["rows"]),
        rows_with_bases=sum(bool(r["blocks"]) for r in p.pile["rows"]),
    )
    if p.linked:
        info["linked_window"] = True
        return info
    if p.depth_fallback:
        warnings.append(tr("Independent phase sets. Only total depth can be displayed."))
    if row_pixels < 2:
        warnings.append(tr("Thin lines in PNG. Increase height or resolution, or reduce displayed rows."))
    if size * 0.94 < 5:
        warnings.append(tr("Axis labels are smaller than 5 pt at final size."))
    if p.settings.grayscale and p.pile["sites"]:
        warnings.append(tr("For greyscale figures, check base identities in the count table."))
    if p.event and not p.event.linked and p.event.kind != "insertion":
        a, b = p.event.start, p.event.end
        visible_bp = max(0, min(b, end) - max(a, start) + 1)
        mm = position_mm * visible_bp
        px = mm * dpi / 25.4
        info.update(target_mm=round(mm, 6), target_px=round(px, 4), target_visible_bp=visible_bp)
        if visible_bp != b - a + 1:
            warnings.append(tr("Event marker partially or entirely outside this zoom."))
        elif mm < 0.1 or px < 2:
            limit = int(width / PT_PER_MM * visible_bp / max(0.1, 2 * 25.4 / dpi))
            info["suggested_window_bp"] = limit
            warnings.append(
                tr(
                    "Very narrow target ({:.3f} mm, {:.2f} px). Add a linked zoom of at most {:,} bp.",
                    mm,
                    px,
                    limit,
                )
            )
    if p.zoom and info["rows_with_bases"] < info["nrows"]:
        blank = info["nrows"] - info["rows_with_bases"]
        warnings.append(
            tr("Linked zoom. {} parent rows have no aligned bases here and keep their positions.", blank)
        )
    active = {r["hp"] for r in p.pile["rows"]}
    hues = [to_rgb(c) for hp, c in palette(p.settings).items() if hp in active]
    if any(math.dist(c, d) < 0.15 for i, c in enumerate(hues) for d in hues[:i]):
        warnings.append(tr("Group colours are very similar. Check legibility or change the palette."))
    if any(min(c) > 0.91 for c in hues):
        warnings.append(tr("A read colour is nearly white against the background."))
    return info


def _coverage(ac, p, left, end, size, width, ceiling, cov_h, exon_h, tag, info):
    s, pile = p.settings, p.pile
    span = end - left
    coverage = pile["coverage"]
    ac.set_ylim(0, ceiling * (1 + exon_h / cov_h))
    # Preserve the exact base boundaries including both sides of each discontinuity.
    indices = [0] + [i for i in range(1, span) if coverage[i] != coverage[i - 1]]
    xs = [left + i for i in indices] + [end]
    ys = [coverage[i] for i in indices] + [coverage[-1]]
    if s.depth_by_hp:
        tracks = pile.get("coverage_hp")
        if not tracks or any(len(tracks[str(hp)]) != span for hp in (1, 2, 0)):
            raise ValueError(tr("Missing depth by HP. Run the alignment analysis again."))
        lower = [0] * span
        for hp in (1, 2, 0):
            track = tracks[str(hp)]
            upper = [a + b for a, b in zip(lower, track)]
            if any(track):
                breaks = [0] + [
                    i for i in range(1, span) if upper[i] != upper[i - 1] or lower[i] != lower[i - 1]
                ]
                ac.fill_between(
                    [left + i for i in breaks] + [end],
                    [lower[i] for i in breaks] + lower[-1:],
                    [upper[i] for i in breaks] + upper[-1:],
                    step="post",
                    color=palette(s)[hp],
                    lw=0,
                    alpha=0.72,
                    gid=tag + f"depth-hp{hp}",
                )
            lower = upper
        if lower != list(coverage):
            raise ValueError(tr("Depth summed over HP groups differs from total depth."))
    else:
        ac.fill_between(xs, ys, step="post", color=_shade(s, "#CBD5E1"), lw=0, gid=tag + "depth-fill")
    ac.step(xs, ys, where="post", color=_shade(s, "#64748B"), lw=0.43, gid=tag + "depth-outline")
    if s.depth_scale or s.depth_max is not None:
        peak = info["max_depth"]
        text = f"Max {peak:,}×" if info["depth_limit"] == peak else f"Scale 0–{info['depth_limit']:,}×"
        ac.text(
            0.012,
            0.075,
            text,
            transform=ac.transAxes,
            ha="left",
            color=_shade(s, INK),
            fontsize=size * 0.76,
            gid=tag + "depth-scale",
            zorder=5,
            bbox=dict(fc="white", ec="none", pad=1, alpha=0.9),
        )
    if p.features:
        y = ceiling * (1 + exon_h / cov_h * 0.51)
        thick = ceiling * exon_h / cov_h * 0.51
        _patches(ac, [_rect(a, b, y, thick) for a, b, _ in p.features], _shade(s, EXON), gid=tag + "exons")
        right_label = -1
        for index, (a, b, label) in enumerate(p.features):
            if not label:
                continue
            length = _text_width(label, size) + 1 if len(label) <= 60 else math.inf
            mid = ((a + b) / 2 - left) * width / span
            if (b - a) * width / span >= length and mid - length / 2 > right_label:
                ac.text(
                    (a + b) / 2,
                    y,
                    label,
                    fontsize=size,
                    weight="bold",
                    color=_shade(s, "#17477C"),
                    ha="center",
                    va="center",
                    bbox=dict(fc="white", ec="none", pad=0.25),
                    zorder=5,
                    gid=tag + f"exon-label-{index}",
                )
                right_label = mid + length / 2
            else:
                info["omitted_features"] += 1
        if info["omitted_features"]:
            info["warnings"].append(
                tr("{} BED label(s) omitted for lack of space.", info["omitted_features"])
            )
    # Counts in coverage track use all callable bases at selected sites.
    bars, colors = [], []
    bounds = _site_bounds(pile["sites"], left, span, indices + [span])
    for site in pile["sites"]:
        x = site["pos0"] + 0.5
        bw = max(1, span / 65)
        lo, hi = bounds[site["pos0"]]
        bottom = 0
        for base, n in site["counts"].items():
            if n:
                bars.append(_rect(max(lo, x - bw / 2), min(hi, x + bw / 2), bottom + n / 2, n))
                colors.append(_shade(s, BASE[base]))
                bottom += n
    _patches(ac, bars, colors, 3, tag + "base-counts")
    return bounds


def _lane(i, layer, fill):
    """Vertical centre and height. Parts that cover the same bases share the height of the row."""
    lanes = layer.get("lanes", 1)
    if lanes == 1:
        return i, fill
    height = fill / lanes
    return i - fill / 2 + height * (layer["lane"] + 0.5), height * 0.84


def _row_geometry(ar, p, bounds, span, row_pt, tag):
    s = p.settings
    colors = palette(s)
    blocks, tints = {hp: [] for hp in colors}, {hp: [] for hp in colors}
    marks, hues, ends, skips, splits, clips = [], [], [], [], [], []
    for i, row in enumerate(p.pile["rows"]):
        for layer in layers(row):
            y, height = _lane(i, layer, s.row_fill)
            runs = _continuous(layer["blocks"])
            color = colors[row["hp"]]
            for a, b in runs:
                blocks[row["hp"]].append(_rect(a, b, y, height))
                tints[row["hp"]].append(inverted(color) if layer.get("inverted") else color)
            for x, base in layer["mm"]:
                tick = max(1, span / 150)
                # Do not let enlarged mismatch ticks extend into a real gap.
                a, b = runs[bisect_right(runs, x, key=lambda pair: pair[0]) - 1]
                lo, hi = bounds[x]
                marks.append(
                    _rect(max(a, lo, x + 0.5 - tick / 2), min(b, hi, x + 0.5 + tick / 2), y, height)
                )
                hues.append(_shade(s, BASE[base]))
            for x, _ in layer["ins"]:
                half = max(0.44, span / 670)
                for a, b in _insertion_bounds(x, runs, half):
                    marks.append(_rect(a, b, y, height))
                    hues.append(_shade(s, INSERTION))
            for x, side in layer.get("joins", ()):
                tick = max(0.8, span / 260)
                ends.append(_rect(x - tick, x, y, height) if side == "L" else _rect(x, x + tick, y, height))
            skips.extend([[(a, y), (b, y)] for a, b in layer["skips"]])
            splits.extend([[(a, y), (b, y)] for a, b in layer["splits"]])
            clips.extend([[(a, y), (b, y)] for a, b in layer["clips"]])
    for hp, polys in blocks.items():
        mixed = len(set(tints[hp])) > 1
        _patches(ar, polys, tints[hp] if mixed else (tints[hp] or [None])[0], gid=tag + f"reads-hp{hp}")
    _patches(ar, ends, _shade(s, JOIN), 3, tag + "segment-ends")
    _patches(ar, marks, hues, 3, tag + "base-and-insertion-marks")
    for lines, colour, lw, ls, name in (
        (skips, "#63788C", min(0.48, row_pt * 0.32), "solid", "skips"),
        (splits, SPLIT_LINK, min(0.42, row_pt * 0.3), (0, (5, 3)), "split-links"),
        (clips, CLIP, min(0.69, row_pt * 0.69), (0, (0.85, 1.9)), "soft-clips"),
    ):
        if lines:
            ar.add_collection(
                LineCollection(
                    lines, colors=_shade(s, colour), linewidths=lw, linestyles=ls, zorder=2, gid=tag + name
                ),
                autolim=False,
            )


def _badge_position(length, protected):
    """Return a left edge in relative axis units without covering focal sites."""
    for x in (0.021, 0.979 - length, 0.5 - length / 2):
        if (
            x >= 0.01
            and x + length <= 0.99
            and not any(x - 0.012 < b and x + length + 0.012 > a for a, b in protected)
        ):
            return x
    edge = 0.021
    for start, end in sorted(protected):
        if edge + length < start - 0.012 and edge + length <= 0.99:
            return edge
        edge = max(edge, end + 0.013)
    if edge + length <= 0.99:
        return edge
    return None


def _separate(ar, p, left, end, width, size, row_pt, tag, info):
    s = p.settings
    span = end - left
    colors = palette(s)
    names = {1: "HP1", 2: "HP2", 0: "Unph."}
    protected = [((x - left) / span, (x - left + 1) / span) for x in p.variants]
    protected += [((m["pos0"] - left) / span, (m["pos0"] + 1 - left) / span) for m in p.pile["sites"]]
    if s.probes:
        protected += [((x - 1 - left) / span, (x - left) / span) for x in map(int, s.probes.split(","))]
    edges = p.edges()
    if edges:
        if p.event.linked:
            protected += [((x - left) / span, (x - left) / span) for x in edges]
        else:
            protected.append(((edges[0] - left) / span, (edges[-1] - left) / span))
        for j, x in enumerate(edges):
            if left <= x <= end:
                ar.axvline(
                    x,
                    ls=(0, (2.3, 1.7)),
                    color=_shade(s, "#465363"),
                    lw=0.47,
                    alpha=0.87,
                    zorder=4,
                    gid=tag + f"target-edge-{j}",
                )
    if s.clip_after is not None:
        x = (s.clip_after - left) / span
        protected.append((x, x))
    offset, prev_ps = 0, None

    def key(row):
        return row.get("ps") if p.phase_note else None, row["hp"]

    for index, ((ps, hp), group) in enumerate(groupby(p.pile["rows"], key=key)):
        count = len(list(group))
        if offset:
            boundary = ps != prev_ps
            # Below the reads, so that the rows next to a divider keep their full height.
            ar.axhline(offset - 0.5, color="white", lw=1.6 if boundary else 0.92, zorder=0.5)
            ar.axhline(
                offset - 0.5,
                color=_shade(s, INK),
                lw=0.8 if boundary else 0.34,
                zorder=6,
                gid=tag + f"group-divider-{index}",
            )
        badge = f"{ps} · {names[hp]}" if hp and ps else names[hp]
        badge_size = min(size * 0.94, row_pt * count * 0.68)
        if s.labels and not p.linked:
            edge = _badge_position((_text_width(badge, badge_size) + badge_size * 0.2) / width, protected)
            if badge_size < 4.7 or edge is None:
                info["omitted_badges"].append(badge)
            else:
                if edge > 0.022:
                    info["moved_badges"].append(badge)
                rgb = to_rgb(colors[hp])
                bright = sum(c * k for c, k in zip(rgb, (0.299, 0.587, 0.114))) > 0.72
                ar.text(
                    left + span * edge,
                    offset + (count - 1) / 2,
                    badge,
                    fontsize=badge_size,
                    ha="left",
                    va="center",
                    color=_shade(s, INK) if bright else "white",
                    weight="bold",
                    zorder=7,
                    gid=tag + f"badge-{index}",
                    bbox=dict(boxstyle="round,pad=.12", fc=colors[hp], ec="white", lw=0.38, alpha=0.96),
                )
        offset += count
        prev_ps = ps
    if info["omitted_badges"]:
        info["warnings"].append(tr("{} badge(s) omitted to avoid overlap.", len(info["omitted_badges"])))
    if info["moved_badges"]:
        info["warnings"].append(tr("Badges moved away from the target or a marker."))


@dataclass
class Tracks:
    """Optional tracks above the depth. Panels of one plate reserve the same height."""

    phase: bool
    windows: bool
    event: bool
    variants: bool
    genes: int
    features: bool

    @classmethod
    def of(cls, p):
        return cls(
            bool(p.phase_note),
            p.partner is not None,
            p.event is not None and not p.event.local and p.settings.labels,
            any(v.variants for v in p.views),
            max((gene["lane"] + 1 for v in p.views for gene in v.genes), default=0),
            any(v.features for v in p.views),
        )

    @classmethod
    def shared(cls, panels):
        each = [cls.of(p) for p in panels]
        names = ("windows", "event", "variants", "genes", "features")
        # Phase notes share the line of the title in a plate.
        return cls(False, *(max(getattr(t, name) for t in each) for name in names))


def _frames(p, margin, width, size):
    """Horizontal extent of each window. Equal scales as long as both stay readable."""
    if p.partner is None:
        return [(margin, width)]
    gap = size * 1.5
    spans = [len(view.pile["coverage"]) for view in p.views]
    share = min(0.68, max(0.32, spans[0] / sum(spans)))
    first = (width - gap) * share
    return [(margin, first), (margin + first + gap, width - gap - first)]


def _bases(n):
    return f"{n:,} bp"


def event_label(names, size, a, b, left, end, bases):
    """First name that fits over, right or left of an event: text, x, alignment and width in bases."""
    pad = size * 0.75 * bases
    for name in filter(None, names):
        width = _text_width(name, size) * bases
        if b - a > width + 4 * pad:
            return name, (a + b) / 2, "center", width
        if end - b > width + pad:
            return name, b + pad, "left", width
        if a - left > width + pad:
            return name, a - pad, "right", width
    return None


def _event_track(ax, p, left, end, size, width, tag):
    """Extent and name of the marked event, as given by the user."""
    event, s = p.event, p.settings
    ink, span = _shade(s, INK), end - left
    ax.set(xlim=(left, end), ylim=(0, 1))
    ax.set_axis_off()
    edges = [x for x in p.edges() if left <= x <= end]
    kind, length = event.kind.capitalize(), event.length and _bases(event.length)
    names = [f"{kind} · {length}" if length else kind, kind, length]
    if event.kind == "translocation":
        other = event.partner if p.contig == event.contig else event.contig
        names = [f"Joined to {other}", other]
    elif event.linked and p.linked:
        names = []
    y = 0.42
    if event.linked or event.kind == "insertion":
        ax.plot(
            edges, [y] * len(edges), "v", color=ink, ms=size * 0.5, mew=0, clip_on=False, gid=tag + "event"
        )
        a = b = edges[0] if edges else (left + end) / 2
    else:
        a, b = max(left, event.first), min(end, event.second)
        if a >= b:
            return
        marker = {"inversion": "<>", "duplication": "||"}[event.kind]
        ax.plot(
            [a, b], [y, y], "-", color=ink, lw=0.7, solid_capstyle="butt", clip_on=False, gid=tag + "event"
        )
        for j, (x, shape) in enumerate(zip((a, b), marker)):
            if x in edges:
                ax.plot(
                    [x],
                    [y],
                    shape,
                    color=ink,
                    ms=size * 0.42,
                    mew=0.7,
                    clip_on=False,
                    gid=tag + f"event-end-{j}",
                )
    # A smaller complete name is better than a shorter one.
    bases, fonts = span / width, [size * 0.86, *([size * 0.74] if size * 0.74 >= 5 else [])]
    tries = [(font, names[:1]) for font in fonts] + [(fonts[0], names[1:])]
    for font, some in tries:
        if label := event_label(some, font, a, b, left, end, bases):
            name, x, align, _ = label
            ax.text(
                x,
                y,
                name,
                ha=align,
                va="center",
                fontsize=font,
                weight="bold",
                color=ink,
                gid=tag + "event-name",
                bbox=dict(fc="white", ec="none", pad=0.6),
            )
            return


def gene_names(genes, font, left, end, bases):
    """Index, position and width of each name that fits above its own gene, and the number left out."""
    placed, used, omitted = [], {}, 0
    for i, gene in sorted(enumerate(genes), key=lambda item: item[1]["start"]):
        width = _text_width(gene["gene"], font) * bases
        x = gene["start"]
        if gene["end"] - x < width:
            x = max(left, min(x, end - width))
        # A name can move along its own gene, past the previous name of the lane.
        x = max(x, used.get(gene["lane"], left - font * bases) + font * 0.6 * bases)
        if x + width > end or x > max(gene["start"], gene["end"] - font * bases):
            omitted += 1
            continue
        placed.append((i, x, width))
        used[gene["lane"]] = x + width
    return placed, omitted


def _gene_track(ax, p, left, end, size, width, lanes, tag):
    """Exons to scale, thicker where they are coding. Chevrons follow the transcribed strand."""
    s = p.settings
    ink, bp = _shade(s, GENE), (end - left) / width
    ax.set(xlim=(left, end), ylim=(lanes, 0))
    ax.set_axis_off()
    boxes = []
    for i, gene in enumerate(p.genes):
        y = gene["lane"] + 0.76
        ax.plot(
            [gene["start"], gene["end"]],
            [y, y],
            "-",
            color=ink,
            lw=0.55,
            solid_capstyle="butt",
            gid=tag + f"gene-line-{i}",
        )
        if gene["strand"] in "+-":
            step = size * 2.6 * bp
            count = int((gene["end"] - gene["start"]) / step)
            at = [gene["start"] + step * (j + 0.5) for j in range(count)]
            at = [x for x in at if not any(a - step / 6 < x < b + step / 6 for a, b in gene["exons"])]
            if at:
                ax.plot(
                    at,
                    [y] * len(at),
                    linestyle="none",
                    marker="4" if gene["strand"] == "+" else "3",
                    color=ink,
                    ms=size * 0.42,
                    mew=0.55,
                    gid=tag + f"gene-strand-{i}",
                )
        boxes += [_rect(a, b, y, 0.2) for a, b in gene["exons"]]
        boxes += [_rect(a, b, y, 0.4) for a, b in gene["coding"]]
    font = size * 0.84
    names, omitted = gene_names(p.genes, font, left, end, bp)
    for i, x, _ in names:
        ax.text(
            x,
            p.genes[i]["lane"] + 0.5,
            p.genes[i]["gene"],
            fontsize=font,
            style="italic",
            color=ink,
            ha="left",
            va="bottom",
            gid=tag + f"gene-name-{i}",
        )
    _patches(ax, boxes, ink, 2, tag + "gene-exons")
    return omitted


def paint(fig, p, box, *, dpi, label="", depth=None, tracks=None, reference_height=None):
    """Draw into an absolute rectangle measured in points on one shared Figure."""
    s = p.settings
    ox, oy, w, h = box
    W, H = map(float, fig.get_size_inches() * 72)
    size = s.font_pt or min(9, max(5.5, min(w * 0.034, h * 0.071)))
    margin, width = w * 0.033, w * 0.934
    footer, gap = size * 1.93, size * 0.30
    top = h - 0.30 * size
    tag = "panel-" + (label or "1") + "-"
    depth = p.scale if depth is None else depth
    if depth < p.peak:
        raise ValueError(tr("The selected scale would clip the depth track."))

    def axes(x, y, dx, dy, name, prefix):
        ax = fig.add_axes(((ox + x) / W, (oy + y) / H, dx / W, dy / H))
        ax.set_gid(prefix + name)
        for spine in ax.spines.values():
            spine.set_color(_shade(s, AXIS))
        return ax

    title = s.title
    if label:
        title = title or p.region
    if p.zoom:
        title = "Detail · " + (title or p.region)
    if title:
        title_len = width
        title_x = ox + margin
        if label:
            fig.text(
                title_x / W,
                (oy + top) / H,
                label,
                fontsize=size * 1.22,
                weight="bold",
                va="top",
                color=_shade(s, INK),
                gid=tag + "letter",
            )
            title_x += size * 1.62
            title_len -= size * 1.62
            if p.phase_note:
                # Keep the independent-block caveat on the exported page even
                # when the smallest row groups cannot take a badge.
                note_size = min(size * 0.85, width * 0.46 * 10 / _text_width(p.phase_note, 10))
                title_len -= _text_width(p.phase_note, note_size) + size * 0.75
                fig.text(
                    (ox + w - margin) / W,
                    (oy + top - size * 0.11) / H,
                    p.phase_note,
                    fontsize=note_size,
                    weight="bold",
                    ha="right",
                    va="top",
                    color=_shade(s, "#874402"),
                    gid=tag + "phase-warning",
                )
        title_size = min(size * 1.13, title_len / max(1, _text_width(title, 10)) * 10)
        if title_size < 5:
            raise ValueError(tr("The title does not fit on one line. Shorten it or widen the panel."))
        fig.text(
            title_x / W,
            (oy + top) / H,
            title,
            fontsize=title_size,
            weight="bold",
            va="top",
            color=_shade(s, INK),
            gid=tag + "title",
        )
        top -= size * 1.65
    tracks = tracks or Tracks.of(p)
    frames = _frames(p, margin, width, size)
    views = list(zip(p.views, frames, (tag, tag + "linked-")))
    hidden = {}
    if tracks.phase:
        if p.phase_note:
            fig.text(
                (ox + margin) / W,
                (oy + top) / H,
                p.phase_note,
                fontsize=min(0.9 * size, width * 0.072),
                weight="bold",
                va="top",
                color=_shade(s, "#874402"),
                gid=tag + "phase-warning",
            )
        top -= size * 1.2
    if tracks.windows:
        for view, (x, _), name in views if p.partner else ():
            fig.text(
                (ox + x) / W,
                (oy + top) / H,
                view.contig,
                fontsize=size * 0.94,
                weight="bold",
                va="top",
                color=_shade(s, AXIS),
                gid=name + "contig",
            )
        top -= size * 1.25
    if tracks.event:
        for view, (x, wide), name in views if p.event and not p.event.local and s.labels else ():
            _, first, last = region_parts(view.region)
            track = axes(x, top - size * 1.2, wide, size * 1.2, "event-track", name)
            _event_track(track, view, first - 1, last, size, wide, name)
        top -= size * 1.3
    if tracks.variants:
        for view, (x, wide), name in views:
            if not view.variants:
                continue
            _, first, last = region_parts(view.region)
            track = axes(x, top - size * 0.78, wide, size * 0.78, "vcf", name)
            track.set(xlim=(first - 1, last), ylim=(0, 1))
            track.set_axis_off()
            track.axhline(0.5, color=_shade(s, "#DDD4E0"), lw=0.4, zorder=0)
            track.scatter(
                [x + 0.5 for x in view.variants],
                [0.5] * len(view.variants),
                s=(size * 0.55) ** 2,
                marker="D",
                color=_shade(s, VCF),
                lw=0,
                clip_on=False,
                gid=name + "variants",
            )
        top -= size * 0.78
    if tracks.genes:
        gene_h = size * 1.75 * tracks.genes
        for view, (x, wide), name in views:
            if view.genes:
                _, first, last = region_parts(view.region)
                track = axes(x, top - gene_h, wide, gene_h, "genes", name)
                hidden[name] = _gene_track(track, view, first - 1, last, size, wide, tracks.genes, name)
        top -= gene_h + size * 0.3
    exon_h = size * 1.07 if tracks.features else 0
    total = top - footer - gap - exon_h
    # Shared depth must have identical physical height even in unequal frames.
    cov_h = (total if reference_height is None else total - (h - reference_height)) * 0.235
    rows_h = total - cov_h
    if rows_h < size * 3:
        raise ValueError(tr("Panel too short. Increase the height or reduce the font size."))
    nlines = max(len(p.pile["rows"]), 12)
    reports = []
    for view, frame, name in views:
        _, start, end = region_parts(view.region)
        left, span = start - 1, end - start + 1
        x, wide = frame
        info = _preflight(view, box, (W, H), frame, footer, rows_h, nlines, dpi, size, depth)
        if hidden.get(name):
            info["warnings"].append(tr("{} gene name(s) omitted to avoid overlap.", hidden[name]))
        ac = axes(x, footer + rows_h + gap, wide, cov_h + exon_h, "coverage", name)
        ar = axes(x, footer, wide, rows_h, "alignments", name)
        for ax in (ac, ar):
            ax.set_xlim(left, end)
            ax.set_yticks([])
            ax.spines[["top", "right"]].set_visible(False)
        ac.spines["left"].set_visible(False)
        ac.set_xticks([])
        _ticks(ar, start, end, wide, size * 0.94, None if p.zoom or p.partner else s.tick_step)
        ar.tick_params(axis="x", colors=_shade(s, AXIS))
        bounds = _coverage(ac, view, left, end, size, wide, depth * 1.035, cov_h, exon_h, name, info)
        ar.set_ylim(nlines - 0.5, -0.5)
        row_pt = rows_h / nlines
        _row_geometry(ar, view, bounds, span, row_pt, name)
        if s.clip_after is not None and left <= s.clip_after <= end and not view.linked:
            for i, ax in enumerate((ac, ar)):
                ax.axvline(
                    s.clip_after,
                    ls=(0, (3, 1.8)),
                    color=_shade(s, "#202A39"),
                    lw=0.66,
                    zorder=4,
                    gid=name + f"clip-guide-{i}",
                )
        _separate(ar, view, left, end, wide, size, row_pt, name, info)
        reports.append(info)
    if p.partner:
        reports[0]["partner"] = reports[1]
        reports[0]["warnings"].extend(m for m in reports[1]["warnings"] if m not in reports[0]["warnings"])
    return reports[0]
