"""Keep the standalone demo consistent with its walkthrough and synthetic inputs."""

import base64
import hashlib
import json
import re
import unittest
from html.parser import HTMLParser

from tools.build_site import ROOT, hosted
from tools.demo_data import HTML, LOCUS, PREFIX, updated_html


class DemoDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.directives = {}
        self.external_sources = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("http-equiv") == "Content-Security-Policy":
            for directive in attributes["content"].split(";"):
                if directive.strip():
                    name, *values = directive.split()
                    self.directives[name] = values
        if "src" in attributes or "href" in attributes:
            self.external_sources.append(tag)


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = HTML.read_text(encoding="utf-8")

    def test_engine_version_synthetic_rows_and_annotations(self):
        self.assertTrue(
            self.src == updated_html(self.src),
            "Regenerate the synthetic examples with tools/demo_data.py",
        )

    def test_walkthrough_finds_four_omitted_57d_rows(self):
        cases, _ = json.JSONDecoder().raw_decode(self.src.split(PREFIX, 1)[1])
        self.assertEqual(len(cases), 5)
        example = cases[0]
        self.assertEqual((example["a"], example["b"], example["target"]), (1001, 1360, [1157, 1220]))
        rows = example["rows"]
        self.assertEqual(len(rows), 240)
        self.assertEqual(sum(bool(row[1]) for row in rows), 90)
        # Match a whole CIGAR operation, then check HP and display rank (zero means omitted).
        self.assertEqual([row[:2] for row in rows if re.search(r"(?<!\d)57D", row[4])], [[1, 0]] * 4)
        alerts = [a for a in example["flags"] if a["kind"] == "D" and a["length"] == 57]
        self.assertEqual(
            [(a["start"], a["end"], a["full"], a["selected"]) for a in alerts], [(1157, 1213, 4, 0)]
        )

    def test_clip_and_snp_markers_match_the_synthetic_rows(self):
        cases, _ = json.JSONDecoder().raw_decode(self.src.split(PREFIX, 1)[1])
        locus, _ = json.JSONDecoder().raw_decode(self.src.split(LOCUS, 1)[1])
        self.assertEqual((locus["clip"], locus["snp"], locus["gt"]), (5232, 5291, "0|1"))
        self.assertEqual(locus["exons"][0], [1067, 1119, "Ex1"])
        rows = cases[2]["rows"]
        clips = [end for row in rows for _, end in row[9]]
        self.assertEqual(max(clips, key=clips.count), locus["clip"])
        self.assertEqual({row[12] for row in rows}, {locus["ref"], locus["alt"]})
        self.assertEqual({row[0] for row in rows if row[12] == locus["alt"]}, {0, 2})

    def test_current_demo_and_installed_studio_are_distinct_in_both_languages(self):
        for label in ("Démo synthétique", "Synthetic demo", "Studio local", "Local Studio"):
            with self.subTest(label=label):
                self.assertTrue(label in self.src, f"Missing demo label: {label}")

    def test_hosted_web_keeps_the_offline_script_and_opens_the_demo_separately(self):
        template = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        page = hosted(template)
        self.assertIn('href="/demo.html" target="_blank" rel="noopener noreferrer"', page)
        self.assertIn('data-do="open" class="primary">Open your files</button>', page)
        self.assertNotIn("/demo.html", template)
        self.assertEqual(page.partition("<script>")[2], template.partition("<script>")[2])
        self.assertEqual(
            page.partition("<style>")[2].partition("</style>")[0],
            template.partition("<style>")[2].partition("</style>")[0],
        )
        doc = DemoDocument()
        doc.feed(page)
        self.assertEqual(doc.directives["connect-src"], ["'none'"])
        self.assertEqual(doc.directives["worker-src"], ["blob:"])

    def test_document_is_self_contained(self):
        doc = DemoDocument()
        doc.feed(self.src)
        doc.close()
        self.assertEqual(doc.external_sources, [])
        for directive in ("default-src", "connect-src", "base-uri", "form-action"):
            self.assertEqual(doc.directives[directive], ["'none'"])
        scripts = re.findall(r"<script>(.*?)</script>", self.src, re.DOTALL)
        self.assertEqual(len(scripts), 1)
        digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode("ascii")
        self.assertEqual(doc.directives["script-src"], [f"'sha256-{digest}'"])
        self.assertEqual(doc.directives["script-src-attr"], ["'none'"])
        self.assertIsNone(re.search(r"\son[a-z]+\s*=", self.src, re.I))
        self.assertEqual(doc.directives["style-src"], ["'unsafe-inline'"])
        self.assertEqual(doc.directives["font-src"], ["data:"])
        self.assertCountEqual(doc.directives["img-src"], ["data:", "blob:"])

    def test_demo_has_no_file_import_or_persistent_storage(self):
        # Controls are generated by inline JavaScript, outside HTMLParser's start tags.
        self.assertIsNone(re.search(r"""\btype\s*=\s*["']?file\b""", self.src, re.I))
        for api in (
            "showOpenFilePicker",
            "showDirectoryPicker",
            "localStorage",
            "sessionStorage",
            "indexedDB",
        ):
            with self.subTest(api=api):
                self.assertIsNone(re.search(rf"\b{api}\b", self.src))
