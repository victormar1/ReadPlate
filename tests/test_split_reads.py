"""Large deletions that an aligner reports as primary and supplementary records."""

import random
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.alignments import extract
from readplate.audit import verify_bundle
from readplate.engine import run

LENGTH = 9000


class SplitReadsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def bam(self, records, name="split"):
        path = self.root / f"{name}.bam"
        header = {
            "HD": {"VN": "1.6", "SO": "coordinate"},
            "SQ": [{"SN": "synS", "LN": LENGTH}],
            "RG": [{"ID": "g", "SM": "s"}],
        }
        with pysam.AlignmentFile(str(path), "wb", header=header) as out:
            for name, start, cigar, flag, tags in sorted(records, key=lambda r: r[1]):
                read = pysam.AlignedSegment(out.header)
                read.query_name = name
                read.reference_id = 0
                read.reference_start = start
                read.flag = flag
                read.mapping_quality = tags.pop("MQ", 60)
                read.cigarstring = cigar
                read.query_sequence = "A" * read.infer_query_length()
                read.set_tag("RG", "g")
                for tag, value in tags.items():
                    read.set_tag(tag, value)
                out.write(read)
        pysam.index(str(path))
        return path

    def deletion(self, n=6, *, hard=True):
        """Bases 2001-7000 are deleted on HP1. HP2 spans the interval."""
        records = []
        clip = "H" if hard else "S"
        for i in range(n):
            left, right = (600, 300) if i % 2 else (300, 600)
            flags = (0, 2048) if i % 2 else (2048, 0)
            first = f"{left}M{right}{clip if flags[0] else 'S'}"
            second = f"{left}{clip if flags[1] else 'S'}{right}M"
            tags = {"HP": 1, "PS": 5}
            records.append((f"d{i}", 2000 - left, first, flags[0], dict(tags) if not flags[0] else {}))
            records.append((f"d{i}", 7000, second, flags[1], dict(tags) if not flags[1] else {}))
            records.append((f"w{i}", 1500, "6200M", 0, {"HP": 2, "PS": 5}))
        return self.bam(records)

    def test_primary_only_depth_reports_the_omitted_segments(self):
        data = extract(self.deletion(), "synS", 1901, 7100, deletion="2001-7000")
        self.assertEqual(data["coverage_hp"]["1"][50], 3)
        self.assertEqual(data["excluded"]["supplementary"], 6)
        self.assertEqual(data["excluded"]["secondary"], 0)
        self.assertEqual(data["analysis"]["target"]["by_hp"]["1"]["split"], 0)

    def test_joined_segments_restore_depth_and_support(self):
        for hard in (True, False):
            with self.subTest(hard=hard):
                data = extract(
                    self.deletion(hard=hard), "synS", 1901, 7100, deletion="2001-7000", split_reads=True
                )
                hp1 = data["coverage_hp"]["1"]
                self.assertEqual((hp1[50], hp1[3000], hp1[5150]), (6, 0, 6))
                self.assertEqual(data["available"], {"1": 6, "2": 6, "0": 0})
                target = data["analysis"]["target"]
                self.assertEqual(target["by_hp"]["1"]["split"], 6)
                self.assertEqual(target["by_hp"]["1"]["exact"], 0)
                self.assertEqual(target["by_hp"]["2"]["continuous"], 6)
                self.assertEqual(target["split_matches"], {"1": 6, "2": 0, "0": 0})
                self.assertEqual(
                    data["analysis"]["split_junctions"],
                    [dict(start=2001, end=7000, unaligned=0, count=6, by_hp={"1": 6, "2": 0, "0": 0})],
                )
                self.assertEqual(data["supplementary"], dict(included=True, eligible=6, joined=6))
                row = next(r for r in data["rows"] if r["hp"] == 1)
                self.assertEqual(row["blocks"], [[1900, 2000], [7000, 7100]])
                self.assertEqual(row["splits"], [[2000, 7000]])
                self.assertEqual((row["dels"], row["skips"], row["clips"]), ([], [], []))

    def test_microhomology_is_not_a_boundary_error(self):
        # Four read bases align on both sides. The deleted length is 5,000 bp,
        # although the reference gap between the two records is 4,996 bp.
        records = [
            ("h", 1600, "404M300S", 0, {"HP": 1, "PS": 5}),
            ("h", 7000, "400H304M", 2048, {}),
        ]
        path = self.bam(records)
        for target, matches in (("2001-7000", 1), ("2005-7004", 1), ("2003-7002", 1), ("2006-7005", 0)):
            with self.subTest(target=target):
                data = extract(path, "synS", 1901, 7100, deletion=target, split_reads=True)
                self.assertEqual(data["analysis"]["target"]["split_matches"]["1"], matches)
                self.assertEqual(data["analysis"]["split_junctions"][0]["unaligned"], -4)
        near = extract(path, "synS", 1901, 7100, deletion="2006-7005", tolerance=1, split_reads=True)
        self.assertEqual(near["analysis"]["target"]["split_matches"]["1"], 1)

    def test_every_arrangement_is_one_row_and_one_count(self):
        records = [
            ("inversion", 1600, "400M300S", 0, {"HP": 1, "PS": 5}),
            ("inversion", 7000, "300M400H", 2048 + 16, {}),
            ("duplication", 1800, "400M300S", 0, {"HP": 1, "PS": 5}),
            ("duplication", 1900, "400H300M", 2048, {}),
            ("swapped", 1700, "300S300M", 0, {"HP": 1, "PS": 5}),
            ("swapped", 7000, "300M300H", 2048, {}),
        ]
        data = extract(self.bam(records), "synS", 1601, 7200, split_reads=True)
        self.assertEqual(data["available"], {"1": 3, "2": 0, "0": 0})
        self.assertEqual(len(data["rows"]), 3)
        self.assertEqual(data["supplementary"], dict(included=True, eligible=3, joined=3))
        # Only a deletion leaves a reference gap to draw. The other junctions have a kind.
        self.assertTrue(all(not row["splits"] for row in data["rows"]))
        found = data["analysis"]["rearrangements"]
        self.assertEqual(sorted(row["kind"] for row in found), ["duplication", "duplication", "inversion"])
        self.assertEqual(max(data["coverage"]), 4)

    def test_filters_and_missing_primary(self):
        records = [
            ("low", 1600, "400M300S", 0, {"HP": 1, "PS": 5}),
            ("low", 7000, "400H300M", 2048, {"MQ": 3}),
            ("orphan", 7000, "400H300M", 2048, {"HP": 2, "PS": 5}),
            ("untagged", 7000, "400H300M", 2048, {}),
            ("low", 7100, "10M", 256, {}),
        ]
        data = extract(self.bam(records), "synS", 1901, 7200, split_reads=True)
        self.assertEqual(data["available"], {"1": 1, "2": 1, "0": 1})
        self.assertEqual((data["excluded"]["low_mapq"], data["excluded"]["secondary"]), (1, 1))
        self.assertEqual(data["excluded"]["supplementary"], 0)

    def test_two_junctions_and_bases_stay_on_their_segment(self):
        fasta = self.root / "s.fa"
        fasta.write_text(">synS\n" + "A" * 7049 + "C" + "A" * (LENGTH - 7050) + "\n")
        pysam.faidx(str(fasta))
        records = [
            ("two", 1700, "300M600S", 0, {"HP": 1, "PS": 5}),
            ("two", 4000, "300H300M300H", 2048, {}),
            ("two", 7000, "600H300M", 2048, {}),
        ]
        data = extract(
            self.bam(records),
            "synS",
            1901,
            7100,
            fasta=fasta,
            min_depth=1,
            min_alt=1,
            deletion="2001-7000",
            split_reads=True,
        )
        (row,) = data["rows"]
        self.assertEqual(row["splits"], [[2000, 4000], [4300, 7000]])
        self.assertEqual(row["mm"], [[7049, "A"]])
        self.assertEqual(row["target_class"], "complex")

    def test_figure_draws_and_verifies_links(self):
        job = dict(region="synS:1901-7100", deletion="2001-7000", dpi=150)
        off = run(self.deletion(), self.root / "off", job)
        self.assertTrue(any("supplementary" in w for w in off["warnings"]))
        self.assertIn("6 otherwise eligible supplementary", (self.root / "off/methods.txt").read_text())
        on = run(self.deletion(), self.root / "on", dict(job, split_reads=True))
        self.assertFalse(any("supplementary" in w for w in on["warnings"]))
        self.assertEqual(on["preflight"]["fidelity"]["split_links"], 6)
        self.assertEqual(on["preflight"]["fidelity"]["soft_clips"], 0)
        self.assertIn('id="panel-1-split-links"', (self.root / "on/figure.svg").read_text())
        self.assertIn("6/6", (self.root / "on/methods.txt").read_text())
        self.assertEqual(verify_bundle(self.root / "on")["status"], "matched")

    def test_whatshap_assignment_reaches_the_supplementary_segment(self):
        reference = "".join(random.Random(3).choices("ACGT", k=LENGTH))
        fasta = self.root / "ref.fa"
        fasta.write_text(">synS\n" + reference + "\n")
        pysam.faidx(str(fasta))
        markers = {pos: "A" if reference[pos - 1] != "A" else "C" for pos in (1801, 7201)}
        vcf = self.root / "phased.vcf"
        vcf.write_text(
            f"##fileformat=VCFv4.2\n##contig=<ID=synS,length={LENGTH}>\n"
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ts\n"
            + "".join(
                f"synS\t{pos}\t.\t{reference[pos - 1]}\t{alt}\t60\tPASS\t.\tGT:PS\t1|0:1801\n"
                for pos, alt in markers.items()
            )
        )
        alternate = list(reference)
        for pos, alt in markers.items():
            alternate[pos - 1] = alt
        alternate = "".join(alternate)
        source = self.deletion()
        path = self.root / "untagged.bam"
        with (
            pysam.AlignmentFile(str(source), "rb") as src,
            pysam.AlignmentFile(str(path), "wb", template=src) as dst,
        ):
            for read in src:
                read.set_tag("HP", None)
                read.set_tag("PS", None)
                template = alternate if read.query_name.startswith("d") else reference
                aligned = template[read.reference_start : read.reference_end]
                clips = [n if op == 4 else 0 for op, n in (read.cigartuples[0], read.cigartuples[-1])]
                read.query_sequence = "A" * clips[0] + aligned + "A" * clips[1]
                read.query_qualities = pysam.qualitystring_to_array("I" * len(read.query_sequence))
                dst.write(read)
        pysam.index(str(path))
        job = dict(region="synS:1901-7100", deletion="2001-7000", phase="whatshap", dpi=150)
        inputs = dict(fasta=fasta, vcf=vcf)
        off = run(path, self.root / "wh-off", job, **inputs)
        self.assertEqual(off["available"], {"1": 6, "2": 6, "0": 0})
        self.assertEqual(off["supplementary"], dict(included=False, eligible=6, joined=0))
        self.assertTrue(any("supplementary" in w for w in off["warnings"]))
        on = run(path, self.root / "wh-on", dict(job, split_reads=True), **inputs)
        self.assertEqual(on["available"], {"1": 6, "2": 6, "0": 0})
        self.assertEqual(on["analysis"]["target"]["split_matches"], {"1": 6, "2": 0, "0": 0})
        self.assertEqual(on["max_depth"], 12)

    def test_only_a_shared_breakpoint_raises_an_alarm(self):
        def warned(name, segments, region="synS:1501-4000"):
            records = [(f"p{i}", 1500, "6200M", 0, {}) for i in range(60)]
            records += [(f"q{i}", start, cigar, 2048, {}) for i, (start, cigar) in enumerate(segments)]
            report = run(self.bam(records, name), self.root / name, dict(region=region, dpi=150))
            self.assertEqual(
                report["supplementary"], dict(included=False, eligible=len(segments), joined=0)
            )
            return any("supplementary" in w for w in report["warnings"])

        # Unrelated chimeric segments are common in long reads.
        self.assertFalse(warned("scattered", [(1600 + 90 * i, "300M300H") for i in range(12)]))
        self.assertFalse(warned("two", [(1700, "300M300H")] * 2))
        self.assertTrue(warned("shared", [(1700 + i, "300M300H") for i in range(5)]))
        # Ends without clipped bases or outside the window say nothing about it.
        self.assertFalse(warned("whole", [(1700, "300M")] * 5))
        self.assertFalse(warned("outside", [(3900, "300M300H")] * 5))
        # One breakpoint in the window is enough.
        self.assertTrue(warned("right", [(2000, "300S300M")] * 5, region="synS:1901-2100"))


if __name__ == "__main__":
    unittest.main()
