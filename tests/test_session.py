"""Integration checks with synthetic data, native rendering and worker pipes."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pysam

from readplate.batch import load_plan, run_batch
from readplate.engine import PRIVATE, Session, staged_output
from readplate.examples import ROOT, demo_job
from readplate.sources import local


class SessionTest(unittest.TestCase):
    def setUp(self):
        PRIVATE.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=PRIVATE, prefix="tests séries ")
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.session = Session()
        self.addCleanup(self.session.clear)

    def test_style_revision_never_reopens_source_or_rephases(self):
        job = demo_job("whatshap")
        first = self.session.prepare(**job)
        first["pile"]["warnings"].append("User edit")
        self.assertFalse(self.session.cached)
        job["settings"].update(
            depth_by_hp=True,
            title="Revision",
            grayscale=True,
            width_mm=101,
            row_fill=0.84,
            dpi=300,
            font_pt=8.5,
        )
        with (
            patch("readplate.engine.extract", side_effect=AssertionError),
            patch("readplate.engine.haplotag", side_effect=AssertionError),
            patch("readplate.engine.indexed_bam", side_effect=AssertionError),
        ):
            next_panel = self.session.prepare(**job)
            self.assertTrue(self.session.cached)
        self.assertEqual(next_panel["settings"].title, "Revision")
        self.assertNotIn("User edit", next_panel["pile"]["warnings"])
        self.assertEqual(first["pile"]["rows"], next_panel["pile"]["rows"])
        job["settings"]["mapq"] = 25
        with patch("readplate.engine.haplotag", side_effect=ValueError("rephase")):
            with self.assertRaisesRegex(ValueError, "rephase"):
                self.session.prepare(**job)
        self.assertFalse(self.session.cached)

    def test_header_source_change_and_depth_groups(self):
        job = demo_job("del64")
        bed = self.temp / "test.bed"
        bed.write_text("syn1\t1001\t1089\tExon\n")
        job["bed"] = bed
        before = self.session.prepare(**job)
        self.assertEqual(before["features"][0][-1], "Exon")
        bed.write_text("syn1\t1001\t1089\tNew label\n")
        after = self.session.prepare(**job)
        self.assertFalse(self.session.cached)
        self.assertEqual(after["features"][0][-1], "New label")
        dest = self.temp / "depth"
        report = self.session.render(out=dest, **job)
        self.assertTrue(self.session.cached)
        self.assertEqual(report["analysis"]["target"]["by_hp"]["1"]["exact"], 78)
        self.assertEqual(report["preflight"]["region"], "syn1:1001-1360")
        with (dest / "depth.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 360)
        for row in rows:
            self.assertEqual(int(row["depth"]), sum(int(row[h]) for h in ("hp1", "hp2", "unassigned")))

    def test_mixed_phase_sets_use_total_depth_and_independent_target_counts(self):
        from readplate.audit import verify_bundle
        from studio.analysis import analysis_html, event_row

        job = demo_job("del64")
        path = self.temp / "independent.bam"
        with (
            pysam.AlignmentFile(job["bam"], "rb") as src,
            pysam.AlignmentFile(path, "wb", template=src) as dst,
        ):
            for i, record in enumerate(src.fetch("syn1", 1000, 1360)):
                record.set_tag("PS", 100 + i % 2)
                dst.write(record)
        pysam.index(str(path))
        job.update(bam=str(path))
        job["settings"].update(depth_by_hp=True, dpi=150, per_hp=4)
        folder = self.temp / "independent"
        report = self.session.render(out=folder, **job)
        self.assertTrue(report["multiple_ps"])
        self.assertFalse(report["preflight"]["depth_by_hp"])
        self.assertFalse(report["preflight"]["fidelity"]["stacked_depth"])
        self.assertEqual(
            (folder / "depth.tsv").read_text().splitlines()[0], "contig\tposition_1based\tdepth"
        )
        methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertNotIn("Depth was stacked", methods)
        self.assertIn("Block P1.", methods)
        self.assertIn("Block P2.", methods)
        self.assertIn("Selection by phase set", analysis_html(report))
        for flag in report["analysis"]["sampling"]["flags"]:
            if "ps" in flag:
                self.assertIn(flag["ps"], event_row(flag)[0])
        self.assertEqual(verify_bundle(folder)["status"], "matched")
        plate = self.temp / "paired"
        self.session.compose([job, job], plate)
        self.assertNotIn("stacked by HP", (plate / "legend.txt").read_text(encoding="utf-8"))
        self.assertEqual(verify_bundle(plate)["status"], "matched")
        target = report["analysis"]["target"]
        target["shown_by_ps"]["P1"]["1"]["exact"] += 1
        (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaises(ValueError):
            verify_bundle(folder)

    def test_failure_leaves_no_finished_export(self):
        out = self.temp / "blocked"
        with self.assertRaises(OSError):
            with staged_output(out) as stage:
                (stage / "file.txt").write_text("only part")
                raise OSError("out of space")
        self.assertEqual(list(self.temp.iterdir()), [])
        out.mkdir()
        with self.assertRaisesRegex(ValueError, "exists"):
            with staged_output(out):
                self.fail("must reject existing destination")
        link = self.temp / "link"
        link.symlink_to(self.temp / "absent")
        with self.assertRaisesRegex(ValueError, "exists"):
            with staged_output(link):
                self.fail("must reject a dangling link")
        with self.assertRaisesRegex(ValueError, "local paths"):
            local(r"\/x\abc.bam")

    def test_validate_entire_manifest_without_writing(self):
        manifest = self.temp / "lot.tsv"
        manifest.write_text(
            "id\tdemo\tregion\tper_hp\n"
            "Bad1\tdel64\tsyn1:0-123\t45\n"
            "Bad2\tdel4\tsyn1:3001-3096\t-1\n"
            "Valid\tclips\tsyn1:5001-5420\t15\n"
            "../outside\tclips\tsyn1:5001-5420\t15\n"
        )
        out = self.temp / "out"
        for validate in (False, True):
            report = run_batch(manifest, out, session=self.session, validate_only=validate)
            self.assertEqual([entry["line"] for entry in report["errors"]], [2, 3, 5])
            self.assertEqual(report["count"], 4)
            self.assertFalse(out.exists())

    def test_resume_checks_settings_sources_and_all_output_bytes(self):
        manifest = self.temp / "lot.tsv"
        bam = self.temp / "private-bam.bam"
        bam.write_bytes((ROOT / "examples/data/demo.bam").read_bytes())
        text = (
            "id\tbam\tregion\tdpi\tdepth_scale\twidth_mm\n"
            "A\tprivate-bam.bam\tsyn1:1001-1360\t150\ttrue\t87,5\n"
            "B\tprivate-bam.bam\tsyn1:3001-3096\t150\tfalse\t90\n"
        )
        manifest.write_text(text)
        out = self.temp / "out"

        def run(resume=True):
            result = run_batch(manifest, out, session=self.session, resume=resume, digest_inputs=True)
            self.assertEqual(result["errors"], [])
            return result

        first = run(False)
        self.assertEqual(first["rendered"], 2)
        self.assertEqual(run()["reused"], 2)
        damaged = out / first["panels"][0]["folder"] / "figure.pdf"
        damaged.write_bytes(b"partial")
        second = run()
        self.assertEqual(second["reused"], 1)
        self.assertEqual(damaged.read_bytes(), b"partial")
        manifest.write_text(text.replace("87,5", "88"))
        self.assertEqual(run()["rendered"], 1)
        bam.touch()
        self.assertEqual(run()["rendered"], 2)
        checkpoint = (out / "batch.json").read_text()
        self.assertNotIn("private-bam", checkpoint)
        self.assertNotIn(str(self.temp), checkpoint)

    def test_compose_review_includes_all_panels(self):
        plan = self.temp / "plate.json"
        plan.write_text(
            json.dumps(
                dict(
                    jobs=[dict(demo="del64"), dict(demo="del4", zoom="syn1:3040-3070")],
                    options={"dpi": 150},
                )
            )
        )
        out = self.temp / "plate"
        self.session.compose(**load_plan(plan), out=out)
        observations = json.loads((out / "panels.json").read_text())
        self.assertEqual(len(observations), 2)
        self.assertEqual(observations[1]["zoom"], "syn1:3040-3070")
        self.assertNotIn(str(ROOT), json.dumps(observations))
        self.assertEqual(observations[1]["analysis"]["target"]["by_hp"]["1"]["exact"], 120)
        self.assertIn("Panel B", (out / "methods.txt").read_text())

    def test_cli_json_success_and_errors(self):
        for expected, args in (
            (True, ["--mapq", "20", "--out", str(self.temp / "cli")]),
            (False, ["--mapq", "-1"]),
            (False, ["--mapq", "bad"]),
        ):
            result = subprocess.run(
                [sys.executable, "-m", "readplate", "--json", "--demo", "del4", *args],
                text=True,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0 if expected else 1)
            response = json.loads(result.stdout)
            self.assertEqual(response["ok"], expected)
            if expected:
                self.assertEqual(sum(response["report"]["available"].values()), 240)
            else:
                self.assertIn("error", response)

    def test_worker_progress_cache_clear_cancellation_and_restart(self):
        proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "readplate", "--worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

        def send(**job):
            proc.stdin.write(json.dumps(job) + "\n")
            proc.stdin.flush()

        def result(token):
            while True:
                answer = json.loads(proc.stdout.readline())
                self.assertEqual(answer["id"], token)
                if "ok" in answer:
                    return answer

        try:
            send(id=0, op="diagnose")
            self.assertIn("progress", json.loads(proc.stdout.readline()))
            send(id=0, op="cancel")
            self.assertEqual(result(0)["code"], "cancelled")
            send(id=1, op="inspect", bam="examples/data/demo.bam")
            self.assertEqual(result(1)["contigs"], {"syn1": 6000})
            send(
                id=11,
                op="special",
                bam="examples/data/demo.bam",
                region="syn1:1001-1360",
                out=str(self.temp / "tracks"),
                mapq=20,
                min_ml=128,
                dpi=150,
            )
            special = result(11)
            self.assertTrue(special["ok"], special.get("error"))
            self.assertEqual(special["report"]["primary_count"], 240)
            self.assertTrue((self.temp / "tracks" / "figure.pdf").is_file())
            job = demo_job("del4")
            send(id=8, op="clear")
            self.assertTrue(result(8)["ok"])
            for n in (2, 3, 4):
                if n == 4:
                    send(id=10, op="clear")
                    self.assertTrue(result(10)["ok"])
                job["settings"].update(title=f"Trial {n}", dpi=150)
                send(id=n, op="render", job=dict(out=str(self.temp / str(n)), **job))
                answer = result(n)
                self.assertTrue(answer["ok"], answer.get("error"))
                self.assertEqual(answer["cached"], n == 3)
                self.assertEqual(len(answer["rows"]), 90)
                self.assertNotIn("sim000", json.dumps(answer))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=15)
            finally:
                proc.stdout.close()
        self.assertEqual(proc.returncode, 0)
