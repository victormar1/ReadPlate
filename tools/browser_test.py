"""Run optional development-only browser checks with a local Chrome installation."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.build_site import write_site
from tools.web_dependencies import ROOT, TOOLS, prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-only", action="store_true", help="Only check the single-file Web app.")
    parser.add_argument(
        "--stress", action="store_true", help="Also generate and test a temporary 346 MB synthetic BAM."
    )
    parser.add_argument(
        "--install", action="store_true", help="Fetch the pinned browser and build dependencies first."
    )
    args = parser.parse_args()
    node, modules = prepare(args.install)
    env = {**os.environ, "NODE_PATH": str(modules)}
    env.setdefault("BROWSER_CHANNEL", "chrome")
    if not args.web_only:
        subprocess.run([node, "tests/web_flow.cjs"], cwd=ROOT, env=env, check=True)
    for suite in ("bam", "analysis", "plot"):
        subprocess.run([node, f"tests/web_{suite}.cjs"], cwd=ROOT, env=env, check=True)
    with tempfile.TemporaryDirectory(dir=TOOLS) as temp:
        app = Path(temp) / "index.html"
        subprocess.run(
            [sys.executable, "-B", "tools/build_web.py", "--out", str(app)], cwd=ROOT, check=True
        )
        for suite in ("offline", "private"):
            subprocess.run([node, f"tests/web_{suite}.cjs", str(app)], cwd=ROOT, env=env, check=True)
        site = Path(temp) / "site"
        write_site(site, app.read_text(encoding="utf-8"))
        subprocess.run([node, "tests/web_private.cjs", str(app), str(site)], cwd=ROOT, env=env, check=True)
        generator = [sys.executable]
        if os.name == "nt":
            generator = [
                "wsl.exe",
                "-d",
                env.get("READPLATE_WSL", "Ubuntu"),
                "--cd",
                str(ROOT),
                "--exec",
                ".venv/bin/python",
            ]
        for suite in ["cram", "stress"] if args.stress else ["cram"]:
            fixture = Path(temp) / suite
            subprocess.run(
                [*generator, "-B", f"tests/web_{suite}.py", fixture.relative_to(ROOT).as_posix()],
                cwd=ROOT,
                env=env,
                check=True,
            )
            subprocess.run(
                [
                    node,
                    f"tests/web_{suite}.cjs",
                    str(app),
                    str(fixture if suite == "cram" else fixture / "large.bam"),
                ],
                cwd=ROOT,
                env=env,
                check=True,
            )


if __name__ == "__main__":
    main()
