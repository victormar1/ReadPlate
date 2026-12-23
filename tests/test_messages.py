"""Check the English engine and its French desktop catalogue without starting Qt."""

import ast
import unittest
from contextvars import copy_context
from string import Formatter

from readplate.examples import ROOT
from readplate.messages import FRENCH, use_french
from readplate.settings import region_parts


class MessageTests(unittest.TestCase):
    def test_desktop_locale_is_scoped(self):
        def message():
            with self.assertRaises(ValueError) as caught:
                region_parts("syn1:1-100001")
            return str(caught.exception)

        desktop = copy_context()
        desktop.run(use_french)
        self.assertIn("trop large", desktop.run(message))
        self.assertIn("too wide", message())

    def test_all_messages_have_matching_placeholders(self):
        def slots(text):
            return [
                (name, spec, conv) for _, name, spec, conv in Formatter().parse(text) if name is not None
            ]

        used = set()
        for folder in ("readplate", "studio"):
            for path in (ROOT / folder).glob("*.py"):
                for node in ast.walk(ast.parse(path.read_bytes())):
                    if not (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "tr"
                    ):
                        continue
                    with self.subTest(path=path.name, line=node.lineno):
                        self.assertIsInstance(node.args[0], ast.Constant)
                        key = node.args[0].value
                        used.add(key)
                        self.assertIn(key, FRENCH)
                        self.assertEqual(len(slots(key)), len(node.args) - 1)
                        self.assertEqual(slots(key), slots(FRENCH[key]))
        self.assertEqual(used, set(FRENCH))
