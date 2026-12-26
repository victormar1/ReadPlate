"""Check page typography in physical units without rasterizing the entire sheet."""

from __future__ import annotations

from matplotlib.backends.backend_agg import RendererAgg


def _measure_text(fig, renderer):
    # Check artist extents, including tick labels. Never retain their text in the audit.
    for item in fig.texts:
        yield item, item.get_gid() or ""
    for axis in fig.axes:
        if not axis.get_visible():
            continue
        for item in axis.texts:
            yield item, axis.get_gid() or ""
        if axis.axison:
            for item in axis.get_xticklabels() + axis.get_yticklabels():
                yield item, axis.get_gid() or ""


def _extents(fig):
    old = fig.dpi
    try:
        # Higher than screen resolution, with a tiny scratch surface even for tall plates.
        fig.set_dpi(288)
        renderer = RendererAgg(1, 1, fig.dpi)
        for item, gid in _measure_text(fig, renderer):
            if not (item.get_visible() and item.get_text().strip()):
                continue
            box = item.get_window_extent(renderer)
            owner = gid.split("-")[1] if gid.startswith("panel-") else "page"
            yield owner, item.get_fontsize(), tuple(float(v) / 4 for v in box.extents)
    finally:
        fig.set_dpi(old)


def print_check(fig, panels, rectangles, png):
    """Report likely collisions, cutoffs and print thresholds separately from SVG fidelity."""
    limits = {"page": (0, 0, *map(float, fig.get_size_inches() * 72))}
    issues = {}
    sizes = {}

    def alert(key, code):
        issues[key, code] = issues.get((key, code), 0) + 1

    for p, (x, y, w, h) in zip(panels, rectangles, strict=True):
        key = p["letter"]
        limits[key] = (x, y, x + w, y + h)
        if png and p["row_px"] * p["row_fill"] < 1:
            alert(key, "thin_rows")
        if png and p["row_fill"] < 1 and p["row_px"] * (1 - p["row_fill"]) < 0.5:
            alert(key, "thin_gaps")
        if p.get("suggested_window_bp") is not None:
            alert(key, "narrow_target")
        if p["warnings"]:
            # Keep scientific warnings in the panel report, independent of print quality.
            if p.get("omitted_features") or p.get("omitted_badges"):
                alert(key, "hidden_labels")
    active = []
    for owner, size, (left, bottom, right, top) in sorted(_extents(fig), key=lambda entry: entry[2][1]):
        sizes[owner] = min(size, sizes.get(owner, size))
        if size < 5:
            alert(owner, "small_text")
        x0, y0, x1, y1 = limits[owner]
        if min(left - x0, bottom - y0, x1 - right, y1 - top) < -0.25:
            alert(owner, "outside")
        active = [other for other in active if other[3] - bottom > 0.5]
        for previous, a, b, c in active:
            if min(right, b) - max(left, a) > 0.5 and min(top, c) - bottom > 0.5:
                alert(owner if previous == owner else "page", "overlap")
        active.append((owner, left, right, top))
    return dict(
        status="review" if issues else "clear",
        minimum_pt={key: round(value, 3) for key, value in sizes.items()},
        issues=[dict(panel=key, code=code, count=count) for (key, code), count in sorted(issues.items())],
    )
