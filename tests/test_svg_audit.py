"""Reconcile synthetic exported figures, including isolated geometry defects."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pysam

from readplate.engine import RUNTIME, Session
from readplate.fidelity import audit_svg

os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")
from readplate.render import draw


class SvgAuditTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        bam = self.root / "synthetic.bam"
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 500}]}
        with pysam.AlignmentFile(bam, "wb", header=header) as out:
            for hp, cigar in [(1, "5=1X4M3I2M25D12M2D49M"), (2, "20M25N25M30S"), (0, "6M")]:
                for i in range(2):
                    read = pysam.AlignedSegment(out.header)
                    read.query_name = f"synthetic-{hp}-{i}"
                    read.reference_id = 0
                    read.reference_start = 100
                    read.mapping_quality = 60
                    read.cigarstring = cigar
                    read.query_sequence = "A" * read.infer_query_length()
                    if hp:
                        read.set_tag("HP", hp)
                    out.write(read)
        pysam.index(str(bam))
        settings = dict(region="syn:101-200", per_hp=1, unphased=1, dpi=150, labels=False)
        self.job = dict(bam=bam, settings=settings)

    def test_selected_blocks_and_full_depth(self):
        out = self.root / "full"
        with Session() as session:
            report = session.render(out, **self.job)
        proof = json.loads((out / "report.json").read_text())["preflight"]["fidelity"]
        self.assertEqual(proof, report["preflight"]["fidelity"])
        self.assertEqual(proof["status"], "verified")
        self.assertEqual(proof["svg_sha256"], hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest())
        self.assertEqual(report["preflight"]["max_depth"], 6)
        self.assertEqual(proof["rows"], 3)
        self.assertEqual(proof["blocks_by_hp"], {"1": 3, "2": 2, "0": 1})
        self.assertEqual(proof["blocks"], 6)
        self.assertEqual(proof["skips"], 1)
        self.assertEqual(proof["soft_clips"], 1)
        self.assertEqual(proof["depth_positions"], 100)
        self.assertFalse(proof["stacked_depth"])

    def test_stacked_plate_including_empty_detail(self):
        out = self.root / "plate"
        self.job["settings"]["depth_by_hp"] = True
        jobs = [self.job, dict(self.job, zoom="syn:121-137")]
        with Session() as session:
            session.compose(jobs, out, options={"formats": ["svg"]})
            pile = session.prepare(**self.job)["pile"]
        report = json.loads((out / "plate.json").read_text())
        plate = report["panels"]
        panels = json.loads((out / "panels.json").read_text())
        self.assertEqual(plate, [p["preflight"] for p in panels])
        digest = hashlib.sha256((out / "plate.svg").read_bytes()).hexdigest()
        for panel in plate:
            check = panel["fidelity"]
            self.assertEqual(check["svg_sha256"], digest)
            self.assertTrue(check["stacked_depth"])
            self.assertEqual(check["rows"], 3)
        detail = plate[1]["fidelity"]
        self.assertEqual(detail["rows_with_blocks"], 0)
        self.assertEqual(detail["depth_positions"], 17)
        self.assertEqual(detail["skips"], 1)
        self.assertEqual(detail["soft_clips"], 0)

        path = out / "plate.svg"
        original = path.read_bytes()
        for group in ("panel-A-depth-hp1", "panel-B-skips"):
            with self.subTest(group=group):
                svg = ET.fromstring(original)
                svg.find(f".//*[@id='{group}']").clear()
                path.write_bytes(ET.tostring(svg))
                checks = [{k: v for k, v in p.items() if k != "fidelity"} for p in plate]
                with self.assertRaisesRegex(ValueError, "SVG fidelity check failed"):
                    audit_svg(path, report["exports"], [pile, pile], checks)
                self.assertFalse(any("fidelity" in check for check in checks))

    def test_post_serialization_changes_are_detected(self):
        with Session() as session:
            panel = session.prepare(**self.job)
        pile = panel["pile"]
        info = draw(self.root, panel["settings"], pile, [], [], formats=["svg"])
        path = self.root / "figure.svg"
        original = path.read_bytes()
        for group in (
            "reads-hp0",
            "reads-hp1",
            "reads-hp2",
            "skips",
            "soft-clips",
            "depth-outline",
            "depth-fill",
        ):
            with self.subTest(group=group):
                svg = ET.fromstring(original)
                shape = svg.find(f".//*[@id='panel-1-{group}']//{{*}}path")
                tokens = shape.attrib["d"].split()
                tokens[1] = str(float(tokens[1]) + 0.01)
                shape.set("d", " ".join(tokens))
                path.write_bytes(ET.tostring(svg))
                with self.assertRaisesRegex(ValueError, "SVG fidelity check failed"):
                    audit_svg(path, info["exports"], [pile], [info])
        svg = ET.fromstring(original)
        svg.find(".//{*}clipPath/{*}rect").set("width", "1")
        path.write_bytes(ET.tostring(svg))
        with self.assertRaisesRegex(ValueError, "clip bounds"):
            audit_svg(path, info["exports"], [pile], [info])

    def test_one_base_at_large_reference_coordinate(self):
        with Session() as session:
            panel = session.prepare(**self.job)
        pile = panel["pile"]
        panel["settings"].region = "syn:249000001-249000100"
        for row in pile["rows"]:
            for field in ("blocks", "skips", "clips", "dels"):
                row[field] = [[a + 248999900, b + 248999900] for a, b in row[field]]
        info = draw(
            self.root, panel["settings"], pile, [], [], formats=["svg"], zoom="syn:249000001-249000001"
        )
        self.assertEqual(info["fidelity"]["blocks"], 3)
        self.assertEqual(info["fidelity"]["depth_positions"], 1)

    def test_inherited_geometry_and_clip_transforms(self):
        with Session() as session:
            panel = session.prepare(**self.job)
        pile = panel["pile"]
        info = draw(self.root, panel["settings"], pile, [], [], formats=["svg"])
        path = self.root / "figure.svg"
        original = path.read_bytes()
        # Use the modified files' own digests. The geometry check must catch
        # these defects even if they occurred during the first serialization.
        for defect in ("detached group", "extra transform", "CSS clip", "clip units", "rounded clip"):
            with self.subTest(defect=defect):
                svg = ET.fromstring(original)
                reads = svg.find(".//*[@id='panel-1-reads-hp1']")
                if defect == "detached group":
                    svg.find(".//*[@id='panel-1-alignments']").remove(reads)
                    svg.find("./{*}defs").append(reads)
                elif defect == "extra transform":
                    reads.set("style", "transform: translate(1px,0)")
                elif defect == "CSS clip":
                    reads[0].set("style", "clip-path: none")
                elif defect == "clip units":
                    svg.find(".//{*}clipPath").set("clipPathUnits", "objectBoundingBox")
                else:
                    svg.find(".//{*}clipPath/{*}rect").set("rx", "5")
                data = ET.tostring(svg)
                path.write_bytes(data)
                exports = {"svg": {"sha256": hashlib.sha256(data).hexdigest()}}
                with self.assertRaisesRegex(ValueError, "SVG fidelity check failed"):
                    audit_svg(path, exports, [pile], [info])
                self.assertNotIn("fidelity", info)
        path.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "changed after format checks"):
            audit_svg(path, info["exports"], [pile], [info])
        self.assertNotIn("fidelity", info)

    def test_missing_read_prevents_publication(self):
        out = self.root / "incomplete"
        with Session() as session, patch("readplate.render._continuous", return_value=[]):
            with self.assertRaisesRegex(ValueError, "SVG fidelity check failed"):
                session.render(out, **self.job)
        self.assertFalse(out.exists())

    def test_png_only_has_no_svg_claim(self):
        with Session() as session:
            panel = session.prepare(**self.job)
        info = draw(self.root, panel["settings"], panel["pile"], [], [], formats=["png"])
        self.assertEqual(info["fidelity"], {"status": "not_checked", "reason": "svg_not_requested"})
