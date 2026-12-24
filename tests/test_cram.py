"""Exercise native CRAM through the same session and requests used by the CLI and Qt."""

from __future__ import annotations

import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pysam

from readplate.__main__ import main
from readplate.audit import verify_bundle
from readplate.batch import read_manifest, run_batch
from readplate.cram import _reference_md5
from readplate.demo_tracks import synthetic_bam
from readplate.engine import Session
from readplate.examples import ROOT, demo_job
from readplate.sources import source_stamp
from readplate.worker import process_request

DATA = ROOT / "examples" / "data"
REGION = "syn1:1001-1360"


def reply(*args):
    output = io.StringIO()
    with patch.object(sys, "argv", ["readplate", *map(str, args), "--json"]), redirect_stdout(output):
        code = main()
    answer = json.loads(output.getvalue())
    assert answer["ok"] == (code == 0)
    return answer


def encode(path, bam, fasta, options="version=3.0"):
    pysam.view(
        "--no-PG", "-T", str(fasta), "-O", "CRAM," + options, "-o", str(path), str(bam), catch_stdout=False
    )
    pysam.index(str(path))
    return path


class CramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ReadPlate é ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fasta = self.root / "private reference.fa"
        shutil.copyfile(DATA / "reference.fa", self.fasta)
        pysam.faidx(str(self.fasta))
        self.cram = encode(self.root / "private sample.cram", DATA / "demo.bam", self.fasta)
        self.crai = Path(str(self.cram) + ".crai")
        self.job = dict(
            bam=str(self.cram),
            fasta=str(self.fasta),
            settings=dict(region=REGION, deletion="1157-1220", dpi=150),
        )
        self.session = Session()
        self.addCleanup(self.session.clear)
        self.addCleanup(pysam.set_verbosity, pysam.set_verbosity(0))

    def test_header_only_and_cli_regional_queries(self):
        header = reply("--inspect", "--cram", self.cram)
        self.assertTrue(header["ok"], header)
        self.assertEqual(header["report"]["alignment_format"], "CRAM")
        self.assertTrue(header["report"]["has_index"])
        self.assertEqual(header["report"]["contigs"], [dict(name="syn1", length=6000)])
        missing = reply("--inspect", "--cram", self.cram, "--region", REGION)
        self.assertFalse(missing["ok"])
        self.assertIn("--fasta", missing["error"])
        conflict = reply("--inspect", "--cram", self.cram, "--bam", DATA / "demo.bam")
        self.assertFalse(conflict["ok"])
        args = ["--cram", self.cram, "--region", REGION, "--fasta", self.fasta]
        report = reply("--inspect", *args)["report"]
        self.assertEqual(report["eligible"], dict(HP1=120, HP2=120, unassigned=0))
        out = self.root / "new"
        summary = reply(*args, "--brief", "--deletion", "1157-1220", "--out", out, "--dpi", 150)["summary"]
        self.assertEqual(summary["target"]["HP1"]["matching"], 78)
        self.assertEqual(summary["target"]["HP2"]["matching"], 0)
        self.assertIn("CRAM", summary["caption"])
        self.assertEqual(reply("--verify", out)["report"]["status"], "matched")
        self.assertIn("M5 checksum", (out / "methods.txt").read_text())
        self.assertNotIn("private", json.dumps(report))
        for filename in ("methods.txt", "report.json", "settings.json", "figure.svg"):
            self.assertNotIn(str(self.root), (out / filename).read_text())
        bam = self.root / "bam"
        self.session.render(bam, **dict(self.job, bam=str(DATA / "demo.bam")))
        for file in (
            "figure.pdf",
            "figure.svg",
            "figure.png",
            "depth.tsv",
            "sampling.tsv",
            "mismatches.tsv",
        ):
            self.assertEqual((out / file).read_bytes(), (bam / file).read_bytes(), file)

    def test_versions_embedded_reference_clips_and_split_reads(self):
        job = demo_job("clips")
        job["settings"].update(split_reads=True)
        expected = self.session.prepare(**job)["pile"]
        for param in (
            "version=2.1",
            "version=3.0,embed_ref=1",
            "version=3.1,seqs_per_slice=25,slices_per_container=2",
        ):
            with self.subTest(param=param):
                path = encode(self.root / (param + ".cram"), job["bam"], self.fasta, param)
                panel = self.session.prepare(**dict(job, bam=str(path)))
                self.assertEqual(panel["stats"]["bam_index"], "existing .crai")
                self.assertTrue(panel["stats"]["cram_m5_matched"])
                self.assertEqual(panel["pile"], expected)

    def test_read_only_with_missing_stale_invalid_and_short_name_index(self):
        self.crai.unlink()
        Path(str(self.fasta) + ".fai").unlink()

        def snapshot():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.iterdir()}

        before = snapshot()
        first = self.session.prepare(**self.job)
        self.assertEqual(first["stats"]["fasta_index"], "temporary")
        self.assertEqual(first["stats"]["bam_index"], "temporary .crai")
        self.assertTrue(any("CRAI" in w for w in first["pile"]["warnings"]))
        self.assertEqual(before, snapshot())
        pysam.index(str(self.cram))
        short = self.crai.rename(self.cram.with_suffix(".crai"))
        second = self.session.prepare(**self.job)
        self.assertFalse(self.session.cached)
        self.assertEqual(second["stats"]["bam_index"], "existing .crai")
        self.assertEqual(first["pile"]["rows"], second["pile"]["rows"])
        os.utime(short, (1, 1))
        self.assertEqual(self.session.prepare(**self.job)["stats"]["bam_index"], "temporary .crai")
        short.write_bytes(gzip.compress(b"0\t1\t200\t999999999\t50\t200\n"))
        before = snapshot()
        self.assertEqual(self.session.prepare(**self.job)["stats"]["bam_index"], "temporary .crai")
        self.assertEqual(before, snapshot())

    def test_wrong_reference_fails_even_for_embedded_bases_and_no_mismatch_display(self):
        embedded = encode(
            self.root / "embedded.cram", DATA / "demo.bam", self.fasta, "version=3.0,embed_ref=1"
        )
        text = self.fasta.read_text()
        i = text.index("\n") + 1
        self.fasta.write_text(text[:i] + ("A" if text[i] != "A" else "T") + text[i + 1 :])
        for path in (self.cram, embedded):
            out = self.root / "rejected"
            result = reply(
                "--cram", path, "--region", REGION, "--fasta", self.fasta, "--no-mismatches", "--out", out
            )
            self.assertFalse(result["ok"])
            self.assertIn("M5", result["error"])
            self.assertNotIn("private", str(result))
            self.assertFalse(out.exists())
        self.fasta.write_text(">other\nACGTA\n")
        pysam.faidx(str(self.fasta))
        with self.assertRaisesRegex(ValueError, "contigs"):
            self.session.prepare(**self.job)

    def test_truncation_missing_eof_and_unusable_header(self):
        original = self.cram.read_bytes()
        for data in (original[:-38], original[:100], b"bad"):
            self.cram.write_bytes(data)
            response = reply("--inspect", "--cram", self.cram)
            self.assertFalse(response["ok"])
            self.assertIn("CRAM", response["error"])
            self.assertNotIn("private", str(response))

    def test_reference_free_encoding_warns_when_no_header_digest_exists(self):
        cram = self.root / "no-digest.cram"
        pysam.view(
            "--no-PG",
            "-O",
            "CRAM,version=3.0,no_ref=1",
            "-o",
            str(cram),
            str(DATA / "demo.bam"),
            catch_stdout=False,
        )
        pysam.index(str(cram))
        report = reply("--inspect", "--cram", cram, "--region", REGION, "--fasta", self.fasta)["report"]
        self.assertIs(report["cram_m5_matched"], False)
        self.assertTrue(any("No M5" in w for w in report["warnings"]))
        self.assertEqual(sum(report["eligible"].values()), 240)

    def test_reference_digest_cache_follows_the_reference_and_its_index(self):
        with patch("readplate.cram._reference_md5", wraps=_reference_md5) as digest:
            self.session.prepare(**self.job)
            self.session.prepare(**dict(self.job, settings=dict(region="syn1:3001-3096")))
            self.assertEqual(digest.call_count, 1)
            index = Path(str(self.fasta) + ".fai")
            index.write_bytes(index.read_bytes())
            self.session.prepare(**self.job)
            self.assertEqual(digest.call_count, 2)
            self.fasta.write_text(self.fasta.read_text().replace("A", "T"))
            with self.assertRaisesRegex(ValueError, "M5"):
                self.session.prepare(**self.job)
            self.assertEqual(digest.call_count, 3)

    def test_worker_preview_inspection_and_changed_index(self):
        def request(op, **opts):
            return process_request(self.session, dict(id="qt", op=op, **opts))

        self.assertEqual(request("inspect", bam=str(self.cram))["contigs"], {"syn1": 6000})
        r = request("render", job=dict(self.job, out=str(self.root / "preview")))
        self.assertEqual(r["report"]["phase"]["method"], "CRAM HP tags only")
        args = dict(job=self.job, inspection_token=r["inspection_token"])
        panel = request("inspect_rows", **args)
        self.assertEqual(len(panel["rows"]), 240)
        before = source_stamp(self.cram, "bam")
        self.crai.unlink()
        self.assertNotEqual(before, source_stamp(self.cram, "bam"))
        with self.assertRaisesRegex(ValueError, "changed"):
            request("inspect_rows", **args)

    def test_mixed_plate_and_batch_replay(self):
        plate = self.root / "plate"
        self.session.compose([self.job, dict(self.job, bam=str(DATA / "demo.bam"))], plate)
        self.assertEqual(verify_bundle(plate)["status"], "matched")
        legend = (plate / "legend.txt").read_text()
        self.assertIn("Grouping follows CRAM HP tags.", legend)
        self.assertIn("Grouping follows BAM HP tags.", legend)
        manifest = self.root / "cases.tsv"
        manifest.write_text(f"id\tbam\tfasta\tregion\tdpi\nA\t{self.cram.name}\t\t{REGION}\t150\n")
        self.assertIn("FASTA", read_manifest(manifest)[1][0]["error"])
        manifest.write_text(
            f"id\tbam\tfasta\tregion\tdpi\nA\t{self.cram.name}\t{self.fasta.name}\t{REGION}\t150\n"
        )
        folder = self.root / "batch"
        self.assertEqual(run_batch(manifest, folder)["rendered"], 1)
        self.assertEqual(run_batch(manifest, folder, resume=True)["reused"], 1)
        self.crai.unlink()
        self.assertEqual(run_batch(manifest, folder, resume=True)["rendered"], 1)

    def test_special_tracks_and_bgzf_reference(self):
        fa = self.root / "special.fa"
        fa.write_text(">synA\n" + "A" * 500 + "\n")
        pysam.faidx(str(fa))
        bam = synthetic_bam(self.root)
        path = encode(self.root / "special.cram", bam, fa)
        bgzf = str(fa) + ".gz"
        pysam.tabix_compress(str(fa), bgzf)
        args = ["--special", "--region", "synA:1-130", "--dpi", 150]
        c = reply(*args, "--cram", path, "--fasta", bgzf, "--out", self.root / "special")
        self.assertTrue(c["ok"], c)
        b = reply(*args, "--bam", bam, "--out", self.root / "original")
        for field in ("junctions", "supplementary", "modifications", "qc", "primary_count"):
            self.assertEqual(c["report"][field], b["report"][field])
        self.assertFalse(Path(bgzf + ".fai").exists())
        self.assertFalse(Path(bgzf + ".gzi").exists())

    def test_whatshap_reassigns_only_the_temporary_window(self):
        job = demo_job("whatshap")
        path = encode(self.root / "unassigned.cram", job["bam"], self.fasta)
        original = path.read_bytes()
        result = self.session.prepare(**dict(job, bam=str(path)))
        self.assertEqual(result["stats"]["phase"]["method"], "WhatsHap haplotag")
        self.assertEqual(result["pile"]["available"], {"1": 120, "2": 120, "0": 0})
        self.assertEqual(result["pile"]["analysis"]["target"]["by_hp"]["1"]["exact"], 78)
        self.assertEqual(path.read_bytes(), original)
