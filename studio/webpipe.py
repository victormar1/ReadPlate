"""Private, serial transport to ReadPlate's existing JSON Lines supervisor."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from functools import cache
from pathlib import Path

from readplate.examples import ROOT
from readplate.messages import FRENCH as ENGINE_FRENCH
from studio.language import FRENCH as UI_FRENCH

# Seconds before a silent engine is killed. The supervisor stops WhatsHap within three.
GRACE = 6


FRENCH = {
    **UI_FRENCH,
    **ENGINE_FRENCH,
    "A selected file or folder was moved or replaced. Choose it again.": "Un fichier ou un dossier sélectionné a été déplacé ou remplacé. Choisissez-le de nouveau.",
    "Align the horizontal plot margins to compare the tracks.": "Alignez les marges horizontales du tracé pour comparer les pistes.",
    "Another operation is running.": "Une autre opération est en cours.",
    "Calculation cancelled. Render again to resume.": "Calcul annulé. Relancez le calcul pour reprendre.",
    "Cannot complete the request. Check the input and installation.": "Impossible de traiter la demande. Vérifiez les données et l’installation.",
    "Cannot reopen this revision. Check the original files, indexes, settings and checksums. Use Desktop to inspect an altered working copy.": "Impossible de rouvrir cette révision. Vérifiez les fichiers d’origine, les index, les réglages et les empreintes. Utilisez Desktop pour examiner une copie de travail modifiée.",
    "Check local file access, free disk space and the output folder.": "Vérifiez l’accès aux fichiers locaux, l’espace disque disponible et le dossier de sortie.",
    "Check the WSL distribution name.": "Vérifiez le nom de la distribution WSL.",
    "Check the selected files, settings and local operation.": "Vérifiez les fichiers sélectionnés, les réglages et l’opération locale.",
    "Choose a local file or folder without redirected paths.": "Choisissez un fichier ou un dossier local sans chemin redirigé.",
    "Choose another BAM or CRAM, or compare HP with WhatsHap.": "Choisissez un autre BAM ou CRAM, ou comparez les HP avec WhatsHap.",
    "Choose between 1 and 26 panels.": "Choisissez entre 1 et 26 panneaux.",
    "Match the parent region, detail and panel width first.": "Utilisez d’abord la même région parente, le même zoom et la même largeur de panneau.",
    "Pick this file or folder in the current window.": "Sélectionnez ce fichier ou ce dossier dans la fenêtre actuelle.",
    "Reference FASTA files differ. Check the assembly.": "Les fichiers FASTA de référence diffèrent. Vérifiez l’assemblage.",
    "Select the same reference FASTA for both tracks.": "Sélectionnez le même FASTA de référence pour les deux pistes.",
    "The file picker failed. Check the desktop installation.": "Le sélecteur de fichiers a échoué. Vérifiez l’installation de Desktop.",
    "The local engine stopped. Check the installation and retry.": "Le moteur local s’est arrêté. Vérifiez l’installation et réessayez.",
    "The local session is closed.": "La session locale est terminée.",
    "The original SVG has changed.": "Le SVG d’origine a été modifié.",
    "The export counts changed. Render the original panel again.": "Les décomptes de l’export ont changé. Générez à nouveau le panneau d’origine.",
    "The preview or its files have changed. Render again.": "L’aperçu ou ses fichiers ont été modifiés. Relancez le calcul.",
    "The saved report differs from the engine result.": "Le rapport enregistré diffère du résultat du moteur.",
    "The selected contig differs between the alignment files.": "Le contig sélectionné diffère entre les fichiers d’alignement.",
    "The source, index or preview changed. Render again.": "La source, l’index ou l’aperçu a changé. Relancez le calcul.",
    "Unsupported plate options. Use the original desktop or CLI recipe.": "Options de planche non prises en charge. Utilisez la recette d’origine dans Desktop ou en ligne de commande.",
    "Use a private workspace without redirected paths.": "Utilisez un espace de travail privé sans chemin redirigé.",
    "Wait for the current operation.": "Attendez la fin de l’opération en cours.",
}


@cache
def _templates():
    """Match the messages that hold values, the most specific first."""
    slot = re.compile(r"\{[^}]*\}")
    found = [(re.escape(slot.sub("\0", en)), slot.sub("{}", fr)) for en, fr in FRENCH.items() if "{" in en]
    found.sort(key=lambda pair: -len(pair[0]))
    return [(re.compile(en.replace("\0", "(.+?)"), re.DOTALL), fr) for en, fr in found]


def french(message):
    """Translate a host or engine error. Text without a translation stays in English."""
    if message in FRENCH:
        return FRENCH[message]
    if panel := re.match(r"Panel ([A-Z]) · ", message):
        return f"Panneau {panel[1]} · " + french(message[panel.end() :])
    for template, translated in _templates():
        if values := template.fullmatch(message):
            return translated.format(*map(french, values.groups()))
    return message


class WebError(ValueError):
    """Only these messages are intended for the local browser."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _start():
    command = [".venv/bin/python", "-u", "-m", "readplate", "--worker"]
    if os.name == "nt":
        distro = os.getenv("READPLATE_WSL", "Ubuntu")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", distro):
            raise WebError("engine", "Check the WSL distribution name.")
        command = [
            "wsl.exe",
            "-d",
            distro,
            "--cd",
            str(ROOT),
            "--exec",
            "env",
            "READPLATE_LANG=en",
            *command,
        ]
    elif not (ROOT / Path(command[0])).is_file():
        command[0] = sys.executable
    return subprocess.Popen(
        command,
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "READPLATE_LANG": "en"},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def cancelled():
    return WebError("cancelled", "Calculation cancelled. Render again to resume.")


class Worker:
    """One pipe per workspace. The supervisor cancels WhatsHap's process group too."""

    def __init__(self, progress):
        self.progress = progress
        self.process = None
        self.generation = 0
        self._number = 0
        self._active = None
        self._writer = threading.Lock()

    @property
    def alive(self):
        return self.process is not None and self.process.poll() is None

    def _send(self, process, **packet):
        process.stdin.write(json.dumps(packet, allow_nan=False).encode("ascii") + b"\n")
        process.stdin.flush()

    def cancel(self, grace=None):
        """Ask the supervisor to stop. End its process if it has not answered after `grace`."""
        # A worker that no longer reads its input can block the sender, which holds the lock.
        locked = self._writer.acquire(timeout=0.5)
        try:
            process, number = self.process, self._active
            if process is None or number is None:
                return
            timer = threading.Timer(GRACE if grace is None else grace, self._expire, (process, number))
            timer.daemon = True
            timer.start()
            if locked:
                try:
                    self._send(process, id=number, op="cancel")
                except (OSError, ValueError):
                    pass  # The reader observes the closed worker.
        finally:
            if locked:
                self._writer.release()

    def _expire(self, process, number):
        if self.process is process and self._active == number:
            process.kill()

    def stop(self, grace=None):
        grace = GRACE if grace is None else grace
        if (proc := self.process) is None:
            return
        locked = self._writer.acquire(timeout=grace)
        if not locked:
            proc.kill()  # This also frees a blocked sender.
            locked = self._writer.acquire(timeout=grace)
        self.process = self._active = None
        if locked:
            self._writer.release()
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                return  # The system is still ending it. Closing the pipe could block.
        proc.stdout.close()

    def call(self, abort, op, **params):
        try:
            if abort.is_set():
                raise cancelled()
            if not self.alive:
                self.stop()
                self.process = _start()
                self.generation += 1
            process = self.process
            with self._writer:
                if abort.is_set():
                    raise cancelled()
                self._number += 1
                self._active = self._number
                self._send(process, id=self._number, op=op, **params)
            while True:
                data = process.stdout.readline(64 * 1024**2)
                if not data.endswith(b"\n"):
                    raise OSError
                reply = json.loads(data)
                if not isinstance(reply, dict) or reply.get("id") != self._number:
                    raise OSError
                if isinstance(reply.get("progress"), str):
                    self.progress(reply["progress"])
                    continue
                if abort.is_set() or reply.get("code") == "cancelled":
                    raise cancelled()
                if reply.get("ok") is True:
                    return reply
                if reply.get("ok") is not False or reply.get("code") == "internal":
                    raise OSError
                raise WebError(reply["code"], reply["error"])
        except WebError:
            raise
        except (OSError, KeyError, ValueError):
            self.stop()
            if abort.is_set():
                raise cancelled() from None
            raise WebError(
                "engine", "The local engine stopped. Check the installation and retry."
            ) from None
        finally:
            with self._writer:
                self._active = None
