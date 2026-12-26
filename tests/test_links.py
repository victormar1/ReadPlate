"""The preview of a window lists structural events with a command that draws each of them."""

import json
import random
import shlex
import unittest
from unittest.mock import patch

from readplate.brief import _stops, survey
from readplate.engine import Session
from readplate.links import observed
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
from tests.test_assistants import printed, reply


class DeepWindowTest(RearrangementTest):
    def test_only_repeat_for_eligible_supplementary_records(self):
        pieces = [("synA", 9500, 11000, "+"), ("synB", 30000, 31000, "+")]
        far = [records(f"far{i}", pieces, tags=HP1) for i in range(3)]
        local = [("synA", 9300, 10000, "+"), ("synA", 10500, 10900, "+")]
        for quality, expected in ((10, 1), (60, 2)):
            other = [records(f"local{i}", local, mapq=[60, quality]) for i in range(2)]
            path = self.bam(*far, *other, name=f"mapq{quality}")
            with (
                Session() as session,
                patch.object(session, "prepare", wraps=session.prepare) as prepare,
                patch("readplate.brief.observed", wraps=observed) as links,
            ):
                report = survey(session, path, {"region": "synA:9001-12000"})
            self.assertEqual((prepare.call_count, links.call_count), (expected, expected))
            # SA still points outside the surveyed window, even on the single pass.
            event = report["events"][0]
            self.assertEqual((event["kind"], event["by_group"]["HP1"]), ("translocation", 3))
            self.assertIn("--split-reads", event["options"])
            self.assertEqual(len(report["deletions"]), expected - 1)

    def test_clip_warning_matches_independent_neighbour_counts(self):
        rng = random.Random(503)
        for positions in (
            [100, 110, 120],
            [140, 140, 140, 100, 100, 100],
            *([rng.randrange(100, 160) for _ in range(40)] for _ in range(40)),
        ):
            rows = [dict(after=p, count=1, side="right") for p in positions]
            shared = max(sum(p <= q <= p + 10 for q in positions) for p in positions)
            center = max(
                positions, key=lambda p: (sum(abs(p - q) <= 10 for q in positions), positions.count(p))
            )
            warnings = _stops(rows, len(positions))
            if shared < 3:
                self.assertEqual(warnings, [])
            else:
                self.assertIn(f"{shared} alignments stop near position {center} ", warnings[0])
                self.assertEqual(_stops(rows, len(positions), [center + 10]), [])


class PreviewTest(RearrangementTest):
    def preview(self, molecules, region, name="reads", *options):
        path = self.bam(*molecules, name=name)
        status, answer = reply("--inspect", "--bam", path, "--region", region, *options)
        self.assertEqual(status, 0, answer)
        return path, answer["report"]

    def drawn(self, path, event, name):
        """Summary of the figure made with the suggested options."""
        args = shlex.split(event["options"])
        status, answer = reply("--bam", path, *args, "--dpi", 150, "--out", self.root / name)
        self.assertEqual(status, 0, answer)
        return answer["summary"]["target"]

    def test_each_event_comes_with_a_command_that_finds_the_same_reads(self):
        cases = {
            "inversion": (inversion(), "synA:11001-13000", 10, 9),
            "duplication": (duplication(), "synA:11001-13000", 7, 7),
        }
        for kind, (molecules, interval, reads, exact) in cases.items():
            with self.subTest(kind=kind):
                path, report = self.preview(molecules, "synA:9001-16000", kind)
                (event,) = report["events"]
                self.assertEqual((event["kind"], event["interval"]), (kind, interval))
                self.assertEqual((event["alignments"], event["same_boundaries"]), (reads, exact))
                self.assertEqual(event["by_group"], {"HP1": reads, "HP2": 0, "unassigned": 0})
                target = self.drawn(path, event, f"{kind}-figure")
                self.assertEqual(target["HP1"]["matching"], exact)
                self.assertEqual(target["HP1"][f"other_{kind}"], reads - exact)

    def test_insertions_inside_and_between_alignments_are_grouped(self):
        path, report = self.preview(insertion(), "synA:9001-16000")
        event = report["events"][0]
        self.assertEqual((event["kind"], event["position"]), ("insertion", "synA:11000"))
        self.assertEqual((event["length_bp"], event["alignments"], event["same_boundaries"]), (320, 7, 5))
        self.assertEqual(event["split_alignments"], 1)
        self.assertEqual(self.drawn(path, event, "insertion")["HP1"]["matching"], 5)

    def test_a_suggestion_gives_the_announced_counts(self):
        """Some insertions lie on a supplementary record, which a figure leaves out by default."""

        def carrying(name, flag, tags):
            cigar = "500H2000M320I2000M" if flag & 2048 else "2000M320I2000M"
            return [dict(name=name, contig="synA", start=9000, cigar=cigar, flag=flag, mapq=60, tags=tags)]

        primary = [carrying(f"p{i}", 0, HP1) for i in range(3)]
        both = [*primary, *(carrying(f"s{i}", 2048, HP1) for i in range(2))]
        far = [("synA", 9500, 11500, "+"), ("synB", 30000, 31000, "+")]
        split = [records(f"t{i}", far, tags=HP2) for i in range(2)]
        cases = (
            ("primary", both, 3, False),
            ("split", [*both, *split], 5, True),
            ("unrelated", [*primary, *split], 3, False),
        )
        for name, molecules, kept, needed in cases:
            with self.subTest(name=name):
                path, report = self.preview(molecules, "synA:10001-12000", name)
                event = next(e for e in report["events"] if e["kind"] == "insertion")
                self.assertEqual((event["alignments"], event["same_boundaries"]), (kept, kept))
                self.assertEqual("--split-reads" in event["options"], needed)
                self.assertEqual(self.drawn(path, event, f"{name}-figure")["HP1"]["matching"], kept)

    def test_the_other_contig_is_found_from_one_window(self):
        molecules = translocation()
        for region, order in (
            ("synA:10001-12000", ["synA:11000", "synB:30000"]),
            ("synB:29001-31000", ["synB:30000", "synA:11000"]),
        ):
            with self.subTest(region=region):
                path, report = self.preview(molecules, region, region.partition(":")[0])
                (event,) = report["events"]
                self.assertEqual((event["kind"], event["breakpoints"]), ("translocation", order))
                self.assertEqual((event["alignments"], event["same_boundaries"]), (7, 7))
                self.assertIn("--partner", event["options"])
                # The clipped ends are explained by the event.
                self.assertFalse(any("stop near" in w for w in report["warnings"]))
                target = self.drawn(path, event, region.partition(":")[0] + "-figure")
                self.assertEqual(target["all"]["matching"], 7)

    def test_two_copies_that_start_at_the_same_base_stay_apart(self):
        """A read that starts in the first copy of a tandem duplication gives two such segments."""
        pieces = [("synA", 11000, 13000, "+"), ("synA", 11000, 15000, "+")]
        molecules = [records(f"d{i}", pieces, reverse=i > 1, tags=HP2) for i in range(4)]
        path, report = self.preview(molecules, "synA:9001-16000")
        (event,) = report["events"]
        self.assertEqual((event["kind"], event["interval"]), ("duplication", "synA:11001-13000"))
        self.assertEqual((event["alignments"], event["same_boundaries"]), (4, 4))
        self.assertEqual(self.drawn(path, event, "copies")["HP2"]["matching"], 4)

    def test_a_breakpoint_at_the_start_of_a_contig_can_be_drawn(self):
        pieces = [("synA", 9500, 11000, "+"), ("synB", 0, 1500, "+")]
        path, report = self.preview(
            [records(f"t{i}", pieces, tags=HP1) for i in range(3)], "synA:10001-12000"
        )
        (event,) = report["events"]
        self.assertEqual(event["breakpoints"], ["synA:11000", "synB:0"])
        self.assertEqual(self.drawn(path, event, "edge")["HP1"]["matching"], 3)

    def test_an_extract_without_the_other_side_is_announced(self):
        """The SA tag still names the second contig, but a figure cannot count the junction."""
        pieces = [("synA", 9500, 11000, "+"), ("synB", 30000, 31500, "+")]
        whole = [records(f"t{i}", pieces, tags=HP1) for i in range(3)]
        extract = [[read for read in molecule if read["contig"] == "synA"] for molecule in whole]
        for name, molecules, warned in (("whole", whole, False), ("extract", extract, True)):
            with self.subTest(name=name):
                _, report = self.preview(molecules, "synA:10001-12000", name)
                self.assertEqual(report["events"][0]["breakpoints"], ["synA:11000", "synB:30000"])
                found = [w for w in report["warnings"] if "no alignments near synB:30000" in w]
                self.assertEqual(bool(found), warned)

    def test_reads_that_fold_back_have_no_interval_to_mark(self):
        """Both halves align to the same place on opposite strands, with or without shared read bases."""
        for shared in (0, 15, 60):
            with self.subTest(shared=shared):
                pieces = [("synA", 9500, 11000, "+"), -shared, ("synA", 10000, 11000, "-")]
                folded = [records(f"f{i}", pieces, reverse=i % 2 == 1, tags=HP1) for i in range(4)]
                path, report = self.preview(folded, "synA:9001-13000", f"folded{shared}")
                self.assertEqual(report["events"], [])
                (warning,) = [w for w in report["warnings"] if "fold back" in w]
                self.assertIn("4 reads fold back near synA:110", warning)
                # Next to a real inversion, they are neither for nor against it.
                path, report = self.preview([*inversion(), *folded], "synA:9001-16000", f"both{shared}")
                (event,) = report["events"]
                self.assertEqual((event["interval"], event["alignments"]), ("synA:11001-13000", 10))
                target = self.drawn(path, event, f"folded-figure{shared}")
                self.assertEqual((target["HP1"]["matching"], target["HP1"]["other_inversion"]), (9, 1))
                self.assertEqual(target["HP1"]["undetermined"], 4)
                # Shared bases could be placed around a short interval. They still do not show it.
                _, answer = reply(
                    *("--bam", path, "--region", "synA:9001-16000", "--split-reads", "--dpi", 150),
                    *("--inversion", "10941-11000", "--out", self.root / f"short{shared}"),
                )
                self.assertEqual(answer["summary"]["target"]["HP1"]["matching"], 0)

    def test_a_window_reached_by_supplementary_segments_only(self):
        pieces = [("synA", 9500, 11000, "+"), ("synB", 30000, 31000, "+")]
        path, report = self.preview(
            [records(f"t{i}", pieces, tags=HP1) for i in range(3)], "synB:29001-32000"
        )
        (event,) = report["events"]
        self.assertEqual(event["breakpoints"], ["synB:30000", "synA:11000"])
        self.assertTrue(report["split_reads"])
        self.assertEqual(self.drawn(path, event, "supplementary")["HP1"]["matching"], 3)
        status, answer = reply("--inspect", "--bam", path, "--region", "synB:1-2000")
        self.assertEqual((status, answer["ok"]), (1, False))
        self.assertIn("No eligible", answer["error"])

    def test_a_far_deletion_opens_a_wider_window_or_a_second_one(self):
        def molecules(end):
            return [
                records(f"d{i}", [("synA", 9500, 11000, "+"), ("synA", end, end + 1000, "+")], tags=HP1)
                for i in range(3)
            ] + [records("w", [("synA", 9000, 13000, "+")], tags=HP2)]

        path, report = self.preview(molecules(20000), "synA:10001-12000", "wide")
        self.assertEqual(report["deletions"], [])
        (event,) = report["events"]
        self.assertEqual((event["kind"], event["interval"]), ("deletion", "synA:11001-20000"))
        self.assertNotIn("--partner", event["options"])
        self.assertEqual(self.drawn(path, event, "wide-figure")["HP1"]["matching"], 3)

    def test_filters_apply_to_the_described_segments(self):
        molecules = [
            records(
                f"m{i}",
                [("synA", 9500, 11000, "+"), ("synB", 30000, 31000, "+")],
                tags=HP1,
                mapq=[60, 5],
            )
            for i in range(4)
        ]
        _, report = self.preview(molecules, "synA:10001-12000", "strict")
        self.assertEqual(report["events"], [])
        _, report = self.preview(molecules, "synA:10001-12000", "loose", "--mapq", 0)
        self.assertEqual(report["events"][0]["alignments"], 4)
        self.assertIn("--mapq 0", report["events"][0]["options"])

    def test_one_read_is_not_an_event(self):
        molecule = records("one", [("synA", 9500, 11000, "+"), ("synB", 30000, 31000, "+")], tags=HP1)
        _, report = self.preview([molecule], "synA:10001-12000")
        self.assertEqual(report["events"], [])

    def test_a_deletion_with_shared_bases_matches_its_own_suggestion(self):
        """Four read bases align on both sides, so the reference gap is shorter than the deletion."""
        molecules = [
            [
                dict(
                    name=f"h{i}", contig="synA", start=9000, cigar="2004M1000S", flag=0, mapq=60, tags=HP1
                ),
                dict(
                    name=f"h{i}",
                    contig="synA",
                    start=16000,
                    cigar="2000H1004M",
                    flag=2048,
                    mapq=60,
                    tags={},
                ),
            ]
            for i in range(3)
        ]
        path, report = self.preview(molecules, "synA:9001-18000")
        (event,) = report["deletions"]
        self.assertEqual((event["length_bp"], event["same_boundaries"]), (5000, 3))
        self.assertEqual(self.drawn(path, event, "shared")["HP1"]["matching"], 3)

    def test_the_printed_preview_and_caption_name_the_event(self):
        path = self.bam(*inversion())
        _, text = printed("--inspect", "--bam", path, "--region", "synA:9001-16000")
        self.assertIn("Inversion synA:11001-13000 · 2,000 bp", text)
        self.assertIn("10 reads, 9 with exactly these boundaries", text)
        args = ("--region", "synA:9001-16000", "--inversion", "11001-13000", "--dpi", 150)
        _, text = printed("--bam", path, *args, "--out", self.root / "text")
        self.assertIn("Inversion at synA:11,001-13,000 (2,000 bp)", text)
        caption = json.loads(printed("--bam", path, *args, "--brief", "--out", self.root / "brief")[1])[
            "summary"
        ]["caption"]
        self.assertIn(
            "An inversion with exactly these boundaries is present on 9 of 10 HP1 and 0 of 4 HP2 "
            "reads that reach a boundary.",
            caption,
        )
        self.assertIn("An inversion with other boundaries is present on 1 of 10 HP1 reads.", caption)
        self.assertIn("1 of 4 HP2 reads cannot be classified.", caption)
        self.assertIn("A lighter tint marks the inverted segment.", caption)


if __name__ == "__main__":
    unittest.main()
