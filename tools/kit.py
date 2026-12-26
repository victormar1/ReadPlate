"""Assemble the source and offline archives from a clean Git tree and locked local wheels."""

from __future__ import annotations

import email
import email.policy
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

if __package__:
    from .install import ENGINES, PIP, ROOT, digest, manifest, verify, wanted
    from .repo_check import check, locked_examples, verify_example
else:
    from install import ENGINES, PIP, ROOT, digest, manifest, verify, wanted
    from repo_check import check, locked_examples, verify_example

WHEELS = ROOT / ".runtime" / "wheels"
DIST = ROOT / "dist"


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def package_key(name, version):
    return re.sub(r"[-_.]+", "-", name).lower() + "==" + version


def notices(wheel):
    """Preserve notices verbatim. Keep an index pointing to the original archive paths."""
    with zipfile.ZipFile(wheel) as archive:
        info = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        msg = email.message_from_bytes(archive.read(info), policy=email.policy.default)
        files = []
        for n in sorted(archive.namelist()):
            leaf = PurePosixPath(n).name.lower()
            if n.endswith("/") or not (
                re.search(r"licen[cs]e|copying|notice|copyright", leaf) or ".dist-info/licenses/" in n
            ):
                continue
            files.append((n, archive.read(n)))
        license_name = msg.get("License-Expression") or msg.get("License")
        if not license_name or len(str(license_name)) > 100:
            license_name = "See notices"
        if not files:
            files.append((info, archive.read(info)))
        return package_key(msg["Name"], msg["Version"]), str(license_name), files


def inventory(entries, locks):
    table = [
        "# Third-party components",
        "",
        "ReadPlate is distributed under the GNU General Public License, version 3 or later. See "
        "`LICENSE`. The `wheels` folder contains the original archives of other projects under their "
        "own licenses. Their SHA-256 checksums are in `wheels.lock`. The `notices` folder contains "
        "the unmodified notices from each archive.",
        "",
        "License information comes from each package's metadata. The PyQt5 wheel declares GPL v3 "
        "in `METADATA` and includes no separate license file. `LICENSE` contains that text. Anyone "
        "who passes this kit on must meet the terms of every component. For PyQt5 (GPL) and Qt "
        "(LGPL), these include giving recipients access to the corresponding source code.",
        "",
        "| Package | Platform | Declared license | Notices |",
        "|---|---|---|---|",
    ]
    files = {}
    actual = {("windows", None): set(), **{("linux", version): set() for version in ENGINES}}
    for n, name in enumerate(sorted(entries), 1):
        package, license_name, licenses = notices(WHEELS / name)
        part = name.split("/")[0] if "/" in name else "bootstrap"
        engines = [version for version in ENGINES if wanted(name, "linux", version)]
        if part == "linux" and len(engines) == 1:
            part += f", Python {engines[0]}"
        for target, packages in actual.items():
            if name != PIP and wanted(name, *target):
                packages.add(package)
        folder = f"notices/{n:02d}-{package.partition('==')[0]}/"
        sources = []
        for index, (source, data) in enumerate(licenses, 1):
            notice = f"{index:02d}.txt"
            sources.append(notice + "  " + source)
            files[folder + notice] = data
        files[folder + "index.txt"] = (name + "\n" + "\n".join(sources) + "\n").encode("utf-8")
        table.append(f"| {package} | {part} | {license_name} | [Index]({folder}index.txt) |")
    for (system, version), packages in actual.items():
        if packages != set(locks[system].decode("utf-8-sig").split()):
            target = f"{system} wheels for Python {version}" if version else f"{system} wheels"
            raise ValueError(f"The {target} do not match the pinned versions.")
    files["THIRD-PARTY.md"] = ("\n".join(table) + "\n").encode("utf-8")
    return files


def validate_assets(links):
    entries = manifest(links["wheels.lock"].decode("ascii"))
    verify(WHEELS, entries)
    files = inventory(entries, {"windows": links["desktop.lock"], "linux": links["requirements.lock"]})
    return entries, files


def write_extra(archive, path, data, date, compress=True):
    info = zipfile.ZipInfo(path, date)
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED)


def check_metadata(version, citation, changelog):
    """Check the top-level CFF version and first numbered release in the archived files."""
    versions = re.findall(r"^version[ \t]*:(.*)$", citation.decode("utf-8-sig"), re.M)
    if len(versions) != 1 or not re.fullmatch(
        rf"""[ \t]*(['"]?){re.escape(version)}\1(?:[ \t]+#.*)?[ \t]*""", versions[0].rstrip("\r")
    ):
        raise ValueError(f"CITATION.cff must declare version {version} exactly once.")
    heading = re.search(r"^##[ \t]+(\[?v?[0-9]\S*)", changelog.decode("utf-8-sig"), re.M)
    if not heading or heading[1] not in (version, f"[{version}]", f"v{version}", f"[v{version}]"):
        raise ValueError(f"The latest release in CHANGELOG.md must be {version}.")


def require_new_directory(destination):
    if os.path.lexists(destination):
        raise FileExistsError(f"Build destination already exists: {destination}")


def make():
    if git("status", "--porcelain", "--untracked-files=normal").strip():
        raise ValueError("Commit your changes first. Packaging requires a clean Git working tree.")
    head = git("rev-parse", "HEAD").decode("ascii").strip()
    app = git("show", head + ":readplate/__init__.py").decode("utf-8-sig")
    versions = re.findall(
        r"""^__version__[ \t]*=[ \t]*(['"])([0-9]+\.[0-9]+\.[0-9]+)\1[ \t]*(?:#.*)?\r?$""", app, re.M
    )
    if len(versions) != 1:
        raise ValueError("Expected one ReadPlate version.")
    version = versions[0][1]
    name = "ReadPlate-" + version
    destination = DIST / f"{name}+{head[:12]}"
    DIST.mkdir(exist_ok=True)
    if DIST.is_symlink() or DIST.resolve() != DIST:
        raise ValueError("The dist folder must be inside the project.")
    require_new_directory(destination)
    prefix = name + "/"
    # The public-data validation has its own source terms and stays in the repository.
    # Keep the catalogue links in the kits without an orphaned inline preview.
    readme = git("show", head + ":README.md")
    check("README.md", readme)
    readme = re.sub(rb"^!\[[^\n]*\]\(validation/atlas/overview\.png\)\r?\n", b"", readme, flags=re.M)
    readme = readme.replace(
        b"](validation/atlas/",
        f"](https://github.com/victormar1/ReadPlate/blob/{head}/validation/atlas/".encode("ascii"),
    )
    source = git(
        "archive",
        "--format=zip",
        "--prefix=" + prefix,
        head,
        "--",
        ".",
        ":(exclude,top)README.md",
        ":(exclude)validation/",
        ":(exclude)tools/verify_hg002.py",
        ":(exclude)tools/benchmark_hg002.py",
    )
    links = {}
    with zipfile.ZipFile(io.BytesIO(source)) as archive:
        if prefix + "README.md" in archive.namelist():
            raise ValueError("Unexpected duplicate application README.")
        check_metadata(
            version, archive.read(prefix + "CITATION.cff"), archive.read(prefix + "CHANGELOG.md")
        )
        if archive.read(prefix + "readplate/__init__.py").decode("utf-8-sig") != app:
            raise ValueError("The archived version file differs from the selected commit.")
        hashes = locked_examples(archive.read(prefix + "examples.lock"))
        for path in hashes:
            archive.getinfo(prefix + path)
        for info in archive.infolist():
            if info.is_dir():
                continue
            filename = info.filename.removeprefix(prefix)
            if filename.startswith("validation/") or filename in {
                "tools/verify_hg002.py",
                "tools/benchmark_hg002.py",
            }:
                raise ValueError("Public benchmark files in the application kit.")
            if info.filename != prefix + filename or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("The source archive contains a disallowed file type.")
            content = archive.read(info)
            check(filename, content)
            verify_example(filename, content, hashes)
            if filename in ("wheels.lock", "desktop.lock", "requirements.lock"):
                links[filename] = content
        date = archive.infolist()[0].date_time
        for path in (
            "LICENSE",
            "install.cmd",
            "tools/install.py",
            "readplate/__main__.py",
            "docs/installation.md",
            "ReadPlate Studio.cmd",
            "studio/brand.svg",
            "studio/webhost.py",
            "studio/webengine.py",
            "studio/webfiles.py",
            "studio/webpipe.py",
            "studio/web.html",
            "studio/web.css",
            "studio/web.js",
            "studio/plates.js",
            "desktop.py",
            "studio/language.py",
            "docs/local-studio.md",
        ):
            archive.getinfo(prefix + path)
    entries, notices_out = validate_assets(links)
    with tempfile.TemporaryDirectory(dir=DIST, prefix=".release-") as staging:
        tmp = Path(staging) / "build"
        tmp.mkdir()
        src = tmp / (name + "-sources.zip")
        kit = tmp / (name + "-offline.zip")
        src.write_bytes(source)
        with zipfile.ZipFile(src, "a") as archive:
            write_extra(archive, prefix + "README.md", readme, date)
            write_extra(archive, prefix + "REVISION.txt", (head + "\n").encode("ascii"), date)
        shutil.copyfile(src, kit)
        with zipfile.ZipFile(kit, "a") as archive:
            for path, body in sorted(notices_out.items()):
                write_extra(archive, prefix + path, body, date)
            for path in sorted(entries):
                write_extra(archive, prefix + "wheels/" + path, (WHEELS / path).read_bytes(), date, False)
        for obj in (src, kit):
            with zipfile.ZipFile(obj) as archive:
                if archive.testzip() is not None:
                    raise ValueError("The new archive failed verification.")
                if obj == kit:
                    for path, expected in entries.items():
                        if hashlib.sha256(archive.read(prefix + "wheels/" + path)).hexdigest() != expected:
                            raise ValueError("A wheel changed during packaging.")
        sums = tmp / "SHA256SUMS"
        sums.write_text(
            "".join(f"{digest(p)}  {p.name}\n" for p in (src, kit)), encoding="ascii", newline="\n"
        )
        # A single same-volume rename publishes both complete archives and their checksums.
        require_new_directory(destination)
        tmp.rename(destination)
        for p in (src, kit, sums):
            print(destination / p.name)
    print("Revision", head)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check-only"]:
            entries, _ = validate_assets(
                {n: (ROOT / n).read_bytes() for n in ("desktop.lock", "requirements.lock", "wheels.lock")}
            )
            print(f"Verified {len(entries)} wheels and checked versions and notices.")
        elif not sys.argv[1:]:
            make()
        else:
            sys.exit("Usage: python tools/kit.py [--check-only]")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        sys.exit(f"Packaging stopped. {exc}")
