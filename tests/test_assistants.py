"""What an AI assistant, or a newcomer, gets from the command line without reading the source."""

import csv
import io
import json
import random
import re
import shlex
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pysam

from readplate import __version__
from readplate.__main__ import _parser, main
from readplate.brief import assembly, candidates
from readplate.examples import ROOT
from tests.structural_data import translocation, write

GUIDE = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
SPLIT = (3201, 8200)  # 1-based inclusive, carried by split reads on HP1
SHORT = (1501, 1560)  # one D operation, on HP2


def reply(*args):
    """Exit status and parsed JSON answer of one command."""
    output = io.StringIO()
    with patch.object(sys, "argv", ["readplate", *map(str, args), "--json"]), redirect_stdout(output):
        status = main()
    return status, json.loads(output.getvalue())


def printed(*args):
    output = io.StringIO()
    with patch.object(sys, "argv", ["readplate", *map(str, args)]), redirect_stdout(output):
        try:
            status = main()
        except SystemExit as exc:
            status = exc.code
    return status, output.getvalue()


def write_bam(path):
    """12 HP1 split reads, 14 HP2 reads with a 60 bp D and 3 unassigned reads on chr9."""
    rng = random.Random(3)
    header = {
        "HD": {"VN": "1.6", "SO": "coordinate"},
        "SQ": [{"SN": "chr1", "LN": 248956422}, {"SN": "chr9", "LN": 138394717}],
        "RG": [{"ID": "g", "SM": "hidden-sample-name"}],
    }
    records = []
    with pysam.AlignmentFile(str(path), "wb", header=header) as out:

        def add(name, start, cigar, flag=0, hp=None):
            read = pysam.AlignedSegment(out.header)
            read.query_name, read.flag, read.reference_id, read.reference_start = name, flag, 1, start
            read.mapping_quality, read.cigarstring = 60, cigar
            read.query_sequence = "A" * read.infer_query_length()
            read.set_tag("RG", "g")
            if hp:
                read.set_tag("HP", hp)
                read.set_tag("PS", 7)
            records.append(read)

        a, b = SPLIT[0] - 1, SPLIT[1]
        for i in range(12):
            left, right = rng.randint(1700, 2500), rng.randint(300, 1500)
            add(f"s{i}", a - left, f"{left}M{right}S", hp=1)
            add(f"s{i}", b, f"{left}H{right}M", flag=2048)
        for i in range(14):
            start = rng.randint(100, 900)
            shift = 0 if i < 9 else rng.randint(1, 8)  # five reads with neighbouring boundaries
            left = SHORT[0] - 1 + shift - start
            add(f"d{i}", start, f"{left}M{60 - shift}D8000M", hp=2)
        for i in range(3):
            add(f"u{i}", 1000 + i, "9000M")
        for read in sorted(records, key=lambda r: r.reference_start):
            out.write(read)
    pysam.index(str(path))


class AssistantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.bam = cls.root / "case.bam"
        write_bam(cls.bam)


class InspectTest(AssistantTest):
    def test_a_bam_alone_lists_contigs_and_assembly_without_the_sample_name(self):
        status, answer = reply("--inspect", "--bam", self.bam)
        self.assertEqual((status, answer["ok"]), (0, True))
        report = answer["report"]
        self.assertEqual(report["contigs"][1], {"name": "chr9", "length": 138394717})
        self.assertEqual(report["contig_count"], 2)
        self.assertEqual(report["assembly"], "GRCh38")
        self.assertEqual(report["samples"], 1)
        self.assertTrue(report["has_index"])
        self.assertNotIn("hidden-sample-name", json.dumps(answer))

    def test_assembly_needs_the_exact_chromosome_1_length(self):
        self.assertEqual(assembly({"1": 249250621}), "GRCh37")
        self.assertEqual(assembly({"chr1": 248387328}), "T2T-CHM13v2.0")
        self.assertIsNone(assembly({"chr1": 1000}))
        self.assertIsNone(assembly({"chr9": 138394717}))

    def test_a_region_reports_groups_and_both_kinds_of_deletion(self):
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:1001-9000")
        report = answer["report"]
        self.assertEqual(report["eligible"], {"HP1": 12, "HP2": 14, "unassigned": 3})
        self.assertEqual(report["phase_sets"], 1)
        short, split = report["deletions"]
        self.assertEqual((short["start"], short["end"], short["length_bp"]), (*SHORT, 60))
        self.assertEqual((short["alignments"], short["same_boundaries"]), (14, 9))
        self.assertEqual(short["by_group"], {"HP1": 0, "HP2": 14, "unassigned": 0})
        self.assertEqual(short["split_alignments"], 0)
        self.assertEqual((split["start"], split["end"], split["length_bp"]), (*SPLIT, 5000))
        self.assertEqual(split["by_group"], {"HP1": 12, "HP2": 0, "unassigned": 0})
        self.assertEqual(split["split_alignments"], 12)

    def test_the_suggested_options_render_the_matching_counts(self):
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:1001-9000")
        options = shlex.split(answer["report"]["deletions"][1]["options"])
        self.assertEqual(
            options, ["--region", "chr9:1001-9000", "--split-reads", "--deletion", "3201-8200"]
        )
        out = self.root / "suggested"
        status, answer = reply("--bam", self.bam, *options, "--dpi", 150, "--out", out)
        self.assertEqual(status, 0)
        self.assertEqual(answer["out"], str(out))
        self.assertEqual(
            answer["summary"]["target"]["HP1"],
            {
                "overlapping": 12,
                "matching": 12,
                "other_deletion": 0,
                "no_deletion": 0,
                "undetermined": 0,
            },
        )

    def test_a_deletion_past_the_window_comes_with_a_wider_region(self):
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:1531-1700")
        (found,) = answer["report"]["deletions"]
        options = shlex.split(found["options"])
        chrom, _, window = options[options.index("--region") + 1].partition(":")
        first, last = map(int, window.split("-"))
        self.assertEqual(chrom, "chr9")
        self.assertLess(first, SHORT[0])
        self.assertGreater(last, SHORT[1])
        self.assertEqual(
            reply("--bam", self.bam, *options, "--dpi", 150, "--out", self.root / "wide")[0], 0
        )

    def test_a_window_with_only_one_breakpoint_asks_for_a_wider_region(self):
        """The second segment lies outside, so the reads just seem to stop."""
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:2501-5000")
        self.assertEqual(answer["report"]["deletions"], [])
        (warning,) = answer["report"]["warnings"]
        self.assertIn("12 alignments stop near position 3200", warning)
        self.assertIn("wider region", warning)
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:1001-9000")
        self.assertEqual(answer["report"]["warnings"], [])

    def test_filters_are_repeated_and_grouped_digits_are_normalized(self):
        args = ("--region", "chr9:1,001-9,000", "--mapq", 30, "--exclude-duplicates")
        _, answer = reply("--inspect", "--bam", self.bam, *args)
        self.assertEqual(answer["report"]["region"], "chr9:1001-9000")
        self.assertEqual(
            answer["report"]["deletions"][0]["options"],
            "--region chr9:1001-9000 --mapq 30 --exclude-duplicates --deletion 1501-1560",
        )

    def test_split_reads_are_suggested_only_when_they_matter(self):
        _, answer = reply("--inspect", "--bam", self.bam, "--region", "chr9:1001-2000")
        (found,) = answer["report"]["deletions"]
        self.assertNotIn("--split-reads", found["options"])

    def test_nothing_is_written(self):
        before = sorted(p.name for p in self.root.iterdir())
        results = ROOT / "results"
        saved = sorted(results.iterdir()) if results.is_dir() else []
        reply("--inspect", "--bam", self.bam, "--region", "chr9:1001-9000")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)
        self.assertEqual(sorted(results.iterdir()) if results.is_dir() else [], saved)

    def test_it_refuses_output_and_figure_options(self):
        for extra in (("--out", self.root / "x"), ("--deletion", "10-20"), ("--dpi", 300), ("--no-clips",)):
            with self.subTest(extra=extra[0]):
                status, answer = reply("--inspect", "--bam", self.bam, *extra)
                self.assertEqual(status, 1)
                self.assertIn("--inspect accepts only", answer["error"])

    def test_the_printed_version_says_what_it_is_not(self):
        status, text = printed("--inspect", "--bam", self.bam, "--region", "chr9:1001-9000")
        self.assertEqual(status, 0)
        self.assertIn("GRCh38", text)
        self.assertIn("--split-reads --deletion 3201-8200", text)
        self.assertIn("14 alignments, 9 with exactly these boundaries", text)
        self.assertIn("not a variant call", text)

    def test_one_alignment_counts_once_per_candidate(self):
        """Two disjoint halves of an interval must not both join its group."""

        def event(a, b, n):
            return dict(start=a, end=b, count=n, by_hp={"1": n, "2": 0, "0": 0})

        groups = candidates([event(101, 200, 9), event(101, 150, 4), event(151, 200, 4)], [])
        self.assertEqual([(g["start"], g["end"], g["alignments"]) for g in groups][0], (101, 200, 9))
        self.assertEqual(sum(g["alignments"] for g in groups), 17)


class AnswerTest(AssistantTest):
    def test_render_puts_the_folder_and_a_short_summary_first(self):
        out = self.root / "demo"
        _, answer = reply("--demo", "del64", "--dpi", 150, "--out", out)
        self.assertEqual(list(answer)[:3], ["ok", "out", "summary"])
        summary = answer["summary"]
        self.assertEqual(summary["eligible"], {"HP1": 120, "HP2": 120, "unassigned": 0})
        self.assertEqual(summary["shown"], {"HP1": 45, "HP2": 45, "unassigned": 0})
        target = summary["target"]
        self.assertEqual((target["interval"], target["length_bp"]), ("syn1:1157-1220", 64))
        self.assertEqual((target["HP1"]["matching"], target["HP1"]["other_deletion"]), (78, 42))
        self.assertEqual((target["HP2"]["matching"], target["HP2"]["no_deletion"]), (0, 120))
        for group in ("HP1", "HP2", "unassigned"):
            parts = dict(target[group])
            self.assertEqual(parts.pop("overlapping"), sum(parts.values()))
        self.assertEqual(summary["warnings"], answer["report"]["warnings"])
        self.assertEqual(summary["sampling_alerts"], 118)
        audit = summary["sampling"]
        self.assertEqual((audit["omitted"], audit["singletons"]), (118, 112))
        self.assertEqual(audit["omitted_by_kind"], {"D": 110, "I": 8})
        self.assertTrue(audit["details_truncated"])
        self.assertFalse(audit["incomplete"])
        self.assertEqual(audit["next_step"], "render_all")
        self.assertEqual(audit["replace_row_limits_with"], ["--all-reads"])
        self.assertEqual(audit["examples"][0]["length"], 57)
        self.assertIn("In at least one group", summary["caption"])
        self.assertLessEqual(len(audit["examples"]), 3)
        table = (out / audit["table"]).read_text()
        self.assertNotIn("sampling_tsv", answer["report"])
        events = list(csv.DictReader(io.StringIO(table), delimiter="\t"))
        self.assertEqual(len(events), audit["omitted"])
        self.assertEqual(sum(e["full"] == "1" for e in events), audit["singletons"])
        self.assertEqual(sum(e["kind"] == "I" for e in events), 8)
        self.assertEqual(len(answer["report"]["analysis"]["sampling"]["flags"]), 25)

    def test_next_action_respects_display_and_inspection_limits(self):
        from readplate.brief import _sampling

        stats = json.loads((ROOT / "examples/del64/report.json").read_text())
        stats["analysis"]["sampling"]["can_show_all"] = False
        for size, action in [(501, "inspect_rows"), (20000, "inspect_rows"), (20001, "narrow_window")]:
            stats["available"] = {"1": size, "2": 0, "0": 0}
            sampling = _sampling(stats)
            self.assertEqual(sampling["next_step"], action)
            self.assertFalse(sampling["replace_row_limits_with"])

    def test_compact_json_full_mode_and_saved_recipe(self):
        out = self.root / "all"
        args = ("--demo", "del64", "--brief", "--all-reads", "--dpi", 150)
        status, raw = printed(*args, "--out", out)
        self.assertEqual(status, 0, raw[:200])
        answer = json.loads(raw)
        self.assertEqual(set(answer), {"ok", "out", "summary"})
        summary = answer["summary"]
        self.assertEqual(summary["shown"], summary["eligible"])
        self.assertEqual(summary["sampling_alerts"], 0)
        self.assertIsNone(summary["sampling"]["next_step"])
        report = reply("--verify", out)[1]["report"]
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["panels"][0]["sampling_omissions"], 0)
        config = out / "settings.json"
        self.assertTrue(json.loads(config.read_text())["all_reads"])
        for override, count in [(("--no-all-reads",), 45), (("--per-hp", 8), 8)]:
            status, new = reply(
                "--bam",
                ROOT / "examples/data/demo.bam",
                "--brief",
                "--config",
                config,
                "--out",
                self.root / str(count),
                *override,
            )
            self.assertEqual(status, 0)
            self.assertEqual(new["summary"]["shown"]["HP1"], count)
            self.assertEqual(new["summary"]["target"], summary["target"])
        for switch in ("--unphased", "--per-hp"):
            status, error = printed(*args, switch, 10)
            self.assertEqual(status, 1)
            self.assertIn("--all-reads", json.loads(error)["error"])
        status, error = printed("--brief", "--verify", out)
        self.assertEqual(status, 1)
        self.assertFalse(json.loads(error)["ok"])

    def test_an_omitted_folder_is_reported(self):
        with patch("readplate.__main__.ROOT", self.root):
            _, answer = reply("--demo", "del4", "--dpi", 150)
        self.assertTrue((Path(answer["out"]) / "report.json").is_file())
        self.assertIsNone(reply("--verify", answer["out"])[1].get("out"))

    def test_split_reads_are_not_announced_as_zero_deletions(self):
        args = ("--bam", self.bam, "--region", "chr9:1001-9000", "--split-reads")
        _, text = printed(*args, "--deletion", "3201-8200", "--dpi", 150, "--out", self.root / "text")
        self.assertIn("HP1 12 / 12", text)
        self.assertIn("HP2 0 / 14", text)


class CaptionTest(AssistantTest):
    """The numbers in a caption are the ones an assistant would otherwise copy by hand."""

    def summary(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            status, answer = reply(*args, "--dpi", 150, "--out", Path(tmp) / "out")
        self.assertEqual(status, 0)
        return answer["summary"]

    def test_a_split_deletion(self):
        args = ("--bam", self.bam, "--region", "chr9:1001-9000", "--split-reads", "--per-hp", 10)
        self.assertEqual(
            self.summary(*args, "--deletion", "3201-8200")["caption"],
            "Read alignments at chr9:3,201-8,200 (5,000 bp). "
            "Haplotypes come from the HP tags of the BAM. "
            "HP1 is blue, HP2 is orange and unassigned is grey. "
            "A deletion with exactly these boundaries is present on 12 of 12 HP1, 0 of 14 HP2 "
            "and 0 of 3 unassigned alignments that overlap the interval. "
            "Counts use primary and supplementary alignments with mapping quality of at least 20, "
            "before display sampling. "
            "The drawing shows 10 of 12 HP1, 10 of 14 HP2 and 3 of 3 unassigned alignments. "
            "Dashed lines join the segments of one split read. "
            "The top track shows the depth of all 29 alignments. "
            f"HP labels do not indicate parental origin. Drawn with ReadPlate {__version__}.",
        )

    def test_other_boundaries_and_tolerance_are_stated(self):
        args = ("--bam", self.bam, "--region", "chr9:1001-3000", "--deletion", "1501-1560")
        text = self.summary(*args)["caption"]
        self.assertIn("exactly these boundaries is present on 0 of 12 HP1, 9 of 14 HP2", text)
        self.assertIn("A deletion with other boundaries overlaps it on 5 of 14 HP2 alignments.", text)
        self.assertNotIn("Dashed", text)
        self.assertNotIn("supplementary", text)
        text = self.summary(*args, "--tolerance", 9)["caption"]
        self.assertIn("within 9 bp of these boundaries is present on 0 of 12 HP1, 14 of 14 HP2", text)

    def test_unclassified_alignments_are_not_hidden(self):
        args = ("--bam", self.bam, "--region", "chr9:8301-9990", "--deletion", "9001-9800")
        summary = self.summary(*args)
        self.assertEqual(summary["target"]["HP2"]["undetermined"], 14)
        self.assertIn(
            "14 of 14 HP2 alignments end inside the interval or cannot be classified.", summary["caption"]
        )

    def test_a_group_absent_from_the_interval_is_not_a_zero_result(self):
        """Without split reads, no HP1 alignment reaches the deleted interval."""
        args = ("--bam", self.bam, "--region", "chr9:1001-9000", "--deletion", "3201-8200")
        text = self.summary(*args)["caption"]
        self.assertIn("No HP1 alignment overlaps the interval.", text)
        self.assertNotIn("of 0", text)

    def test_custom_colours_zoom_and_missing_phase(self):
        text = self.summary("--demo", "del4", "--grayscale", "--zoom", "syn1:3040-3070")["caption"]
        self.assertNotIn("blue", text)
        self.assertIn("The drawing is a detail of syn1:3,001-3,096 limited to syn1:3,040-3,070.", text)
        text = self.summary("--demo", "unphased")["caption"]
        self.assertIn("No alignment has a haplotype assignment.", text)
        self.assertIn("assigned with WhatsHap 2.", self.summary("--demo", "whatshap")["caption"])
        self.assertNotIn("HP1", text)

    def test_left_out_records_are_listed(self):
        args = ("--bam", self.bam, "--region", "chr9:1001-9000")
        self.assertEqual(self.summary(*args)["excluded"], {"supplementary": 12})
        self.assertEqual(self.summary(*args, "--split-reads")["excluded"], {})


class ErrorTest(AssistantTest):
    def error(self, *args):
        status, answer = reply(*args)
        self.assertEqual(status, 1)
        self.assertFalse(answer["ok"])
        return answer["error"]

    def test_a_misspelled_option_is_named_without_repeating_values(self):
        text = self.error("--bam", self.bam, "--regions", "chr9:123-456")
        self.assertIn("Did you mean --region?", text)
        self.assertNotIn("123", text)

    def test_a_wrong_value_names_the_option_and_what_it_expects(self):
        self.assertIn("--mapq expects an integer", self.error("--mapq", "private"))
        self.assertIn("--min-fraction expects a number", self.error("--min-fraction", "private"))
        self.assertIn("--phase accepts hp or whatshap", self.error("--phase", "private"))
        self.assertIn("--out needs a value", self.error("--out"))
        self.assertIn("without an option", self.error("--demo", "del4", "private"))
        self.assertIn("--verify", self.error("--demo", "del4", "--verify", "private"))
        for case in (("--mapq", "private"), ("--phase", "private"), ("--demo", "del4", "private")):
            self.assertNotIn("private", self.error(*case))

    def test_a_missing_chr_prefix_is_named(self):
        text = self.error("--bam", self.bam, "--region", "9:1001-9000")
        self.assertIn("chr9", text)
        self.assertIn(
            "Use the exact name",
            self.error("--bam", ROOT / "examples/data/demo.bam", "--region", "syn8:1-9"),
        )


class GuideTest(unittest.TestCase):
    def test_the_command_prints_the_guide_and_help_points_to_it(self):
        self.assertEqual(printed("--agent-guide"), (0, GUIDE))
        self.assertIn("--agent-guide", _parser().format_help().rpartition("AI assistants")[2])

    def test_the_guide_is_plain_ascii_and_short(self):
        """Some Windows consoles garble other characters. Agents pay for every line."""
        self.assertTrue(GUIDE.isascii())
        self.assertLess(len(GUIDE.split()), 1500)

    def test_every_command_in_the_guide_is_valid(self):
        commands = re.findall(r"^(?:\.\\ReadPlate\.cmd|\.venv/bin/python -m readplate) (.+)$", GUIDE, re.M)
        self.assertGreaterEqual(len(commands), 5)
        parser = _parser()
        for command in commands:
            with self.subTest(command=command), redirect_stdout(io.StringIO()):
                try:
                    parser.parse_args(shlex.split(command.replace("\\", "/")))
                except SystemExit as exc:
                    self.assertEqual(exc.code, 0)

    def test_the_drawing_example_does_not_invite_split_reads(self):
        """An assistant copied --split-reads from an example when the preview had not suggested it."""
        examples = [c for c in re.findall(r"^\.\\ReadPlate\.cmd (.+)$", GUIDE, re.M) if "--deletion" in c]
        self.assertTrue(examples)
        self.assertFalse(any("--split-reads" in c for c in examples))

    def test_every_option_in_the_guide_exists(self):
        known = set(_parser()._option_string_actions)
        self.assertEqual(set(re.findall(r"(?<![\w-])--[a-z][\w-]*", GUIDE)) - known, set())

    def test_every_field_named_in_the_guide_exists(self):
        """Backticked names starting with summary. or report. must resolve in a real answer."""
        with tempfile.TemporaryDirectory() as tmp:
            bam = Path(tmp) / "case.bam"
            write_bam(bam)
            answers = [
                reply("--inspect", "--bam", bam, "--region", "chr9:1001-9000")[1],
                reply("--demo", "del64", "--dpi", 150, "--out", Path(tmp) / "out")[1],
                reply("--verify", Path(tmp) / "out")[1],
            ]
            # Two contigs hold two phase sets.
            linked = Path(tmp) / "linked.bam"
            write(linked, [read for molecule in translocation() for read in molecule])
            windows = ("--region", "synA:10001-12000", "--partner", "synB:29001-31000")
            mark = ("--translocation", "11000,30000", "--dpi", 150, "--out", Path(tmp) / "linked")
            answers.append(reply("--bam", linked, *windows, *mark)[1])
        names = set(re.findall(r"`((?:summary|report)\.(?!json`)[\w.]+)`", GUIDE))
        self.assertGreater(len(names), 8)

        def has(node, path):
            for key in path.split("."):
                if isinstance(node, list):
                    node = node[0] if node else {}
                if key not in node:
                    return False
                node = node[key]
            return True

        for name in names:
            with self.subTest(name=name):
                self.assertTrue(any(has(answer, name) for answer in answers))


if __name__ == "__main__":
    unittest.main()
