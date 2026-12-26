"""Session-scoped Web Studio actions. No browser path or arbitrary worker commands."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from readplate.audit import file_digest, verify_bundle
from readplate.publication import check_style
from readplate.settings import EXPORT_STYLE, region_parts
from studio import projects, webpipe
from studio.webfiles import Bindings, SessionFolder, invalid, layout, snapshot, stale
from studio.webpipe import WebError, Worker, cancelled

# Keep at most one export copy per single-panel result. A comparison also
# depends on A, so retiring A retires both copies in the same operation.
DEPENDENTS = {
    "panel": ("comparison", "print_panel", "print_comparison"),
    "comparison": ("print_comparison",),
}


@dataclass
class Proof:
    slot: str
    folder: Path
    jobs: list
    identity: dict
    digest: str
    rows: list | None
    options: dict | None

    @property
    def plate(self):
        return self.slot == "plate"

    @property
    def manifest(self):
        return self.folder / ("plate.json" if self.plate else "report.json")

    def verify(self):
        if self.identity != snapshot(self.jobs):
            raise stale()
        try:
            if (
                self.folder.is_symlink()
                or self.folder.resolve() != self.folder
                or file_digest(self.manifest) != self.digest
            ):
                raise ValueError
            record = verify_bundle(self.folder, plate=self.plate)
            if record["unverified_formats"] or file_digest(self.manifest) != self.digest:
                raise ValueError
            return record
        except (ValueError, OSError):
            raise WebError("integrity", "The preview or its files have changed. Render again.") from None


class WebEngine:
    """One local workspace and one active worker command at a time."""

    def __init__(self, progress=None):
        self._panel = None  # The plate panel that the engine is preparing.
        self._worker = Worker(self._step)
        self._progress = progress or (lambda step: None)
        self._serial = threading.Lock()
        self._gate = threading.Lock()
        self._abort = threading.Event()
        self._closed = self._busy = False
        self._files = Bindings()
        self._proofs = {}
        projects.PRIVATE.mkdir(exist_ok=True, parents=True)
        if projects.PRIVATE.resolve() != projects.PRIVATE:
            raise WebError("io", "Use a private workspace without redirected paths.")
        self._workspace = SessionFolder(projects.PRIVATE)
        self._root = self._workspace.path

    def _step(self, message):
        if panel := re.fullmatch(r"Preparing panel (\d+)/\d+", message):
            self._panel = int(panel[1]) - 1
        elif message == "Assembling the vector plate":
            self._panel = None
        self._progress(message)

    def bind(self, kind, path):
        with self._serial:
            if self._closed:
                raise WebError("closed", "The local session is closed.")
            return self._files.bind(kind, path)

    def _abort_if_requested(self):
        if self._abort.is_set():
            raise cancelled()

    def cancel(self, grace=None):
        with self._gate:
            if self._busy:
                self._abort.set()
                self._worker.cancel(grace)

    def close(self, grace=None):
        """End the session within a bounded time, even if the engine no longer answers."""
        with self._gate:
            self._closed = True
        self.cancel(grace)
        # The active request ends after the worker does. Do not wait for it any longer.
        held = self._serial.acquire(timeout=2 + (webpipe.GRACE if grace is None else grace))
        try:
            self._worker.stop(grace)
            self._proofs.clear()
            self._files.items.clear()
            self._workspace.close()
        finally:
            if held:
                self._serial.release()

    def _forget(self, *slots):
        for slot in slots:
            proof = self._proofs.pop(slot, None)
            if proof is not None:
                shutil.rmtree(proof.folder, ignore_errors=True)

    def _clear(self):
        self._worker.stop()
        self._files.items.clear()
        self._forget(*self._proofs)
        return {}

    def dispatch(self, action, payload):
        if not self._serial.acquire(blocking=False):
            raise WebError("busy", "Another operation is running.")
        try:
            with self._gate:
                if self._closed:
                    raise WebError("closed", "The local session is closed.")
                self._abort.clear()
                self._busy = True
            actions = {
                "demo": self._files.demo,
                "style": self._style,
                "demo_plate": self._files.demo_plate,
                "open": self._files.open,
                "contigs": self._contigs,
                "render": self._render,
                "restyle": self._restyle,
                "inspect": self._inspect,
                "check": self._check,
                "compare": self._compare,
                "compose": self._compose,
                "save": self._save,
                "export": self._export,
                "clear": self._clear,
            }
            if not isinstance(payload, dict) or action not in actions:
                raise invalid()
            result = actions[action](**payload)
            with self._gate:
                self._abort_if_requested()
                self._busy = False
            return result
        except WebError:
            raise
        except OSError:
            raise WebError(
                "io", "Check local file access, free disk space and the output folder."
            ) from None
        except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
            raise invalid() from None
        finally:
            # A failure or a cancellation leaves the earlier results in place.
            with self._gate:
                self._busy = False
            self._serial.release()

    def _call(self, op, **args):
        return self._worker.call(self._abort, op, **args)

    def _contigs(self, bam):
        path = str(self._files.get("bam", bam))
        return dict(contigs=self._call("inspect", bam=path)["contigs"])

    def _current(self, id, *slots):
        """Recheck sources and files. A result stays valid when the engine restarts."""
        for slot in slots or self._proofs:
            proof = self._proofs.get(slot)
            if proof and proof.folder.name == id:
                try:
                    proof.verify()
                    parent = "panel" if slot == "comparison" else slot.removeprefix("print_")
                    if parent != slot:
                        self._current(self._proofs[parent].folder.name, parent)
                except WebError:
                    # Once drift is observed, removing a changed sidecar must not
                    # resurrect the old result. A comparison depends on its parent.
                    self._forget(slot, *DEPENDENTS.get(slot, ()))
                    raise
                return proof
        raise stale()

    def _check(self, id):
        self._current(id)
        return dict(valid=True)

    def _accept(self, slot, proof):
        """Replace the previous result, but only when the new one is complete and wanted."""
        replaced = (slot, *DEPENDENTS.get(slot, ()))
        with self._gate:
            self._abort_if_requested()
            self._busy = False  # Too late to cancel.
            old = [self._proofs.pop(name) for name in replaced if name in self._proofs]
            self._proofs[slot] = proof
        for previous in old:
            shutil.rmtree(previous.folder, ignore_errors=True)

    def _build(self, slot, jobs, options=None, check=None, reference=None):
        identity = snapshot(jobs)
        dest = self._root / secrets.token_urlsafe(24)
        try:
            if slot == "plate":
                reply = self._call("compose", jobs=jobs, options=options, out=str(dest))
            else:
                op = "comparison" if slot == "comparison" else "render"
                reply = self._call(op, job={**jobs[0], "out": str(dest)})
            self._abort_if_requested()
            proof = Proof(slot, dest, jobs, identity, "", reply.get("rows"), options)
            proof.digest = file_digest(proof.manifest)
            if json.loads(proof.manifest.read_text(encoding="utf-8")) != reply["report"]:
                raise WebError("integrity", "The saved report differs from the engine result.")
            stem = "plate" if proof.plate else "figure"
            record = proof.verify()
            svg = (dest / f"{stem}.svg").read_bytes()
            if hashlib.sha256(svg).hexdigest() != record["svg_sha256"]:
                raise WebError("integrity", "The original SVG has changed.")
            data = dict(
                id=dest.name,
                report=reply["report"],
                svg=svg.decode("utf-8"),
                methods=(dest / "methods.txt").read_text(encoding="utf-8"),
            )
            # Keep reports and article text in English. Translate warnings only
            # for the local view, including when switching languages later.
            report = data["report"]
            preflight = report.get("preflight", {})
            warnings = [
                *report.get("warnings", []),
                *preflight.get("warnings", []),
                preflight.get("phase_note"),
            ]
            data["warnings_fr"] = {w: webpipe.french(w) for w in warnings if isinstance(w, str) and w}
            if proof.plate:
                data.update(
                    jobs=[self._files.encode(j) for j in jobs],
                    options=dict(options),
                    legend=(dest / "legend.txt").read_text(encoding="utf-8"),
                )
            else:
                with (dest / "depth.tsv").open(encoding="utf-8") as table:
                    next(table)
                    depth = [int(line.rsplit("\t", 1)[1]) for line in table]
                data.update(job=self._files.encode(jobs[0]), depth=depth)
                if slot != "comparison":
                    data["cached"] = reply["cached"]
                if slot == "panel":
                    data["rows"] = reply["rows"]
            if check is not None:
                check(data["report"])
            if reference is not None:
                original = self._current(reference, "plate")
                if original.identity != identity:
                    raise stale()

                def evidence(folder):
                    records = json.loads((folder / "panels.json").read_text(encoding="utf-8"))
                    keys = (
                        "analysis",
                        "available",
                        "shown",
                        "excluded",
                        "sampled_events",
                        "max_depth",
                        "min_depth",
                    )
                    return [[record[key] for key in keys] for record in records]

                if evidence(original.folder) != evidence(dest):
                    raise WebError(
                        "integrity", "The export counts changed. Render the original panel again."
                    )
            proof.verify()
            self._accept(slot, proof)
            return data
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise

    def _style(self, document):
        try:
            return dict(settings=check_style(document))
        except ValueError as exc:
            raise WebError("invalid", str(exc)) from None

    def _render(self, job):
        return self._build("panel", [self._files.decode(job)])

    def _restyle(self, id, settings):
        """Render a verified copy, keeping the source panel and comparison available."""
        if not isinstance(settings, dict) or settings.keys() - EXPORT_STYLE:
            raise invalid()
        source = self._current(id, "panel", "comparison")
        base = source.jobs[0]
        try:
            job = projects.checked_job({**base, "settings": {**base["settings"], **settings}})
        except ValueError as exc:
            raise WebError("invalid", str(exc)) from None

        def unchanged(report):
            self._current(id, source.slot)
            original = json.loads(source.manifest.read_text(encoding="utf-8"))
            tables = ("depth.tsv", "sampling.tsv", "mismatches.tsv")
            before, after = (r["preflight"]["support_sha256"] for r in (original, report))
            if any(before[k] != after[k] for k in tables) or any(
                original[k] != report[k]
                for k in ("analysis", "available", "shown", "excluded", "sampled_events")
            ):
                raise WebError("integrity", "The export counts changed. Render the original panel again.")

        return self._build("print_" + source.slot, [job], check=unchanged)

    def _compose(self, jobs, options=None, reference=None):
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= 26:
            raise WebError("invalid", "Choose between 1 and 26 panels.")
        options = layout({} if options is None else options)
        decoded = []
        try:
            for i, job in enumerate(jobs):
                self._panel = i
                decoded.append(self._files.decode(job))
                snapshot(decoded[-1:])
            self._panel = None
            if reference is not None:
                source = self._current(reference, "plate")

                def inputs(job):
                    return {
                        **job,
                        "settings": {k: v for k, v in job["settings"].items() if k not in EXPORT_STYLE},
                    }

                if list(map(inputs, decoded)) != list(map(inputs, source.jobs)):
                    raise invalid()
            return self._build("plate", decoded, options, reference=reference)
        except WebError as exc:
            if self._panel is None or exc.code in ("cancelled", "engine"):
                raise
            raise WebError(exc.code, f"Panel {chr(65 + self._panel)} · {exc}") from None
        finally:
            self._panel = None

    def _inspect(self, id):
        panel = self._current(id, "panel")
        result = self._call("inspect_rows", job=panel.jobs[0])
        self._current(id, "panel")
        # The engine may have restarted since the render. Compare with the rows of the figure.
        shown = {row["index"]: row for row in result["rows"] if row["shown"]}
        if len(shown) != len(panel.rows) or any(
            row != {key: shown.get(row["index"], {}).get(key) for key in row} for row in panel.rows
        ):
            self._forget("panel", *DEPENDENTS["panel"])
            raise stale()
        return dict(rows=result["rows"], report=result["report"])

    def _reference_hash(self, path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024**2), b""):
                self._abort_if_requested()
                digest.update(chunk)
        return digest.digest()

    def _compare(self, id, job):
        panel = self._current(id, "panel")
        a, b = panel.jobs[0], self._files.decode(job)
        before = snapshot([b])
        if (
            a["settings"]["region"] != b["settings"]["region"]
            or a.get("zoom") != b.get("zoom")
            or a["settings"]["width_mm"] != b["settings"]["width_mm"]
        ):
            raise WebError("comparison", "Match the parent region, detail and panel width first.")
        same_bam = os.path.samefile(a["bam"], b["bam"])
        if same_bam and a["settings"]["phase"] == b["settings"]["phase"]:
            raise WebError("comparison", "Choose another BAM or CRAM, or compare HP with WhatsHap.")
        if not a["fasta"] or not b["fasta"]:
            raise WebError("comparison", "Select the same reference FASTA for both tracks.")
        same_reference = os.path.samefile(a["fasta"], b["fasta"])
        if not same_reference and self._reference_hash(a["fasta"]) != self._reference_hash(b["fasta"]):
            raise WebError("comparison", "Reference FASTA files differ. Check the assembly.")
        chrom = region_parts(a["settings"]["region"])[0]
        if not same_bam:
            sizes = [self._call("inspect", bam=x["bam"])["contigs"].get(chrom) for x in (a, b)]
            if sizes[0] != sizes[1]:
                raise WebError("comparison", "The selected contig differs between the alignment files.")

        def aligned(report):
            self._current(id, "panel")
            if before != snapshot([b]):
                raise stale()
            original = json.loads(panel.manifest.read_text(encoding="utf-8"))["preflight"]
            if any(original[k] != report["preflight"][k] for k in ("x0", "x1")):
                raise WebError("comparison", "Align the horizontal plot margins to compare the tracks.")

        result = self._build("comparison", [b], check=aligned)
        result["comparison"] = dict(
            source="same_bam" if same_bam else "distinct_files",
            reference="same_file" if same_reference else "same_bytes",
            depth="independent",
        )
        return result

    def _publish(self, proof, output, writer):
        parent = self._files.get("output", output)
        if parent.is_relative_to(self._root):
            raise invalid()
        # The existing desktop writer checks source and staged hashes. Hold its
        # result privately until we have also rechecked the inputs and cancellation.
        with tempfile.TemporaryDirectory(prefix=".readplate-", dir=parent) as tmp:
            stage = writer(Path(tmp))
            names = sorted(f.name for f in stage.iterdir())
            self._current(proof.folder.name)
            self._files.get("output", output)
            final = parent / stage.name
            with self._gate:
                self._abort_if_requested()
                if os.path.lexists(final):
                    raise FileExistsError
                stage.rename(final)
                self._busy = False
        return dict(name=final.name, files=names)

    def _export(self, id, output, article=False, formats=None):
        proof = self._current(id)
        if formats is None:
            formats = ["pdf", "svg", "png"]
        if (
            type(article) is not bool
            or not isinstance(formats, list)
            or not formats
            or any(fmt not in ("pdf", "svg", "png") for fmt in formats)
        ):
            raise invalid()
        return self._publish(
            proof,
            output,
            lambda dst: projects.export_files(
                proof.folder,
                dst,
                plate=proof.plate,
                article=article,
                formats=formats,
                expected=proof.digest,
            ),
        )

    def _save(self, id, output, views=None):
        proof = self._current(id, "plate")
        if views is None:
            views = []
        if not isinstance(views, list) or len(views) > 2:
            raise invalid()
        workspace = []
        dependencies = []
        for slot, ids in zip(("panel", "comparison"), views):
            if not isinstance(ids, dict) or ids.keys() - {"id", "style"}:
                raise invalid()
            source = self._current(ids["id"], slot)
            dependencies.append(source)
            style = None
            if ids.get("style"):
                copy = self._current(ids["style"], "print_" + slot)
                dependencies.append(copy)
                style = {key: copy.jobs[0]["settings"][key] for key in sorted(EXPORT_STYLE)}
            workspace.append(dict(job=source.jobs[0], style=style))

        def write(dst):
            stage = projects.project(
                dst,
                proof.jobs,
                proof.options,
                proof.folder,
                snapshot=proof.identity,
                expected=proof.digest,
                workspace=workspace,
            )
            for view in dependencies:
                self._current(view.folder.name, view.slot)
            return stage

        return self._publish(proof, output, write)
