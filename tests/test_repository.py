"""Synthetic example integrity, licence metadata and the pinned public studies."""

import csv
import hashlib
import re
import struct
import unittest
import zlib

from readplate.examples import ROOT
from tools.repo_check import ATLAS, ATLAS_FILES, HG002, check, check_text, locked_examples, verify_example

LEAK = "D:" + r"\Someone\study\sample.bam"


def png(*chunks):
    body = b"\x89PNG\r\n\x1a\n"
    for kind, data in (*chunks, (b"IEND", b"")):
        body += struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return body


class RepositoryTest(unittest.TestCase):
    @unittest.skipUnless((ROOT / "validation").is_dir(), "public studies are excluded from kits")
    def test_atlas_counts_and_illustrations(self):
        atlas = ROOT / "validation" / "atlas"
        with (atlas / "targets.tsv").open(encoding="utf-8", newline="") as stream:
            targets = list(csv.DictReader(stream, delimiter="\t"))
        with (atlas / "results.tsv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(len(targets), 18)
        self.assertEqual(len({t["region"] for t in targets}), 17)
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({(r["plate"], r["panel"]) for r in rows}), 100)
        self.assertEqual(len({r["plate"] for r in rows}), 10)
        for target in targets:
            members = [r for r in rows if r["id"] == target["id"]]
            expected = 10 if target["study"] == "vienna" else 2
            self.assertEqual(len(members), expected)
            self.assertEqual(len({r["sample"] for r in members}), expected)
            for r in members:
                self.assertEqual((r["region"], r["operation"]), (target["region"], target["op"]))
                self.assertIn(f"validation/atlas/{r['plate']}.pdf", ATLAS)
                self.assertLessEqual(int(r["shown_with_op"]), min(int(r["shown"]), int(r["with_op"])))
                self.assertLessEqual(max(int(r["shown"]), int(r["with_op"])), int(r["eligible"]))
        columns = "eligible shown positions blocks insertion_marks skip_bridges".split()
        totals = [sum(int(row[k]) for row in rows) for k in columns]
        self.assertEqual(totals, [35636, 4026, 464636, 68119, 1212, 4040])
        doc = (ROOT / "docs" / "validation.md").read_text(encoding="utf-8")
        self.assertIn("| **100** | " + " | ".join(f"**{n:,}**" for n in totals) + " |", doc)

    def test_denies_private_payloads(self):
        for path in (
            "other.bam",
            ".private/name.py",
            "results/report.json",
            "examples/data/other.bam",
            "studio/preview.png",
            "examples/data/demo.bam",
            "docs/unapproved.txt",
            ".github/workflows/publish.yml",
            ".github/workflows/ci.yml.bak",
            "docs/LICENSE",
            "LICENSE.txt",
            "docs/.zenodo.json",
            "dependabot.yml",
            "studio/notes.fr.txt",
            "GuideXtxt",
            "validation/hg002/data/ont.bam",
            "validation/hg002/expanded/ont.bam",
            "validation/hg002/expanded/other.tsv",
            "validation/hg002/chr20.fa",
            "validation/hg002/another.pdf",
            "validation/hg002/standard/plate.svg",
            "validation/hg002/panels.json",
            "validation/other/results.tsv",
            "validation/atlas/data/ont.bam",
            "validation/atlas/HG00513.hg38.cram",
            "validation/atlas/other.pdf",
            "validation/atlas/overview.svg",
            "validation/atlas/plate.json",
            "validation/atlas/extra.tsv",
            "validation/atlas/extra.py",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                check(path, b"dummy")
        with self.assertRaises(ValueError):
            check("README.md", ("github_pat_" + "x" * 55).encode())
        with self.assertRaises(ValueError):
            check("Guide.txt", ("C:" + "/Users/" + "EXAMPLE/private").encode())
        with self.assertRaises(SyntaxError):
            check("test.py", b"if !\n")

    def test_release_metadata_files_are_accepted(self):
        for path in ("LICENSE", ".zenodo.json", ".github/dependabot.yml"):
            with self.subTest(path=path):
                check(path, b"Synthetic content\n")

    def test_license_and_citation_agree(self):
        # SHA-256 of https://www.gnu.org/licenses/gpl-3.0.txt.
        self.assertEqual(
            hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest(),
            "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
        )
        citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        self.assertIn("\nlicense: GPL-3.0-or-later\n", citation)
        self.assertRegex(citation, r'(?m)^  - family-names: "Marin"\n    given-names: "Victor"$')
        orcid = re.search(r'(?m)^    orcid: "https://orcid\.org/((?:\d{4}-){3}\d{3}[\dX])"$', citation)[1]
        total = 0
        for digit in orcid.replace("-", "")[:-1]:
            total = (total + int(digit)) * 2
        self.assertEqual(orcid[-1], "0123456789X"[(12 - total % 11) % 11])
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in ("GPL-3.0-or-later", "](LICENSE)", "Victor Marin", orcid):
            self.assertIn(text, readme)

    def test_private_paths_addresses_and_cloud_keys(self):
        for text in (
            LEAK,
            LEAK.replace("\\", "/").lower(),
            "file:///" + LEAK.replace("Someone", "Some one"),
            "/mnt/" + "d/Someone/study/sample.bam",
            "/mnt/c/" + "Users/someone",
            "contact someone" + "@hospital.org",
            "AK" + "IA" + "A1" * 8,
            "AI" + "za" + "x" * 35,
            "sk-" + "ant-api03-" + "x" * 40,
            "xox" + "b-1234567890-abcdef",
            "AccountKey" + "=" + "x" * 44,
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "potential private"):
                check_text(text)
        for text in (
            "https://github.com/example/readplate and doi:10.1101/085050",
            "Author ReadPlate contributors <readplate@localhost>",
            "Merged by GitHub <noreply@github.com>, 1+name@users.noreply.github.com",
            "someone@example.org, reads@example.invalid and git@github.com:example/readplate.git",
            r"examples\del64 and .\ReadPlate.cmd",
        ):
            with self.subTest(text=text):
                check_text(text)

    def test_metadata_inside_figures_is_checked(self):
        body = LEAK.encode("latin-1")
        name = "examples/del4/figure"
        check(name + ".png", png((b"tEXt", b"Software\0ReadPlate"), (b"IDAT", body)))
        for chunk in (
            (b"tEXt", b"Comment\0" + body),
            (b"zTXt", b"Comment\0\0" + zlib.compress(body)),
            (b"iTXt", b"Comment\0\0\0\0\0" + body),
            (b"iTXt", b"Comment\0\1\0\0\0" + zlib.compress(body)),
            (b"eXIf", b"MM\0*" + body),
        ):
            with self.subTest(chunk=chunk[0]), self.assertRaisesRegex(ValueError, "potential private"):
                check(name + ".png", png(chunk))
        with self.assertRaisesRegex(ValueError, "PNG"):
            check(name + ".png", png((b"tEXt", b"Software\0ReadPlate"))[:-9])

        xmp = b"<< /Type /Metadata /Length 1 >>\nstream\n%s\nendstream"
        packed = zlib.compress(b"1 0 << /Title (" + body.replace(b"\\", b"\\\\") + b") >>")
        page = b"<< /Length 1 >>\nstream\n" + body + b"\nendstream"
        check(name + ".pdf", b"%PDF-1.4\n<< /Creator (ReadPlate) >>\n" + page)
        for info in (
            b"<< /Title (" + body.replace(b"\\", b"\\\\") + b") >>",
            b"<< /Author (\xfe\xff" + LEAK.encode("utf-16-be") + b") >>",
            b"<< /Author <FEFF" + LEAK.encode("utf-16-be").hex().encode() + b"> >>",
            xmp % body,
            b"<< /Type /ObjStm /Filter /FlateDecode >>\nstream\n" + packed + b"\nendstream",
        ):
            with self.subTest(info=info[:30]), self.assertRaisesRegex(ValueError, "potential private"):
                check(name + ".pdf", b"%PDF-1.4\n" + info)

    def test_binary_examples_are_pinned(self):
        hashes = locked_examples((ROOT / "examples.lock").read_bytes())
        self.assertEqual(len(hashes), 50)
        path = "examples/del64/figure.pdf"
        verify_example(path, (ROOT / path).read_bytes(), hashes)
        with self.assertRaises(ValueError):
            verify_example(path, b"not the synthetic PDF", hashes)
        with self.assertRaises(ValueError):
            locked_examples(b"")

    def test_only_reviewed_public_files_are_accepted(self):
        self.assertEqual(len(HG002), 11)
        for name in HG002:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unapproved HG002"):
                check(name, b"other content under an approved name")
        self.assertEqual(len(ATLAS), 18)
        for name in ATLAS:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unapproved atlas"):
                check(name, b"other content under an approved name")
        # Application ZIPs deliberately omit the studies and their verifiers.
        if (ROOT / "validation").exists() or (ROOT / ".git").exists():
            for name in HG002.keys() | ATLAS_FILES:
                check(name, (ROOT / name).read_bytes())
