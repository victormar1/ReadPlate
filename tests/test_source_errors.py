"""Stale indexes and damaged annotation files must be visible to the user."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.engine import run
from readplate.examples import ROOT


class SourceErrorsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bam = self.root / "s.bam"
        header = {"HD": {"VN": "1.6", "SO": "coordinate"}, "SQ": [{"SN": "synE", "LN": 2000}]}
        with pysam.AlignmentFile(str(self.bam), "wb", header=header) as out:
            for i in range(8):
                read = pysam.AlignedSegment(out.header)
                read.query_name = f"r{i}"
                read.reference_id = 0
                read.reference_start = 100 + i
                read.mapping_quality = 60
                read.cigarstring = "300M"
                read.query_sequence = "A" * 300
                out.write(read)
        pysam.index(str(self.bam))
        self.job = dict(region="synE:151-300", dpi=150)

    def test_a_stale_index_is_rebuilt_with_a_warning(self):
        index = Path(str(self.bam) + ".bai")
        original = index.read_bytes()
        stat = self.bam.stat()
        fresh = run(self.bam, self.root / "fresh", self.job)
        self.assertEqual(fresh["bam_index"], "existing .bai")
        self.assertFalse(any("index" in w for w in fresh["warnings"]))
        os.utime(index, ns=(stat.st_atime_ns, stat.st_mtime_ns - 10**9))
        stale = run(self.bam, self.root / "stale", self.job)
        self.assertEqual(stale["bam_index"], "temporary .csi")
        (warning,) = [w for w in stale["warnings"] if "index" in w]
        self.assertIn("older than the BAM", warning)
        self.assertEqual(index.read_bytes(), original)
        index.unlink()
        missing = run(self.bam, self.root / "missing", self.job)
        (warning,) = [w for w in missing["warnings"] if "index" in w]
        self.assertIn("No BAM index", warning)

    def test_a_rebuilt_fasta_index_is_reported(self):
        fasta = self.root / "s.fa"
        fasta.write_text(">synE\n" + "A" * 2000 + "\n")
        result = run(self.bam, self.root / "none", self.job, fasta=fasta)
        self.assertTrue(any("FASTA index" in w for w in result["warnings"]))
        pysam.faidx(str(fasta))
        result = run(self.bam, self.root / "with", self.job, fasta=fasta)
        self.assertFalse(any("FASTA index" in w for w in result["warnings"]))

    def test_damaged_annotations_name_the_file_type(self):
        vcf = b"##fileformat=VCFv4.2\n##contig=<ID=synE,length=2000>\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        for role, content, name in (
            ("bed", b"synE\t120\t160\tE1\n" * 400, "a.bed.gz"),
            ("vcf", vcf + b"synE\t170\t.\tA\tC\t.\tPASS\t.\n" * 400, "a.vcf.gz"),
        ):
            whole = gzip.compress(content)
            flipped = bytearray(whole)
            flipped[len(whole) // 2] ^= 255
            for kind, data in (("truncated", whole[:-12]), ("corrupt", flipped), ("not gzip", content)):
                if role == "vcf" and kind == "not gzip":
                    continue  # Plain text is readable whatever its extension.
                with self.subTest(role=role, kind=kind):
                    path = self.root / name
                    path.write_bytes(data)
                    with self.assertRaisesRegex(ValueError, role.upper()):
                        run(self.bam, self.root / "out", self.job, **{role: path})
                    self.assertFalse((self.root / "out").exists())

    def test_the_worker_answers_in_english_by_default(self):
        env = {k: v for k, v in os.environ.items() if k != "READPLATE_LANG"}
        for language, expected in (
            (None, "Unknown engine operation."),
            ("fr", "Opération du moteur inconnue."),
        ):
            result = subprocess.run(
                [sys.executable, "-m", "readplate", "--worker"],
                input=json.dumps(dict(id="a", op="nothing")) + "\n",
                cwd=ROOT,
                env=dict(env, READPLATE_LANG=language) if language else env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            with self.subTest(language=language):
                self.assertEqual(json.loads(result.stdout.splitlines()[-1])["error"], expected)


if __name__ == "__main__":
    unittest.main()
