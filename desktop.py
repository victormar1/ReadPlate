"""ReadPlate desktop. Local Windows UI with one isolated WSL session per window."""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from PyQt5.QtCore import QLibraryInfo, Qt, QTimer, QTranslator, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QWidget,
)

from readplate import __version__
from readplate.audit import file_digest, verify_bundle
from readplate.events import KINDS
from readplate.examples import DEMOS, ROOT, demo_job
from readplate.messages import use_french
from readplate.settings import Settings
from studio import projects
from studio.analysis import analysis_html, flag_label
from studio.backend import Backend
from studio.board import Board, side_layout
from studio.forms import Forms
from studio.inspection import inspect_panel
from studio.language import LANGUAGE, ui, warning
from studio.viewer import Preview
from studio.widgets import STYLE, box, button, install_theme, label, logo, pane, row, rule


class Window(Forms, Backend, Board, QWidget):
    def __init__(self):
        super().__init__()
        if LANGUAGE == "fr":
            use_french()
        self.setObjectName("shell")
        self.setWindowTitle("ReadPlate")
        self.setWindowIcon(logo())
        self.setStyleSheet(STYLE)
        self.setMinimumSize(995, 675)
        self.resize(1250, 850)
        self.setAcceptDrops(True)
        self.inputs = {}
        self.mode = self.current = self.active_job = self.exported = None
        self.pending_temp = self.temporary = None
        self.valid_panel = False
        self.loading = True
        self.stats = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        projects.PRIVATE.mkdir(exist_ok=True)
        layout = box(self, True, gap=0)
        bar = pane("bar")
        top = box(bar, gap=10)
        top.setContentsMargins(21, 9, 20, 9)
        mark = label()
        mark.setPixmap(self.windowIcon().pixmap(34, 34))
        top.addWidget(mark)
        top.addWidget(label("ReadPlate", "brand"))
        top.addWidget(label(__version__, "hint"))
        top.addStretch()
        self.demos = QComboBox()
        self.demos.addItem(ui("My files"), None)
        demo_names = {
            "del64": ui("64 bp deletion"),
            "del4": ui("4 bp deletion"),
            "unphased": ui("Unphased + annotated VCF"),
            "clips": ui("Soft clips and SNPs"),
            "whatshap": ui("BAM without HP tags + WhatsHap"),
        }
        for key in DEMOS:
            title = demo_names[key]
            self.demos.addItem(ui("Demo  ·  ") + title, key)
        self.demos.activated.connect(lambda i: self.load(self.demos.itemData(i)))
        top.addWidget(self.demos)
        self.new = button(ui("New panel"), lambda: self.load(None))
        top.addWidget(self.new)
        self.open_btn = button(ui("Open folder"), self.open_results, "subtle")
        top.addWidget(self.open_btn)
        self.open_btn.hide()
        top.addWidget(button("Guide", self.guide, "subtle"))
        self.locale_button = button(
            "English" if LANGUAGE == "fr" else "Français", self.other_language, "subtle"
        )
        self.locale_button.setToolTip(ui("Open a separate window in French. Your current work stays here."))
        top.addWidget(self.locale_button)
        layout.addWidget(bar)
        self.nav = pane("bar")
        tabs = box(self.nav, gap=1)
        tabs.setContentsMargins(5, 0, 17, 0)
        self.buttons = []
        for i, name in enumerate((ui("Explore"), ui("Analyze"), ui("Compose"), ui("Export"))):
            obj = button(name, lambda _, k=i: self.switch(k), "nav")
            obj.setCheckable(True)
            obj.setShortcut("Ctrl+" + str(i + 1))
            self.buttons.append(obj)
            tabs.addWidget(obj)
        tabs.addStretch()
        self.health = button(ui("Check installation"), self.diagnose, "subtle")
        tabs.addWidget(self.health)
        layout.addWidget(self.nav)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        bottom = pane("foot")
        footer = box(bottom, gap=12)
        footer.setContentsMargins(19, 5, 16, 5)
        self.progress = label(ui("Local session    ·    Source files are read-only."), "hint", True)
        footer.addWidget(self.progress, 1)
        self.cancel_btn = button(ui("Cancel job"), self.cancel)
        self.cancel_btn.hide()
        footer.addWidget(self.cancel_btn)
        self.status_open = button(ui("Details"), self.last_details, "subtle")
        self.status_open.hide()
        footer.addWidget(self.status_open)
        layout.addWidget(bottom)
        self.pages.addWidget(self.explorer())
        self.pages.addWidget(self.analysis_page())
        self.pages.addWidget(self.composition())
        self.pages.addWidget(self.delivery())
        self.load("del64")

    def explorer(self):
        page = pane("stage")
        body = box(page, gap=0)
        self.rail = pane("rail")
        self.rail.setFixedWidth(371)
        left = box(self.rail, True, gap=0)
        self.tabs = QTabWidget()
        left.addWidget(self.tabs)
        self.sources()
        self.filters()
        self.figure()
        left.addWidget(rule())
        actions = box(None, True, padding=13)
        actions.addLayout(
            row(
                button(ui("Load"), self.load_config, "subtle"),
                button(ui("Style only"), lambda: self.load_config(True), "subtle"),
                1,
                button(ui("Reset"), self.reset_style, "subtle"),
            )
        )
        self.render = button(ui("Render preview"), self.generate, "accent")
        self.render.setShortcut("Ctrl+Return")
        actions.addWidget(self.render)
        left.addLayout(actions)
        body.addWidget(self.rail)
        p = box(None, True, 23, 11)
        body.addLayout(p, 1)
        self.head = label("", "headline")
        self.info = label("", "hint", True)
        self.state = label("", "status")
        p.addLayout(row(self.head, 1, self.state))
        self.magnify = QCheckBox(ui("Magnifier"))
        self.preview = Preview()
        self.magnify.toggled.connect(lambda value: setattr(self.preview, "loupe", value))
        self.inspect_btn = button(ui("Inspect alignments"), lambda: inspect_panel(self))
        self.inspect_btn.setShortcut("Ctrl+I")
        self.inspect_btn.setToolTip(ui("Compare all eligible alignments with the figure    Ctrl+I"))
        details = box(None)
        details.addWidget(self.info, 1)
        details.addWidget(self.inspect_btn)
        details.addWidget(self.magnify)
        p.addLayout(details)
        self.unzoom = button(ui("Show parent window"), self.unzoom_panel, "subtle")
        self.unzoom.hide()
        p.addWidget(self.unzoom)
        p.addWidget(self.preview, 1)
        self.hover = label("", "readout", True)
        self.preview.hovered.connect(self.cursor_text)
        self.preview.picked.connect(self.picked)
        p.addWidget(self.hover)
        p.addWidget(rule())
        counts = box(None, gap=8)
        counts.addWidget(label(ui("Shown / eligible"), "hint"))
        self.counts = {}
        for k in ("1", "2", "0"):
            counts.addStretch()
            swatch = label()
            swatch.setFixedSize(14, 7)
            counts.addWidget(swatch)
            num = label("", "count")
            counts.addWidget(num)
            self.counts[k] = (swatch, num)
        p.addLayout(counts)
        self.detail = label("", "hint", True)
        self.rows_btn = button(ui("Show all reads"), self.toggle_rows, "subtle")
        self.rows_btn.hide()
        p.addLayout(row(self.detail, 1, self.rows_btn))
        self.notice = label("", "alert", True)
        p.addWidget(self.notice)
        self.destination = label("", "hint")
        self.export_btn = button(ui("Archive panel"), lambda: self.export(False))
        self.add_btn = button(ui("Add to plate"), lambda: self.add_panel(False), "accent")
        self.zoom_btn = button(ui("Linked zoom"), lambda: self.add_panel(True))
        p.addLayout(row(self.zoom_btn, 1, self.export_btn, self.add_btn))
        return page

    def analysis_page(self):
        page = pane("stage")
        layout = box(page, gap=0)
        left, p = side_layout()
        layout.addWidget(left)
        p.addWidget(label(ui("Marked event"), "section"))
        self.event = self.event_picker()
        self.target = self.event.value
        p.addWidget(self.event)
        self.number(p, ui("Minimum flank (bp)"), "anchor")
        self.number(p, ui("Tolerance per boundary (bp)"), "tolerance")
        p.addWidget(
            label(ui("Reads with different boundaries stay separate from the exact count."), "hint", True)
        )
        p.addWidget(rule())
        p.addWidget(label(ui("Bases on the same read"), "section"))
        p.addWidget(self.entry("probes", ui("Positions, e.g. 1157,1220")))
        p.addWidget(
            label(ui("Up to 16 positions in this window. Click the figure to add a base."), "hint", True)
        )
        p.addWidget(rule())
        self.drop_target = self.flag(p, "exclude_target", ui("Exclude target from phase markers"))
        self.drop_target.setEnabled(False)
        self.phase.currentIndexChanged.connect(self.phase_state)
        p.addWidget(
            label(
                ui(
                    "Compare WhatsHap assignments with and without markers overlapping the event or the first selected position."
                ),
                "hint",
                True,
            )
        )
        p.addWidget(button(ui("Recalculate"), self.generate, "accent"))
        self.compare_rows = button(ui("Inspect alignments"), lambda: inspect_panel(self))
        self.compare_rows.setShortcut("Ctrl+I")
        p.addWidget(self.compare_rows)
        p.addWidget(button(ui("View full report"), self.full_report))
        p.addWidget(rule())
        p.addWidget(label(ui("Additional tracks"), "section"))
        p.addWidget(
            label(
                ui(
                    "Analyze the original alignment file separately. Only the region, MAPQ and PNG resolution carry over."
                ),
                "hint",
                True,
            )
        )
        p.addWidget(button(ui("Junctions, segments and MM/ML"), self.special_tracks))
        p.addWidget(button(ui("Try the three-track demo"), self.demo_tracks, "subtle"))
        p.addStretch()
        right = box(None, True, 22, 10)
        layout.addLayout(right, 1)
        self.analysis_state = label("", "hint", True)
        right.addWidget(self.analysis_state)
        self.analysis_view = QTextBrowser()
        self.analysis_view.setOpenExternalLinks(False)
        right.addWidget(self.analysis_view, 1)
        right.addLayout(
            row(
                button(ui("Back to figure"), lambda: self.switch(0)),
                1,
                button(ui("Add to plate"), lambda: self.add_panel(False), "accent"),
            )
        )
        return page

    def demo_tracks(self):
        out = self.temp_output()

        def done(reply):
            dlg = QDialog(self)
            dlg.setWindowTitle(ui("Three tracks · Synthetic example"))
            dlg.resize(870, 620)
            layout = box(dlg, True, 16)
            preview = Preview()
            preview.set_image(Path(out) / "figure.png")
            layout.addWidget(preview, 1)
            layout.addWidget(
                label(
                    ui(
                        "Segment colors distinguish primary and supplementary alignments. Missing MM tags carry no interpretation."
                    ),
                    "hint",
                    True,
                )
            )

            def save():
                parent = self.pick_parent(ui("Save synthetic tracks in…"))
                if parent:
                    try:
                        names = (*projects.ART, "methods.txt", "report.json")
                        self.saved(
                            projects.new_bundle(
                                parent,
                                ui("Tracks_demo"),
                                lambda dst: projects.copy_set(Path(out), dst, names),
                            )
                        )
                        dlg.accept()
                    except (OSError, ValueError) as err:
                        self.message(str(err))

            layout.addLayout(
                row(button(ui("Close"), dlg.reject), 1, button(ui("Save demo"), save, "accent"))
            )
            dlg.exec_()

        self.request("special", done, demo_tracks=True, out=out)

    def special_tracks(self):
        try:
            job = self.job()
        except ValueError as exc:
            return self.message(str(exc))
        threshold, ok = QInputDialog.getInt(
            self, ui("Base modifications"), ui("Minimum ML score from 0 to 255"), 128, 0, 255
        )
        if not ok:
            return
        parent = self.pick_parent(ui("Create an additional tracks folder in…"))
        if not parent:
            return
        out = parent / datetime.datetime.now().strftime(ui("Tracks_%Y%m%d_%H%M%S_%f"))
        s = job["settings"]

        def done(reply):
            r = reply["report"]
            self.saved(out)
            self.show_text(
                ui("Additional tracks"),
                ui(
                    "{}    ·    MAPQ ≥ {}    ·    ML ≥ {}\n\nPrimary alignments    {}\nJunctions drawn    {}\nSegments drawn    {}\nModifications drawn    {}\n\n",
                    s["region"],
                    s["mapq"],
                    threshold,
                    r["qc"]["primary"],
                    r["plotted"]["junctions"],
                    r["plotted"]["supplementary"],
                    r["plotted"]["modifications"],
                )
                + "\n".join(r.get("warnings", []))
                + ui("\n\nFigures and report saved. Select “Open folder”."),
            )

        self.request(
            "special",
            done,
            bam=job["bam"],
            fasta=job["fasta"],
            region=s["region"],
            out=str(out),
            mapq=s["mapq"],
            min_ml=threshold,
            dpi=s["dpi"],
        )

    def phase_state(self):
        enabled = self.phase.currentIndex() == 1
        self.drop_target.setEnabled(enabled)
        if not enabled:
            self.drop_target.setChecked(False)

    def cursor_text(self, text):
        if not self.valid_panel:
            self.hover.setText(
                ui("Previous preview · Refresh before inspecting reads.")
                if self.current
                else ui("Drop local files here or choose a demo.")
            )
        elif not self.preview.coords:
            self.hover.setText(ui("Render the panel again to see individual read details."))
        else:
            self.hover.setText(
                text or ui("Hover for depth. Click to inspect a base or drag to mark an interval.")
            )

    def picked(self, a, b):
        if not self.valid_panel:
            return
        if a == b:
            sites = [x.strip() for x in self.inputs["probes"].text().split(",") if x.strip()]
            if str(a) not in sites:
                sites.append(str(a))
            self.inputs["probes"].setText(",".join(sites))
        else:
            if self.event.kind.currentData() in ("insertion", "translocation"):
                self.event.kind.setCurrentIndex(0)
            self.target.setText(f"{a}-{b}")
        self.switch(1)
        self.generate()

    def switch(self, index):
        if index == 3:
            self.kind.setCurrentIndex(int(self.pages.currentIndex() == 2 and bool(self.plate_current)))
            self.delivery_preview()
        self.pages.setCurrentIndex(index)
        for i, b in enumerate(self.buttons):
            b.setChecked(i == index)

    def load(self, key):
        self.mode = key
        job = demo_job(key) if key else {}
        self.switch(0)
        self.tabs.setCurrentIndex(0)
        self.demos.setCurrentIndex(max(0, self.demos.findData(key)))
        self.fill(
            {
                k: str(Path(job[k]).relative_to(ROOT)) if job.get(k) else ""
                for k in (*projects.SOURCES, "sample")
            }
        )
        self.fill(job.get("settings", asdict(Settings())))
        self.clear()
        if key:
            folder = ROOT / "examples" / key
            if all((folder / name).is_file() for name in projects.ARCHIVE):
                try:
                    self.show_result(folder)
                except (ValueError, OSError, KeyError, TypeError):
                    self.clear()
                    self.generate()
            else:
                self.generate()
        else:
            self.inputs["bam"].setFocus()
        self.reset_status()

    def reset_status(self):
        self.status_open.hide()
        self.progress.setText(ui("Local processing    ·    No network transfer    ·    Read-only sources"))

    def to_editor(self, job):
        self.mode = None
        self.demos.setCurrentIndex(0)
        self.fill({k: job.get(k, "") for k in (*projects.SOURCES, "sample")})
        self.fill(job["settings"])
        self.clear()
        self.edit_zoom = job.get("zoom")

    def detach_demo(self):
        if self.mode:
            self.mode = None
            self.demos.setCurrentIndex(0)
            self.fill(
                {
                    k: ""
                    for k in (
                        *projects.SOURCES[1:],
                        *("sample", "region", "partner", "transcripts", "clip_after", "probes"),
                        *KINDS,
                    )
                }
            )
            self.phase.setCurrentIndex(0)
            self.clear()

    def load_config(self, style_only=False):
        name, _ = QFileDialog.getOpenFileName(self, ui("Load settings"), "", ui("Settings (*.json)"))
        if name:
            try:
                s = Settings.load(name)
                s.validate()
                self.fill({k: v for k, v in asdict(s).items() if not style_only or k in projects.STYLE})
                self.dirty()
            except (TypeError, ValueError, OSError) as exc:
                self.message(ui("Could not read settings. ") + str(exc))

    def reset_style(self):
        self.fill({k: v for k, v in asdict(Settings()).items() if k in projects.FILTERS | projects.STYLE})
        self.dirty()

    def dirty(self):
        if self.loading:
            return
        self.valid_panel = False
        for b in (self.add_btn, self.zoom_btn, self.export_btn, self.inspect_btn, self.compare_rows):
            b.setEnabled(False)
        self.state.setText(ui("Previous preview") if self.current else ui("Ready to render"))
        self.notice.hide()
        self.rows_btn.hide()
        self.analysis_state.setText(ui("Settings changed · Recalculate to update the results."))
        self.cursor_text("")

    def clear(self):
        self.current = self.active_job = self.edit_zoom = None
        self.unzoom.hide()
        self.stats = {}
        if self.temporary:
            self.temporary.cleanup()
            self.temporary = None
        self.preview.set_image()
        self.analysis_view.clear()
        self.dirty()
        self.head.setText(ui("New panel"))
        self.info.setText(ui("Sorted BAM or CRAM · Temporary index if needed"))
        self.detail.setText(ui("Source files remain unchanged."))
        for swatch, num in self.counts.values():
            swatch.setStyleSheet("")
            num.setText("—")

    def temp_output(self):
        self.pending_temp = tempfile.TemporaryDirectory(prefix="preview-", dir=projects.PRIVATE)
        return str(Path(self.pending_temp.name) / "bundle")

    def unzoom_panel(self):
        self.edit_zoom = None
        self.unzoom.hide()
        self.dirty()
        self.generate()

    def toggle_rows(self):
        if self.process or not self.valid_panel:
            return
        if self.panel_snapshot != projects.source_snapshot([self.active_job]):
            self.dirty()
            return self.message(ui("A source changed. Run the calculation again."))
        self.inputs["all_reads"].toggle()
        self.generate()

    def generate(self):
        if self.process:
            return
        try:
            self.pending_job = self.job()
            if self.edit_zoom:
                self.pending_job["zoom"] = self.edit_zoom
            self.pending_snapshot = projects.source_snapshot([self.pending_job])
            out = self.temp_output()
        except (ValueError, OSError) as exc:
            self.message(str(exc))
            return
        self.request("render", self.rendered, job=dict(self.pending_job, out=out))

    def rendered(self, result):
        if self.pending_snapshot != projects.source_snapshot([self.pending_job]):
            self.dirty()
            return self.message(ui("A source changed. Run the calculation again."))
        self.show_result(Path(self.pending_temp.name) / "bundle", result)
        if self.temporary:
            self.temporary.cleanup()
        self.temporary, self.pending_temp = self.pending_temp, None
        if result.get("cached"):
            self.progress.setText(ui("Style updated from cache    ·    Alignments were not read again"))

    def show_result(self, folder, result=None):
        digest = file_digest(folder / "report.json")
        stats = json.loads(projects.load_json(folder / "report.json"))
        if result is not None and stats != result["report"]:
            raise ValueError(ui("The report no longer matches the rendering."))
        if result is None:
            verify_bundle(folder, plate=False)
        s = Settings.load(folder / "settings.json")
        self.report_digest = digest
        self.stats = stats
        self.inspection_token = (result or {}).get("inspection_token")
        self.active_job = self.pending_job if result else self.job()
        self.panel_snapshot = (
            self.pending_snapshot if result else projects.source_snapshot([self.active_job])
        )
        self.unzoom.setVisible(bool(self.edit_zoom))
        self.current = folder
        self.valid_panel = True
        name = ui("Detail · ") + self.edit_zoom if self.edit_zoom else s.region
        self.head.setToolTip(name)
        self.head.setText(
            self.head.fontMetrics().elidedText(name, Qt.ElideMiddle, max(300, self.width() - 610))
        )
        self.state.setText(ui("Synthetic example") if self.mode else ui("Local analysis"))
        tags = ui("CRAM HP tags") if stats["phase"]["method"].startswith("CRAM") else ui("BAM HP tags")
        phase = "WhatsHap" if s.phase == "whatshap" else tags
        self.info.setText(
            f"{phase}  ·  MAPQ ≥ {s.mapq}  ·  {s.width_mm:g}\u00a0×\u00a0{s.height_mm:g}\u00a0mm  ·  {s.dpi}\u00a0dpi"
        )
        self.preview.set_image(folder / "figure.png", stats, (result or {}).get("rows"))
        self.cursor_text("")
        for k, name, color in (("1", "HP1", s.hp1), ("2", "HP2", s.hp2), ("0", ui("Unphased"), s.grey)):
            swatch, num = self.counts[k]
            swatch.setStyleSheet("background:" + color)
            num.setText(f"{name}   {stats['shown'][k]} / {stats['available'][k]}")
        detail = (ui("Parent window · ") if self.edit_zoom else "") + ui(
            "Depth {}–{}× before sampling. ", stats["min_depth"], stats["max_depth"]
        )
        target = stats.get("analysis", {}).get("target")
        if stats.get("multiple_ps"):
            detail += ui("Multiple phase sets. See Analyze for counts by set.")
        elif target:
            detail += ui("Exact target D    ") + "    ·    ".join(
                f"{name}  {v['exact']}/{v['eligible']}"
                for k, name in (("1", "HP1"), ("2", "HP2"), ("0", ui("Unphased")))
                if (v := target["by_hp"][k])["eligible"]
            )
        else:
            detail += ui("Displayed rows cannot measure allele frequency.")
        self.detail.setText(detail)
        warnings = [warning(msg) for msg in stats["warnings"]]
        audit = stats.get("analysis", {}).get("sampling", {})
        self.rows_btn.setText(ui("Restore row limits") if s.all_reads else ui("Show all reads"))
        self.rows_btn.setVisible(
            s.all_reads or (audit.get("subsampled", False) and audit.get("can_show_all", False))
        )
        if audit.get("sensitive") or audit.get("incomplete"):
            part = ui(" (partial)") if audit["incomplete"] else ""
            warnings.insert(0, ui("Sampling{} · {}. See Analyze.", part, flag_label(audit)))
        self.notice.setText("  ".join(warnings)[:300])
        self.notice.setVisible(bool(warnings))
        self.analysis_state.setText(
            ui("Observations from all eligible alignments · Group heights reflect the sample.")
        )
        self.analysis_view.setHtml(analysis_html(stats))
        for b in (self.add_btn, self.zoom_btn, self.export_btn, self.inspect_btn, self.compare_rows):
            b.setEnabled(True)

    def busy(self, active):
        for obj in (self.pages, self.nav, self.new, self.demos):
            obj.setEnabled(not active)
        self.cancel_btn.setVisible(active)
        self.cancel_btn.setEnabled(True)
        self.status_open.hide()
        if not active:
            self.progress.setText(ui("Completed in {} s    ·    Local processing", self.elapsed()))

    def elapsed(self):
        import time

        return f"{time.monotonic() - self.started_at:.1f}"

    def message(self, msg):
        self.last_message = str(msg)
        self.progress.setText(self.last_message[:204])
        self.status_open.setVisible(len(self.last_message) > 204)
        self.progress.setToolTip(self.last_message)
        if self.pages.currentIndex() == 0 and not self.valid_panel:
            self.notice.setText(self.last_message[:250])
            self.notice.show()

    def last_details(self):
        self.show_text(ui("Details"), self.last_message)

    def show_text(self, title, text):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(735, 530)
        p = box(dlg, True, 16)
        view = QTextBrowser()
        view.setPlainText(text)
        p.addWidget(view)
        p.addWidget(button(ui("Close"), dlg.accept))
        dlg.exec_()

    def full_report(self):
        if self.stats and self.valid_panel:
            self.show_text(ui("Panel report"), json.dumps(self.stats, ensure_ascii=False, indent=2))
        else:
            self.message(ui("Recalculate to refresh the results."))

    def pick_parent(self, prompt):
        result = QFileDialog.getExistingDirectory(self, prompt, str(projects.PRIVATE))
        if not result:
            return None
        try:
            path = projects.local(result)
            if any(part.lower().startswith(("onedrive", "dropbox", "google drive")) for part in path.parts):
                self.message(ui("The selected folder may be synced. Choose a private local folder."))
                return None
            return path
        except ValueError as exc:
            self.message(str(exc))
            return None

    def export(self, article=False):
        is_plate = self.pages.currentIndex() == 3 and bool(self.kind.currentIndex())
        src = self.plate_current if is_plate else (self.current if self.valid_panel else None)
        if not src:
            return self.message(ui("Render the proof again."))
        parent = self.pick_parent(
            ui("Create a figure folder") if article else ui("Create a private analysis archive")
        )
        if parent:
            try:
                snapshot = self.snapshot if is_plate else self.panel_snapshot
                if snapshot != projects.source_snapshot(self.jobs if is_plate else [self.active_job]):
                    return self.message(ui("A source has changed. Recalculate before exporting."))
                formats = [ext for ext, b in self.formats.items() if b.isChecked()]
                self.saved(
                    projects.export_files(
                        src,
                        parent,
                        plate=is_plate,
                        article=article,
                        formats=formats,
                        expected=self.plate_digest if is_plate else self.report_digest,
                    )
                )
            except (OSError, ValueError) as exc:
                self.message(ui("Export failed. {}", exc))

    def saved(self, new):
        self.exported = new
        self.progress.setText(ui("Saved locally    ·    {}", new.name))
        self.progress.setToolTip(str(new))
        self.open_btn.show()

    def open_results(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.exported)))

    def guide(self):
        path = ROOT / ("studio/guide.fr.txt" if LANGUAGE == "fr" else "Guide.txt")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def other_language(self):
        # Keep the active worker, its in-memory inspection and unsaved plate untouched.
        target = "en" if LANGUAGE == "fr" else "fr"
        try:
            subprocess.Popen(
                [sys.executable, "-E", "-s", str(ROOT / "desktop.py")],
                cwd=ROOT,
                env=dict(os.environ, READPLATE_LANG=target),
            )
        except OSError:
            self.message(ui("Could not start another window."))

    def diagnose(self):
        def done(reply):
            report = reply["report"]
            self.health.setText(
                ui("Installation verified")
                if report["render"] and report["cram"] and report["whatshap"]
                else ui("Incomplete check")
            )
            self.show_text(
                ui("Local diagnostics"),
                ui("Qt interface    OK\n")
                + "\n".join(
                    f"{name}    {'OK' if report[k] else ui('Failed')}"
                    for k, name in (
                        ("render", ui("Coverage, target and rendering")),
                        ("cram", "CRAM 3.1 / CRAI / FASTA"),
                        ("whatshap", "WhatsHap"),
                    )
                )
                + "\n\nVersions\n"
                + "\n".join(f"{k}    {v}" for k, v in report["versions"].items())
                + "\n"
                + "\n".join(report["warnings"]),
            )

        self.request("diagnose", done)

    def inspect_bam(self):
        def done(reply):
            names = reply["contigs"]
            if not names:
                return self.message(ui("This file has no contigs."))
            choice, ok = QInputDialog.getItem(self, "Contigs", ui("Contig name"), list(names), 0, True)
            if ok and choice in names:
                last = names[choice]
                value, ok = QInputDialog.getText(
                    self,
                    ui("Region"),
                    ui("{} · length {:,} bp", choice, last),
                    text=f"{choice}:1-{min(last, 500)}",
                )
                if ok:
                    self.apply_locus({"region": value})

        self.request("inspect", done, bam=self.inputs["bam"].text().strip())

    def apply_locus(self, data):
        if not data:
            return
        self.fill(
            {
                **dict.fromkeys(KINDS, ""),
                "partner": "",
                "clip_after": "",
                "tick_step": "",
                "probes": "",
                "exclude_target": False,
                **data,
            }
        )
        self.edit_zoom = None
        self.dirty()

    def choose_locus(self):
        from studio.locus import choose_locus

        self.apply_locus(choose_locus(self))

    def dragEnterEvent(self, event):
        if (
            not self.process
            and event.mimeData().hasUrls()
            and all(u.isLocalFile() for u in event.mimeData().urls())
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.process:
            return
        data = {}
        for u in event.mimeData().urls():
            path = u.toLocalFile()
            key = next(
                (
                    k
                    for k, endings in {
                        "bam": projects.ALIGNMENTS,
                        "fasta": (".fa", ".fna", ".fasta", ".fa.gz", ".fasta.gz"),
                        "vcf": (".vcf", ".vcf.gz", ".vcf.bgz"),
                        "bed": (".bed", ".bed.gz"),
                        "genes": tuple(
                            ending + packed
                            for ending in (".gtf", ".gff", ".gff3")
                            for packed in ("", ".gz", ".bgz")
                        ),
                    }.items()
                    if path.lower().endswith(endings)
                ),
                None,
            )
            if not key:
                continue
            if key in data:
                return self.message(
                    ui("Choose one file per input. For multiple alignment files, import a TSV.")
                )
            data[key] = path
        if data:
            if "bam" in data:
                self.load(None)
            self.switch(0)
            self.fill(data)
            self.dirty()
            event.acceptProposedAction()

    def closeEvent(self, event):
        if self.process:
            event.ignore()
            self.closing = True
            self.cancel()
            return
        self.shutdown()
        for temp in (self.pending_temp, self.temporary, self.plate_temp):
            if temp:
                temp.cleanup()
        event.accept()


if __name__ == "__main__":
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    install_theme(app)
    if LANGUAGE == "fr":
        translator = QTranslator(app)
        if translator.load("qtbase_fr", QLibraryInfo.location(QLibraryInfo.TranslationsPath)):
            app.installTranslator(translator)
    window = Window()
    window.show()
    sys.exit(app.exec_())
