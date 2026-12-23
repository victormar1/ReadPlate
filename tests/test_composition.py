"""Synthetic-only tests for coordinate stability, print warnings and vector output."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image

from readplate.engine import RUNTIME, Session
from readplate.examples import demo_job

os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")
from readplate.compose import compose
from readplate.render import Figure, draw, paint, prepare_panel


class CompositionTest(unittest.TestCase):
    def setUp(self):
        RUNTIME.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=RUNTIME, prefix="plate-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.session = stack.enter_context(Session())

    def panel(self, demo="del64", **options):
        job = demo_job(demo)
        job["settings"].update(options)
        return self.session.prepare(**job)

    def test_six_panel_vectors_and_single_legend(self):
        source = self.panel()
        panels = [
            source,
            dict(source, zoom="syn1:1130-1250"),
            self.panel("del4"),
            self.panel("clips", depth_by_hp=True),
            self.panel("unphased"),
            self.panel(region="syn1:1001-3096"),
        ]
        report = compose(self.root, panels, dpi=220, title="Synthetic alignments")
        self.assertEqual(report, json.loads((self.root / "plate.json").read_text()))
        self.assertEqual(report["rows"], 3)
        self.assertEqual(report["depth_limit"], 240)
        self.assertEqual([p["letter"] for p in report["panels"]], list("ABCDEF"))
        self.assertTrue(report["panels"][1]["linked_zoom"])
        self.assertTrue(report["panels"][5]["phase_note"])
        caption = (self.root / "legend.txt").read_text()
        self.assertIn("45/120", caption)
        self.assertIn("Detail of syn1:1001-1360", caption)
        svg = ElementTree.parse(self.root / "plate.svg")
        self.assertFalse(svg.findall(".//{*}image"))
        ids = [e.get("id") for e in svg.iter() if e.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("panel-D-depth-hp1", ids)
        self.assertIn("panel-E-variants", ids)
        self.assertIn("panel-F-phase-warning", ids)
        self.assertNotIn(b"/Subtype /Image", (self.root / "plate.pdf").read_bytes())
        text = [e.text for e in svg.findall(".//{*}text")]
        self.assertEqual(text.count("Soft clip"), 1)
        self.assertIn("Independent phase sets", text)
        self.assertIn("P2 · HP1", text)
        self.assertNotIn("SYNTHETIC", (self.root / "plate.svg").read_text())
        with Image.open(self.root / "plate.png") as png:
            self.assertAlmostEqual(png.width, 180 * 220 / 25.4, delta=1)
            self.assertAlmostEqual(png.height, report["height_mm"] * 220 / 25.4, delta=1)

    def test_depth_keeps_legend_for_unsampled_group(self):
        source = self.panel("clips", unphased=0, depth_by_hp=True)
        self.assertFalse(any(row["hp"] == 0 for row in source["pile"]["rows"]))
        report = compose(self.root, [source], formats=["svg"])
        self.assertIn("Unphased", report["legend"])
        self.assertEqual(set(report["exports"]), {"svg"})

    def test_zoom_preserves_parent_order_and_blank_rows(self):
        source = self.panel("clips")
        p = prepare_panel(source["settings"], source["pile"], zoom="syn1:5021-5180")
        rows = p.pile["rows"]
        parent = source["pile"]
        self.assertEqual([r["hp"] for r in rows], [r["hp"] for r in parent["rows"]])
        self.assertTrue(any(not r["blocks"] for r in rows))
        self.assertTrue(all(r["blocks"] for r in parent["rows"]))
        for row in rows:
            for field in ("blocks", "clips", "skips", "dels"):
                self.assertTrue(all(5020 <= a < b <= 5180 for a, b in row[field]))
        self.assertEqual(p.pile["coverage"], parent["coverage"][20:180])
        self.assertEqual(p.pile["sites"], [])
        self.assertEqual(p.pile["available"], parent["available"])
        for invalid in ("syn1:4000-5005", "other:5021-5180", "syn1:1-55555"):
            with self.assertRaises(ValueError):
                prepare_panel(source["settings"], parent, zoom=invalid)

    def test_physical_scale_and_mouse_coordinates(self):
        panel = self.panel("del4")
        preflight = draw(
            self.root, panel["settings"], panel["pile"], panel["features"], [], formats=["svg"]
        )
        self.assertEqual(preflight["nlines"], 90)
        self.assertAlmostEqual(preflight["target_mm"], 3.5025)
        self.assertLess(preflight["y0"], preflight["y1"])
        self.assertEqual(preflight["x0"], 0.033)
        self.assertFalse((self.root / "figure.png").exists())
        wide = self.panel("del4", region="syn1:1-6000")
        figure = Figure(figsize=(90 / 25.4, 44.5 / 25.4))
        p = prepare_panel(wide["settings"], wide["pile"])
        check = paint(figure, p, (0, 0, 90 / 25.4 * 72, 44.5 / 25.4 * 72), dpi=600)
        self.assertLess(check["target_px"], 2)
        self.assertLess(check["suggested_window_bp"], 6000)
        lines = figure.axes[-1]
        x, y = lines.transData.transform((3040.5, 0))
        half_line = (check["y1"] - check["y0"]) / (2 * check["nlines"])
        self.assertAlmostEqual(y / figure.bbox.height, 1 - check["y0"] - half_line)
        self.assertAlmostEqual(x / figure.bbox.width, 0.033 + 0.934 * 3040.5 / 6000)

    def test_color_independent_depth_and_output_safety(self):
        source = self.panel("del4", grayscale=True, depth_max=300)
        report = compose(self.root, [source], formats="svg", shared_depth=False)
        self.assertEqual(report["panels"][0]["depth_limit"], 300)
        self.assertNotIn("#1f77b4", (self.root / "plate.svg").read_text().lower())
        self.assertFalse((self.root / "plate.pdf").exists())
        with self.assertRaisesRegex(ValueError, "exists"):
            compose(self.root, [source], formats="svg")
        for options in (
            dict(columns=0),
            dict(width_mm=20),
            dict(formats=["../secret"]),
            dict(panel_height_mm=200),
            dict(title="bad\nline"),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                compose(self.root / "discard", [source], **options)
        with self.assertRaisesRegex(ValueError, "Palettes"):
            compose(self.root / "other", [source, self.panel()])
        with self.assertRaisesRegex(ValueError, "depth"):
            compose(self.root / "low", [self.panel(depth_max=90)])

    def test_common_scale_same_numeric_depth_same_height(self):
        p = self.panel("del4")
        q = self.panel("clips")
        q["pile"]["coverage"] = [d // 4 for d in q["pile"]["coverage"]]
        q["pile"]["sites"] = []
        q["pile"]["rows"] = [dict(r, mm=[]) for r in q["pile"]["rows"]]
        result = compose(self.root, [p, q], formats="svg")
        a, b = result["panels"]
        self.assertEqual((a["max_depth"], b["max_depth"]), (240, 60))
        self.assertEqual(a["depth_limit"], b["depth_limit"])
        self.assertEqual(a["y0"], b["y0"])
        self.assertEqual(a["y1"], b["y1"])

    def test_badges_move_off_signal(self):
        p = self.panel("del4", deletion="3002-3004")
        report = compose(self.root, [p], formats="svg")
        self.assertEqual(report["panels"][0]["moved_badges"], ["HP1", "HP2"])
        self.assertEqual(report["panels"][0]["omitted_badges"], [])
