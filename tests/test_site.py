"""Check public URLs and static content without a browser or a network connection."""

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from tools.build_site import ROOT, write_site
from tools.site_pages import ORIGIN

ROUTES = {"/": "index.html", "/demo.html": "demo.html", "/guide/": "guide.html", "/fr/": "fr.html"}


class Head(HTMLParser):
    def __init__(self, src):
        super().__init__()
        self.alternates = {}
        self.canonicals = []
        self.meta = {}
        self.links = set()
        self.feed(src)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta":
            key = values.get("property", values.get("name"))
            self.meta[key] = values.get("content")
        if tag == "link" and values.get("rel") == "canonical":
            self.canonicals.append(values["href"])
        if tag == "link" and values.get("rel") == "alternate":
            self.alternates[values["hreflang"]] = values["href"]
        if tag == "a":
            self.links.add(values["href"])


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.site = Path(cls.folder.name) / "public"
        cls.app = (ROOT / "web/index.html").read_text(encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            write_site(cls.site, cls.app)
        cls.pages = {url: (cls.site / name).read_text(encoding="utf-8") for url, name in ROUTES.items()}

    def test_only_public_pages_and_reviewed_assets(self):
        self.assertEqual(
            {p.name for p in self.site.iterdir()},
            {*ROUTES.values(), "robots.txt", "sitemap.xml", "readplate.svg", "del64.png"},
        )
        self.assertEqual(
            (self.site / "del64.png").read_bytes(), (ROOT / "examples/del64/figure.png").read_bytes()
        )
        robots = (self.site / "robots.txt").read_text(encoding="utf-8")
        self.assertEqual(
            robots.splitlines(), ["User-agent: *", "Allow: /", f"Sitemap: {ORIGIN}/sitemap.xml"]
        )
        xml = ElementTree.parse(self.site / "sitemap.xml")
        self.assertCountEqual(
            [x.text for x in xml.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")],
            [ORIGIN + path for path in ROUTES],
        )

    def test_discovery_works_without_javascript(self):
        titles, descriptions = set(), set()
        for path, page in self.pages.items():
            with self.subTest(path=path):
                doc = Head(page)
                title = re.search(r"<title>(.*?)</title>", page).group(1)
                titles.add(title)
                descriptions.add(doc.meta["description"])
                self.assertEqual(doc.canonicals, [ORIGIN + path])
                self.assertEqual(doc.meta["robots"], "index,follow,max-image-preview:large")
                self.assertEqual(doc.meta["og:url"], ORIGIN + path)
                self.assertEqual(doc.meta["og:image"], ORIGIN + "/del64.png")
                data = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page)
                self.assertEqual(len(data), 1)
                graph = json.loads(data[0])["@graph"]
                self.assertEqual(graph[1]["url"], ORIGIN + path)
                self.assertEqual(graph[1]["description"], doc.meta["description"])
                self.assertEqual(graph[1]["inLanguage"], "fr" if path == "/fr/" else "en")
                self.assertFalse(
                    any(h.startswith("/") and h not in {*ROUTES, "/del64.png"} for h in doc.links)
                )
                if path in ("/guide/", "/fr/"):
                    self.assertEqual(
                        doc.alternates,
                        {"en": ORIGIN + "/guide/", "fr": ORIGIN + "/fr/", "x-default": ORIGIN + "/guide/"},
                    )
                    self.assertTrue({"/", "/demo.html"} <= doc.links)
                    self.assertNotIn("<script>", page)
                    self.assertIn("script-src 'none'", page)
                    self.assertIn("57D", page)
                else:
                    self.assertFalse(doc.alternates)
                    self.assertTrue({"/guide/", "/fr/"} <= doc.links)
                    self.assertIn("connect-src 'none'", page)
        self.assertEqual(len(titles), len(ROUTES))
        self.assertEqual(len(descriptions), len(ROUTES))

    def test_preserve_offline_files_and_pinned_scripts(self):
        self.assertIn("noindex,nofollow", self.app)
        demo = (ROOT / "docs/demo.html").read_text(encoding="utf-8")
        for path, original in [("/", self.app), ("/demo.html", demo)]:
            hosted = self.pages[path]
            self.assertEqual(hosted.count("<script>"), 1)
            self.assertTrue(hosted.partition("<script>")[2] == original.partition("<script>")[2])
            self.assertNotIn("noindex", hosted.partition("<script>")[0])
            self.assertNotIn("readplate.pubmatcher.fr", original)
