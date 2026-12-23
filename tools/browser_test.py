"""Run optional development-only browser checks with a local Chrome installation."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".runtime" / "browser-checks"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Fetch the pinned npm test driver first.")
    args = parser.parse_args()
    node = shutil.which("node")
    if not node:
        parser.error("Install Node.js for the optional browser test.")
    if TOOLS.resolve() != TOOLS:
        parser.error("Use a local development directory without redirects.")
    lock = (ROOT / "browser.lock").read_bytes()
    package = json.loads(lock)["packages"][""]
    if args.install:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            parser.error("npm is required to install the test driver.")
        TOOLS.mkdir(parents=True, exist_ok=True)
        (TOOLS / "package-lock.json").write_bytes(lock)
        (TOOLS / "package.json").write_text(json.dumps(package), encoding="ascii")
        subprocess.run(
            [
                npm,
                "ci",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "--include=dev",
                "--cache",
                "../npm-cache",
            ],
            cwd=TOOLS,
            check=True,
        )
    modules = TOOLS / "node_modules"
    module = modules / "playwright-core" / "package.json"
    if (
        not module.is_file()
        or json.loads(module.read_bytes())["version"] != package["devDependencies"]["playwright-core"]
    ):
        parser.error("Rerun with --install to prepare the locked browser driver.")
    env = {**os.environ, "NODE_PATH": str(modules)}
    env.setdefault("BROWSER_CHANNEL", "chrome")
    subprocess.run([node, "tests/web_flow.cjs"], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
