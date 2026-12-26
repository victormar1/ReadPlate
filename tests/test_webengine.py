"""Exercise the local browser's real worker, picker handles and verified publication."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from readplate.audit import verify_bundle
from readplate.examples import ROOT
from studio import projects, webpipe
from studio.webengine import WebEngine, WebError

DATA = ROOT / "examples/data"


class StalledWorkerTest(unittest.TestCase):
    """A worker that stops answering must not trap the session or keep its rendered files."""

    SILENT = "import time; time.sleep(120)"
    # Answers everything except "wait", which only ends when it is cancelled.
    ATTENTIVE = (
        "import json, sys\nfor line in sys.stdin:\n p = json.loads(line); stop = p['op'] == 'cancel'\n"
        " if p['op'] != 'wait': print(json.dumps(dict(id=p['id'], ok=not stop)), flush=True)"
    )

    def setUp(self):
        self.processes = []
        self.use(self.SILENT)
        limit = patch.object(webpipe, "GRACE", 0.5, create=True)
        limit.start()
        self.addCleanup(limit.stop)

    def use(self, code):
        def start():
            child = subprocess.Popen(
                [sys.executable, "-B", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
            self.processes.append(child)
            self.addCleanup(child.wait, 10)
            self.addCleanup(child.kill)
            return child

        patcher = patch.object(webpipe, "_start", start)
        patcher.start()
        self.addCleanup(patcher.stop)

    def background(self, function, *args, **kwargs):
        """Run a call that can hang, and free it when the test ends."""
        pool = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(pool.shutdown)
        self.addCleanup(lambda: [child.kill() for child in self.processes])
        return pool.submit(function, *args, **kwargs)

    def wait_for(self, ready):
        deadline = time.monotonic() + 10
        while not ready():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)

    def render(self):
        engine = WebEngine()
        self.addCleanup(engine.close)
        future = self.background(engine.dispatch, "render", engine.dispatch("demo", {"key": "del64"}))
        self.wait_for(lambda: engine._worker._active)
        return engine, future

    def test_cancel_ends_a_silent_worker_and_the_next_request_starts_another(self):
        engine, render = self.render()
        engine.cancel()
        with self.assertRaises(WebError) as error:
            render.result(timeout=5)
        self.assertEqual(error.exception.code, "cancelled")
        self.assertIsNotNone(self.processes[0].wait(5))
        self.use(self.ATTENTIVE)
        self.assertTrue(engine._worker.call(threading.Event(), "ping")["ok"])

    def test_end_session_does_not_wait_for_a_silent_worker(self):
        engine, render = self.render()
        folder = engine._root
        (folder / "figure.svg").write_text("synthetic")
        self.background(engine.close).result(timeout=6)
        self.assertFalse(folder.exists())
        self.assertIsNotNone(self.processes[0].wait(5))
        with self.assertRaises(WebError):
            render.result(timeout=5)

    def test_cancel_is_not_blocked_by_a_worker_that_stopped_reading(self):
        worker, abort = webpipe.Worker(lambda step: None), threading.Event()
        call = self.background(worker.call, abort, "compose", jobs="x" * 2**20)
        self.wait_for(lambda: worker._active)
        time.sleep(0.2)  # Fill the pipe.
        abort.set()
        self.background(worker.cancel).result(timeout=5)
        with self.assertRaises(WebError) as error:
            call.result(timeout=5)
        self.assertEqual(error.exception.code, "cancelled")

    def test_a_cancelled_request_never_ends_the_worker_of_the_next_one(self):
        self.use(self.ATTENTIVE)
        worker = webpipe.Worker(lambda step: None)
        self.addCleanup(worker.stop)
        for _ in range(2):
            abort = threading.Event()
            call = self.background(worker.call, abort, "wait")
            self.wait_for(lambda: worker._active)
            abort.set()
            worker.cancel()
            with self.assertRaises(WebError) as error:
                call.result(timeout=5)
            self.assertEqual(error.exception.code, "cancelled")
        self.background(worker.call, threading.Event(), "wait")
        time.sleep(1)
        self.assertTrue(worker.alive)
        self.assertEqual(len(self.processes), 1)


class StudioServiceTest(unittest.TestCase):
    def setUp(self):
        self.engine = WebEngine()
        self.addCleanup(self.engine.close)
        work = tempfile.TemporaryDirectory(prefix="local démo ", dir=projects.PRIVATE)
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.output = self.bind("output", self.work)

    def bind(self, role, path):
        return self.engine.bind(role, path)["handle"]

    def call(self, operation, **payload):
        return self.engine.dispatch(operation, payload)

    def rejected(self, code, operation, **payload):
        with self.assertRaises(WebError) as error:
            self.call(operation, **payload)
        self.assertEqual(error.exception.code, code)
        self.assertNotIn(str(self.work), str(error.exception))

    def test_handles_are_local_typed_and_revocable(self):
        job = self.call("demo", key="del64")["job"]
        self.assertNotIn(str(ROOT), json.dumps(job))
        self.rejected("handle", "render", job=dict(job, bam=str(DATA / "demo.bam")))
        self.rejected("handle", "render", job=dict(job, bam=job["fasta"]))
        self.rejected("invalid", "render", job=dict(job, out=self.output))
        self.rejected("invalid", "batch", manifest="demo")
        self.rejected("invalid", "compose", jobs=[job], options={"formats": ["svg"]})
        for path in ("relative.bam", "//example.invalid/file", "https://example.invalid"):
            with self.assertRaises(WebError):
                self.engine.bind("bam", path)
        with self.assertRaises(WebError):
            self.engine.bind("output", DATA / "demo.bam")
        second = WebEngine()
        try:
            with self.assertRaises(WebError):
                second.dispatch("render", {"job": job})
        finally:
            second.close()
        self.call("clear")
        self.rejected("handle", "render", job=job)
        self.engine.close()
        self.rejected("closed", "demo", key="del64")

    def test_export_style_uses_the_rendered_selection_and_cannot_change_filters(self):
        job = self.call("demo", key="del64")["job"]
        panel = self.call("render", job=job)
        key = panel["id"]
        for change in ({"seed": 3}, {"mapq": 0}, {"region": "syn1:1-2"}, {"bam": "a"}, {"dpi": 0}):
            self.rejected("invalid", "restyle", id=key, settings=change)
        changes = dict(title="Synthetic panel", width_mm=135, row_fill=0.65, hp1="#005D8D", dpi=300)
        proof = self.call("restyle", id=key, settings=changes)
        self.assertTrue(proof["cached"])
        self.assertNotEqual(proof["svg"], panel["svg"])
        self.assertEqual(proof["report"]["analysis"], panel["report"]["analysis"])
        self.assertEqual(proof["report"]["preflight"]["width_mm"], 135)
        self.assertEqual(proof["job"]["settings"], {**job["settings"], **changes})
        self.assertEqual(len(self.call("inspect", id=key)["rows"]), 240)
        self.rejected("stale", "inspect", id=proof["id"])
        self.rejected("invalid", "restyle", id=key, settings={"width_mm": 1})
        saved = self.work / self.call("export", id=proof["id"], output=self.output)["name"]
        self.assertEqual(verify_bundle(saved)["status"], "matched")
        self.assertEqual((saved / "figure.svg").read_text(encoding="utf-8"), proof["svg"])
        self.assertEqual(json.loads((saved / "settings.json").read_text())["title"], changes["title"])
        # A newer preview retires only its predecessor. Replacing A retires both.
        next_proof = self.call("restyle", id=key, settings={"grayscale": True})
        self.rejected("stale", "check", id=proof["id"])
        self.call("check", id=key)
        self.call("render", job=job)
        self.rejected("stale", "export", id=next_proof["id"], output=self.output)

    def test_export_styles_follow_their_own_track(self):
        a = self.call("render", **self.call("demo", key="del64"))
        b_job = self.call("demo", key="whatshap")["job"]
        b = self.call("compare", id=a["id"], job=b_job)
        first = self.call("restyle", id=a["id"], settings={"width_mm": 135})
        second = self.call("restyle", id=b["id"], settings={"width_mm": 180})
        self.assertEqual(second["report"]["analysis"], b["report"]["analysis"])
        self.call("compare", id=a["id"], job=b_job)
        self.rejected("stale", "check", id=second["id"])
        self.call("check", id=first["id"])
        self.call("check", id=a["id"])

    def test_reference_workflow_comparison_and_omissions(self):
        job = self.call("demo", key="del64")["job"]
        self.assertEqual(self.call("contigs", bam=job["bam"]), {"contigs": {"syn1": 6000}})
        panel = self.call("render", job=job)
        key = panel["id"]
        self.assertEqual((len(panel["rows"]), len(panel["depth"]), max(panel["depth"])), (90, 360, 240))
        proof = panel["report"]["preflight"]["fidelity"]
        self.assertEqual(proof["blocks"], 201)
        self.assertNotIn("inspection_token", panel)
        self.assertNotIn(str(ROOT), json.dumps(panel))
        sample = panel["report"]["analysis"]["target"]
        self.assertEqual(sample["by_hp"]["1"]["exact"], 78)
        self.assertEqual(sample["shown_by_hp"]["1"]["exact"], 32)
        self.assertEqual(panel["svg"], (ROOT / "examples/del64/figure.svg").read_text(encoding="utf-8"))
        self.rejected("comparison", "compare", id=key, job=job)
        self.rejected("comparison", "compare", id=key, **self.call("demo", key="del4"))
        second = self.call("compare", id=key, **self.call("demo", key="whatshap"))
        self.assertEqual(second["report"]["phase"]["method"], "WhatsHap haplotag")
        self.rejected("stale", "inspect", id=second["id"])
        evidence = self.call("inspect", id=key)["rows"]
        self.assertEqual(len(evidence), 240)
        self.assertEqual(sum(not row["shown"] for row in evidence), 150)
        matches = [r for r in evidence if ["D", 1156, 57, None] in r["audit_events"]]
        self.assertEqual([r["shown"] for r in matches], [False] * 4)
        self.assertFalse(any(["N", 1156, 57, None] in r["audit_events"] for r in evidence))
        bundle = self.call("export", id=key, output=self.output)
        self.assertCountEqual(bundle["files"], projects.ARCHIVE)
        saved = self.work / bundle["name"]
        self.assertEqual(verify_bundle(saved)["status"], "matched")
        self.assertNotIn("display_index", (saved / "report.json").read_text(encoding="utf-8"))
        self.assertEqual((saved / "figure.svg").read_text(encoding="utf-8"), panel["svg"])
        changed = dict(job, settings={**job["settings"], "seed": 1})
        self.call("render", job=changed)
        for old in (key, second["id"]):
            self.rejected("stale", "export", id=old, output=self.output)

    def test_saved_workspace_and_style_only_plate_update(self):
        job = self.call("demo", key="del64")["job"]
        first = self.call("render", job=job)
        other = self.call("compare", id=first["id"], job=self.call("demo", key="whatshap")["job"])
        a = self.call("restyle", id=first["id"], settings={"width_mm": 135, "hp1": "#16558A"})
        b = self.call("restyle", id=other["id"], settings={"width_mm": 180, "title": "Track B"})
        options = dict(frames=[dict(x=0, y=0, width=135, height=52)], dpi=175)
        plate = self.call("compose", jobs=[job], options=options)
        changed = {**job, "settings": {**job["settings"], "mapq": 19}}
        self.rejected("invalid", "compose", jobs=[changed], options=options, reference=plate["id"])
        plate = self.call("compose", jobs=[a["job"]], options=options, reference=plate["id"])
        views = [{"id": first["id"], "style": a["id"]}, {"id": other["id"], "style": b["id"]}]
        revision = self.call("save", id=plate["id"], output=self.output, views=views)
        recipe = self.work / revision["name"] / "project.json"
        opened = self.call("open", project=self.bind("project", recipe))
        self.assertEqual(opened["options"]["frames"], options["frames"])
        self.assertEqual(opened["views"][1]["style"]["title"], "Track B")
        self.assertEqual(opened["views"][0]["style"]["width_mm"], 135)
        self.assertNotIn("Track B", recipe.read_text(encoding="utf-8"))
        self.assertNotIn(str(ROOT), json.dumps(opened))
        self.assertNotIn("mapq", opened["views"][1]["style"])
        self.rejected(
            "invalid", "style", document={"schema": "readplate.style.v1", "settings": {"seed": 123}}
        )

    def test_linked_plate_revision_and_cli_replay(self):
        plan = self.call("demo_plate")
        self.assertEqual(len(plan["jobs"]), 6)
        self.assertEqual(plan["jobs"][-1]["zoom"], "syn1:1121-1280")
        plate = self.call("compose", jobs=plan["jobs"], options=plan["options"])
        self.assertTrue(plate["report"]["panels"][-1]["linked_zoom"])
        revision = self.call("save", id=plate["id"], output=self.output)
        saved = self.work / revision["name"]
        recipe = saved / "project.json"
        self.assertEqual(verify_bundle(saved)["status"], "matched")
        self.assertFalse(projects.read_project(recipe)[2])
        project = self.bind("project", recipe)
        reopened = self.call("open", project=project)
        self.assertEqual(reopened["jobs"], plan["jobs"])
        replay = self.work / "CLI replay"
        command = [sys.executable]
        if os.name == "nt":
            command = [
                "wsl.exe",
                "-d",
                os.getenv("READPLATE_WSL", "Ubuntu"),
                "--cd",
                str(ROOT),
                "--exec",
                ".venv/bin/python",
            ]
        subprocess.run(
            [*command, "-m", "readplate", "--compose", str(recipe), "--out", str(replay)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual((saved / "plate.svg").read_bytes(), (replay / "plate.svg").read_bytes())
        article = self.call("export", id=plate["id"], output=self.output, article=True, formats=["pdf"])
        self.assertCountEqual(article["files"], ["plate.pdf", "legend.txt"])
        (saved / "checksums.json").write_text("{}", encoding="utf-8")
        self.rejected("invalid_project", "open", project=project)

    def test_linked_detail_keeps_parent_sample_and_depth(self):
        job = self.call("demo", key="del64")["job"]
        parent = self.call("render", job=job)
        zoom = self.call("render", job=dict(job, zoom="syn1:1172-1189"))
        detail = zoom["report"]["preflight"]
        self.assertEqual(zoom["rows"], parent["rows"])
        self.assertEqual(zoom["depth"], parent["depth"])
        self.assertEqual(zoom["depth"][171:189], [120] * 18)
        self.assertEqual((detail["nrows"], detail["rows_with_bases"]), (90, 45))
        self.assertEqual((detail["max_depth"], zoom["report"]["max_depth"]), (120, 240))
        self.assertEqual(detail["fidelity"]["depth_positions"], 18)
        rows = self.call("inspect", id=zoom["id"])["rows"]
        self.assertEqual(len(rows), 240)
        self.assertEqual(
            [row["index"] for row in rows if row["shown"]],
            [row["index"] for row in parent["rows"]],
        )

    @unittest.skipIf(os.name == "nt", "Synthetic CRAM construction uses the Linux engine environment")
    def test_cram_contigs_reference_comparison_and_changed_index(self):
        import pysam

        from tests.cram_data import convert

        cram = self.work / "demo.cram"
        fasta = self.work / "reference.fa"
        shutil.copyfile(DATA / "reference.fa", fasta)
        convert(DATA / "demo.bam", fasta, cram)
        Path(f"{cram}.crai").unlink()
        job = self.call("demo", key="del64")["job"]
        source = dict(job, bam=self.bind("bam", cram))
        self.assertEqual(self.call("contigs", bam=source["bam"]), {"contigs": {"syn1": 6000}})
        with self.assertRaises(WebError) as error:
            self.call("render", job=dict(source, fasta=""))
        self.assertIn("CRAM needs its reference", str(error.exception))
        self.assertIn("Un CRAM nécessite sa référence", webpipe.french(str(error.exception)))
        original = self.call("render", job=job)
        track = self.call("compare", id=original["id"], job=source)
        self.assertEqual(track["comparison"]["source"], "distinct_files")
        self.assertEqual(track["report"]["phase"]["method"], "CRAM HP tags only")
        self.assertEqual(track["report"]["analysis"], original["report"]["analysis"])
        panel = self.call("render", job=source)
        self.assertEqual(len(self.call("inspect", id=panel["id"])["rows"]), 240)
        for index in (Path(f"{cram}.crai"), cram.with_suffix(".crai")):
            with self.subTest(index=index.name):
                self.assertFalse(index.exists())
                panel = self.call("render", job=source)
                pysam.index(str(cram), str(index))
                self.rejected("stale", "inspect", id=panel["id"])
                index.unlink()

    def test_changed_sidecar_and_swapped_valid_bundle_block_export(self):
        bam = self.work / "test local.bam"
        shutil.copyfile(DATA / "demo.bam", bam)
        job = self.call("demo", key="del64")["job"]
        job["bam"] = self.bind("bam", bam)
        key = self.call("render", job=job)["id"]
        index = bam.with_suffix(".bam.bai")
        self.assertFalse(index.exists())
        shutil.copyfile(DATA / "demo.bam.bai", index)
        self.rejected("stale", "inspect", id=key)
        index.unlink()
        self.rejected("stale", "export", id=key, output=self.output)
        shutil.copyfile(DATA / "demo.bam.bai", index)
        key = self.call("render", job=job)["id"]
        location = self.engine._proofs["panel"].folder
        shutil.copytree(ROOT / "examples/del4", location, dirs_exist_ok=True)
        self.assertEqual(verify_bundle(location)["status"], "matched")
        self.rejected("integrity", "export", id=key, output=self.output)
        self.assertCountEqual(self.work.iterdir(), [bam, index])

    def test_cancellation_recovery_and_interrupted_copy(self):
        started = threading.Event()
        resume = threading.Event()

        def progress(step):
            started.set()
            resume.wait(30)

        self.engine._worker.progress = progress
        job = self.call("demo", key="del64")["job"]
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.call, "render", job=job)
            try:
                self.assertTrue(started.wait(30))
                self.rejected("busy", "demo", key="del4")
                self.engine.cancel()
            finally:
                resume.set()
            with self.assertRaises(WebError) as error:
                future.result(timeout=30)
        self.assertEqual(error.exception.code, "cancelled")
        self.assertFalse(self.engine._proofs)
        key = self.call("render", job=job)["id"]
        original = projects.copy_set

        def interrupt(*args):
            original(*args)
            self.engine.cancel()

        with patch.object(projects, "copy_set", side_effect=OSError):
            with self.assertRaises(WebError):
                self.call("export", id=key, output=self.output)
        with patch.object(projects, "copy_set", side_effect=interrupt):
            self.rejected("cancelled", "export", id=key, output=self.output)
        self.assertFalse(list(self.work.iterdir()))
        self.assertTrue(self.call("check", id=key)["valid"])

    def test_failed_or_cancelled_requests_keep_the_previous_results(self):
        job = self.call("demo", key="del64")["job"]
        panel = self.call("render", job=job)
        track = self.call("compare", id=panel["id"], **self.call("demo", key="whatshap"))
        plate = self.call("compose", jobs=[job])
        folders = set(self.engine._root.iterdir())

        def keeps_everything():
            for result in (panel, track, plate):
                self.assertTrue(self.call("check", id=result["id"])["valid"])
            self.assertEqual(set(self.engine._root.iterdir()), folders)

        typo = dict(job, settings={**job["settings"], "mapq": 999})
        clipped = dict(job, settings={**job["settings"], "font_pt": 30})
        for bad in (typo, dict(job, bam="unknown"), clipped):
            for operation, payload in (
                ("render", dict(job=bad)),
                ("compare", dict(id=panel["id"], job=bad)),
                ("compose", dict(jobs=[job, bad])),
            ):
                with self.subTest(operation=operation), self.assertRaises(WebError):
                    self.call(operation, **payload)
                keeps_everything()
        self.rejected("invalid", "compose", jobs=[job], options={"formats": ["svg"]})
        keeps_everything()
        call = self.engine._worker.call

        def crash(*args, **kwargs):
            self.engine._worker.stop()
            raise WebError("engine", "synthetic")

        def cancel(*args, **kwargs):
            reply = call(*args, **kwargs)
            self.engine.cancel()
            return reply

        for code, effect in (("engine", crash), ("cancelled", cancel)):
            with patch.object(self.engine._worker, "call", side_effect=effect):
                self.rejected(code, "render", job=job)
                self.rejected(code, "compose", jobs=[job])
                self.rejected(code, "inspect", id=panel["id"])
            keeps_everything()
        saved = self.call("export", id=panel["id"], output=self.output)
        self.assertEqual(verify_bundle(self.work / saved["name"])["status"], "matched")
        # A success replaces the panel and its comparison, but not the plate.
        latest = self.call("render", job=job)
        self.rejected("stale", "check", id=panel["id"])
        self.rejected("stale", "check", id=track["id"])
        self.assertTrue(self.call("check", id=latest["id"])["valid"])
        self.assertTrue(self.call("check", id=plate["id"])["valid"])
        self.assertEqual(len(list(self.engine._root.iterdir())), 3)

    def test_rows_must_still_match_the_figure_after_an_engine_restart(self):
        panel = self.call("render", **self.call("demo", key="del64"))
        self.engine._worker.stop()
        evidence = self.call("inspect", id=panel["id"])["rows"]
        self.assertEqual(sum(row["shown"] for row in evidence), len(panel["rows"]))
        self.engine._proofs["panel"].rows[0]["mapq"] += 1
        self.rejected("stale", "inspect", id=panel["id"])
        self.rejected("stale", "export", id=panel["id"], output=self.output)

    def test_plate_errors_name_the_panel(self):
        job = self.call("demo", key="del64")["job"]
        typo = dict(job, settings={**job["settings"], "mapq": 999})
        unphased = dict(job, vcf="", settings={**job["settings"], "phase": "whatshap"})
        empty = dict(job, settings={**job["settings"], "region": "syn1:5990-6000", "deletion": ""})
        for bad in (typo, dict(job, bam="unknown"), unphased, empty):
            with self.assertRaises(WebError) as error:
                self.call("compose", jobs=[job, bad])
            self.assertRegex(str(error.exception), "^Panel B · .")
        with self.assertRaises(WebError) as error:
            self.call("compose", jobs=[job], options={"dpi": 1})
        self.assertNotIn("Panel", str(error.exception))

    def test_a_replaced_source_must_be_chosen_again(self):
        bam = self.work / "replaced.bam"
        shutil.copyfile(DATA / "demo.bam", bam)
        job = dict(self.call("demo", key="del64")["job"], bam=self.bind("bam", bam))
        shutil.copyfile(bam, self.work / "new.bam")
        (self.work / "new.bam").replace(bam)
        self.rejected("handle", "render", job=job)

    @unittest.skipIf(os.name == "nt", "Synthetic BAM construction uses the Linux engine environment")
    def test_opposite_patterns_phase_blocks_target_denominators_and_mapq(self):
        import pysam

        def make_track(number, reverse):
            path = self.work / f"track{number}.bam"
            header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn1", "LN": 6000}]}
            patterns = [
                (0, "4M", 60, 2, 1),
                (5, "10M3D20M", 60, 1, 1),
                (5, "10M3D20M", 30, 1, 2),
                (5, "11M", 30, 1, 2),
                (5, "33M", 10, 1, 1),
            ]
            with pysam.AlignmentFile(path, "wb", header=header) as out:
                for i, (start, cigar, mapq, hp, ps) in enumerate(patterns):
                    r = pysam.AlignedSegment(out.header)
                    r.query_name = f"synthetic_{i}"
                    r.reference_id = 0
                    r.reference_start = start
                    r.cigarstring = cigar
                    r.query_sequence = "A" * r.infer_query_length()
                    r.flag = 0
                    r.mapping_quality = mapq
                    r.set_tag("HP", 3 - hp if reverse else hp)
                    r.set_tag("PS", ps)
                    out.write(r)
            return dict(
                bam=self.bind("bam", path),
                fasta=self.bind("fasta", DATA / "reference.fa"),
                settings=dict(region="syn1:1-50", deletion="16-18", per_hp=1, dpi=200),
            )

        a, b = make_track(1, False), make_track(2, True)
        panel = self.call("render", job=a)
        report = panel["report"]
        self.assertEqual(report["available"]["1"], 3)
        self.assertTrue(report["multiple_ps"])
        target = report["analysis"]["target"]
        self.assertEqual(target["outside"], 1)
        self.assertEqual(target["total"]["partial"], 1)
        self.assertEqual(target["by_hp"]["1"]["exact"], 2)
        self.assertEqual(target["by_hp"]["2"]["eligible"], 0)
        self.assertEqual(target["shown_by_hp"]["1"]["eligible"], 1)
        alternate = self.work / "different.fa"
        alternate.write_bytes(b">syn1\nGCAC\n")
        self.rejected(
            "comparison", "compare", id=panel["id"], job=dict(b, fasta=self.bind("fasta", alternate))
        )
        comparison = self.call("compare", id=panel["id"], job=b)
        other = comparison["report"]["analysis"]["target"]
        self.assertEqual(other["by_hp"]["2"]["exact"], 2)
        self.assertEqual(other["by_hp"]["1"]["eligible"], 0)
        self.assertEqual(len(self.call("inspect", id=panel["id"])["rows"]), 4)
        (self.work / "track2.bam").touch()
        self.rejected("stale", "check", id=comparison["id"])
        self.assertTrue(self.call("check", id=panel["id"])["valid"])
        self.engine._worker.stop()
        self.assertTrue(self.call("check", id=panel["id"])["valid"])
