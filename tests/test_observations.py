"""Synthetic-only validation of event counting, filters and target exclusion."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.alignments import extract
from readplate.examples import ROOT
from readplate.inspection import InspectionRows
from readplate.observations import CATEGORIES
from readplate.phasing import haplotag
from readplate.render import prepare_panel
from readplate.settings import Settings, region_parts

DATA = ROOT / "examples" / "data"


class ObservationTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".runtime").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".runtime")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def synthetic(self, records):
        path = self.folder / "test.bam"
        header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "syn", "LN": 500}]}
        with pysam.AlignmentFile(path, "wb", header=header) as out:
            for i, record in enumerate(records):
                read = pysam.AlignedSegment(out.header)
                read.query_name = record.get("name", f"synthetic_secret_{i}")
                read.reference_id = 0
                read.reference_start = record.get("start", 10)
                read.cigarstring = record.get("cigar", "30M")
                n = read.infer_query_length()
                read.flag = record.get("flag", 0)
                read.query_sequence = record.get("seq", "A" * n)
                read.query_qualities = [record.get("quality", 30)] * n
                read.mapping_quality = record.get("mapq", 55)
                read.set_tag("HP", record.get("hp", 1))
                read.set_tag("PS", record.get("ps", 5001))
                out.write(read)
        pysam.index(str(path))
        return path

    def test_exact_uses_all_rows_and_never_uses_clipped_bounds(self):
        for seed, cap in ((0, 45), (1, 45), (2, 1)):
            pile = extract(
                DATA / "demo.bam", "syn1", 1001, 1360, seed=seed, per_hp=cap, deletion="1157-1220"
            )
            t = pile["analysis"]["target"]
            self.assertEqual(t["by_hp"]["1"]["exact"], 78)
            self.assertEqual(t["by_hp"]["1"]["other"], 42)
            self.assertEqual(t["by_hp"]["2"]["continuous"], 120)
            self.assertEqual(t["total"]["exact"], 78)
            self.assertEqual(t["total"]["eligible"], 240)
            self.assertEqual(t["breakpoints"][0]["count"], 78)
            if cap == 45:
                self.assertEqual(t["shown_by_hp"]["1"]["exact"], 32 if seed == 0 else 29)
        # A cropped interval within a 64-base D must not look like a 5-base D.
        cropped = extract(DATA / "demo.bam", "syn1", 1181, 1185, deletion="1181-1185")
        self.assertEqual(cropped["analysis"]["target"]["total"]["exact"], 0)
        self.assertEqual(cropped["analysis"]["target"]["total"]["other"], 120)

    def test_target_classes_are_exclusive_and_use_the_actual_flanks(self):
        # target [15,18) in reference coordinates. All flanks lie outside view.
        path = self.synthetic(
            [
                dict(cigar="3M"),
                dict(cigar="7M"),
                dict(cigar="5M3D5M"),
                dict(cigar="5M3D1M"),
                dict(cigar="6M2D5M"),
                dict(cigar="5M6D5M"),
                dict(cigar="5M3N5M"),
                dict(cigar="5M1D1M1D5M"),
                dict(cigar="15M"),
                dict(cigar="5M5S", name="split"),
                dict(cigar="5H5M", name="split", start=18, flag=2048),
                dict(cigar="12M", start=20),
            ]
        )
        options = dict(deletion="16-18", tolerance=1, anchor=2, split_reads=True)
        pile = extract(path, "syn", 11, 25, **options)
        target = pile["analysis"]["target"]
        counts = target["total"]
        self.assertEqual(target["outside"], 2)
        self.assertEqual(counts["eligible"], 9)
        self.assertEqual({key: counts[key] for key in CATEGORIES}, dict.fromkeys(CATEGORIES, 1))
        self.assertEqual(pile["analysis"]["junctions"][0]["start"], 16)
        tight = extract(path, "syn", 16, 18, **options)
        # The split segments lie on either side of this window, never inside it.
        self.assertEqual(tight["analysis"]["target"]["total"], dict(counts, eligible=8, split=0))
        self.assertEqual(tight["analysis"]["target"]["outside"], 0)
        self.assertEqual(tight["analysis"]["junctions"], pile["analysis"]["junctions"])

    def test_insertions_at_actual_or_requested_breakpoints_are_not_simple_deletions(self):
        # [15,19). The observed D can extend outside either edge of the view.
        # Each pair gives the expected category without and with a 1 bp anchor.
        cases = {
            "5M4D5M": ("exact", "exact"),
            "5M2D8M": ("near", "near"),
            "5M2I4D5M": ("complex", "unanchored"),
            "5M4D2I5M": ("complex", "unanchored"),
            "6M1I3D8M": ("complex", "unanchored"),
            "5M3D1I8M": ("complex", "unanchored"),
            "4M1I5D8M": ("complex", "unanchored"),
            "5M5D1I7M": ("complex", "unanchored"),
            "5M1I1M3D5M": ("complex", "complex"),
            "5M3D1M1I5M": ("complex", "complex"),
            "5M2D1M20I5M": ("complex", "complex"),
            "4M1I1M4D1M1I4M": ("exact", "exact"),
        }
        path = self.synthetic([dict(cigar=c) for c in cases])
        for anchor in (0, 1):
            for start, end, marks in ((16, 19, False), (11, 27, True)):
                with self.subTest(anchor=anchor, window=(start, end)):
                    pile = extract(
                        path,
                        "syn",
                        start,
                        end,
                        deletion="16-19",
                        tolerance=2,
                        anchor=anchor,
                        insertions=marks,
                        min_ins=1 if marks else 100,
                    )
                    self.assertEqual(
                        {r["cigar"]: r["target_class"] for r in pile["rows"]},
                        {c: pair[anchor] for c, pair in cases.items()},
                    )
                    target = pile["analysis"]["target"]
                    self.assertEqual(target["by_hp"], target["shown_by_hp"])
                    self.assertEqual(target["total"]["eligible"], len(cases))
                    self.assertEqual(sum(r["count"] for r in target["breakpoints"]), len(cases))
                    self.assertEqual(bool(pile["analysis"]["insertions"]), marks)

    def test_small_indels_of_real_reads_do_not_hide_a_long_target(self):
        """Almost every real read has an indel of a few bases somewhere in a long interval."""
        # [110,170), 60 bases. Reads start at 10.
        cases = {
            "200M": "continuous",
            "120M1I80M": "continuous",
            "110M1D10M2D20M1I60M": "continuous",
            "120M19D61M": "continuous",
            "120M20D60M": "other",
            "120M20I80M": "complex",
            "100M60D40M": "exact",
            "100M3I60D40M": "exact",
            "100M20I60D40M": "complex",
            "100M3D2M55D40M": "other",
            # The aligner can also cut a deletion in pieces.
            "100M15D5M15D65M": "complex",
        }
        path = self.synthetic([dict(cigar=c) for c in cases])
        for region in ((101, 200), (1, 400)):
            pile = extract(path, "syn", *region, deletion="111-170")
            self.assertEqual({r["cigar"]: r["target_class"] for r in pile["rows"]}, cases)
        # The rule needs a target of at least 40 bases.
        short = extract(self.synthetic([dict(cigar="120M1I80M")]), "syn", 101, 200, deletion="111-149")
        self.assertEqual(short["rows"][0]["target_class"], "complex")

    def test_one_base_target_has_two_insertion_boundaries(self):
        path = self.synthetic(
            [dict(cigar=c) for c in ("5M1I1D5M", "5M1D1I5M", "5M1I6M", "6M1I5M", "5M1D5M", "11M")]
        )
        for anchor, category in ((0, "complex"), (1, "unanchored")):
            pile = extract(path, "syn", 16, 16, deletion="16-16", anchor=anchor)
            counts = pile["analysis"]["target"]["total"]
            self.assertEqual((counts[category], counts["exact"], counts["continuous"]), (4, 1, 1))
            self.assertEqual(pile["coverage"], [3])

    def test_only_positive_soft_clip_projections_enter_the_sampling_audit(self):
        path = self.synthetic(
            [dict(start=100, cigar="50M")]
            + 2 * [dict(start=100, cigar=c, hp=0) for c in ("50S50M", "50M50S")]
        )
        inspection = InspectionRows()
        tight = extract(path, "syn", 101, 150, unphased=0, inspection=inspection)
        clips = tight["analysis"]["clips"]
        self.assertEqual([(c["after"], c["count"]) for c in clips], [(100, 2), (150, 2)])
        self.assertEqual(tight["analysis"]["sampling"]["flags"], [])
        self.assertFalse(any(r["audit_events"] or r["clips"] for r in inspection.finish(tight)))

        for marks in (True, False):
            wide = extract(path, "syn", 100, 151, unphased=0, clips=marks)
            self.assertEqual(wide["analysis"]["clips"], clips)
            flags = wide["analysis"]["sampling"]["flags"]
            self.assertEqual(
                {(f["kind"], f["side"], f["full"]) for f in flags}, {("S", "left", 2), ("S", "right", 2)}
            )

        # A linked view crops the parent sample. Direct queries only fetch
        # reference-overlapping reads, even if an S projects into the window.
        settings = Settings(region="syn:90-160")
        parent = extract(path, "syn", 90, 160)
        self.assertEqual(sum(bool(r["clips"]) for r in parent["rows"]), 4)
        zoom = prepare_panel(settings, parent, zoom="syn:101-150")
        self.assertFalse(any(r["clips"] for r in zoom.pile["rows"]))
        self.assertEqual(zoom.pile["analysis"], parent["analysis"])
        for start, end in ((90, 100), (151, 160)):
            linked = prepare_panel(settings, parent, zoom=f"syn:{start}-{end}")
            self.assertEqual(sum(bool(r["clips"]) for r in linked.pile["rows"]), 2)
            self.assertFalse(any(linked.pile["coverage"]))
            with self.assertRaisesRegex(ValueError, "No eligible"):
                extract(path, "syn", start, end)

    def test_probes_require_callable_bases_and_counts_reconcile(self):
        path = self.synthetic(
            [
                dict(cigar="5M3D7M"),
                dict(cigar="5M3N7M"),
                dict(quality=1),
                dict(cigar="2M"),
                dict(seq="A" * 5 + "G" + "A" * 24, flag=16),
                dict(seq="A" * 5 + "N" + "A" * 24),
                dict(cigar="12M", start=14),
            ]
        )
        pile = extract(path, "syn", 11, 31, probes="14, 16", min_baseq=10, mismatches=False)
        analysis = pile["analysis"]
        reversed_pair = extract(path, "syn", 11, 31, probes="16,14", min_baseq=10, mismatches=False)
        self.assertEqual(analysis["pairs"], reversed_pair["analysis"]["pairs"])
        self.assertEqual(
            analysis["pairs"][0],
            dict(left=14, right=16, both=1, left_only=3, right_only=1, neither=2, bases={"AG": 1}),
        )
        self.assertEqual(
            analysis["probes"][1]["total"], dict(A=1, C=0, G=1, T=0, D=1, N=1, uncallable=2, outside=1)
        )
        self.assertNotIn("synthetic_secret_", json.dumps(pile))
        self.assertNotIn("5001", json.dumps(pile))

    def test_ps_separation_and_coverage(self):
        pile = extract(DATA / "demo.bam", "syn1", 1001, 3096, probes="1157,3052")
        self.assertTrue(pile["multiple_ps"])
        self.assertEqual(pile["analysis"]["pairs"][0]["both"], 0)
        self.assertEqual([x["ps"] for x in pile["analysis"]["phase_sets"]], ["P1", "P2"])
        self.assertEqual([r["ps"] for r in pile["rows"]], sorted(r["ps"] for r in pile["rows"]))
        self.assertEqual(pile["coverage"], list(map(sum, zip(*pile["coverage_hp"].values()))))
        self.assertEqual(pile["coverage_hp"]["1"][219], 42)
        self.assertEqual(pile["coverage_hp"]["2"][219], 120)

    def test_distinct_omissions_and_histograms_for_hidden_marks(self):
        bam = self.synthetic(
            [
                dict(cigar="5S8M6I3M7S", flag=16),
                dict(flag=1024),
                dict(flag=512),
                dict(mapq=255),
                dict(flag=512 + 1024),
            ]
        )
        p = extract(
            bam,
            "syn",
            1,
            100,
            min_clip=5,
            insertions=False,
            clips=False,
            exclude_duplicates=True,
            exclude_mapq255=True,
            exclude_qcfail=True,
        )
        self.assertEqual(p["excluded"]["duplicate"], 2)
        self.assertEqual(p["excluded"]["qcfail"], 1)
        self.assertEqual(p["excluded"]["mapq255"], 1)
        self.assertEqual(p["analysis"]["qc"]["eligible"], 1)
        self.assertEqual(p["analysis"]["qc"]["reverse"], 1)
        self.assertEqual(p["analysis"]["insertions"][0]["after"], 18)
        self.assertEqual(p["rows"][0]["ins"], [])
        self.assertEqual([c["side"] for c in p["analysis"]["clips"]], ["left", "right"])
        self.assertEqual(p["rows"][0]["clips"], [])

    def test_haplotag_exclusion_recomputes_real_attributions(self):
        s = Settings(phase="whatshap", region="syn1:5001-5420", probes="5291", exclude_target=True)
        result, meta = haplotag(
            DATA / "untagged.bam",
            DATA / "variants.vcf",
            DATA / "reference.fa",
            s.region,
            self.folder,
            **s.phase_options(),
        )
        self.assertEqual(meta["markers"], 2)
        self.assertEqual(meta["excluded_markers"], 1)
        self.assertEqual(
            meta["comparison"],
            dict(status="compared", same=120, lost=120, gained=0, unassigned=0, switched=0),
        )
        # The clipped HP2 reads overlap no other marker.
        self.assertEqual(extract(result, *s.validate())["available"], {"1": 120, "2": 0, "0": 120})
        vcf = self.folder / "one.vcf"
        lines = (DATA / "variants.vcf").read_text().splitlines()
        vcf.write_text("".join(line + "\n" for line in lines if line.startswith("#") or "\t5291\t" in line))
        with self.assertRaisesRegex(ValueError, "Cannot evaluate"):
            haplotag(
                DATA / "untagged.bam",
                vcf,
                DATA / "reference.fa",
                s.region,
                self.folder,
                **s.phase_options(),
            )

    def test_coordinates_and_settings(self):
        self.assertEqual(region_parts("syn1:1 111 – 1,777"), ("syn1", 1111, 1777))
        options = dict(region="syn1:1-100")
        for params in (
            dict(probes="0"),
            dict(probes="4,4"),
            dict(probes="101"),
            dict(tolerance=-1),
            dict(font_pt=3),
            dict(depth_max=0),
            dict(phase="whatshap", exclude_target=True),
            dict(exclude_target=True, probes="22"),
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                Settings(**params, **options).validate()
        self.assertEqual(Settings(font_pt=4.5, **options).validate(), ("syn1", 1, 100))
