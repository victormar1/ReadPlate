"""Synthetic checks of 0.6 layouts, saved styles and target denominators."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate.__main__ import cli
from readplate.audit import verify_bundle
from readplate.engine import RUNTIME, Session
from readplate.examples import ROOT, demo_job
from readplate.publication import SCHEMA, arrange, check_style


class StyleTests(unittest.TestCase):
    def test_strict_whitelist_and_type_checks(self):
        for bad in (
            {},
            {"title": "Private"},
            {"sample": "Case"},
            {"seed": 3},
            {"mapq": 0},
            {"hp1": "#bad"},
            {"width_mm": True},
            {"labels": 1},
            {"row_fill": float("nan")},
            {"font_pt": 3},
            {"dpi": 1201},
            {"height_mm": 0},
            {"region": "syn1:1-10"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_style({"schema": SCHEMA, "settings": bad})
        with self.assertRaises(ValueError):
            check_style({"schema": SCHEMA, "settings": {"labels": True}, "paths": []})

    def test_styles_apply_to_print_keys_only(self):
        with tempfile.TemporaryDirectory() as work:
            style = Path(work) / "style.json"
            values = {"hp1": "#16558A", "height_mm": 58, "width_mm": 180, "dpi": 220, "row_fill": 0.85}
            style.write_text(json.dumps({"schema": SCHEMA, "settings": values}))
            with patch(
                "sys.argv",
                [
                    "readplate",
                    "--demo",
                    "del64",
                    "--style",
                    str(style),
                    "--width-mm",
                    "135",
                    "--brief",
                    "--json",
                ],
            ):
                opts = cli()["job"]["settings"]
            self.assertEqual(opts["width_mm"], 135)
            self.assertEqual(opts["row_fill"], 0.85)
            self.assertEqual(opts["region"], "syn1:1001-1360")
            with patch(
                "sys.argv",
                [
                    "readplate",
                    "--compose",
                    str(ROOT / "examples/plate.json"),
                    "--style",
                    str(style),
                    "--json",
                ],
            ):
                batch = cli()
            self.assertEqual(batch["options"]["panel_height_mm"], 58)
            self.assertEqual(batch["options"]["dpi"], 220)
            self.assertEqual({j["settings"]["hp1"] for j in batch["jobs"]}, {"#16558A"})
            self.assertEqual(batch["jobs"][-1]["zoom"], "syn1:1121-1280")

    def test_free_positions_must_fit_and_not_overlap(self):
        left = dict(x=0, y=0, width=60, height=47)
        right = dict(x=60, y=0, width=120, height=80)
        self.assertEqual(arrange(2, 2, 180, 44, [left, right])[1].bottom, 80)
        for invalid in (
            [],
            "auto",
            [left],
            [left, left],
            [left, dict(right, x=59.99)],
            [left, dict(right, x=True)],
            [left, dict(right, width=121)],
            [left, dict(right, height=161)],
            [left, dict(right, extra=0)],
            [left, dict(right, y=-1)],
            [left, dict(right, width=float("nan"))],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                arrange(2, 2, 180, 44, invalid)


class PrintTests(unittest.TestCase):
    def test_nonuniform_layout_preserves_counts_and_print_controls(self):
        RUNTIME.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=RUNTIME) as temp, Session() as session:
            parent = demo_job("del64")
            parent["settings"]["font_pt"] = 6
            jobs = [parent, dict(parent, zoom="syn1:1121-1280")]
            boxes = [dict(x=0, y=0, width=110, height=54), dict(x=110, y=3, width=70, height=70)]
            opts = dict(dpi=180, frames=boxes)
            folder = Path(temp) / "custom"
            session.compose(jobs, folder, opts)
            self.assertEqual(verify_bundle(folder)["status"], "matched")
            plate = json.loads((folder / "plate.json").read_text())
            self.assertEqual(plate["layout"], "free")
            self.assertEqual(plate["frames"], boxes)
            self.assertIn("A", plate["print_check"]["minimum_pt"])
            self.assertEqual(plate["panels"][0]["width_mm"], 110)
            self.assertEqual(plate["panels"][1]["height_mm"], 70)
            self.assertEqual(plate["panels"][1]["fidelity"]["status"], "verified")
            before, after = json.loads((folder / "panels.json").read_text())
            for key in ("available", "shown", "analysis", "sampled_events", "excluded"):
                self.assertEqual(before[key], after[key])
            caption = (folder / "legend.txt").read_text(encoding="utf-8")
            self.assertIn("78 matches among 120", caption)
            self.assertIn("42 with a different deletion", caption)
            self.assertIn("0 matches among 120", caption)
            self.assertIn("Parent window", caption)
            self.assertIn("118 event checks", caption)
            self.assertNotIn("demo.bam", caption)
            self.assertNotIn("32 matches among", caption)

    def test_text_extent_review(self):
        from readplate.printcheck import print_check
        from readplate.render import Figure

        fig = Figure(figsize=(2, 2))
        fig.text(0.1, 0.5, "First", size=4, gid="panel-A-title")
        fig.text(0.1, 0.5, "Second", size=6, gid="panel-A-other")
        fig.text(0.99, 0.2, "Too wide", size=6)
        result = print_check(
            fig, [dict(letter="A", row_px=1, row_fill=0.8, warnings=[])], [(0, 0, 144, 144)], True
        )
        self.assertEqual(result["status"], "review")
        self.assertEqual(
            {i["code"] for i in result["issues"]},
            {"small_text", "overlap", "outside", "thin_rows", "thin_gaps"},
        )
        self.assertNotIn("Too wide", json.dumps(result))
