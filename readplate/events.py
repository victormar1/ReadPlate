"""The event marked on a figure, and the class of each read against it.

A deletion inside one window is classified over its interval, in observations.
The other events are junctions. A read is informative where it reaches one of
the two boundaries, and each read counts once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .messages import tr
from .splits import SPLIT, parts_of

# Setting name, junction code, and whether the boundaries delimit an interval.
KINDS = {
    "deletion": "DEL",
    "inversion": "INV",
    "duplication": "DUP",
    "insertion": "INS",
    "translocation": "BND",
}
NAMES = {code: kind for kind, code in KINDS.items()}
# One alignment can never show these events on its own.
NEED_SEGMENTS = ("inversion", "duplication", "translocation")
# Aligned bases needed on both sides of a boundary to say that the reference continues there.
# Aligners often extend a few bases past a real breakpoint.
MIN_FLANK = 20
# Shorter operations are mostly noise in long reads.
MIN_GAP = 20
# Insertions of one allele are placed a few bases apart.
MAX_SHIFT = 50


@dataclass(frozen=True)
class Event:
    """Boundaries are numbers of reference bases on the left, on their own contig."""

    kind: str
    contig: str
    first: int
    partner: str
    second: int
    length: int | None
    linked: bool = False  # The two boundaries lie in two windows.

    @property
    def code(self):
        return KINDS[self.kind]

    @property
    def local(self):
        """Classified over an interval that a read can span."""
        return self.kind == "deletion" and not self.linked

    @property
    def start(self):
        """1-based inclusive, or the base before an insertion or a translocation."""
        return self.first if self.kind in ("insertion", "translocation") else self.first + 1

    @property
    def end(self):
        return self.first if self.kind == "translocation" else self.second

    @property
    def boundaries(self):
        return tuple(dict.fromkeys(((self.contig, self.first), (self.partner, self.second))))

    def describe(self):
        result = dict(kind=self.kind, start=self.start, end=self.end, length=self.length)
        if self.linked:
            result["partner"] = dict(contig=self.partner, start=self.second)
        return result

    def _error(self, junction):
        """Boundary error of a junction, or None if it links other contigs."""
        ends = junction.first.contig, junction.second.contig
        if ends == (self.contig, self.partner):
            return junction.offset(self.first, self.second)
        if ends == (self.partner, self.contig):
            return junction.offset(self.second, self.first)
        return None

    def classify(self, read, anchor, tolerance):
        """One class per read, with the same names as for a deletion."""
        chains = [part.chain for part in parts_of(read)]
        found = getattr(read, "junctions", ())
        reached = any(
            chain.reference_name == contig and chain.reference_start <= pos <= chain.reference_end
            for chain in chains
            for contig, pos in self.boundaries
        )
        matches, others = (self._inserted if self.kind == "insertion" else self._joined)(
            chains, found, tolerance
        )
        if matches:
            error, reach = min(matches, key=lambda m: (m[0], -m[1]))
            if reach < anchor:
                return "unanchored"
            return "near" if error else "exact"
        if not reached:
            return "outside"
        if others:
            return "other"
        if self._contradicted(chains, found):
            return "complex"
        through = [
            [_through(chain, contig, pos, anchor) for contig, pos in self.boundaries] for chain in chains
        ]
        # The first copy of a tandem duplication continues past its start and the last
        # one past its end. Only a read that spans both boundaries at once excludes it.
        needed = all if self.kind == "duplication" else any
        if any(needed(crossed is not None for crossed in crossings) for crossings in through):
            kept = any(needed(crossings) for crossings in through)
            return "continuous" if kept else "unanchored"
        return "partial"

    def _joined(self, chains, found, tolerance):
        matches, others = [], False
        for junction in found:
            if junction.kind != self.code or junction.folded:
                continue
            error = self._error(junction)
            if error is None:
                continue
            if error <= tolerance:
                matches.append((error, min(junction.reach)))
            elif self.kind == "translocation":
                others = True
            else:
                a, b = sorted(junction.placement())
                others |= b - a >= MIN_GAP and a < self.second and b > self.first
        return matches, others

    def _inserted(self, chains, found, tolerance):
        observed = [(*j.insertion, min(j.reach)) for j in found if j.kind == "INS"]
        for chain in chains:
            if chain.reference_name == self.contig:
                observed.extend(insertions_of(chain))
        matches, others = [], False
        for pos, size, reach in observed:
            error = max(abs(pos - self.first), abs(size - self.length))
            if error <= tolerance:
                matches.append((error, reach))
            elif abs(pos - self.first) <= max(tolerance, min(MAX_SHIFT, self.length)):
                others |= 2 * size >= self.length
        return matches, others

    def _contradicted(self, chains, found):
        """Something else happens at a boundary, or the event may have another representation."""
        for junction in found:
            for end in (junction.first, junction.second):
                if any(end.contig == c and abs(end.pos - pos) <= MIN_FLANK for c, pos in self.boundaries):
                    return True
        return self.kind == "duplication" and any(
            self.first - MIN_FLANK <= pos <= self.second + MIN_FLANK and 2 * size >= self.length
            for chain in chains
            if chain.reference_name == self.contig
            for pos, size, _ in insertions_of(chain)
        )


def insertions_of(chain):
    """Position, length and shortest contiguous flank of each I operation of one alignment."""
    pos, run, pending = chain.reference_start, 0, []
    for op, size in chain.cigartuples:
        if op in (0, 7, 8):
            run += size
            pos += size
            continue
        if op in (1, 2, 3, SPLIT):
            yield from ((at, n, min(before, run)) for at, n, before in pending)
            pending = [(pos, size, run)] if op == 1 else []
            run = 0
            if op != 1:
                pos += size
    yield from ((at, n, min(before, run)) for at, n, before in pending)


def _through(chain, contig, pos, anchor):
    """True or False for a sufficient or short contiguous anchor. None if the read stops here."""
    if (
        chain.reference_name != contig
        or chain.reference_start > pos - MIN_FLANK
        or chain.reference_end < pos + MIN_FLANK
    ):
        return None
    at, before, after = chain.reference_start, 0, 0
    for op, size in chain.cigartuples:
        if op in (0, 7, 8):
            if at <= pos <= at + size:
                before, after = max(before, pos - at), max(after, at + size - pos)
            at += size
        elif op in (2, 3, SPLIT):
            if (op == SPLIT or size >= MIN_GAP) and at < pos + MIN_FLANK and at + size > pos - MIN_FLANK:
                return None
            at += size
    return min(before, after) >= anchor


def _interval(value, name):
    if not re.fullmatch(r"[0-9]+-[0-9]+", value):
        raise ValueError(tr("Specify the {} as start-end, including both endpoints.", name))
    a, b = map(int, value.split("-"))
    return a, b


def marked_event(marks, region, partner=None):
    """Validate the only event of a panel. Marks are the settings by kind, empty when unset."""
    for kind, value in marks.items():
        if not isinstance(value, str):
            raise ValueError(tr("Invalid type for {}.", kind))
    given = [(kind, value.strip()) for kind, value in marks.items() if value.strip()]
    if not given:
        return None
    if len(given) > 1:
        raise ValueError(tr("Mark one event per panel."))
    ((kind, value),) = given
    contig, start, end = region
    if kind == "insertion":
        if not re.fullmatch(r"[0-9]+:[1-9][0-9]*", value):
            raise ValueError(tr("Specify an insertion as position:length, for example 1200:350."))
        after, size = map(int, value.split(":"))
        # A position is a number of bases on the left, so the first one is before the window.
        if not start - 1 <= after <= end:
            raise ValueError(tr("Insertion outside the window. Correct or clear the position."))
        return Event(kind, contig, after, contig, after, size)
    if kind == "translocation":
        if partner is None or partner[0] == contig:
            raise ValueError(tr("A translocation needs a linked window on another contig."))
        if not re.fullmatch(r"[0-9]+\s*,\s*[0-9]+", value):
            raise ValueError(
                tr("Specify a translocation as two positions, the last base before each breakpoint.")
            )
        a, b = map(int, value.split(","))
        if not (start - 1 <= a <= end and partner[1] - 1 <= b <= partner[2]):
            raise ValueError(tr("Translocation outside its windows. Correct or clear the positions."))
        return Event(kind, contig, a, partner[0], b, None, linked=True)
    if kind == "deletion" and not re.fullmatch(r"[0-9]+-[0-9]+", value):
        raise ValueError(tr("Specify a deletion as start-end, including both endpoints."))
    a, b = _interval(value, kind)
    windows = [region] + ([partner] if partner and partner[0] == contig else [])
    held = [next((i for i, (_, lo, hi) in enumerate(windows) if lo <= p <= hi), None) for p in (a, b)]
    if a > b or None in held:
        raise ValueError(
            tr("Deletion outside the window. Correct or clear the interval.")
            if kind == "deletion"
            else tr("Event outside the window. Correct or clear the interval.")
        )
    return Event(kind, contig, a - 1, contig, b, b - a + 1, linked=held != [0, 0])
