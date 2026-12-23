"""Entirely synthetic BAMs, including explicit CIGAR boundaries and base counts."""

import json
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.alignments import extract


class AlignmentsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fa = self.root / "ref.fa"
        self.fa.write_text(">synA\n" + "A" * 600 + "\n")
        pysam.faidx(str(self.fa))

    def bam(self, records, name="reads"):
        path = self.root / f"{name}.bam"
        header = {
            "HD": {"VN": "1.6", "SO": "coordinate"},
            "SQ": [{"SN": "synA", "LN": 600}],
            "RG": [
                {"ID": "rg1", "SM": "sampleA"},
                {"ID": "rg2", "SM": "sampleA"},
                {"ID": "rg3", "SM": "sampleB"},
            ],
        }
        with pysam.AlignmentFile(str(path), "wb", header=header) as out:
            for i, record in enumerate(records):
                read = pysam.AlignedSegment(out.header)
                read.query_name = record.get("name", f"synthetic-{i}")
                read.reference_id = 0
                read.reference_start = record.get("pos", 10)
                read.flag = record.get("flag", 0)
                read.mapping_quality = record.get("mapq", 60)
                read.cigarstring = record.get("cigar", "40M")
                n = read.infer_query_length()
                read.query_sequence = record.get("seq", "A" * n)
                if read.query_sequence:
                    read.query_qualities = record.get("qual", [32] * n)
                for tag, value in {"RG": "rg1", **record.get("tags", {})}.items():
                    if value is not None:
                        read.set_tag(tag, value)
                out.write(read)
        pysam.index(str(path))
        return path

    def test_boundaries_indels_clips_skip_reverse_strand(self):
        path = self.bam([dict(cigar="4H7S5M3D4=2X6I3M8N4M8S6H", flag=16, seq="A" * 16 + "TT" + "A" * 21)])
        data = extract(path, "synA", 6, 42, fasta=self.fa, min_clip=7, min_depth=1, min_alt=1)
        (row,) = data["rows"]
        self.assertEqual(row["blocks"], [[10, 15], [18, 22], [22, 24], [24, 27], [35, 39]])
        self.assertEqual(row["dels"], [[15, 18]])
        self.assertEqual(row["skips"], [[27, 35]])
        self.assertEqual(row["clips"], [[5, 10], [39, 42]])
        self.assertEqual(row["ins"], [[24, 6]])
        self.assertEqual(row["mm"], [[22, "T"], [23, "T"]])
        self.assertEqual(
            data["coverage"], [0] * 5 + [1] * 5 + [0] * 3 + [1] * 9 + [0] * 8 + [1] * 4 + [0] * 3
        )
        small = extract(path, "synA", 14, 36, min_ins=7)
        self.assertEqual(small["rows"][0]["blocks"][0], [13, 15])
        self.assertEqual(small["rows"][0]["blocks"][-1], [35, 36])
        self.assertEqual(small["rows"][0]["ins"], [])
        self.assertEqual(small["rows"][0]["mm"], [])
        hidden = extract(
            path,
            "synA",
            1,
            50,
            fasta=self.fa,
            min_clip=1,
            min_ins=1,
            min_depth=1,
            min_alt=1,
            clips=False,
            insertions=False,
            mismatches=False,
        )
        for key in ("clips", "ins", "mm"):
            self.assertEqual(hidden["rows"][0][key], [])

    def test_single_base_in_deletion_or_reference_skip(self):
        path = self.bam([dict(cigar="3M101D2M"), dict(cigar="3M101N2M")])
        data = extract(path, "synA", 14, 14)
        self.assertEqual(data["coverage"], [0])
        self.assertEqual([r["dels"] for r in data["rows"] if r["dels"]], [[[13, 14]]])
        self.assertEqual([r["skips"] for r in data["rows"] if r["skips"]], [[[13, 14]]])
        self.assertEqual(extract(path, "synA", 115, 115)["coverage"], [2])

    def test_depth_precedes_primary_mapq_sampling_caps(self):
        records = [dict(tags={"HP": hp, "PS": 10}) for hp in (1, 2) for _ in range(60)]
        records.extend([{}] * 80)
        records.extend([dict(mapq=19), dict(flag=256), dict(flag=2048), dict(mapq=20)])
        path = self.bam(records)
        result = extract(path, "synA", 11, 50)
        self.assertEqual(result["available"], {"1": 60, "2": 60, "0": 81})
        self.assertEqual(result["shown"], {"1": 45, "2": 45, "0": 10})
        self.assertEqual(result["coverage"], [201] * 40)
        self.assertEqual([r["hp"] for r in result["rows"]], [1] * 45 + [2] * 45 + [0] * 10)
        self.assertEqual(result["excluded"]["low_mapq"], 1)
        self.assertEqual(result["excluded"]["secondary"], 1)
        self.assertEqual(result["excluded"]["supplementary"], 1)
        self.assertEqual(extract(path, "synA", 11, 50, per_hp=2)["shown"], {"1": 2, "2": 2, "0": 10})
        self.assertEqual(extract(path, "synA", 11, 50, unphased=0)["shown"]["0"], 0)
        public = json.dumps(result)
        for identifier in ("synthetic-", "sampleA", "rg1", str(self.root)):
            self.assertNotIn(identifier, public)

    def test_sampling_independent_of_cigar_and_order(self):
        def records(tail):
            return [dict(name=f"synthetic-{i}", cigar=f"3M{i}I{tail}") for i in range(1, 102)]

        def select(path, seed=12, **kwargs):
            result = extract(path, "synA", 11, 50, per_hp=4, min_ins=1, seed=seed, **kwargs)
            return [r["ins"][0][1] for r in result["rows"]]

        plain = self.bam(records("37M"))
        altered = self.bam(reversed(records("2M20D3M")), "altered")
        chosen = select(plain)
        self.assertEqual(len(chosen), 8)
        self.assertEqual(chosen, select(altered))
        self.assertEqual(chosen[:3], select(plain, unphased=3))
        self.assertNotEqual(chosen, select(plain, seed=13))

    def test_mismatch_thresholds_on_all_callable_bases(self):
        path = self.bam(
            [dict(cigar="1M", seq=b) for b in "ATTGN"]
            + [
                dict(cigar="1M", seq="C", qual=[9]),
                dict(cigar="1M", seq=None),
                dict(cigar="1M", seq="C", qual=None),
                dict(cigar="1M", seq="C", mapq=1),
            ]
        )
        options = dict(fasta=self.fa, min_depth=4, min_alt=3, min_fraction=0.75, min_baseq=10)
        data = extract(path, "synA", 11, 11, **options)
        self.assertEqual(data["coverage"], [8])
        self.assertEqual(
            data["sites"], [{"pos0": 10, "ref": "A", "counts": {"A": 1, "T": 2, "G": 1, "C": 0}}]
        )
        self.assertEqual(sum(len(r["mm"]) for r in data["rows"]), 3)
        self.assertEqual(data["sites"], extract(path, "synA", 11, 11, unphased=1, **options)["sites"])
        for key, threshold in (("min_depth", 5), ("min_alt", 4), ("min_fraction", 0.751)):
            filtered = extract(path, "synA", 11, 11, **{**options, key: threshold})
            self.assertEqual(filtered["sites"], [])
            self.assertFalse(any(r["mm"] for r in filtered["rows"]))

    def test_anonymous_alignments_are_sampled_with_an_explicit_warning(self):
        path = self.bam([dict(name="*", cigar=f"3M{i}I37M", mapq=255) for i in range(1, 21)])
        data = extract(path, "synA", 11, 50, per_hp=3, min_ins=1, fasta=self.fa)
        self.assertEqual(len(data["rows"]), 6)
        self.assertNotEqual([r["ins"][0][1] for r in data["rows"]], list(range(1, 7)))
        self.assertTrue(any("Unnamed reads" in msg for msg in data["warnings"]))
        self.assertTrue(any("255" in msg for msg in data["warnings"]))

    def test_phase_and_sample_checks(self):
        path = self.bam(
            [
                dict(tags={"HP": 1, "PS": 10}),
                dict(tags={"HP": 1, "PS": 11, "RG": "rg2"}),
                dict(tags={"HP": 2}),
                dict(tags={"HP": 3}),
                dict(tags={"RG": None}),
            ]
        )
        data = extract(path, "synA", 11, 11, fasta=self.fa)
        self.assertTrue(data["multiple_ps"])
        self.assertEqual(data["missing_ps"], 1)
        self.assertEqual(data["read_groups"], 2)
        self.assertEqual(data["unknown_sample"], 1)
        self.assertEqual(data["shown"], {"1": 2, "2": 1, "0": 2})
        with self.assertRaisesRegex(ValueError, "samples"):
            extract(self.bam([{}, dict(tags={"RG": "rg3"})]), "synA", 11, 11)

    def test_invalid_or_empty_input(self):
        path = self.bam([{}])
        for contig, start, end in [
            ("NA", 11, 20),
            ("synA", 0, 20),
            ("synA", 11, 10),
            ("synA", 11, 601),
            ("synA", 51, 60),
        ]:
            with self.subTest(contig=contig, start=start, end=end), self.assertRaises(ValueError):
                extract(path, contig, start, end)
        for options in (dict(per_hp=0), dict(unphased=0), dict(mapq=-1), dict(min_fraction=1.1)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                extract(path, "synA", 11, 20, **options)
        index = Path(str(self.fa) + ".fai")
        index.unlink()
        with self.assertRaisesRegex(ValueError, "FASTA"):
            extract(path, "synA", 11, 20, fasta=self.fa)
        self.assertFalse(index.exists())
        self.fa.write_text(">synA\n" + "A" * 599 + "\n")
        pysam.faidx(str(self.fa))
        with self.assertRaisesRegex(ValueError, "Contig lengths"):
            extract(path, "synA", 11, 20, fasta=self.fa)
