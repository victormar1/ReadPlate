"""Local TSV series and composition manifests.

The private checkpoint stores only alias keys, dependency fingerprints and
integrity checks. A failed or changed panel never overwrites an earlier one.
"""

from __future__ import annotations

import csv
import fcntl
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path

from . import __version__
from .audit import verify_bundle
from .engine import SOURCES, Session, stamp, validated_job
from .examples import DEMOS, demo_job
from .messages import tr
from .settings import Settings, region_parts
from .sources import input_file, inspect_bam, local, new_target, source_stamp
from .worker import error_info

_TYPES = {f.name: f.type for f in fields(Settings)}
_FIELDS = set(SOURCES) | set(_TYPES) | {"demo", "id", "sample", "zoom"}
_PRODUCTS = (
    "figure.png",
    "figure.svg",
    "figure.pdf",
    "report.json",
    "depth.tsv",
    "mismatches.tsv",
    "sampling.tsv",
    "methods.txt",
    "settings.json",
)


def _typed(key, value):
    kind = _TYPES[key]
    if kind == "str":
        return value
    if kind == "bool" and value.lower() in ("true", "1", "yes", "oui", "false", "0", "no", "non"):
        return value.lower() in ("true", "1", "yes", "oui")
    try:
        if kind.startswith("float"):
            return float(value.replace(",", "."))
        if kind.startswith("int"):
            return int(value)
    except ValueError:
        pass
    raise ValueError(tr("Invalid value in column {}.", key))


def _paths(job, base):
    job = dict(job)
    if "demo" in job:
        if job["demo"] not in DEMOS or any(job.get(k) for k in (*SOURCES, "sample")):
            raise ValueError(tr("Unknown demo or demo combined with external input files."))
        demo = demo_job(job.pop("demo"))
        demo["settings"].update(job.pop("settings", {}))
        job = {**demo, **job}
    for key in SOURCES:
        value = job.get(key)
        if value:
            name = str(value).replace("\\", "/")
            if name.startswith("/") or "://" in name or re.match("^[a-zA-Z]:", name):
                job[key] = str(local(name))
            else:
                job[key] = str(local(base / name))
    return job


def load_plan(filename):
    path = input_file(filename, "JSON")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if path.name == "project.json" and isinstance(data, dict) and data.get("schema") == 1:
        from studio.projects import read_project

        jobs, options, warnings = read_project(path)
        if warnings:
            raise ValueError(tr("Cannot replay this revision. ") + " ".join(warnings))
        return {"jobs": jobs, "options": options}
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("jobs"), list)
        or not isinstance(data.get("options", {}), dict)
    ):
        raise ValueError(tr("Expected a plate JSON object with a jobs list and optional options object."))
    return {"jobs": [_paths(job, path.parent) for job in data["jobs"]], "options": data.get("options", {})}


def read_manifest(filename, *, snapshots=None):
    """Check all rows before rendering. Return only nonidentifying row errors."""
    path = input_file(filename, "TSV")
    try:
        return _read_rows(path, snapshots if snapshots is not None else {})
    except (csv.Error, UnicodeError) as exc:
        raise ValueError(tr("Invalid TSV syntax. Check quotation marks and UTF-8 encoding.")) from exc


def _read_rows(path, snapshots):
    jobs, errors, seen, dictionaries = [], [], set(), {}
    with path.open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src, delimiter="\t", strict=True)
        names = reader.fieldnames or []
        if not names or len(set(names)) != len(names) or set(names) - _FIELDS:
            raise ValueError(tr("Missing, unknown or duplicate TSV columns. Use tab separators."))
        for raw in reader:
            number = reader.line_num
            try:
                if None in raw or None in raw.values():
                    raise ValueError(tr("Column count differs from the header."))
                row = {k: v.strip() for k, v in raw.items() if v.strip()}
                alias = row.pop("id", f"P{number - 1:03d}")
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", alias) or alias.lower() in seen:
                    raise ValueError(tr("Invalid or duplicate ID. Use unique ASCII aliases."))
                seen.add(alias.lower())
                settings = {k: _typed(k, row.pop(k)) for k in _TYPES if k in row}
                job = _paths(dict(settings=settings, **row), path.parent)
                if not job.get("bam"):
                    raise ValueError(tr("A BAM or CRAM file is required."))
                base = {k: v for k, v in job.items() if k != "zoom"}
                s, paths = validated_job(**base)
                for role, source in paths.items():
                    if (role, source) not in snapshots:
                        snapshots[role, source] = source_stamp(source, role)
                chrom, start, end = s.validate()
                if job.get("zoom"):
                    zc, left, right = region_parts(job["zoom"])
                    if chrom != zc or left < start or right > end:
                        raise ValueError(tr("Zoom outside the window."))
                if paths["bam"] not in dictionaries:
                    dictionaries[paths["bam"]] = inspect_bam(paths["bam"])
                if end > dictionaries[paths["bam"]].get(chrom, 0):
                    raise ValueError(tr("Contig absent from alignment file or region out of bounds."))
                jobs.append((number, alias, job, paths))
            except (ValueError, TypeError, OSError) as exc:
                errors.append({"line": number, **error_info(exc)})
    if not jobs and not errors:
        raise ValueError(tr("The manifest contains no panels."))
    return jobs, errors


def _digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(tr("Missing or replaced output file."))
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_sources(paths, snapshots):
    observed = stamp(paths)
    if any(snapshots[role, paths[role]] != files for role, files in observed):
        raise ValueError(tr("An input changed during processing. Run the analysis again."))
    return observed


def _signature(job, paths, snapshots, digests):
    sources = _check_sources(paths, snapshots)
    data = {"readplate": __version__, "job": job, "sources": sources}
    if digests is not None:
        # Include every sidecar that can affect retrieval. Cache only for this
        # run and this exact source identity, never just by filename.
        checks = []
        for _, files in sources:
            for entry in files:
                if entry not in digests:
                    digests[entry] = _digest(Path(entry[0]).resolve())
                checks.append(digests[entry])
        _check_sources(paths, snapshots)
        data["sha256"] = checks
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def _candidate(alias, record):
    """Constrain even an unprocessed checkpoint entry to its own panel."""
    if not isinstance(record, dict):
        return None
    identity, name, files = (record.get(k) for k in ("identity", "folder", "files"))
    if not isinstance(identity, str) or not re.fullmatch("[0-9a-f]{64}", identity):
        return None
    stem = f"panel-{alias}-{identity[:12]}"
    if not isinstance(name, str) or not re.fullmatch(re.escape(stem) + r"(?:-[1-9][0-9]{0,17})?", name):
        return None
    if not isinstance(files, dict) or set(files) != set(_PRODUCTS):
        return None
    if not all(isinstance(d, str) and re.fullmatch("[0-9a-f]{64}", d) for d in files.values()):
        return None
    return dict(identity=identity, folder=name, files=files)


def _products(path, job):
    """Bind the on-disk bundle to the expected settings and serialized render."""
    if path.is_symlink() or not path.is_dir():
        raise ValueError(tr("Missing or replaced output file."))
    report = verify_bundle(path, plate=False)
    files = {f"figure.{fmt}": digest for fmt, digest in report["digests"].items()}
    files.update(report["support_sha256"])
    files["report.json"] = _digest(path / "report.json")
    if files.keys() != set(_PRODUCTS):
        raise ValueError(tr("Missing or replaced output file."))
    settings = Settings(**job["settings"])
    settings.validate()
    if json.loads((path / "settings.json").read_text(encoding="utf-8")) != asdict(settings):
        raise ValueError(tr("Missing or replaced output file."))
    if region_parts(report["panels"][0]["region"]) != region_parts(job.get("zoom") or settings.region):
        raise ValueError(tr("Missing or replaced output file."))
    return files


def _intact(folder, previous, identity, job):
    if not previous or previous["identity"] != identity:
        return False
    try:
        return previous["files"] == _products(folder / previous["folder"], job)
    except (OSError, ValueError, RecursionError):
        return False


def _checkpoint(path, state):
    tmp = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".next-", delete=False
    )
    try:
        with tmp:
            tmp.write(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@contextmanager
def _exclusive(folder):
    """The Linux worker locks the directory, not the replaceable checkpoint."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError(tr("A valid ReadPlate batch is required to resume."))
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(
                tr("This batch is already running. Wait for it to finish before resuming.")
            ) from exc
        yield
    finally:
        os.close(fd)


def _load_candidates(path, order):
    if path.is_symlink() or not path.is_file():
        raise ValueError(tr("A valid ReadPlate batch is required to resume."))

    def unique(fields):
        record = dict(fields)
        if len(record) != len(fields):
            raise ValueError(tr("Unknown batch report format."))
        return record

    try:
        old = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError(tr("Unknown batch report format.")) from exc
    if (
        not isinstance(old, dict)
        or old.get("schema") != "readplate-batch/1"
        or old.get("verification") not in ("stat", "sha256")
        or old.get("status") not in ("running", "complete", "incomplete")
        or not isinstance(old.get("order"), list)
        or not isinstance(old.get("panels"), dict)
        or not isinstance(old.get("pending", {}), dict)
    ):
        raise ValueError(tr("Unknown batch report format."))
    previous = {**old.get("pending", {}), **old["panels"]}
    candidates = {alias: entry for alias in order if (entry := _candidate(alias, previous.get(alias)))}
    return candidates, old.get("verification") == "sha256"


def _check_manifest(path, before):
    if source_stamp(path, "manifest") != before:
        raise ValueError(tr("The manifest changed during the batch. Check the TSV and resume."))


def run_batch(filename, out, *, resume=False, validate_only=False, session=None, digest_inputs=False):
    if session is None:
        with Session() as isolated:
            return run_batch(
                filename,
                out,
                resume=resume,
                validate_only=validate_only,
                session=isolated,
                digest_inputs=digest_inputs,
            )
    session.progress(tr("Validating all rows"))
    manifest = input_file(filename, "TSV")
    before = source_stamp(manifest, "manifest")
    snapshots = {}
    jobs, errors = read_manifest(manifest, snapshots=snapshots)
    _check_manifest(manifest, before)
    result = dict(
        count=len(jobs) + len(errors),
        rendered=0,
        reused=0,
        errors=errors,
        validation_only=validate_only,
        panels=[],
    )
    if errors or validate_only:
        return result
    folder = local(out, follow=False) if resume else new_target(out)
    if not resume:
        folder.mkdir(parents=True, exist_ok=False)
    with _exclusive(folder):
        state_path = folder / "batch.json"
        sources = {path for _, path in snapshots}
        if state_path.is_symlink() or state_path.resolve() in sources | {manifest}:
            raise ValueError(tr("A valid ReadPlate batch is required to resume."))
        order = [alias for _, alias, _, _ in jobs]
        pending, strict = _load_candidates(state_path, order) if resume else ({}, False)
        state = dict(
            schema="readplate-batch/1",
            order=order,
            panels={},
            pending=pending,
            manifest_sha256=_digest(manifest),
            verification="sha256" if digest_inputs or strict else "stat",
        )
        _check_manifest(manifest, before)
        return _run_jobs(session, state_path, state, jobs, snapshots, manifest, before, result)


def _run_jobs(session, state_path, state, jobs, snapshots, manifest, before, result):
    folder = state_path.parent
    errors = result["errors"]
    state.update(
        status="running",
        readplate=__version__,
        errors=errors,
    )
    _checkpoint(state_path, state)
    digests = {} if state["verification"] == "sha256" else None
    accepted = {}
    for i, (number, alias, job, paths) in enumerate(jobs, 1):
        session.progress(tr("Batch · panel {}/{}", i, len(jobs)))
        try:
            _check_manifest(manifest, before)
        except (OSError, ValueError) as exc:
            errors.append({"line": 1, **error_info(exc)})
            break
        previous = state["pending"].pop(alias, None)
        try:
            identity = _signature(job, paths, snapshots, digests)
            if _intact(folder, previous, identity, job):
                action = "reused"
                entry = previous
            else:
                stem = f"panel-{alias}-{identity[:12]}"
                name = stem
                suffix = 0
                while os.path.lexists(folder / name):
                    suffix += 1
                    name = f"{stem}-{suffix}"
                session.render(out=folder / name, **job)
                entry = dict(identity=identity, folder=name, files=_products(folder / name, job))
                action = "rendered"
            _check_sources(paths, snapshots)
            state["panels"][alias] = entry
            accepted[alias] = action
        except Exception as exc:
            errors.append({"line": number, **error_info(exc)})
        _checkpoint(state_path, state)
    # A long run may outlive the inputs or products of its first panels.
    # Keep any stale output directories on disk, outside the active result.
    for number, alias, _, paths in jobs:
        if alias not in accepted:
            continue
        entry = state["panels"][alias]
        try:
            _check_sources(paths, snapshots)
            path = folder / entry["folder"]
            if path.is_symlink() or any(_digest(path / p) != entry["files"][p] for p in _PRODUCTS):
                raise ValueError(tr("Missing or replaced output file."))
        except (OSError, ValueError) as exc:
            errors.append({"line": number, **error_info(exc)})
            del state["panels"][alias]
        else:
            result[accepted[alias]] += 1
            result["panels"].append(dict(id=alias, folder=entry["folder"]))
    if not any(item["line"] == 1 for item in errors):
        try:
            _check_manifest(manifest, before)
        except (OSError, ValueError) as exc:
            errors.append({"line": 1, **error_info(exc)})
    if not state["pending"]:
        del state["pending"]
    state["status"] = "incomplete" if errors else "complete"
    _checkpoint(state_path, state)
    return result
