"""Portable print styles and plate coordinates. No input bindings or alignment filters."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from .messages import tr
from .settings import EXPORT_STYLE, Settings

PAGE = {"width_mm", "height_mm", "dpi"}
INKS = EXPORT_STYLE - PAGE - {"title"}
SCHEMA = "readplate.style.v1"


def check_style(document):
    """Validate the entire document, even fields the recipient will override."""
    if (
        not isinstance(document, dict)
        or set(document) != {"schema", "settings"}
        or document["schema"] != SCHEMA
        or not isinstance(document["settings"], dict)
        or not document["settings"]
        or document["settings"].keys() - (INKS | PAGE)
    ):
        raise ValueError(tr("Choose a ReadPlate print style. Only print settings are allowed."))
    values = document["settings"]
    # A plate can be wider than a single panel and exports have different pixel limits.
    width = values.get("width_mm", 90)
    if type(width) not in (int, float) or not 55 <= width <= 400:
        raise ValueError(tr("Plate width must be 55–400 mm and panel height 30–160 mm."))
    Settings(region="syn1:1-10", **{**values, "width_mm": 55}).validate()
    return dict(values)


def load_style(path):
    from .sources import input_file

    file = input_file(path, "JSON")
    if file.stat().st_size > 8192:
        raise ValueError(tr("Choose a ReadPlate print style. Only print settings are allowed."))
    return check_style(json.loads(file.read_text(encoding="utf-8-sig")))


def style_plan(plan, values):
    """Page dimensions refer to the sheet. A custom arrangement retains its boxes."""
    for job in plan["jobs"]:
        job["settings"].update({k: v for k, v in values.items() if k in INKS})
    for key in PAGE & values.keys():
        plan["options"]["panel_height_mm" if key == "height_mm" else key] = values[key]


@dataclass(frozen=True)
class Frame:
    x: float
    y: float
    width: float
    height: float

    @property
    def bottom(self):
        return self.y + self.height

    def overlaps(self, other):
        return (
            min(self.x + self.width, other.x + other.width) - max(self.x, other.x) > 1e-7
            and min(self.bottom, other.bottom) - max(self.y, other.y) > 1e-7
        )


def arrange(count, columns, width, height, frames):
    """Use millimetres from the upper left of the page body. Edges may touch."""
    if frames is None:
        w = width / columns
        if w < 55:
            raise ValueError(
                tr(
                    "At least {} mm required for {} columns. Reduce the column count.",
                    columns * 55,
                    columns,
                )
            )
        return [Frame(i % columns * w, i // columns * height, w, height) for i in range(count)]
    if not isinstance(frames, list) or len(frames) != count:
        raise ValueError(tr("Provide one frame per panel or return to the grid."))
    result = []
    for i, raw in enumerate(frames):
        letter = chr(65 + i)
        if (
            not isinstance(raw, dict)
            or set(raw) != {"x", "y", "width", "height"}
            or any(
                type(v) not in (int, float) or not -5000 <= v <= 5000 or not math.isfinite(v)
                for v in raw.values()
            )
        ):
            raise ValueError(tr("Panel {} needs numeric x, y, width and height in mm.", letter))
        box = Frame(**raw)
        if (
            min(box.x, box.y) < 0
            or box.width < 55
            or not 30 <= box.height <= 160
            or box.x + box.width > width + 1e-7
            or box.bottom > 4160
        ):
            raise ValueError(
                tr("Panel {} must fit the page, be at least 55 mm wide and 30–160 mm high.", letter)
            )
        for j, other in enumerate(result):
            if box.overlaps(other):
                raise ValueError(
                    tr("Panels {} and {} overlap. Move or resize one of them.", chr(65 + j), letter)
                )
        result.append(box)
    return result
