"""One local window, one short-lived credential and one serial scientific session."""

from __future__ import annotations

import base64
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from readplate import __version__
from readplate.examples import ROOT
from readplate.settings import EXPORT_STYLE, Settings
from studio import projects
from studio.typography import font_faces
from studio.webfiles import SessionFolder, remove_abandoned
from studio.webpipe import WebError, cancelled, french

HERE = Path(__file__).resolve().parent
VERSION = 1
ACTIONS = frozenset(
    "demo demo_plate open style render restyle inspect check compose compare export save clear contigs".split()
)
# These pass one atomic point in the engine. A later cancellation cannot undo them.
COMMITTED = frozenset("render restyle compose compare export save clear".split())
TYPES = {
    "bam": "BAM / CRAM (*.bam *.cram)",
    "bed": "BED (*.bed *.bed.gz)",
    "genes": "GTF / GFF3 (*.gtf *.gff *.gff3 *.gz *.bgz)",
    "vcf": "VCF (*.vcf *.vcf.gz)",
    "fasta": "FASTA (*.fa *.fasta *.fna *.fa.gz *.fasta.gz)",
    "project": "ReadPlate (project.json)",
    "output": "",
}
MAX_BODY = 256 * 1024
IDLE = 30 * 60


def pick(kind, lang):
    """Run the native Qt dialog on its own main thread, outside the browser."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QFileDialog, QWidget

    app = QApplication([])
    parent = QWidget(flags=Qt.Tool | Qt.WindowStaysOnTopHint)
    parent.resize(1, 1)
    parent.show()
    parent.activateWindow()
    app.processEvents()
    if kind == "output":
        result = QFileDialog.getExistingDirectory(
            parent, "Dossier de sortie" if lang == "fr" else "Choose a destination"
        )
    else:
        result, _ = QFileDialog.getOpenFileName(
            parent, ("Ouvrir " if lang == "fr" else "Open ") + kind.upper(), "", TYPES[kind]
        )
    print(json.dumps(result, ensure_ascii=True), flush=True)


def page(token, nonce):
    def asset(name):
        return (HERE / name).read_text(encoding="utf-8")

    config = json.dumps(
        dict(
            token=token,
            version=__version__,
            protocol=VERSION,
            defaults=asdict(Settings()),
            exportStyle=sorted(EXPORT_STYLE),
            idle=IDLE,
        )
    )
    icon = base64.b64encode((HERE / "brand.svg").read_bytes()).decode("ascii")
    sample = base64.b64encode((ROOT / "examples/del64/figure.png").read_bytes()).decode("ascii")
    return (
        asset("web.html")
        .replace("@SAMPLE@", sample)
        .replace("@NONCE@", nonce)
        .replace("@CONFIG@", config)
        .replace("@ICON@", icon)
        .replace("@CSS@", font_faces() + asset("web.css"))
        .replace("@JS@", asset("web.js").replace("/* PLATE EDITOR */", asset("plates.js")))
    )


class StudioHost(ThreadingHTTPServer):
    # All credentials are process-local. No URL, cookie or browser storage carries one.
    allow_reuse_address = False
    allow_reuse_port = False

    def __init__(self, engine_factory, picker=None):
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.secret = secrets.token_urlsafe(32)
        self.token = None
        self.ticket = None
        self.picker = picker
        self.picking = None
        self.busy = None
        self.active_id = None
        self.cancelling = False
        self.progress = ""
        self.touched = time.monotonic()
        super().__init__(("127.0.0.1", 0), Handler)
        try:
            self.engine = engine_factory(self.step)
        except BaseException:
            self.server_close()
            raise
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.authority
        self.timeout = 0.35

    def step(self, message):
        self.progress = str(message)[:180]

    def handle_error(self, *args):
        # A disconnected tab must never cause a request traceback with research data.
        pass

    def launch(self, directory):
        if self.ticket or self.closed.is_set():
            raise RuntimeError("The launch ticket was already issued.")
        ticket = Path(directory) / "start.html"
        nonce = secrets.token_urlsafe(18)
        html = (
            f'<!doctype html><meta charset="utf-8"><title>ReadPlate</title>'
            f'<meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            f"script-src 'nonce-{nonce}'; form-action {self.origin}\">"
            f'<form method="post" action="{self.origin}/session">'
            f'<input type="hidden" name="key" value="{self.secret}">'
            f'<button>Open ReadPlate Studio</button></form><script nonce="{nonce}">document.forms[0].submit()</script>'
        )
        with ticket.open("x", encoding="utf-8") as file:
            self.ticket = ticket
            file.write(html)
        return ticket.as_uri()

    def expired(self):
        return time.monotonic() - self.touched > (IDLE if self.token else 90)

    def serve(self):
        while not self.closed.is_set():
            self.handle_request()
            # The tab requests status throughout each job, including the native
            # file picker. An abandoned dialog must not keep the host alive.
            if self.expired():
                self.closed.set()
                self.cancel()

    def cancel(self, target=None):
        with self.lock:
            if self.busy is None or self.cancelling:
                return
            if target is not None and (type(target) is not int or target != self.active_id):
                return
            self.cancelling = True
            child = self.picking
            if child is not None and child.poll() is None:
                child.terminate()
            self.engine.cancel()

    def finish(self, grace=None):
        """Release everything within a bounded time. `grace` shortens the wait for the engine."""
        self.closed.set()
        self.cancel()
        self.server_close()
        task = self.busy
        try:
            self.engine.close(grace)
        finally:
            self.secret = self.token = None
            self.progress = ""
            if self.ticket:
                self.ticket.unlink(missing_ok=True)
        if task is not None and task is not threading.current_thread():
            task.join(timeout=1)  # Its last reply can still leave.

    def choose(self, data):
        kind = data.get("kind")
        if kind not in TYPES:
            raise ValueError()
        if self.picker:
            path = self.picker(kind)
        else:
            command = [
                sys.executable,
                "-E",
                "-s",
                "-B",
                "-m",
                "studio.webhost",
                "--picker",
                kind,
                "fr" if data.get("lang") == "fr" else "en",
            ]
            with self.lock:
                if self.closed.is_set() or self.cancelling:
                    return {"cancelled": True}
                child = self.picking = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            try:
                raw, _ = child.communicate()
                if child.returncode and not self.cancelling:
                    raise WebError("io", "The file picker failed. Check the desktop installation.")
                path = json.loads(raw) if child.returncode == 0 else ""
            finally:
                with self.lock:
                    self.picking = None
        if self.cancelling or self.closed.is_set():
            return {"cancelled": True}
        return self.engine.bind(kind, path) if path else {"cancelled": True}

    def call(self, operation, data, seq):
        if operation in ("close", "status") and data:
            raise ValueError
        if operation == "status":
            with self.lock:
                return {"busy": self.busy is not None, "progress": self.progress}
        if operation in ("close", "cancel"):
            if operation == "close":
                self.closed.set()
                self.cancel()
            else:
                if data and (data.keys() != {"target"} or type(data["target"]) is not int):
                    raise ValueError
                self.cancel(data.get("target"))
            return {}
        with self.lock:
            if self.busy is not None:
                raise Conflict
            if self.closed.is_set() or operation not in ACTIONS | {"pick"}:
                raise ValueError
            self.busy = threading.current_thread()
            self.active_id = seq
            self.cancelling = False
            self.progress = ""
        try:
            if operation == "pick":
                return self.choose(data)
            result = self.engine.dispatch(operation, data)
            if self.cancelling and operation not in COMMITTED:
                raise cancelled()
            return result
        finally:
            with self.lock:
                self.touched = time.monotonic()
                self.busy = self.active_id = None
                self.progress = ""


class Conflict(Exception):
    pass


def _unique(pairs):
    """Keep ambiguous action and setting names out of the protocol."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _reject_constant(_):
    raise ValueError


def failure(seq, code, message):
    return json.dumps(dict(id=seq, ok=False, code=code, error=message, fr=french(message)))


class Handler(BaseHTTPRequestHandler):
    server_version = "ReadPlate"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def send_error(self, code, *args, **kwargs):
        self.respond(code, "Request unavailable.")

    def respond(self, status, body, mime="text/plain", nonce=""):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store, private, max-age=0")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        scripts = f"'nonce-{nonce}'" if nonce else "'none'"
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; "
            f"script-src {scripts}; style-src 'unsafe-inline'; connect-src 'self'; img-src data: blob:; font-src data:",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def do_GET(self):
        self.respond(403, "Session unavailable. Open ReadPlate Studio.cmd to start a new session.")

    def do_POST(self):
        host = self.server
        h = self.headers
        if (
            h.get_all("Host") != [host.authority]
            or host.closed.is_set()
            or host.expired()
            or "Transfer-Encoding" in h
            or len(h.get_all("Content-Length", [])) != 1
            or len(h.get_all("Content-Type", [])) != 1
        ):
            return self.send_error(403)
        length = h["Content-Length"]
        if not length.isascii() or not length.isdigit() or len(length) > 7 or int(length) > MAX_BODY:
            return self.send_error(413)
        size = int(length)
        if self.path == "/session":
            if (
                h.get_all("Origin") != ["null"]
                or h.get_content_type() != "application/x-www-form-urlencoded"
            ):
                return self.send_error(403)
            raw = self.rfile.read(size)
            with host.lock:
                if (
                    host.closed.is_set()
                    or host.expired()
                    or host.token
                    or len(raw) != size
                    or not secrets.compare_digest(raw, urlencode({"key": host.secret}).encode())
                ):
                    return self.send_error(403)
                host.token = secrets.token_urlsafe(32)
                host.secret = None
                host.touched = time.monotonic()
                if host.ticket:
                    try:
                        host.ticket.unlink(missing_ok=True)
                    except PermissionError:
                        # Windows may still have the file open. Its key is
                        # already invalid and finish() retries the removal.
                        pass
            nonce = secrets.token_urlsafe(18)
            return self.respond(200, page(host.token, nonce), "text/html", nonce)
        auth = h.get("X-ReadPlate", "")
        if (
            self.path != "/api"
            or not host.token
            or h.get_all("Origin") != [host.origin]
            or h.get_content_type() != "application/json"
            or not auth.isascii()
            or h.get_all("X-ReadPlate") != [auth]
            or not secrets.compare_digest(auth, host.token)
        ):
            return self.send_error(403)
        raw = self.rfile.read(size)
        if len(raw) != size or host.closed.is_set() or host.expired():
            return self.send_error(403)
        seq = None
        try:
            obj = json.loads(
                raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_reject_constant
            )
            if (
                not isinstance(obj, dict)
                or obj.keys() != {"v", "id", "op", "data"}
                or type(obj.get("v")) is not int
                or obj.get("v") != VERSION
                or type(obj.get("id")) is not int
                or not 1 <= obj["id"] <= 2**53 - 1
                or not isinstance(obj.get("data"), dict)
                or not isinstance(obj.get("op"), str)
            ):
                raise ValueError
            seq = obj["id"]
            host.touched = time.monotonic()
            result = host.call(obj["op"], obj["data"], seq)
            reply = json.dumps(dict(id=seq, ok=True, result=result), allow_nan=False)
        except Conflict:
            reply = failure(seq, "busy", "Wait for the current operation.")
        except WebError as exc:
            reply = failure(seq, exc.code, str(exc))
        except Exception:
            reply = failure(
                seq, "invalid", "Cannot complete the request. Check the input and installation."
            )
        return self.respond(200, reply, "application/json")


@contextmanager
def console_exit():
    """End the session when its console closes, before the system ends this process.

    Windows allows about five seconds after the user closes the window, signs out
    or shuts down. The next start removes whatever could not be deleted in time.
    """
    console = SimpleNamespace(stop=[], done=threading.Event(), closing=False)

    def leave(event):
        console.closing = event != 1
        for stop in console.stop:
            stop.set()
        if console.closing:  # Ctrl+Break only asks. The other events end the process on return.
            console.done.wait(4.5)
        return True

    if os.name == "nt":
        import ctypes

        kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        console.handler = kind(lambda event: event != 0 and leave(event))
        register = ctypes.windll.kernel32.SetConsoleCtrlHandler
        register(console.handler, True)
        restore = [lambda: register(console.handler, False)]
    else:
        restore = [
            lambda number=number, old=signal.signal(number, lambda *_: leave(1)): signal.signal(number, old)
            for number in (signal.SIGHUP, signal.SIGTERM)
        ]
    try:
        yield console
    finally:
        console.done.set()
        for action in restore:
            action()


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--picker" and sys.argv[2] in TYPES:
        pick(*sys.argv[2:])
        return
    from .webengine import WebEngine

    private = projects.PRIVATE
    private.mkdir(mode=0o700, exist_ok=True)
    if private.resolve() != private or private.is_symlink():
        raise ValueError("Invalid workspace.")
    if unknown := remove_abandoned(private):
        print(
            f"{unknown} older studio-* folder(s) in .private have no owner record. "
            "Close the other Studio windows, then check and delete them.",
            flush=True,
        )
    with console_exit() as console:
        folder = SessionFolder(private)
        try:
            host = StudioHost(WebEngine)
            console.stop.append(host.closed)
            try:
                print(
                    "ReadPlate Studio · Local session. Keep this window open. Ctrl+C to stop.", flush=True
                )
                ticket = host.launch(folder.path)
                if os.name == "nt":
                    os.startfile(str(host.ticket))
                else:
                    webbrowser.open(ticket)
                host.serve()
            except KeyboardInterrupt:
                pass
            finally:
                host.finish(grace=1 if console.closing else None)
        finally:
            folder.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, ImportError):
        sys.exit(
            "ReadPlate Studio could not open or close its local workspace. Check the installation and file permissions."
        )
