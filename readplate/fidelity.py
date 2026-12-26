"""Reconcile serialized SVG geometry with the analysis before releasing a figure.

The reference is the selected rows and pre-sampling depth in memory. This does
not validate upstream alignment, sampling, variant interpretation, visibility
under annotations or the colour of individual base and insertion marks.
"""

from __future__ import annotations

import hashlib
import math
import re
from itertools import zip_longest
from xml.etree import ElementTree as ET

from .messages import tr
from .settings import region_parts

# SVG output rounds coordinates to six decimals in points. A referenced path
# can incur another rounding when translated back onto the figure.
TOLERANCE_PT = 0.000003
GROUPS = (1, 2, 0)


def _require(ok, section):
    if not ok:
        raise ValueError(section)


def _fixed(node, section, *, clipped=False):
    """Keep the geometry in the single page coordinate system used by the renderer."""
    _require("transform" not in node.attrib, section)
    if not clipped:
        _require("clip-path" not in node.attrib, section)
    style = node.get("style", "")
    if style:
        _require(not re.search(r"(?:^|;)\s*(?:transform|clip-path)\s*:", style, re.I), section)


def _group(parent, node, section):
    # Looking up an ID alone would accept a detached group in <defs> or a
    # transformed wrapper. Matplotlib emits our named groups as direct children.
    _require(node in parent and node.tag == "{http://www.w3.org/2000/svg}g", section)
    _fixed(node, section)


def _points(path, offset=(0, 0)):
    """Parse only the absolute, straight-line paths emitted by ReadPlate."""
    _require(path is not None and "transform" not in path.attrib, "SVG path")
    data = path.get("d", "").strip().rstrip("Zz")
    # Avoid a large second array of strings for a dense depth track.
    tokens = data.split() if len(data) < 65536 else (t[0] for t in re.finditer(r"\S+", data))
    it = iter(tokens)
    for i, op in enumerate(it):
        _require(op == ("L" if i else "M"), "SVG command")
        yield float(next(it, "nan")) + offset[0], float(next(it, "nan")) + offset[1]


def _parts(row):
    """Independent reading of a row. (geometry, first and last fraction of the row height)."""
    if not row.get("layers"):
        return [(row, 0.0, 1.0)]
    result = []
    for layer in row["layers"]:
        n, count = layer["lane"], layer["lanes"]
        middle, half = (n + 0.5) / count, 0.5 / count * (0.84 if count > 1 else 1)
        result.append((layer, middle - half, middle + half))
    return result


def _runs(row, kind, left, end):
    """Independently crop the original selection, keeping empty row positions."""
    previous = None
    for a, b in row[kind]:
        a, b = max(a, left), min(b, end)
        if a >= b:
            continue
        if previous is not None:
            if kind == "blocks" and previous[1] == a:
                # Insertions and adjacent M, = or X operations leave no horizontal gap.
                previous = previous[0], b
                continue
            yield previous
        previous = a, b
    if previous is not None:
        yield previous


class _PanelAudit:
    def __init__(self, ids, width, height, info):
        self.ids = ids
        linked = "linked-" if info.get("linked_window") else ""
        self.prefix = "panel-" + info.get("letter", "1") + "-" + linked
        _, start, self.end = region_parts(info["region"])
        self.left = start - 1
        self.x0 = width * info["x0"]
        self.y0 = height * info["y0"]
        self.step = width * (info["x1"] - info["x0"]) / (self.end - self.left)
        self.rows_height = height * (info["y1"] - info["y0"])
        self.pitch = self.rows_height / info["nlines"]
        self.fill = info["row_fill"]
        self.checked_clips = set()
        # A narrow detail at a large chromosome coordinate can lose precision
        # in the absolute-coordinate affine transform before SVG serialization.
        self.xtol = TOLERANCE_PT + 4 * math.ulp(self.end * self.step)

    def x(self, boundary):
        return self.x0 + (boundary - self.left) * self.step

    def compare(self, actual, expected, section):
        for observed, reference in zip_longest(actual, expected):
            _require(observed is not None and reference is not None, section)
            _require(
                abs(observed[0] - reference[0]) <= self.xtol
                and abs(observed[1] - reference[1]) <= TOLERANCE_PT,
                section,
            )

    def check_clip(self, node, top, bottom):
        """A correct path clipped by the wrong viewport can hide an entire read."""
        _fixed(node, "clipped object", clipped=True)
        ref = node.get("clip-path", "")
        key = ref, top, bottom
        if key in self.checked_clips:
            return
        match = re.fullmatch(r"url\(#([^)]+)\)", ref)
        _require(match, "clip reference")
        clip = self.ids[match[1]]
        (rect,) = clip
        _require(clip.tag.endswith("}clipPath") and rect.tag.endswith("}rect"), "clip shape")
        _fixed(clip, "clip transform")
        _fixed(rect, "clip transform")
        _require(clip.get("clipPathUnits", "userSpaceOnUse") == "userSpaceOnUse", "clip units")
        _require("rx" not in rect.attrib and "ry" not in rect.attrib, "rounded clip bounds")
        x, y, w, h = (float(rect.attrib[k]) for k in ("x", "y", "width", "height"))
        self.compare(((x, y), (x + w, y + h)), ((self.x0, top), (self.x(self.end), bottom)), "clip bounds")
        self.checked_clips.add(key)

    def extents(self, part, kind):
        if kind != "joins":
            return _runs(part, kind, self.left, self.end)
        # A mark grows into the segment from the end that continues elsewhere.
        width = max(0.8, (self.end - self.left) / 260)
        return [
            (x - width, x) if side == "L" else (x, x + width)
            for x, side in part.get("joins", ())
            if self.left <= x <= self.end
        ]

    def check_rows(self, rows, kind, gid, hp=None):
        node = self.ids.get(self.prefix + gid)
        if node is not None:
            _group(self.ids[self.prefix + "alignments"], node, gid)
        paths = iter(node if node is not None else ())
        count = 0
        for i, row in enumerate(rows):
            if hp is not None and row["hp"] != hp:
                continue
            top = self.y0 + (i + 0.5 - self.fill / 2) * self.pitch
            height = self.pitch * self.fill
            for part, above, below in _parts(row):
                y0, y1 = top + above * height, top + below * height
                y = (y0 + y1) / 2
                for a, b in self.extents(part, kind):
                    path = next(paths, None)
                    _require(path is not None and path.tag.endswith("}path"), gid)
                    self.check_clip(path, self.y0, self.y0 + self.rows_height)
                    x0, x1 = self.x(a), self.x(b)
                    if kind in ("blocks", "joins"):
                        expected = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
                    else:
                        expected = ((x0, y), (x1, y))
                    self.compare(_points(path), expected, gid)
                    count += 1
        _require(next(paths, None) is None, gid)
        return count

    def check_depth(self, pile, info, shared_stack):
        _, parent, _ = region_parts(info["parent"])
        cut = slice(self.left + 1 - parent, self.end + 1 - parent)
        total = pile["coverage"][cut]
        _require(len(total) == self.end - self.left, "depth span")
        coverage = self.ids[self.prefix + "coverage"]
        patch = coverage.find("./{*}g/{*}path")
        heights = [y for _, y in _points(patch)]
        top, baseline = min(heights), max(heights)
        # The coverage track gets 23.5% of the space shared with the read
        # stack. Its axes may extend higher to accommodate an exon track.
        # On an unequal shared plate the shortest stack fixes this physical
        # height for every track. Longer stacks only make more room for rows.
        track_height = (self.rows_height if shared_stack is None else shared_stack) * 0.235 / 0.765
        _require(baseline < self.y0 and baseline - top >= track_height - TOLERANCE_PT, "depth frame")
        unit = track_height / (1.035 * info["depth_limit"])

        def point(i, value):
            return self.x(self.left + i), baseline - value * unit

        def steps(series, changes, reverse=False):
            end = point(len(series), series[-1])
            if reverse:
                yield end
                yield end
                for i in reversed(changes):
                    yield point(i, series[i])
                    yield point(i, series[i - 1])
                yield point(0, series[0])
            else:
                yield point(0, series[0])
                for i in changes:
                    yield point(i, series[i - 1])
                    yield point(i, series[i])
                yield end
                yield end

        def polygon(first, second):
            changes = [
                i for i in range(1, len(total)) if first[i] != first[i - 1] or second[i] != second[i - 1]
            ]
            yield point(0, second[0])
            yield from steps(first, changes)
            yield point(len(total), second[-1])
            yield from steps(second, changes, reverse=True)

        def check_fill(name, first, second):
            group = self.ids[self.prefix + name]
            _group(coverage, group, name)
            (container,) = group.findall("./{*}g")
            self.check_clip(container, top, baseline)
            (use,) = container
            _require(use.tag.endswith("}use"), name)
            _fixed(use, name)
            ref = use.attrib["{http://www.w3.org/1999/xlink}href"]
            _require(ref.startswith("#"), name)
            offset = float(use.get("x", "0")), float(use.get("y", "0"))
            shape = self.ids[ref[1:]]
            _require(shape.tag.endswith("}path"), name)
            _fixed(shape, name)
            self.compare(_points(shape, offset), polygon(first, second), name)

        group = self.ids[self.prefix + "depth-outline"]
        _group(coverage, group, "depth-outline")
        (outline,) = group
        _require(outline.tag.endswith("}path"), "depth-outline")
        self.check_clip(outline, top, baseline)
        changes = [i for i in range(1, len(total)) if total[i] != total[i - 1]]
        self.compare(_points(outline), steps(total, changes), "depth-outline")
        lower = [0] * len(total)
        if info["depth_by_hp"]:
            for hp in GROUPS:
                values = pile["coverage_hp"][str(hp)][cut]
                upper = [a + b for a, b in zip(lower, values, strict=True)]
                if any(values):
                    check_fill(f"depth-hp{hp}", lower, upper)
                else:
                    _require(self.prefix + f"depth-hp{hp}" not in self.ids, "empty depth track")
                lower = upper
            _require(lower == total, "depth sum")
        else:
            check_fill("depth-fill", total, lower)
        return len(total)

    def verify(self, pile, info, digest, shared_stack=None):
        rows = pile["rows"]
        _require(len(rows) == info["nrows"] and all(r["hp"] in GROUPS for r in rows), "rows")
        for gid in ("alignments", "coverage"):
            _group(self.ids["figure_1"], self.ids[self.prefix + gid], gid)
        by_hp = {str(hp): self.check_rows(rows, "blocks", f"reads-hp{hp}", hp) for hp in GROUPS}
        occupied = sum(
            any(True for part, *_ in _parts(r) for _ in _runs(part, "blocks", self.left, self.end))
            for r in rows
        )
        _require(occupied == info["rows_with_bases"], "rows with aligned bases")
        return dict(
            status="verified",
            scope="selected_rows_and_pre_sampling_depth",
            svg_sha256=digest,
            tolerance_pt=TOLERANCE_PT,
            x_tolerance_pt=self.xtol,
            rows=len(rows),
            rows_with_blocks=occupied,
            blocks=sum(by_hp.values()),
            blocks_by_hp=by_hp,
            skips=self.check_rows(rows, "skips", "skips"),
            split_links=self.check_rows(rows, "splits", "split-links"),
            segment_ends=self.check_rows(rows, "joins", "segment-ends"),
            soft_clips=self.check_rows(rows, "clips", "soft-clips"),
            depth_positions=self.check_depth(pile, info, shared_stack),
            stacked_depth=info["depth_by_hp"],
        )


def _linked_pile(pile):
    """The second window, with the rows of the panel in the same order."""
    second = pile["partner"]
    rows = [dict(row["partner"], hp=row["hp"]) for row in pile["rows"]]
    return dict(rows=rows, coverage=second["coverage"], coverage_hp=second["coverage_hp"])


def audit_svg(path, exports, piles, reports):
    """Attach evidence only after every panel of the new SVG has passed."""
    for report in reports:
        report.pop("fidelity", None)
    if "svg" not in exports:
        for report in reports:
            for info in filter(None, (report, report.get("partner"))):
                info["fidelity"] = {"status": "not_checked", "reason": "svg_not_requested"}
        return
    # inspect_exports has already rejected external references and images.
    panel = "SVG"
    try:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        root = ET.fromstring(data)
        del data
        x, y, width, height = map(float, root.attrib["viewBox"].split())
        _require(x == y == 0 and 0 < width < math.inf and 0 < height < math.inf, "viewBox")
        _fixed(root, "root transform")
        ids = {}
        for node in root.iter():
            name = node.get("id")
            if name:
                _require(name not in ids, "duplicate SVG id")
                ids[name] = node
        _group(root, ids["figure_1"], "figure transform")
        checks, linked = [], []
        shared_stack = None
        if any(info.get("shared_depth") for info in reports):
            _require(all(info.get("shared_depth") for info in reports), "shared depth policy")
            _require(len({info["depth_limit"] for info in reports}) == 1, "shared depth limit")
            shared_stack = height * min(info["y1"] - info["y0"] for info in reports)
        for pile, info in zip(piles, reports, strict=True):
            panel = info.get("letter", "1")
            checks.append(_PanelAudit(ids, width, height, info).verify(pile, info, digest, shared_stack))
            if "partner" in info:
                second = info["partner"]
                second["letter"] = panel
                audit = _PanelAudit(ids, width, height, second)
                linked.append((second, audit.verify(_linked_pile(pile), second, digest, shared_stack)))
        _require(exports["svg"].get("sha256", digest) == digest, "SVG changed after format checks")
    except (ET.ParseError, ValueError, KeyError, IndexError, ZeroDivisionError) as error:
        raise ValueError(tr("SVG fidelity check failed for panel {}. {}", panel, error)) from error
    for report, check in [*zip(reports, checks, strict=True), *linked]:
        report["fidelity"] = check
