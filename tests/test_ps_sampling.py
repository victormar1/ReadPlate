"""Opposing within-block display shifts must survive equal aggregate HP counts."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pysam

from readplate.alignments import extract
from readplate.engine import RUNTIME


class PhaseSamplingTest(unittest.TestCase):
    def setUp(self):
        RUNTIME.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=RUNTIME)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "example.bam"

    def make_bam(self, *, ps=(100, 200), hp=(1, 1), cigar="5M3D10M", rest="18M"):
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 100}]}
        with pysam.AlignmentFile(self.path, "wb", header=header) as out:
            for i in range(40):
                read = pysam.AlignedSegment(out.header)
                read.query_name = f"r{i}"
                read.reference_id = 0
                read.reference_start = 10
                read.mapping_quality = 60
                read.cigarstring = cigar if i % 20 < 10 else rest
                read.query_sequence = "A" * read.infer_query_length()
                read.set_tag("HP", hp[i // 20])
                read.set_tag("PS", ps[i // 20])
                out.write(read)
        pysam.index(str(self.path))

    def run_audit(self, *, per_hp=4, deletion="16-18", seed=7):
        return extract(
            self.path, "syn", 1, 50, per_hp=per_hp, seed=seed, deletion=deletion, insertions=False
        )["analysis"]

    def test_equal_totals_do_not_hide_opposite_phase_shifts(self):
        self.make_bam()
        analysis = self.run_audit()
        target = analysis["target"]
        self.assertEqual((target["by_hp"]["1"]["exact"], target["shown_by_hp"]["1"]["exact"]), (20, 2))
        flags = analysis["sampling"]
        self.assertTrue(flags["sensitive"])
        self.assertEqual(flags["flag_count"], 2)
        self.assertEqual(flags["flag_count_by_hp"], {"1": 2, "2": 0, "0": 0})
        self.assertEqual([f["kind"] for f in flags["flags"]], ["target", "target"])
        events = {f["ps"]: f for f in flags["flags"]}
        for alias, observed in (("P1", 2), ("P2", 0)):
            f = events[alias]
            self.assertEqual(
                (f["hp"], f["full"], f["eligible"], f["selected"], f["shown"]), (1, 10, 20, observed, 2)
            )
            self.assertEqual(target["shown_by_ps"][alias]["1"]["exact"], observed)
            self.assertEqual(target["shown_by_ps"][alias]["1"]["continuous"], 2 - observed)
        self.assertEqual((events["P1"]["reason"], events["P1"]["delta_pp"]), ("shift", 50))
        self.assertEqual((events["P2"]["reason"], events["P2"]["delta_pp"]), ("omitted", -50))

    def test_uneven_display_still_uses_each_block_as_denominator(self):
        self.make_bam()
        flags = self.run_audit(seed=81)["sampling"]["flags"]
        self.assertEqual(
            {f["ps"]: (f["selected"], f["shown"], f["delta_pp"]) for f in flags},
            {"P1": (1, 1, 50), "P2": (1, 3, -16.67)},
        )

    def test_missing_ps_and_hidden_insertion_marks(self):
        self.make_bam(ps=("private_name", None), cigar="5M8I13M")
        analysis = self.run_audit(deletion="")
        self.assertNotIn("private_name", json.dumps(analysis))
        flags = analysis["sampling"]["flags"]
        self.assertEqual({f["ps"] for f in flags}, {"P1", "?"})
        self.assertTrue(all(f["kind"] == "I" and f["after"] == 15 and f["length"] == 8 for f in flags))

    def test_overlap_denominator_and_window_denominator_remain_distinct(self):
        self.make_bam(rest="4M")
        analysis = self.run_audit()
        flags = analysis["sampling"]["flags"]
        self.assertEqual(
            {(f["kind"], f["ps"]) for f in flags}, {("target", "P2"), ("D", "P1"), ("D", "P2")}
        )
        named = next(f for f in flags if f["kind"] == "target")
        self.assertEqual((named["eligible"], named["shown"], named["delta_pp"]), (10, 0, None))
        sample = analysis["target"]["shown_by_ps"]["P2"]["1"]
        self.assertEqual(sample["eligible"], 0)

    def test_inventory_and_flag_limits_do_not_silence_named_omissions(self):
        self.make_bam()
        with patch("readplate.inspection.MAX_SIGNATURES", 1), patch("readplate.inspection.MAX_FLAGS", 1):
            audit = self.run_audit()["sampling"]
        self.assertTrue(audit["incomplete"] and audit["truncated"])
        self.assertEqual(audit["flag_count"], 2)
        self.assertEqual(len(audit["flags"]), 1)
        self.assertEqual((audit["flags"][0]["kind"], audit["flags"][0]["ps"]), ("target", "P2"))

    def test_single_phase_and_unphased_do_not_create_extra_scope(self):
        for ps, hp in (((100, 100), (1, 1)), ((100, None), (1, 0)), ((None, None), (1, 1))):
            with self.subTest(ps=ps, hp=hp):
                self.make_bam(ps=ps, hp=hp)
                analysis = self.run_audit()
                self.assertNotIn("shown_by_ps", analysis["target"])
                self.assertTrue(all("ps" not in f for f in analysis["sampling"]["flags"]))

    def test_phase_with_no_displayed_row_is_counted_even_if_aggregate_also_flags(self):
        self.make_bam()
        analysis = self.run_audit(per_hp=1)
        flags = analysis["sampling"]["flags"]
        self.assertTrue(any("ps" not in flag for flag in flags))
        omitted = next(f for f in flags if f.get("ps") and f["shown"] == 0)
        self.assertEqual(omitted["reason"], "omitted")
        self.assertIsNone(omitted["delta_pp"])
        full = self.run_audit(per_hp=40)
        self.assertEqual(full["target"]["by_ps"], full["target"]["shown_by_ps"])
        self.assertFalse(full["sampling"]["sensitive"])
