"""Immutable projects and allowlisted exports. Never put source paths in artwork."""

from __future__ import annotations

import csv
import datetime
import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import asdict, fields
from pathlib import Path

from readplate import __version__
from readplate.audit import file_digest, verify_bundle
from readplate.examples import ROOT, demo_job
from readplate.messages import tr
from readplate.settings import EXPORT_STYLE, Settings, region_parts
from readplate.sidecars import sidecars
from studio.language import ui

PRIVATE = ROOT / ".private"
ART = ("figure.pdf", "figure.svg", "figure.png")
ARCHIVE = ART + (
    "report.json",
    "settings.json",
    "methods.txt",
    "depth.tsv",
    "mismatches.tsv",
    "sampling.tsv",
)
PLATE_ART = ("plate.pdf", "plate.svg", "plate.png", "legend.txt")
SOURCES = ("bam", "fasta", "vcf", "bed", "genes")
ALIGNMENTS = (".bam", ".cram")  # Both use the "bam" role. The engine reads the actual format.
STYLE = {
    "width_mm",
    "height_mm",
    "row_fill",
    "dpi",
    "hp1",
    "hp2",
    "grey",
    "labels",
    "depth_scale",
    "depth_by_hp",
    "grayscale",
    "font_pt",
}
FILTERS = {
    "mapq",
    "per_hp",
    "all_reads",
    "unphased",
    "seed",
    "min_depth",
    "min_alt",
    "min_fraction",
    "min_baseq",
    "min_clip",
    "min_ins",
    "mismatches",
    "clips",
    "insertions",
    "exclude_qcfail",
    "exclude_duplicates",
    "exclude_mapq255",
    "split_reads",
    "anchor",
    "tolerance",
}
LAYOUT = dict(
    columns=2, width_mm=180, panel_height_mm=46, dpi=600, shared_depth=True, legend=True, title=""
)


def local(value):
    name = str(value).strip()
    normalized = name.replace("\\", "/")
    if normalized.startswith("//") or "://" in normalized or not name or "\x00" in name:
        raise ValueError(ui("Choose a local path."))
    if normalized[1:2] == ":" and normalized[2:3] != "/":
        raise ValueError(ui("Enter the full path after the drive letter."))
    if os.name == "posix" and len(normalized) > 2 and normalized[1:3] == ":/" and normalized[0].isalpha():
        return Path("/mnt") / normalized[0].lower() / normalized[3:]
    if os.name == "posix":
        return Path(normalized)
    return Path(name)


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def load_json(path):
    return Path(path).read_text(encoding="utf-8-sig")


def is_cram(path):
    return str(path).strip().strip('"').lower().endswith(".cram")


def lacks_reference(files):
    return is_cram(files["bam"]) and not files["fasta"]


def check_reference(files):
    if lacks_reference(files):
        raise ValueError(ui("CRAM needs its reference. Select the FASTA used to create the file."))


def checked_job(job):
    if not isinstance(job, dict) or not job.get("bam"):
        raise ValueError(ui("This panel needs a BAM or CRAM file."))
    data = {k: str(job.get(k) or "") for k in (*SOURCES, "sample")}
    for k in SOURCES:
        if data[k]:
            local(data[k])
    check_reference(data)
    if not isinstance(job.get("settings"), dict):
        raise ValueError(ui("The panel settings are missing or unreadable."))
    s = Settings(**job["settings"])
    c, a, b = s.validate()
    if job.get("zoom"):
        z, x, y = region_parts(job["zoom"])
        if z != c or not a <= x <= y <= b:
            raise ValueError(ui("A linked detail must stay within its parent panel."))
        data["zoom"] = job["zoom"]
    data["settings"] = asdict(s)
    return data


def stamp(path, full=False, role=None, *, live=False):
    p = (ROOT / local(path)).resolve()
    st = p.stat()
    if not p.is_file():
        raise ValueError(ui("A project input is missing."))
    value = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
    if live:
        # A Windows file ID is useful in memory but is not portable to WSL.
        value["local_id"] = (str(p), st.st_dev, st.st_ino, st.st_ctime_ns)
    if full:
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for chunk in iter(lambda: stream.read(2**20), b""):
                h.update(chunk)
        value["sha256"] = h.hexdigest()
        end = p.stat()
        if (st.st_ino, st.st_size, st.st_mtime_ns) != (end.st_ino, end.st_size, end.st_mtime_ns):
            raise ValueError(ui("A file changed while its checksum was being calculated."))
    if role:
        # Portable index identifiers. A drive or mount prefix is not part of the revision.
        value["indexes"] = {
            str(i): stamp(f, full, live=live) for i, f in enumerate(sidecars(p, role)) if f.exists()
        }
    return value


def new_bundle(parent, prefix, writer):
    """Publish by same-volume directory rename, only after all writes succeeded."""
    parent = local(parent).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    name = prefix + "_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    with tempfile.TemporaryDirectory(prefix=".readplate-", dir=parent) as tmp:
        stage = Path(tmp) / "content"
        stage.mkdir()
        writer(stage)
        final = parent / name
        if final.exists():
            raise FileExistsError(ui("This name is already in use."))
        stage.rename(final)
    return final


def copy_set(src, dst, names):
    for name in names:
        source = Path(src) / name
        if source.is_symlink() or source.stat().st_size == 0:
            raise ValueError(ui("The export is incomplete or contains an unexpected file."))
        shutil.copyfile(source, dst / name)


def verified_copy(source, dst, names, plate, expected=None):
    """Verify before copying, then compare the staged bytes before the directory rename."""
    manifest = "plate.json" if plate else "report.json"
    try:
        original = file_digest(source / manifest)
        if expected is not None and original != expected:
            raise ValueError(ui("The current revision has changed."))
        record = verify_bundle(source, plate=plate)
        if record.get("unverified_formats"):
            raise ValueError(ui("This is an older proof. Render again to verify all formats."))
        digests = {manifest: original, **record["support_sha256"]}
        stem = "plate" if plate else "figure"
        digests.update({f"{stem}.{fmt}": digest for fmt, digest in record["digests"].items()})
        if plate:
            digests["legend.txt"] = record["legend_sha256"]
        copy_set(source, dst, names)
        if file_digest(source / manifest) != original or any(
            file_digest(dst / name) != digests.get(name) for name in names
        ):
            raise ValueError(ui("The copy is incomplete."))
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError(
            ui("The SVG, another file or its report has changed or is incomplete. Render the proof again.")
        ) from exc


def export_files(
    source, parent, *, plate=False, article=False, formats=("pdf", "svg", "png"), expected=None
):
    if article:
        available = PLATE_ART if plate else ART
        files = [f for f in available if f.endswith(".txt") or f.split(".")[-1] in formats]
        if not any(f.endswith((".pdf", ".svg", ".png")) for f in files):
            raise ValueError(ui("Select a graphics format."))
    elif plate:
        files = list(PLATE_ART) + ["plate.json", "methods.txt"]
        if (source / "panels.json").is_file():
            files.append("panels.json")
    else:
        files = ARCHIVE
    return new_bundle(
        parent,
        "Article" if article else "ReadPlate",
        lambda dst: verified_copy(source, dst, files, plate, expected),
    )


def project(
    parent, jobs, options, rendered=None, *, full=False, snapshot=None, expected=None, workspace=()
):
    """Public recipe uses source aliases. The private sibling contains their bindings."""
    if not jobs:
        raise ValueError(ui("Add at least one panel."))
    refs = {}

    def entry(job):
        row = checked_job(job)
        binding = {key: row.pop(key) for key in (*SOURCES, "sample")}
        alias = next((key for key, item in refs.items() if binding == item["paths"]), None)
        if alias is None:
            alias = f"source-{len(refs) + 1}"
            identities = {k: stamp(binding[k], full, k) for k in SOURCES if binding[k]}
            refs[alias] = dict(paths=binding, identity=identities)
        return dict(source=alias, **row)

    manifest = [entry(job) for job in jobs]
    views = [dict(job=entry(view["job"]), style=view.get("style")) for view in workspace]
    private = dict(sources=refs)
    if views:
        private["workspace"] = views
    if rendered and snapshot is not None and snapshot != source_snapshot(jobs):
        raise ValueError(ui("A source changed after rendering. Compose the plate again."))

    def write(dst):
        write_json(
            dst / "project.json", dict(schema=1, version=__version__, panels=manifest, options=options)
        )
        write_json(dst / "sources.local.json", private)
        if rendered:
            verified_copy(
                rendered, dst, PLATE_ART + ("plate.json", "methods.txt", "panels.json"), True, expected
            )
            if snapshot is not None and snapshot != source_snapshot(jobs):
                raise ValueError(ui("A source changed while saving."))
        digest = {f.name: file_digest(f) for f in dst.iterdir()}
        write_json(dst / "checksums.json", digest)

    return new_bundle(parent, "Revision", write)


def source_snapshot(jobs):
    return {
        (role, path): stamp(path, role=role, live=True)
        for role, path in {(k, job.get(k)) for job in jobs for k in SOURCES}
        if path
    }


def read_project(path, *, workspace=None):
    path = local(path)
    if any(
        p.is_symlink()
        for p in (path, path.with_name("sources.local.json"), path.with_name("checksums.json"))
    ):
        raise ValueError(tr("Invalid or incomplete revision checksums."))
    body = json.loads(load_json(path))
    if (
        not isinstance(body, dict)
        or body.get("schema") != 1
        or not isinstance(body.get("panels"), list)
        or not 1 <= len(body["panels"]) <= 26
        or not isinstance(body.get("options"), dict)
    ):
        raise ValueError(tr("Unknown project format."))
    sources = json.loads(load_json(path.with_name("sources.local.json")))
    if not isinstance(sources, dict) or not isinstance(sources.get("sources"), dict):
        raise ValueError(tr("Unreadable source manifest."))
    jobs, warnings = [], []
    sums = path.with_name("checksums.json")
    if sums.is_file():
        files = json.loads(load_json(sums))
        permitted = (
            "project.json",
            "sources.local.json",
            *PLATE_ART,
            "plate.json",
            "panels.json",
            "methods.txt",
        )
        if (
            not isinstance(files, dict)
            or not {"project.json", "sources.local.json"} <= files.keys()
            or set(files) - set(permitted)
        ):
            raise ValueError(tr("Invalid or incomplete revision checksums."))
        if set(files) & set(PLATE_ART + ("plate.json", "panels.json", "methods.txt")) and set(files) != set(
            permitted
        ):
            warnings.append(tr("Invalid or incomplete revision checksums."))
        for name in permitted:
            file = path.with_name(name)
            if (name not in files and file.exists()) or (
                name in files
                and (
                    not file.is_file()
                    or file.is_symlink()
                    or not file.stat().st_size
                    or file_digest(file) != files[name]
                )
            ):
                warnings.append(tr("Changed or missing revision file — {}.", name))
    else:
        warnings.append(tr("Revision checksums missing."))
    for alias, item in sources["sources"].items():
        if isinstance(item, dict) and isinstance(item.get("paths"), dict):
            item["paths"].setdefault("genes", "")  # Absent from revisions saved before 0.4.
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("identity"), dict)
            or not isinstance(item.get("paths"), dict)
            or set(item["paths"]) != set((*SOURCES, "sample"))
            or not all(isinstance(value, str) for value in item["paths"].values())
            or set(item["identity"]) != {k for k in SOURCES if item["paths"][k]}
        ):
            raise ValueError(tr("Unreadable source manifest."))
        for key, original in item["identity"].items():
            if not isinstance(original, dict) or not {"size", "mtime_ns"} <= original.keys():
                raise ValueError(tr("Unreadable source manifest."))
            try:
                current = stamp(
                    item["paths"][key], "sha256" in original, key if "indexes" in original else None
                )
                if current != original:
                    warnings.append(tr("{} · {} changed.", alias, key))
            except OSError:
                warnings.append(tr("{} · {} missing. Edit and replace the panel.", alias, key))

    def resolve(row):
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("source"), str)
            or row["source"] not in sources["sources"]
            or set(row) - {"settings", "source", "zoom"}
        ):
            raise ValueError(tr("Unreadable source manifest."))
        bindings = sources["sources"][row["source"]]["paths"]
        return checked_job({**row, **bindings})

    jobs.extend(resolve(row) for row in body["panels"])
    views = sources.get("workspace", [])
    if not isinstance(views, list) or len(views) > 2:
        raise ValueError(tr("Unreadable source manifest."))
    for view in views:
        if not isinstance(view, dict) or set(view) != {"job", "style"}:
            raise ValueError(tr("Unreadable source manifest."))
        job = resolve(view["job"])
        style = view["style"]
        if style is not None:
            if not isinstance(style, dict) or style.keys() - EXPORT_STYLE:
                raise ValueError(tr("Unreadable source manifest."))
            checked_job({**job, "settings": {**job["settings"], **style}})
        if workspace is not None:
            workspace.append(dict(job=job, style=style))
    return jobs, {**LAYOUT, **body["options"]}, warnings


def import_table(path):
    """Read the same core columns as the CLI. Never write into the input directory."""
    file = local(path)
    result = []
    hints = {f.name: f.type for f in fields(Settings)}
    with file.open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src, delimiter="\t")
        extra = set(reader.fieldnames or ()) - set(hints) - set(SOURCES) - {"sample", "demo", "id", "zoom"}
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(ui("The header is missing or contains duplicate columns."))
        if extra:
            raise ValueError(ui("Unknown columns — ") + ", ".join(sorted(extra)))
        for n, raw in enumerate(reader, 2):
            try:
                if None in raw or None in raw.values():
                    raise ValueError(ui("The column count differs from the header."))
                row = {k: v.strip() for k, v in raw.items() if v.strip()}
                demo = row.get("demo")
                if demo and any(row.get(k) for k in (*SOURCES, "sample")):
                    raise ValueError(ui("Use either a demo or your own paths in each row."))
                job = demo_job(demo) if demo else {"settings": asdict(Settings())}
                for key in SOURCES:
                    if row.get(key):
                        job[key] = str((file.parent / local(row[key])).resolve())
                for key in ("sample", "zoom"):
                    if row.get(key):
                        job[key] = row[key]
                for key, t in hints.items():
                    if not row.get(key):
                        continue
                    v = row[key]
                    if t == "bool":
                        v = {
                            "1": True,
                            "0": False,
                            "true": True,
                            "false": False,
                            "yes": True,
                            "no": False,
                            "oui": True,
                            "non": False,
                        }[v.lower()]
                    elif t.startswith("int"):
                        v = int(v)
                    elif t.startswith("float"):
                        v = float(v.replace(",", "."))
                    job["settings"][key] = v
                result.append(checked_job(job))
            except (KeyError, AttributeError, ValueError, TypeError) as e:
                raise ValueError(ui("Invalid row {} — {}", n, e)) from None
    if not result:
        raise ValueError(ui("No panels to import."))
    return result
