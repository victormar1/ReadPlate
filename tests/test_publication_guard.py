"""A changed calculation must not quietly become an article or a saved revision."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate.audit import file_digest, verify_bundle
from readplate.engine import Session
from readplate.examples import ROOT, demo_job
from studio import projects


class PublicationGuardTest(unittest.TestCase):
    def setUp(self):
        projects.PRIVATE.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=projects.PRIVATE)
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)
        self.job = demo_job("del64")
        self.job["settings"]["dpi"] = 150
        self.bed = self.work / "regions.bed"
        self.bed.write_text("syn1\t1001\t1089\tOriginal\n")
        self.job["bed"] = str(self.bed)
        self.out = self.work / "bundle"
        self.dest = self.work / "exports"
        self.dest.mkdir()

    def test_change_during_export_aborts_panel_and_plate(self):
        from readplate.compose import compose
        from readplate.engine import _write_results

        def drift(original):
            def render(*args, **kwargs):
                r = original(*args, **kwargs)
                self.bed.write_text(self.bed.read_text() + "syn1\t1100\t1111\tNew\n")
                return r

            return render

        with Session() as worker:
            with patch("readplate.engine._write_results", drift(_write_results)):
                with self.assertRaisesRegex(ValueError, "changed during processing"):
                    worker.render(self.out, **self.job)
            self.assertFalse(self.out.exists())
            with patch("readplate.compose.compose", drift(compose)):
                with self.assertRaisesRegex(ValueError, "changed during processing"):
                    worker.compose([self.job], self.out)
            self.assertFalse(self.out.exists())

    def test_index_creation_or_replacement_invalidates_snapshot_and_revision(self):
        bam = self.work / "test.bam"
        shutil.copyfile(self.job["bam"], bam)
        self.job["bam"] = str(bam)
        jobs = [self.job]
        before = projects.source_snapshot(jobs)
        rev = projects.project(self.work, jobs, projects.LAYOUT, full=True)
        bai = bam.with_suffix(".bai")
        bai.write_bytes(b"synthetic index change")
        present = projects.source_snapshot(jobs)
        self.assertNotEqual(before, present)
        self.assertTrue(projects.read_project(rev / "project.json")[2])
        bai.write_bytes(b"another synthetic index change")
        self.assertNotEqual(present, projects.source_snapshot(jobs))
        bai.unlink()
        self.assertEqual(before, projects.source_snapshot(jobs))

    def test_support_files_are_bound_to_panel(self):
        shutil.copytree(ROOT / "examples" / "del64", self.out)
        for name in ("methods.txt", "depth.tsv", "mismatches.tsv", "sampling.tsv", "settings.json"):
            file = self.out / name
            original = file.read_bytes()
            file.write_bytes(original + b"\n")
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_bundle(self.out)
            file.write_bytes(original)

    def test_inconsistent_target_evidence_is_rejected(self):
        shutil.copytree(ROOT / "examples" / "del64", self.out)
        path = self.out / "report.json"
        original = path.read_text()
        for key in ("total", "by_hp", "shown_by_hp", "by_ps"):
            report = json.loads(original)
            counts = report["analysis"]["target"][key]
            if key == "by_ps":
                counts = counts["P1"]
            if key != "total":
                counts = counts["1"]
            counts["exact"] += 1
            path.write_text(json.dumps(report))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "target"):
                verify_bundle(self.out)

    def test_trusted_preview_cannot_be_substituted_and_copy_is_rechecked(self):
        src = ROOT / "examples" / "del64"
        trusted = file_digest(src / "report.json")
        with self.assertRaises(ValueError):
            projects.export_files(ROOT / "examples" / "del4", self.dest, article=True, expected=trusted)
        original = projects.copy_set

        def damaged(src, dst, names):
            original(src, dst, names)
            (dst / "figure.pdf").write_bytes(b"partial")

        with patch("studio.projects.copy_set", damaged), self.assertRaises(ValueError):
            projects.export_files(src, self.dest, article=True, formats=["pdf"], expected=trusted)
        self.assertFalse(list(self.dest.iterdir()))

    def test_damaged_plate_cannot_be_resealed_as_revision(self):
        with Session() as worker:
            worker.compose([self.job], self.out)
        self.assertEqual(verify_bundle(self.out)["status"], "matched")
        for name in ("methods.txt", "panels.json", "legend.txt", "plate.png"):
            file = self.out / name
            saved = file.read_bytes()
            file.write_bytes(saved + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                projects.project(self.dest, [self.job], projects.LAYOUT, self.out)
            file.write_bytes(saved)
        self.assertFalse(list(self.dest.iterdir()))

    def test_incomplete_manifests_are_not_clean_revisions(self):
        rev = projects.project(self.dest, [self.job], projects.LAYOUT)
        path = rev / "project.json"
        sums = rev / "checksums.json"
        original = sums.read_bytes()
        sums.write_text("{}")
        with self.assertRaises(ValueError):
            projects.read_project(path)
        sums.write_bytes(original)
        source = rev / "sources.local.json"
        data = json.loads(source.read_text())
        data["sources"]["source-1"]["identity"].pop("bam")
        source.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            projects.read_project(path)

    def test_redirected_link_and_same_size_replacement(self):
        replacement = self.work / "other.bed"
        shutil.copy2(self.bed, replacement)
        first = projects.source_snapshot([self.job])
        os.replace(replacement, self.bed)
        self.assertNotEqual(first, projects.source_snapshot([self.job]))
        link = self.work / "current.bed"
        link.symlink_to(self.bed)
        self.job["bed"] = str(link)
        replacement.write_text("syn1\t1005\t1070\tChanged\n")
        before = projects.source_snapshot([self.job])
        link.unlink()
        link.symlink_to(replacement)
        self.assertNotEqual(before, projects.source_snapshot([self.job]))
