"""Synthetic N, reciprocal supplementary records and explicit MM calls."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from readplate.demo_tracks import synthetic_bam
from readplate.examples import ROOT
from readplate.special import run


class SpecialTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".runtime").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".runtime")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.bam = synthetic_bam(self.folder)

    def test_junctions_supplementary_and_mm(self):
        before = self.bam.read_bytes()
        out = self.folder / "result"
        report = run(self.bam, "synA:1-130", out, dpi=180)
        self.assertEqual(self.bam.read_bytes(), before)
        self.assertEqual(list(self.folder.glob("*.bam.*")), [])
        self.assertEqual(report, json.loads((out / "report.json").read_text()))
        jumps = {(j["start"], j["end"]): j for j in report["junctions"]}
        self.assertEqual(set(jumps), {(11, 50), (21, 32), (38, 109), (27, 28)})
        self.assertEqual(jumps[11, 50]["count"], 2)
        self.assertEqual(jumps[11, 50]["reverse"], 1)
        self.assertEqual(report["qc"]["unanchored_skips"], 1)
        self.assertEqual(report["qc"]["supplementary"], 4)
        self.assertEqual(report["qc"]["reciprocal"], 1)
        self.assertEqual(report["qc"]["nonreciprocal"], 1)
        self.assertEqual(report["qc"]["no_unique_primary"], 2)
        self.assertEqual(report["qc"]["other_contig_sa_entries"], 1)
        self.assertEqual(report["qc"]["invalid_sa"], 1)
        self.assertEqual(
            report["supplementary"],
            [
                dict(
                    primary_start=11,
                    primary_end=30,
                    primary_strand="+",
                    supplementary_start=81,
                    supplementary_end=95,
                    supplementary_strand="-",
                    count=1,
                )
            ],
        )
        self.assertEqual(report["qc"]["unmapped_calls"], 2)
        self.assertEqual(report["qc"]["invalid_mm"], 1)
        sites = {m["pos"]: m for m in report["modifications"]}
        self.assertEqual(set(sites), {21, 22, 26, 29, 32, 35})
        self.assertEqual(sites[21]["at_or_above"], 1)
        self.assertEqual(sites[21]["unknown"], 1)
        self.assertEqual(sites[22]["below"], 1)
        self.assertEqual(sites[32]["strand"], "-")
        self.assertEqual(sites[32]["at_or_above"], 1)
        self.assertEqual(sites[35]["below"], 1)
        for f in out.iterdir():
            contents = f.read_bytes()
            for private in (
                b"sim_private_",
                b"simGroup",
                b"PRIVATE_ALIAS",
                b"elsewhere",
                b"test-special.bam",
            ):
                self.assertNotIn(private, contents)
        self.assertNotIn(b"/Subtype /Image", (out / "figure.pdf").read_bytes())
        svg = (out / "figure.svg").read_text()
        self.assertNotIn("<image", svg)
        self.assertIn("Reciprocal SA", svg)
        with self.assertRaisesRegex(ValueError, "exists"):
            run(self.bam, "synA:1-130", out)

    def test_boundaries_and_threshold(self):
        report = run(self.bam, "synA:21-22", self.folder / "zoom", min_ml=129, dpi=150)
        self.assertEqual(report["supplementary"], [])
        self.assertEqual(report["plotted"]["junctions"], 0)
        self.assertGreater(len(report["junctions"]), 0)
        self.assertEqual(report["qc"]["outside_calls"], 2)
        first, second = report["modifications"]
        self.assertEqual((first["at_or_above"], first["below"], first["unknown"]), (0, 1, 1))
        self.assertEqual(second["below"], 1)

    def test_absence_is_not_a_negative_call(self):
        out = self.folder / "empty"
        report = run(ROOT / "examples" / "data" / "demo.bam", "syn1:1001-1360", out, dpi=150)
        self.assertEqual(report["primary_count"], 240)
        self.assertEqual(report["qc"]["missing_mm"], 240)
        self.assertEqual(report["modifications"], [])
        self.assertEqual(report["junctions"], [])
        self.assertEqual(report["supplementary"], [])
        self.assertIn("No displayable observations", (out / "figure.svg").read_text())

    def test_invalid_thresholds(self):
        for knobs in (dict(mapq=256), dict(min_ml=-1), dict(dpi=149)):
            with self.assertRaises(ValueError):
                run(self.bam, "synA:1-100", self.folder / "invalid", **knobs)
