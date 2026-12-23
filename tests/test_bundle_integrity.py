"""Verify existing archives without opening raw genomic inputs."""

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate.__main__ import cli
from readplate.audit import verify_bundle
from readplate.engine import RUNTIME, Session
from readplate.examples import ROOT, demo_job


class BundleTest(unittest.TestCase):
    def setUp(self):
        RUNTIME.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=RUNTIME)
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name) / "test"

    def test_table_reconciles_highlights_and_omissions_beyond_the_short_list(self):
        shutil.copytree(ROOT / "examples" / "del64", self.folder)
        meta = self.folder / "report.json"
        report = json.loads(meta.read_text())
        audit = report["analysis"]["sampling"]
        audit["singleton_count"] -= 1
        meta.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "sampling table"):
            verify_bundle(self.folder)
        audit["singleton_count"] += 1
        audit["flags"][0]["length"] += 1
        meta.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "sampling table"):
            verify_bundle(self.folder)

    def test_legacy_panel_does_not_claim_to_have_counted_singletons(self):
        shutil.copytree(ROOT / "examples" / "del64", self.folder)
        meta = self.folder / "report.json"
        report = json.loads(meta.read_text())
        for field in ("omitted_count", "singleton_count", "omitted_by_kind", "can_show_all"):
            del report["analysis"]["sampling"][field]
        del report["preflight"]["support_sha256"]["sampling.tsv"]
        meta.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            verify_bundle(self.folder)
        (self.folder / "sampling.tsv").unlink()
        proof = verify_bundle(self.folder)
        self.assertIsNone(proof["panels"][0]["sampling_singletons"])

    def test_digest_and_counts(self):
        src = ROOT / "examples" / "del64"
        proof = verify_bundle(src)
        self.assertEqual(proof["panels"][0]["shown"], 90)
        self.assertEqual(proof["panels"][0]["depth_positions"], 360)
        shutil.copytree(src, self.folder)
        svg = self.folder / "figure.svg"
        svg.write_bytes(svg.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "differs"):
            verify_bundle(self.folder)
        shutil.copyfile(src / "figure.svg", svg)
        meta = self.folder / "report.json"
        report = json.loads(meta.read_text())
        report["shown"]["1"] += 1
        meta.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            verify_bundle(self.folder)
        meta.unlink()
        with self.assertRaises(ValueError):
            verify_bundle(self.folder)

    def test_graphical_files_and_incomplete_digest_rejection(self):
        with Session() as worker:
            worker.render(self.folder, **demo_job("del64"))
        matched = verify_bundle(self.folder)
        self.assertEqual(set(matched["digests"]), {"pdf", "svg", "png"})
        self.assertFalse(matched["unverified_formats"])
        for fmt, digest in matched["digests"].items():
            path = self.folder / f"figure.{fmt}"
            data = path.read_bytes()
            self.assertEqual(digest, hashlib.sha256(data).hexdigest())
            with self.subTest(fmt=fmt):
                path.write_bytes(data + b" ")
                with self.assertRaisesRegex(ValueError, "differs"):
                    verify_bundle(self.folder)
                path.unlink()
                with self.assertRaisesRegex(ValueError, "Missing"):
                    verify_bundle(self.folder)
                path.write_bytes(data)

        # A partial downgrade must never regain a successful result.
        path = self.folder / "report.json"
        report = json.loads(path.read_text())
        exports = report["preflight"]["exports"]
        del exports["pdf"]["sha256"]
        path.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            verify_bundle(self.folder)
        for info in exports.values():
            info.pop("sha256", None)
        del report["preflight"]["support_sha256"]
        path.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            verify_bundle(self.folder)

    def test_malformed_records(self):
        shutil.copytree(ROOT / "examples" / "del64", self.folder)
        path = self.folder / "report.json"
        original = path.read_text()
        for bad in (
            "null",
            "[]",
            "{}",
            "[]" * 3,
            '{"extra":NaN,' + original[1:],
            '{"available":{},' + original[1:],
        ):
            with self.subTest(prefix=bad[:25]), self.assertRaises(ValueError):
                path.write_text(bad)
                verify_bundle(self.folder)
        for field, value in (
            ("shown.0", False),
            ("shown.1", 45.0),
            ("available.2", -1),
            ("shown.extra", 0),
            ("preflight.linked_zoom", True),
            ("preflight.fidelity.blocks_by_hp.3", 0),
            ("preflight.fidelity.stacked_depth", 0),
            ("preflight.fidelity.depth_positions", 360.0),
            ("analysis.sampling.incomplete", 0),
            ("analysis.sampling.omitted_count", 0),
            ("analysis.sampling.singleton_count", 119),
            ("analysis.sampling.omitted_by_kind", {"I": 118}),
            ("analysis.sampling.can_show_all", False),
            ("analysis.sampling.flags", []),
            ("analysis.qc.eligible", 1),
            ("analysis.phase_sets", []),
            ("analysis.target.total.exact", 123),
            ("analysis.target.by_hp.1.exact", 45),
            ("analysis.target.shown_by_hp.1.eligible", 123),
            ("analysis.target.outside", 1),
            ("preflight.max_depth", 239),
        ):
            report = json.loads(original)
            keys = field.split(".")
            dst = report
            for key in keys[:-1]:
                dst = dst[key]
            dst[keys[-1]] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                path.write_text(json.dumps(report))
                verify_bundle(self.folder)

    def test_plate_without_svg_checks_only_requested_files(self):
        with Session() as worker:
            worker.compose([demo_job("del64")], self.folder, options={"formats": ["pdf", "png"]})
        data = verify_bundle(self.folder)
        self.assertEqual(set(data["digests"]), {"pdf", "png"})
        self.assertIsNone(data["svg_sha256"])
        self.assertIsNone(data["panels"][0]["blocks"])
        self.assertIsNone(data["panels"][0]["depth_positions"])
        for filename in ("plate.pdf", "plate.png", "legend.txt"):
            path = self.folder / filename
            data = path.read_bytes()
            with self.subTest(file=filename), self.assertRaisesRegex(ValueError, "differs"):
                path.write_bytes(data + b"x")
                verify_bundle(self.folder)
            path.write_bytes(data)
        path = self.folder / "plate.json"
        doc = json.loads(path.read_text())
        doc["formats"] = ["pdf"]
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "format"):
            verify_bundle(self.folder)
        doc["formats"] = ["pdf", "../plate"]
        doc["exports"]["../plate"] = doc["exports"].pop("png")
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "format"):
            verify_bundle(self.folder)

    def test_plate_with_zoom(self):
        with Session() as worker:
            job = demo_job("del64")
            worker.compose([job, dict(job, zoom="syn1:1140-1200")], self.folder)
        data = verify_bundle(self.folder)["panels"]
        self.assertEqual([x["depth_positions"] for x in data], [360, 61])
        file = self.folder / "panels.json"
        reports = json.loads(file.read_text())
        reports[1]["preflight"]["fidelity"]["blocks"] += 1
        file.write_text(json.dumps(reports))
        with self.assertRaisesRegex(ValueError, "disagree"):
            verify_bundle(self.folder)

    def test_cli_is_read_only(self):
        args = ["readplate", "--verify", "examples/del64", "--json"]
        with patch.object(sys, "argv", args):
            self.assertEqual(cli()["op"], "verify")
        for extra in (["--out", "destination"], ["--mapq", "0"], ["--no-labels"], ["--bam", "demo.bam"]):
            with patch.object(sys, "argv", args + extra), self.assertRaises(ValueError):
                cli()
