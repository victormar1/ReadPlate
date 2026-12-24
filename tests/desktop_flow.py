"""Exercise the actual Windows widgets, WSL job and export action, using only demo inputs."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QElapsedTimer, QMimeData, QPointF, Qt, QUrl
from PyQt5.QtGui import QDropEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QInputDialog

if __name__ == "__main__":
    os.environ["READPLATE_LANG"] = "en"

from desktop import QFileDialog, Window
from readplate.inspection import layers


def wait():
    timer = QElapsedTimer()
    timer.start()
    while w.process is not None and timer.elapsed() < 90000:
        QTest.qWait(100)
    assert w.process is None, "Local job timed out"


def drop(w, *paths):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    w.dropEvent(QDropEvent(QPointF(9, 9), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))


def cram(w, parent):
    """Use a CRAM through every desktop action and compare it with its source BAM."""
    data = ROOT / "examples" / "data"
    source = parent / "demo.cram"
    fasta = parent / "reference.fa"
    shutil.copyfile(data / "reference.fa", fasta)
    files = [p.relative_to(ROOT).as_posix() for p in (data / "demo.bam", fasta, source)]
    # Qt runs on Windows without pysam. The engine environment converts the BAM.
    distro = os.environ.get("READPLATE_WSL", "Ubuntu")
    engine = ["wsl.exe", "-d", distro, "--cd", str(ROOT), "--exec", ".venv/bin/python", "-B"]
    subprocess.run([*engine, "tests/cram_data.py", *files], check=True)
    index = Path(f"{source}.crai")
    assert index.is_file()
    # Conversion can add a FASTA index. Remove it to check that the engine writes nothing here.
    Path(f"{fasta}.fai").unlink(missing_ok=True)
    before = {p.name: p.read_bytes() for p in (source, index, fasta)}

    # The same panel from the BAM gives the expected result.
    w.demos.activated.emit(w.demos.findData("del64"))
    w.generate()
    wait()
    assert w.valid_panel, w.notice.text()
    expected = w.stats
    settings = w.job()["settings"]

    # A dropped CRAM asks for its reference, but its contigs are readable without it.
    reference = w.inputs["fasta"]
    drop(w, source)
    assert w.inputs["bam"].text().endswith("demo.cram") and not reference.text()
    assert reference.placeholderText() == "Required for CRAM"
    seen = []

    def contig(*args):
        seen.extend(args[3])
        return args[3][0], True

    with (
        patch.object(QInputDialog, "getItem", side_effect=contig),
        patch.object(QInputDialog, "getText", return_value=(settings["region"], True)),
    ):
        w.inspect_bam()
        wait()
    assert seen == ["syn1"] and w.inputs["region"].text() == settings["region"], w.notice.text()
    w.render.click()
    assert not w.process and "CRAM needs its reference" in w.notice.text()
    drop(w, fasta)
    assert w.inputs["bam"].text().endswith("demo.cram"), "The FASTA must complete the dropped CRAM"

    w.fill(settings)
    w.generate()
    wait()
    assert w.valid_panel, w.notice.text()
    assert w.info.text().startswith("CRAM HP tags")
    assert w.stats["phase"]["method"] == "CRAM HP tags only"
    assert "CRAM HP tags only" in w.analysis_view.toPlainText()
    for key in ("shown", "available", "min_depth", "max_depth", "analysis"):
        assert w.stats[key] == expected[key], key
    w.inspect_btn.click()
    wait()
    assert len(w.inspector.rows) == 240
    w.inspector.close()

    # Additional tracks decode the sequence too, so they need the same reference.
    texts = []
    with (
        patch.object(QInputDialog, "getInt", return_value=(128, True)),
        patch.object(w, "pick_parent", return_value=parent),
        patch.object(w, "show_text", side_effect=lambda title, text: texts.append(text)),
    ):
        w.special_tracks()
        wait()
        assert texts and (w.exported / "figure.svg").is_file(), w.progress.text()
        shutil.rmtree(w.exported)

        # Compose the CRAM beside its BAM, then save and reopen the plate.
        w.update_jobs([w.active_job, dict(w.active_job, bam=str(data / "demo.bam"))])
        w.compose()
        wait()
        assert w.plate_current, w.progress.text()
        w.save_project()
    recipe = w.exported / "project.json"
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(recipe), "")):
        w.open_project()
    assert [Path(j["bam"]).name for j in w.jobs] == ["demo.cram", "demo.bam"]
    assert w.board_title.text() == "Manuscript plate", w.board_title.toolTip()
    w.compose()
    wait()
    assert w.plate_current, w.progress.text()
    assert before == {p.name: p.read_bytes() for p in parent.iterdir() if p.is_file()}

    # A changed CRAI is a changed source. A missing one is built in temporary storage.
    index.unlink()
    with (
        patch.object(QFileDialog, "getOpenFileName", return_value=(str(recipe), "")),
        patch.object(w, "confirm_working_copy", return_value=False) as confirm,
    ):
        w.open_project()
    assert "bam changed" in confirm.call_args.args[0][0]
    w.switch(0)
    w.generate()
    wait()
    assert w.valid_panel and w.stats["bam_index"].startswith("temporary"), w.notice.text()
    assert not index.exists() and not Path(f"{fasta}.fai").exists()


def structural(w, parent):
    """Mark a translocation with the event menu, then read its counts and its rows."""
    source, genes = parent / "reads.bam", parent / "genes.gtf"
    distro = os.environ.get("READPLATE_WSL", "Ubuntu")
    engine = ["wsl.exe", "-d", distro, "--cd", str(ROOT), "--exec", ".venv/bin/python", "-B"]
    target = source.relative_to(ROOT).as_posix()
    subprocess.run([*engine, "-m", "tests.structural_data", "translocation", target], check=True)
    exon = 'synA\tsyn\texon\t{}\t{}\t.\t+\t.\tgene_id "G"; transcript_id "T"; gene_name "SYNGENE";\n'
    genes.write_text(exon.format(10200, 10500) + exon.format(11400, 11700), encoding="utf-8")

    w.new.click()
    drop(w, source, genes)
    assert w.inputs["genes"].text().endswith("genes.gtf")
    w.inputs["region"].setText("synA:10001-12000")
    # A change of kind takes the value with it, so that a panel never has two events.
    w.event.value.setText("11000-11500")
    assert w.inputs["deletion"].text() == "11000-11500"
    w.event.kind.setCurrentIndex(w.event.kind.findData("translocation"))
    assert not w.inputs["deletion"].text()
    w.event.value.setText("11000,30000")
    w.generate()
    wait()
    assert not w.valid_panel and "linked window" in w.notice.text(), w.notice.text()
    w.inputs["partner"].setText("synB:29001-31000")
    w.generate()
    wait()
    assert w.valid_panel, w.notice.text()
    assert w.stats["partner"]["region"] == "synB:29001-31000"
    assert "SYNGENE" in (w.current / "methods.txt").read_text(encoding="utf-8")
    text = w.analysis_view.toPlainText()
    for part in ("Translocation · after 11000 and synB:30000", "Reach a boundary", "Exact match"):
        assert part in text, part
    w.inspect_btn.click()
    wait()
    assert len(w.inspector.rows) == 10
    assert any(layer.get("joins") for row in w.inspector.rows for layer in layers(row))
    w.inspector.close()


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

            next(
                b for b in w.findChildren(QPushButton) if "BAM or CRAM alignments" in b.accessibleName()
            ).click()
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
        with tempfile.TemporaryDirectory(dir=ROOT / ".runtime") as folder:
            cram(w, Path(folder))
        print("OK • CRAM drop, reference, inspection, tracks, plate and reopening")
        with tempfile.TemporaryDirectory(dir=ROOT / ".runtime") as folder:
            structural(w, Path(folder))
        print("OK • event menu, linked window, gene track, counts and joined rows")
        tmp_bundle = w.current
        w.close()
        assert not tmp_bundle.exists()
