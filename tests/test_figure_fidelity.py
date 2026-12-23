"""Check exported coordinates against a hand-counted synthetic alignment window."""

import csv
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import pysam

from readplate.engine import RUNTIME, run

os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")


def write_bam(path):
    header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 500}]}
    # All replicas in one group have the same endpoints. Any sampled member
    # must therefore give the same geometry, regardless of the seed or ordering.
    records = [
        (90, "20M87D24M5D11M", 1, 2, 60),
        (100, "17M33S", 0, 1, 60),
        (100, "130M", 0, 1, 19),  # Excluded, even in otherwise empty intervals.
        (102, "12M83N33M", 2, 3, 60),
    ]
    with pysam.AlignmentFile(path, "wb", header=header) as out:
        for start, cigar, hp, copies, mapq in records:
            for i in range(copies):
                read = pysam.AlignedSegment(out.header)
                read.query_name = f"synthetic-{cigar}-{i}"
                read.reference_id = 0
                read.reference_start = start
                read.mapping_quality = mapq
                read.cigarstring = cigar
                read.query_sequence = "A" * read.infer_query_length()
                if hp:
                    read.set_tag("HP", hp)
                    read.set_tag("PS", 100)
                out.write(read)
    pysam.index(str(path))


class FigureFidelityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        bam = Path(tmp.name) / "synthetic.bam"
        write_bam(bam)
        self.out = bam.parent / "panel"
        settings = dict(region="syn:101-230", per_hp=1, unphased=1, dpi=150, labels=False)
        self.report = run(bam=bam, out=self.out, settings=settings)
        self.svg = ET.parse(self.out / "figure.svg")
        _, _, width, height = map(float, self.svg.getroot().get("viewBox").split())
        frame = self.report["preflight"]
        self.left = frame["x0"] * width
        self.bp = (frame["x1"] - frame["x0"]) * width / 130
        self.top = frame["y0"] * height
        self.pitch = (frame["y1"] - frame["y0"]) * height / frame["nlines"]

    def paths(self, group):
        paths = self.svg.findall(f".//*[@id='panel-1-{group}']/{{*}}path")
        self.assertTrue(paths, group)
        for path in paths:
            # Undo the SVG viewport transform to compare reference boundaries
            # directly with the CIGARs. The backend emits absolute M/L commands.
            points = re.findall(r"[ML]\s+([\d.]+)\s+([\d.]+)", path.attrib["d"])
            yield [(100 + (float(x) - self.left) / self.bp, float(y)) for x, y in points]

    def test_scaled_gaps_skip_bridge_and_partial_read(self):
        def intervals(group):
            boxes = []
            for points in self.paths(group):
                xs, ys = zip(*points)
                mid = ((max(ys) + min(ys)) / 2 - self.top) / self.pitch - 0.5
                fill = (max(ys) - min(ys)) / self.pitch
                boxes.append(tuple(round(v, 4) for v in (min(xs), max(xs), mid, fill)))
            return boxes

        self.assertEqual(
            intervals("reads-hp1"), [(100, 110, 0, 0.8), (197, 221, 0, 0.8), (226, 230, 0, 0.8)]
        )
        self.assertEqual(intervals("reads-hp2"), [(102, 114, 1, 0.8), (197, 230, 1, 0.8)])
        self.assertEqual(intervals("reads-hp0"), [(100, 117, 2, 0.8)])
        self.assertEqual(intervals("skips"), [(114, 197, 1, 0)])
        self.assertEqual(intervals("soft-clips"), [(117, 150, 2, 0)])

    def test_full_depth_in_table_and_svg_after_sampling(self):
        self.assertEqual(self.report["shown"], {"1": 1, "2": 1, "0": 1})
        self.assertEqual(self.report["available"], {"1": 2, "2": 3, "0": 1})
        expected = []
        for pos in range(101, 231):
            hp1 = 2 if pos <= 110 or 198 <= pos <= 221 or pos >= 227 else 0
            hp2 = 3 if 103 <= pos <= 114 or pos >= 198 else 0
            unassigned = int(pos <= 117)
            expected.append((pos, hp1, hp2, unassigned, hp1 + hp2 + unassigned))
        with (self.out / "depth.tsv").open() as table:
            rows = csv.reader(table, delimiter="\t")
            next(rows)
            self.assertEqual([tuple(map(int, row[1:])) for row in rows], expected)

        (outline,) = self.paths("depth-outline")
        self.assertAlmostEqual(outline[0][0], 100, places=4)
        self.assertAlmostEqual(outline[-1][0], 230, places=4)
        # Normalize the trace between the empty interval and the 6-read peak.
        baseline = max(y for _, y in outline)
        unit = (baseline - min(y for _, y in outline)) / 6
        self.assertGreater(unit, 0)
        depths = []
        for (x, y), (end, y2) in zip(outline, outline[1:]):
            self.assertAlmostEqual(x, round(x), places=4)
            if end != x:
                self.assertEqual(y, y2)
                depths.extend([round((baseline - y) / unit, 4)] * round(end - x))
        self.assertEqual(depths, [row[-1] for row in expected])
