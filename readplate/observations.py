"""Counts over all eligible alignments, independent of the display reservoir.

All CIGAR boundaries used internally are zero-based, half-open. Public target,
breakpoint, splice and probe *bases* are 1-based inclusive. A boundary named
"after" is the number of reference bases to its left (zero before base 1).
"""

from __future__ import annotations

from itertools import combinations

from .events import MAX_SHIFT, MIN_GAP
from .events import NAMES as KIND_NAMES
from .splits import SPLIT

HPS = ("1", "2", "0")
CATEGORIES = ("exact", "near", "other", "continuous", "skip", "split", "partial", "complex", "unanchored")
# Shorter D operations are mostly noise in long reads. Used for the preview of a window only.
MIN_DELETION = 20
CALLS = ("A", "C", "G", "T", "D", "N", "uncallable", "outside")
EXCLUSIONS = (
    "unmapped_or_no_cigar",
    "secondary",
    "low_mapq",
    "mapq255",
    "duplicate",
    "qcfail",
    "supplementary",
)


def exclusion(read, mapq, exclude_duplicates, exclude_qcfail, exclude_mapq255, split_reads=False):
    """First matching reason wins, with identical precedence before haplotagging.

    Supplementary comes last. Its count is therefore the number of segments
    that split_reads would add to the analysis.
    """
    if read.is_unmapped or not read.cigartuples:
        return "unmapped_or_no_cigar"
    if read.is_secondary:
        return "secondary"
    if read.mapping_quality < mapq:
        return "low_mapq"
    if exclude_mapq255 and read.mapping_quality == 255:
        return "mapq255"
    if exclude_duplicates and read.is_duplicate:
        return "duplicate"
    if exclude_qcfail and read.is_qcfail:
        return "qcfail"
    if read.is_supplementary and not split_reads:
        return "supplementary"
    return None


def mixed_phase_sets(phase_sets):
    """Include unknown PS on tagged reads, but never count the unphased group."""
    return sum(p["ps"] != "—" for p in phase_sets) > 1


def _zero(keys=HPS):
    return dict.fromkeys(keys, 0)


def _classes():
    return _zero(("eligible",) + CATEGORIES)


class EventTable:
    """Do not let thousands of distinct ONT breakpoints exhaust the report."""

    def __init__(self, *fields, limit=1024):
        self.fields, self.limit = fields, limit
        self.data = {}
        self.overflow = 0

    def add(self, hp, *event):
        if event not in self.data:
            if len(self.data) >= self.limit:
                self.overflow += 1
                return
            self.data[event] = _zero()
        self.data[event][str(hp)] += 1

    def rows(self):
        def order(item):
            key, counts = item
            return -sum(counts.values()), tuple(-1 if v is None else v for v in key)

        return [
            dict(zip(self.fields, key), count=sum(counts.values()), by_hp=counts)
            for key, counts in sorted(self.data.items(), key=order)
        ]


def _flanks(read, left, right, anchor):
    """Require contiguous M/= /X either side, even outside the drawing window."""
    if not anchor:
        return True
    before = after = False
    pos = read.reference_start
    run_start = pos
    for op, size in read.cigartuples:
        if op in (0, 7, 8):
            pos += size
            before |= run_start <= left - anchor and pos >= left
            after |= run_start <= right and pos >= right + anchor
        else:
            # I and P consume no reference. Exactly at a breakpoint they
            # separate the apparent flank from the event in CIGAR order.
            if op in (1, 6) and pos in (left, right):
                return False
            if op in (2, 3, SPLIT):
                pos += size
            run_start = pos
        if before and after:
            return True
    return False


def _indels(row, start, end):
    """Deletions that overlap the target, and insertions, without the small ones of ordinary reads.

    Real reads have indels of a few bases in any long interval. They say nothing
    about a target of at least twice MIN_GAP, unless they add up to half of it.
    An aligner can cut a deletion in pieces.
    """
    dels = [(a, b) for a, b in row["full_dels"] if a < end and b > start]
    insertions = row.get("_target_insertions", ())
    if end - start >= 2 * MIN_GAP:
        small = sum(min(b, end) - max(a, start) for a, b in dels if b - a < MIN_GAP)
        small += sum(size for pos, size in insertions if size < MIN_GAP and start <= pos <= end)
        if 2 * small < end - start:
            dels = [(a, b) for a, b in dels if b - a >= MIN_GAP]
            insertions = [(pos, size) for pos, size in insertions if size >= MIN_GAP]
    return dels, [pos for pos, _ in insertions]


def target_class(read, row, start, end, anchor, tolerance):
    """Classify each overlapping alignment once. A D is never inferred from S or N."""
    if read.reference_end <= start or read.reference_start >= end:
        return "outside"
    dels, insertions = _indels(row, start, end)
    skip = any(a < end and b > start for a, b in row["full_skips"])
    splits = [(a, b) for a, b, _ in row["full_splits"] if a < end and b > start]
    if len(dels) + len(splits) > 1 or (skip and (dels or splits)):
        return "complex"
    if skip:
        return "skip"
    if read.reference_start > start or read.reference_end < end:
        return "partial"
    gaps = dels or splits
    if not gaps and any(start < i < end for i in insertions):
        return "complex"
    a, b = gaps[0] if gaps else (start, end)
    if not _flanks(read, a, b, anchor):
        return "unanchored"
    # I consumes no reference. Both boundaries of even a one-base target
    # count, as do the actual D endpoints if shifted outside the target.
    # A failed requested flank check above still takes precedence.
    if any(start <= i <= end or i in (a, b) for i in insertions):
        return "complex"
    if splits:
        return "split"
    if not dels:
        return "continuous"
    difference = max(abs(a - start), abs(b - end))
    if difference == 0:
        return "exact"
    return "near" if difference <= tolerance else "other"


def split_offset(junction, start, end):
    """Smallest boundary error over the placements allowed by shared read bases.

    When both segments align the same h read bases, any split point inside
    them is equivalent. The deletion is h bases longer than the reference gap.
    """
    a, b, unaligned = junction
    shared = max(0, -unaligned)
    return min(max(abs(a - k - start), abs(b + shared - k - end)) for k in range(shared + 1))


def _touches(junction, start, end):
    """Whether any placement of a split deletion overlaps the interval."""
    a, b, unaligned = junction
    shared = max(0, -unaligned)
    return a - shared < end and b + shared > start


def _agreed(kinds):
    """One class for a read with several alignments over the target."""
    kinds = set(kinds) - {"outside"}
    if len(kinds) > 1:
        kinds.discard("partial")  # Another alignment of the same read says more.
    if not kinds:
        return "outside"
    return kinds.pop() if len(kinds) == 1 else "complex"


class Observations:
    """Bounded event histograms, site co-observations and target support."""

    def __init__(self, event, positions, anchor, tolerance, lo, ref, min_clip, min_ins):
        self.anchor, self.tolerance = anchor, tolerance
        self.event = event
        self.interval = (event.first, event.second) if event and event.local else None
        self.positions = positions
        self.probes = {
            pos: dict(
                pos=pos,
                ref=ref[pos - 1 - lo] if ref else None,
                total=_zero(CALLS),
                by_hp={hp: _zero(CALLS) for hp in HPS},
            )
            for pos in positions
        }
        self.pairs = [
            dict(left=a, right=b, both=0, left_only=0, right_only=0, neither=0, bases={})
            for a, b in combinations(sorted(positions), 2)
        ]
        self.outside = 0
        self.by_hp = {hp: _classes() for hp in HPS}
        self.by_ps = {}
        self.split_matches = _zero()
        self.split_by_ps = {}
        self.phase_sets = {}
        self.ps_labels = {}
        self.min_clip = min_clip
        self.min_ins = min_ins
        self.clips = EventTable("after", "length", "side", "strand")
        self.insertions = EventTable("after", "length")
        self.junctions = EventTable("start", "end")
        self.deletions = EventTable("start", "end", limit=8192)
        inserted = event is not None and event.kind == "insertion"
        self.breakpoints = EventTable(*(("after", "length") if inserted else ("start", "end")))
        self.split_junctions = EventTable("start", "end", "unaligned")
        self.rearrangements = EventTable(
            "kind", "contig", "start", "partner", "end", "sides", "length", "unaligned"
        )
        self.qc = dict(
            eligible=0,
            forward=0,
            reverse=0,
            duplicates=0,
            qcfail=0,
            mapq255=0,
            sequence_missing=0,
            quality_missing=0,
        )

    def _phase(self, hp, phase):
        if not hp:
            return "—"
        if phase in (None, "", "."):
            return "?"
        if phase not in self.ps_labels:
            self.ps_labels[phase] = f"P{len(self.ps_labels) + 1}"
        return self.ps_labels[phase]

    def tally(self, row):
        """Histograms of one window, whatever the target."""
        hp = str(row["hp"])
        for a, b in row["full_skips"]:
            self.junctions.add(hp, a + 1, b)
        for a, b in row["full_dels"]:
            if b - a >= MIN_DELETION:
                self.deletions.add(hp, a + 1, b)

    def _boundaries(self, read, row):
        """What the read shows near an event that is not a deletion inside the window."""
        event = self.event
        seen = [j for j in getattr(read, "junctions", ()) if j.kind == event.code]
        if event.kind == "insertion":
            shown = [j.insertion for j in seen] + row["_long"]
            return [(at, size) for at, size in shown if abs(at - event.first) <= MAX_SHIFT]
        if event.kind == "translocation":
            return [j.placement()[:: 1 if j.first.contig == event.contig else -1] for j in seen]
        return [(a + 1, b) for a, b in (j.placement() for j in seen)]

    def _classify(self, read, walked, row, ps):
        """Class of the read, with the boundaries it shows for this kind of event."""
        event, hp = self.event, str(row["hp"])
        if not event.local:
            kind = event.classify(read, self.anchor, self.tolerance)
            return kind, self._boundaries(read, row)
        start, end = self.interval
        kinds = [target_class(part, sub, start, end, self.anchor, self.tolerance) for part, sub in walked]
        joined = [j for j in row["full_splits"] if _touches(j, start, end)]
        loose = [j for j in row["_loose"] if _touches(j, start, end)]
        kind = _agreed(kinds + ["split"] * bool(loose))
        if kind == "split":
            match = any(split_offset(j, start, end) <= self.tolerance for j in joined)
            self.split_matches[hp] += match
            self.split_by_ps.setdefault(ps, _zero())[hp] += match
        return kind, [(a + 1, b) for a, b in row["full_dels"] if a < end and b > start]

    def observe(self, read, walked, row, phase):
        hp = str(row["hp"])
        ps = self._phase(row["hp"], phase)
        row.update(ps=ps, mapq=read.mapping_quality, reverse=read.is_reverse, target_class=None)
        if ps not in self.phase_sets:
            self.phase_sets[ps] = dict(ps=ps, available=_zero(), shown=_zero())
            if isinstance(phase, tuple):  # Two contigs never share a block.
                self.phase_sets[ps]["contig"] = phase[0]
        self.phase_sets[ps]["available"][hp] += 1
        self.qc["eligible"] += 1
        self.qc["reverse" if read.is_reverse else "forward"] += 1
        self.qc["duplicates"] += read.is_duplicate
        self.qc["qcfail"] += read.is_qcfail
        self.qc["mapq255"] += read.mapping_quality == 255
        self.qc["sequence_missing"] += not read.query_length
        self.qc["quality_missing"] += read.query_qualities is None
        self.tally(row)
        for a, b, unaligned in row["full_splits"]:
            self.split_junctions.add(hp, a + 1, b, unaligned)
        for j in getattr(read, "loose", ()):
            if j.kind == "DEL" and j.first.contig == j.second.contig:
                continue  # Already among the split junctions.
            self._rearranged(hp, j)
            if j.kind != "INS":  # Already among the insertions.
                a, b = j.placement()
                row["_joined"].append((j.kind, a, b, j.first.side + j.second.side))

        if self.event:
            kind, shown = self._classify(read, walked, row, ps)
            row["target_class"] = kind
            if kind == "outside":
                self.outside += 1
            else:
                if ps not in self.by_ps:
                    self.by_ps[ps] = {h: _classes() for h in HPS}
                for group in (self.by_hp[hp], self.by_ps[ps][hp]):
                    group["eligible"] += 1
                    group[kind] += 1
                for event in shown:
                    self.breakpoints.add(hp, *event)

        calls = row["probe_calls"]
        for position, probe in self.probes.items():
            code = calls[position]
            probe["total"][code] += 1
            probe["by_hp"][hp][code] += 1
        for pair in self.pairs:
            a, b = calls[pair["left"]], calls[pair["right"]]
            left = a in ("A", "C", "G", "T")
            right = b in ("A", "C", "G", "T")
            if left and right:
                pair["both"] += 1
                pair["bases"][a + b] = pair["bases"].get(a + b, 0) + 1
            else:
                pair["left_only" if left else "right_only" if right else "neither"] += 1

    def _rearranged(self, hp, junction):
        first, second = junction.first, junction.second
        a, b = junction.placement()
        if junction.kind == "INS":
            a, length = junction.insertion
            b = a
        elif junction.kind == "BND":
            length = None
        else:
            a, length = min(a + 1, b), b - a
        self.rearrangements.add(
            hp,
            KIND_NAMES[junction.kind],
            first.contig,
            a,
            second.contig,
            b,
            first.side + second.side,
            length,
            junction.unaligned,
        )

    def finish(self, rows):
        for row in rows:
            self.phase_sets[row["ps"]]["shown"][str(row["hp"])] += 1
        order = [*self.ps_labels.values(), "?", "—"]
        phase_sets = [self.phase_sets[k] for k in order if k in self.phase_sets]
        if len(phase_sets) > 1:
            rank = {label: i for i, label in enumerate(order)}
            rows.sort(key=lambda r: rank[r["ps"]])  # stable within PS, preserves HP order
        target = None
        if self.event:
            total = {k: sum(block[k] for block in self.by_hp.values()) for k in _classes()}
            shown = {hp: _classes() for hp in HPS}
            for row in rows:
                if row["target_class"] != "outside":
                    block = shown[str(row["hp"])]
                    block["eligible"] += 1
                    block[row["target_class"]] += 1
            target = dict(
                self.event.describe(),
                anchor=self.anchor,
                tolerance=self.tolerance,
                by_hp=self.by_hp,
                by_ps=self.by_ps,
                total=total,
                outside=self.outside,
                shown_by_hp=shown,
                breakpoints=self.breakpoints.rows(),
                split_matches=self.split_matches,
                split_matches_by_ps={ps: self.split_by_ps.get(ps, _zero()) for ps in self.by_ps},
            )
        omitted = {
            name: getattr(self, name).overflow
            for name in (
                "clips",
                "insertions",
                "junctions",
                "breakpoints",
                "split_junctions",
                "rearrangements",
            )
            if getattr(self, name).overflow
        }
        return dict(
            target=target,
            phase_sets=phase_sets,
            probes=list(self.probes.values()),
            pairs=self.pairs,
            qc=self.qc,
            clips=self.clips.rows(),
            insertions=self.insertions.rows(),
            junctions=self.junctions.rows(),
            split_junctions=self.split_junctions.rows(),
            rearrangements=self.rearrangements.rows(),
            omitted_events=omitted,
        )
