"""Verify the Qt catalogue and renderer-independent summaries without loading Qt."""

import ast
import json
import os
import subprocess
import sys
import unittest
from string import Formatter
from unittest.mock import patch

from readplate.examples import ROOT
from studio import language
from studio.analysis import analysis_html, event_row, fidelity_text


class DesktopLanguageTest(unittest.TestCase):
    def test_complete_catalogue_and_matching_fields(self):
        used = set()
        for path in (ROOT / "desktop.py", *(ROOT / "studio").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_bytes())):
                if not (
                    isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "ui"
                ):
                    continue
                with self.subTest(path=path.name, line=node.lineno):
                    self.assertIsInstance(node.args[0], ast.Constant)
                    key = node.args[0].value
                    used.add(key)
                    self.assertIn(key, language.FRENCH)
                    self.assertEqual(len(self.slots(key)), len(node.args) - 1)
                    self.assertEqual(self.slots(key), self.slots(language.FRENCH[key]))
        self.assertEqual(used, language.FRENCH.keys())

    @staticmethod
    def slots(template):
        return [(k, s, c) for _, k, s, c in Formatter().parse(template) if k is not None]

    def test_default_and_explicit_locale(self):
        for requested, expected in ((None, "en"), ("fr", "fr"), ("en", "en"), ("unknown", "en")):
            env = dict(os.environ)
            env.pop("READPLATE_LANG", None)
            if requested:
                env["READPLATE_LANG"] = requested
            result = subprocess.check_output(
                [sys.executable, "-B", "-c", "from studio.language import LANGUAGE; print(LANGUAGE)"],
                env=env,
                cwd=ROOT,
                text=True,
            )
            self.assertEqual(result.strip(), expected)

    def test_both_languages_keep_original_counts_and_omissions(self):
        report = json.loads((ROOT / "examples/del64/report.json").read_text(encoding="utf-8"))
        flag = next(f for f in report["analysis"]["sampling"]["flags"] if f.get("length") == 57)
        for lang, heading, phase, aligned, omitted in (
            ("en", "Before sampling", "Phase · BAM HP tags only", "201 aligned blocks", "Absent"),
            ("fr", "Avant tirage", "Phase · tags HP du BAM uniquement", "201 blocs alignés", "Absente"),
        ):
            with self.subTest(lang=lang), patch.object(language, "LANGUAGE", lang):
                summary = analysis_html(report)
                self.assertIn(heading, summary)
                self.assertIn(phase, summary)
                self.assertIn("78 / 120", summary)
                self.assertIn("32 / 45", summary)
                self.assertIn(aligned, fidelity_text([report]))
                self.assertEqual(event_row(flag)[2:], ["1157–1213", "4/120", "0/45", omitted])

    def test_cram_tags_are_named_in_both_languages(self):
        report = json.loads((ROOT / "examples/del64/report.json").read_text(encoding="utf-8"))
        report["phase"]["method"] = "CRAM HP tags only"
        for lang, phase in (("en", "CRAM HP tags only"), ("fr", "tags HP du CRAM uniquement")):
            with self.subTest(lang=lang), patch.object(language, "LANGUAGE", lang):
                self.assertIn("Phase · " + phase, analysis_html(report))

    def test_demo_warning_keeps_its_original_report(self):
        report = json.loads((ROOT / "examples/unphased/report.json").read_text(encoding="utf-8"))
        with patch.object(language, "LANGUAGE", "fr"):
            self.assertIn("Aucune phase attribuée", analysis_html(report))
        with patch.object(language, "LANGUAGE", "en"):
            self.assertIn("No phase assigned", analysis_html(report))
        self.assertIn("No phase assigned", " ".join(report["warnings"]))
