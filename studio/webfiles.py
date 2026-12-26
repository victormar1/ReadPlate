"""Translate native picker choices to opaque handles within one local session."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import weakref
from pathlib import Path

from readplate.audit import file_digest
from readplate.examples import DEMOS, ROOT, demo_job
from readplate.sidecars import sidecars
from studio import projects
from studio.webpipe import WebError

SOURCES = projects.SOURCES
SESSION = re.compile(r"studio-[a-z0-9_]{8}")  # The exact names made by tempfile below.
# Windows and WSL cannot see each other's locks on a shared drive.
OWNER = f"session-{os.name}.lock"


def _redirected(path):
    status = os.lstat(path)
    reparse = getattr(status, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(status.st_mode) or bool(reparse)


def _claim(file, path):
    """Hold a lock that the system releases when its process ends, for whatever reason.

    Unlike a stored process ID, it cannot be mistaken for a later process.
    """
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # On Linux another companion may have deleted the file before this lock.
        return os.path.samestat(os.fstat(file.fileno()), os.lstat(path))
    except (BlockingIOError, PermissionError, FileNotFoundError):
        return False


def _discard(folder, file):
    """Delete a claimed folder without following links. The owner record goes last."""
    try:
        for entry in list(os.scandir(folder)):
            if entry.name == OWNER:
                continue
            if entry.is_dir(follow_symlinks=False) and not _redirected(entry.path):
                shutil.rmtree(entry.path)
            else:
                os.unlink(entry.path)
        if os.name == "nt":
            file.close()  # Windows cannot delete an open file.
        os.unlink(folder / OWNER)
        file.close()
        os.rmdir(folder)
    except OSError:
        pass  # The next start finds the record and resumes.
    finally:
        file.close()


class SessionFolder:
    """A private working folder whose owner can be proved alive or dead."""

    def __init__(self, parent):
        for _ in range(8):
            path = Path(tempfile.mkdtemp(prefix="studio-", dir=parent))
            file = (path / OWNER).open("xb")
            # A companion starting at this instant can claim the folder first. Leave it alone.
            if _claim(file, path / OWNER):
                self.path = path
                self.close = weakref.finalize(self, _discard, path, file)
                return
            file.close()
        raise OSError("Cannot reserve a session folder.")


def remove_abandoned(parent):
    """Delete the folders of dead sessions. Return how many have no owner record."""
    unknown = 0
    for entry in list(os.scandir(parent)):
        folder = Path(entry.path)
        try:
            if not SESSION.fullmatch(entry.name) or _redirected(folder) or not folder.is_dir():
                continue
            if not os.path.lexists(folder / OWNER):
                unknown += 1
                continue
            if _redirected(folder / OWNER):
                continue
            file = (folder / OWNER).open("r+b")
        except OSError:
            continue  # Closed by its owner in the meantime.
        if _claim(file, folder / OWNER):
            _discard(folder, file)
        file.close()
    return unknown


def invalid():
    return WebError("invalid", "Check the selected files, settings and local operation.")


def _path(kind, value):
    """Require absolute local paths throughout, including private revision bindings."""
    path = Path(value)
    raw = str(path)
    if (
        not path.is_absolute()
        or raw.startswith(("//", "\\\\"))
        or ".." in path.parts
        or not raw.isprintable()
        or raw != raw.strip()
        or (os.name == "posix" and "\\" in raw)
    ):
        raise invalid()
    if os.name == "nt":
        import ctypes

        if (
            len(path.drive) != 2
            or ":" in raw[2:]
            or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6)
        ):
            raise invalid()
    if path.resolve(strict=True) != path:
        raise invalid()
    if kind == "output":
        if not path.is_dir():
            raise invalid()
    elif not path.is_file() or (kind == "project" and path.name != "project.json"):
        raise invalid()
    for index in sidecars(path, kind):
        if index.is_symlink() or (index.exists() and not index.is_file()):
            raise invalid()
    return path


def snapshot(jobs):
    """Do not resolve a moved alias into a new source when checking a proof."""
    try:
        for role, value in {(r, job[r]) for job in jobs for r in SOURCES if job.get(r)}:
            _path(role, value)
        return projects.source_snapshot(jobs)
    except (ValueError, OSError, RuntimeError):
        raise stale() from None


def stale():
    return WebError("stale", "The source, index or preview changed. Render again.")


def layout(value):
    if not isinstance(value, dict) or set(value) - (projects.LAYOUT.keys() | {"frames"}):
        raise WebError("invalid", "Unsupported plate options. Use the original desktop or CLI recipe.")
    return {**projects.LAYOUT, **value}


class Bindings:
    def __init__(self):
        self.items = {}

    def bind(self, kind, value):
        try:
            if kind not in (*SOURCES, "project", "output"):
                raise invalid()
            path = _path(kind, value)
            status = path.stat()
        except (OSError, ValueError, RuntimeError, TypeError):
            raise WebError("handle", "Choose a local file or folder without redirected paths.") from None
        identity = (kind, path, status.st_dev, status.st_ino)
        handle = next((h for h, item in self.items.items() if item == identity), None)
        if not handle:
            handle = secrets.token_urlsafe(24)
            self.items[handle] = identity
        return dict(handle=handle, name=path.name or path.anchor)

    def get(self, kind, handle):
        if not isinstance(handle, str) or handle not in self.items or self.items[handle][0] != kind:
            raise WebError("handle", "Pick this file or folder in the current window.")
        _, path, device, inode = self.items[handle]
        try:
            status = _path(kind, path).stat()
            if (status.st_dev, status.st_ino) != (device, inode):
                raise invalid()
        except (OSError, ValueError, RuntimeError):
            raise WebError(
                "handle", "A selected file or folder was moved or replaced. Choose it again."
            ) from None
        return path

    def decode(self, job):
        """Only settings and handles pass through. The client cannot choose a path or worker op."""
        if not isinstance(job, dict) or job.keys() - {*SOURCES, "names", "sample", "settings", "zoom"}:
            raise invalid()
        data = {k: str(self.get(k, job[k])) if job.get(k) not in (None, "") else "" for k in SOURCES}
        for k in ("sample", "zoom"):
            v = job.get(k) if job.get(k) is not None else ""
            if not isinstance(v, str) or not v.isprintable():
                raise invalid()
            data[k] = v
        try:
            checked = projects.checked_job(dict(data, settings=job.get("settings")))
        except ValueError as exc:
            raise WebError("invalid", str(exc)) from None
        if checked["settings"]["phase"] == "whatshap" and not (checked["vcf"] and checked["fasta"]):
            raise WebError("phase", "WhatsHap requires a phased VCF and the reference FASTA.")
        return checked

    def encode(self, job):
        public = projects.checked_job(job)
        public["names"] = {}
        for role in SOURCES:
            if public[role]:
                binding = self.bind(role, public[role])
                public["names"][role] = binding["name"]
                public[role] = binding["handle"]
        return public

    def demo(self, key):
        if key not in DEMOS:
            raise invalid()
        return dict(job=self.encode(demo_job(key)))

    def demo_plate(self):
        plan = json.loads((ROOT / "examples/plate.json").read_text(encoding="utf-8-sig"))
        jobs = []
        for item in plan["jobs"]:
            job = demo_job(item["demo"])
            job["settings"].update(item.get("settings", {}))
            job["zoom"] = item.get("zoom")
            jobs.append(self.encode(job))
        return dict(jobs=jobs, options=layout(plan["options"]))

    def open(self, project):
        selected = self.get("project", project)
        try:
            # Check the bindings before read_project opens sources for identity checks.
            local = selected.with_name("sources.local.json")
            sums = selected.with_name("checksums.json")
            docs = [selected, local, sums]
            if any(
                not p.is_file() or p.is_symlink() or p.resolve() != p or p.stat().st_size > 2 * 1024**2
                for p in docs
            ):
                raise invalid()
            before = [file_digest(p) for p in docs]
            data = json.loads(projects.load_json(local))
            if not 1 <= len(data["sources"]) <= 28:
                raise invalid()
            sources = [entry["paths"] for entry in data["sources"].values()]
            identities = snapshot(sources)
            views = []
            jobs, options, warnings = projects.read_project(selected, workspace=views)
            if warnings or before != [file_digest(p) for p in docs] or identities != snapshot(sources):
                raise invalid()
            encoded = [self.encode(j) for j in jobs]
            if identities != snapshot(jobs + [v["job"] for v in views]):
                raise invalid()
            return dict(
                jobs=encoded,
                options=layout(options),
                views=[dict(job=self.encode(v["job"]), style=v["style"]) for v in views],
            )
        except (OSError, AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            raise WebError(
                "invalid_project",
                "Cannot reopen this revision. Check the original files, indexes, settings and checksums. "
                "Use Desktop to inspect an altered working copy.",
            ) from None
