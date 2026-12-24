import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".runtime" / "browser-checks"


def prepare(install=False):
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Install Node.js to build ReadPlate Web.")
    if TOOLS.resolve() != TOOLS:
        raise RuntimeError("Use a local development directory without redirects.")
    lock = (ROOT / "browser.lock").read_bytes()
    package = json.loads(lock)["packages"][""]
    if install:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise RuntimeError("npm is required to install the Web dependencies.")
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
    for name, version in package["devDependencies"].items():
        manifest = modules / name / "package.json"
        if not manifest.is_file() or json.loads(manifest.read_bytes())["version"] != version:
            raise RuntimeError("Run with --install to prepare the locked Web dependencies.")
    return node, modules
