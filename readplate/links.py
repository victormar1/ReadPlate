"""Rearrangements seen by the reads of one window, including those that lead out of it.

The pileup reads the records of its windows only. Here the SA tag of a record
tells where the rest of the read aligns, so that a preview can suggest the
second window. Nothing is drawn or counted in a figure from this module.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import NamedTuple

from .cram import open_alignment
from .events import MAX_SHIFT, MIN_GAP, NAMES, insertions_of
from .observations import exclusion
from .splits import identity, junctions, query_span

# Largest shift of one boundary within a group. Long reads often place them a few bases apart.
SPREAD = 25
_CIGAR = re.compile(r"([0-9]+)([MIDNSHP=X])")


class Segment(NamedTuple):
    """What a junction needs from an alignment record, stored or described by an SA tag."""

    reference_name: str
    reference_id: int
    reference_start: int
    reference_end: int
    is_reverse: bool
    cigartuples: tuple

    @property
    def key(self):
        """Two copies of a tandem duplication can start at the same base. Their read bases differ."""
        return self.reference_id, self.reference_start, self.is_reverse, query_span(self)[0]


class Seen(NamedTuple):
    """One event of one read. Positions are numbers of reference bases on the left."""

    kind: str  # "fold" for a read that folds back, which leaves no interval to mark.
    contig: str
    first: int
    partner: str
    second: int  # Length of an insertion.
    junction: object  # None for an I operation.
    read: int


def _described(read, ids, mapq):
    """Segments listed in the SA tag. A malformed entry is ignored."""
    for entry in str(read.get_tag("SA")).split(";"):
        cells = entry.split(",")
        if len(cells) != 6 or cells[0] not in ids or cells[2] not in ("+", "-"):
            continue
        cigar = tuple(("MIDNSHP=X".index(op), int(n)) for n, op in _CIGAR.findall(cells[3]))
        if not cigar or not cells[1].isdecimal() or not cells[4].isdecimal() or int(cells[4]) < mapq:
            continue
        start = int(cells[1]) - 1
        span = sum(n for op, n in cigar if op in (0, 2, 3, 7, 8))
        yield Segment(cells[0], ids[cells[0]], start, start + span, cells[2] == "-", cigar)


def observed(bam, fasta, region, *, mapq, exclude_duplicates, exclude_qcfail, exclude_mapq255, split=True):
    """Every event with a boundary in the window, except deletions inside it. HP of each read.

    Without split reads, a figure leaves out the supplementary records and what they carry.
    """
    chrom, start, end = region
    keys, groups, segments, seen = {}, [], [], []
    with open_alignment(bam, fasta) as source:
        ids = {name: i for i, name in enumerate(source.references)}
        for ordinal, read in enumerate(source.fetch(chrom, start - 1, end)):
            if exclusion(read, mapq, exclude_duplicates, exclude_qcfail, exclude_mapq255, split):
                continue
            rg = str(read.get_tag("RG")) if read.has_tag("RG") else ""
            number = keys.setdefault(identity(read, rg) or ordinal, len(keys))
            if number == len(groups):
                groups.append("0")
                segments.append(None)
            hp = read.get_tag("HP") if read.has_tag("HP") else 0
            if hp in (1, 2) and (groups[number] == "0" or not read.is_supplementary):
                groups[number] = str(hp)
            cigar = read.cigartuples
            if len(cigar) == 1 and cigar[0][0] in (0, 7, 8):
                continue  # Retain this record's HP for other segments of the read.
            for pos, size, _ in insertions_of(read):
                if size >= MIN_GAP and start - 1 <= pos <= end:
                    seen.append(Seen("insertion", chrom, pos, chrom, size, None, number))
            if cigar[0][0] in (4, 5) or cigar[-1][0] in (4, 5):
                own = Segment(
                    chrom,
                    ids[chrom],
                    read.reference_start,
                    read.reference_end,
                    read.is_reverse,
                    tuple(cigar),
                )
                if segments[number] is None:
                    segments[number] = {}
                segments[number][own.key] = own
                if read.has_tag("SA"):
                    for other in _described(read, ids, mapq):
                        segments[number].setdefault(other.key, other)
    for number, found in enumerate(segments):
        if not found or len(found) < 2:
            continue
        for junction in junctions(list(found.values())):
            a, b = junction.placement()
            ends = (junction.first.contig, a), (junction.second.contig, b)
            held = [contig == chrom and start - 1 <= pos <= end for contig, pos in ends]
            if not any(held) or (junction.kind == "DEL" and all(held)):
                continue
            kind = "fold" if junction.folded else NAMES[junction.kind]
            if kind == "insertion":
                a, size = junction.insertion
                seen.append(Seen(kind, chrom, a, chrom, size, junction, number))
            else:
                seen.append(Seen(kind, ends[0][0], a, ends[1][0], b, junction, number))
    return seen, groups


def _near(event, group):
    """Whether both boundaries agree, or the position and the length of an insertion."""
    if event[:2] != group[:2] or event.partner != group.partner:
        return False
    if event.kind == "insertion":
        small, large = sorted((event.second, group.second))
        return abs(event.first - group.first) <= MAX_SHIFT and 2 * small >= large
    shared = event.junction.shared
    return max(abs(event.first - group.first), abs(event.second - group.second)) <= SPREAD + shared


def _same(event, group):
    if event.kind == "insertion":
        return (event.first, event.second) == (group.first, group.second)
    return event.junction.offset(group.first, group.second) == 0


def grouped(seen, haplotypes):
    """Events shared by at least two reads around their most frequent boundaries. Each read counts once."""
    counts = Counter(event[:5] for event in seen)
    result = []
    for event in sorted(seen, key=lambda e: (-counts[e[:5]], e[:5])):
        for group, reads, exact, split in result:
            if _near(event, group):
                break
        else:
            group, reads, exact, split = event, set(), set(), set()
            result.append((group, reads, exact, split))
        reads.add(event.read)
        if _same(event, group):
            exact.add(event.read)
        if event.junction:
            split.add(event.read)
    found = [
        dict(
            kind=group.kind,
            contig=group.contig,
            first=group.first,
            partner=group.partner,
            second=group.second,
            alignments=len(reads),
            same_boundaries=len(exact),
            split_alignments=len(split),
            by_hp={hp: sum(haplotypes[n] == hp for n in reads) for hp in ("1", "2", "0")},
        )
        for group, reads, exact, split in result
        if len(reads) > 1
    ]
    return sorted(found, key=lambda g: (-g["alignments"], g["kind"], g["first"]))
