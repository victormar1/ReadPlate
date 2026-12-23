"""Verify wheel selection, interpreter choice and launchers without accessing PyPI or WSL."""

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate.examples import DEMOS
from tools import fetch_wheels as fetch
from tools import install

WHEEL = "example-1.0-py3-none-any.whl"
BODY = b"synthetic archive"
SHA = hashlib.sha256(BODY).hexdigest()
URL = f"https://files.pythonhosted.org/packages/aa/bb/1234/{WHEEL}"


def release(url=URL, yanked=False, sha=SHA):
    wheel = dict(filename=WHEEL, digests={"sha256": sha}, url=url, size=len(BODY), yanked=yanked)
    return io.BytesIO(json.dumps({"urls": [wheel]}).encode())


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.path = self.root / "wheels" / "linux" / WHEEL
        self.pip = self.root / "wheels" / fetch.install.PIP
        (self.root / "requirements.lock").write_text("example==1.0\n")
        (self.root / "desktop.lock").write_text("example==1.0\n")
        (self.root / "wheels.lock").write_text(
            f"{SHA}  linux/{WHEEL}\n{SHA}  windows/{WHEEL}\n{SHA}  {self.pip.name}\n"
        )
        network = patch.object(fetch.urllib.request, "build_opener")
        self.opener = network.start().return_value
        self.addCleanup(network.stop)

    def test_committed_locks_agree(self):
        entries = fetch.locked_files(install.ROOT, system="linux")
        self.assertIn(install.PIP, entries)
        self.assertFalse(any(name.startswith("windows/") for name in entries))
        self.assertEqual(
            {n.split("/")[0] for n in fetch.locked_files(install.ROOT, system="windows")},
            {"windows", install.PIP},
        )

    def test_each_engine_python_has_one_complete_wheel_set(self):
        pins = (install.ROOT / "requirements.lock").read_text().split()
        for python, other in (("3.10", "-cp312-"), ("3.12", "-cp310-")):
            with self.subTest(python=python):
                entries = fetch.locked_files(install.ROOT, system="linux", python=python)
                self.assertEqual(len(entries), len(pins) + 1)
                self.assertFalse(any(other in name for name in entries))
        partial = f"{SHA}  linux/example-1.0-cp310-cp310-linux_x86_64.whl\n"
        lock = self.root / "wheels.lock"
        lock.write_text(partial + "".join(lock.read_text().splitlines(True)[1:]))
        with self.assertRaisesRegex(ValueError, "disagree for Python 3.12"):
            fetch.locked_files(self.root)

    def test_one_engine_python_needs_only_its_own_wheels(self):
        native = "example-1.0-cp3{0}-cp3{0}-linux_x86_64.whl"
        lines = (self.root / "wheels.lock").read_text().splitlines(True)[1:]
        lines += [f"{SHA}  linux/{native.format(minor)}\n" for minor in (10, 12)]
        (self.root / "wheels.lock").write_text("".join(lines))
        self.path.parent.mkdir(parents=True)
        self.path.with_name(native.format(12)).write_bytes(BODY)
        self.pip.write_bytes(BODY)
        options = dict(verify_only=True, system="linux")
        with patch("sys.stdout", new=io.StringIO()):
            fetch.prepare(self.root, python="3.12", **options)
        for python in ("3.10", None):
            with self.assertRaisesRegex(ValueError, "Missing wheel: linux/example-1.0-cp310"):
                fetch.prepare(self.root, python=python, **options)
        entries = install.manifest("".join(lines))
        install.verify(self.root / "wheels", entries, "linux", "3.12")
        with self.assertRaisesRegex(ValueError, "cp310"):
            install.verify(self.root / "wheels", entries, "linux", "3.10")
        self.opener.open.assert_not_called()

    def test_linux_only_also_checks_pip_without_network(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(BODY)
        with self.assertRaisesRegex(ValueError, "Missing wheel: pip"):
            fetch.prepare(self.root, verify_only=True, system="linux")
        self.pip.write_bytes(BODY)
        with patch("sys.stdout", new=io.StringIO()):
            fetch.prepare(self.root, verify_only=True, system="linux")
        with self.assertRaisesRegex(ValueError, "Missing wheel: windows"):
            fetch.prepare(self.root, verify_only=True)
        self.opener.open.assert_not_called()

    def test_untrusted_or_changed_files_fail_before_download(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "Existing wheel"):
            fetch.prepare(self.root)
        self.assertEqual(self.path.read_bytes(), b"corrupt")
        (self.root / "desktop.lock").write_text("example==2.0\n")
        with self.assertRaisesRegex(ValueError, "disagree"):
            fetch.prepare(self.root)
        (self.root / "wheels.lock").write_text(f"{SHA}  ../{WHEEL}\n")
        with self.assertRaisesRegex(ValueError, "Invalid wheels.lock"):
            fetch.prepare(self.root)
        self.opener.open.assert_not_called()

    def test_redirected_wheel_directory_cannot_receive_downloads(self):
        target = self.root / "other"
        target.mkdir()
        try:
            (self.root / "wheels").symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Directory symlinks unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "Redirected wheel path"):
            fetch.prepare(self.root)
        self.assertEqual(list(target.iterdir()), [])
        self.opener.open.assert_not_called()

    def test_rejects_mismatched_metadata_untrusted_locations_and_redirects(self):
        for metadata in (
            release(url=URL.replace("https:", "http:")),
            release(url=URL.replace(".org", ".org.example.org")),
            release(url=URL + "?key=123"),
            release(yanked=True),
            release(sha="0" * 64),
        ):
            self.opener.open.return_value = metadata
            with self.assertRaisesRegex(ValueError, "No matching PyPI"):
                fetch.locate(self.opener, WHEEL, SHA)
        with self.assertRaisesRegex(ValueError, "Unexpected redirect"):
            fetch.NoRedirect().redirect_request(None, None, 302, "", {}, URL)

    def test_only_complete_verified_wheels_are_published(self):
        self.path.parent.mkdir(parents=True)
        for body in (BODY[:-1], BODY + b"x", BODY.upper()):
            self.opener.open.side_effect = [release(), io.BytesIO(body)]
            with self.assertRaises(ValueError):
                fetch.download(self.path, SHA)
            self.assertEqual(list(self.path.parent.iterdir()), [])
        self.opener.open.side_effect = [release(), io.BytesIO(BODY)]
        fetch.download(self.path, SHA)
        self.assertEqual(self.path.read_bytes(), BODY)


class EnginePythonTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        root = patch.object(install, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)

    def environment(self, version):
        folder = self.root / ".venv"
        folder.mkdir()
        (folder / "bin").mkdir()
        (folder / "bin" / "python").write_text("")
        (folder / "pyvenv.cfg").write_text(f"home = /usr/bin\nversion = {version}\n")
        return folder

    def choose(self, *available):
        tried = []

        def launch(python, *args, **kwargs):
            tried.append(python)
            if python not in available:
                raise subprocess.CalledProcessError(1, [python])

        with patch.object(install, "wsl", launch):
            return install.engine_python(), tried

    def test_windows_setup_uses_the_python_of_the_distribution(self):
        new, old = "/usr/bin/python3.12", "/usr/bin/python3.10"
        self.assertEqual(self.choose(new, old), (new, [new]))
        self.assertEqual(self.choose(old), (old, [new, old]))
        with self.assertRaisesRegex(ValueError, "needs /usr/bin/python3.12 or /usr/bin/python3.10"):
            self.choose()

    def test_repair_keeps_the_python_of_the_existing_environment(self):
        self.environment("3.10.12")
        new, old = "/usr/bin/python3.12", "/usr/bin/python3.10"
        self.assertEqual(self.choose(new, old), (old, [old]))
        with patch.object(install, "run") as run:
            with self.assertRaisesRegex(ValueError, "uses Python 3.10, not 3.12"):
                install.install("linux", self.root, {}, "3.12")
            run.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "requires Bash on Linux")
class LinuxSetupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        shutil.copyfile(install.ROOT / "setup-linux.sh", self.root / "setup-linux.sh")
        (self.root / "tools").mkdir()
        for name in ("fetch_wheels", "install"):
            (self.root / "tools" / f"{name}.py").write_text("import sys; print(*sys.argv)\n")

    def setup(self, *args, python=None):
        env = {k: v for k, v in os.environ.items() if k != "PYTHON"}
        if python:
            env["PYTHON"] = str(python)
        return subprocess.run(
            ["bash", "setup-linux.sh", *args], cwd=self.root, env=env, capture_output=True, text=True
        )

    def test_selected_version_is_passed_to_the_download_and_installer(self):
        version = "%d.%d" % sys.version_info[:2]
        fetched = f"tools/fetch_wheels.py --linux-only --python {version}"
        for args, suffix in (((), ""), (("--offline",), " --verify-only")):
            result = self.setup(*args, python=sys.executable)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout.splitlines()[:2], [fetched + suffix, "tools/install.py --engine"]
            )
        # A repair prefers the interpreter that the existing environment already uses.
        (self.root / ".venv" / "bin").mkdir(parents=True)
        (self.root / ".venv" / "bin" / "python").symlink_to(sys.executable)
        self.assertEqual(self.setup().stdout.splitlines()[0], fetched)

    def test_unsupported_python_and_unknown_options_stop_before_any_download(self):
        for result, status in ((self.setup(python="/bin/false"), 1), (self.setup("--online"), 2)):
            self.assertEqual((result.returncode, result.stdout), (status, ""))
        self.assertIn("CPython 3.12 or 3.10", self.setup(python="/bin/false").stderr)


@unittest.skipUnless(os.name == "nt", "requires the Windows command processor")
class WindowsLauncherTest(unittest.TestCase):
    """Run ReadPlate.cmd against a stand-in for wsl.exe that records its arguments."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="launcher test ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        shutil.copyfile(install.ROOT / "ReadPlate.cmd", self.root / "ReadPlate.cmd")
        # A copy of Python named wsl.exe reads "-d NAME" as a debug flag and a script to run.
        (self.root / "bin").mkdir()
        shutil.copyfile(Path(sys.base_prefix) / "python.exe", self.root / "bin" / "wsl.exe")
        script = "import json, sys; print(json.dumps(sys.argv)); sys.exit(7)\n"
        for name in ("Ubuntu", "Ubuntu-24.04"):
            (self.root / name).write_text(script)

    def launch(self, *args, distro=None):
        env = {k: v for k, v in os.environ.items() if k.upper() != "READPLATE_WSL"}
        search = (str(self.root / "bin"), sys.base_prefix, env["PATH"])
        env.update(PYTHONHOME=sys.base_prefix, PATH=os.pathsep.join(search))
        if distro is not None:
            env["READPLATE_WSL"] = distro
        return subprocess.run(
            [self.root / "ReadPlate.cmd", *args],
            cwd=self.root.parent,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        )

    def test_arguments_folder_and_exit_code_are_forwarded(self):
        args = ["--demo", "del64", "--title", "Two words", "--probes", "1120,1190"]
        for distro in (None, "Ubuntu-24.04"):
            result = self.launch(*args, distro=distro)
            self.assertEqual(result.returncode, 7, result.stderr)
            expected = [distro or "Ubuntu", "--cd", str(self.root), "--exec", ".venv/bin/python"]
            self.assertEqual(json.loads(result.stdout), [*expected, "-m", "readplate", *args])

    def test_unsafe_distribution_names_never_reach_wsl(self):
        for distro in ("Ubuntu & echo unsafe", "two words", "../name", '"'):
            with self.subTest(distro=distro):
                result = self.launch("--version", distro=distro)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"Invalid WSL distribution name", result.stderr)

    def test_missing_desktop_environment_is_reported(self):
        result = self.launch()
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"environment missing", result.stdout)


@unittest.skipUnless(importlib.util.find_spec("PyQt5"), "requires the desktop environment")
class DesktopWindowTest(unittest.TestCase):
    """Open the real window without a display, WSL or any other process."""

    SCRIPT = """
import subprocess
def refuse(*args, **kwargs):
    raise AssertionError("The window started a process")
subprocess.Popen = refuse
from PyQt5.QtWidgets import QApplication
import studio.webhost
from desktop import Window
app = QApplication([])
window = Window()
window.show()
examples = {window.demos.itemData(i) for i in range(window.demos.count())} - {None}
for name in examples:
    window.demos.activated.emit(window.demos.findData(name))
    app.processEvents()
    assert window.valid_panel and window.export_btn.isEnabled(), name
    assert not window.preview.image.isNull(), name
print(window.locale_button.text(), *sorted(examples))
"""

    def test_window_shows_every_bundled_example_in_both_languages(self):
        for lang, other in (("en", "Français"), ("fr", "English")):
            env = {**os.environ, "READPLATE_LANG": lang, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
            with self.subTest(lang=lang):
                result = subprocess.run(
                    [sys.executable, "-B", "-c", self.SCRIPT],
                    cwd=install.ROOT,
                    env=env,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.split(), [other, *sorted(DEMOS)])
