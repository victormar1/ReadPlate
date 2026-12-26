"""Shared panel collection, revision snapshots and article delivery."""

import datetime
import json
from copy import deepcopy
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QScrollArea,
    QTextBrowser,
)

from readplate.examples import ROOT, demo_job
from readplate.settings import region_parts
from studio.language import ui, warning

from . import projects
from .viewer import Preview
from .widgets import box, button, label, pane, row, rule


def side_layout():
    content = pane("form")
    scroll = QScrollArea()
    scroll.setWidget(content)
    scroll.setWidgetResizable(True)
    scroll.setFixedWidth(371)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return scroll, box(content, True, 18, 8)


class Board:
    def composition(self):
        page = pane("stage")
        panel = box(page, gap=0)
        rail, p = side_layout()
        panel.addWidget(rail)
        self.jobs = []
        self.plate_frames = None
        self.extra_views = []
        self.plate_current = self.plate_temp = self.snapshot = None
        self.history = []
        self.future = []
        self.plist = QListWidget()
        self.plist.setMinimumHeight(144)
        self.plist.setMaximumHeight(215)
        self.plist.itemDoubleClicked.connect(lambda _item: self.edit_selected())
        p.addLayout(
            row(label(ui("Panels"), "section"), 1, button(ui("A–F example"), self.example_board, "subtle"))
        )
        p.addWidget(self.plist)
        p.addLayout(
            row(
                button("↑", lambda: self.change("up")),
                button("↓", lambda: self.change("down")),
                button(ui("Copy"), lambda: self.change("copy")),
                button(ui("Remove"), lambda: self.change("remove")),
            )
        )
        p.addLayout(
            row(
                button(ui("Edit"), self.edit_selected),
                button(ui("Replace with preview"), self.replace_selected),
            )
        )
        p.addLayout(
            row(
                button(ui("Import TSV"), self.import_jobs, "subtle"),
                1,
                button(ui("Undo"), lambda: self.undo(False), "subtle"),
                button(ui("Redo"), lambda: self.undo(True), "subtle"),
            )
        )
        p.addWidget(rule())
        p.addWidget(label(ui("Layout"), "section"))
        self.opts = {}
        for k, title in (
            ("title", ui("Optional title in English")),
            ("columns", ui("Columns")),
            ("width_mm", ui("Total width (mm)")),
            ("panel_height_mm", ui("Panel height (mm)")),
            ("dpi", ui("PNG resolution (dpi)")),
        ):
            obj = QLineEdit(str(projects.LAYOUT[k]))
            if k == "title":
                obj.setPlaceholderText(title)
                p.addWidget(obj)
            else:
                obj.setAlignment(Qt.AlignRight)
                obj.setFixedWidth(82)
                p.addLayout(row(label(title), 1, obj))
            obj.textChanged.connect(self.board_dirty)
            self.opts[k] = obj
        for k, text in (
            ("shared_depth", ui("Shared depth scale")),
            ("legend", ui("Shared legend in English")),
        ):
            obj = QCheckBox(text)
            obj.setChecked(True)
            obj.toggled.connect(self.board_dirty)
            self.opts[k] = obj
            p.addWidget(obj)
        p.addLayout(
            row(button(ui("Common MAPQ"), self.bulk_mapq), button(ui("Use preview style"), self.bulk_style))
        )
        p.addStretch()
        right = box(None, True, 24, 12)
        panel.addLayout(right, 1)
        self.board_status = label(ui("Add panels or try the A–F example."), "hint", True)
        self.plate_preview = Preview()
        self.plate_preview.setText(ui("Add a panel from Explore or open a plate."))
        self.plate_preview.setWordWrap(True)
        self.board_title = label(ui("Manuscript plate"), "headline")
        right.addLayout(
            row(
                self.board_title,
                1,
                button(ui("Open"), self.open_project),
                button(ui("Save"), self.save_project),
            )
        )
        right.addWidget(self.board_status)
        right.addWidget(self.plate_preview, 1)
        self.board_hint = label(
            ui("Panel settings are captured when added. Double-click a row to edit it."),
            "hint",
            True,
        )
        right.addWidget(self.board_hint)
        self.compose_btn = button(ui("Compose plate"), self.compose, "accent")
        right.addLayout(row(1, self.compose_btn))
        return page

    def options(self):
        opts = {}
        for k, obj in self.opts.items():
            value = projects.LAYOUT[k]
            if isinstance(value, bool):
                opts[k] = obj.isChecked()
            elif k == "title":
                opts[k] = obj.text().strip()
            elif k in ("columns", "dpi"):
                opts[k] = int(obj.text())
            else:
                opts[k] = float(obj.text().replace(",", "."))
        if self.plate_frames:
            opts["frames"] = deepcopy(self.plate_frames)
        return opts

    def board_dirty(self):
        self.plate_current = None
        self.board_status.setText(ui("{} panel(s)   ·   Composition needs updating", len(self.jobs)))
        self.board_hint.setText(
            ui("A linked detail keeps the parent sample. HP labels are local to each source.")
        )
        self.plate_preview.clear()
        self.plate_preview.image = type(self.plate_preview.image)()
        self.plate_preview.setText(
            ui("Select “Compose plate”.") if self.jobs else ui("Add a panel or open the A–F example.")
        )

    def update_jobs(self, jobs, focus=0, remember=True):
        if len(jobs) > 26:
            raise ValueError(ui("A plate can contain up to 26 panels."))
        checked = [projects.checked_job(j) for j in jobs]
        if remember:
            self.history = (self.history + [deepcopy(self.jobs)])[-20:]
            self.future.clear()
        if len(checked) != len(self.jobs):
            self.plate_frames = None
        self.jobs = checked
        self.plist.clear()
        for i, j in enumerate(checked):
            s = j["settings"]
            prefix = ui("Linked · ") if j.get("zoom") else ""
            self.plist.addItem(f"{chr(65 + i)}    {prefix}{s['title'] or j.get('zoom') or s['region']}")
            self.plist.item(i).setToolTip(f"{s['region']}    MAPQ ≥ {s['mapq']}    {s['phase']}")
        self.plist.setCurrentRow(max(0, min(focus, len(jobs) - 1)))
        self.board_dirty()

    def undo(self, forward):
        stack = self.future if forward else self.history
        if stack:
            (self.history if forward else self.future).append(deepcopy(self.jobs))
            self.update_jobs(stack.pop(), remember=False)

    def example_board(self):
        jobs = []
        for key, title in (
            ("del64", "64 bp deletion"),
            ("del4", "4 bp deletion"),
            ("clips", "Soft clips"),
            ("unphased", "Without HP tags"),
            ("whatshap", "Reassigned with WhatsHap"),
            ("del64", "64 bp deletion"),
        ):
            j = demo_job(key)
            j["settings"]["title"] = title
            jobs.append(j)
        jobs[-1]["zoom"] = "syn1:1121-1280"
        self.plate_frames = None
        self.extra_views = []
        self.update_jobs(jobs)
        self.board_label()
        self.compose()

    def change(self, op):
        i = self.plist.currentRow()
        if i < 0:
            return
        jobs = deepcopy(self.jobs)
        if op == "remove":
            jobs.pop(i)
        elif op == "copy":
            if len(jobs) >= 26:
                return self.message(ui("Maximum of 26 panels."))
            jobs.insert(i + 1, deepcopy(jobs[i]))
            i += 1
        else:
            to = i + (1 if op == "down" else -1)
            if not 0 <= to < len(jobs):
                return
            jobs[i], jobs[to] = jobs[to], jobs[i]
            i = to
        self.update_jobs(jobs, i)

    def edit_selected(self):
        i = self.plist.currentRow()
        if i >= 0:
            self.to_editor(self.jobs[i])
            self.switch(0)
            self.generate()

    def replace_selected(self):
        i = self.plist.currentRow()
        if i < 0 or not self.valid_panel:
            return self.message(ui("Render a valid panel in Explore and select a row to replace."))
        jobs = deepcopy(self.jobs)
        jobs[i] = deepcopy(self.active_job)
        self.update_jobs(jobs, i)

    def add_panel(self, zoom=False):
        if not self.valid_panel:
            return self.message(ui("Refresh this panel before adding it."))
        j = deepcopy(self.active_job)
        if zoom:
            c, a, b = region_parts(j["settings"]["region"])
            t = self.stats.get("analysis", {}).get("target")
            if t:
                w = max(12, (t["end"] - t["start"] + 1) // 3)
                a, b = max(a, t["start"] - w), min(b, t["end"] + w)
            val, ok = QInputDialog.getText(
                self, ui("Linked detail"), ui("Region within parent window"), text=f"{c}:{a}-{b}"
            )
            if not ok:
                return
            j["zoom"] = val.strip()
        try:
            self.update_jobs(self.jobs + [j], len(self.jobs))
            self.switch(2)
        except ValueError as exc:
            self.message(str(exc))

    def import_jobs(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, ui("Import plate"), str(ROOT / "examples"), ui("Table (*.tsv)")
        )
        if filename:
            try:
                self.update_jobs(projects.import_table(filename))
                self.plate_frames = None
                self.extra_views = []
                self.board_label()
            except (ValueError, OSError) as exc:
                self.message(str(exc))

    def bulk_mapq(self):
        if self.jobs:
            val, ok = QInputDialog.getInt(
                self,
                ui("Revision"),
                ui("Minimum MAPQ for the entire plate"),
                self.jobs[0]["settings"]["mapq"],
                0,
                255,
            )
            if ok:
                jobs = deepcopy(self.jobs)
                for j in jobs:
                    j["settings"]["mapq"] = val
                self.update_jobs(jobs)

    def bulk_style(self):
        if not self.valid_panel:
            return self.message(ui("Refresh the panel in Explore."))
        jobs = deepcopy(self.jobs)
        for j in jobs:
            j["settings"].update({k: self.active_job["settings"][k] for k in projects.STYLE})
        self.update_jobs(jobs)

    def compose(self):
        if not self.jobs:
            return self.message(ui("Add at least one panel."))
        try:
            opts = self.options()
            self.snapshot = projects.source_snapshot(self.jobs)
            self.board_dirty()
            self.request("compose", self.composed, jobs=self.jobs, out=self.temp_output(), options=opts)
        except (ValueError, OSError) as exc:
            self.message(str(exc))

    def composed(self, result):
        if self.snapshot != projects.source_snapshot(self.jobs):
            return self.message(ui("A source changed. Compose the plate again."))
        report_path = Path(self.pending_temp.name) / "bundle" / "plate.json"
        digest = projects.file_digest(report_path)
        if json.loads(projects.load_json(report_path)) != result["report"]:
            return self.message(ui("The report no longer matches the rendering. Compose the plate again."))
        self.plate_digest = digest
        if self.plate_temp:
            self.plate_temp.cleanup()
        self.plate_temp, self.pending_temp = self.pending_temp, None
        self.plate_current = Path(self.plate_temp.name) / "bundle"
        self.plate_preview.set_image(self.plate_current / "plate.png")
        self.board_status.setText(
            ui(
                "{} panels    ·    {} mm    ·    Vector PDF and SVG",
                len(self.jobs),
                self.opts["width_mm"].text(),
            )
        )
        self.board_hint.setText(
            "  ".join(result["report"].get("warnings", []))[:360]
            or ui("Plate ready. Check the proof in Export.")
        )

    def save_project(self):
        if not self.jobs:
            return self.message(ui("Add a panel before saving the project."))
        parent = self.pick_parent(ui("Create a private revision in…"))
        if parent:
            try:
                out = projects.project(
                    parent,
                    self.jobs,
                    self.options(),
                    self.plate_current,
                    workspace=self.extra_views,
                    snapshot=self.snapshot,
                    expected=self.plate_digest if self.plate_current else None,
                )
                self.saved(out)
            except (ValueError, OSError) as exc:
                self.message(str(exc))

    def board_label(self, warnings=()):
        self.board_title.setText(ui("Working copy") if warnings else ui("Manuscript plate"))
        self.board_title.setToolTip("\n".join(warnings))

    def confirm_working_copy(self, warnings):
        dlg = QDialog(self)
        dlg.setWindowTitle(ui("Check revision"))
        dlg.resize(640, 380)
        layout = box(dlg, True, 18, 12)
        layout.addWidget(label(ui("The revision contains discrepancies"), "headline"))
        layout.addWidget(
            label(
                ui(
                    "Check the flagged files. Opening a copy replaces your current plate, including unsaved edits. The original revision stays intact."
                ),
                wrap=True,
            )
        )
        details = QPlainTextEdit()
        details.setAccessibleName(ui("Revision discrepancies"))
        details.setReadOnly(True)
        details.setPlainText("\n".join(warnings))
        layout.addWidget(details, 1)
        cancel = button(ui("Cancel"), dlg.reject)
        open_copy = button(ui("Open a working copy"), dlg.accept)
        open_copy.setAutoDefault(False)
        cancel.setDefault(True)
        layout.addLayout(row(1, cancel, open_copy))
        cancel.setFocus()
        return dlg.exec_() == QDialog.Accepted

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui("Open revision"), str(projects.PRIVATE), ui("Project (project.json)")
        )
        if path:
            try:
                views = []
                jobs, opts, warnings = projects.read_project(path, workspace=views)
                if warnings and not self.confirm_working_copy(warnings):
                    return
                self.update_jobs(jobs, remember=False)
                self.plate_frames = opts.get("frames")
                self.extra_views = views
                self.board_label(warnings)
                self.history.clear()
                self.future.clear()
                for key, obj in self.opts.items():
                    if isinstance(obj, QCheckBox):
                        obj.setChecked(bool(opts[key]))
                    else:
                        obj.setText(str(opts[key]))
                self.switch(2)
                if warnings:
                    self.board_hint.setText(
                        ui(
                            "Working copy. Check the sources before composing. Saving creates a new revision."
                        )
                    )
                    self.message("\n".join(warnings))
                else:
                    self.reset_status()
                    self.board_hint.setText(
                        ui("Revision loaded. Check the sources, then compose to recalculate the plate.")
                    )
            except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
                self.message(ui("Could not load revision. {}", exc))

    def delivery(self):
        page = pane("stage")
        body = box(page, gap=0)
        rail, p = side_layout()
        body.addWidget(rail)
        p.addWidget(label(ui("Export source"), "section"))
        self.kind = QComboBox()
        self.kind.addItems([ui("Panel from Explore"), ui("Composed plate")])
        self.kind.currentIndexChanged.connect(self.delivery_preview)
        p.addWidget(self.kind)
        p.addWidget(label(ui("Article files"), "section"))
        self.formats = {}
        for ext, text in (
            ("pdf", ui("Vector PDF")),
            ("svg", ui("Editable SVG")),
            ("png", ui("High-resolution PNG")),
        ):
            self.formats[ext] = QCheckBox(text)
            self.formats[ext].setChecked(True)
            p.addWidget(self.formats[ext])
        p.addWidget(
            label(
                ui("Check titles, coordinates, exon names and legends before sharing."),
                "hint",
                True,
            )
        )
        self.article_btn = button(ui("Prepare article files"), lambda: self.export(True), "accent")
        p.addWidget(self.article_btn)
        p.addWidget(rule())
        p.addWidget(label(ui("Private folder"), "section"))
        self.private_btn = button(ui("Archive analysis and figures"), lambda: self.export(False))
        p.addWidget(self.private_btn)
        p.addWidget(button(ui("Save plate project"), self.save_project))
        p.addWidget(rule())
        p.addWidget(label(ui("Batch from TSV"), "section"))
        p.addLayout(
            row(
                button(ui("Validate"), lambda: self.batch("check")),
                button(ui("Render"), lambda: self.batch("run")),
                button(ui("Resume"), lambda: self.batch("resume")),
            )
        )
        p.addStretch()
        right = box(None, True, 24, 10)
        right.addWidget(label(ui("Pre-export check"), "headline"))
        self.proof = Preview()
        right.addWidget(self.proof, 1)
        self.preflight = QTextBrowser()
        self.preflight.setMaximumHeight(163)
        self.preflight.setOpenExternalLinks(False)
        right.addWidget(self.preflight)
        right.addLayout(
            row(
                button(ui("Read methods"), self.show_methods),
                button(ui("Fidelity report"), self.show_fidelity),
                1,
                button(ui("Check installation"), self.diagnose),
            )
        )
        body.addLayout(right, 1)
        return page

    def delivery_preview(self):
        from .analysis import flag_label

        is_plate = bool(self.kind.currentIndex())
        src = self.plate_current if is_plate else (self.current if self.valid_panel else None)
        self.article_btn.setEnabled(bool(src))
        self.private_btn.setEnabled(bool(src))
        if not src:
            self.proof.set_image()
            self.proof.setText(ui("Render this proof before exporting."))
            self.preflight.setPlainText(ui("No current result."))
            return
        self.proof.set_image(src / ("plate.png" if is_plate else "figure.png"))
        reports = json.loads(projects.load_json(src / "panels.json")) if is_plate else [self.stats]
        exports = (
            json.loads(projects.load_json(src / "plate.json"))
            if is_plate
            else self.stats.get("preflight", {})
        ).get("exports", {})
        summaries = []
        if exports:
            summaries.append(
                ui("Verified files    ·    ")
                + "    ·    ".join(k.upper() for k in exports)
                + ui("    ·    Dimensions and content verified")
            )
        for i, rep in enumerate(reports):
            info = rep.get("preflight", {})
            summary = ui(
                "{}    {}     ·    Peak depth {}×",
                chr(i + 65),
                rep.get("zoom") or rep["region"],
                info.get("max_depth", rep["max_depth"]),
            )
            if info.get("fidelity", {}).get("status") == "verified":
                summary += ui(
                    "    ·    SVG verified    ·    {} from sampling",
                    flag_label(rep["analysis"]["sampling"]),
                )
            if info.get("target_mm") is not None:
                summary += ui("    ·    Target {:.3f} mm, {:.2f} px", info["target_mm"], info["target_px"])
            messages = rep.get("warnings", []) + info.get("warnings", [])
            summaries.extend([summary, *dict.fromkeys(warning(msg) for msg in messages)])
        self.preflight.setPlainText("\n".join(summaries))

    def show_fidelity(self):
        from .analysis import fidelity_text

        is_plate = bool(self.kind.currentIndex())
        src = self.plate_current if is_plate else (self.current if self.valid_panel else None)
        if not src:
            return self.message(ui("Render the proof again."))
        reports = json.loads(projects.load_json(src / "panels.json")) if is_plate else [self.stats]
        self.show_text(ui("Fidelity report"), fidelity_text(reports))

    def show_methods(self):
        src = (
            self.plate_current if self.kind.currentIndex() else (self.current if self.valid_panel else None)
        )
        if src and (src / "methods.txt").is_file():
            self.show_text(ui("Methods"), projects.load_json(src / "methods.txt"))

    def batch(self, mode):
        path, _ = QFileDialog.getOpenFileName(
            self, ui("Panel table"), str(ROOT / "examples"), ui("Table (*.tsv)")
        )
        if not path:
            return
        out = None
        if mode != "check":
            parent = self.pick_parent(
                ui("Choose the existing batch") if mode == "resume" else ui("Create a private batch in…")
            )
            if not parent:
                return
            out = str(
                parent
                if mode == "resume"
                else parent / datetime.datetime.now().strftime(ui("Batch_%Y%m%d_%H%M%S_%f"))
            )

        # A failed or cancelled run must not offer a shortcut to an older export.
        self.open_btn.hide()
        self.exported = None
        self.progress.setToolTip("")

        def done(reply):
            report = reply["report"]
            errors, panels = report["errors"], report["panels"]
            lines = []
            if mode == "check":
                status = ui(
                    "Batch validation    ·    {} rows    ·    Errors {}", report["count"], len(errors)
                )
                self.message(status)
            elif errors or len(panels) != report["count"] or not Path(out).is_dir():
                status = ui("Incomplete batch    ·    {} / {} active panels", len(panels), report["count"])
                self.message(status)
            else:
                status = ui("Batch complete    ·    {} active panels", len(panels))
                self.saved(Path(out))
            lines.append(status)
            if errors:
                lines.extend(["", ui("Errors")])
                lines.extend(ui("Row {}    {}", item["line"], item["error"]) for item in errors)
            if out:
                lines.extend(
                    ["", ui("New    {}    ·    Reused    {}", report["rendered"], report["reused"])]
                )
                if panels:
                    lines.extend(["", ui("Active folders for this run"), out, ""])
                    lines.extend(f"{panel['id']}    {panel['folder']}" for panel in panels)
                    lines.extend(["", ui("Other folders are outside this selection.")])
                else:
                    lines.append(ui("No active folders for this run."))
            self.show_text(ui("Batch summary"), "\n".join(lines))

        self.request(
            "batch", done, manifest=path, out=out, validate_only=mode == "check", resume=mode == "resume"
        )
