"""Real Windows widgets, WSL supervisor and article delivery on synthetic BAMs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PyQt5.QtCore import QElapsedTimer, Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QPlainTextEdit, QPushButton

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    # Keep one full French desktop + worker regression alongside the English flows.
    os.environ["READPLATE_LANG"] = "fr"

from desktop import Window
from studio import projects


def wait(w):
    timer = QElapsedTimer()
    timer.start()
    while w.process is not None and timer.elapsed() < 90000:
        QTest.qWait(40)
    assert w.process is None, "Worker timeout"
    assert w.pages.isEnabled(), w.progress.text()


def revision_drift(w, recipe):
    # Only the disposable synthetic revision is edited, never its source files.
    bindings = recipe.with_name("sources.local.json")
    data = json.loads(bindings.read_text(encoding="utf-8"))
    data["sources"]["source-1"]["identity"]["bam"]["size"] += 1
    bindings.write_text(json.dumps(data), encoding="utf-8")
    original = bindings.read_bytes()
    _, _, warnings = projects.read_project(recipe)
    assert len(warnings) >= 2
    w.opts["title"].setText("Current board")
    before = deepcopy((w.jobs, w.history, w.future, w.options(), w.board_title.text()))

    def respond(dialog):
        assert dialog.windowTitle() == "Révision à vérifier"
        details = dialog.findChild(QPlainTextEdit)
        assert details.isReadOnly() and details.toPlainText() == "\n".join(warnings)
        buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
        assert buttons["Annuler"].isDefault()
        assert not buttons["Ouvrir une copie de travail"].isDefault()
        buttons[choice].click()
        return dialog.result()

    with (
        patch.object(QFileDialog, "getOpenFileName", return_value=(str(recipe), "")),
        patch.object(QDialog, "exec_", respond),
    ):
        choice = "Annuler"
        w.open_project()
        assert before == (
            w.jobs,
            w.history,
            w.future,
            w.options(),
            w.board_title.text(),
        )
        choice = "Ouvrir une copie de travail"
        w.open_project()
    assert len(w.jobs) == 6 and w.opts["title"].text() != "Current board"
    assert w.board_title.text() == "Copie de travail" and not w.plate_current
    assert w.board_title.toolTip() == "\n".join(warnings)
    w.save_project()
    assert w.exported != recipe.parent and bindings.read_bytes() == original
    clean = w.exported / "project.json"
    assert clean.is_file() and not projects.read_project(clean)[2]
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(clean), "")):
        w.open_project()
    assert w.board_title.text() == "Planche d’article" and not w.board_title.toolTip()


def batch_results(w, parent, reports):
    tsv = parent / "synthetic.tsv"
    first = "id\tdemo\tmapq\tdpi\nA\tdel64\t20\t150\n"
    tsv.write_text(first, encoding="utf-8")
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(tsv), "")):
        w.batch("run")
        wait(w)
        root = w.exported
        assert root and w.open_btn.isVisible(), w.progress.text()
        state = json.loads((root / "batch.json").read_text(encoding="utf-8"))
        active = state["panels"]["A"]["folder"]
        assert active in reports[-1][1] and "Série terminée" in reports[-1][1]
        (root / "panel-obsolete").mkdir()
        w.pick_parent = lambda _: root
        # Valid settings, but no eligible alignment in this fixture at MAPQ 255.
        tsv.write_text(first + "B\tdel4\t255\t150\n", encoding="utf-8")
        w.saved(parent)
        with patch.object(w, "saved", wraps=w.saved) as saved:
            w.batch("resume")
            wait(w)
            saved.assert_not_called()
        assert w.exported is None and not w.open_btn.isVisible()
        assert "Série incomplète" in w.progress.text(), w.progress.text()
        summary = reports[-1][1]
        assert "Ligne 3" in summary and active in summary and "panel-obsolete" not in summary, summary
        assert "1 / 2 panneaux actifs" in summary and "Dossiers actifs" in summary
        # A malformed manifest fails before the worker can return a row report.
        tsv.write_text("invalid_header\nrow\n", encoding="utf-8")
        w.saved(parent)
        w.batch("resume")
        wait(w)
        assert w.exported is None and not w.open_btn.isVisible()


def flow(w, parent):
    reports = []
    w.pick_parent = lambda _: parent
    w.show_text = lambda title, text: reports.append((title, text))
    w.render.click()
    wait(w)
    assert w.valid_panel and w.preview.rows, w.progress.text()
    assert w.stats["analysis"]["target"]["by_hp"]["1"]["exact"] == 78
    w.inputs["title"].setText("Revision A")
    assert not w.valid_panel and not w.export_btn.isEnabled()
    w.render.click()
    wait(w)
    assert "mémoire" in w.progress.text(), w.progress.text()
    preview = w.preview
    w.magnify.setChecked(True)
    pos = preview.image_rect().center().toPoint()
    base, line = preview.locate(pos)
    assert 1179 <= base <= 1182 and 0 <= line < 90
    QTest.mouseMove(preview, pos)
    preview.grab()
    QTest.mouseClick(preview, Qt.LeftButton, pos=pos)
    wait(w)
    assert w.pages.currentIndex() == 1 and w.stats["analysis"]["probes"][0]["pos"] == base
    assert "78 / 120" in w.analysis_view.toPlainText() and "32 / 45" in w.analysis_view.toPlainText()
    with patch.object(QInputDialog, "getInt", return_value=(128, True)):
        w.special_tracks()
    wait(w)
    assert w.exported and (w.exported / "figure.pdf").is_file(), w.progress.text()
    assert "Modifications dessinées" in reports[-1][1]
    print("OK • cache, magnifier, probes, sampling counts and additional tracks", flush=True)

    w.request("diagnose", lambda reply: reports.append(("unexpected", "")))
    QTimer.singleShot(100, w.cancel)
    wait(w)
    assert "annulé" in w.progress.text(), w.progress.text()
    w.switch(2)
    w.example_board()
    wait(w)
    assert len(w.jobs) == 6 and w.plate_current, w.progress.text()
    assert not w.plate_preview.image.isNull()
    w.save_project()
    rev = w.exported
    recipe = rev / "project.json"
    assert recipe.is_file(), w.progress.text()
    assert set(json.loads((rev / "sources.local.json").read_text(encoding="utf-8"))) == {"sources"}
    assert "demo.bam" not in recipe.read_text(encoding="utf-8")
    sums = json.loads((rev / "checksums.json").read_text(encoding="utf-8"))
    for name, digest in sums.items():
        assert hashlib.sha256((rev / name).read_bytes()).hexdigest() == digest
    assert b"<image" not in (rev / "plate.svg").read_bytes()
    replay = parent / "Relecture via WSL"
    subprocess.run(
        [
            "wsl.exe",
            "-d",
            os.environ.get("READPLATE_WSL", "Ubuntu"),
            "--cd",
            str(ROOT),
            "--exec",
            ".venv/bin/python",
            "-m",
            "readplate",
            "--compose",
            str(recipe),
            "--out",
            str(replay),
        ],
        check=True,
        timeout=90,
        capture_output=True,
    )
    assert (replay / "plate.svg").read_bytes() == (rev / "plate.svg").read_bytes()
    w.change("remove")
    assert not w.plate_current and len(w.jobs) == 5
    w.undo(False)
    assert len(w.jobs) == 6
    w.undo(True)
    assert len(w.jobs) == 5
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(recipe), "")):
        w.open_project()
    assert len(w.jobs) == 6
    w.compose()
    wait(w)
    assert w.plate_current, w.progress.text()
    assert (w.plate_current / "plate.svg").read_bytes() == (rev / "plate.svg").read_bytes()
    w.switch(3)
    w.formats["png"].setChecked(False)
    w.article_btn.click()
    assert {f.name for f in w.exported.iterdir()} == {"plate.pdf", "plate.svg", "legend.txt"}
    for f in w.exported.iterdir():
        assert f.read_bytes() == (rev / f.name).read_bytes()
    print("OK • cancellation and recovery, revision integrity, replay and selective export", flush=True)

    w.switch(2)
    w.plist.setCurrentRow(5)
    w.edit_selected()
    wait(w)
    assert w.valid_panel and w.stats["zoom"] == "syn1:1121-1280", w.progress.text()
    assert w.preview.start == 1121 and len(w.preview.depth) == 160
    assert w.preview.locate(w.preview.image_rect().center().toPoint())[0] in (1200, 1201)
    w.unzoom.click()
    wait(w)
    assert "zoom" not in w.stats and len(w.preview.depth) == 360
    w.switch(2)
    with patch.object(
        QFileDialog, "getOpenFileName", return_value=(str(ROOT / "examples" / "batch.tsv"), "")
    ):
        w.import_jobs()
        assert len(w.jobs) == 5
        w.batch("check")
        wait(w)
    assert reports[-1][0] == "Bilan de la série"
    print("OK • linked detail, parent and TSV import", flush=True)
    revision_drift(w, recipe)
    batch_results(w, parent, reports)
    print("OK • revision drift, working copy and incomplete batch warnings", flush=True)


if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    w = Window()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    app.processEvents()
    try:
        with tempfile.TemporaryDirectory(dir=ROOT / ".private") as tmp:
            flow(w, Path(tmp))
    finally:
        w.close()
