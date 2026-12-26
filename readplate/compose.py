"""Vector plate built from one or more prepared ReadPlate analyses.

Each preflight report refers to the full page, with the origin at top left.
The exported SVG is checked against the selected rows without reopening BAMs.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, replace
from pathlib import Path
from string import ascii_uppercase

from matplotlib.lines import Line2D

from .audit import file_digest
from .brief import plate_evidence
from .fidelity import audit_svg
from .inspection import layers
from .messages import tr
from .printcheck import print_check
from .publication import arrange
from .render import (
    AXIS,
    BASE,
    CLIP,
    EXON,
    FORMATS,
    GENE,
    INK,
    INSERTION,
    JOIN,
    PT_PER_MM,
    SPLIT_LINK,
    VCF,
    Figure,
    Tracks,
    _shade,
    _text_width,
    formats_for_export,
    inverted,
    paint,
    palette,
    prepare_panel,
    save_figure,
    style,
)


def _drawn(panels, key):
    """Whether any window of any panel shows this kind of mark."""
    return any(
        layer.get(key)
        for panel in panels
        for view in panel.views
        for row in view.pile["rows"]
        for layer in layers(row)
    )


def _key(panels):
    """Only show symbols occurring in the rendered geometry."""
    s = panels[0].settings
    colors = palette(s)
    present = {row["hp"] for panel in panels for row in panel.pile["rows"]}
    present.update(
        int(hp)
        for panel in panels
        if panel.settings.depth_by_hp
        for view in panel.views
        for hp, depth in view.pile.get("coverage_hp", {}).items()
        if any(depth)
    )
    entries = [
        (name, colors[hp], "bar") for hp, name in ((1, "HP1"), (2, "HP2"), (0, "Unphased")) if hp in present
    ]
    for key, name, color, kind in (
        ("inverted", "Inverted segment", inverted(colors[min(present - {0}, default=0)]), "bar"),
        ("joins", "Joined end", JOIN, "tick"),
        ("skips", "Reference skip", "#63788C", "line"),
        ("splits", "Split read", SPLIT_LINK, "dash"),
        ("clips", "Soft clip", CLIP, "dots"),
        ("ins", "Insertion", INSERTION, "tick"),
    ):
        if _drawn(panels, key):
            entries.append((name, color if key == "inverted" else _shade(s, color), kind))
    views = [view for panel in panels for view in panel.views]
    if any(v.variants for v in views):
        entries.append(("VCF site", _shade(s, VCF), "diamond"))
    if any(v.features for v in views):
        entries.append(("BED interval", _shade(s, EXON), "bar"))
    if any(v.genes for v in views):
        entries.append(("Gene", _shade(s, GENE), "bar"))
    if any(v.pile["sites"] for v in views):
        for base in "ACGT":
            if any(site["counts"].get(base, 0) for v in views for site in v.pile["sites"]):
                entries.append((base, _shade(s, BASE[base]), "tick"))
    return entries


def _wrap(entries, width, font):
    """Compute legend line breaks in points rather than counting characters."""
    lines = []
    line, extent = [], 0
    for name, color, kind in entries:
        size = _text_width(name, font) + font * 3.25
        if line and extent + size > width:
            lines.append((line, extent))
            line, extent = [], 0
        line.append((name, color, kind, extent))
        extent += size
    if line:
        lines.append((line, extent))
    return lines


def _legend(fig, lines, W, H, font, grey):
    color = "#353535" if grey else INK
    for i, (items, extent) in enumerate(reversed(lines)):
        y = (font * (1.14 + i * 1.72)) / H
        for j, (name, ink, kind, delta) in enumerate(items):
            x = ((W - extent) / 2 + delta + 0.48 * font) / W
            width = 1.5 * font / W
            if kind in ("diamond", "tick"):
                symbol = Line2D(
                    [x + width * 0.5],
                    [y],
                    marker="D" if kind == "diamond" else "|",
                    ms=font * 0.7 if kind == "diamond" else font * 0.9,
                    mew=0 if kind == "diamond" else 2,
                    color=ink,
                    transform=fig.transFigure,
                )
            else:
                symbol = Line2D(
                    [x, x + width],
                    [y, y],
                    color=ink,
                    transform=fig.transFigure,
                    lw={"line": 0.7, "dash": 0.9, "dots": 1.5, "bar": font * 0.36}[kind],
                    ls={"dots": (0, (0.8, 1.15)), "dash": (0, (3.4, 1.7))}.get(kind, "-"),
                    solid_capstyle="butt",
                )
            symbol.set_gid(f"legend-{i}-{j}")
            fig.add_artist(symbol)
            fig.text(
                x + width + font * 0.42 / W,
                y,
                name,
                size=font,
                color=color,
                va="center",
                gid=f"legend-text-{i}-{j}",
            )


def _caption(panels, reports, common):
    text = [
        "Read alignments by haplotype. Coordinates are 1-based, with both endpoints included.",
        f"All depth tracks share a 0–{common:,}× scale."
        if common
        else "Depth scales vary by panel. Compare numeric maxima rather than relative track heights.",
        "Depth includes all eligible alignments before display sampling. Row proportions are not allele fractions.",
        "HP labels are local to a phase set. They do not imply shared parental origin across panels.",
    ]
    for letter, p, r in zip(ascii_uppercase, panels, reports):
        hp_names = (("1", "HP1"), ("2", "HP2"), ("0", "unassigned"))
        values = ", ".join(
            f"{name} {p.pile['shown'][k]}/{p.pile['available'][k]}"
            for k, name in hp_names
            if p.pile["available"][k]
        )
        if p.pile.get("multiple_ps"):
            values = (
                f"{sum(p.pile['shown'].values())}/{sum(p.pile['available'].values())} across phase sets"
            )
        where = f"{p.region} linked to {p.partner.region}" if p.partner else p.region
        line = f"{letter}. {where}. MAPQ ≥ {p.settings.mapq}. Peak depth {p.peak:,}×."
        if p.zoom:
            line += (
                f" Detail of {p.settings.region}. Row selection and order are inherited from the parent."
                f" {r['rows_with_bases']}/{r['nrows']} rows contain aligned bases in this detail."
            )
        unit = "reads" if p.settings.split_reads else "alignments"
        line += f" Shown/eligible {unit} in the source window, {values}."
        if p.settings.phase == "whatshap":
            line += " Reads were assigned with WhatsHap."
        elif p.pile["available"]["1"] or p.pile["available"]["2"]:
            line += f" Grouping follows {r.get('alignment_format', 'BAM')} HP tags."
        else:
            line += " No haplotype was assigned."
        if p.phase_note:
            line += f" {p.phase_note}."
        if p.settings.depth_by_hp:
            line += " Depth is stacked by HP group."
        if evidence := plate_evidence(p.pile.get("analysis", {}), p.settings.region):
            line += (" Parent window. " if p.zoom else " ") + evidence
        text.append(line)
    if any(p.event or p.settings.clip_after is not None for p in panels):
        text.append("Dashed vertical guides indicate user-defined boundaries, not automated calls.")
    if any(p.partner for p in panels):
        text.append("Linked windows show the same reads in the same rows.")
    if _drawn(panels, "joins"):
        text.append(
            "Each read keeps one row. Dark ends mark where a segment continues in another one. "
            "Segments that cover the same bases share the height of the row."
        )
    if _drawn(panels, "inverted"):
        text.append("A lighter tint marks the segment between the boundaries of an inversion.")
    if _drawn(panels, "clips"):
        text.append(
            "Dotted lines project terminal soft-clipped lengths, without assigning reference positions."
        )
    if _drawn(panels, "skips"):
        text.append("Thin bridges mark reference skips (N). Internal deletion gaps (D) are unfilled.")
    if _drawn(panels, "splits"):
        text.append(
            "Dashed links join two alignment records of one read. They are neither D nor N operations."
        )
    if any(v.genes for p in panels for v in p.views):
        text.append("Gene models show one transcript per gene. Coding exons are thicker.")
    if any(v.variants for p in panels for v in p.views):
        text.append("VCF diamonds show variant anchors only.")
    return "\n\n".join(text) + "\n"


def _check_layout(columns, width_mm, panel_height_mm, dpi, title, shared_depth, legend):
    if type(columns) is not int or not 1 <= columns <= 4:
        raise ValueError(tr("Choose between 1 and 4 columns."))
    if (
        type(width_mm) not in (int, float)
        or not 55 <= width_mm <= 400
        or type(panel_height_mm) not in (int, float)
        or not 30 <= panel_height_mm <= 160
    ):
        raise ValueError(tr("Plate width must be 55–400 mm and panel height 30–160 mm."))
    if type(dpi) is not int or not 150 <= dpi <= 1200:
        raise ValueError(tr("Resolution must be 150–1,200 dpi."))
    if not isinstance(title, str) or not title.isprintable() or len(title) > 160:
        raise ValueError(tr("Use a single-line plate title of at most 160 characters."))
    if type(shared_depth) is not bool or type(legend) is not bool:
        raise ValueError(tr("Invalid legend or depth option."))


def compose(
    folder: Path,
    panels: list[dict],
    *,
    columns=2,
    width_mm=180,
    panel_height_mm=46,
    dpi=600,
    shared_depth=True,
    legend=True,
    title="",
    formats=FORMATS,
    frames=None,
):
    """Create one editable vector page and a human-readable, path-free caption.

    Each entry is a prepared session result. A nested 'zoom' (1-based inclusive)
    clips its geometry while retaining every parent row. The caller owns staging.
    """
    if not isinstance(panels, list) or not 1 <= len(panels) <= 26:
        raise ValueError(tr("A plate requires 1–26 panels."))
    _check_layout(columns, width_mm, panel_height_mm, dpi, title, shared_depth, legend)
    formats = formats_for_export(formats)
    prepared = [
        prepare_panel(p["settings"], p["pile"], p.get("features", ()), p.get("variants", ()), p.get("zoom"))
        for p in panels
    ]
    columns = min(columns, len(prepared))
    boxes = arrange(len(prepared), columns, width_mm, panel_height_mm, frames)
    row_count = math.ceil(len(prepared) / columns) if frames is None else len({box.y for box in boxes})
    cell_mm = min(box.width for box in boxes)
    if legend and len({(tuple(palette(p.settings).values()), p.settings.grayscale) for p in prepared}) > 1:
        raise ValueError(tr("Palettes differ. Match all palettes or disable the shared legend."))
    common = None
    if shared_depth:
        limits = {p.settings.depth_max for p in prepared if p.settings.depth_max is not None}
        if len(limits) > 1:
            raise ValueError(tr("Fixed depth ceilings differ. Select one scale for the plate."))
        common = next(iter(limits)) if limits else max(p.scale for p in prepared)
        if any(p.peak > common for p in prepared):
            raise ValueError(tr("The shared depth ceiling is too low for at least one panel."))
    else:
        for p in prepared:
            p.settings = replace(p.settings, depth_scale=True)
    # Reserve identical tracks for every panel. Mixed PS notes share the title.
    # Equal depths must have equal physical height on a common scale.
    tracks = Tracks.shared(prepared)
    W, w, h = width_mm * PT_PER_MM, cell_mm * PT_PER_MM, min(box.height for box in boxes) * PT_PER_MM
    automatic = min(9, max(5.5, min(w * 0.034, h * 0.071)))
    font = min(p.settings.font_pt or automatic for p in prepared)
    uniform = any((p.settings.font_pt or automatic) != font for p in prepared)
    for p in prepared:
        p.settings = replace(p.settings, font_pt=font)
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    for name in [f"plate.{fmt}" for fmt in formats] + ["plate.json", "legend.txt"]:
        if (folder / name).exists() or (folder / name).is_symlink():
            raise ValueError(tr("Output already exists. Create the plate in an empty directory."))
    with style():
        entries = _key(prepared) if legend else []
        key_size = min(8.5, font)
        key_lines = _wrap(entries, W - 0.066 * w, key_size)
        header_size = min(12, max(8, font * 1.3))
        depth_text = f"Shared depth 0–{common:,}×" if common else "Independent depth scales"
        scale_size = min(font * 0.92, (W - 0.066 * w) * 10 / _text_width(depth_text, 10))
        scale_w = _text_width(depth_text, scale_size)
        stacked = title and _text_width(title, header_size) + scale_w + 14 > W - 0.066 * w
        header = header_size * 1.72 + (scale_size * 1.4 if stacked else 0)
        footer = (len(key_lines) * 1.72 + 0.35) * key_size if key_lines else 0
        H = max(box.bottom for box in boxes) * PT_PER_MM + header + footer
        if "png" in formats and W * H * (dpi / 72) ** 2 > 75_000_000:
            raise ValueError(tr("Plate PNG too large. Reduce the resolution or panel count."))
        fig = Figure(figsize=(W / 72, H / 72))
        grey = all(p.settings.grayscale for p in prepared)
        if title:
            title_size = min(header_size, (W - 0.066 * w) * 10 / _text_width(title, 10))
            if title_size < 5:
                raise ValueError(tr("Shorten the plate title or increase the width."))
            fig.text(
                0.033 * w / W,
                1 - 0.22 * header_size / H,
                title,
                weight="bold",
                size=title_size,
                va="top",
                color="#242424" if grey else INK,
                gid="plate-title",
            )
        fig.text(
            1 - 0.033 * w / W,
            1 - (header_size * (1.62 if stacked else 0.43)) / H,
            depth_text,
            ha="right",
            va="top",
            fontsize=scale_size,
            color="#555555" if grey else AXIS,
            gid="plate-depth-scale",
        )
        reports, warnings = [], []
        if uniform:
            warnings.append(tr("All panels use the smallest requested font size to align axes."))
        rectangles = []
        for i, (p, box) in enumerate(zip(prepared, boxes, strict=True)):
            letter = ascii_uppercase[i]
            rectangle = (
                box.x * PT_PER_MM,
                H - header - box.bottom * PT_PER_MM,
                box.width * PT_PER_MM,
                box.height * PT_PER_MM,
            )
            rectangles.append(rectangle)
            info = paint(
                fig,
                p,
                rectangle,
                dpi=dpi,
                label=letter,
                depth=common,
                tracks=tracks,
                reference_height=h if shared_depth else None,
            )
            info["letter"] = letter
            info["shared_depth"] = shared_depth
            if kind := panels[i].get("stats", {}).get("alignment_format"):
                info["alignment_format"] = kind
            reports.append(info)
            for message in dict.fromkeys(p.pile.get("warnings", []) + info["warnings"]):
                warnings.append(f"{letter} · {message}")
        _legend(fig, key_lines, W, H, key_size, grey)
        checks = print_check(fig, reports, rectangles, "png" in formats)
        if checks["issues"]:
            warnings.append(tr("Check the final print size. See print_check in plate.json."))
        proofs = save_figure(fig, folder, "plate", formats, dpi)
        fig.clear()
    audit_svg(folder / "plate.svg", proofs, [panel["pile"] for panel in panels], reports)
    caption = _caption(prepared, reports, common)
    (folder / "legend.txt").write_text(caption, encoding="utf-8")
    report = dict(
        panels=reports,
        layout="free" if frames is not None else "grid",
        frames=[asdict(box) for box in boxes],
        body_top_mm=round(header / PT_PER_MM, 6),
        print_check=checks,
        warnings=warnings,
        exports=proofs,
        legend_sha256=file_digest(folder / "legend.txt"),
        columns=columns,
        rows=row_count,
        width_mm=width_mm,
        height_mm=round(H / PT_PER_MM, 4),
        panel_height_mm=panel_height_mm,
        dpi=dpi,
        shared_depth=shared_depth,
        depth_limit=common,
        legend=[entry[0] for entry in entries],
        formats=list(formats),
        title=title,
    )
    (folder / "plate.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
