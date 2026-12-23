"""Exercise the real Windows inspector and worker without opening a visible window."""

import os
import tempfile
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

if __name__ == "__main__":
    os.environ["READPLATE_LANG"] = "en"

from studio_flow import ROOT, Window, wait

from readplate.audit import verify_bundle


def open_inspector(w):
    w.inspect_btn.click()
    wait(w)
    d = getattr(w, "inspector", None)
    assert d and d.isVisible(), w.progress.text()
    QApplication.processEvents()
    assert not d.grab().isNull()
    assert len(d.rows) == sum(w.stats["available"].values())
    assert len(d.sample.rows) == sum(w.stats["shown"].values())
    assert all(r["display_index"] == i + 1 for i, r in enumerate(d.sample.rows))
    assert all("ps_tag" not in r and "audit_events" not in r for r in w.preview.rows)
    return d


def flow(w, parent):
    w.pick_parent = lambda _: parent
    reports = []
    w.show_text = lambda title, text: reports.append(text)
    d = open_inspector(w)
    assert (len(d.all_view.rows), len(d.sample.rows)) == (240, 90)
    d.resize(995, 675)
    QApplication.processEvents()
    point = d.sample.area.center().toPoint()
    QTest.mouseClick(d.sample, Qt.LeftButton, pos=point)
    assert d.pinned and d.current["shown"]
    assert d.all_view.rows[d.line.value() - 1]["index"] == d.current["index"]
    assert d.cigar.text() == d.current["cigar"] and "MAPQ" in d.meta.text()
    d.pin.click()
    assert not d.pinned
    d.modes.button(2).click()
    assert d.active == d.sample and d.line.maximum() == 90
    d.modes.button(3).click()
    assert d.line.maximum() == 150 and not d.current["shown"]
    d.modes.button(1).click()
    assert d.line.maximum() == 240
    d.modes.button(0).click()
    for i, flag in enumerate(d.audit["flags"], 1):
        d.flags.setCurrentIndex(i)
        assert len(d.matches) == flag["full"]
        assert sum(r["shown"] for r in d.matches) == flag["selected"]
    d.flags.setCurrentIndex(1)
    assert len(d.matches) == 4 and "57D" in d.cigar.text()
    assert "Omitted" in d.meta.text() and "PS 801" in d.meta.text()
    first = d.current["index"]
    d.next_hit.click()
    assert d.current["index"] != first and "57D" in d.cigar.text()
    assert not d.search("N", 1157, 57)
    assert d.search("D", 1157, 57)
    assert len(d.matches) == 4 and not any(r["shown"] for r in d.matches)
    assert d.search("D", 1157, 64)
    assert len(d.matches) == 78 and sum(r["shown"] for r in d.matches) == 32
    assert "78 / 120" in d.effects.text() and "32 / 45" in d.effects.text()
    assert "parent window depth unchanged" in d.sampling_hint.text()
    d.details()
    assert "201 aligned blocks" in reports[-1] and "1157–1213" in reports[-1]
    d.close()
    assert w.inspector is None
    assert w.rows_btn.isVisible()
    w.rows_btn.click()
    wait(w)
    assert w.valid_panel and w.stats["available"] == w.stats["shown"], w.progress.text()
    assert w.rows_btn.text() == "Restore row limits" and not w.inputs["per_hp"].isEnabled()
    assert w.stats["analysis"]["sampling"]["flag_count"] == 0
    w.rows_btn.click()
    wait(w)
    assert w.valid_panel and sum(w.stats["shown"].values()) == 90, w.progress.text()
    assert w.inputs["per_hp"].isEnabled()
    wait(w)
    assert w.inspection_token, w.progress.text()
    d = open_inspector(w)
    d.close()
    w.export()
    archive = w.exported
    assert verify_bundle(archive)["panels"][0]["shown"] == 90
    assert not any(b'"cigar"' in f.read_bytes() for f in archive.glob("*.json"))
    with (w.current / "figure.svg").open("ab") as stream:
        stream.write(b"<!--changed-->")
    w.export()
    assert w.exported == archive and "SVG" in w.progress.text(), w.progress.text()
    w.inputs["title"].setText("New title")
    assert not w.compare_rows.isEnabled() and not w.inspect_btn.isEnabled()
    for key in ("unphased", "clips", "whatshap", "del4"):
        w.load(key)
        d = open_inspector(w)
        if key == "unphased":
            assert {r["hp"] for r in d.rows} == {0}
            assert "Sampling alerts for this group" in d.effects.text()
            assert "CIGAR signatures" in d.sampling_hint.text()
        if key == "clips":
            assert any(r["clips"] for r in d.rows)
        for i, flag in enumerate(d.audit["flags"], 1):
            d.flags.setCurrentIndex(i)
            assert len(d.matches) == flag["full"]
        d.close()
    w.switch(3)
    w.kind.setCurrentIndex(0)
    w.show_fidelity()
    assert "SVG verified" in reports[-1]
    print("OK • inspection, alerts, all five examples, sampling counts and SVG integrity", flush=True)


if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    w = Window()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    app.processEvents()
    try:
        with tempfile.TemporaryDirectory(dir=ROOT / ".private") as scratch:
            flow(w, Path(scratch))
    finally:
        w.close()
