"""Replay each published synthetic preset from its BAM without updating the baseline."""

import tempfile
import unittest
from pathlib import Path

from readplate.engine import RUNTIME, run
from readplate.examples import DEMOS, ROOT, demo_job


class ReferencePanels(unittest.TestCase):
    def test_locked_panel_outputs(self):
        RUNTIME.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=RUNTIME) as temp:
            for name in DEMOS:
                with self.subTest(demo=name):
                    out = Path(temp) / name
                    run(**demo_job(name), out=out)
                    reference = ROOT / "examples" / name
                    expected = {p.name for p in reference.iterdir() if p.is_file()}
                    self.assertEqual({p.name for p in out.iterdir()}, expected)
                    for filename in sorted(expected):
                        # Avoid dumping large figures, tables or metadata into test logs.
                        self.assertTrue(
                            (out / filename).read_bytes() == (reference / filename).read_bytes(),
                            f"{name}/{filename} differs from the locked synthetic export",
                        )
