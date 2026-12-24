"""Private JSON Lines worker for Qt, launched with python -m readplate --worker.

The supervisor owns stdin. A persistent local child owns the scientific session
and its process group (including WhatsHap). No service, socket or shared cache.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import signal
import tempfile
import time
from importlib.metadata import PackageNotFoundError, version
from multiprocessing.connection import wait
from pathlib import Path

from . import __version__
from .inspection import public_row
from .messages import tr, use_french


def error_info(exc):
    if isinstance(exc, KeyboardInterrupt):
        return {"code": "cancelled", "error": tr("Calculation cancelled.")}
    if isinstance(exc, (ValueError, TypeError)):
        message = str(exc)
        if isinstance(exc, (TypeError, UnicodeError, json.JSONDecodeError)):
            message = tr("Invalid document or parameter type.")
        elif "invalid literal" in message or "could not convert" in message:
            message = tr("Invalid numeric value.")
        code = "invalid"
        for term, category in (
            ("phas", "phase"),
            ("WhatsHap", "phase"),
            ("VCF", "vcf"),
            ("BAM", "bam"),
            ("FASTA", "fasta"),
            ("CRAM", "cram"),
            ("BED", "bed"),
            ("région", "region"),
            ("region", "region"),
            ("output", "output"),
            ("sortie", "output"),
        ):
            if term.casefold() in message.casefold():
                code = category
                break
        return {"code": code, "error": message}
    if isinstance(exc, OSError):
        return {
            "code": "io",
            "error": tr("Read or write failed. Check permissions and free space."),
        }
    if isinstance(exc, ImportError):
        return {
            "code": "dependency",
            "error": tr("Engine dependency unavailable. Check the installation."),
        }
    return {"code": "internal", "error": tr("Calculation failed. Check the installation and file formats.")}


def diagnose(progress=None):
    """Run real indexed and haplotagged simulations, including vector exports."""
    import pysam

    from .engine import Session
    from .examples import demo_job

    report = dict(
        render=False, cram=False, whatshap=False, versions={"readplate": __version__}, warnings=[]
    )
    for package in ("pysam", "matplotlib", "whatshap"):
        try:
            report["versions"][package] = version(package)
        except PackageNotFoundError:
            report["versions"][package] = None
    with Session(progress) as session, tempfile.TemporaryDirectory(dir=session.root) as tmp:
        for key, name in (("render", "del64"), ("cram", "del64"), ("whatshap", "whatshap")):
            try:
                session.progress(tr("Synthetic test · ") + key)
                dest = Path(tmp) / key
                job = demo_job(name)
                if key == "cram":
                    # Keep even the synthetic reference and its generated index private.
                    fasta, cram = Path(tmp) / "reference.fa", Path(tmp) / "demo.cram"
                    fasta.write_bytes(Path(job["fasta"]).read_bytes())
                    pysam.faidx(str(fasta))
                    pysam.view(
                        "--no-PG",
                        "-T",
                        str(fasta),
                        "-O",
                        "CRAM,version=3.1",
                        "-o",
                        str(cram),
                        job["bam"],
                        catch_stdout=False,
                    )
                    pysam.index(str(cram))
                    job.update(bam=str(cram), fasta=str(fasta))
                result = session.render(dest, **job)
                complete = all((dest / ("figure." + ext)).stat().st_size for ext in ("svg", "pdf", "png"))
                if not complete or result["available"] != {"1": 120, "2": 120, "0": 0}:
                    raise ValueError(tr("Format or count check failed."))
                if result["analysis"]["target"]["by_hp"]["1"]["exact"] != 78:
                    raise ValueError(tr("Target boundary check failed."))
                if key == "whatshap" and result["phase"]["method"] != "WhatsHap haplotag":
                    raise ValueError(tr("WhatsHap did not assign the reads."))
                if key == "cram" and not (
                    result["cram_m5_matched"] and result["bam_index"] == "existing .crai"
                ):
                    raise ValueError(tr("Format or count check failed."))
                report[key] = True
            except Exception as exc:
                report["warnings"].append(key + " — " + error_info(exc)["error"])
    return report


def process_request(session, request):
    op = request.get("op")
    if op == "comparison":
        from .engine import Session

        # A comparison is a second analysis. Keep the primary panel's
        # inspection token and selected rows intact in the main session.
        with Session(session.progress) as other:
            return dict(report=other.render(**request["job"]))
    if op == "render":
        report = session.render(**request["job"])
        rows = [public_row(row) for row in session.last_rows]
        result = dict(report=report, cached=session.cached, rows=rows, timing=session.timing)
        if "id" in request:  # Private worker only. Keep the token out of CLI JSON.
            result["inspection_token"] = session.inspection_token
        return result
    if op == "inspect_rows":
        return session.inspect_rows(request["job"], request.get("inspection_token"))
    if op == "compose":
        report = session.compose(request["jobs"], request["out"], request.get("options"))
        return dict(report=report)
    if op == "special":
        from .sources import input_file, new_target
        from .special import run

        session.progress(tr("Analysing N, SA and MM/ML observations"))
        if request.get("demo_tracks"):
            from .demo_tracks import synthetic_bam

            with tempfile.TemporaryDirectory(dir=session.root) as tmp:
                report = run(
                    synthetic_bam(Path(tmp)),
                    "synA:1-130",
                    new_target(request["out"]),
                    mapq=request.get("mapq", 20),
                    min_ml=request.get("min_ml", 128),
                    dpi=request.get("dpi", 600),
                )
                return dict(report=report)
        report = run(
            input_file(request["bam"], "BAM/CRAM"),
            request["region"],
            new_target(request["out"]),
            fasta=request.get("fasta"),
            mapq=request.get("mapq", 20),
            min_ml=request.get("min_ml", 128),
            dpi=request.get("dpi", 600),
        )
        return dict(report=report)
    if op == "diagnose":
        return dict(report=diagnose(session.progress))
    if op == "survey":
        from .brief import survey

        return dict(report=survey(session, request["bam"], request["settings"], request.get("fasta")))
    if op == "inspect":
        from .sources import inspect_bam

        return dict(contigs=inspect_bam(request["bam"]))
    if op == "clear":
        session.clear()
        return {}
    if op == "batch":
        from .batch import run_batch
        from .engine import Session

        # A series must not replace the interactive preview's selection or
        # read analysis data cached before this batch took its input snapshot.
        with Session(session.progress) as batch:
            result = run_batch(
                request["manifest"],
                request.get("out"),
                validate_only=request.get("validate_only", False),
                resume=request.get("resume", False),
                session=batch,
                digest_inputs=request.get("digest_inputs", False),
            )
        return dict(report=result)
    raise ValueError(tr("Unknown engine operation."))


def _calculator(channel, parent):
    parent.close()
    os.setsid()
    import pysam

    from .engine import Session

    pysam.set_verbosity(0)
    with channel, Session() as session:
        channel.send({"ready": True})
        while True:
            try:
                request = channel.recv()
            except EOFError:
                return
            if request is None:
                return
            session.progress = lambda step: channel.send({"progress": step})
            try:
                result = dict(ok=True, **process_request(session, request))
            except (Exception, KeyboardInterrupt) as exc:
                result = dict(ok=False, **error_info(exc))
            channel.send(result)
            del result  # Release transient inspection data before blocking on the next job.


class _Calculator:
    def __init__(self):
        context = mp.get_context("fork")
        self.channel, end = context.Pipe()
        self.process = context.Process(target=_calculator, args=(end, self.channel))
        self.process.start()
        end.close()
        try:
            self.channel.recv()  # the child now owns its group
        except EOFError:
            self.stop()
            raise ImportError(tr("Engine unavailable.")) from None

    def interrupt(self, sig=signal.SIGINT):
        if self.process.is_alive():
            try:
                os.killpg(self.process.pid, sig)
            except ProcessLookupError:
                pass

    def stop(self):
        try:
            self.channel.send(None)
        except (BrokenPipeError, OSError):
            pass
        self.channel.close()
        self.process.join(2)
        if self.process.is_alive():
            self.interrupt(signal.SIGKILL)
            self.process.join()
        self.process.close()


def _send(token, **message):
    print(json.dumps({"id": token, **message}, ensure_ascii=True, allow_nan=False), flush=True)


def serve():
    """Accept one active job at a time and allow cancellation during native I/O."""
    if os.environ.get("READPLATE_LANG", "en") == "fr":
        use_french()
    runner = None
    pending = []
    active = None
    deadline = None
    incoming = bytearray()
    open_input = True
    try:
        while open_input or active is not None or pending:
            if pending and active is None:
                job = pending.pop(0)
                active = job["id"]
                try:
                    if runner is None:
                        runner = _Calculator()
                    runner.channel.send(job)
                except Exception as exc:
                    _send(active, ok=False, **error_info(exc))
                    active = None
                    continue
            handles = [0] if open_input else []
            if active is not None:
                handles.append(runner.channel)
            timeout = None if deadline is None else max(0, deadline - time.monotonic())
            ready = wait(handles, timeout)
            if not ready and deadline is not None:
                runner.interrupt(signal.SIGKILL)
                runner.stop()
                runner = None
                _send(active, ok=False, **error_info(KeyboardInterrupt()))
                active = deadline = None
                continue
            if runner and runner.channel in ready:
                try:
                    message = runner.channel.recv()
                except EOFError:
                    runner.stop()
                    runner = None
                    message = dict(
                        ok=False, **error_info(KeyboardInterrupt() if deadline else RuntimeError())
                    )
                _send(active, **message)
                if "ok" in message:
                    active = deadline = None
                    if message.get("code") == "cancelled" and runner:
                        # An interrupted native import must not pollute the next job.
                        runner.stop()
                        runner = None
                del message
            if 0 not in ready:
                continue
            data = os.read(0, 65536)
            if not data:
                open_input = False
                if incoming:
                    incoming.extend(b"\n")
            else:
                incoming.extend(data)
            while b"\n" in incoming:
                line, _, incoming = incoming.partition(b"\n")
                if not line.strip():
                    continue
                try:
                    request = json.loads(line.decode("utf-8"))
                    if not isinstance(request, dict) or type(request.get("id")) not in (str, int):
                        raise ValueError(tr("Missing request ID."))
                    if request.get("op") == "cancel":
                        token = request["id"]
                        if token == active and deadline is None:
                            runner.interrupt()
                            deadline = time.monotonic() + 3
                        elif any(job["id"] == token for job in pending):
                            pending = [job for job in pending if job["id"] != token]
                            _send(token, ok=False, **error_info(KeyboardInterrupt()))
                    else:
                        pending.append(request)
                except (ValueError, TypeError) as exc:
                    _send(None, ok=False, **error_info(exc))
    finally:
        if runner is not None:
            if active is not None:
                runner.interrupt()
            runner.stop()
    return 0
