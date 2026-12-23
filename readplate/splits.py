"""Join the colinear segments of one read without inventing an alignment operation.

An aligner reports a large deletion as a primary record and one or more
supplementary records. Each segment keeps its own CIGAR and bases. The
reference interval between two segments is a SPLIT, never a D or an N.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

# Outside the SAM operation codes, so that it can never come from a BAM.
SPLIT = 99


@dataclass
class Chain:
    """The subset of the AlignedSegment interface used by the pileup."""

    query_name: str
    flag: int
    reference_start: int
    reference_end: int
    mapping_quality: int
    cigartuples: list
    cigarstring: str
    query_sequence: str | None
    query_qualities: object
    unaligned: tuple
    tags: dict

    is_reverse = property(lambda self: bool(self.flag & 16))
    is_duplicate = property(lambda self: bool(self.flag & 1024))
    is_qcfail = property(lambda self: bool(self.flag & 512))
    query_length = property(lambda self: len(self.query_sequence or ""))

    def has_tag(self, tag):
        return tag in self.tags

    def get_tag(self, tag):
        return self.tags[tag]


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


def _query_span(read):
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


def _follows(left, right):
    """A deletion-type junction: same strand and order, separated on the reference."""
    a, b = _query_span(left), _query_span(right)
    return (
        left.is_reverse == right.is_reverse
        and left.reference_end < right.reference_start
        and a[2] == b[2]
        and a[0] < b[0]
        and a[1] < b[1]
    )


def _join(parts, tags):
    if len(parts) == 1 and not parts[0].is_supplementary:
        return parts[0]
    cigar, text, unaligned = [], [], []
    bases, quals = [], []
    last = len(parts) - 1
    for i, read in enumerate(parts):
        ops = list(read.cigartuples)
        if i:
            gap = read.reference_start - parts[i - 1].reference_end
            cigar.append((SPLIT, gap))
            unaligned.append(_query_span(read)[0] - _query_span(parts[i - 1])[1])
            while ops[0][0] in (4, 5):
                ops.pop(0)
        if i < last:
            while ops[-1][0] in (4, 5):
                ops.pop()
        cigar.extend(ops)
        text.append(read.cigarstring)
        # Only the outer soft clips of the chain keep their stored bases.
        cut = slice(read.query_alignment_start if i else 0, read.query_alignment_end if i < last else None)
        bases.append(read.query_sequence and read.query_sequence[cut])
        quals.append(None if read.query_qualities is None else read.query_qualities[cut])
    primary = next((r for r in parts if not r.is_supplementary), parts[0])
    joined_quals = None
    if all(q is not None for q in quals):
        joined_quals = quals[0]
        for q in quals[1:]:
            joined_quals = joined_quals + q
    return Chain(
        query_name=primary.query_name,
        flag=primary.flag,
        reference_start=parts[0].reference_start,
        reference_end=parts[-1].reference_end,
        mapping_quality=min(r.mapping_quality for r in parts),
        cigartuples=cigar,
        cigarstring=" + ".join(text),
        query_sequence="".join(bases) if all(bases) else None,
        query_qualities=joined_quals,
        unaligned=tuple(unaligned),
        tags=tags,
    )


def _tags(read, primary):
    """A supplementary record inherits the assignment of its only primary record."""
    source = primary or read
    tags = {tag: source.get_tag(tag) for tag in ("HP", "PS") if source.has_tag(tag)}
    if read.has_tag("RG"):
        tags["RG"] = read.get_tag("RG")
    return tags


def chains(records):
    """Yield (ordinal, record or chain, joined segments) for buffered split records.

    Records are (ordinal, read, group). A name shared by several primary records
    is ambiguous. Its segments keep separate rows and their own tags.
    """
    reads = defaultdict(list)
    for ordinal, read, group in records:
        key = identity(read, group)
        reads[key if key else ("", ordinal)].append((ordinal, read))
    for members in reads.values():
        primaries = [read for _, read in members if not read.is_supplementary]
        primary = primaries[0] if len(primaries) == 1 else None
        if len(primaries) > 1:
            for ordinal, read in members:
                yield ordinal, _join([read], _tags(read, None)), 0
            continue
        members.sort(key=lambda item: (item[1].reference_start, item[1].reference_end, item[0]))
        run = [members[0]]
        for item in members[1:] + [None]:
            if item is not None and _follows(run[-1][1], item[1]):
                run.append(item)
                continue
            parts = [read for _, read in run]
            yield (
                min(ordinal for ordinal, _ in run),
                _join(parts, _tags(parts[0], primary)),
                len(parts) if len(parts) > 1 else 0,
            )
            run = [item]
