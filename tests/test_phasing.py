"""Integration tests with synthetic reads only, invoking real WhatsHap."""

import gzip
import json
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.phasing import haplotag


class TestHaplotag(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="test wh-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.bam = self.root / "reads.bam"
        self.fasta = self.root / "seq.fa"
        self.vcf = self.root / "phase.vcf"
        self.ref = "ACGT" * 50
        self.fasta.write_text(">syn\n" + self.ref + "\n")
        pysam.faidx(str(self.fasta))
        self.write_bam()
        self.write_vcf()

    def write_bam(self, groups=True):
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": len(self.ref)}]}
        if groups:
            header["RG"] = [{"ID": "rg", "SM": "SYN_SAMPLE"}]
        with pysam.AlignmentFile(self.bam, "wb", header=header) as out:
            for name, pos, seq in [
                ("ref", 0, self.ref[:120]),
                ("alt", 0, self.ref[:40] + "G" + self.ref[41:120]),
                ("uninformative", 55, self.ref[55:120]),
                ("outside", 145, self.ref[145:]),
            ]:
                r = pysam.AlignedSegment()
                r.query_name = name
                r.reference_id = 0
                r.reference_start = pos
                r.query_sequence = seq
                r.query_qualities = [35] * len(seq)
                r.cigarstring = f"{len(seq)}M"
                r.mapping_quality = 60
                if groups:
                    r.set_tag("RG", "rg")
                r.set_tag("HP", 2)
                r.set_tag("PS", 9)
                out.write(r)
        pysam.index(str(self.bam))

    def write_vcf(self, gt="0|1:41", ref="A", extra="", sample="SYN_SAMPLE"):
        self.vcf.write_text(
            "##fileformat=VCFv4.2\n##contig=<ID=syn,length=200>\n"
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{sample}\n"
            f"syn\t41\t.\t{ref}\tG\t.\tPASS\t.\tGT:PS\t{gt}\n" + extra
        )

    def tag(self, **kwargs):
        # Marker at 41 lies outside the panel but is spanned by two reads.
        return haplotag(self.bam, self.vcf, self.fasta, "syn:61-100", self.work, **kwargs)

    def snapshot(self):
        return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.iterdir() if p.is_file()}

    def test_existing_hp_replaced_and_uninformative_left_untagged(self):
        before = self.snapshot()
        result, meta = self.tag()
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(result.is_relative_to(self.work))
        with pysam.AlignmentFile(result, "rb", require_index=True) as tagged:
            self.assertEqual(
                {r.query_name: dict(r.tags).get("HP") for r in tagged.fetch("syn", 60, 100)},
                {"ref": 1, "alt": 2, "uninformative": None},
            )
        self.assertEqual(meta["markers"], 1)
        self.assertTrue(meta["explicit_PS"])
        self.assertNotIn("SYN_SAMPLE", json.dumps(meta))
        self.assertNotIn(str(self.root), json.dumps(meta))

    def test_plain_gzip_no_rg_requires_explicit_opt_in_and_respects_orientation(self):
        self.write_bam(groups=False)
        self.write_vcf(gt="1|0:.")
        raw = self.vcf.read_bytes()
        self.vcf = self.root / "compressed.vcf.gz"
        self.vcf.write_bytes(gzip.compress(raw))
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "RG"):
            self.tag()
        path, meta = self.tag(ignore_rg=True)
        self.assertFalse(meta["explicit_PS"])
        self.assertTrue(meta["ignore_read_groups"])
        with pysam.AlignmentFile(path, "rb") as bam:
            self.assertEqual([dict(r.tags).get("HP") for r in bam], [2, 1, None])
        self.assertEqual(before, self.snapshot())

    def test_refuse_unphased_homozygous_or_missing(self):
        for gt in ["0/1:41", "0|0:41", "./.:."]:
            with self.subTest(gt=gt), self.assertRaisesRegex(ValueError, "No phased"):
                self.write_vcf(gt=gt)
                self.tag()

    def test_ineligible_primary_does_not_expand_marker_range_or_require_rg(self):
        source = self.bam
        self.bam = self.root / "filtered.bam"
        with (
            pysam.AlignmentFile(source, "rb") as src,
            pysam.AlignmentFile(self.bam, "wb", template=src) as dst,
        ):
            for record in src:
                if record.query_name == "uninformative":
                    record.mapping_quality = 19
                    record.set_tag("RG", None)
                dst.write(record)
        pysam.index(str(self.bam))
        self.write_vcf(extra="syn\t161\t.\tA\tG\t.\t.\t.\tGT:PS\t0|1:161\n")
        _, meta = self.tag()
        self.assertEqual(meta["excluded_before_tagging"]["low_mapq"], 1)
        self.assertEqual(meta["markers"], 1)
        with self.assertRaisesRegex(ValueError, "RG"):
            self.tag(mapq=0)

    def test_differing_samples_never_combined(self):
        self.write_vcf(sample="OTHER")
        for ignore in [True, False]:
            with self.assertRaisesRegex(ValueError, "SM"):
                self.tag(ignore_rg=ignore)
        with self.assertRaisesRegex(ValueError, "absent"):
            self.tag(sample="NOT_IN_VCF")

    def test_refuse_conflicting_blocks_and_wrong_reference(self):
        self.write_vcf(extra="syn\t65\t.\tA\tG\t.\t.\t.\tGT:PS\t0|1:65\n")
        with self.assertRaisesRegex(ValueError, "Multiple phase sets"):
            self.tag()
        self.write_vcf(ref="C")
        with self.assertRaisesRegex(ValueError, "REF"):
            self.tag()

    def test_indexed_multisample_requires_selection(self):
        self.write_vcf(sample="SYN_SAMPLE\tOTHER", gt="0|1:41\t1|0:41")
        self.vcf = Path(pysam.tabix_index(str(self.vcf), preset="vcf", keep_original=True))
        with self.assertRaisesRegex(ValueError, "Select"):
            self.tag()
        before = self.snapshot()
        path, meta = self.tag(sample="SYN_SAMPLE")
        with pysam.AlignmentFile(path, "rb") as bam:
            self.assertEqual([dict(r.tags).get("HP") for r in bam], [1, 2, None])
        self.assertEqual(before, self.snapshot())

    def test_error_on_missing_fai_does_not_create_it(self):
        index = Path(str(self.fasta) + ".fai")
        index.unlink()
        with self.assertRaisesRegex(ValueError, "fai"):
            self.tag()
        self.assertFalse(index.exists())
