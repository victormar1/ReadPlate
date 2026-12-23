"""English CLI contract for help, presets and parser errors."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from dataclasses import fields
from unittest.mock import patch

from readplate.__main__ import _parser, cli, main
from readplate.settings import Settings


class CommandLineTest(unittest.TestCase):
    def test_help_covers_every_setting_and_coordinate_convention(self):
        help_text = " ".join(_parser().format_help().split())
        self.assertIn("1-based and inclusive", help_text)
        self.assertIn("0-based with an exclusive end", help_text)
        self.assertIn("before sampling", help_text)
        for field in fields(Settings):
            flag = field.name.replace("_", "-")
            self.assertIn("--" + flag, help_text)
            if field.type == "bool":
                self.assertIn("--no-" + flag, help_text)

    def test_overrides_preserve_demo_phase_and_explicit_zero(self):
        args = ["readplate", "--demo", "whatshap", "--mapq", "0", "--no-labels", "--depth-by-hp"]
        with patch.object(sys, "argv", args):
            settings = cli()["job"]["settings"]
        self.assertEqual(settings["phase"], "whatshap")
        self.assertFalse(settings["annotate_vcf"])
        self.assertEqual(settings["mapq"], 0)
        self.assertFalse(settings["labels"])
        self.assertTrue(settings["depth_by_hp"])

    def test_json_parser_error_is_actionable_without_echoing_input(self):
        output = io.StringIO()
        args = ["readplate", "--json", "--mapq", "synthetic-invalid-value"]
        with patch.object(sys, "argv", args), redirect_stdout(output):
            self.assertEqual(main(), 1)
        response = json.loads(output.getvalue())
        self.assertFalse(response["ok"])
        self.assertIn("Invalid arguments", response["error"])
        self.assertIn("--help", response["error"])
        self.assertNotIn(args[-1], output.getvalue())
