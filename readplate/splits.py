"""Put the alignment records of one read back together without inventing an operation.

An aligner reports a rearranged read as a primary record and one or more
supplementary records. Each segment keeps its own CIGAR and bases. Between two
segments lies a junction, whose kind follows from their strands and positions.
Colinear segments form one chain, where the reference interval between them is
a SPLIT, never a D or an N.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import NamedTuple

# Outside the SAM operation codes, so that it can never come from a BAM.
SPLIT = 99
# Bases aligned nowhere between two adjacent segments, from which they count as an insertion.
MIN_INSERTED = 20
# Shortest inverted interval. Below it, the two halves of a read fold back at one place.
MIN_INVERTED = 20
# Largest distance or overlap on the reference between two adjacent segments.
ADJACENT = 50


class End(NamedTuple):
    """An aligned end that continues in another segment. L if the segment lies left of it."""

    contig: str
    pos: int
    side: str


class Junction(NamedTuple):
    """Kind DEL, DUP, INV, INS or BND (two contigs), independent of the sequenced strand."""

    kind: str
    first: End
    second: End
    unaligned: int  # Read bases between the segments. Negative when both align the same bases.
    reach: tuple  # Contiguous aligned bases that touch each end.

    @property
    def shared(self):
        return max(0, -self.unaligned)

    def placement(self, k=0):
        """Boundaries when the first segment gives up k of the shared bases."""
        ends = (self.first, k), (self.second, self.shared - k)
        found = tuple(end.pos + (n if end.side == "R" else -n) for end, n in ends)
        # Both ends of an inversion face the same side. Shared bases can swap them.
        return tuple(sorted(found)) if self.kind == "INV" else found

    @property
    def folded(self):
        """Two strands that meet at one place. There is no interval between them to call inverted."""
        return self.kind == "INV" and self.second.pos - self.first.pos - self.shared < MIN_INVERTED

    def offset(self, first, second):
        """Smallest boundary error over the placements allowed by shared read bases."""
        return min(
            max(abs(a - first), abs(b - second)) for a, b in map(self.placement, range(self.shared + 1))
        )

    @property
    def insertion(self):
        """Boundary and length of an insertion reported as two segments."""
        overlap = max(0, self.first.pos - self.second.pos)
        return min(self.first.pos, self.second.pos), self.unaligned + overlap


@dataclass
class Chain:
    """The subset of the AlignedSegment interface used by the pileup."""

    query_name: str
    flag: int
    reference_name: str
    reference_start: int
    reference_end: int
    mapping_quality: int
    cigartuples: list
    cigarstring: str
    query_sequence: str | None
    query_qualities: object
    unaligned: tuple
    tags: dict
    junctions: tuple = ()
    loose: tuple = ()  # Junctions that no SPLIT represents.

    is_reverse = property(lambda self: bool(self.flag & 16))
    is_duplicate = property(lambda self: bool(self.flag & 1024))
    is_qcfail = property(lambda self: bool(self.flag & 512))
    query_length = property(lambda self: len(self.query_sequence or ""))

    def has_tag(self, tag):
        return tag in self.tags

    def get_tag(self, tag):
        return self.tags[tag]


class Part(NamedTuple):
    """One chain of a rearranged read and its place in the row of that read."""

    chain: Chain
    inverted: bool
    joins: tuple  # (position, side) of the ends that continue in another part
    lane: int = 0
    lanes: int = 1
    link: tuple | None = None  # reference interval up to the next part of the same lane


class Rearranged:
    """A read whose segments do not all follow each other. It is still one read and one row."""

    def __init__(self, parts, junctions, loose, primary, tags):
        chains = [part.chain for part in parts]
        self.parts, self.junctions, self.loose, self.tags = parts, junctions, loose, tags
        self.query_name, self.flag = primary.query_name, primary.flag
        self.reference_name = primary.reference_name
        self.mapping_quality = min(c.mapping_quality for c in chains)
        self.cigarstring = " + ".join(c.cigarstring for c in chains)
        self.query_length = min(c.query_length for c in chains) and sum(c.query_length for c in chains)
        self.query_qualities = None if any(c.query_qualities is None for c in chains) else ()

    is_reverse = Chain.is_reverse
    is_duplicate = Chain.is_duplicate
    is_qcfail = Chain.is_qcfail
    has_tag = Chain.has_tag
    get_tag = Chain.get_tag


def parts_of(read):
    return read.parts if isinstance(read, Rearranged) else (Part(read, False, ()),)


def identity(read, group):
    """Segments of one read share its name, read group and mate bits."""
    name = read.query_name
    return (group, name, read.flag & 192) if name and name != "*" else None


def breakpoints(read, lo, hi):
    """Aligned ends inside the window from which the rest of the read is clipped away."""
    ends = (read.cigartuples[0], read.reference_start), (read.cigartuples[-1], read.reference_end)
    return [pos for (op, _), pos in ends if op in (4, 5) and lo <= pos <= hi]


def recurrence(positions, spread=10):
    """Largest number of ends within a few bases. Unrelated chimeric segments scatter."""
    positions = sorted(positions)
    first = best = 0
    for i, pos in enumerate(positions):
        while pos - positions[first] > spread:
            first += 1
        best = max(best, i - first + 1)
    return best


def query_span(read):
    """Aligned query interval and read length, including hard-clipped bases."""
    cigar = read.cigartuples
    lead = tail = 0
    for op, size in cigar:
        if op not in (4, 5):
            break
        lead += size
    for op, size in reversed(cigar):
        if op not in (4, 5):
            break
        tail += size
    aligned = sum(size for op, size in cigar if op in (0, 1, 7, 8))
    return lead, lead + aligned, lead + aligned + tail


def _segments(records):
    """(first base, last base, record) along the sequenced molecule, or None if the records disagree."""
    spans, totals = [], set()
    for read in records:
        a, b, total = query_span(read)
        spans.append((total - b, total - a, read) if read.is_reverse else (a, b, read))
        totals.add(total)
    return sorted(spans, key=lambda s: s[:2]) if len(totals) == 1 else None


def _reach(read, side):
    """Contiguous aligned bases at one end of a record."""
    size = 0
    for op, n in read.cigartuples if side == "R" else reversed(read.cigartuples):
        if op in (0, 7, 8):
            size += n
        elif op not in (4, 5) or size:
            break
    return size


def _junction(before, after):
    """Compare the end where the read leaves a segment with the end where it enters the next one."""
    _, stop, left = before
    start, _, right = after
    a = End(
        left.reference_name,
        *((left.reference_start, "R") if left.is_reverse else (left.reference_end, "L")),
    )
    b = End(
        right.reference_name,
        *((right.reference_end, "L") if right.is_reverse else (right.reference_start, "R")),
    )
    unaligned = start - stop
    swap = False
    if a.contig != b.contig:
        kind, swap = "BND", left.reference_id > right.reference_id
    elif a.side == b.side:
        kind, swap = "INV", a.pos > b.pos
    else:
        swap = a.side == "R"
        ends = (b, a) if swap else (a, b)
        jump = ends[1].pos - ends[0].pos + max(0, -unaligned)
        if unaligned >= MIN_INSERTED and abs(jump) <= ADJACENT:
            kind = "INS"
        elif jump > 0:
            kind = "DEL"
        elif jump < 0:
            kind, swap = "DUP", not swap
        else:
            return None
    reach = _reach(left, a.side), _reach(right, b.side)
    if swap:
        a, b, reach = b, a, reach[::-1]
    return Junction(kind, a, b, unaligned, reach)


def _path(segments):
    """Segments along the molecule, then those nested in the read bases of another one."""
    path, nested = [], []
    for segment in segments:
        (nested if path and segment[1] <= path[-1][1] else path).append(segment)
    return path, nested


def junctions(records):
    """Every junction of one read, in the order of the sequenced molecule."""
    path, _ = _path(_segments(records) or [])
    return [j for a, b in zip(path, path[1:]) if (j := _junction(a, b))]


def _follows(before, after):
    """A deletion-type junction. Same strand and order, separated on the reference."""
    a, b = before[2], after[2]
    if a.is_reverse != b.is_reverse or a.reference_name != b.reference_name:
        return False
    return b.reference_end < a.reference_start if a.is_reverse else a.reference_end < b.reference_start


def _join(parts, tags, cut=(False, False), junctions=(), loose=()):
    """Merge colinear records, given in reference order. A cut end continues in another part."""
    if len(parts) == 1 and not parts[0].is_supplementary and not any(cut):
        return parts[0]
    cigar, text, unaligned = [], [], []
    bases, quals = [], []
    last = len(parts) - 1
    for i, read in enumerate(parts):
        ops = list(read.cigartuples)
        if i:
            gap = read.reference_start - parts[i - 1].reference_end
            cigar.append((SPLIT, gap))
            unaligned.append(query_span(read)[0] - query_span(parts[i - 1])[1])
        left, right = i > 0 or cut[0], i < last or cut[1]
        while left and ops[0][0] in (4, 5):
            ops.pop(0)
        while right and ops[-1][0] in (4, 5):
            ops.pop()
        cigar.extend(ops)
        text.append(read.cigarstring)
        # Only the outer soft clips of the read keep their stored bases.
        stored = slice(
            read.query_alignment_start if left else 0, read.query_alignment_end if right else None
        )
        bases.append(read.query_sequence and read.query_sequence[stored])
        quals.append(None if read.query_qualities is None else read.query_qualities[stored])
    primary = next((r for r in parts if not r.is_supplementary), parts[0])
    joined_quals = None
    if all(q is not None for q in quals):
        joined_quals = quals[0]
        for q in quals[1:]:
            joined_quals = joined_quals + q
    return Chain(
        query_name=primary.query_name,
        flag=primary.flag,
        reference_name=parts[0].reference_name,
        reference_start=parts[0].reference_start,
        reference_end=parts[-1].reference_end,
        mapping_quality=min(r.mapping_quality for r in parts),
        cigartuples=cigar,
        cigarstring=" + ".join(text),
        query_sequence="".join(bases) if all(bases) else None,
        query_qualities=joined_quals,
        unaligned=tuple(unaligned),
        tags=tags,
        junctions=tuple(junctions),
        loose=tuple(loose),
    )


def _tags(read, primary):
    """A supplementary record inherits the assignment of its only primary record."""
    source = primary or read
    tags = {tag: source.get_tag(tag) for tag in ("HP", "PS") if source.has_tag(tag)}
    if read.has_tag("RG"):
        tags["RG"] = read.get_tag("RG")
    return tags


def _inner_strand(path, found):
    """Strand of the segments between the two boundaries of an inversion."""
    for before, after, junction in zip(path, path[1:], found):
        if junction and junction.kind == "INV":
            inner = junction.second if junction.first.side == "L" else junction.first
            for _, _, read in (before, after):
                if inner.pos == (read.reference_end if inner.side == "L" else read.reference_start):
                    return read.is_reverse
    return None


def _arranged(parts):
    """Share the height of a row between the parts that cover the same reference bases."""
    parts = sorted(parts, key=lambda p: (p.chain.reference_name, p.chain.reference_start))
    ends, lanes, link = defaultdict(list), [], {}
    for i, part in enumerate(parts):
        used, first = ends[part.chain.reference_name], part.chain.reference_start
        lane = next((n for n, (end, _) in enumerate(used) if first >= end - ADJACENT), len(used))
        if lane == len(used):
            used.append(None)
        elif used[lane][0] < first:
            link[used[lane][1]] = used[lane][0], first
        used[lane] = part.chain.reference_end, i
        lanes.append(lane)
    return tuple(
        part._replace(lane=lane, lanes=len(ends[part.chain.reference_name]), link=link.get(i))
        for i, (part, lane) in enumerate(zip(parts, lanes))
    )


def _assemble(segments, tags):
    """One read from its segments in molecule order."""
    path, nested = _path(segments)
    found = [_junction(a, b) for a, b in zip(path, path[1:])]
    runs, loose = [[path[0]]], []
    for before, after, junction in zip(path, path[1:], found):
        chained = _follows(before, after)
        if chained:
            runs[-1].append(after)
        else:
            runs.append([after])
        if junction and not (chained and junction.kind == "DEL"):
            loose.append(junction)
    known = [junction for junction in found if junction]
    if len(runs) == 1 and not nested:
        records = sorted((read for _, _, read in path), key=lambda r: r.reference_start)
        return _join(records, tags, junctions=known, loose=loose)
    strand, parts = _inner_strand(path, found), []
    for n, run in enumerate(runs + [[segment] for segment in nested]):
        records = sorted((read for _, _, read in run), key=lambda r: r.reference_start)
        reverse = records[0].is_reverse
        # The ends of the molecule keep their clips. The other ends continue in another part.
        cut = n != 0, n != len(runs) - 1
        if n >= len(runs):
            cut = True, True
        if reverse:
            cut = cut[::-1]
        chain = _join(records, tags, cut)
        ends = (chain.reference_start, "R"), (chain.reference_end, "L")
        joins = tuple(end for end, joined in zip(ends, cut) if joined and n < len(runs))
        parts.append(Part(chain, strand is not None and reverse == strand, joins))
    records = [read for _, _, read in segments]
    primary = next((r for r in records if not r.is_supplementary), records[0])
    return Rearranged(_arranged(parts), tuple(known), tuple(loose), primary, tags)


def linked_reads(records):
    """Yield (ordinal, read, segments joined) for buffered split records.

    Records are (ordinal, read, group). A name shared by several primary records
    is ambiguous, as are records that disagree on the length of the read. Their
    segments keep separate rows.
    """
    reads = defaultdict(list)
    for ordinal, read, group in records:
        key = identity(read, group)
        reads[key if key else ("", ordinal)].append((ordinal, read))
    for members in reads.values():
        primaries = [read for _, read in members if not read.is_supplementary]
        primary = primaries[0] if len(primaries) == 1 else None
        segments = _segments([read for _, read in members]) if len(primaries) < 2 else None
        if segments is None:
            for ordinal, read in members:
                yield ordinal, _join([read], _tags(read, primary)), 0
            continue
        joined = _assemble(segments, _tags(primary or segments[0][2], None))
        yield min(ordinal for ordinal, _ in members), joined, len(members) if len(members) > 1 else 0
