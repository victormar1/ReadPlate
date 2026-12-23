"""Reproducible, per-folder, offline ReadPlate installer. Standard library only."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIP = "pip-26.2.1-py3-none-any.whl"
DISTRO = os.environ.get("READPLATE_WSL", "Ubuntu")
ENGINES = ("3.12", "3.10")  # Locked Linux interpreters, preferred first.


def digest(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sha.update(chunk)
    return sha.hexdigest()


def manifest(text):
    """Allow only explicit local wheel names (including the pip bootstrap)."""
    entries = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ((?:(?:windows|linux)/)?[\w.+-]+\.whl)", line)
        if not match or match[2] in entries:
            raise ValueError("Invalid wheels.lock format.")
        entries[match[2]] = match[1]
    if [name for name in entries if "/" not in name] != [PIP]:
        raise ValueError("Unexpected pip version in wheels.lock.")
    for system in ("windows", "linux"):
        if not any(k.startswith(system + "/") for k in entries):
            raise ValueError("The dependency list is incomplete.")
    return entries


def wanted(name, system=None, engine=None):
    """Keep pip, the wheels of one system and, on Linux, those for one Python version."""
    folder, _, wheel = name.rpartition("/")
    if folder and system and folder != system:
        return False
    abi = re.search(r"-cp3(\d+)-cp3\d+-", wheel)
    return not (engine and folder == "linux" and abi and engine != "3." + abi[1])


def verify(wheels, entries, system=None, engine=None):
    """The bootstrap is always checked, before invoking any code from pip."""
    for name, sha in entries.items():
        if not wanted(name, system, engine):
            continue
        path = wheels / name
        if not path.is_file() or path.resolve() != path or digest(path) != sha:
            raise ValueError(f"The file {name} is missing or does not match wheels.lock.")


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def configure_paths():
    # Keep temporary writes on the application drive. Do not follow redirected
    # directories from another installation or a mounted volume.
    for folder in (ROOT / ".runtime", ROOT / ".runtime" / "tmp", ROOT / ".private"):
        folder.mkdir(exist_ok=True)
        if folder.is_symlink() or folder.resolve() != folder:
            raise ValueError(f"The working folder {folder.name} is redirected.")
    folder = str(ROOT / ".runtime" / "tmp")
    os.environ.update(TEMP=folder, TMP=folder, TMPDIR=folder, MPLCONFIGDIR=str(ROOT / ".runtime" / "mpl"))
    if shutil.disk_usage(ROOT).free < 1_500_000_000:
        raise ValueError("The installation drive needs at least 1.5 GB of free space.")


def restrict_private():
    """Give only the owner, SYSTEM, and local administrators access to .private."""
    script = r"""
$ErrorActionPreference = 'Stop'
$folder = (Get-Item -LiteralPath '.private' -Force).FullName
$acl = [System.Security.AccessControl.DirectorySecurity]::new()
$acl.SetAccessRuleProtection($true, $false)
$ids = @([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')
foreach ($id in $ids) {
    $sid = [System.Security.Principal.SecurityIdentifier]::new($id)
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl',
        'ContainerInherit,ObjectInherit','None','Allow')
    $acl.AddAccessRule($rule)
}
[System.IO.Directory]::SetAccessControl($folder, $acl)
$actual = [System.IO.Directory]::GetAccessControl($folder, 'Access')
if (!$actual.AreAccessRulesProtected) { throw 'ACL inherited' }
$rules = $actual.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier])
if ($rules.Count -ne 3) { throw 'Unexpected ACL' }
foreach ($rule in $rules) {
    if ($rule.IdentityReference.Value -notin $ids -or $rule.AccessControlType -ne 'Allow') {
        throw 'Unexpected ACL principal'
    }
}
"""
    run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script, cwd=ROOT)


def environment_version(envdir):
    """Read the Python version of an environment without starting it."""
    try:
        config = (envdir / "pyvenv.cfg").read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    version = re.search(r"^version *= *(\d+\.\d+)", config, re.M)
    return version and version[1]


def install(system, wheels, entries, version):
    windows = system == "windows"
    envdir = ROOT / (".desktop" if windows else ".venv")
    py = envdir / ("Scripts/python.exe" if windows else "bin/python")
    if envdir.exists() and (
        envdir.resolve() != envdir or envdir.is_symlink() or not (envdir / "pyvenv.cfg").is_file()
    ):
        raise ValueError(f"The existing {envdir.name} folder is not a recognized local environment.")
    existing = environment_version(envdir)
    if existing not in (None, version):
        raise ValueError(
            f"The existing {envdir.name} folder uses Python {existing}, not {version}. "
            "Repair it with that version or install a fresh copy."
        )
    if not py.is_file():
        run(sys.executable, "-I", "-B", "-m", "venv", "--without-pip", envdir)
    # Confirm that dependencies will be installed inside the private prefix.
    test = (
        "import pathlib,sys; p=pathlib.Path; "
        "assert p(sys.prefix).resolve()==p(sys.argv[1]).resolve() and sys.prefix!=sys.base_prefix; "
        "assert f'{sys.version_info.major}.{sys.version_info.minor}'==sys.argv[2]"
    )
    run(py, "-I", "-B", "-c", test, envdir, version)
    packages = [wheels / name for name in sorted(entries) if "/" in name and wanted(name, system, version)]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env.update(PYTHONPATH=str(wheels / PIP), PIP_CONFIG_FILE=os.devnull, PYTHONUTF8="1")
    with tempfile.TemporaryDirectory(dir=ROOT / ".runtime" / "tmp") as work:
        base = [
            py,
            "-s",
            "-B",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--no-input",
        ]
        run(
            *base,
            "install",
            "--no-index",
            "--no-deps",
            "--no-compile",
            "--ignore-installed",
            "--quiet",
            *packages,
            cwd=work,
            env=env,
        )
        run(*base, "check", cwd=work, env=env)
    if windows:
        run(py, "-I", "-B", "-c", "from PyQt5.QtWidgets import QApplication; app=QApplication([])")
    else:
        run(py, "-I", "-B", "-c", "import pysam, matplotlib, whatshap")


def wsl(*args, **kwargs):
    return run("wsl.exe", "-d", DISTRO, "--cd", ROOT, "--exec", *args, **kwargs)


def engine_python():
    """Choose an interpreter in WSL. A repair keeps the version of the existing environment."""
    existing = environment_version(ROOT / ".venv")
    test = "import os,platform,venv; assert platform.machine()=='x86_64' and os.path.isfile('tools/install.py')"
    for version in (existing,) if existing else ENGINES:
        python = "/usr/bin/python" + version
        try:
            wsl(python, "-I", "-B", "-c", test, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            continue
        return python
    choices = " or ".join("/usr/bin/python" + version for version in ENGINES)
    raise ValueError(
        f"The WSL distribution {DISTRO} needs {choices} with venv, and access to this folder. "
        "See docs/installation.md."
    )


def main():
    windows = sys.platform == "win32"
    # --desktop installs the Windows interface alone, for checks on a machine without WSL.
    if sys.argv[1:] not in (([], ["--desktop"]) if windows else (["--engine"],)):
        raise ValueError("Run install.cmd on Windows or setup-linux.sh on Linux.")
    if windows and (str(ROOT).startswith("\\\\") or platform.machine().lower() not in ("amd64", "x86_64")):
        raise ValueError("Choose a local folder on 64-bit Windows.")
    version = "%d.%d" % sys.version_info[:2]
    if version not in (("3.13",) if windows else ENGINES):
        raise ValueError("ReadPlate requires Python 3.13 on Windows and Python 3.12 or 3.10 on Linux.")
    os.chdir(ROOT)
    entries = manifest((ROOT / "wheels.lock").read_text(encoding="ascii"))
    wheels = ROOT / "wheels"
    if not wheels.is_dir() or wheels.resolve() != wheels:
        raise ValueError("The wheels folder is missing or redirected. Extract the entire offline kit.")
    if not windows:
        verify(wheels, entries, "linux", version)
        configure_paths()
        install("linux", wheels, entries, version)
        return
    if sys.argv[1:]:
        verify(wheels, entries, "windows")
        configure_paths()
        restrict_private()
        install("windows", wheels, entries, version)
        return
    print("1/5 Checking SHA-256 checksums for offline dependencies", flush=True)
    verify(wheels, entries)
    print("2/5 Checking WSL, the shared folder and access permissions", flush=True)
    configure_paths()
    restrict_private()
    python = engine_python()
    print("3/5 Installing or repairing the Windows desktop app", flush=True)
    install("windows", wheels, entries, version)
    print("4/5 Installing or repairing the Linux engine. This may take a few minutes.", flush=True)
    wsl(python, "-I", "-B", "-X", "utf8", "tools/install.py", "--engine")
    print("5/5 Testing rendering and haplotagging on synthetic data", flush=True)
    proc = wsl(".venv/bin/python", "-B", "-m", "readplate", "--diagnose", "--json", stdout=subprocess.PIPE)
    payload = json.loads(proc.stdout.decode("utf-8"))
    report = payload["report"]
    if not (payload["ok"] and report["render"] and report["whatshap"]):
        raise ValueError("The synthetic diagnostic failed.")
    print("ReadPlate is ready. Double-click ReadPlate.cmd to start.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(
            f"{Path(exc.cmd[0]).name} failed with exit code {exc.returncode}. See docs/installation.md."
        )
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"Installation stopped. {exc}")
