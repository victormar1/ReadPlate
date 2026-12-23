"""Exercise the real loopback transport with an in-memory scientific session."""

import ast
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from readplate.examples import ROOT
from readplate.messages import FRENCH
from studio import webhost
from studio.webfiles import SessionFolder, remove_abandoned
from studio.webpipe import WebError, cancelled, french


class FakeEngine:
    def __init__(self, step):
        self.step = step
        self.calls = []
        self.started = threading.Event()
        self.stopped = threading.Event()
        self.closed = False

    def dispatch(self, action, data):
        self.calls.append((action, data))
        if action == "render":
            self.step("Reading synthetic alignments")
            self.started.set()
            if not self.stopped.wait(5):
                raise TimeoutError
            raise cancelled()
        if action == "inspect":
            raise OSError("private-sentinel")
        return {"synthetic": True}

    def bind(self, kind, path):
        return {"handle": "opaque", "name": Path(path).name}

    def cancel(self):
        self.stopped.set()

    def close(self, grace=None):
        self.closed = True
        self.grace = grace


class StudioHostTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.picker = Mock(return_value="private-sentinel/synthetic.bam")
        self.host = webhost.StudioHost(FakeEngine, self.picker)
        self.addCleanup(self.host.finish)
        self.host.timeout = 0.02
        self.launch_uri = self.host.launch(folder.name)
        self.key = self.host.secret
        self.thread = threading.Thread(target=self.host.serve, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_listener)

    def stop_listener(self):
        self.host.closed.set()
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def send(self, path, body=b"", *, method="POST", host=None, headers=()):
        """Allow duplicate headers without letting the client merge or replace them."""
        conn = HTTPConnection("127.0.0.1", self.host.server_port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", host or self.host.authority)
            conn.putheader("Content-Length", str(len(body)))
            for key, value in headers:
                conn.putheader(key, value)
            conn.endheaders(body)
            with conn.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            conn.close()

    def bootstrap(self, key=None, origin="null", host=None):
        return self.send(
            "/session",
            urlencode({"key": self.key if key is None else key}).encode(),
            host=host,
            headers=[("Origin", origin), ("Content-Type", "application/x-www-form-urlencoded")],
        )

    def connect(self):
        status, headers, body = self.bootstrap()
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertNotIn("Set-Cookie", headers)
        self.assertFalse(self.key.encode() in body)
        self.assertFalse(self.host.ticket.exists())
        self.token = self.host.token
        self.assertTrue(self.token and self.token.encode() in body)
        self.headers = [
            ("Origin", self.host.origin),
            ("Content-Type", "application/json"),
            ("X-ReadPlate", self.token),
        ]
        return headers, body

    def api(self, action, data=None, seq=7, version=webhost.VERSION):
        request = {"id": seq, "v": version, "op": action, "data": {} if data is None else data}
        status, headers, body = self.send("/api", json.dumps(request).encode(), headers=self.headers)
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertFalse(self.token.encode() in body)
        return json.loads(body)

    def test_one_time_local_ticket_and_no_discovery_via_get(self):
        self.assertEqual(self.host.server_address[0], "127.0.0.1")
        self.assertTrue(self.launch_uri.startswith("file:"))
        self.assertFalse(self.key in self.launch_uri)
        ticket = self.host.ticket.read_text(encoding="utf-8")
        self.assertTrue(self.key in ticket)
        self.assertIn(f'action="{self.host.origin}/session"', ticket)
        self.assertEqual(self.bootstrap(key="incorrect")[0], 403)
        self.assertEqual(self.bootstrap(origin="https://invalid.example")[0], 403)
        self.assertEqual(self.bootstrap(host="invalid.example")[0], 403)
        headers, body = self.connect()
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        policy = headers["Content-Security-Policy"]
        self.assertIn("connect-src 'self'", policy)
        nonce = re.search(r"script-src 'nonce-([^']+)'", policy)
        self.assertIsNotNone(nonce)
        self.assertTrue(f'nonce="{nonce[1]}"'.encode() in body)
        self.assertEqual(self.bootstrap()[0], 403)
        for path in ("/", "/session", "/studio", "/api"):
            with self.subTest(path=path):
                status, headers, body = self.send(path, method="GET")
                self.assertEqual(status, 403)
                self.assertFalse(self.token.encode() in body or self.key.encode() in body)
                self.assertIn("no-store", headers["Cache-Control"])

    def test_page_opts_out_of_browser_services_that_transmit_text(self):
        # Page translation and enhanced spell checking send text to the browser vendor.
        page = self.connect()[1].decode("utf-8")
        for markup in (
            '<html lang="en" translate="no" spellcheck="false">',
            '<meta name="google" content="notranslate">',
        ):
            self.assertTrue(markup in page, f"Missing {markup}")

    def test_page_and_host_share_the_inactivity_limit(self):
        page = self.connect()[1].decode("utf-8")
        self.assertTrue(f'"idle": {webhost.IDLE}' in page, "The page needs the limit of the host")

    def test_two_tabs_cannot_claim_the_same_launch(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: self.bootstrap(), range(2)))
        self.assertCountEqual([status for status, _, _ in replies], [200, 403])
        self.assertEqual(sum(self.host.token.encode() in body for _, _, body in replies), 1)

    def test_api_checks_destination_origin_and_per_session_credential(self):
        body = json.dumps(dict(v=webhost.VERSION, id=1, op="demo", data={})).encode()
        self.assertEqual(self.send("/api", body)[0], 403)
        self.connect()
        origin, content, auth = self.headers
        for headers in (
            [content, auth],
            [("Origin", "null"), content, auth],
            [("Origin", "https://invalid.example"), content, auth],
            [origin, origin, content, auth],
            [origin, ("Content-Type", "text/plain"), auth],
            [origin, content],
            [origin, content, ("X-ReadPlate", self.key)],
            [origin, content, ("X-ReadPlate", "wrong")],
            [origin, content, auth, ("Host", self.host.authority)],
            [origin, content, auth, ("Content-Length", str(len(body)))],
            [origin, content, auth, ("Content-Type", "text/plain")],
            [origin, content, auth, ("X-ReadPlate", "duplicate")],
            [origin, content, auth, ("Transfer-Encoding", "chunked")],
        ):
            self.assertEqual(self.send("/api", body, headers=headers)[0], 403)
        self.assertEqual(self.send("/api", body, host="localhost", headers=self.headers)[0], 403)
        self.assertEqual(self.send("/api?extra=1", body, headers=self.headers)[0], 403)
        self.assertFalse(self.host.engine.calls)
        self.assertEqual(self.api("demo", seq=29), {"id": 29, "ok": True, "result": {"synthetic": True}})

    def test_allowlist_and_safe_errors(self):
        self.connect()
        for bad in (
            self.api("run"),
            self.api("pick", {"kind": "arbitrary"}),
            self.api("demo", version=webhost.VERSION + 1),
            self.api("demo", version=True),
            self.api("demo", version=1.0),
            self.api("demo", seq=True),
            self.api("demo", seq=-1),
            self.api("demo", seq=2**53),
            self.api("demo", data=[]),
        ):
            self.assertFalse(bad["ok"])
        self.assertFalse(self.host.engine.calls)
        self.picker.assert_not_called()
        picked = self.api("pick", {"kind": "bam", "path": "ignored"})
        self.picker.assert_called_once_with("bam")
        self.assertEqual(picked["result"], {"handle": "opaque", "name": "synthetic.bam"})
        failed = self.api("inspect")
        self.assertFalse(failed["ok"])
        self.assertNotIn("private-sentinel", json.dumps(failed))
        unexpected = OSError("private-sentinel")
        unexpected.code = "private-sentinel"
        with patch.object(self.host.engine, "dispatch", side_effect=unexpected):
            reply = self.api("demo")
        self.assertFalse(reply["ok"])
        self.assertNotIn("private-sentinel", json.dumps(reply))

    def test_errors_carry_a_french_text(self):
        self.connect()
        message = "MAPQ must be between 0 and 255."
        with patch.object(self.host.engine, "dispatch", side_effect=WebError("invalid", message)):
            reply = self.api("demo")
        self.assertEqual((reply["error"], reply["fr"]), (message, FRENCH[message]))
        reply = self.api("run")
        self.assertNotEqual(reply["error"], reply["fr"])

    def test_strict_envelope_and_bounded_json(self):
        self.connect()
        for raw in (
            b'{"v":1,"id":1,"op":"demo","data":{},"op":"inspect"}',
            b'{"v":1,"id":1,"op":"demo","data":{"n":NaN}}',
            b'{"v":1,"id":1,"op":"demo","data":{},"extra":null}',
            b'{"v":1,"id":1,"op":"demo","data":{"n":"\xff"}}',
        ):
            status, _, reply = self.send("/api", raw, headers=self.headers)
            self.assertEqual(status, 200)
            self.assertFalse(json.loads(reply)["ok"])
        with patch.object(webhost, "MAX_BODY", 32):
            status, _, _ = self.send("/api", b" " * 33, headers=self.headers)
        self.assertEqual(status, 413)
        self.assertFalse(self.host.engine.calls)

    def test_status_and_cancel_work_during_render_and_release_the_worker(self):
        self.connect()
        with ThreadPoolExecutor(max_workers=1) as pool:
            render = pool.submit(self.api, "render", {}, 41)
            self.assertTrue(self.host.engine.started.wait(2))
            self.assertEqual(
                self.api("status")["result"], {"busy": True, "progress": "Reading synthetic alignments"}
            )
            self.assertEqual(self.api("demo")["code"], "busy")
            self.assertTrue(self.api("cancel", {"target": 40})["ok"])
            self.assertFalse(self.host.engine.stopped.is_set())
            self.assertTrue(self.api("cancel", {"target": 41})["ok"])
            reply = render.result(timeout=3)
        self.assertEqual((reply["id"], reply["ok"], reply["code"]), (41, False, "cancelled"))
        self.assertEqual(self.api("status")["result"], {"busy": False, "progress": ""})
        self.assertTrue(self.api("demo")["ok"])
        self.assertEqual(self.host.engine.calls, [("render", {}), ("demo", {})])

    def test_a_result_completed_before_the_cancellation_is_not_reported_as_cancelled(self):
        self.connect()

        def complete(action, data):
            self.host.engine.started.set()
            self.host.engine.stopped.wait(5)
            return {"id": "synthetic"}

        for action, kept in (("render", True), ("compose", True), ("demo", False)):
            self.host.engine.started.clear()
            self.host.engine.stopped.clear()
            with (
                self.subTest(action=action),
                patch.object(self.host.engine, "dispatch", side_effect=complete),
                ThreadPoolExecutor(max_workers=1) as pool,
            ):
                request = pool.submit(self.api, action, {}, 41)
                self.assertTrue(self.host.engine.started.wait(2))
                self.api("cancel", {"target": 41})
                reply = request.result(timeout=3)
                self.assertEqual(reply["ok"], kept)
                self.assertEqual(reply.get("code"), None if kept else "cancelled")

    def test_close_cancels_the_active_render_and_stops_accepting_clients(self):
        self.connect()
        with ThreadPoolExecutor(max_workers=1) as pool:
            render = pool.submit(self.api, "render")
            self.assertTrue(self.host.engine.started.wait(2))
            self.assertTrue(self.api("close")["ok"])
            self.assertEqual(render.result(timeout=3)["code"], "cancelled")
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())
        self.assertTrue(self.host.closed.is_set())

    def test_unused_ticket_expires(self):
        self.host.touched = time.monotonic() - 91
        self.assertTrue(self.host.closed.wait(2))
        self.assertIsNone(self.host.token)

    def test_inactive_session_expires(self):
        self.connect()
        self.host.touched = time.monotonic() - webhost.IDLE - 1
        self.assertTrue(self.host.closed.wait(2))
        self.assertFalse(self.host.engine.calls)

    def test_idle_client_disappearing_mid_job_cancels_the_worker(self):
        self.connect()
        with ThreadPoolExecutor(max_workers=1) as pool:
            render = pool.submit(self.api, "render")
            self.assertTrue(self.host.engine.started.wait(2))
            self.host.touched = time.monotonic() - webhost.IDLE - 1
            self.assertTrue(self.host.closed.wait(2))
            self.assertEqual(render.result(timeout=3)["code"], "cancelled")
        self.assertTrue(self.host.engine.stopped.is_set())

    def test_finish_removes_an_unused_ticket_and_erases_credentials(self):
        with tempfile.TemporaryDirectory() as work:
            listener = webhost.StudioHost(FakeEngine)
            try:
                listener.launch(work)
                self.assertTrue(listener.ticket.is_file())
                with self.assertRaises(RuntimeError):
                    listener.launch(work)
            finally:
                listener.finish()
            self.assertFalse(listener.ticket.exists())
            self.assertIsNone(listener.secret)
            self.assertIsNone(listener.token)
            self.assertTrue(listener.engine.closed)

    def test_end_session_does_not_wait_for_a_request_that_never_returns(self):
        self.connect()
        with patch.object(self.host.engine, "cancel"), ThreadPoolExecutor(max_workers=1) as pool:
            render = pool.submit(self.api, "render")
            self.assertTrue(self.host.engine.started.wait(2))
            started = time.monotonic()
            self.host.finish(grace=1)
            self.assertLess(time.monotonic() - started, 4)
            self.assertEqual((self.host.engine.closed, self.host.engine.grace), (True, 1))
            self.host.engine.stopped.set()
            render.exception(timeout=5)

    def test_cancelling_a_pending_picker_discards_a_late_choice(self):
        self.connect()
        started = threading.Event()
        resume = threading.Event()

        def late_picker(kind):
            started.set()
            resume.wait(3)
            return "private-sentinel/synthetic.bam"

        self.host.picker = late_picker
        with patch.object(self.host.engine, "bind") as bind, ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.api, "pick", {"kind": "bam"}, 23)
            try:
                self.assertTrue(started.wait(2))
                self.assertTrue(self.api("cancel", {"target": 23})["ok"])
            finally:
                resume.set()
            self.assertEqual(request.result(timeout=3)["result"], {"cancelled": True})
            bind.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows launcher test")
    def test_native_picker_can_be_interrupted_without_interactive_windows(self):
        self.connect()
        self.host.picker = None
        with (
            patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            request = pool.submit(self.api, "pick", {"kind": "bam", "lang": "en"}, 25)
            deadline = time.monotonic() + 2
            while self.host.picking is None and not request.done() and time.monotonic() < deadline:
                time.sleep(0.01)
            child = self.host.picking
            try:
                self.assertIsNotNone(child)
                self.assertTrue(self.api("cancel", {"target": 25})["ok"])
                self.assertEqual(request.result(timeout=3)["result"], {"cancelled": True})
                self.assertIsNotNone(child.poll())
                self.assertIsNone(self.host.picking)
            finally:
                self.host.cancel()


class FrenchErrorTests(unittest.TestCase):
    def test_every_host_message_is_translated(self):
        messages = set()
        for path in (ROOT / "studio").glob("web*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("WebError", "failure"):
                    messages.update(
                        arg.value
                        for arg in node.args
                        if isinstance(arg, ast.Constant) and " " in str(arg.value)
                    )
        self.assertGreater(len(messages), 20)
        for message in messages:
            with self.subTest(message=message):
                self.assertNotEqual(french(message), message)

    def test_engine_messages_with_values_are_translated(self):
        for template, translated in FRENCH.items():
            values = range(1, len(re.findall(r"\{", template)) + 1)
            with self.subTest(template=template):
                self.assertEqual(french(template.format(*values)), translated.format(*values))

    def test_plate_prefix_and_unknown_text(self):
        message = "MAPQ must be between 0 and 255."
        self.assertEqual(french("Panel C · " + message), "Panneau C · " + FRENCH[message])
        self.assertEqual(french("Synthetic unknown message"), "Synthetic unknown message")


def link(target, name):
    """Create a directory link without administrator rights on Windows."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(name))
    else:
        name.symlink_to(target, target_is_directory=True)


class SessionFolderTests(unittest.TestCase):
    """A crash must not keep a rendered figure. Another live companion must keep its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.parent = Path(folder.name).resolve()

    def other_process(self):
        code = (
            "import sys; from pathlib import Path; from studio.webfiles import SessionFolder; "
            "f = SessionFolder(Path(sys.argv[1])); (f.path / 'proof').mkdir(); "
            "(f.path / 'proof/figure.svg').write_text('synthetic'); print(f.path.name, flush=True); "
            "sys.stdin.read()"
        )
        child = subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", "-c", code, str(self.parent)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        self.addCleanup(child.communicate)
        self.addCleanup(child.kill)
        return child, self.parent / child.stdout.readline().strip()

    def crash(self, child, folder):
        """Kill a companion. On Windows the interpreter outlives its venv launcher for an instant."""
        child.kill()
        child.communicate(timeout=10)
        deadline = time.monotonic() + 5
        while (unknown := remove_abandoned(self.parent)) is not None and folder.exists():
            self.assertLess(time.monotonic(), deadline, "The abandoned folder was kept")
            time.sleep(0.05)
        return unknown

    def test_only_the_folder_of_a_dead_companion_is_removed(self):
        crashed, dead = self.other_process()
        _, live = self.other_process()
        mine = SessionFolder(self.parent)
        self.addCleanup(mine.close)
        self.assertEqual(remove_abandoned(self.parent), 0)
        self.assertTrue((dead / "proof/figure.svg").is_file())
        self.assertEqual(self.crash(crashed, dead), 0)
        self.assertTrue((live / "proof/figure.svg").is_file())
        self.assertTrue(mine.path.is_dir())
        mine.close()
        self.assertCountEqual(self.parent.iterdir(), [live])

    def test_cleanup_ignores_links_unknown_names_and_folders_without_an_owner(self):
        outside = self.parent / "research"
        outside.mkdir()
        (outside / "keep.txt").write_text("synthetic")
        crashed, dead = self.other_process()
        link(outside, dead / "proof/linked")
        # A redirected folder with a valid name and lock must not be opened.
        lock = next(f.name for f in dead.iterdir() if f.is_file())
        (outside / lock).write_bytes(b"")
        link(outside, self.parent / "studio-abcdefg1")
        others = ["studio-abc", "studio-ABCDEFGH", "studio-abcdefgh.bak", "test studio é 1"]
        for name in others:
            (self.parent / name).mkdir()
            (self.parent / name / lock).write_bytes(b"")
        # Release 0.1.0 kept no owner record. Report its folders, never guess.
        (self.parent / "studio-abcdefg2").mkdir()
        self.assertEqual(self.crash(crashed, dead), 1)
        self.assertCountEqual(
            [p.name for p in self.parent.iterdir()],
            ["research", "studio-abcdefg1", "studio-abcdefg2", *others],
        )
        self.assertEqual((outside / "keep.txt").read_text(), "synthetic")

    def test_an_interrupted_cleanup_keeps_the_owner_record_for_the_next_start(self):
        folder = SessionFolder(self.parent)
        (folder.path / "figure.svg").write_text("synthetic")
        with patch("studio.webfiles.os.unlink", side_effect=PermissionError):
            folder.close()
        self.assertTrue((folder.path / "figure.svg").is_file())
        self.assertEqual(remove_abandoned(self.parent), 0)
        self.assertFalse(folder.path.exists())

    @unittest.skipUnless(os.name == "nt", "Windows console event")
    def test_closing_the_console_waits_for_the_figures_to_be_removed(self):
        cleaned = threading.Event()
        with webhost.console_exit() as console, ThreadPoolExecutor(max_workers=1) as pool:
            stop = threading.Event()
            console.stop.append(stop)
            self.assertFalse(console.handler(0))  # Ctrl+C keeps raising KeyboardInterrupt.
            self.assertFalse(stop.is_set() or console.closing)
            closing = pool.submit(console.handler, 2)
            self.assertTrue(stop.wait(2))
            self.assertTrue(console.closing)
            time.sleep(0.1)
            self.assertFalse(closing.done())
            cleaned.set()
            console.done.set()
            self.assertTrue(closing.result(timeout=2))

    def test_console_break_or_hangup_removes_the_session_folders(self):
        code = (
            "import os, sys, webbrowser; from pathlib import Path; from studio import projects, webhost; "
            "projects.PRIVATE = Path(sys.argv.pop()); "
            "os.startfile = webbrowser.open = lambda target: print('open', flush=True); webhost.main()"
        )
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        child = subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", "-c", code, str(self.parent)],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            creationflags=flags,
        )
        self.addCleanup(child.communicate)
        self.addCleanup(child.kill)
        while child.stdout.readline().strip() != "open":
            self.assertIsNone(child.poll())
        self.assertEqual(len(list(self.parent.glob("studio-*"))), 2)
        if os.name == "nt":
            try:
                os.kill(child.pid, signal.CTRL_BREAK_EVENT)
            except OSError:
                self.skipTest("The test runner has no console")
        else:
            child.send_signal(signal.SIGHUP)
        child.wait(10)
        self.assertEqual(list(self.parent.iterdir()), [])
