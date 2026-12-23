"""Exercise the installed Windows launcher or Linux engine with synthetic files only."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from readplate import __version__

CLI = [ROOT / "ReadPlate.cmd"] if os.name == "nt" else [ROOT / ".venv/bin/python", "-m", "readplate"]
FILES = {
    "figure.pdf",
    "figure.svg",
    "figure.png",
    "report.json",
    "methods.txt",
    "settings.json",
    "depth.tsv",
    "mismatches.tsv",
    "sampling.tsv",
}


class CliFlow(unittest.TestCase):
    def invoke(self, *args, status=0):
        result = subprocess.run(
            [*CLI, *args], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=120
        )
        self.assertEqual(result.returncode, status, f"Unexpected exit status for {args[0]}")
        return result.stdout

    def response(self, *args, status=0):
        reply = json.loads(self.invoke(*args, "--json", status=status))
        self.assertIs(reply["ok"], status == 0)
        if status:
            self.assertTrue(reply["code"] and reply["error"])
        return reply

    def test_synthetic_replay(self):
        self.assertEqual(self.invoke("--version").strip(), __version__.encode())
        help_text = self.invoke("--help")
        for launcher in (b".\\ReadPlate.cmd", b".venv/bin/python -m readplate"):
            self.assertIn(launcher + b" --demo del64 --out results/first-figure", help_text)
            self.assertIn(launcher + b" --verify results/first-figure --json", help_text)
        error = self.response("--invalid-synthetic-flag", status=1)
        self.assertIn("--help", error["error"])

        runtime = ROOT / ".runtime"
        runtime.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime, prefix="cli démo ") as tmp:
            original, replay = Path(tmp) / "panel A", Path(tmp) / "panel B"
            full = self.response("--demo", "del64", "--brief", "--all-reads", "--out", Path(tmp) / "full")
            self.assertEqual(set(full), {"ok", "out", "summary"})
            self.assertEqual(full["summary"]["eligible"], full["summary"]["shown"])
            self.assertEqual(self.response("--verify", full["out"])["report"]["status"], "matched")
            first = self.response("--demo", "del64", "--out", original)["report"]
            self.assertEqual(sum(first["available"].values()), 240)
            self.assertEqual(sum(first["shown"].values()), 90)
            self.assertEqual({p.name for p in original.iterdir()}, FILES)
            expected = {name: (original / name).read_bytes() for name in FILES}
            self.response("--demo", "del4", "--out", original, status=1)

            data = ROOT / "examples/data"
            second = self.response(
                "--config",
                original / "settings.json",
                "--bam",
                data / "demo.bam",
                "--bed",
                data / "exons.bed",
                "--fasta",
                data / "reference.fa",
                "--out",
                replay,
            )["report"]
            for key in ("available", "shown"):
                self.assertEqual(second[key], first[key])
            for folder in (original, replay):
                self.assertEqual({p.name for p in folder.iterdir()}, FILES)
                for name, body in expected.items():
                    self.assertTrue((folder / name).read_bytes() == body, f"Unexpected change in {name}")
                proof = self.response("--verify", folder)["report"]
                self.assertEqual(proof["status"], "matched")
                self.assertEqual(proof["panels"][0]["blocks"], 201)


if __name__ == "__main__":
    unittest.main()
