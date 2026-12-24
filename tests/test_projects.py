"""Local figure revisions and article-only output must remain separate."""

import json
import tempfile
import unittest
from pathlib import Path

from readplate.examples import ROOT, demo_job
from studio import projects


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        projects.PRIVATE.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=projects.PRIVATE)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.job = demo_job("del64")

    def test_revision_and_source_drift(self):
        entry = self.tmp / "test-synthetic.bam"
        entry.write_bytes(Path(self.job["bam"]).read_bytes())
        self.job.update(bam=str(entry), sample="internal_demo")
        detail = dict(self.job, zoom="syn1:1121-1280")
        rev = projects.project(self.tmp, [self.job, detail], projects.LAYOUT, full=True)
        text = (rev / "project.json").read_text()
        for token in ("test-synthetic.bam", "internal_demo"):
            self.assertNotIn(token, text)
        self.assertEqual(len(json.loads((rev / "sources.local.json").read_text())["sources"]), 1)
        jobs, _, warnings = projects.read_project(rev / "project.json")
        self.assertEqual(set(json.loads((rev / "sources.local.json").read_text())), {"sources"})
        self.assertEqual(jobs[1]["zoom"], detail["zoom"])
        self.assertEqual(warnings, [])
        entry.write_bytes(b"synthetic-drift")
        self.assertIn("bam changed", projects.read_project(rev / "project.json")[2][0])
        (rev / "project.json").write_text(text + "\n")
        self.assertIn("project.json", projects.read_project(rev / "project.json")[2][0])
        entry.unlink()
        self.assertIn("missing", projects.read_project(rev / "project.json")[2][-1])

    def test_cram_needs_a_reference_in_every_recipe(self):
        self.job.update(bam=str(self.tmp / "Demo.CRAM"), fasta="")
        with self.assertRaisesRegex(ValueError, "CRAM needs its reference"):
            projects.checked_job(self.job)
        table = self.tmp / "panels.tsv"
        table.write_text("bam\tregion\ndemo.cram\tsyn1:1-50\n")
        with self.assertRaisesRegex(ValueError, "Invalid row 2 — CRAM needs its reference"):
            projects.import_table(table)
        table.write_text("bam\tfasta\tregion\ndemo.cram\treference.fa\tsyn1:1-50\n")
        self.assertTrue(projects.import_table(table)[0]["bam"].endswith("demo.cram"))

    def test_output_is_atomic_and_allowlisted(self):
        def fail(dest):
            (dest / "partial").write_text("unfinished")
            raise OSError("failure")

        with self.assertRaises(OSError):
            projects.new_bundle(self.tmp, "test", fail)
        self.assertEqual(list(self.tmp.iterdir()), [])
        source = ROOT / "examples" / "del64"
        with self.assertRaises(ValueError):
            projects.export_files(source, self.tmp, article=True, formats=[])
        result = projects.export_files(source, self.tmp, article=True, formats=["svg", "json", "tsv"])
        self.assertEqual([p.name for p in result.iterdir()], ["figure.svg"])

    def test_invalid_local_paths_and_malformed_inputs(self):
        for value in (
            "//remote/share",
            r"\\remote\share",
            r"\/remote/share",
            "https://example.invalid",
            "",
        ):
            with self.assertRaises(ValueError):
                projects.local(value)
        with self.assertRaises(ValueError):
            projects.checked_job(dict(self.job, zoom="syn1:999-1120"))
        malformed = self.tmp / "project.json"
        malformed.write_text("[]")
        with self.assertRaises(ValueError):
            projects.read_project(malformed)
        table = self.tmp / "bad.tsv"
        for content in ("demo\tdemo\ndel4\tdel4", "demo\nclips\tabc", "demo\tsample\nclips\tfoo"):
            table.write_text(content)
            with self.assertRaises(ValueError):
                projects.import_table(table)

    def test_batch_import_keeps_panel_order_and_settings(self):
        jobs = projects.import_table(ROOT / "examples" / "batch.tsv")
        self.assertEqual(len(jobs), 5)
        self.assertEqual(jobs[0]["settings"]["deletion"], "1157-1220")
        self.assertEqual(jobs[1]["settings"]["deletion"], "3052-3055")
