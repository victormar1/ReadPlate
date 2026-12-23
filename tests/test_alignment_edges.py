"""Pathological but reproducible synthetic records at CIGAR and phase boundaries."""

import json
import tempfile
import unittest
from collections import Counter
from itertools import product
from pathlib import Path

import pysam

from readplate.alignments import extract
from readplate.inspection import InspectionRows
from readplate.settings import region_parts


class AlignmentEdgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def bam(self, cigars, *, phases=None, groups=None):
        path = self.folder / "edge.bam"
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 500}]}
        if groups:
            header["RG"] = groups
        with pysam.AlignmentFile(path, "wb", header=header) as out:
            for i, cigar in enumerate(cigars):
                read = pysam.AlignedSegment(out.header)
                read.query_name = f"synthetic-{i}"
                read.reference_id = 0
                read.reference_start = 10
                read.cigarstring = cigar
                length = read.infer_query_length()
                read.query_sequence = ("ACGT" * ((length + 3) // 4))[:length]
                read.mapping_quality = 60
                read.set_tag("HP", 1)
                read.set_tag("PS", phases[i] if phases else 123)
                if groups:
                    read.set_tag("RG", groups[0]["ID"])
                out.write(read)
        pysam.index(str(path))
        return path

    def test_index_overlap_is_not_continuous_reference_support(self):
        for cigar in ("10S", "30I", "2H3S7H"):
            with self.subTest(cigar=cigar), self.assertRaisesRegex(ValueError, "no reference bases"):
                extract(self.bam([cigar]), "syn", 11, 11, deletion="11-11", probes="11")
        # A real D or N may occupy the entire window and is still observable.
        pile = extract(self.bam(["1M5D1M", "1M5N1M"]), "syn", 12, 16, deletion="12-16", probes="12")
        self.assertEqual(pile["coverage"], [0] * 5)
        counts = pile["analysis"]["target"]["total"]
        self.assertEqual((counts["eligible"], counts["exact"], counts["skip"]), (2, 1, 1))

    def test_hidden_short_or_misplaced_clips_do_not_bypass_validation(self):
        # The I adjacent to S masks its internal position if only the reference
        # cursor is checked. No mark needs to be drawn to detect the error.
        for cigar in ("2M1S4M", "3I2S5M", "5M2S3I", "4M3H5M", "10M0D5M"):
            with self.subTest(cigar=cigar), self.assertRaisesRegex(ValueError, "CIGAR"):
                extract(self.bam([cigar]), "syn", 11, 20, min_clip=30, clips=False)
        pile = extract(self.bam(["2H3S4M5S2H"]), "syn", 8, 19, min_clip=3)
        self.assertEqual(pile["rows"][0]["clips"], [[7, 10], [14, 19]])

    def test_anchor_checks_operation_adjacency_outside_display_window(self):
        path = self.bam(
            [
                "5M2I3D5M",
                "5M3D2I5M",
                "5M1P3D5M",
                "5M3D1P5M",
                "3M1=1X3D1X1=3M",
                "2M1I3M3D3M2I2M",
            ]
        )
        for start, end in ((11, 23), (16, 18)):
            with self.subTest(window=(start, end)):
                plain = extract(path, "syn", start, end, deletion="16-18")
                strict = extract(path, "syn", start, end, deletion="16-18", anchor=3)
                plain_counts = plain["analysis"]["target"]["total"]
                self.assertEqual((plain_counts["exact"], plain_counts["complex"]), (4, 2))
                counts = strict["analysis"]["target"]["total"]
                self.assertEqual((counts["eligible"], counts["exact"], counts["unanchored"]), (6, 2, 4))
                self.assertEqual(plain["coverage"], strict["coverage"])
                self.assertEqual([r["index"] for r in plain["rows"]], [r["index"] for r in strict["rows"]])

    def test_anchor_rejects_an_insertion_at_either_continuous_boundary(self):
        path = self.bam(["5M1I8M", "8M1I5M", "6M1I7M", "13M"])
        target = extract(path, "syn", 16, 18, deletion="16-18", anchor=2)["analysis"]["target"]
        counts = target["total"]
        self.assertEqual((counts["unanchored"], counts["complex"], counts["continuous"]), (2, 1, 1))

    def test_depth_and_probes_match_pysam_pairs_across_sampling_and_cropping(self):
        cigars = [
            f"2H3S{left}M{insertion}I2={gap}{op}3X{right}M4S1H"
            for left, insertion, gap, op, right in product((1, 5, 10), (1, 6), (1, 15), ("D", "N"), (1, 8))
        ]
        path = self.bam(cigars)
        depth = Counter()
        calls = []
        with pysam.AlignmentFile(path, "rb") as bam:
            for read in bam:
                # Expand these small synthetic records with an independent CIGAR API.
                bases = {}
                for query, reference, opcode in read.get_aligned_pairs(with_cigar=True):
                    if reference is None:
                        continue
                    if query is None:
                        bases[reference + 1] = {2: "D", 3: "N"}[opcode]
                    else:
                        bases[reference + 1] = read.query_sequence[query]
                        depth[reference + 1] += 1
                calls.append(bases)
        for start, end in ((1, 60), (14, 29)):
            positions = list(range(start, end + 1, max(1, (end - start + 16) // 16)))
            for cap, seed in ((2, 0), (2, 9), (500, 0)):
                pile = extract(
                    path,
                    "syn",
                    start,
                    end,
                    per_hp=cap,
                    seed=seed,
                    clips=False,
                    insertions=False,
                    probes=",".join(map(str, positions)),
                )
                self.assertEqual(pile["coverage"], [depth[p] for p in range(start, end + 1)])
                for probe in pile["analysis"]["probes"]:
                    counts = Counter(c.get(probe["pos"], "outside") for c in calls)
                    self.assertEqual(Counter(probe["total"]), counts)
                    self.assertEqual(Counter(probe["by_hp"]["1"]), counts)

    def test_phase_ids_retain_type_and_private_strings_stay_local(self):
        path = self.bam(["10M"] * 6, phases=[21, "21", 21, "synthetic-secret", None, 1.5])
        inspection = InspectionRows()
        result = extract(path, "syn", 11, 20, inspection=inspection)
        rows = inspection.finish(result)
        self.assertEqual([r["ps"] for r in rows], ["P1", "P1", "P2", "P3", "?", "?"])
        self.assertEqual([r["ps_tag"] for r in rows], [21, 21, None, None, None, None])
        self.assertEqual(result["missing_ps"], 2)
        self.assertTrue(result["multiple_ps"])
        self.assertNotIn("synthetic-secret", json.dumps([result, rows]))

    def test_conflicting_read_group_cannot_hide_a_second_sample(self):
        groups = [{"ID": "same", "SM": "one"}, {"ID": "same", "SM": "two"}]
        with self.assertRaisesRegex(ValueError, "Multiple samples"):
            extract(self.bam(["10M"], groups=groups), "syn", 11, 20)

    def test_api_limits_and_boolean_flags_fail_before_opening_a_bam(self):
        absent = self.folder / "unused.bam"
        with self.assertRaisesRegex(ValueError, "too wide"):
            extract(absent, "syn", 1, 100001)
        for options in (
            dict(per_hp=501),
            dict(unphased=1001),
            dict(exclude_duplicates="false"),
            dict(clips=1),
            dict(probes=[]),
            dict(deletion=0),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                extract(absent, "syn", 1, 100, **options)
        for value in (None, {}, 123, ["syn:1-100"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                region_parts(value)
