"""Inversions, duplications, insertions and linked windows, from hand-built reads to verified figures."""

import csv
import json
import unittest

import pysam

from readplate.audit import verify_bundle
from readplate.brief import summary
from readplate.engine import run
from readplate.render import event_label
from readplate.settings import Settings
from readplate.splits import junctions
from tests.structural_data import (
    HP1,
    HP2,
    RearrangementTest,
    duplication,
    insertion,
    inversion,
    records,
    translocation,
)


class JunctionTest(RearrangementTest):
    """The kind and the boundaries must not depend on the sequenced strand."""

    def observed(self, pieces, **options):
        found = []
        for reverse in (False, True):
            path = self.bam(records("m", pieces, reverse=reverse, **options), name=f"j{reverse}")
            with pysam.AlignmentFile(str(path)) as source:
                found.append(
                    sorted(
                        (j.kind, j.first[1:], j.second[1:], j.unaligned) for j in junctions(list(source))
                    )
                )
        self.assertEqual(found[0], found[1])
        return found[0]

    def test_kinds_and_sides(self):
        self.assertEqual(
            self.observed([("synA", 9000, 10000, "+"), ("synA", 12000, 13000, "+")]),
            [("DEL", (10000, "L"), (12000, "R"), 0)],
        )
        self.assertEqual(
            self.observed([("synA", 9000, 12000, "+"), ("synA", 10000, 13000, "+")]),
            [("DUP", (10000, "R"), (12000, "L"), 0)],
        )
        self.assertEqual(
            self.observed(
                [("synA", 9000, 10000, "+"), ("synA", 10000, 12000, "-"), ("synA", 12000, 13000, "+")]
            ),
            [("INV", (10000, "L"), (12000, "L"), 0), ("INV", (10000, "R"), (12000, "R"), 0)],
        )
        self.assertEqual(
            self.observed([("synA", 9000, 10000, "+"), 400, ("synA", 10000, 11000, "+")]),
            [("INS", (10000, "L"), (10000, "R"), 400)],
        )
        self.assertEqual(
            self.observed([("synA", 9000, 10000, "+"), ("synB", 5000, 6000, "+")]),
            [("BND", (10000, "L"), (5000, "R"), 0)],
        )
        self.assertEqual(
            self.observed([("synA", 9000, 10000, "+"), ("synB", 5000, 6000, "-")]),
            [("BND", (10000, "L"), (6000, "L"), 0)],
        )

    def test_a_few_unaligned_bases_do_not_turn_a_deletion_into_an_insertion(self):
        self.assertEqual(
            self.observed([("synA", 9000, 10000, "+"), 30, ("synA", 12000, 13000, "+")])[0][0], "DEL"
        )

    def test_adjacent_segments_are_not_an_event(self):
        self.assertEqual(self.observed([("synA", 9000, 10000, "+"), ("synA", 10000, 11000, "+")]), [])


class InversionTest(RearrangementTest):
    def test_one_read_is_one_row_and_one_count(self):
        target, data = self.target(self.bam(*inversion()), inversion="11001-13000")
        self.assertEqual(data["available"], {"1": 10, "2": 5, "0": 0})
        self.assertEqual(len(data["rows"]), 15)
        self.assertEqual((target["kind"], target["start"], target["end"]), ("inversion", 11001, 13000))
        hp1, hp2 = target["by_hp"]["1"], target["by_hp"]["2"]
        self.assertEqual((hp1["eligible"], hp1["exact"], hp1["near"], hp1["other"]), (10, 9, 0, 1))
        self.assertEqual((hp2["eligible"], hp2["continuous"], hp2["partial"]), (4, 3, 1))
        self.assertEqual(target["outside"], 1)
        near, _ = self.target(self.bam(*inversion()), inversion="11001-13000", tolerance=3)
        self.assertEqual((near["by_hp"]["1"]["exact"], near["by_hp"]["1"]["near"]), (9, 1))

    def test_depth_counts_every_segment_once(self):
        _, data = self.target(self.bam(*inversion()), inversion="11001-13000")
        depth = data["coverage_hp"]["1"]
        # whole 4, left 3 and shifted 1 before the boundary.
        self.assertEqual(depth[10999 - 9000], 8)
        # Inverted segments of whole (4) and right (2) just after it. The shifted read ends at 11,003.
        self.assertEqual(depth[11010 - 9000], 6)
        self.assertEqual(depth[12500 - 9000], 4 + 3 + 1)
        self.assertEqual(depth[13010 - 9000], 6)

    def test_the_inverted_segment_is_the_one_between_the_boundaries(self):
        _, data = self.target(self.bam(*inversion()), inversion="11001-13000", all_reads=True)
        rows = {(r["start"], r["end"]): r for r in data["rows"]}
        whole = rows[9501, 14000]
        self.assertEqual(
            [(layer["blocks"], layer["inverted"], layer["joins"]) for layer in whole["layers"]],
            [
                ([[9500, 11000]], False, [[11000, "L"]]),
                ([[11000, 13000]], True, [[11000, "R"], [13000, "L"]]),
                ([[13000, 14000]], False, [[13000, "R"]]),
            ],
        )
        self.assertEqual({layer["lanes"] for layer in whole["layers"]}, {1})
        self.assertEqual(whole["clips"], [])
        # The primary record of this read lies inside the inversion or outside of it. Same drawing.
        right = rows[11001, 15000]
        self.assertEqual([layer["inverted"] for layer in right["layers"]], [True, False])
        self.assertEqual(right["layers"][0]["splits"], [[11900, 13000]])
        self.assertEqual(right["full_splits"], [])

    def test_shared_bases_at_the_junction_are_not_a_boundary_error(self):
        # Six bases of the read align on both sides of each junction.
        path = self.bam(
            [
                dict(name="h", contig="synA", start=10000, cigar="1006M994S", flag=0, mapq=60, tags=HP1),
                dict(name="h", contig="synA", start=12000, cigar="1000M1000H", flag=2064, mapq=60, tags={}),
            ]
        )
        # The junction can lie anywhere from 11000/13000 to 11006/12994.
        for text, exact in (("11001-13000", 1), ("11004-12997", 1), ("11007-12994", 1), ("11007-13000", 0)):
            with self.subTest(text=text):
                target, _ = self.target(path, inversion=text)
                self.assertEqual(target["by_hp"]["1"]["exact"], exact)

    def test_a_filtered_segment_leaves_an_undetermined_read(self):
        read = records(
            "low", [("synA", 9000, 11000, "+"), ("synA", 12200, 13000, "-")], tags=HP1, mapq=[60, 3]
        )
        target, data = self.target(self.bam(read), inversion="11001-13000")
        self.assertEqual(data["excluded"]["low_mapq"], 1)
        self.assertEqual((target["by_hp"]["1"]["eligible"], target["by_hp"]["1"]["partial"]), (1, 1))


class DuplicationTest(RearrangementTest):
    def test_only_a_spanning_read_shows_that_there_is_no_duplication(self):
        target, data = self.target(self.bam(*duplication()), duplication="11001-13000")
        self.assertEqual(data["available"], {"1": 7, "2": 2, "0": 0})
        self.assertEqual(target["by_hp"]["1"]["exact"], 7)
        hp2 = target["by_hp"]["2"]
        self.assertEqual((hp2["eligible"], hp2["continuous"], hp2["partial"]), (2, 1, 1))

    def test_the_two_copies_use_separate_lanes(self):
        _, data = self.target(self.bam(*duplication()), duplication="11001-13000", all_reads=True)
        rows = {(r["start"], r["end"]): r for r in data["rows"]}
        whole = rows[9501, 14500]
        self.assertEqual(
            [(layer["blocks"], layer["lane"], layer["lanes"]) for layer in whole["layers"]],
            [([[9500, 13000]], 0, 2), ([[11000, 14500]], 1, 2)],
        )
        crossing = rows[11001, 13000]
        self.assertEqual([layer["lanes"] for layer in crossing["layers"]], [1, 1])
        self.assertEqual(crossing["layers"][0]["splits"], [[11700, 11800]])
        self.assertEqual(data["coverage_hp"]["1"][12000 - 9000], 5 * 2 + 2)

    def test_an_insertion_of_similar_size_is_not_a_missing_duplication(self):
        read = [
            dict(name="i", contig="synA", start=9200, cigar="1800M1990I4000M", flag=0, mapq=60, tags=HP1)
        ]
        target, _ = self.target(self.bam(read), duplication="11001-13000")
        self.assertEqual((target["by_hp"]["1"]["continuous"], target["by_hp"]["1"]["complex"]), (0, 1))


class InsertionTest(RearrangementTest):
    def test_position_and_length(self):
        path = self.bam(*insertion())
        target, data = self.target(path, insertion="11000:320")
        hp1, hp2 = target["by_hp"]["1"], target["by_hp"]["2"]
        self.assertEqual(data["available"], {"1": 7, "2": 2, "0": 0})
        self.assertEqual((target["kind"], target["start"], target["length"]), ("insertion", 11000, 320))
        self.assertEqual((hp1["exact"], hp1["near"], hp1["other"]), (5, 0, 2))
        self.assertEqual((hp2["continuous"], hp2["partial"]), (1, 1))
        near, _ = self.target(path, insertion="11000:320", tolerance=5)
        self.assertEqual((near["by_hp"]["1"]["exact"], near["by_hp"]["1"]["near"]), (5, 1))

    def test_the_display_threshold_does_not_change_the_counts(self):
        target, data = self.target(self.bam(*insertion()), insertion="11000:320", min_ins=1000)
        self.assertEqual(target["by_hp"]["1"]["exact"], 5)
        self.assertTrue(all(not row["ins"] for row in data["rows"]))


class LinkedWindowTest(RearrangementTest):
    region = ("synA", 10001, 12000)
    partner = "synB:29001-31000"

    def test_reads_are_joined_across_contigs(self):
        target, data = self.target(
            self.bam(*translocation()),
            self.region,
            partner=self.partner,
            translocation="11000,30000",
        )
        # The primary records of ab lie on synA and those of ba on synB.
        self.assertEqual(data["available"], {"1": 5, "2": 5, "0": 0})
        self.assertEqual(target["kind"], "translocation")
        self.assertEqual(target["partner"], {"contig": "synB", "start": 30000})
        self.assertEqual((target["total"]["exact"], target["total"]["continuous"]), (7, 3))
        self.assertEqual(data["coverage"][10500 - 10000], 6)
        self.assertEqual(data["coverage"][11500 - 10000], 5)
        self.assertEqual(data["partner"]["coverage"][29500 - 29000], 4)
        self.assertEqual(data["partner"]["coverage"][30500 - 29000], 5)

    def test_haplotypes_of_two_contigs_are_never_pooled(self):
        # Both contigs use the same PS value and the same HP labels.
        _, data = self.target(
            self.bam(*translocation()),
            self.region,
            partner=self.partner,
            translocation="11000,30000",
        )
        blocks = {p["ps"]: p["available"] for p in data["analysis"]["phase_sets"]}
        self.assertEqual(len(blocks), 2)
        self.assertEqual(
            sorted((b["1"], b["2"]) for b in blocks.values()),
            [(1, 3), (4, 2)],
        )
        self.assertTrue(data["multiple_ps"])

    def test_a_deletion_longer_than_a_window(self):
        molecules = [
            *(
                records(f"d{i}", [("synA", 9500, 11000, "+"), ("synA", 41000, 42000, "+")], tags=HP1)
                for i in range(3)
            ),
            records("left", [("synA", 9500, 12500, "+")], tags=HP2),
            records("right", [("synA", 40000, 43000, "+")], tags=HP2),
        ]
        target, data = self.target(
            self.bam(*molecules), self.region, partner="synA:40001-42000", deletion="11001-41000"
        )
        self.assertEqual(data["available"], {"1": 3, "2": 2, "0": 0})
        self.assertEqual((target["by_hp"]["1"]["exact"], target["by_hp"]["2"]["continuous"]), (3, 2))
        self.assertFalse(data["multiple_ps"])

    def test_a_read_that_overlaps_both_windows_counts_once(self):
        _, data = self.target(
            self.bam(records("long", [("synA", 9000, 20000, "+")], tags=HP1)),
            self.region,
            partner="synA:15001-16000",
        )
        self.assertEqual(data["available"], {"1": 1, "2": 0, "0": 0})
        self.assertEqual((set(data["coverage"]), set(data["partner"]["coverage"])), ({1}, {1}))


class FigureTest(RearrangementTest):
    def test_every_kind_is_drawn_and_verified(self):
        cases = {
            "inversion": (inversion(), dict(inversion="11001-13000")),
            "duplication": (duplication(), dict(duplication="11001-13000")),
            "insertion": (insertion(), dict(insertion="11000:320")),
        }
        for name, (molecules, options) in cases.items():
            with self.subTest(name=name):
                out = self.root / name
                report = run(
                    self.bam(*molecules, name=f"{name}-reads"),
                    out,
                    dict(region="synA:9001-16000", split_reads=True, dpi=150, **options),
                )
                self.assertEqual(report["preflight"]["fidelity"]["status"], "verified")
                self.assertEqual(verify_bundle(out)["status"], "matched")
                self.assertIn(name, (out / "methods.txt").read_text())

    def test_linked_windows_are_drawn_and_verified(self):
        out = self.root / "linked"
        report = run(
            self.bam(*translocation()),
            out,
            dict(
                region="synA:10001-12000",
                partner="synB:29001-31000",
                translocation="11000,30000",
                split_reads=True,
                dpi=150,
            ),
        )
        # The event is on HP1 of synA and on HP2 of synB. Each block keeps its own counts.
        blocks = summary(report, Settings(translocation="11000,30000"))
        counts = {
            block["contig"]: [(block[hp]["matching"], block[hp]["overlapping"]) for hp in ("HP1", "HP2")]
            for block in blocks["target"]["phase_sets"]
        }
        self.assertEqual(counts, {"synA": [(4, 4), (0, 2)], "synB": [(0, 1), (3, 3)]})
        self.assertIn("4 of 4 HP1 and 0 of 2 HP2 reads in phase set P1 (synA)", blocks["caption"])
        first, second = report["preflight"], report["preflight"]["partner"]
        self.assertEqual((first["fidelity"]["status"], second["fidelity"]["status"]), ("verified",) * 2)
        self.assertEqual((first["fidelity"]["rows"], second["fidelity"]["rows"]), (10, 10))
        self.assertEqual(second["region"], "synB:29001-31000")
        self.assertLess(first["x1"], second["x0"])
        self.assertEqual(verify_bundle(out)["status"], "matched")
        with (out / "depth.tsv").open() as table:
            rows = list(csv.DictReader(table, delimiter="\t"))
        self.assertEqual([r["contig"] for r in rows].count("synB"), 2000)
        self.assertEqual(next(r["depth"] for r in rows if r["position_1based"] == "30500"), "5")

    def test_both_windows_separate_the_same_blocks(self):
        """Two blocks can follow each other with the same HP label."""
        pieces = [("synA", 9500, 11000, "+"), ("synB", 30000, 31500, "+")]
        molecules = [records(f"p{primary}", pieces, primary=primary, tags=HP1) for primary in (0, 1)]
        out = self.root / "blocks"
        settings = dict(region="synA:10001-12000", partner="synB:29001-31000", dpi=150)
        run(self.bam(*molecules), out, settings)
        svg = (out / "figure.svg").read_text(encoding="utf-8")
        self.assertEqual(svg.count("group-divider-1"), 2)
        # Narrow windows keep round labels.
        self.assertEqual([text in svg for text in ("10 500", "11 500", "29 500", "30 500")], [True] * 4)

    def test_the_name_of_an_event_stays_inside_its_window(self):
        names = ["Inversion · 4,000 bp", "Inversion"]
        # Window of 200 pt and 200 bases. The full name is about 100 pt wide.
        for a, b in ((0, 200), (0, 20), (180, 200), (95, 105), (60, 140), (30, 199)):
            with self.subTest(a=a, b=b):
                name, x, align, width = event_label(names, 10, a, b, 0, 200, 1)
                left = x - width * {"left": 0, "center": 0.5, "right": 1}[align]
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(left + width, 200)
                self.assertTrue(left >= b or left + width <= a or (left >= a and left + width <= b))
        self.assertEqual(event_label(names, 10, 0, 200, 0, 200, 1)[0], names[0])
        self.assertIsNone(event_label(names, 10, 10, 20, 0, 30, 1))
        # Over the event, the line shows on both sides of the name.
        width = event_label(names, 10, 0, 200, 0, 200, 1)[3]
        for spare, align in ((15, "left"), (40, "center")):
            self.assertEqual(event_label(names, 10, 0, width + spare, 0, 400, 1)[2], align)

    def test_a_changed_partner_window_fails_the_verification(self):
        out = self.root / "changed"
        run(
            self.bam(*translocation()),
            out,
            dict(region="synA:10001-12000", partner="synB:29001-31000", split_reads=True, dpi=150),
        )
        report = json.loads((out / "report.json").read_text())
        report["preflight"]["partner"]["fidelity"]["rows"] = 9
        (out / "report.json").write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            verify_bundle(out)


if __name__ == "__main__":
    unittest.main()
