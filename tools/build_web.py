"""Build the offline, single-document ReadPlate Web application using only pinned synthetic data."""

import argparse
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from readplate import __version__
from studio.typography import font_faces
from tools.repo_check import FIXTURES
from tools.web_dependencies import prepare


def b64(data):
    return base64.b64encode(data).decode("ascii")


def cram_decoder(install):
    node, modules = prepare(install)
    decoder = subprocess.check_output([node, "web/bundle.cjs"], cwd=ROOT)
    notices = [(ROOT / "docs/cram-notices.md").read_text(encoding="utf-8")]
    for package in ("@gmod/cram", "@gmod/shared-read-cache", "crc", "md5", "charenc", "crypt", "is-buffer"):
        folder = modules / package
        license_file = folder / ("LICENSE.mkd" if package in ("charenc", "crypt") else "LICENSE")
        version = json.loads((folder / "package.json").read_bytes())["version"]
        notices.append(f"{package} {version}\n{license_file.read_text(encoding='utf-8')}")
    return b64(decoder), b64("\n".join(notices).encode())


def build(install=False):
    def source(name):
        return (ROOT / "web" / name).read_text(encoding="utf-8").strip()

    fixtures = {}
    for name, digest in FIXTURES.items():
        data = (ROOT / "examples/data" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Synthetic fixture does not match the reviewed bytes: {name}")
        fixtures[name] = b64(data)
    decoder, notices = cram_decoder(install)
    worker = "\n;\n".join(source(f"{name}.js") for name in ("bam", "analysis", "worker"))
    shell = source("index.html").replace(
        "{{brand}}", (ROOT / "studio/brand.svg").read_text(encoding="utf-8").strip()
    )
    payload = json.dumps(
        {
            "version": __version__,
            "data": fixtures,
            "worker": b64(worker.encode()),
            "cram": decoder,
            "notices": notices,
            "shell": b64(shell.encode()),
        },
        separators=(",", ":"),
    )
    scripts = "\n;\n".join([f"const build = {payload}", source("plot.js"), source("app.js")])
    if "</script" in scripts.lower():
        raise ValueError("Invalid inline script")
    digest = b64(hashlib.sha256(scripts.encode()).digest())
    return (
        shell.replace("{{digest}}", digest)
        .replace("{{fonts}}", font_faces())
        .replace("{{css}}", source("app.css"))
        .replace("{{scripts}}", scripts)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Prepare pinned build tools with npm ci.")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / f"ReadPlate-Web-{__version__}.html")
    args = parser.parse_args()
    data = build(args.install).encode()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    digest = f"{hashlib.sha256(data).hexdigest()}  {args.out.name}"
    args.out.with_suffix(".html.sha256").write_text(digest + "\n", encoding="utf-8", newline="\n")
    print(digest)


if __name__ == "__main__":
    main()
