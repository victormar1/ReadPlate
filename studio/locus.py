"""Local annotation picker. The desktop needs no htslib, service or network."""

from __future__ import annotations

import gzip
import hashlib
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from urllib.parse import unquote

from readplate.examples import ROOT
from readplate.settings import region_parts
from studio.language import ui

ANNOTATIONS = ROOT / ".private" / "annotations"
FORMATS = (
    "Annotations (*.bed *.bed.gz *.vcf *.vcf.gz *.vcf.bgz *.gtf *.gtf.gz *.gff3 *.gff3.gz *.gff *.gff.gz)"
)


@dataclass(frozen=True)
class Locus:
    chrom: str
    start: int
    end: int
    kind: str
    name: str
    deletion: str = ""
    probes: str = ""
    exons: tuple = ()  # 1-based inclusive, in transcript order

    def region(self, margin=0, exon=None):
        if margin < 0:
            raise ValueError(ui("The flank cannot be negative."))
        a, b = self.exons[exon] if exon is not None else (self.start, self.end)
        region = f"{self.chrom}:{max(1, a - margin)}-{b + margin}"
        region_parts(region)
        return region


def _local(path):
    name = str(path).strip().replace("\\", "/")
    if "://" in name or name.startswith("//"):
        raise ValueError(ui("Choose an annotation on a local disk."))
    resolved = Path(name).resolve()
    if resolved.as_posix().startswith("//") or not resolved.is_file():
        raise ValueError(ui("Local annotation not found."))
    return resolved


def _lines(path, stop):
    opener = gzip.open if path.suffix.lower() in (".gz", ".bgz") else open
    with opener(path, "rt", encoding="utf-8-sig") as src:
        for n, line in enumerate(src, 1):
            if stop.is_set() or line.startswith("##FASTA"):
                return
            if line.startswith(("#", "track ", "browser ")) or not line.strip():
                continue
            yield n, line.rstrip("\r\n").split("\t", 9)


def _interval(chrom, first, last, n):
    if not chrom or re.search(r"[\s:]", chrom) or first < 1 or last < first:
        raise ValueError(ui("Invalid coordinates on line {}.", n))


def _simple_records(path, kind, stop):
    for n, fields in _lines(path, stop):
        try:
            chrom, pos = fields[0], int(fields[1])
            if kind == "bed":
                end = int(fields[2])
                _interval(chrom, pos + 1, end, n)
                name = fields[3] if len(fields) > 3 else ""
                yield Locus(chrom, pos + 1, end, "BED", name)
                continue
            if len(fields) < 8:
                raise ValueError()
            name, ref, alt = fields[2:5]
            if fields[6] not in ("PASS", ".") or alt == ".":
                continue
            _interval(chrom, pos, pos + len(ref) - 1, n)
            ref, alt = ref.upper(), alt.upper()
            end = pos + len(ref) - 1
            deletion = probe = ""
            label = "VCF · POS"
            simple = re.fullmatch("[ACGT]+", ref) and re.fullmatch("[ACGT]+", alt)
            if simple and len(ref) > len(alt) and ref.startswith(alt):
                deletion = f"{pos + len(alt)}-{end}"
                label = ui("{} bp deletion", len(ref) - len(alt))
            elif simple and len(ref) == len(alt) == 1 and ref != alt:
                probe = str(pos)
                label = "SNP"

            # Symbolic and multi-allelic records supply only a locus, never
            # invented breakpoints. Keep the VCF anchor in the selected span.
            def short(x):
                return x if len(x) <= 16 else x[:6] + ui("… ({} characters)", len(x))

            title = f"{short(ref)} → {short(alt)}"
            if name != ".":
                title += "   " + name
            yield Locus(chrom, pos, end, label, title, deletion=deletion, probes=probe)
        except (ValueError, IndexError):
            raise ValueError(ui("Check the {} columns on line {}.", kind.upper(), n)) from None


def _attributes(s):
    attrs = {}
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            attrs[key] = unquote(value)
        else:
            field = part.split(None, 1)
            if len(field) == 2:
                attrs[field[0]] = field[1].strip('"')
    return attrs


def _transcripts(path, kind, words, limit, stop):
    genes, tx = {}, {}
    # GFF3 exons often carry only Parent. Resolve both levels even when a
    # gene or transcript appears later than its exons in the file.
    if kind != "gtf":
        for n, f in _lines(path, stop):
            if len(f) < 9:
                raise ValueError(ui("Incomplete GFF annotation on line {}.", n))
            feature = f[2].lower()
            if feature in ("exon", "cds"):
                continue
            attrs = _attributes(f[8])
            ident = attrs.get("ID")
            if not ident:
                continue
            if feature.endswith("gene"):
                genes[ident] = attrs.get("Name") or attrs.get("gene_name") or ident
            elif "Parent" in attrs:
                tx[ident] = (attrs["Parent"], attrs.get("Name", ""))
    groups = {}
    for n, f in _lines(path, stop):
        if len(f) < 9:
            raise ValueError(ui("Incomplete annotation on line {}.", n))
        if f[2].casefold() != "exon":
            continue
        try:
            a, b = int(f[3]), int(f[4])
        except ValueError:
            raise ValueError(ui("Invalid exon boundaries on line {}.", n)) from None
        chrom, strand = f[0], f[6]
        _interval(chrom, a, b, n)
        fields = _attributes(f[8])
        parents = fields.get("transcript_id") if kind == "gtf" else fields.get("Parent")
        if not parents:
            continue  # never mix exons from different transcripts by gene name
        for transcript in parents.split(","):
            gene_id, tx_label = tx.get(transcript, (fields.get("gene_id", ""), ""))
            gene = genes.get(gene_id) or fields.get("gene_name") or fields.get("gene", "")
            key = (chrom, strand, gene_id, transcript)
            if key not in groups:
                if len(groups) >= limit:
                    continue
                title = " · ".join(dict.fromkeys(x for x in (gene, gene_id, transcript, tx_label) if x))
                if not all(word in (title + " " + chrom).casefold() for word in words):
                    continue
                groups[key] = title, set()
            groups[key][1].add((a, b))
    for (chrom, strand, _, _), (name, intervals) in groups.items():
        ordered = tuple(sorted(intervals, reverse=strand == "-"))
        first = min(a for a, _ in ordered)
        last = max(b for _, b in ordered)
        yield Locus(chrom, first, last, ui("{} exon(s) · {}", len(ordered), strand), name, exons=ordered)


def find_loci(path, search="", *, limit=500, stop=None):
    """Scan on a background thread. Only retain the first matching records."""
    path = _local(path)
    suffixes = [x.lower() for x in path.suffixes if x.lower() not in (".gz", ".bgz")]
    kind = suffixes[-1].lstrip(".") if suffixes else ""
    words = search.casefold().split()
    stop = stop or Event()
    if kind in ("gtf", "gff", "gff3"):
        return list(_transcripts(path, kind, words, limit, stop))
    if kind not in ("bed", "vcf"):
        raise ValueError(ui("Expected BED, VCF, GTF or GFF3."))
    matches = []
    for item in _simple_records(path, kind, stop):
        text = f"{item.name} {item.kind} {item.chrom}:{item.start}-{item.end}".casefold()
        if all(word in text for word in words):
            matches.append(item)
            if len(matches) >= limit:
                break
    return matches


def locus_selection(path, item, margin, exon=None, folder=ANNOTATIONS):
    path = _local(path)
    result = dict(region=item.region(margin, exon), deletion=item.deletion, probes=item.probes)
    if item.exons:
        # Use coordinates and neutral labels only. No source path, gene name
        # or transcript ID is copied into the filename or into the track.
        rows = sorted((a - 1, b, n) for n, (a, b) in enumerate(item.exons, 1))
        data = "".join(f"{item.chrom}\t{a}\t{b}\tEx{n}\n" for a, b, n in rows).encode("utf-8")
        folder.mkdir(parents=True, exist_ok=True)
        if folder.resolve() != folder.absolute():
            raise ValueError(ui("The private annotation folder must be local and cannot be redirected."))
        bed = folder / ("track-" + hashlib.sha256(data).hexdigest()[:24] + ".bed")
        try:
            with bed.open("xb") as out:
                out.write(data)
        except FileExistsError:
            if bed.is_symlink() or bed.read_bytes() != data:
                raise ValueError(ui("The existing track differs. Overwrite refused.")) from None
        result["bed"] = str(bed)
    elif item.kind == "BED":
        result["bed"] = str(path)
    else:
        result["vcf"] = str(path)
    return result


def choose_locus(parent, initial_path: str = ""):
    """Open a local annotation and return a partial job for the current panel."""
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QComboBox, QDialog, QFileDialog, QLineEdit, QListWidget, QSpinBox

    from .widgets import box, button, label, row

    def browse():
        return QFileDialog.getOpenFileName(parent, ui("Choose an annotation file"), "", FORMATS)[0]

    path = initial_path or browse()
    if not path:
        return None
    dialog = QDialog(parent)
    dialog.setWindowTitle(ui("ReadPlate · Gene or variant"))
    dialog.resize(780, 565)
    layout = box(dialog, True, 20, 10)
    source = label(Path(path).name, "section")
    change = button(ui("Change file"), lambda: change_path())
    layout.addLayout(row(source, 1, change))
    search = QLineEdit()
    search.setPlaceholderText(ui("Filter by gene, transcript, contig or label…"))
    search.setClearButtonEnabled(True)
    layout.addWidget(search)
    status = label("", "hint", True)
    layout.addWidget(status)
    matches = QListWidget()
    layout.addWidget(matches, 1)
    margin = QSpinBox()
    margin.setRange(0, 49_999)
    margin.setValue(100)
    margin.setSuffix(ui(" bp"))
    margin.setMinimumHeight(34)
    exon = QComboBox()
    layout.addLayout(row(exon, 1, label(ui("Flank on each side")), margin))
    hint = label("", "hint", True)
    preview = label("", "section", True)
    layout.addWidget(hint)
    layout.addWidget(preview)
    use = button(ui("Use this region"), lambda: accept(), "accent")
    use.setAutoDefault(False)
    change.setAutoDefault(False)
    cancel = button(ui("Cancel"), dialog.reject)
    cancel.setAutoDefault(False)
    layout.addLayout(row(1, cancel, use))
    records, selection = [], None
    stop, future = Event(), None
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ReadPlate-locus")
    debounce, pending = QTimer(dialog), QTimer(dialog)
    debounce.setSingleShot(True)

    def current():
        return records[matches.currentRow()] if 0 <= matches.currentRow() < len(records) else None

    def update():
        item = current()
        use.setEnabled(False)
        preview.clear()
        if item is None:
            return
        try:
            region = item.region(margin.value(), exon.currentData())
        except ValueError:
            preview.setText(ui("Window too wide. Choose an exon or reduce the flank (100,000 bp maximum)."))
            return
        preview.setText(
            ui("{}  ·  1-based inclusive", region)
            + (ui("  ·  deletion {}", item.deletion) if item.deletion else "")
        )
        use.setEnabled(True)

    def choose_record():
        item = current()
        exon.blockSignals(True)
        exon.clear()
        exon.setVisible(bool(item and item.exons))
        if item and item.exons:
            exon.addItem(ui("Entire transcript"), None)
            for i, (a, b) in enumerate(item.exons):
                exon.addItem(f"Ex{i + 1}  ·  {a}–{b}", i)
        exon.blockSignals(False)
        update()

    def poll():
        if not future.done():
            return
        pending.stop()
        try:
            records.extend(future.result())
        except (OSError, EOFError, UnicodeError, zlib.error):
            status.setText(ui("Could not read the file. Check its format and compression."))
            return
        except ValueError as exc:
            status.setText(str(exc))
            return
        status.setText(
            ui("First 500 results. Refine the filter.")
            if len(records) == 500
            else ui("{} result(s). Select a row.", len(records))
        )
        for item in records:
            matches.addItem(f"{item.name}    ·    {item.chrom}:{item.start}-{item.end}    ·    {item.kind}")
        if records:
            matches.setCurrentRow(0)

    def run():
        nonlocal future
        future = pool.submit(find_loci, path, search.text(), stop=stop)
        pending.start(70)

    def restart():
        nonlocal stop
        pending.stop()
        stop.set()
        if future:
            future.cancel()
        stop = Event()
        records.clear()
        matches.clear()
        choose_record()
        status.setText(ui("Reading local file…"))
        hint.setText(
            ui("VCF · PASS or unfiltered. Complex and symbolic alleles do not set a guide automatically.")
            if ".vcf" in str(path).lower()
            else ui("BED · Track labels can appear in the figure.")
            if ".bed" in str(path).lower()
            else ui(
                "Selecting a transcript creates a private BED. Exons on the − strand are numbered in reverse order."
            )
        )
        debounce.start(280 if search.text() else 0)

    def change_path():
        nonlocal path
        new = browse()
        if new:
            path = new
            source.setText(Path(path).name)
            search.clear()
            restart()

    def accept():
        nonlocal selection
        if not current() or not use.isEnabled():
            return
        try:
            selection = locus_selection(path, current(), margin.value(), exon.currentData())
        except (OSError, ValueError):
            preview.setText(
                ui("Could not select this region. Check the file and private folder permissions.")
            )
            return
        dialog.accept()

    debounce.timeout.connect(run)
    pending.timeout.connect(poll)
    matches.currentRowChanged.connect(choose_record)
    matches.itemDoubleClicked.connect(accept)
    search.textChanged.connect(restart)
    margin.valueChanged.connect(update)
    exon.currentIndexChanged.connect(update)
    restart()
    search.setFocus()
    try:
        dialog.exec_()
    finally:
        debounce.stop()
        pending.stop()
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
        dialog.deleteLater()
    return selection
