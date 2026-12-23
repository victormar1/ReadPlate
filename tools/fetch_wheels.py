"""Populate the offline installer's wheel directory from the committed hash lock."""

import argparse
import http.client
import json
import os
import re
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import install
else:
    # Isolated mode (-I) omits this script's directory from the import path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import install


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected redirect from PyPI")


def project(filename):
    parts = filename.split("-")
    if (
        len(parts) != 5
        or not re.fullmatch(r"[a-zA-Z0-9_]+", parts[0])
        or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", parts[1])
    ):
        raise ValueError(f"Unexpected locked wheel name: {filename}")
    return parts[0].lower().replace("_", "-"), parts[1]


def locked_files(root, *, system=None, python=None):
    try:
        entries = install.manifest((root / "wheels.lock").read_text(encoding="ascii"))
    except ValueError as exc:
        raise ValueError("Invalid wheels.lock") from exc
    for folder, lock, version in (
        *(("linux", "requirements.lock", version) for version in install.ENGINES),
        ("windows", "desktop.lock", "3.13"),
    ):
        pins = (root / lock).read_text(encoding="ascii").splitlines()
        names = [n.split("/")[1] for n in entries if "/" in n and install.wanted(n, folder, version)]
        if sorted(pins) != sorted("==".join(project(name)) for name in names):
            raise ValueError(f"wheels.lock and {lock} disagree for Python {version}")
    return {k: v for k, v in entries.items() if install.wanted(k, system, python)}


def locate(opener, filename, digest):
    name, version = project(filename)
    with opener.open(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as response:
        metadata = json.loads(response.read(2 * 1024 * 1024))
    for entry in metadata["urls"]:
        if entry["filename"] != filename or entry["digests"]["sha256"] != digest or entry["yanked"]:
            continue
        url, size = entry["url"], entry["size"]
        parts = urlsplit(url)
        if (
            parts.scheme == "https"
            and parts.netloc == "files.pythonhosted.org"
            and re.fullmatch(r"/packages/[0-9a-f/]+/" + re.escape(filename), parts.path)
            and not parts.query
            and not parts.fragment
            and 0 < size <= 64 * 1024 * 1024
        ):
            return url, size
    raise ValueError(f"No matching PyPI download for {filename}")


def download(path, digest):
    opener = urllib.request.build_opener(NoRedirect)
    url, size = locate(opener, path.name, digest)
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        partial = Path(scratch) / path.name
        with opener.open(url, timeout=60) as response, partial.open("xb") as stream:
            while chunk := response.read(1024 * 1024):
                if stream.tell() + len(chunk) > size:
                    raise ValueError(f"Download exceeded expected size for {path.name}")
                stream.write(chunk)
        if partial.stat().st_size != size or install.digest(partial) != digest:
            raise ValueError(f"Downloaded wheel failed verification: {path.name}")
        # Publish in one step and never overwrite an existing file.
        os.link(partial, path)


def prepare(root, *, system=None, python=None, verify_only=False, for_kit=False):
    entries = locked_files(root, system=system, python=python)
    wheels = root / ".runtime" / "wheels" if for_kit else root / "wheels"
    for name, digest in entries.items():
        path = wheels / name
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Redirected wheel path: {name}")
        if path.exists():
            if not path.is_file() or install.digest(path) != digest:
                raise ValueError(f"Existing wheel failed verification: {name}")
        elif verify_only:
            raise ValueError(f"Missing wheel: {name}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            print(f"Fetching {name}", flush=True)
            download(path, digest)
    print(f"Verified {len(entries)} wheels against wheels.lock.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    systems = parser.add_mutually_exclusive_group()
    for name, part in (("linux", "engine"), ("windows", "desktop app")):
        systems.add_argument(
            f"--{name}-only",
            dest="system",
            action="store_const",
            const=name,
            help=f"select the {part} and pip",
        )
    parser.add_argument(
        "--python", choices=install.ENGINES, help="select engine wheels for one Python version"
    )
    parser.add_argument("--verify-only", action="store_true", help="check files offline without writing")
    parser.add_argument("--for-kit", action="store_true", help="use .runtime/wheels for tools/kit.py")
    try:
        prepare(install.ROOT, **vars(parser.parse_args()))
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        sys.exit(f"Wheel preparation stopped. {exc}")


if __name__ == "__main__":
    main()
