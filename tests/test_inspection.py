"""Privacy, row selection and event screening on exclusively synthetic alignments."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pysam

from readplate.alignments import extract
from readplate.engine import PRIVATE, Session
from readplate.examples import demo_job
from readplate.worker import process_request


class InspectionTest(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.clear)
        tmp = tempfile.TemporaryDirectory(dir=PRIVATE, prefix="inspection-")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def synthetic(self, records):
        path = self.folder / "synthetic.bam"
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 500}]}
        with pysam.AlignmentFile(path, "wb", header=header) as out:
            for i, record in enumerate(records):
                read = pysam.AlignedSegment(out.header)
                read.query_name = f"synthetic_secret_{i}"
                read.reference_id = 0
                read.reference_start = record.get("start", 10)
                read.cigarstring = record.get("cigar", "40M")
                read.query_sequence = "A" * read.infer_query_length()
                read.flag = record.get("flag", 0)
                read.mapping_quality = record.get("mapq", 55)
                read.set_tag("HP", record.get("hp", 1))
                read.set_tag("PS", record.get("ps", 986541))
                out.write(read)
        pysam.index(str(path))
        return path

    def render(self, job):
        return process_request(self.session, dict(op="render", job=job, id=1))

    def inspect(self, job, token=None):
        return process_request(self.session, dict(op="inspect_rows", job=job, id=2, inspection_token=token))

    def test_worker_matches_rendered_rows_and_does_not_export_private_metadata(self):
        path = self.synthetic(
            [
                dict(mapq=1),
                dict(cigar="5M3D12M", flag=16),
                dict(cigar="8M6N7M", hp=2),
                dict(hp=0, ps=None),
                dict(ps=None),
                dict(hp=2, ps=1234),
                dict(hp=1, ps=1234),
                dict(hp=1, ps="synthetic_secret_PS"),
            ]
        )
        out = self.folder / "export"
        job = dict(
            bam=path,
            out=out,
            settings=dict(
                region="syn:1-80", per_hp=2, deletion="16-18", probes="12,17", dpi=300, unphased=0
            ),
            zoom="syn:16-18",
        )
        preview = self.render(job)
        token = preview["inspection_token"]
        response = self.inspect(job, token)
        rows = response["rows"]
        self.assertEqual(len(rows), 7)
        self.assertEqual([r["ps"] for r in rows], ["P1", "P1", "P2", "P2", "P3", "?", "—"])
        self.assertEqual([r["hp"] for r in rows], [1, 2, 1, 2, 1, 1, 0])
        self.assertEqual([r["ps_tag"] for r in rows], [986541, 986541, 1234, 1234, None, None, None])
        self.assertEqual(rows[0]["index"], 1)
        self.assertEqual((rows[0]["start"], rows[0]["end"]), (11, 30))
        self.assertEqual(rows[0]["cigar"], "5M3D12M")
        self.assertEqual(rows[0]["mapq"], 55)
        self.assertTrue(rows[0]["reverse"])
        self.assertEqual(rows[0]["target_class"], "exact")
        self.assertEqual(rows[0]["blocks"], [[10, 15], [18, 30]])
        self.assertEqual(rows[0]["dels"], [[15, 18]])
        self.assertEqual(rows[1]["skips"], [[18, 24]])
        self.assertEqual(rows[0]["audit_events"], [["D", 15, 3, None]])
        self.assertEqual(rows[1]["audit_events"], [["N", 18, 6, None]])
        self.assertFalse(rows[-1]["shown"])
        self.assertIsNone(rows[-1]["display_index"])
        self.assertEqual(response["report"]["region"], "syn:1-80")
        self.assertEqual(response["report"]["zoom"], "syn:16-18")
        self.assertEqual(response["report"]["analysis"], preview["report"]["analysis"])
        selected = [
            {k: v for k, v in r.items() if k not in ("ps_tag", "audit_events")} for r in rows if r["shown"]
        ]
        self.assertEqual(selected, preview["rows"])
        self.assertEqual([r["display_index"] for r in selected], [1, 2, 3, 4])
        for item in (preview, response):
            self.assertNotIn("synthetic_secret", json.dumps(item))
            for row in item["rows"]:
                self.assertFalse({"mm", "probe_calls", "query_name", "query_sequence"} & row.keys())
        self.assertNotIn("986541", json.dumps(preview))
        report = (out / "report.json").read_text()
        for value in (token, "986541", "5M3D12M", "synthetic_secret", "display_index", str(path)):
            self.assertNotIn(value, report)
        self.assertEqual(len(self.session._analyses), 1)
        self.assertEqual(len(self.session.last_rows), 4)

    def test_inspection_rejects_stale_preview_and_changed_index(self):
        path = self.synthetic([{}, {}])
        job = dict(bam=path, out=self.folder / "out", settings=dict(region="syn:1-60", dpi=300))
        token = self.render(job)["inspection_token"]
        with self.assertRaisesRegex(ValueError, "preview changed"):
            self.inspect(job, "wrong-token")
        with self.assertRaisesRegex(ValueError, "preview changed"):
            self.inspect(dict(job, zoom="syn:20-30"), token)
        with self.assertRaisesRegex(ValueError, "zoom"):
            self.inspect(dict(job, zoom="syn:40-70"))
        with self.assertRaisesRegex(ValueError, "preview changed"):
            self.inspect(dict(job, settings=dict(job["settings"], seed=1)), token)
        index = Path(str(path) + ".bai")
        timestamp = index.stat().st_mtime + 10
        os.utime(index, (timestamp, timestamp))
        with self.assertRaisesRegex(ValueError, "preview changed"):
            self.inspect(job, token)
        self.session.clear()
        with self.assertRaisesRegex(ValueError, "preview changed"):
            self.inspect(job, token)

    def test_inspection_limits_fail_explicitly_without_cache_or_outputs(self):
        job = demo_job("del64")
        job["out"] = self.folder / "out"
        for name in ("MAX_ROWS", "MAX_BYTES"):
            with patch("readplate.inspection." + name, 1), self.assertRaisesRegex(ValueError, "16 MiB"):
                self.inspect(job)
        self.assertFalse(self.session._analyses)
        self.assertFalse(job["out"].exists())
        self.assertEqual(len(self.inspect(job)["rows"]), 240)

    def test_inspection_matches_whats_hap_and_unphased_automatic_limit(self):
        for name in ("whatshap", "unphased"):
            with self.subTest(demo=name):
                job = demo_job(name)
                job["settings"].update(dpi=300, per_hp=7)
                job["out"] = self.folder / name
                preview = self.render(job)
                result = self.inspect(job, preview["inspection_token"])
                self.assertEqual(len(result["rows"]), sum(preview["report"]["available"].values()))
                self.assertEqual(result["report"]["analysis"], preview["report"]["analysis"])
                shown = [r["index"] for r in result["rows"] if r["shown"]]
                self.assertEqual(len(shown), 14)
                self.assertEqual(shown, [r["index"] for r in preview["rows"]])

    def test_screen_detects_omitted_signatures_even_with_hidden_marks(self):
        # A hidden HP0 group makes omission deterministic. The window clips the
        # left edge of the soft clips and the right edge of D and N.
        path = self.synthetic(
            [{}] + 2 * [dict(hp=0, cigar=c) for c in ("5M20D8M", "5M20N8M", "5M8I8M", "9S15M")]
        )
        options = dict(unphased=0, min_clip=5)
        pile = extract(path, "syn", 8, 24, **options)
        audit = pile["analysis"]["sampling"]
        self.assertTrue(audit["subsampled"])
        self.assertTrue(audit["sensitive"])
        self.assertEqual(audit["flag_count"], 4)
        self.assertEqual(audit["flag_count_by_hp"], {"1": 0, "2": 0, "0": 4})
        flags = {f["kind"]: f for f in audit["flags"]}
        for f in flags.values():
            self.assertEqual(f["reason"], "omitted")
            self.assertEqual(f["hp"], 0)
            self.assertEqual((f["full"], f["eligible"], f["selected"], f["shown"]), (2, 8, 0, 0))
            self.assertIsNone(f["delta_pp"])
        for kind in ("D", "N"):
            self.assertEqual((flags[kind]["start"], flags[kind]["end"]), (16, 35))
        self.assertEqual((flags["I"]["after"], flags["I"]["length"]), (15, 8))
        self.assertEqual((flags["S"]["after"], flags["S"]["length"], flags["S"]["side"]), (10, 9, "left"))
        hidden = extract(path, "syn", 8, 24, **options, clips=False, insertions=False)
        self.assertEqual(hidden["analysis"]["sampling"], audit)
        strict = extract(path, "syn", 8, 24, unphased=0, min_clip=10, min_ins=9)
        self.assertEqual({f["kind"] for f in strict["analysis"]["sampling"]["flags"]}, {"D", "N"})
        self.assertEqual(hidden["coverage"], pile["coverage"])
        full = extract(path, "syn", 8, 24, min_clip=5)
        self.assertFalse(full["analysis"]["sampling"]["sensitive"])
        self.assertFalse(full["analysis"]["sampling"]["subsampled"])
        self.assertEqual(full["coverage"], pile["coverage"])

    def test_exact_target_singleton_survives_overflow_and_uses_overlap_denominators(self):
        path = self.synthetic(
            [{}, dict(hp=0, cigar="5M3D15M"), dict(hp=0, cigar="4M"), dict(hp=0, cigar="30M")]
        )
        with patch("readplate.inspection.MAX_SIGNATURES", 0):
            pile = extract(path, "syn", 1, 50, deletion="16-18", unphased=0)
        audit = pile["analysis"]["sampling"]
        self.assertTrue(audit["incomplete"])
        self.assertEqual(audit["flag_count"], 1)
        event = audit["flags"][0]
        self.assertEqual(event["kind"], "target")
        self.assertEqual((event["eligible"], event["full"]), (2, 1))
        self.assertEqual(event["reason"], "omitted")
        self.assertEqual((event["start"], event["end"]), (16, 18))
        self.assertTrue(any("4,096" in w for w in pile["warnings"]))

    def test_singleton_loss_and_recovery_with_unchanged_sampling_order(self):
        records = [dict(hp=h) for h in (1, 2) for _ in range(240)]
        original = extract(self.synthetic(records), "syn", 1, 60)
        drawn = [r["index"] for r in original["rows"]]
        omitted = next(i for i in range(1, 241) if i not in drawn)
        for cigar, kind, size in (("5M101I35M", "I", 101), ("5M10D25M", "D", 10)):
            with self.subTest(kind=kind):
                records[omitted - 1]["cigar"] = cigar
                bam = self.synthetic(records)
                sample = extract(bam, "syn", 1, 60)
                self.assertEqual(drawn, [r["index"] for r in sample["rows"]])
                audit = sample["analysis"]["sampling"]
                self.assertEqual(audit["omitted_by_kind"], {kind: 1})
                self.assertEqual((audit["omitted_count"], audit["singleton_count"]), (1, 1))
                (flag,) = audit["flags"]
                self.assertEqual((flag["hp"], flag["length"], flag["reason"]), (1, size, "omitted"))
                self.assertEqual(
                    (flag["full"], flag["eligible"], flag["selected"], flag["shown"]), (1, 240, 0, 45)
                )
                if kind == "I":
                    self.assertEqual(flag["after"], 15)
                else:
                    self.assertEqual((flag["start"], flag["end"]), (16, 25))
                self.assertEqual(len(sample["sampling_tsv"].splitlines()), 2)
                if kind == "I":
                    strict = extract(bam, "syn", 1, 60, min_ins=102)
                    self.assertFalse(strict["analysis"]["sampling"]["sensitive"])
                full = extract(bam, "syn", 1, 60, all_reads=True)
                self.assertEqual(sample["coverage"], full["coverage"])
                self.assertEqual(full["shown"], sample["available"])
                self.assertEqual(drawn, [r["index"] for r in full["rows"] if r["index"] in drawn])
                self.assertEqual(sum(bool(r["ins" if kind == "I" else "dels"]) for r in full["rows"]), 1)
                self.assertFalse(full["analysis"]["sampling"]["sensitive"])
                self.assertEqual(len(full["sampling_tsv"].splitlines()), 1)

    def test_show_all_stops_at_each_limit_instead_of_sampling(self):
        for hp, limit in [(1, 500), (2, 500), (0, 1000)]:
            records = [dict(hp=hp)] * limit
            full = extract(self.synthetic(records), "syn", 1, 60, all_reads=True)
            self.assertEqual(full["shown"][str(hp)], limit)
            bam = self.synthetic(records + [dict(hp=hp)])
            sample = extract(bam, "syn", 1, 60)
            self.assertFalse(sample["analysis"]["sampling"]["can_show_all"])
            out = self.folder / "too-many"
            with self.assertRaisesRegex(ValueError, "500 rows"):
                self.session.render(out=out, bam=bam, settings=dict(region="syn:1-60", all_reads=True))
            self.assertFalse(out.exists())

    def test_selected_hidden_marks_count_once_per_alignment(self):
        # Find the selected alignment first, then change only its CIGAR. Two
        # identical I operations on the same boundary still count as one row.
        records = [{} for _ in range(10)]
        path = self.synthetic(records)
        first = extract(path, "syn", 1, 60, per_hp=1)["rows"][0]["index"]
        records[first - 1] = dict(cigar="5S5M6I6I5M")
        path = self.synthetic(records)
        piles = [
            extract(path, "syn", 1, 60, per_hp=1, min_clip=5, clips=visible, insertions=visible)
            for visible in (True, False)
        ]
        visible, hidden = piles
        self.assertEqual(visible["analysis"]["sampling"], hidden["analysis"]["sampling"])
        self.assertEqual(visible["rows"][0]["ins"], [[15, 6], [15, 6]])
        self.assertEqual(visible["rows"][0]["clips"], [[5, 10]])
        self.assertFalse(hidden["rows"][0]["ins"] or hidden["rows"][0]["clips"])
        job = dict(
            bam=path,
            settings=dict(region="syn:1-60", per_hp=1, min_clip=5, clips=False, insertions=False),
        )
        selected = next(row for row in self.inspect(job)["rows"] if row["shown"])
        self.assertCountEqual(selected["audit_events"], [["S", 10, 5, "left"], ["I", 15, 6, None]])
        flags = hidden["analysis"]["sampling"]["flags"]
        self.assertEqual({f["kind"] for f in flags}, {"I", "S"})
        for flag in flags:
            self.assertEqual((flag["full"], flag["selected"], flag["delta_pp"]), (1, 1, 90.0))

    def test_shift_is_signed_and_screen_is_bounded(self):
        path = self.synthetic([dict(cigar="5M3D5M7I12M")] * 5 + [{}] * 5)
        with patch("readplate.inspection.MAX_FLAGS", 1):
            pile = extract(path, "syn", 1, 60, per_hp=1, deletion="16-18")
        audit = pile["analysis"]["sampling"]
        self.assertTrue(audit["truncated"])
        self.assertEqual(audit["flag_count"], 2)  # target and I, with no duplicate D
        self.assertEqual(audit["flag_count_by_hp"], {"1": 2, "2": 0, "0": 0})
        self.assertEqual(len(audit["flags"]), 1)
        flag = audit["flags"][0]
        self.assertEqual(flag["kind"], "target")
        self.assertEqual((flag["full"], flag["eligible"], flag["shown"]), (5, 10, 1))
        self.assertEqual(flag["selected"], int(pile["rows"][0]["target_class"] == "exact"))
        self.assertEqual(flag["delta_pp"], 50.0 if flag["selected"] else -50.0)
        self.assertEqual(flag["reason"], "shift" if flag["selected"] else "omitted")
