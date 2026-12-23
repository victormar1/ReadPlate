"""Qt bridge to a private per-window Linux session. No HTTP listener."""

import json
import os
import time

from PyQt5.QtCore import QProcess, QTimer

from readplate.examples import ROOT
from studio.language import LANGUAGE, ui


class Backend:
    process = None
    _worker = None
    _request_id = 0
    closing = False

    def request(self, operation, callback, *, on_failure=None, **params):
        if self.process is not None:
            return
        if not self._worker:
            p = self._worker = QProcess(self)
            p.setProgram("wsl.exe")
            p.setWorkingDirectory(str(ROOT))
            distro = os.environ.get("READPLATE_WSL", "Ubuntu")
            p.setArguments(
                [
                    "-d",
                    distro,
                    "--cd",
                    str(ROOT),
                    "--exec",
                    "env",
                    "READPLATE_LANG=" + LANGUAGE,
                    ".venv/bin/python",
                    "-u",
                    "-m",
                    "readplate",
                    "--worker",
                ]
            )
            p.readyReadStandardOutput.connect(self.read_worker)
            p.readyReadStandardError.connect(p.readAllStandardError)
            p.finished.connect(self.ended)
            p.errorOccurred.connect(self.worker_failed)
            p.start()
        self.process = self._worker
        self._request_id += 1
        self.callback = callback
        self.on_failure = on_failure
        self.started_at = time.monotonic()
        self.step = ui("Starting local calculation")
        self.timer.start(500)
        self.update_status()
        self.busy(True)
        self.send(dict(id=self._request_id, op=operation, **params))

    def send(self, message):
        self._worker.write(json.dumps(message, ensure_ascii=True).encode() + b"\n")

    def read_worker(self):
        p = self.sender()
        while p.canReadLine():
            raw = bytes(p.readLine())
            try:
                reply = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(reply, dict):
                continue
            if reply.get("id") != self._request_id or self.process is None:
                continue
            if "progress" in reply:
                self.step = reply["progress"]
                self.update_status()
            elif "ok" in reply:
                self.finish(reply)

    def update_status(self):
        self.progress.setText(f"{self.step}    ·    {time.monotonic() - self.started_at:.1f} s")

    def cancel(self):
        if self.process:
            self.send(dict(id=self._request_id, op="cancel"))
            self.step = ui("Cancellation requested")
            self.cancel_btn.setEnabled(False)

    def worker_failed(self, error):
        if error == QProcess.FailedToStart:
            self.ended()

    def ended(self, *args):
        p = self.sender()
        if self._worker is not p:
            return
        self._worker = None
        p.deleteLater()
        if self.process:
            self.finish(
                {
                    "ok": False,
                    "error": ui("Engine unavailable. Check your WSL distribution and installation."),
                }
            )

    def finish(self, reply):
        callback, self.callback = self.callback, None
        failure, self.on_failure = self.on_failure, None
        self.process = None
        self.timer.stop()
        self.busy(False)
        job_temp = self.pending_temp
        try:
            if not reply["ok"]:
                (failure or self.message)(reply["error"])
            else:
                callback(reply)
        except (OSError, ValueError, TypeError, KeyError, IndexError) as err:
            (failure or self.message)(ui("Could not process the result. ") + str(err))
        finally:
            if job_temp is not None and self.pending_temp is job_temp:
                self.pending_temp.cleanup()
                self.pending_temp = None
        if self.closing:
            QTimer.singleShot(0, self.close)

    def shutdown(self):
        if self._worker:
            self._worker.closeWriteChannel()
            if not self._worker.waitForFinished(6000) and self._worker:
                self._worker.terminate()
                self._worker.waitForFinished(2000)
