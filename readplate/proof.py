"""Postflight of ReadPlate's single-page Matplotlib exports, without rendering PDFs."""

from __future__ import annotations

import math
import re
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

from .messages import tr


def _dimensions(width_pt, height_pt, width_mm, height_mm):
    observed = (width_pt * 25.4 / 72, height_pt * 25.4 / 72)
    if not all(math.isclose(a, b, abs_tol=0.01) for a, b in zip(observed, (width_mm, height_mm))):
        raise ValueError(tr("Physical dimensions differ from the requested figure."))
    return {"width_mm": round(observed[0], 5), "height_mm": round(observed[1], 5)}


def _png(path, width, height, dpi):
    # Pillow's verify() stops at the IEND tag, even if its own CRC was lost.
    with path.open("rb") as stream:
        stream.seek(-12, 2)
        if stream.read() != b"\0\0\0\0IEND\xaeB\x60\x82":
            raise ValueError(tr("Invalid PNG end marker."))
    with Image.open(path, formats=["PNG"]) as image:
        w, h = image.size
        if abs(w - width * dpi / 25.4) > 1.000001 or abs(h - height * dpi / 25.4) > 1.000001:
            raise ValueError(tr("Incorrect dimensions in pixels."))
        stored = image.info.get("dpi")
        if stored and any(not math.isclose(x, dpi, abs_tol=0.02) for x in stored):
            raise ValueError(tr("PNG resolution differs from the requested value."))
        image.verify()  # Check chunk CRCs before decoding all pixel data.
    with Image.open(path, formats=["PNG"]) as image:
        image.load()
    return {
        "width_px": w,
        "height_px": h,
        "width_mm": round(w * 25.4 / dpi, 5),
        "height_mm": round(h * 25.4 / dpi, 5),
        "dpi": dpi,
        "readable": True,
    }


def _svg(path, width, height):
    data = path.read_bytes()
    if re.search(rb"<!ENTITY|<\?xml-stylesheet", data, re.I):
        raise ValueError(tr("External SVG references are forbidden."))
    root = ET.fromstring(data)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError(tr("Missing SVG root element."))
    # Matplotlib writes dimensions in points, with the same units in viewBox.
    points = []
    for axis in ("width", "height"):
        size = root.get(axis, "")
        if not size.endswith("pt"):
            raise ValueError(tr("SVG physical unit missing."))
        points.append(float(size[:-2]))
    result = _dimensions(*points, width, height)
    view = list(map(float, root.get("viewBox", "").replace(",", " ").split()))
    if len(view) != 4 or view[:2] != [0, 0]:
        raise ValueError(tr("Invalid viewBox."))
    _dimensions(*view[2:], width, height)
    geometry = text = 0
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag in {"image", "feimage", "foreignobject", "script"}:
            raise ValueError(tr("Embedded image or object in SVG."))
        if tag in {"rect", "circle", "ellipse", "polygon", "polyline", "line"} or (
            tag == "path" and node.get("d", "").strip()
        ):
            geometry += 1
        if tag == "text" and "".join(node.itertext()).strip():
            text += 1
        # Ignore descriptive RDF metadata and the SVG namespace. Only references
        # capable of loading resources are relevant for a self-contained figure.
        for key, value in node.attrib.items():
            if key.rsplit("}", 1)[-1].lower() in {"href", "src", "base"} and not value.strip().startswith(
                "#"
            ):
                raise ValueError(tr("External reference in SVG."))
        styles = [*node.attrib.values()]
        if tag == "style":
            styles.append(node.text or "")
        for value in styles:
            if re.search(r"@import\b", value, re.I) or any(
                not ref.strip(" \t\r\n'\"").startswith("#")
                for ref in re.findall(r"url\s*\(([^)]*)\)", value, re.I)
            ):
                raise ValueError(tr("External reference in SVG style."))
    if not geometry:
        raise ValueError(tr("No SVG geometry found."))
    return dict(result, geometry=geometry, text=text, images=0, external_refs=0)


def _pdf(path, width, height):
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise ValueError(tr("Incomplete PDF."))
    if re.search(rb"/Subtype\s*/Image\b", data):
        raise ValueError(tr("Image XObject in PDF."))
    boxes = re.findall(rb"/MediaBox\s*\[([^]]+)\]", data)
    if len(boxes) != 1:
        raise ValueError(tr("A single PDF MediaBox is required."))
    left, bottom, right, top = map(float, boxes[0].split())
    result = _dimensions(right - left, top - bottom, width, height)
    # Matplotlib emits one indirect content stream, with optional FlateDecode.
    # Examine only this stream, never embedded font programs or PDF metadata.
    ref = re.search(rb"/Contents\s+(\d+)\s+0\s+R\b", data)
    if ref is None:
        raise ValueError(tr("Missing PDF page content."))
    stream = re.search(rb"(?m)^" + ref[1] + rb" 0 obj\s*<<(.*?)>>\s*stream\r?\n", data, re.S)
    if stream is None:
        raise ValueError(tr("Missing PDF graphics stream."))
    body, separator, _ = data[stream.end() :].partition(b"\nendstream")
    if not separator:
        raise ValueError(tr("Truncated PDF stream."))
    if b"/FlateDecode" in stream[1]:
        body = zlib.decompress(body)
    geometry = len(re.findall(rb"(?<!\S)(?:m|re)(?!\S)", body))
    text = len(re.findall(rb"(?<!\S)(?:TJ|Tj)(?!\S)", body))
    if not geometry:
        raise ValueError(tr("No PDF geometry found."))
    return dict(result, geometry=geometry, text=text, images=0)


def inspect_exports(folder, name, width_mm, height_mm, dpi, formats):
    """Validate requested files. Text counts are informative, never mandatory."""
    if isinstance(formats, str):
        formats = (formats,)
    if not formats or not all(math.isfinite(x) and x > 0 for x in (width_mm, height_mm, dpi)):
        raise ValueError(tr("Invalid formats, dimensions or resolution."))
    report = {}
    for fmt in formats:
        if fmt not in ("png", "svg", "pdf"):
            raise ValueError(tr("Unknown output format."))
        path = Path(folder) / f"{name}.{fmt}"
        try:
            if fmt == "png":
                report[fmt] = _png(path, width_mm, height_mm, dpi)
            elif fmt == "svg":
                report[fmt] = _svg(path, width_mm, height_mm)
            else:
                report[fmt] = _pdf(path, width_mm, height_mm)
        except (
            OSError,
            ValueError,
            SyntaxError,
            zlib.error,
            ET.ParseError,
            Image.DecompressionBombError,
        ) as error:
            raise ValueError(tr("{} check failed. {}", fmt.upper(), error)) from error
    return report
