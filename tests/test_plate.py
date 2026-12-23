"""Synthetic-only integration checks for rendering, provenance and source isolation."""

import gzip
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import pysam
from PIL import Image

from readplate.engine import ROOT, RUNTIME, run
from readplate.examples import demo_job
from readplate.settings import Settings, region_parts
from readplate.sources import bed_features, local

os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")
from readplate.render import Figure, _continuous, _insertion_bounds, _site_bounds, _ticks


class PlateTest(unittest.TestCase):
    def setUp(self):
        RUNTIME.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=RUNTIME, prefix="test figure é ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.src = ROOT / "examples" / "data"

    def test_fresh_indexes_synthetic_phase_and_reproducibility(self):
        sources = self.work / "sources"
        sources.mkdir()
        job = demo_job("whatshap")
        for key in ("bam", "fasta", "vcf", "bed"):
            job[key] = shutil.copy(job[key], sources)
        before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in sources.iterdir()}
        out = self.work / "output"
        report = run(**job, out=out)
        self.assertEqual(report["bam_index"], "temporary .csi")
        self.assertEqual(report["fasta_index"], "temporary")
        self.assertEqual(report["available"], {"1": 120, "2": 120, "0": 0})
        self.assertEqual(report["phase"]["markers"], 2)
        self.assertEqual(
            before, {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in sources.iterdir()}
        )
        with self.assertRaisesRegex(ValueError, "exists"):
            run(**job, out=out)
        self.assertEqual(len(list(out.iterdir())), 9)
        for file in ("report.json", "methods.txt", "settings.json", "figure.svg", "sampling.tsv"):
            content = (out / file).read_text()
            for private in (str(sources), "SYNTHETIC", "sim0000", "untagged.bam"):
                self.assertNotIn(private, content)
        job = demo_job("del64")
        run(**job, out=self.work / "hp")
        for file in ("figure.pdf", "figure.png", "figure.svg", "depth.tsv"):
            self.assertEqual((out / file).read_bytes(), (self.work / "hp" / file).read_bytes())

    def test_only_annotate_vcf_never_assign_hp(self):
        job = demo_job("unphased")
        job["vcf"] = self.work / "v.vcf.gz"
        job["vcf"].write_bytes(gzip.compress((self.src / "variants.vcf").read_bytes()))
        result = run(**job, out=self.work / "site")
        self.assertEqual(result["available"], {"1": 0, "2": 0, "0": 240})
        self.assertEqual(result["vcf_sites_1based"], [5291])
        row = (self.work / "site" / "mismatches.tsv").read_text().splitlines()[1]
        self.assertEqual(row.split("\t"), ["syn1", "5291", "G", "120", "0", "120", "0"])
        self.assertGreater(result["sampled_events"]["clips"], 0)
        self.assertEqual(len((self.work / "site" / "depth.tsv").read_text().splitlines()), 421)

    def test_short_deletion_exact_bases_vector_and_png(self):
        job = demo_job("del4")
        out = self.work / "short"
        run(**job, out=out)
        data = (out / "depth.tsv").read_text().splitlines()
        self.assertEqual([int(row.split("\t")[-1]) for row in data[51:57]], [240, 120, 120, 120, 120, 240])
        svg = ET.parse(out / "figure.svg")
        self.assertFalse(svg.findall(".//{*}image"))
        self.assertTrue(svg.findall(".//{*}text"))
        self.assertNotIn(b"/Subtype /Image", (out / "figure.pdf").read_bytes())
        with Image.open(out / "figure.png") as png:
            self.assertGreater(png.width, 2100)
            self.assertAlmostEqual(png.info["dpi"][0], 600, delta=0.1)
        self.assertEqual(Settings.load(out / "settings.json"), Settings(**job["settings"]))

    def test_missing_bad_index_and_read_only_originals(self):
        bam = self.work / "broken-index.bam"
        shutil.copy(self.src / "demo.bam", bam)
        bai = Path(str(bam) + ".bai")
        bai.write_bytes(b"not an index")
        result = run(bam=bam, out=self.work / "noindex", settings=dict(region="syn1:1001-1360"))
        self.assertEqual(result["bam_index"], "temporary .csi")
        self.assertEqual(bai.read_bytes(), b"not an index")
        self.assertFalse(Path(str(bam) + ".csi").exists())
        self.assertEqual(result["mismatching_sites"], 0)

    def test_bad_regions_empty_input_and_no_source_overwrite(self):
        for value in ("syn1:0-123", "1:3-1", "1:1-100001", "abc", "syn1:-10-20"):
            with self.assertRaises(ValueError):
                region_parts(value)
        for region in ("bad:1-3", "syn1:5998-6001", "syn1:2000-2100"):
            with self.assertRaises(ValueError):
                run(bam=self.src / "demo.bam", out=self.work / "bad", settings={"region": region})
        self.assertFalse((self.work / "bad").exists())
        with self.assertRaises(ValueError):
            run(bam=self.src / "demo.bam", out=self.src / "demo.bam", settings={"region": "syn1:1-2"})
        for value in ("https://localhost/a", r"\\shared\test", "//shared/test"):
            with self.assertRaises(ValueError):
                local(value)
        self.assertEqual(local(r"examples\data\demo.bam"), self.src / "demo.bam")

    def test_unsorted_bam_and_bad_bed(self):
        bam = self.work / "unsorted.bam"
        with (
            pysam.AlignmentFile(self.src / "demo.bam") as src,
            pysam.AlignmentFile(bam, "wb", template=src) as dst,
        ):
            for read in reversed(list(src)):
                dst.write(read)
        with self.assertRaisesRegex(ValueError, "coordinate sorting"):
            run(bam=bam, out=self.work / "bad", settings={"region": "syn1:1001-1360"})
        self.assertFalse(Path(str(bam) + ".csi").exists())
        bed = self.work / "bad.bed"
        bed.write_text("syn1\t50\t10\n")
        with self.assertRaisesRegex(ValueError, "BED"):
            bed_features(bed, "syn1", 1, 100)

    def test_marks_ticks_and_gaps(self):
        self.assertEqual(_continuous([[1, 2], [2, 5], [5, 7], [8, 11]]), [[1, 7], [8, 11]])
        self.assertEqual(list(_insertion_bounds(50, [[0, 50], [52, 1002]], 1.5)), [(48.5, 50)])
        sites = [{"pos0": x} for x in (100, 101, 110)]
        bounds = _site_bounds(sites, 0, 1000, [0, 102, 109, 111, 1000])
        self.assertEqual(bounds[100][1], bounds[101][0])
        self.assertEqual(bounds[101][1], 102)
        self.assertEqual(bounds[110], (109, 111))
        ax = Figure().subplots()
        _ticks(ax, 137000167, 137000606, 238, 8, None)
        self.assertGreaterEqual(len(ax.get_xticks()), 2)

    def test_bed_and_single_base(self):
        bed = self.work / "intervals.bed"
        bed.write_text("syn1\t100\t102\tA\nsyn1\t102\t105\tB\n")
        self.assertEqual(bed_features(bed, "syn1", 102, 102), [(101, 102, "A")])
        stats = run(
            bam=self.src / "demo.bam", out=self.work / "base", settings={"region": "syn1:3052-3052"}
        )
        self.assertEqual(stats["max_depth"], 120)
        self.assertEqual(stats["available"]["2"], 120)
