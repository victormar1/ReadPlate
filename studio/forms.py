"""Panel controls. Keep the same settings model for command line and desktop."""

from dataclasses import fields

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QLineEdit,
    QScrollArea,
    QWidget,
)

from readplate.events import KINDS
from readplate.settings import Settings
from studio import projects
from studio.language import ui

from .widgets import box, button, label, pane, row, rule

EVENTS = {
    "deletion": (ui("Deletion"), ui("Start-end, inclusive")),
    "inversion": (ui("Inversion"), ui("Start-end, inclusive")),
    "duplication": (ui("Tandem duplication"), ui("Start-end, inclusive")),
    "insertion": (ui("Insertion"), ui("Position:length, e.g. 1200:350")),
    "translocation": (ui("Translocation"), ui("Position,position in the two windows")),
}


class EventPicker(QWidget):
    """One event per panel. Every picker edits the same hidden settings fields."""

    def __init__(self, inputs):
        super().__init__()
        self.inputs = inputs
        self.kind, self.value = QComboBox(), QLineEdit()
        self.kind.setAccessibleName(ui("Marked event"))
        self.value.setObjectName("coordinate")
        self.value.setClearButtonEnabled(True)
        for key in KINDS:
            self.kind.addItem(EVENTS[key][0], key)
        layout = box(self, True, gap=6)
        layout.addWidget(self.kind)
        layout.addWidget(self.value)
        self.kind.currentIndexChanged.connect(self.changed)
        self.value.textChanged.connect(self.changed)
        for key in KINDS:
            inputs[key].textChanged.connect(self.refresh)
        self.refresh()

    def changed(self):
        """The previous kind gives up its value before the new one takes it."""
        kind, text = self.kind.currentData(), self.value.text()
        self.value.setPlaceholderText(EVENTS[kind][1])
        for key in sorted(KINDS, key=lambda key: key == kind):
            self.inputs[key].setText(text if key == kind else "")

    def refresh(self):
        given = [key for key in KINDS if self.inputs[key].text()]
        kind = given[0] if given else self.kind.currentData()
        for widget in (self.kind, self.value):
            widget.blockSignals(True)
        self.kind.setCurrentIndex(self.kind.findData(kind))
        if self.value.text() != self.inputs[kind].text():
            self.value.setText(self.inputs[kind].text())
        self.value.setPlaceholderText(EVENTS[kind][1])
        for widget in (self.kind, self.value):
            widget.blockSignals(False)


class Forms:
    def page(self, title):
        page, scroll = pane("form"), QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, title)
        layout = box(page, True, padding=15, gap=6)
        return layout

    def entry(self, key, placeholder="", width=None):
        obj = QLineEdit()
        obj.setPlaceholderText(placeholder)
        obj.setClearButtonEnabled(width is None)
        if width:
            obj.setObjectName("numeric")
            obj.setFixedWidth(width)
            obj.setAlignment(Qt.AlignRight)
        elif key in ("region", "partner", "clip_after", "probes"):
            obj.setObjectName("coordinate")
        obj.textChanged.connect(self.dirty)
        self.inputs[key] = obj
        return obj

    def flag(self, layout, key, title):
        obj = QCheckBox(title)
        self.inputs[key] = obj
        obj.toggled.connect(self.dirty)
        layout.addWidget(obj)
        return obj

    def file_entry(self, layout, key, title, mask):
        path = self.entry(key, ui("Choose a file…") if key == "bam" else ui("Optional"))
        path.textChanged.connect(lambda: path.setToolTip(path.text()))
        if key == "bam":
            path.textEdited.connect(self.detach_demo)

        def select():
            name, _ = QFileDialog.getOpenFileName(self, title, "", mask + ui(";;All files (*)"))
            if name:
                if key == "bam":
                    self.detach_demo()
                path.setText(name)
                path.setCursorPosition(len(name))

        pick = button("…", select, "browse")
        pick.setAccessibleName(ui("Choose ") + title)
        pick.setToolTip(ui("Browse"))
        pick.setFixedWidth(34)
        caption = label(title, "section")
        caption.setBuddy(path)
        layout.addWidget(caption)
        layout.addLayout(row(path, pick))

    def sources(self):
        p = self.page("Sources")
        self.file_entry(p, "bam", ui("BAM or CRAM alignments"), "BAM / CRAM (*.bam *.cram)")
        self.inputs["bam"].textChanged.connect(self.reference_state)
        region = self.entry("region", ui("contig:start-end"))
        caption = label(ui("Genomic region"), "section")
        caption.setBuddy(region)
        p.addWidget(caption)
        p.addWidget(region)
        p.addWidget(label(ui("1-based inclusive, e.g. syn1:1001-1360"), "hint"))
        partner = self.entry("partner", ui("Optional second window, contig:start-end"))
        partner.setToolTip(
            ui("Draw a distant breakpoint beside the region, with the same reads in the same rows.")
        )
        caption = label(ui("Linked window"), "section")
        caption.setBuddy(partner)
        p.addWidget(caption)
        p.addWidget(partner)
        p.addLayout(
            row(
                button("Contigs", self.inspect_bam, "subtle"),
                1,
                button(ui("Gene or variant"), self.choose_locus, "subtle"),
            )
        )
        p.addSpacing(3)
        p.addWidget(rule())
        p.addSpacing(3)
        self.file_entry(p, "fasta", ui("Reference FASTA"), "FASTA (*.fa *.fna *.fasta *.fa.gz *.fasta.gz)")
        self.file_entry(
            p, "genes", ui("Gene annotation (GTF or GFF3)"), "GTF / GFF3 (*.gtf *.gff *.gff3 *.gz *.bgz)"
        )
        p.addWidget(self.entry("transcripts", ui("Genes or transcripts to draw, all by default")))
        self.file_entry(p, "bed", ui("Exons or intervals (BED)"), "BED (*.bed *.bed.gz)")
        self.file_entry(p, "vcf", ui("VCF variants"), "VCF (*.vcf *.vcf.gz *.vcf.bgz)")
        self.flag(p, "annotate_vcf", ui("Mark VCF sites on the figure"))
        self.phase = QComboBox()
        caption = label(ui("Haplotype assignment"), "section")
        caption.setBuddy(self.phase)
        p.addWidget(caption)
        self.phase.addItems(
            [ui("Existing HP tags, otherwise gray"), ui("WhatsHap with phased VCF + FASTA")]
        )
        self.phase.currentIndexChanged.connect(self.toggle_phase)
        self.phase.currentIndexChanged.connect(self.dirty)
        p.addWidget(self.phase)
        self.phase_hint = label("", "hint", True)
        p.addWidget(self.phase_hint)
        self.sample = self.entry("sample", ui("Sample for a multisample VCF"))
        p.addWidget(self.sample)
        self.ignore = self.flag(p, "ignore_rg", ui("Ignore read groups (RG)"))
        self.ignore.setToolTip(ui("Only if the alignments and VCF are known to describe the same sample."))
        p.addStretch()

    def reference_state(self):
        """Say that the reference is required as soon as a CRAM is chosen."""
        cram = projects.is_cram(self.inputs["bam"].text())
        self.inputs["fasta"].setPlaceholderText(ui("Required for CRAM") if cram else ui("Optional"))

    def toggle_phase(self):
        wh = self.phase.currentIndex() == 1
        self.sample.setVisible(wh)
        self.ignore.setVisible(wh)
        if not wh:
            self.ignore.setChecked(False)
        self.phase_hint.setText(
            ui("Original tags are replaced on a temporary copy. Use one sample and one phase set.")
            if wh
            else ui("A VCF alone does not assign reads.")
        )
        if self.tabs.currentIndex() == 0:
            self.tabs.currentWidget().widget().adjustSize()

    def number(self, p, title, key, hint=""):
        field = self.entry(key, hint, 94)
        caption = label(title)
        caption.setBuddy(field)
        p.addLayout(row(caption, 1, field))

    def filters(self):
        p = self.page(ui("Filters"))
        p.addWidget(label(ui("Eligible reads"), "section"))
        self.number(p, ui("Minimum MAPQ"), "mapq")
        self.number(p, ui("Maximum per haplotype"), "per_hp")
        self.number(p, ui("Maximum unphased"), "unphased", "Auto")
        show_all = self.flag(p, "all_reads", ui("Show all eligible reads"))
        for key in ("per_hp", "unphased"):
            show_all.toggled.connect(self.inputs[key].setDisabled)
        self.number(p, ui("Sampling seed"), "seed")
        p.addWidget(
            label(
                ui("Depth includes all eligible reads before sampling by group."),
                "hint",
                True,
            )
        )
        self.flag(p, "exclude_duplicates", ui("Exclude flagged duplicates"))
        self.flag(p, "exclude_qcfail", ui("Exclude reads failing quality control"))
        self.flag(p, "exclude_mapq255", ui("Exclude MAPQ 255 (unavailable)"))
        self.flag(p, "split_reads", ui("Join split reads (supplementary)"))
        p.addWidget(rule())
        self.flag(p, "mismatches", ui("Mismatches against FASTA"))
        self.number(p, ui("Min. A/C/G/T depth"), "min_depth")
        self.number(p, ui("Min. non-reference count"), "min_alt")
        self.number(p, ui("Non-reference fraction (0–1)"), "min_fraction")
        self.number(p, ui("Min. base quality"), "min_baseq")
        p.addWidget(rule())
        self.flag(p, "clips", ui("Dotted soft clips"))
        self.number(p, ui("Min. length (bp)"), "min_clip")
        self.flag(p, "insertions", ui("Purple insertions"))
        self.number(p, ui("Min. length (bp)"), "min_ins")
        p.addStretch()

    def figure(self):
        p = self.page("Figure")
        p.addWidget(label(ui("Panel title"), "section"))
        p.addWidget(self.entry("title", ui("Optional, no identifiers")))
        p.addWidget(label(ui("Optional guides"), "section"))
        p.addWidget(self.event_picker())
        p.addWidget(self.entry("clip_after", ui("Clip after base…")))
        self.number(p, ui("Axis interval (bp)"), "tick_step", "Auto")
        p.addWidget(rule())
        p.addWidget(label(ui("Print dimensions"), "section"))
        p.addLayout(
            row(
                *(
                    button(f"{width} mm", lambda _, v=width: self.inputs["width_mm"].setText(str(v)))
                    for width in (85, 90, 180)
                )
            )
        )
        self.number(p, ui("Width (mm)"), "width_mm")
        self.number(p, ui("Height (mm)"), "height_mm")
        self.number(p, ui("PNG resolution (dpi)"), "dpi")
        self.number(p, ui("Row fill (0.2–1)"), "row_fill")
        self.flag(p, "labels", ui("Label HP1, HP2 and Unph."))
        self.flag(p, "depth_scale", ui("Show peak depth"))
        self.flag(p, "depth_by_hp", ui("Depth by haplotype"))
        self.flag(p, "grayscale", ui("Grayscale"))
        self.number(p, ui("Maximum depth"), "depth_max", "Auto")
        self.number(p, ui("Font size (pt)"), "font_pt", "Auto")
        p.addWidget(rule())
        p.addWidget(label(ui("Read colors"), "section"))
        colors = box(None)
        self.colors = {}
        for key, text in [("hp1", "HP1"), ("hp2", "HP2"), ("grey", ui("Unphased"))]:
            obj = button(text, lambda _, k=key: self.pick(k))
            self.colors[key] = obj
            colors.addWidget(obj)
        p.addLayout(colors)
        p.addStretch()

    def event_picker(self):
        """A visible control for the event fields, which are created with the first one."""
        for key in KINDS:
            if key not in self.inputs:
                self.entry(key).setParent(self)
                self.inputs[key].hide()
        return EventPicker(self.inputs)

    def pick(self, key):
        value = QColorDialog.getColor(QColor(self.colors[key].property("hex")), self)
        if value.isValid():
            self.set_color(key, value.name().upper())
            self.dirty()

    def set_color(self, key, value):
        obj = self.colors[key]
        obj.setProperty("hex", value)
        obj.setStyleSheet(f"border-bottom:5px solid {value}")
        obj.setToolTip(value)

    def fill(self, settings):
        self.loading = True
        for key, value in settings.items():
            if key in self.colors:
                self.set_color(key, value)
            elif key == "phase":
                self.phase.setCurrentIndex(int(value == "whatshap"))
            elif key in self.inputs:
                obj = self.inputs[key]
                if isinstance(obj, QCheckBox):
                    obj.setChecked(value)
                else:
                    obj.setText("" if value is None else str(value))
        self.toggle_phase()
        self.loading = False

    def job(self):
        data = {}
        for field in fields(Settings):
            key = field.name
            if key in self.colors:
                value = self.colors[key].property("hex")
            elif key == "phase":
                value = "whatshap" if self.phase.currentIndex() else "hp"
            elif field.type == "bool":
                value = self.inputs[key].isChecked()
            else:
                obj = self.inputs[key]
                value = obj.text().strip()
                if not value and field.default is None:
                    value = None
                elif field.type != "str":
                    try:
                        value = (
                            float(value.replace(",", ".")) if field.type.startswith("float") else int(value)
                        )
                    except ValueError:
                        obj.setFocus()
                        raise ValueError(ui("Enter a number for {}.", key)) from None
            data[key] = value
        settings = Settings(**data)
        settings.validate()
        data["region"] = settings.region
        files = {k: self.inputs[k].text().strip().strip('"') for k in (*projects.SOURCES, "sample")}
        if not files["bam"]:
            raise ValueError(ui("Select a BAM or CRAM file."))
        if projects.lacks_reference(files):
            self.tabs.setCurrentIndex(0)
            self.inputs["fasta"].setFocus()
        projects.check_reference(files)
        return dict(settings=data, **files)
