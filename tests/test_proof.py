"""Verify exported files and detect isolated, synthetic export defects."""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from readplate.engine import RUNTIME
from readplate.proof import inspect_exports

os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")
from readplate.render import Figure, save_figure, style


class ProofTest(unittest.TestCase):
    formats = ("svg", "png", "pdf")

    def setUp(self):
        RUNTIME.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=RUNTIME, prefix="proof-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def render(self, label=True):
        with style():
            fig = Figure(figsize=(3, 1))
            ax = fig.add_axes((0, 0, 1, 1))
            ax.set_axis_off()
            ax.plot([0.1, 0.9], [0.5, 0.5])
            if label:
                fig.text(0.2, 0.75, "Synthetic reads")
            save_figure(fig, self.root, "panel", self.formats, 150)

    def inspect(self, formats=None, width=76.2):
        return inspect_exports(self.root, "panel", width, 25.4, 150, formats or self.formats)

    def test_editable_vectors_and_optional_labels(self):
        for label in (True, False):
            self.render(label)
            report = self.inspect()
            self.assertEqual(json.loads(json.dumps(report)), report)
            self.assertEqual(report["png"]["width_px"], 450)
            self.assertEqual(report["png"]["height_px"], 150)
            for fmt in ("pdf", "svg"):
                self.assertEqual(report[fmt]["width_mm"], 76.2)
                self.assertEqual(report[fmt]["images"], 0)
                self.assertGreater(report[fmt]["geometry"], 0)
                self.assertEqual(bool(report[fmt]["text"]), label)

    def test_dimensions_and_truncation(self):
        self.render()
        for fmt in self.formats:
            with self.subTest(fmt=fmt):
                with self.assertRaisesRegex(ValueError, fmt.upper()):
                    self.inspect(fmt, width=80)
                path = self.root / ("panel." + fmt)
                path.write_bytes(path.read_bytes()[:64])
                with self.assertRaisesRegex(ValueError, fmt.upper()):
                    self.inspect(fmt)
                path.unlink()
                with self.assertRaisesRegex(ValueError, fmt.upper()):
                    self.inspect(fmt)

    def test_png_tolerance_and_corrupt_data(self):
        path = self.root / "panel.png"
        for width in (449, 451):
            Image.new("RGB", (width, 150)).save(path)
            self.inspect("png")
        Image.new("RGB", (452, 150)).save(path)
        with self.assertRaisesRegex(ValueError, "pixels"):
            self.inspect("png")
        self.render()
        data = bytearray(path.read_bytes())
        path.write_bytes(data[:-1])
        with self.assertRaisesRegex(ValueError, "PNG"):
            self.inspect("png")
        data[data.index(b"IDAT") + 6] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "PNG"):
            self.inspect("png")

    def test_svg_external_content_and_images(self):
        self.render()
        path = self.root / "panel.svg"
        original = path.read_text()
        for extra in (
            '<image href="#a"/>',
            '<use xlink:href="other.svg#a"/>',
            '<style>@import "other.css"</style>',
            '<path style="fill:url(file:///pattern.svg#id)"/>',
            '<use href="data:image/png;base64,abc"/>',
        ):
            with self.subTest(extra=extra):
                path.write_text(original.replace("</svg>", extra + "</svg>"))
                with self.assertRaisesRegex(ValueError, "SVG"):
                    self.inspect("svg")

    def test_pdf_raster_and_compression(self):
        self.render()
        path = self.root / "panel.pdf"
        original = path.read_bytes()
        image = original.replace(b"/Type /Page ", b"/Type /Page /Subtype/Image ")
        damaged = re.sub(rb"(\bstream\n)..", rb"\1xx", original, count=1)
        for data in (image, damaged):
            self.assertNotEqual(data, original)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "PDF"):
                self.inspect("pdf")
