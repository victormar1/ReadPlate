"""Check README badge claims offline, including in an unpacked application kit."""

import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

from readplate import __version__
from tools.repo_check import check

ROOT = Path(__file__).resolve().parents[1]


class BadgeTest(unittest.TestCase):
    def test_badges_match_the_release_and_workflow(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        repo = re.search(r'^repository-code: "([^"]+)"$', citation, re.M)[1]
        workflow = f"{repo}/actions/workflows/ci.yml"
        self.assertTrue((ROOT / ".github/workflows/ci.yml").is_file())
        self.assertIn(f"]({workflow}/badge.svg?branch=main)]({workflow})", readme)
        tag = f"v{__version__}"
        self.assertIn(f"](docs/badges/version.svg)]({repo}/tree/{tag})", readme)

        for page in ("README.md", "docs/installation.md", "docs/prise-en-main.md"):
            with self.subTest(page=page):
                body = (ROOT / page).read_text(encoding="utf-8")
                links = re.findall(r"\]\(([^)]+/archive/refs/tags/[^)]+)\)", body)
                self.assertEqual(links, [f"{repo}/archive/refs/tags/{tag}.zip"])
        install = (ROOT / "docs/installation.md").read_text(encoding="utf-8")
        self.assertEqual(install.count(f"git clone --branch {tag} {repo}.git"), 2)

        for name in ("version", "cli", "hg002"):
            path = f"docs/badges/{name}.svg"
            data = (ROOT / path).read_bytes()
            check(path, data)
            svg = ElementTree.fromstring(data)
            self.assertIn(f"![{svg.attrib['aria-label']}]({path})", readme)
            labels = [node.text for node in svg.findall(".//{*}text")]
            if name == "version":
                self.assertEqual(labels, ["Release", tag])
            if name == "hg002":
                report = re.search(r"hg002\.svg\)\]\(([^)#]+)", readme)[1]
                self.assertIn("600 SVGs", (ROOT / report).read_text(encoding="utf-8"))
                self.assertEqual(labels, ["HG002", "600 SVGs checked"])

        with self.assertRaises(ValueError):
            check("docs/badges/figure.svg", b"")
