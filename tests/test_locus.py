"""Verify annotation search and coordinate conversion without a GUI or network."""

import gzip
import tempfile
import unittest
from pathlib import Path
from threading import Event

from readplate.examples import ROOT
from studio.locus import find_loci, locus_selection


class LocusTests(unittest.TestCase):
    def setUp(self):
        directory = ROOT / ".runtime"
        directory.mkdir(exist_ok=True)
        task = tempfile.TemporaryDirectory(dir=directory)
        self.addCleanup(task.cleanup)
        self.work = Path(task.name)

    def test_bed_zero_start_and_margin(self):
        path = self.work / "small.bed"
        path.write_text("# synthetic\nsyn\t0\t2\tEarly\nsyn\t99\t109\tLate\n")
        (hit,) = find_loci(path, "eaRLY")
        self.assertEqual(
            locus_selection(path, hit, 3), dict(region="syn:1-5", deletion="", probes="", bed=str(path))
        )
        self.assertEqual(len(find_loci(path, limit=1)), 1)
        stop = Event()
        stop.set()
        self.assertEqual(find_loci(path, stop=stop), [])
        path.write_text("syn\t2\t1\n")
        with self.assertRaisesRegex(ValueError, "line 1"):
            find_loci(path)

    def test_vcf_anchor_symbolic_and_multiallelic(self):
        path = self.work / "s.vcf.gz"
        lines = [
            "syn\t55\t.\tAGT\tA\t60\tPASS\t.",
            "syn\t60\t.\tG\tT\t60\t.\t.",
            "syn\t70\t.\tG\t<DEL>\t60\tPASS\tEND=112",
            "syn\t80\t.\tAGG\tA,T\t60\tPASS\t.",
            "syn\t90\t.\tAGG\tA\t60\tREJECT\t.",
        ]
        path.write_bytes(gzip.compress("\n".join(lines).encode()))
        before = path.read_bytes()
        hit, snp, symbolic, multi = find_loci(path)
        self.assertEqual(
            locus_selection(path, hit, 1),
            dict(region="syn:54-58", deletion="56-57", probes="", vcf=str(path)),
        )
        self.assertEqual(snp.probes, "60")
        self.assertEqual(symbolic.region(), "syn:70-70")
        for item in (snp, symbolic, multi):
            self.assertEqual(item.deletion, "")
        self.assertEqual(path.read_bytes(), before)

    def test_gtf_transcript_isolated_and_minus_order(self):
        path = self.work / "s.gtf"
        data = (
            'syn\t.\texon\t41\t50\t.\t-\t.\tgene_name "DEMO"; transcript_id "t1";\n'
            'syn\t.\texon\t91\t92\t.\t-\t.\tgene_name "DEMO"; transcript_id "t2";\n'
            'syn\t.\texon\t75\t82\t.\t-\t.\tgene_name "DEMO"; transcript_id "t1";\n'
        )
        path.write_text(data, encoding="utf-8")
        (transcript,) = find_loci(path, "demo t1")
        self.assertEqual(transcript.region(), "syn:41-82")
        output = self.work / "private"
        result = locus_selection(path, transcript, 0, exon=0, folder=output)
        self.assertEqual(result["region"], "syn:75-82")
        track = Path(result["bed"])
        self.assertEqual(track.read_text(), "syn\t40\t50\tEx2\nsyn\t74\t82\tEx1\n")
        self.assertEqual(locus_selection(path, transcript, 0, exon=0, folder=output), result)
        track.write_text("not the generated track")
        with self.assertRaisesRegex(ValueError, "Overwrite refused"):
            locus_selection(path, transcript, 0, exon=0, folder=output)
        self.assertEqual(track.read_text(), "not the generated track")
        self.assertEqual(path.read_text(encoding="utf-8"), data)

    def test_gff3_resolves_out_of_order_parents_and_shared_exons(self):
        path = self.work / "s.gff3.gz"
        data = (
            "##gff-version 3\n"
            "syn\t.\texon\t1\t10\t.\t+\t.\tParent=tx1,tx2\n"
            "syn\t.\texon\t20\t40\t.\t+\t.\tParent=tx1\n"
            "syn\t.\texon\t150000\t150008\t.\t+\t.\tParent=tx2\n"
            "syn\t.\tmRNA\t1\t40\t.\t+\t.\tID=tx1;Parent=g01\n"
            "syn\t.\tmRNA\t1\t150008\t.\t+\t.\tID=tx2;Parent=g01\n"
            "syn\t.\tgene\t1\t150008\t.\t+\t.\tID=g01;Name=Synth%20gene\n"
            "##FASTA\n>syn\nAAA\n"
        )
        path.write_bytes(gzip.compress(data.encode()))
        one, two = find_loci(path, "Synth gene")
        self.assertEqual(one.exons, ((1, 10), (20, 40)))
        self.assertEqual(two.exons, ((1, 10), (150000, 150008)))
        with self.assertRaisesRegex(ValueError, "too wide"):
            two.region()
        self.assertEqual(two.region(1, 1), "syn:149999-150009")

    def test_reject_remote_without_opening_it(self):
        for path in ("https://example.invalid/s.bed", r"\\invalid\share\s.bed"):
            with self.assertRaisesRegex(ValueError, "local disk"):
                find_loci(path)
