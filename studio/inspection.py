"""Linked, transient views of eligible and sampled CIGAR geometry."""

from PyQt5.QtCore import QLineF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFormLayout,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from readplate.inspection import JOINED, layers
from readplate.settings import region_parts
from studio import projects
from studio.analysis import event_row, fidelity_text, target_edges, target_place
from studio.language import ui
from studio.widgets import box, button, label, pane, row, rule

OPERATIONS = {"deletion": "D", "insertion": "I"}
GROUP = {1: "HP1", 2: "HP2", 0: ui("Unphased")}
CLASS = {
    "exact": ui("Exact match"),
    "near": ui("Near match"),
    "other": ui("Other boundaries"),
    "continuous": ui("Continuous"),
    "skip": ui("Reference skip (N)"),
    "split": ui("Split read"),
    "partial": ui("Partial"),
    "complex": ui("Complex"),
    "unanchored": ui("Insufficient flank"),
    "outside": ui("Outside target"),
}


def matching_rows(rows, event):
    """Use original boundaries even when the displayed zoom crops the event."""
    if event.get("ps") is not None:
        rows = [r for r in rows if r.get("ps") == event["ps"]]
    if event["kind"] == "target":
        return [r for r in rows if r.get("target_class") == "exact"]
    boundary = event["start"] - 1 if "start" in event else event["after"]
    signature = [event["kind"], boundary, event["length"], event.get("side")]
    if event["kind"] in JOINED:
        first = event["start"] if event["kind"] == "BND" else boundary
        signature = [event["kind"], first, event["end"], event["side"]]
    if event.get("window"):
        signature.append(event["window"])
    return [r for r in rows if signature in r["audit_events"]]


class PileView(QWidget):
    """The same genomic x axis in each view, with independent row heights."""

    def __init__(self, inspector, sampled):
        super().__init__()
        self.inspector = inspector
        self.sampled = sampled
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.setMinimumSize(240, 156)
        self.setAccessibleName(ui("Figure rows") if sampled else ui("All alignments"))
        self.set_rows([])

    def set_rows(self, rows):
        self.rows = rows
        self.lookup = {r["index"]: i for i, r in enumerate(rows)}
        self.cache = None
        self.update()

    def resizeEvent(self, event):
        self.cache = None
        super().resizeEvent(event)

    @property
    def area(self):
        return QRectF(12, 39, self.width() - 24, self.height() - 72)

    def x(self, boundary):
        a = self.area
        return a.left() + a.width() * (boundary - self.inspector.left) / self.inspector.span

    def background(self):
        d = self.inspector
        a = self.area
        scale = self.devicePixelRatioF()
        pix = QPixmap(self.size() * scale)
        pix.setDevicePixelRatio(scale)
        pix.fill(Qt.white)
        p = QPainter(pix)
        p.setPen(QColor("#cfdce6"))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.setPen(QColor("#17354f"))
        font = self.font()
        font.setBold(True)
        p.setFont(font)
        title = (
            "Figure"
            if self.sampled
            else (ui("Omitted reads") if d.modes.checkedId() == 3 else ui("All eligible reads"))
        )
        p.drawText(12, 24, title)
        p.drawText(self.rect().adjusted(0, 6, -12, 0), Qt.AlignRight | Qt.AlignTop, f"{len(self.rows):,}")
        font.setBold(False)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor("#506777"))
        n = min(d.span, max(2, int(a.width() / 128)))
        for i in range(n):
            pos = d.left + 1 + round(i * (d.span - 1) / max(1, n - 1))
            x = self.x(pos - 0.5)
            t = f"{pos:,}".replace(",", " ")
            w = p.fontMetrics().horizontalAdvance(t)
            p.drawText(int(max(a.left(), min(x - w / 2, a.right() - w))), self.height() - 10, t)
            p.drawLine(QLineF(x, a.bottom(), x, a.bottom() + 5))
        if not self.rows:
            p.drawText(a, Qt.AlignCenter, ui("No rows in this view"))
        p.setClipRect(a)
        p.setRenderHint(QPainter.Antialiasing)
        pitch = a.height() / max(1, len(self.rows))
        thickness = pitch * d.fill
        for i, r in enumerate(self.rows):
            for layer in layers(r):
                lanes = layer.get("lanes", 1)
                height = thickness / lanes
                mid = a.top() + pitch * (i + 0.5) - thickness / 2 + height * (layer.get("lane", 0) + 0.5)
                color = d.colors[r["hp"]]
                self.draw_layer(
                    p, layer, mid, height, color.lighter(145) if layer.get("inverted") else color
                )
            mid = a.top() + pitch * (i + 0.5)
            if i and any(self.rows[i - 1][k] != r[k] for k in ("ps", "hp")):
                p.setPen(QPen(QColor("#304759"), 0.8))
                p.drawLine(QLineF(a.left(), mid - pitch / 2, a.right(), mid - pitch / 2))
        if d.target:
            p.setPen(QPen(QColor("#1a355a"), 1, Qt.DashLine))
            for b in target_edges(d.target):
                if d.left <= b <= d.right:
                    p.drawLine(QLineF(self.x(b), a.top(), self.x(b), a.bottom()))
        p.end()
        return pix

    def draw_layer(self, p, r, mid, height, color):
        """One aligned part of a row. Use the original intervals and never fill gaps for D or N."""
        d = self.inspector
        for start, end in r["blocks"]:
            start, end = max(d.left, start), min(d.right, end)
            if start < end:
                x = self.x(start)
                p.fillRect(QRectF(x, mid - height / 2, self.x(end) - x, height), color)
        for k, pen, style in (
            ("skips", "#5a6671", Qt.SolidLine),
            ("splits", "#66727f", Qt.DashLine),
            ("clips", "#bd193b", Qt.DotLine),
        ):
            if r[k]:
                p.setPen(QPen(QColor(pen), min(1.5, height), style))
                for start, end in r[k]:
                    start, end = max(start, d.left), min(end, d.right)
                    if start < end:
                        p.drawLine(QLineF(self.x(start), mid, self.x(end), mid))
        marks = [(after, -0.65, 1.3, "#74248f") for after, _ in r["ins"]]
        marks += [(pos, -1.6 if side == "L" else 0, 1.6, "#16202b") for pos, side in r.get("joins", ())]
        for pos, shift, width, ink in marks:
            if d.left <= pos <= d.right:
                p.fillRect(QRectF(self.x(pos) + shift, mid - height / 2, width, height), QColor(ink))

    def paintEvent(self, event):
        if self.cache is None or self.cache.devicePixelRatioF() != self.devicePixelRatioF():
            self.cache = self.background()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.cache)
        a = self.area
        d = self.inspector
        if d.matches:
            p.setPen(QColor("#ad4b04"))
            for hit in d.matches:
                i = self.lookup.get(hit["index"])
                if i is not None:
                    mid = a.top() + (i + 0.5) * a.height() / len(self.rows)
                    p.drawLine(4, int(mid), 8, int(mid))
        if d.current:
            i = self.lookup.get(d.current["index"])
            if i is not None:
                pitch = a.height() / len(self.rows)
                mid = a.top() + (i + 0.5) * pitch
                p.fillRect(
                    QRectF(a.left(), mid - max(pitch, 5) / 2, a.width(), max(5, pitch)),
                    QColor(255, 210, 49, 116),
                )
                p.fillRect(QRectF(3, mid - 3, 7, 6), QColor("#a95405"))
            if d.base is not None:
                x = self.x(d.base - 0.5)
                p.setPen(QPen(QColor("#323644"), 1, Qt.DotLine))
                p.drawLine(QLineF(x, a.top(), x, a.bottom()))
        p.end()

    def point(self, event):
        a = self.area
        if not self.rows or not a.contains(event.localPos()):
            return
        i = min(len(self.rows) - 1, int((event.y() - a.top()) / a.height() * len(self.rows)))
        d = self.inspector
        pos = min(d.right, d.left + 1 + int((event.x() - a.left()) / a.width() * d.span))
        d.select(self.rows[i], pos)

    def mouseMoveEvent(self, event):
        if not self.inspector.pinned:
            self.point(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.rows and self.area.contains(event.localPos()):
            self.inspector.pinned = not self.inspector.pinned
            self.point(event)


class InspectionDialog(QDialog):
    def __init__(self, owner, rows, report):
        super().__init__(owner, Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMaximizeButtonHint)
        self.owner = owner
        self.setWindowTitle(ui("ReadPlate · Inspect alignments"))
        self.setObjectName("shell")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(min(1260, owner.width()), min(820, owner.height()))
        self.rows = rows
        self.matches = []
        self.current = self.base = None
        self.pinned = False
        self.region = report.get("zoom") or report["region"]
        _, start, self.right = region_parts(self.region)
        self.left = start - 1
        self.span = self.right - self.left
        self.target = report["analysis"].get("target")
        self.audit = report["analysis"]["sampling"]
        s = owner.active_job["settings"]
        self.fill = s["row_fill"]
        self.colors = {i: QColor(s[k]) for i, k in ((1, "hp1"), (2, "hp2"), (0, "grey"))}
        layout = box(self, True, 18, 9)
        self.group = QComboBox()
        self.group.addItem(ui("All groups"), None)
        present = {r["hp"] for r in rows}
        for h in GROUP:
            if h in present:
                self.group.addItem(GROUP[h], h)
        self.modes = QButtonGroup(self)
        top = row(label(ui("Inspect alignments"), "headline"), 1, self.group)
        for i, name in enumerate((ui("Compare"), ui("All"), "Figure", ui("Omitted"))):
            b = button(name, self.rebuild, "nav")
            b.setCheckable(True)
            self.modes.addButton(b, i)
            b.setChecked(i == 0)
            top.addWidget(b)
        layout.addLayout(top)
        loc = self.region
        if self.target:
            loc += ui("    ·    Target {}", target_place(self.target))
        if report.get("zoom"):
            loc += ui("    ·    Parent window sample")
        self.coord = label(loc, "count")
        self.coord.setToolTip(loc)
        self.coord.setMinimumWidth(140)
        self.coord.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        legend = row(self.coord)
        legend.setStretch(0, 1)
        self.flags = QComboBox()
        self.flags.addItem(ui("Locate alert  ·  ") + str(self.audit["flag_count"]), None)
        for flag in self.audit["flags"]:
            group, op, loc, before, after, change = event_row(flag)
            self.flags.addItem(f"{group}  {op}  {loc}   ·   {before} → {after}", flag)
            self.flags.setItemData(self.flags.count() - 1, change, Qt.ToolTipRole)
        self.flags.setMinimumWidth(364)
        self.flags.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.flags.setToolTip(
            ui(
                "Alerts include patterns supported by a single row in the parent window. Up to 25 alerts are shown in detail."
            )
        )
        self.flags.setEnabled(bool(self.audit["flags"]))
        self.flags.currentIndexChanged.connect(self.locate_flag)
        self.next_hit = button(ui("Next"), self.advance, "subtle")
        self.next_hit.hide()
        legend.addWidget(self.flags)
        legend.addWidget(self.next_hit)
        find = button(ui("Find…"), self.find_event)
        find.setShortcut("Ctrl+F")
        find.setToolTip(ui("Search for a CIGAR operation even without an alert    Ctrl+F"))
        legend.addWidget(find)
        for h in GROUP:
            if h in present:
                swatch = label()
                swatch.setFixedSize(14, 7)
                swatch.setStyleSheet("background:" + self.colors[h].name())
                legend.addWidget(swatch)
                legend.addWidget(label(GROUP[h], "hint"))
        layout.addLayout(legend)
        self.all_view = PileView(self, False)
        self.sample = PileView(self, True)
        charts = box(None, gap=12)
        for view in (self.all_view, self.sample):
            charts.addWidget(view, 1)
        layout.addLayout(charts, 1)
        self.line = QSpinBox()
        self.line.setMinimumWidth(86)
        self.line.setAccessibleName(ui("Row in active view"))
        self.line.setToolTip(ui("Step through every row, including those thinner than a pixel"))
        self.line.valueChanged.connect(self.jump)
        self.meta = label("", "section", True)
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pin = button(ui("Pin"), self.toggle)
        self.pin.setShortcut("Space")
        inspect_line = row(label(ui("Row"), "hint"), self.line, self.meta, self.pin)
        inspect_line.setStretch(2, 1)
        layout.addLayout(inspect_line)
        self.cigar = QLineEdit()
        self.cigar.setReadOnly(True)
        self.cigar.setAccessibleName(ui("Full alignment CIGAR"))
        self.cigar.setObjectName("cigar")
        layout.addLayout(row(label("CIGAR", "hint"), self.cigar))
        self.help = label(
            ui(
                "Hover over a row or click to pin it. D leaves a gap, N a gray dash, I a purple line and S red dots. Dark ends continue in another segment of the read. This view omits substitutions."
            ),
            "hint",
            True,
        )
        layout.addWidget(self.help)
        bottom = box(None, gap=12)
        card = pane("form")
        a = box(card, True, 13, 5)
        self.group_title = label(ui("Sampling effect"), "section")
        a.addWidget(self.group_title)
        self.effects = label("", "", True)
        a.addWidget(self.effects)
        self.sampling_hint = label("", "hint", True)
        a.addWidget(self.sampling_hint)
        a.addStretch()
        bottom.addWidget(card, 11)
        card = pane("form")
        b = box(card, True, 13, 6)
        b.addLayout(
            row(label(ui("Figure fidelity"), "section"), 1, button(ui("Details"), self.details, "subtle"))
        )
        proof = owner.stats.get("preflight", {}).get("fidelity", {})
        verified = proof.get("status") == "verified"
        result = (
            ui(
                "SVG verified    ·    {} blocks    ·    {} depth positions",
                proof["blocks"],
                proof["depth_positions"],
            )
            if verified
            else ui("SVG unchecked. Render the panel again.")
        )
        b.addWidget(label(result, "status" if verified else "alert", True))
        count = self.audit["flag_count"]
        notice = ui(
            "{} / {} rows shown    ·    {} sampling alert{}",
            sum(report["shown"].values()),
            len(rows),
            count,
            "s" if count != 1 else "",
        )
        if self.audit["incomplete"]:
            notice += ui("    ·    Partial check")
        b.addWidget(label(notice, "alert" if count or self.audit["incomplete"] else "count", True))
        b.addWidget(rule())
        caution = (
            ui("HP labels are local to each phase set. ") if owner.stats.get("multiple_ps") else ""
        ) + ui("One alert can reflect a single row. This check cannot validate phase or genotype.")
        b.addWidget(label(caution, "hint", True))
        b.addStretch()
        bottom.addWidget(card, 10)
        layout.addLayout(bottom)
        self.group.currentIndexChanged.connect(self.rebuild)
        self.rebuild()

    def details(self):
        self.owner.show_text(ui("Figure fidelity"), fidelity_text([self.owner.stats]))

    def find_event(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(ui("Find a CIGAR operation"))
        dlg.setMinimumWidth(420)
        panel = box(dlg, True, 18, 12)
        panel.addWidget(label(ui("Exact search in the parent window"), "section"))
        settings = self.owner.active_job["settings"]
        panel.addWidget(
            label(
                ui(
                    "Search all groups, including omitted reads. Insertions must be at least {} bp. No sequence comparison.",
                    settings["min_ins"],
                ),
                "hint",
                True,
            )
        )
        fields = QFormLayout()
        op = QComboBox()
        for symbol, name in (("D", ui("Deletion")), ("I", ui("Insertion")), ("N", ui("Reference skip"))):
            op.addItem(symbol + "    " + name, symbol)
        pos = QSpinBox()
        pos.setRange(1, 2147483647)
        # Offer the marked deletion or insertion. Other events are not CIGAR operations.
        target = self.target if self.target and self.target.get("kind", "deletion") in OPERATIONS else None
        pos.setValue(target["start"] if target else self.base or self.left + 1)
        size = QSpinBox()
        size.setRange(1, 268435455)
        size.setValue((target.get("length") or target["end"] - target["start"] + 1) if target else 1)
        name = label(ui("First base (1-based)"))
        fields.addRow(ui("Operation"), op)
        fields.addRow(name, pos)
        fields.addRow(ui("Length (bp)"), size)
        panel.addLayout(fields)
        status = label("", "alert", True)
        panel.addWidget(status)

        def mode():
            insertion = op.currentData() == "I"
            name.setText(ui("After base (1-based)") if insertion else ui("First base (1-based)"))
            pos.setMinimum(0 if insertion else 1)
            status.clear()

        def submit():
            if op.currentData() == "I" and size.value() < settings["min_ins"]:
                status.setText(
                    ui(
                        "Length below the panel threshold. Lower the insertion threshold and render the figure again."
                    )
                )
                return
            if self.search(op.currentData(), pos.value(), size.value()):
                dlg.accept()
            else:
                status.setText(ui("No exact match in the parent window."))

        op.currentIndexChanged.connect(mode)
        if target:
            op.setCurrentIndex(op.findData(OPERATIONS[target.get("kind", "deletion")]))
        find = button(ui("Find reads"), submit, "accent")
        find.setDefault(True)
        panel.addLayout(row(1, button(ui("Cancel"), dlg.reject), find))
        dlg.exec_()

    def search(self, kind, pos, length):
        key = "after" if kind == "I" else "start"
        signature = {"kind": kind, key: pos, "length": length, "hp": None}
        hits = matching_rows(self.rows, signature)
        if not hits:
            return False
        location = ui("after {}", pos) if kind == "I" else str(pos)
        summary = ui(
            "{}  {}  ·  {} bp  ·  {} → {} rows",
            kind,
            location,
            length,
            len(hits),
            sum((r["shown"] for r in hits)),
        )
        self.flags.setCurrentIndex(0)
        if self.flags.count() > len(self.audit["flags"]) + 1:
            self.flags.removeItem(self.flags.count() - 1)
        self.flags.addItem(summary, signature)
        self.flags.setEnabled(True)
        self.flags.setCurrentIndex(self.flags.count() - 1)
        return True

    def locate_flag(self):
        f = self.flags.currentData()
        self.matches = []
        self.next_hit.hide()
        if f:
            self.group.blockSignals(True)
            self.group.setCurrentIndex(0 if f["hp"] is None else self.group.findData(f["hp"]))
            self.group.blockSignals(False)
            self.modes.button(0).setChecked(True)
            self.rebuild(reset_flag=False)

            self.matches = matching_rows(self.all_view.rows, f)
            self.hit = -1
            if self.matches:
                self.next_hit.show()
                self.advance()
        self.all_view.update()
        self.sample.update()

    def advance(self):
        if self.matches:
            self.hit = (self.hit + 1) % len(self.matches)
            self.pinned = True
            f = self.flags.currentData()
            pos = f["start"] if "start" in f else max(1, f["after"])
            self.next_hit.setText(f"{self.hit + 1} / {len(self.matches)}  →")
            self.next_hit.setToolTip(ui("Next read with this signature"))
            self.select(self.matches[self.hit], pos if self.left < pos <= self.right else None)

    def rebuild(self, *args, reset_flag=True):
        if reset_flag:
            self.flags.setCurrentIndex(0)
        mode = self.modes.checkedId()
        hp = self.group.currentData()
        eligible = [r for r in self.rows if hp is None or r["hp"] == hp]
        shown = sorted((r for r in eligible if r["shown"]), key=lambda r: r["display_index"])
        self.all_view.setVisible(mode != 2)
        self.sample.setVisible(mode in (0, 2))
        self.all_view.set_rows([r for r in eligible if not r["shown"]] if mode == 3 else eligible)
        self.sample.set_rows(shown)
        self.active = self.sample if mode == 2 else self.all_view
        self.line.blockSignals(True)
        self.line.setRange(int(bool(self.active.rows)), len(self.active.rows))
        self.line.blockSignals(False)
        self.line.setEnabled(bool(self.active.rows))
        self.pin.setEnabled(bool(self.active.rows))
        if self.current and self.current["index"] in self.active.lookup:
            self.select(self.current, self.base)
        else:
            self.pinned = False
            self.select(self.active.rows[0] if self.active.rows else None)

    def toggle(self):
        self.pinned = not self.pinned
        self.select(self.current, self.base)

    def jump(self, n):
        if n and self.active.rows:
            self.pinned = True
            self.select(self.active.rows[n - 1], self.base)

    def select(self, r, base=None):
        self.current, self.base = r, base
        self.pin.setText(ui("Unpin") if self.pinned else ui("Pin"))
        if not r:
            self.meta.setText(ui("No rows displayed for this group."))
            self.cigar.clear()
        else:
            self.line.blockSignals(True)
            self.line.setValue(self.active.lookup[r["index"]] + 1)
            self.line.blockSignals(False)
            tag = r["ps_tag"] if r.get("ps_tag") is not None else r.get("ps") or "—"
            mq = r["mapq"] if r["mapq"] != 255 else ui("n/a")
            strand = "−" if r["reverse"] else "+"
            display = f"Figure {r['display_index']}" if r["shown"] else ui("Omitted")
            fields = [
                display,
                GROUP[r["hp"]],
                f"PS {tag}",
                f"MAPQ {mq}",
                f"{r['start']}–{r['end']} ({strand})",
            ]
            if r.get("target_class"):
                fields.append(CLASS.get(r["target_class"], r["target_class"]))
            if base is not None:
                fields.append(f"Position {base}")
            self.meta.setText("   ·   ".join(fields))
            if self.cigar.text() != r["cigar"]:
                self.cigar.setMaxLength(max(len(r["cigar"]), 32767))
                self.cigar.setText(r["cigar"])
                self.cigar.setCursorPosition(0)
        self.show_effect()
        self.all_view.update()
        self.sample.update()

    def show_effect(self):
        hp = self.current["hp"] if self.current else self.group.currentData()
        if hp is None:
            self.effects.setText(ui("No alignments in this view."))
            self.sampling_hint.clear()
            self.group_title.setText(ui("Sampling effect"))
            return
        self.group_title.setText(ui("Sampling effect · ") + GROUP[hp])
        if not self.target:
            count = self.audit["flag_count_by_hp"][str(hp)]
            self.effects.setText(ui("Sampling alerts for this group    {}", count))
            self.sampling_hint.setText(ui("Alerts compare CIGAR signatures before and after sampling."))
            return
        h = str(hp)
        a, b = (self.target[k][h] for k in ("by_hp", "shown_by_hp"))
        self.effects.setText(
            ui(
                "Exact match / at the target    {} / {}    →    {} / {}",
                a["exact"],
                a["eligible"],
                b["exact"],
                b["eligible"],
            )
        )
        self.sampling_hint.setText(
            ui("Counts before sampling and in the figure. Sampling leaves parent window depth unchanged.")
        )

    def done(self, result):
        self.owner.inspector = None
        super().done(result)


def inspect_panel(w):
    if not w.valid_panel or w.process:
        return

    def fresh():
        try:
            changed = projects.source_snapshot([w.active_job]) != w.panel_snapshot
        except (OSError, ValueError):
            changed = True
        if changed:
            w.dirty()
            w.message(ui("A source changed. Render the panel again."))
            return False
        return True

    def done(reply):
        if not fresh():
            return
        report = reply["report"]
        if any(report.get(k) != w.stats.get(k) for k in ("region", "zoom", "available", "shown")) or report[
            "analysis"
        ].get("target") != w.stats["analysis"].get("target"):
            w.dirty()
            return w.message(ui("Data changed. Render the panel again."))
        rows = reply["rows"]
        if not rows:
            return w.message(ui("No eligible alignments in this window."))
        # Keep raw PS and inspection-only signatures out of the main view.
        w.preview.rows = sorted(
            (
                {k: v for k, v in r.items() if k not in ("ps_tag", "audit_events")}
                for r in rows
                if r["shown"]
            ),
            key=lambda r: r["display_index"],
        )
        w.inspector = InspectionDialog(w, rows, report)
        w.inspector.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        w.inspector.open()

    if fresh():
        w.request("inspect_rows", done, job=w.active_job, inspection_token=w.inspection_token)
