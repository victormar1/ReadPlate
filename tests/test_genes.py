"""Gene models from GTF and GFF3, from the file to the figure."""

import gzip
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.engine import run
from readplate.genes import MAX_LANES, gene_models
from readplate.render import gene_names
from readplate.settings import Settings
from tests.structural_data import HP1, records, write

# Two transcripts of GENE1 on the plus strand and one gene on the minus strand. 1-based inclusive.
GTF = """\
#!genome-build synthetic
synA\ttest\tgene\t1001\t9000\t.\t+\t.\tgene_id "G1"; gene_name "GENE1";
synA\ttest\ttranscript\t1001\t9000\t.\t+\t.\tgene_id "G1"; transcript_id "T1.2"; gene_name "GENE1"; tag "basic"; tag "MANE_Select";
synA\ttest\texon\t1001\t1200\t.\t+\t.\tgene_id "G1"; transcript_id "T1.2"; gene_name "GENE1";
synA\ttest\tCDS\t1101\t1200\t.\t+\t0\tgene_id "G1"; transcript_id "T1.2"; gene_name "GENE1";
synA\ttest\texon\t8001\t9000\t.\t+\t.\tgene_id "G1"; transcript_id "T1.2"; gene_name "GENE1";
synA\ttest\tCDS\t8001\t8100\t.\t+\t0\tgene_id "G1"; transcript_id "T1.2"; gene_name "GENE1";
synA\ttest\ttranscript\t1001\t9000\t.\t+\t.\tgene_id "G1"; transcript_id "T2.1"; gene_name "GENE1"; tag "basic";
synA\ttest\texon\t1001\t9000\t.\t+\t.\tgene_id "G1"; transcript_id "T2.1"; gene_name "GENE1";
synA\ttest\tCDS\t1001\t9000\t.\t+\t0\tgene_id "G1"; transcript_id "T2.1"; gene_name "GENE1";
synA\ttest\ttranscript\t5001\t6000\t.\t-\t.\tgene_id "G2"; transcript_id "T3.1"; gene_name "GENE2";
synA\ttest\texon\t5001\t6000\t.\t-\t.\tgene_id "G2"; transcript_id "T3.1"; gene_name "GENE2";
synB\ttest\ttranscript\t1001\t2000\t.\t+\t.\tgene_id "G3"; transcript_id "T4.1"; gene_name "GENE3";
synB\ttest\texon\t1001\t2000\t.\t+\t.\tgene_id "G3"; transcript_id "T4.1"; gene_name "GENE3";
"""

GFF = """\
##gff-version 3
synA\ttest\tgene\t1001\t9000\t.\t+\t.\tID=gene:G1;Name=GENE1
synA\ttest\tmRNA\t1001\t9000\t.\t+\t.\tID=transcript:T1;Parent=gene:G1;tag=Ensembl_canonical;transcript_id=T1
synA\ttest\texon\t1001\t1200\t.\t+\t.\tParent=transcript:T1
synA\ttest\texon\t8001\t9000\t.\t+\t.\tParent=transcript:T1
synA\ttest\tCDS\t1101\t1200\t.\t+\t0\tID=CDS:P1;Parent=transcript:T1
synA\ttest\tCDS\t8001\t8100\t.\t+\t0\tID=CDS:P1;Parent=transcript:T1
synA\ttest\tmRNA\t1001\t9000\t.\t+\t.\tID=transcript:T2;Parent=gene:G1;transcript_id=T2
synA\ttest\texon\t1001\t9000\t.\t+\t.\tParent=transcript:T2
"""


class GeneTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def file(self, text, name="genes.gtf"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path


class ModelTest(GeneTest):
    def test_the_curated_transcript_stands_for_its_gene(self):
        found, omitted = gene_models(self.file(GTF), "synA", 1001, 10000)
        self.assertEqual(omitted, 0)
        self.assertEqual(
            [(g["gene"], g["transcript"], g["strand"]) for g in found],
            [("GENE1", "T1.2", "+"), ("GENE2", "T3.1", "-")],
        )
        self.assertEqual(found[0]["exons"], [[1000, 1200], [8000, 9000]])
        self.assertEqual(found[0]["coding"], [[1100, 1200], [8000, 8100]])
        # They overlap, so each needs its own lane.
        self.assertEqual([g["lane"] for g in found], [0, 1])

    def test_gff3_gives_the_same_model(self):
        gtf, _ = gene_models(self.file(GTF), "synA", 1001, 4000)
        gff, _ = gene_models(self.file(GFF, "genes.gff3"), "synA", 1001, 4000)
        for key in ("gene", "strand", "start", "end", "exons", "coding", "lane"):
            self.assertEqual(gff[0][key], gtf[0][key], key)
        self.assertEqual(gff[0]["transcript"], "T1")

    def test_a_window_inside_an_intron_still_shows_the_gene(self):
        (gene,), _ = gene_models(self.file(GTF), "synA", 2001, 3000)
        self.assertEqual((gene["start"], gene["end"], gene["exons"]), (2000, 3000, []))

    def test_genes_or_transcripts_can_be_chosen(self):
        path = self.file(GTF)
        for names, expected in (
            ("gene2", ["T3.1"]),
            ("T2", ["T2.1"]),
            ("T1.2, T2.1", ["T1.2", "T2.1"]),
            ("GENE9", []),
        ):
            with self.subTest(names=names):
                found, _ = gene_models(path, "synA", 1001, 10000, names)
                self.assertEqual(sorted(g["transcript"] for g in found), expected)

    def test_compressed_and_indexed_files_agree(self):
        plain = gene_models(self.file(GTF), "synA", 1001, 10000)
        packed = self.root / "packed.gtf.gz"
        packed.write_bytes(gzip.compress(GTF.encode()))
        self.assertEqual(gene_models(packed, "synA", 1001, 10000), plain)
        lines = [line for line in GTF.splitlines(True) if not line.startswith("#")]
        lines.sort(key=lambda line: (line.split("\t")[0], int(line.split("\t")[3])))
        ordered = self.file("".join(lines), "sorted.gtf")
        indexed = self.root / "indexed.gtf.gz"
        pysam.tabix_compress(str(ordered), str(indexed))
        pysam.tabix_index(str(indexed), preset="gff")
        self.assertEqual(gene_models(indexed, "synA", 1001, 10000), plain)

    def test_crowded_windows_report_what_they_leave_out(self):
        text = "".join(
            f'synA\tt\texon\t{1001 + i}\t{5000 + i}\t.\t+\t.\tgene_id "N{i}"; transcript_id "N{i}.1";\n'
            for i in range(MAX_LANES + 3)
        )
        found, omitted = gene_models(self.file(text), "synA", 1001, 6000)
        self.assertEqual((len(found), omitted), (MAX_LANES, 3))

    def test_an_unreadable_file_is_refused(self):
        for text in ("synA\tonly\tthree\n", 'synA\tt\texon\tx\t5\t.\t+\t.\ttranscript_id "T";\n'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "GTF or GFF3"):
                gene_models(self.file(text), "synA", 1, 100)
        broken = self.root / "broken.gtf.gz"
        broken.write_bytes(gzip.compress(GTF.encode())[:60])
        with self.assertRaisesRegex(ValueError, "GTF or GFF3"):
            gene_models(broken, "synA", 1, 100)


class GeneTrackTest(GeneTest):
    def render(self, name, genes=None, **options):
        reads = [r for i in range(4) for r in records(f"r{i}", [("synA", 500 + i, 9500, "+")], tags=HP1)]
        bam = write(self.root / f"{name}.bam", reads)
        settings = dict(region="synA:1001-9000", dpi=150, **options)
        report = run(bam, self.root / name, settings, genes=genes)
        return report, (self.root / name / "figure.svg").read_text(encoding="utf-8")

    def test_names_on_one_lane_never_overlap(self):
        def gene(name, start, end, lane=0):
            return dict(gene=name, start=start, end=end, lane=lane)

        # A short gene at the edge, its long neighbour, a gene on another lane and one at the other edge.
        genes = [
            gene("LONG", 60, 700),
            gene("SHORT-AS1", 0, 20),
            gene("OTHER", 0, 90, 1),
            gene("LAST", 990, 1000),
        ]
        names, omitted = gene_names(genes, 10, 0, 1000, 1)
        self.assertEqual(omitted, 0)
        spans = {genes[i]["gene"]: (x, x + width) for i, x, width in names}
        self.assertEqual((spans["SHORT-AS1"][0], spans["OTHER"][0]), (0, 0))
        # The name moves along its own gene.
        self.assertGreater(spans["LONG"][0], spans["SHORT-AS1"][1])
        self.assertLess(spans["LONG"][0], 700)
        self.assertLessEqual(spans["LAST"][1], 1000)
        # Without room above its own gene, a name is left out and counted.
        tight = [gene("SHORT-AS1", 0, 20), gene("NEXT", 25, 45)]
        names, omitted = gene_names(tight, 10, 0, 1000, 1)
        self.assertEqual(([i for i, *_ in names], omitted), ([0], 1))

    def test_an_omitted_name_is_a_warning(self):
        text = "".join(
            f'synA\tt\texon\t{start}\t{start + 40}\t.\t+\t.\tgene_id "{name}"; transcript_id "{name}.1";\n'
            for name, start in (("LONGNAME-AS1", 3001), ("NEIGHBOUR", 3101))
        )
        report, svg = self.render("tight", self.file(text))
        self.assertIn(">LONGNAME-AS1<", svg)
        self.assertNotIn(">NEIGHBOUR<", svg)
        self.assertIn("1 gene name(s) omitted to avoid overlap.", report["warnings"])

    def test_the_track_is_drawn_named_and_described(self):
        report, svg = self.render("track", self.file(GTF))
        self.assertIn('id="panel-1-gene-exons"', svg)
        self.assertIn(">GENE1<", svg)
        self.assertIn(">GENE2<", svg)
        self.assertNotIn("GENE3", svg)
        self.assertEqual(
            report["genes"],
            [
                {"gene": "GENE1", "transcript": "T1.2", "strand": "+"},
                {"gene": "GENE2", "transcript": "T3.1", "strand": "-"},
            ],
        )
        self.assertEqual(report["preflight"]["fidelity"]["status"], "verified")
        methods = (self.root / "track/methods.txt").read_text(encoding="utf-8")
        self.assertIn("GENE1 (T1.2)", methods)
        self.assertIn("MANE Select", methods)

    def test_no_match_is_a_warning_and_a_choice_needs_a_file(self):
        report, svg = self.render("nothing", self.file(GTF), transcripts="GENE9")
        self.assertTrue(any("No matching gene model" in w for w in report["warnings"]))
        self.assertNotIn("gene-exons", svg)
        with self.assertRaisesRegex(ValueError, "GTF or GFF3"):
            self.render("missing", transcripts="GENE1")
        with self.assertRaisesRegex(ValueError, "200 characters"):
            Settings(region="synA:1-10", transcripts="A" * 201).validate()


if __name__ == "__main__":
    unittest.main()
