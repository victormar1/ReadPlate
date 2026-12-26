"""Exercise release packaging with a synthetic Git archive and tiny local wheels."""

import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import kit

NAME = "ReadPlate-1.2.3"
APP = b'__version__ = "1.2.3"\n'


class KitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.dist = root / "dist"
        wheels = root / "wheels"
        self.head = "a" * 40
        self.destination = self.dist / (NAME + "+" + self.head[:12])
        self.files = {
            "readplate/__init__.py": APP,
            "CITATION.cff": b'version: "1.2.3"\n',
            "CHANGELOG.md": b"## Unreleased\n\n## 1.2.3 - today\n\n## 1.2.2 - yesterday\n",
            "LICENSE": b"Synthetic license\n",
            "examples.lock": b"",
            "install.cmd": b"",
            "ReadPlate Studio.cmd": b"",
            "desktop.py": b"",
            "studio/brand.svg": b"",
            "studio/language.py": b"",
            "studio/webhost.py": b"",
            "studio/webengine.py": b"",
            "studio/webfiles.py": b"",
            "studio/webpipe.py": b"",
            "studio/web.html": b"",
            "studio/web.css": b"",
            "studio/web.js": b"",
            "studio/plates.js": b"",
            "docs/local-studio.md": b"",
            "tools/install.py": b"",
            "readplate/__main__.py": b"",
            "docs/installation.md": b"",
            "desktop.lock": b"example==1.0\n",
            "requirements.lock": b"example==1.0\n",
        }
        entries = []
        for name in (kit.PIP, "windows/example.whl", "linux/example.whl"):
            path = wheels / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("example.dist-info/METADATA", b"Name: example\nVersion: 1.0\n")
            entries.append(f"{kit.digest(path)}  {name}\n")
        self.files["wheels.lock"] = "".join(entries).encode()
        for mock in (
            patch.object(kit, "git", self.git),
            patch.object(kit, "WHEELS", wheels),
            patch.object(kit, "DIST", self.dist),
            patch.object(kit, "locked_examples", return_value={}),
            patch("sys.stdout", new=io.StringIO()),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def git(self, command, *args):
        if command == "status":
            return b""
        if command == "rev-parse":
            return self.head.encode()
        if command == "show":
            if args == (self.head + ":README.md",):
                return b"# ReadPlate\n![Public panels](validation/atlas/overview.png)\n[Atlas](validation/atlas/README.md)\n"
            self.assertEqual(args, (self.head + ":readplate/__init__.py",))
            return APP
        self.assertEqual(command, "archive")
        self.assertIn(self.head, args)
        self.assertIn("--prefix=" + NAME + "/", args)
        self.assertIn(":(exclude,top)README.md", args)
        for path in ("validation/", "tools/verify_hg002.py", "tools/benchmark_hg002.py"):
            self.assertIn(":(exclude)" + path, args)
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, data in self.files.items():
                archive.writestr(f"{NAME}/{name}", data)
        return stream.getvalue()

    def test_builds_are_scoped_by_revision_and_keep_the_original_zip_names(self):
        for letter in ("a", "b"):
            self.head = letter * 40
            kit.make()
            output = self.dist / (NAME + "+" + self.head[:12])
            sums = []
            for kind in ("sources", "offline"):
                path = output / f"{NAME}-{kind}.zip"
                sums.append(f"{kit.digest(path)}  {path.name}\n")
                with zipfile.ZipFile(path) as archive:
                    revision = NAME + "/REVISION.txt"
                    self.assertEqual(archive.namelist().count(revision), 1)
                    self.assertEqual(archive.read(revision), (self.head + "\n").encode())
                    readme = archive.read(NAME + "/README.md").decode()
                    self.assertNotIn("overview.png", readme)
                    self.assertIn(f"/blob/{self.head}/validation/atlas/README.md)", readme)
                    self.assertEqual(NAME + "/wheels/" + kit.PIP in archive.namelist(), kind == "offline")
                    self.assertEqual(archive.read(NAME + "/LICENSE"), self.files["LICENSE"])
                    self.assertEqual(NAME + "/THIRD-PARTY.md" in archive.namelist(), kind == "offline")
                    if kind == "offline":
                        table = archive.read(NAME + "/THIRD-PARTY.md").decode()
                        for index in re.findall(r"\[Index\]\((.+?)\)", table):
                            archive.getinfo(f"{NAME}/{index}")
                        self.assertEqual(table.count("[Index]"), 3)
                        self.assertIn("PyQt5", table)
            self.assertEqual((output / "SHA256SUMS").read_bytes(), "".join(sums).encode())
        self.assertEqual(len(list(self.dist.iterdir())), 2)

    def test_rerun_does_not_replace_an_existing_build(self):
        kit.make()
        before = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        with self.assertRaises(FileExistsError):
            kit.make()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.destination.iterdir()})

    def test_late_collision_leaves_even_an_empty_directory_intact(self):
        digest = kit.digest

        def reserve_destination(path):
            self.destination.mkdir(exist_ok=True)
            return digest(path)

        with patch.object(kit, "digest", reserve_destination), self.assertRaises(FileExistsError):
            kit.make()
        self.assertEqual(list(self.dist.iterdir()), [self.destination])
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_failed_checksum_does_not_publish_partial_artifacts(self):
        with patch.object(kit, "digest", side_effect=OSError("disk full")), self.assertRaises(OSError):
            kit.make()
        self.assertEqual(list(self.dist.iterdir()), [])

    def test_version_checks_use_the_archived_metadata_and_latest_release(self):
        for name, data in (
            ("CITATION.cff", b'cff-version: 1.2.3\nversion: "1.2.2"\n'),
            ("CITATION.cff", b"version: 1.2.3\nversion: 1.2.4\n"),
            ("CHANGELOG.md", b"## 1.2.30\n## 1.2.3\n"),
            ("CHANGELOG.md", b"# Changelog\nNo release heading\n"),
            ("readplate/__init__.py", b'__version__ = "1.2.2"\n'),
        ):
            with self.subTest(name=name, data=data), patch.dict(self.files, {name: data}):
                with self.assertRaises(ValueError):
                    kit.make()
                self.assertFalse(self.destination.exists())

    def test_missing_studio_asset_or_license_blocks_build(self):
        for name in ("studio/web.js", "LICENSE"):
            with self.subTest(name=name), patch.dict(self.files):
                del self.files[name]
                with self.assertRaises(KeyError):
                    kit.make()
                self.assertFalse(self.destination.exists())

    def test_every_engine_python_needs_a_complete_wheel_set(self):
        name = "linux/example-1.0-cp312-cp312-linux_x86_64.whl"
        (kit.WHEELS / "linux/example.whl").rename(kit.WHEELS / name)
        self.files["wheels.lock"] = self.files["wheels.lock"].replace(b"linux/example.whl", name.encode())
        with self.assertRaisesRegex(ValueError, "linux wheels"):
            kit.make()
        self.assertFalse(self.destination.exists())

    def test_component_list_names_the_python_of_each_engine_wheel(self):
        entries = {f"linux/example-1.0-cp3{n}-cp3{n}-linux_x86_64.whl": "" for n in (10, 12)}
        with patch.object(kit, "notices", return_value=("example==1.0", "MIT", [("LICENSE", b"MIT")])):
            files = kit.inventory(entries, {"linux": b"example==1.0", "windows": b""})
        table = files["THIRD-PARTY.md"].decode()
        for version in ("3.10", "3.12"):
            self.assertIn(f"| example==1.0 | linux, Python {version} | MIT |", table)

    def test_public_benchmark_is_rejected_if_archive_exclusions_fail(self):
        for name in ("validation/other.md", "tools/verify_hg002.py", "tools/benchmark_hg002.py"):
            with self.subTest(name=name), patch.dict(self.files, {name: b""}):
                with self.assertRaisesRegex(ValueError, "Public benchmark"):
                    kit.make()
                self.assertFalse(self.destination.exists())
