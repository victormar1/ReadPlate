"""Gene models of one window from a local GTF or GFF3. One transcript per gene."""

from __future__ import annotations

import gzip
import re
import zlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

import pysam

from .messages import tr

# Longest human transcripts span about 2.5 Mb. Their exons can lie outside the window.
REACH = 3_000_000
MAX_LANES = 4
_PAIR = re.compile(r'\s*([^\s=";]+)[\s=]+("[^"]*"|[^;]*)\s*(?:;|$)')


@dataclass
class Transcript:
    """Coordinates are 0-based and half-open."""

    name: str
    gene: str = ""
    strand: str = "."
    tags: str = ""
    start: int = 0
    end: int = 0
    exons: list = field(default_factory=list)
    coding: list = field(default_factory=list)

    @property
    def rank(self):
        """Prefer the curated choice, then the longest coding and exonic sequence."""
        tags = self.tags.replace(" ", "_")
        return (
            "MANE_Select" in tags,
            "Ensembl_canonical" in tags,
            sum(b - a for a, b in self.coding),
            sum(b - a for a, b in self.exons),
            self.name,
        )


def _attributes(text):
    found = defaultdict(list)
    for key, value in _PAIR.findall(text):
        quoted = value.startswith('"')
        found[key].append(value.strip('"') if quoted else unquote(value.strip()))
    return {key: ",".join(values) for key, values in found.items()}


def _lines(path, contig, lo, hi):
    """Lines of one contig near the window, from an up-to-date tabix index when there is one."""
    indexes = [p for p in (Path(f"{path}{ext}") for ext in (".tbi", ".csi")) if p.is_file()]
    if indexes and all(p.stat().st_mtime_ns >= path.stat().st_mtime_ns for p in indexes):
        with pysam.TabixFile(str(path)) as source:
            if contig in source.contigs:
                yield from source.fetch(contig, max(0, lo - REACH), hi + REACH)
        return
    with path.open("rb") as stream:
        compressed = stream.read(2) == b"\x1f\x8b"
    prefix = contig.encode() + b"\t"
    with gzip.open(path, "rb") if compressed else path.open("rb") as source:
        for line in source:
            if line.startswith(prefix):
                yield line.decode("utf-8")
            elif line.startswith(b"##FASTA"):
                return


def _models(path, contig, lo, hi):
    transcripts, genes, parents = {}, {}, {}
    for line in _lines(path, contig, lo, hi):
        cells = line.rstrip("\r\n").split("\t")
        if len(cells) < 9:
            raise ValueError
        kind, a, b = cells[2], int(cells[3]) - 1, int(cells[4])
        if a < 0 or b <= a:
            raise ValueError
        if b < lo - REACH or a > hi + REACH:
            continue
        found = _attributes(cells[8])
        gff = "transcript_id" not in found or "Parent" in found or "ID" in found
        names = [found.get("transcript_id", "")]
        if gff:
            if kind.endswith("gene"):
                genes[found.get("ID", "")] = found.get("Name") or found.get("gene_name") or ""
                continue
            if kind not in ("exon", "CDS"):
                if "ID" not in found or "Parent" not in found:
                    continue
                parents[found["ID"]] = found["Parent"]
                names = [found["ID"]]
            else:
                names = found.get("Parent", "").split(",")
        elif kind not in ("transcript", "exon", "CDS"):
            continue
        for name in filter(None, names):
            item = transcripts.setdefault(name, Transcript(name))
            item.strand = cells[6]
            item.gene = item.gene or found.get("gene_name") or found.get("gene") or found.get("gene_id", "")
            if kind in ("exon", "CDS"):
                (item.exons if kind == "exon" else item.coding).append((a, b))
            else:
                item.tags = found.get("tag", "")
                item.name = found.get("transcript_id") or name
    for name, item in transcripts.items():
        item.gene = genes.get(parents.get(name)) or item.gene or item.name
        item.exons = sorted(item.exons or item.coding)
        item.coding.sort()
    return [item for item in transcripts.values() if item.exons]


def _named(item, wanted):
    """Accept a transcript with or without its version."""
    name = item.name.casefold().removeprefix("transcript:").removeprefix("rna-")
    return name in wanted or name.rpartition(".")[0] in wanted


def _selected(models, names):
    wanted = {name.strip().casefold() for name in names.split(",") if name.strip()}
    chosen = {}
    for item in models:
        named = _named(item, wanted)
        if wanted and not named and item.gene.casefold() not in wanted:
            continue
        key = item.name if named else item.gene
        if key not in chosen or item.rank > chosen[key].rank:
            chosen[key] = item
    return chosen.values()


def gene_models(path, contig, start, end, names=""):
    """Transcripts to draw in a 1-based inclusive window, with a lane each, and the number left out."""
    lo, hi = start - 1, end
    try:
        models = _models(path, contig, lo, hi)
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise ValueError(tr("Unreadable gene annotation. Supply a GTF or GFF3 file.")) from exc
    for item in models:
        item.start, item.end = item.exons[0][0], item.exons[-1][1]
    near = [item for item in models if item.start < hi and item.end > lo]
    lanes, drawn, omitted = [], [], 0
    # Give the first lanes to coding genes, then to the longest ones in the window.
    for item in sorted(
        _selected(near, names),
        key=lambda t: (not t.coding, max(lo, t.start) - min(hi, t.end), t.start, t.name),
    ):
        a, b = max(lo, item.start), min(hi, item.end)
        for lane, used in enumerate(lanes):
            if all(b < x or a > y for x, y in used):
                break
        else:
            lane, used = len(lanes), []
            if lane == MAX_LANES:
                omitted += 1
                continue
            lanes.append(used)
        used.append((a, b))
        drawn.append(
            dict(
                lane=lane,
                gene=item.gene,
                transcript=item.name,
                strand=item.strand,
                start=a,
                end=b,
                exons=[[max(lo, x), min(hi, y)] for x, y in item.exons if x < hi and y > lo],
                coding=[[max(lo, x), min(hi, y)] for x, y in item.coding if x < hi and y > lo],
            )
        )
    return drawn, omitted
