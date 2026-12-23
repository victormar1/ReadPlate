"""Exercise the actual Windows widgets, WSL job and export action, using only demo inputs."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QElapsedTimer, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

if __name__ == "__main__":
    os.environ["READPLATE_LANG"] = "en"

from desktop import QFileDialog, Window


def wait():
    timer = QElapsedTimer()
    timer.start()
    while w.process is not None and timer.elapsed() < 90000:
        QTest.qWait(100)
    assert w.process is None, "Local job timed out"


if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    w = Window()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    app.processEvents()
    assert [b.text() for b in w.buttons] == ["Explore", "Analyze", "Compose", "Export"]
    assert w.demos.currentText() == "Demo  ·  64 bp deletion"
    assert w.locale_button.text() == "Français" and not w.windowIcon().pixmap(34, 34).isNull()
    assert "Before sampling" in w.analysis_view.toPlainText()
    with patch("desktop.subprocess.Popen") as launch:
        w.locale_button.click()
        assert launch.call_args.kwargs["env"]["READPLATE_LANG"] == "fr"
        assert w.valid_panel and w.current is not None
    assert w.export_btn.isEnabled() and not w.preview.image.isNull()
    with tempfile.TemporaryDirectory(dir=ROOT / ".runtime") as tmp:
        parent = Path(tmp)
        # Switch to an untagged BAM, then explicitly enable WhatsHap.
        w.demos.activated.emit(w.demos.findData("unphased"))
        assert w.counts["0"][1].text().endswith("90 / 240")
        w.phase.setCurrentIndex(1)
        w.inputs["per_hp"].setText("32")
        w.inputs["mapq"].setText("30")
        w.inputs["seed"].setText("17")
        w.inputs["title"].setText("Synthetic example")
        assert not w.export_btn.isEnabled()
        w.render.click()
        wait()
        assert w.export_btn.isEnabled(), w.notice.text()
        assert w.counts["1"][1].text().endswith("32 / 120")
        assert w.counts["2"][1].text().endswith("32 / 120")
        with patch.object(QFileDialog, "getExistingDirectory", return_value=tmp):
            w.export_btn.click()
        result = w.exported
        assert len(list(result.iterdir())) == 9
        assert (result / "sampling.tsv").is_file()
        assert "WhatsHap" in (result / "methods.txt").read_text(encoding="utf-8")
        assert "Synthetic example" in (result / "figure.svg").read_text(encoding="utf-8")
        saved = json.loads((result / "settings.json").read_text())
        assert (saved["per_hp"], saved["mapq"], saved["seed"]) == (32, 30, 17)
        print("OK • WhatsHap, preview and export via Windows")
        # No-tag mode, no FASTA, invalid input and recovery via file selection.
        w.new.click()
        data = ROOT / "examples" / "data"
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(data / "untagged.bam"), "")):
            from PyQt5.QtWidgets import QPushButton

            next(b for b in w.findChildren(QPushButton) if "BAM alignments" in b.accessibleName()).click()
        w.inputs["region"].setText("syn1:0-123")
        w.render.click()
        assert not w.process and not w.export_btn.isEnabled()
        assert "Coordinates start at 1" in w.notice.text()
        w.inputs["region"].setText("syn1:3001-3096")
        w.render.click()
        wait()
        assert w.export_btn.isEnabled(), w.notice.text()
        assert "90 / 240" in w.counts["0"][1].text()
        assert "FASTA" in w.notice.text()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(result / "settings.json"), "")):
            w.load_config()
        assert w.phase.currentIndex() == 1 and w.inputs["region"].text() == "syn1:5001-5420"
        assert w.inputs["mapq"].text() == "30" and w.inputs["seed"].text() == "17"
        assert not w.export_btn.isEnabled()
        print("OK • BAM picker, validation, untagged BAM, preset import")
        tmp_bundle = w.current
        w.close()
        assert not tmp_bundle.exists()
