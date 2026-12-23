"""Batch integrity, cancellation and source drift with synthetic inputs only."""

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate import batch
from readplate.engine import Session
from readplate.examples import ROOT, demo_job
from readplate.worker import process_request

HEADER = "id\tdemo\tdpi\n"
FIRST = "A\tdel64\t150\n"
SECOND = "B\tdel4\t150\n"


class BatchRecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Render the two reference bundles once. Fault injection then copies
        # their actual bytes without repeatedly paying for figure generation.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        with Session() as worker:
            for name in ("del64", "del4"):
                job = demo_job(name)
                job["settings"]["dpi"] = 150
                worker.render(out=cls.base / job["settings"]["region"].split(":")[1], **job)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=self.base)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.tsv = self.home / "panels.tsv"
        self.tsv.write_text(HEADER + FIRST + SECOND)
        self.out = self.home / "batch"
        self.checkpoint = self.out / "batch.json"
        self.worker = Session()
        self.addCleanup(self.worker.clear)
        self.worker.render = self.render

    def render(self, out, settings, **job):
        shutil.copytree(self.base / settings["region"].split(":")[1], out)

    def run_batch(self, **kwargs):
        return batch.run_batch(self.tsv, self.out, resume=self.out.exists(), session=self.worker, **kwargs)

    def read_state(self):
        return json.loads(self.checkpoint.read_text())

    def test_strict_resume_checks_indexes_and_preserves_verification_level(self):
        with patch.object(batch, "_digest", wraps=batch._digest) as digest:
            first = self.run_batch(digest_inputs=True)
            self.assertEqual(first["errors"], [])
            names = [call.args[0].name for call in digest.call_args_list]
            for filename in ("demo.bam", "demo.bam.bai", "reference.fa", "reference.fa.fai"):
                self.assertEqual(names.count(filename), 1)
        resumed = self.run_batch()
        self.assertEqual(resumed["reused"], 2)
        state = self.read_state()
        self.assertEqual(state["verification"], "sha256")
        self.assertEqual(state["manifest_sha256"], hashlib.sha256(self.tsv.read_bytes()).hexdigest())
        self.assertNotIn(str(ROOT), self.checkpoint.read_text())

    def test_crossed_folder_records_and_removed_alias(self):
        self.run_batch()
        state = self.read_state()
        a, b = state["panels"]["A"], state["panels"]["B"]
        old_a, old_b = self.out / a["folder"], self.out / b["folder"]
        a.update(folder=b["folder"], files=b["files"])
        self.checkpoint.write_text(json.dumps(state))
        self.tsv.write_text(HEADER + FIRST)
        result = self.run_batch()
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["rendered"], 1)
        self.assertEqual(result["reused"], 0)
        self.assertEqual(set(self.read_state()["panels"]), {"A"})
        self.assertTrue(old_a.is_dir() and old_b.is_dir())
        self.assertNotIn(result["panels"][0]["folder"], [old_a.name, old_b.name])

    def test_checkpoint_alone_cannot_bless_a_damaged_pdf(self):
        self.run_batch()
        state = self.read_state()
        row = state["panels"]["B"]
        pdf = self.out / row["folder"] / "figure.pdf"
        pdf.write_bytes(b"damaged")
        row["files"]["figure.pdf"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
        self.checkpoint.write_text(json.dumps(state))
        retry = self.run_batch()
        self.assertEqual((retry["rendered"], retry["reused"]), (1, 1))
        self.assertEqual(pdf.read_bytes(), b"damaged")

    def test_replacement_failure_never_retains_an_old_active_result(self):
        first = self.run_batch()
        original = self.out / first["panels"][0]["folder"]
        self.tsv.write_text((HEADER + FIRST + SECOND).replace("64\t150", "64\t300"))
        with patch.object(self.worker, "render", side_effect=OSError("interrupted")):
            retry = self.run_batch()
        self.assertEqual([row["line"] for row in retry["errors"]], [2])
        self.assertTrue((original / "figure.pdf").is_file())
        self.assertEqual(self.read_state()["status"], "incomplete")
        self.assertEqual(set(self.read_state()["panels"]), {"B"})

    def test_mutation_after_first_panel_discards_that_result(self):
        first = self.run_batch()
        damaged = self.out / first["panels"][0]["folder"] / "methods.txt"

        def mutate(step):
            if "2/2" in step:
                damaged.write_text("changed after validation")

        self.worker.progress = mutate
        result = self.run_batch()
        self.assertEqual([r["line"] for r in result["errors"]], [2])
        self.assertEqual(self.read_state()["status"], "incomplete")
        self.assertEqual(set(self.read_state()["panels"]), {"B"})
        self.assertEqual([r["id"] for r in result["panels"]], ["B"])

    def test_source_index_change_invalidates_all_affected_jobs(self):
        bam = self.home / "local.bam"
        shutil.copyfile(ROOT / "examples" / "data" / "demo.bam", bam)
        self.tsv.write_text(
            "id\tbam\tregion\tdeletion\tdpi\n"
            "A\tlocal.bam\tsyn1:1001-1360\t1157-1220\t150\n"
            "B\tlocal.bam\tsyn1:3001-3096\t3052-3055\t150\n"
        )

        def mutate(step):
            if "2/2" in step:
                shutil.copyfile(ROOT / "examples" / "data" / "demo.bam.bai", bam.with_suffix(".bai"))

        self.worker.progress = mutate
        result = self.run_batch(digest_inputs=True)
        self.assertCountEqual([row["line"] for row in result["errors"]], [2, 3])
        self.assertEqual(result["panels"], [])
        self.assertEqual(self.read_state()["panels"], {})
        self.assertEqual(self.read_state()["status"], "incomplete")

    def test_manifest_changes_interrupt_a_run(self):
        def edit(step):
            if "2/2" in step:
                self.tsv.write_text(HEADER + FIRST)

        self.worker.progress = edit
        result = self.run_batch()
        self.assertEqual(result["errors"][0]["line"], 1)
        self.assertIn("manifest changed", result["errors"][0]["error"])
        self.assertEqual(self.read_state()["status"], "incomplete")
        self.assertEqual(self.run_batch()["reused"], 1)

    def test_an_interrupted_resume_remembers_unvisited_candidates(self):
        self.run_batch()

        def interrupt(step):
            if "2/2" in step:
                raise KeyboardInterrupt

        self.worker.progress = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_batch()
        state = self.read_state()
        self.assertEqual(state["status"], "running")
        self.assertEqual(set(state["panels"]), {"A"})
        self.assertEqual(set(state["pending"]), {"B"})
        self.worker.progress = lambda _: None
        self.assertEqual(self.run_batch()["reused"], 2)
        self.assertNotIn("pending", self.read_state())

    def test_conflicting_resume_and_malformed_checkpoint_leave_state_intact(self):
        self.run_batch()
        before = self.checkpoint.read_bytes()
        with batch._exclusive(self.out), self.assertRaisesRegex(ValueError, "already running"):
            self.run_batch()
        self.assertEqual(self.checkpoint.read_bytes(), before)
        for invalid in (
            before[:-4],
            b'{"order":[],' + before[1:],
            b'{"schema":"readplate-batch/1","panels":{}}',
        ):
            self.checkpoint.write_bytes(invalid)
            with self.assertRaisesRegex(ValueError, "batch report"):
                self.run_batch()
            self.assertEqual(self.checkpoint.read_bytes(), invalid)

    def test_bad_tsv_syntax_stops_before_writing(self):
        for contents in (b'id\tdemo\nA\t"del64\n', b"id\tdemo\nA\t\xff\n"):
            self.tsv.write_bytes(contents)
            with self.assertRaisesRegex(ValueError, "Invalid TSV"):
                self.run_batch()
            self.assertFalse(self.out.exists())

    def test_worker_batch_does_not_replace_the_preview(self):
        self.tsv.write_text(HEADER + SECOND)
        with Session() as viewer:
            job = demo_job("del64")
            job["settings"]["dpi"] = 150
            viewer.render(out=self.home / "preview", **job)
            token = viewer.inspection_token
            result = process_request(viewer, {"op": "batch", "manifest": self.tsv, "out": self.out})
            self.assertEqual(result["report"]["errors"], [])
            observations = viewer.inspect_rows(job, token)
            self.assertEqual(observations["report"]["region"], job["settings"]["region"])
