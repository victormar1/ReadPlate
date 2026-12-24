"""Local pileup of one window, or of two linked ones. Input coordinates are 1-based inclusive.

Internally and in drawing data, intervals are absolute 0-based half-open.
An insertion is attached to a boundary between bases, not a reference base.
"""

from __future__ import annotations

import hashlib
import heapq
from itertools import accumulate
from pathlib import Path

import pysam

from .cram import open_alignment
from .events import MIN_GAP, NEED_SEGMENTS
from .inspection import InspectionRows, SamplingAudit
from .messages import tr
from .observations import EXCLUSIONS, Observations, exclusion, mixed_phase_sets
from .settings import (
    MAX_HP_ROWS,
    MAX_UNASSIGNED_ROWS,
    all_rows_fit,
    analysis_positions,
    partner_window,
)
from .splits import SPLIT, breakpoints, identity, linked_reads, parts_of

_GROUPS = (1, 2, 0)
# Drawn per part, and counted per read.
_DRAWN = ("blocks", "dels", "skips", "splits", "clips", "ins", "mm")
_COUNTED = ("full_dels", "full_skips", "full_splits", "_soft", "_insertions", "_long", "_loose", "_joined")


class _Window:
    """Depth, base counts and event histograms of one reference interval."""

    def __init__(self, contig, lo, hi, ref, mismatches, observations):
        self.contig, self.lo, self.hi, self.ref, self.obs = contig, lo, hi, ref, observations
        self.counts = {b: [0] * (hi - lo) for b in "ACGT"} if ref is not None and mismatches else {}
        self.depth_delta = {hp: [0] * (hi - lo + 1) for hp in _GROUPS}

    def holds(self, contig, start, end):
        return contig == self.contig and start < self.hi and end > self.lo

    def coverage(self):
        by_hp = {str(hp): list(accumulate(delta[:-1])) for hp, delta in self.depth_delta.items()}
        return list(map(sum, zip(*by_hp.values()))), by_hp


def _reference(fasta, contig, length, lo, hi):
    index = Path(str(fasta) + ".fai")
    if not index.is_file():
        raise ValueError(tr("FASTA index (.fai) missing."))
    with pysam.FastaFile(str(fasta), filepath_index=str(index)) as ref:
        if contig not in ref.references:
            raise ValueError(tr("The selected contig is absent from the FASTA."))
        if ref.get_reference_length(contig) != length:
            raise ValueError(tr("Contig lengths differ between the FASTA and the alignment file."))
        sequence = ref.fetch(contig, lo, hi).upper()
    if len(sequence) != hi - lo:
        raise ValueError(tr("Incomplete FASTA sequence for this window."))
    return sequence


def _rank(read, rg, seed, ordinal):
    # Keep the smallest digests. Never use coordinates, span, CIGAR or bases
    # to choose or order reads. The ordinal breaks ties between identical IDs.
    name = read.query_name
    if not name or name == "*":
        name = f"\0{ordinal}"
    key = f"{seed}\0{rg}\0{name}\0{read.flag & 192}"
    return -int.from_bytes(hashlib.sha256(key.encode()).digest(), "big"), -ordinal


def _row(hp, positions=()):
    row = {name: [] for name in (*_DRAWN, *_COUNTED)}
    row.update(hp=hp, probe_calls=dict.fromkeys(positions, "outside"))
    return row


def _walk(read, hp, window, min_baseq, clip_size, ins_size):
    lo, hi, ref, counts, obs = window.lo, window.hi, window.ref, window.counts, window.obs
    depth_delta = window.depth_delta[hp]
    row = _row(hp, obs.positions)
    probes = row["probe_calls"]
    pos = read.reference_start
    query = crossed = 0
    seq = read.query_sequence if counts or probes else None
    qual = read.query_qualities if seq and min_baseq else None
    # SAM stores reverse-strand SEQ and QUAL in alignment orientation already.
    cigar = read.cigartuples
    last = len(cigar) - 1
    for i_op, (op, size) in enumerate(cigar):
        if size <= 0 or (op == 5 and i_op not in (0, last)):
            raise ValueError(tr("Invalid CIGAR length or clipping order."))
        if op in (0, 7, 8):  # M, =, X
            a, b = max(pos, lo), min(pos + size, hi)
            if a < b:
                row["blocks"].append([a, b])
                depth_delta[a - lo] += 1
                depth_delta[b - lo] -= 1
                if probes:
                    for probe in probes:
                        if a < probe <= b:
                            q = query + probe - 1 - pos
                            call = "uncallable"
                            if seq and (not min_baseq or (qual is not None and qual[q] >= min_baseq)):
                                base = seq[q]
                                if base == "=" and ref:
                                    base = ref[probe - 1 - lo]
                                if base in "ACGT":
                                    call = base
                            probes[probe] = call
                if counts and seq and (not min_baseq or qual is not None):
                    q = query + a - pos
                    for i in range(a - lo, b - lo):
                        if qual is None or qual[q] >= min_baseq:
                            base = ref[i] if seq[q] == "=" else seq[q]
                            if base in counts:
                                counts[base][i] += 1
                                if base != ref[i]:
                                    row["mm"].append([lo + i, base])
                        q += 1
            pos += size
            query += size
        elif op in (2, 3):  # D and N both consume reference, with distinct meanings.
            a, b = max(pos, lo), min(pos + size, hi)
            if a < b:
                row["dels" if op == 2 else "skips"].append([a, b])
                row["full_dels" if op == 2 else "full_skips"].append([pos, pos + size])
                for probe in probes:
                    if a < probe <= b:
                        probes[probe] = "D" if op == 2 else "N"
            pos += size
        elif op == SPLIT:  # Between two records of one read. No aligned or deleted base.
            a, b = max(pos, lo), min(pos + size, hi)
            if a < b:
                row["splits"].append([a, b])
                row["full_splits"].append([pos, pos + size, read.unaligned[crossed]])
            crossed += 1
            pos += size
        elif op == 1:  # I
            # A D may extend beyond the window. Keep even sub-threshold I
            # boundaries until its actual breakpoints have been classified.
            if obs.interval:
                row.setdefault("_target_insertions", []).append((pos, size))
            if lo <= pos <= hi:
                if size >= obs.min_ins:
                    obs.insertions.add(hp, pos, size)
                    row["_insertions"].append((pos, size))
                if size >= MIN_GAP:
                    row["_long"].append((pos, size))
            if ins_size and size >= ins_size and lo <= pos <= hi:
                row["ins"].append([pos, size])
            query += size
        elif op == 4:  # S. Project length from the boundary, even next to H.
            # Validate the actual operation order, independently of the display
            # threshold. Insertions do not move pos and can hide an internal S.
            left = i_op == 0 or (i_op == 1 and cigar[0][0] == 5)
            right = i_op == last or (i_op == last - 1 and cigar[-1][0] == 5)
            if not (left or right):
                raise ValueError(tr("Invalid internal soft clip in CIGAR."))
            if size >= obs.min_clip:
                if left:
                    a, b = max(lo, pos - size), min(hi, pos)
                    side = "left"
                else:
                    a, b = max(lo, pos), min(hi, pos + size)
                    side = "right"
                if lo <= pos <= hi:
                    obs.clips.add(hp, pos, size, side, "-" if read.is_reverse else "+")
                # Outward-facing clips at the window edges are observed but
                # have no drawable extent, even with clip markers enabled.
                if a < b:
                    row["_soft"].append((pos, size, side))
                    if clip_size:
                        row["clips"].append([a, b])
            query += size
        elif op not in (5, 6):  # H, P consume neither sequence.
            raise ValueError(tr("Unsupported CIGAR operation."))
    # HTSlib assigns a one-base span to zero-reference records for indexing.
    # It must never become evidence of a continuous alignment over that base.
    if pos == read.reference_start:
        raise ValueError(tr("The alignment CIGAR consumes no reference bases."))
    return row


def _same_call(first, second):
    """One call per read. Two copies of a base must agree."""
    if "outside" in (first, second):
        return second if first == "outside" else first
    return first if first == second else "uncallable"


def _trace(read, hp, window, min_baseq, clip_size, ins_size):
    """Geometry of one read in one window, as a single row whatever its number of segments."""
    walked = []
    for part in parts_of(read):
        chain = part.chain
        if window.holds(chain.reference_name, chain.reference_start, chain.reference_end):
            walked.append((part, _walk(chain, hp, window, min_baseq, clip_size, ins_size)))
    lo, hi = window.lo, window.hi
    if getattr(read, "parts", None) is None and walked:
        ((_, row),) = walked
        layers = [row]
    else:
        row, layers = _row(hp, window.obs.positions), []
        for part, sub in walked:
            for name in (*_DRAWN, *_COUNTED):
                row[name].extend(sub[name])
            for position, call in sub["probe_calls"].items():
                row["probe_calls"][position] = _same_call(row["probe_calls"][position], call)
            layer = {name: sub[name] for name in _DRAWN}
            if part.link and part.link[0] < hi and part.link[1] > lo:
                # Shown like a split link, but never counted as a deletion.
                layer["splits"] = [*sub["splits"], [max(lo, part.link[0]), min(hi, part.link[1])]]
            layer.update(
                inverted=part.inverted,
                lane=part.lane,
                lanes=part.lanes,
                joins=[[pos, side] for pos, side in part.joins if lo <= pos <= hi],
            )
            layers.append(layer)
        row["layers"] = layers
    for junction in getattr(read, "loose", ()):
        first, second = junction.first, junction.second
        if first.contig != window.contig:
            continue
        if junction.kind == "DEL" and second.contig == first.contig:
            if first.pos < hi and second.pos > lo:
                row["_loose"].append((first.pos, second.pos, junction.unaligned))
                row["full_splits"].append([first.pos, second.pos, junction.unaligned])
        elif junction.kind == "INS":
            pos, size = junction.insertion
            if lo <= pos <= hi and size >= window.obs.min_ins:
                window.obs.insertions.add(hp, pos, size)
                row["_insertions"].append((pos, size))
            if ins_size and size >= ins_size and lo <= pos <= hi:
                row["ins"].append([pos, size])
                for layer in layers:
                    if layer is not row and any(a <= pos <= b for a, b in layer["blocks"]):
                        layer["ins"].append([pos, size])
                        break
    return row, [(part.chain, sub) for part, sub in walked]


def _sites(ref, counts, lo, min_depth, min_alt, min_fraction):
    sites = []
    for i, rb in enumerate(ref):
        if rb not in counts:
            continue
        depth = sum(values[i] for values in counts.values())
        alt = depth - counts[rb][i]
        if alt and depth >= min_depth and alt >= min_alt and alt / depth >= min_fraction:
            sites.append(dict(pos0=lo + i, ref=rb, counts={b: v[i] for b, v in counts.items()}))
    return sites


def extract(
    bam: Path,
    contig: str,
    start: int,
    end: int,
    *,
    fasta: Path | None = None,
    mapq: int = 20,
    per_hp: int = 45,
    unphased: int | None = None,
    seed: int = 0,
    min_depth: int = 20,
    min_alt: int = 5,
    min_fraction: float = 0.10,
    min_baseq: int = 0,
    min_clip: int = 30,
    min_ins: int = 5,
    mismatches: bool = True,
    clips: bool = True,
    insertions: bool = True,
    deletion: str = "",
    anchor: int = 0,
    tolerance: int = 0,
    probes: str = "",
    exclude_duplicates: bool = False,
    exclude_qcfail: bool = False,
    exclude_mapq255: bool = False,
    split_reads: bool = False,
    all_reads: bool = False,
    inversion: str = "",
    duplication: str = "",
    insertion: str = "",
    translocation: str = "",
    partner: str = "",
    inspection: InspectionRows | None = None,
) -> dict:
    """Count all eligible primary alignments and sample independently per HP.

    With split_reads, eligible supplementary records also count. All segments
    of one read share a single row and a single count. A partner adds a second
    window, where the same reads keep the same rows.

    Coverage is unfiltered by base quality. Mismatch thresholds apply to
    callable A/C/G/T bases only, using combined non-reference support.
    Explicit inspection collects additional geometry under a separate limit.
    """
    ints = (
        start,
        end,
        mapq,
        per_hp,
        seed,
        min_depth,
        min_alt,
        min_baseq,
        min_clip,
        min_ins,
        anchor,
        tolerance,
    )
    if any(type(x) is not int for x in ints):
        raise ValueError(tr("Coordinates, thresholds and counts must be integers."))
    for name, value in (
        ("mismatches", mismatches),
        ("clips", clips),
        ("insertions", insertions),
        ("exclude_duplicates", exclude_duplicates),
        ("exclude_qcfail", exclude_qcfail),
        ("exclude_mapq255", exclude_mapq255),
        ("split_reads", split_reads),
        ("all_reads", all_reads),
    ):
        if type(value) is not bool:
            raise ValueError(tr("Invalid type for {}.", name))
    if not isinstance(contig, str) or not contig or start < 1 or end < start:
        raise ValueError(tr("Invalid region. Use 1-based inclusive coordinates."))
    if end - start + 1 > 100_000:
        raise ValueError(tr("Window too wide. Select at most 100,000 bp per panel."))
    if not 1 <= per_hp <= MAX_HP_ROWS or (
        unphased is not None and (type(unphased) is not int or not 0 <= unphased <= MAX_UNASSIGNED_ROWS)
    ):
        raise ValueError(tr("Invalid display limits."))
    if not 0 <= mapq <= 255 or not 0 <= min_baseq <= 254:
        raise ValueError(tr("MAPQ or base quality out of range."))
    if min(min_depth, min_alt) < 0 or min(min_clip, min_ins) < 1:
        raise ValueError(tr("Invalid depth, support or length thresholds."))
    if type(min_fraction) not in (int, float) or not 0 <= min_fraction <= 1:
        raise ValueError(tr("Non-reference fraction must be between 0 and 1."))
    if not (0 <= anchor <= 100_000 and 0 <= tolerance <= 100_000):
        raise ValueError(tr("Anchor and tolerance must be between 0 and 100,000 bp."))
    marks = dict(
        deletion=deletion,
        inversion=inversion,
        duplication=duplication,
        insertion=insertion,
        translocation=translocation,
    )
    region = contig, start, end
    second = partner_window(partner, region)
    event, positions = analysis_positions(marks, probes, region, second)
    if not split_reads and (second or (event and event.kind in NEED_SEGMENTS)):
        raise ValueError(tr("This event needs the supplementary alignments. Enable split reads."))

    # Keep enough unphased candidates for either automatic limit until the
    # number of eligible HP records is known, even if per_hp is very small.
    if all_reads:
        per_hp, unphased = MAX_HP_ROWS, MAX_UNASSIGNED_ROWS
    cap = {1: per_hp, 2: per_hp, 0: max(10, 2 * per_hp) if unphased is None else unphased}
    pools = {h: [] for h in _GROUPS}
    available = {str(h): 0 for h in _GROUPS}
    audit = SamplingAudit()
    excluded = dict.fromkeys(EXCLUSIONS, 0)
    warnings = []
    first_ps, multiple_ps = None, False
    missing_ps = invalid_hp = missing_id = missing_bases = unavailable_mapq = 0
    samples, groups = set(), set()
    unknown_sample = segments = joined = 0
    omitted_ends = []
    with open_alignment(bam, fasta) as source:
        if mismatches and fasta is None:
            warnings.append(tr("Without FASTA, base differences are hidden."))
        windows = []
        for name, first, last in (region, *([second] if second else [])):
            if name not in source.references:
                raise ValueError(
                    tr("Contig absent from alignment file. Check the exact name, including any chr prefix.")
                )
            length = source.get_reference_length(name)
            if last > length:
                raise ValueError(tr("The requested end exceeds the contig length ({} bp).", length))
            ref = _reference(fasta, name, length, first - 1, last) if fasta is not None else None
            main = not windows
            obs = Observations(
                event if main else None,
                positions if main else (),
                anchor,
                tolerance,
                first - 1,
                ref,
                min_clip,
                min_ins,
            )
            windows.append(_Window(name, first - 1, last, ref, mismatches, obs))
        window = windows[0]
        obs = window.obs
        # The same HP and PS values on two contigs describe unrelated blocks.
        unrelated = len({w.contig for w in windows}) > 1
        # A conflicting duplicate read-group ID must not silently overwrite
        # the previous sample and make a mixed window look single-sample.
        rg_samples = {}
        for group in source.header.to_dict().get("RG", []):
            names = rg_samples.setdefault(group["ID"], set())
            if group.get("SM"):
                names.add(group["SM"])

        def group_of(read):
            return str(read.get_tag("RG")) if read.has_tag("RG") else ""

        def reason_for(read):
            return exclusion(read, mapq, exclude_duplicates, exclude_qcfail, exclude_mapq255, split_reads)

        # Some tools drop the SA tag. The names of the supplementary records are
        # the only reliable link, so they are collected before the main pass.
        linked = set()

        def overlapping():
            """Every record once, even if it overlaps both windows."""
            for i, w in enumerate(windows):
                for read in source.fetch(w.contig, w.lo, w.hi):
                    if i and windows[0].holds(
                        read.reference_name, read.reference_start, read.reference_end
                    ):
                        continue
                    yield read

        if split_reads:
            linked = {
                identity(read, group_of(read))
                for read in overlapping()
                if read.is_supplementary and not reason_for(read)
            }

        def eligible():
            nonlocal unknown_sample, segments, joined
            split = []
            for ordinal, read in enumerate(overlapping()):
                reason = reason_for(read)
                if reason:
                    excluded[reason] += 1
                    if reason == "supplementary":
                        omitted_ends.extend(breakpoints(read, start - 1, end))
                    continue
                rg = group_of(read)
                if rg in rg_samples:
                    groups.add(rg)
                if rg_samples.get(rg):
                    samples.update(rg_samples[rg])
                    if len(samples) > 1:
                        raise ValueError(
                            tr("Multiple samples (SM) in this window. Split the file by sample.")
                        )
                else:
                    unknown_sample += 1
                if read.is_supplementary or (linked and identity(read, rg) in linked):
                    segments += read.is_supplementary
                    split.append((ordinal, read, rg))
                else:
                    yield ordinal, read, rg
            for ordinal, read, size in linked_reads(split):
                joined += size > 0
                yield ordinal, read, group_of(read)

        for ordinal, read, rg in eligible():
            hp = read.get_tag("HP") if read.has_tag("HP") else 0
            if type(hp) is not int or hp not in _GROUPS:
                invalid_hp += 1
                hp = 0
            ps = None
            if hp:
                tag = read.get_tag("PS") if read.has_tag("PS") else None
                if type(tag) in (str, int) and tag not in ("", "."):
                    ps = tag
                else:
                    missing_ps += 1
                if unrelated:
                    ps = read.reference_name, ps
                if ps is not None:
                    if first_ps is None:
                        first_ps = ps
                    elif ps != first_ps:
                        multiple_ps = True
            available[str(hp)] += 1
            unavailable_mapq += read.mapping_quality == 255
            missing_id += not read.query_name or read.query_name == "*"
            if (window.counts or positions) and (
                not read.query_length or (min_baseq and read.query_qualities is None)
            ):
                missing_bases += 1
            marks = min_baseq, min_clip if clips else None, min_ins if insertions else None
            row, walked = _trace(read, hp, window, *marks)
            if second:
                other, _ = _trace(read, hp, windows[1], *marks)
                windows[1].obs.tally(other)
                # A deletion between the windows belongs to the read, not to each of them.
                other["full_splits"] = [x for x in other["full_splits"] if x not in row["full_splits"]]
                row["partner"] = other
            obs.observe(read, walked, row, ps)
            audit.observe(row)
            pool = pools[hp]
            rank = _rank(read, rg, seed, ordinal)
            if inspection is not None or len(pool) < cap[hp] or (pool and rank > pool[0][:2]):
                parts = [part.chain for part in parts_of(read)]
                near = [c for c in parts if c.reference_name == contig] or parts
                row.update(
                    index=sum(available.values()),
                    start=min(c.reference_start for c in near) + 1,
                    end=max(c.reference_end for c in near),
                    cigar=read.cigarstring,
                )
                if second:
                    row["contig"] = near[0].reference_name
                if inspection is not None:
                    inspection.add(row, rank, read)
            entry = (*rank, row)
            if len(pool) < cap[hp]:
                heapq.heappush(pool, entry)
            else:
                heapq.heappushpop(pool, entry)

    if not sum(available.values()):
        raise ValueError(tr("No eligible primary alignment in this window (MAPQ ≥ {}).", mapq))
    if all_reads and not all_rows_fit(available):
        raise ValueError(
            tr(
                "All reads would exceed 500 rows per HP or 1,000 unassigned rows. Narrow the window or turn off --all-reads and inspect the omitted rows.",
            )
        )
    if unphased is None:
        cap[0] = 10 if available["1"] + available["2"] >= 20 else 2 * per_hp
    for w in windows:
        w.sites = _sites(w.ref, w.counts, w.lo, min_depth, min_alt, min_fraction) if w.counts else []
        w.keep = {s["pos0"] for s in w.sites}
    rows, shown = [], {}
    for hp in _GROUPS:
        selected = sorted(pools[hp], reverse=True)[: cap[hp]]
        shown[str(hp)] = len(selected)
        for _, _, row in selected:
            for w, traced in zip(windows, (row, row.get("partner"))):
                for layer in (traced, *traced.get("layers", ())):
                    layer["mm"] = [mm for mm in layer["mm"] if mm[0] in w.keep]
            rows.append(row)
    if not rows:
        raise ValueError(tr("No reads to display. Raise the unphased read limit."))

    analysis = obs.finish(rows)
    phase_sets = analysis["phase_sets"]
    analysis["sampling"] = audit.finish(
        rows,
        available,
        shown,
        analysis["target"],
        phase_sets=phase_sets if mixed_phase_sets(phase_sets) else None,
        linked=second is not None,
    )
    for i, row in enumerate(rows, 1):
        for traced in (row, row.get("partner", {})):
            for name in [name for name in traced if name.startswith("_")]:
                del traced[name]
        row.update(shown=True, display_index=i)
    sampling = analysis["sampling"]
    sampling["can_show_all"] = all_rows_fit(available)
    if sampling["omitted_count"]:
        warnings.append(
            tr(
                "At least one group lost every row showing a pattern. Depth and counts include all eligible rows."
            )
        )
    if sampling["incomplete"]:
        warnings.append(tr("Sampling audit limited to 4,096 distinct event signatures."))
    if analysis["omitted_events"]:
        warnings.append(tr("Histograms are limited to 1,024 distinct pairs per type. See omitted_events."))
    if event and not analysis["target"]["total"]["eligible"]:
        warnings.append(tr("No eligible alignment overlaps the target."))
    if multiple_ps:
        warnings.append(tr("Multiple phase sets (PS). HP1 and HP2 can switch between blocks."))
    if missing_ps:
        warnings.append(tr("{} HP alignments have no PS. Phase continuity is unknown.", missing_ps))
    if invalid_hp:
        warnings.append(tr("{} unrecognized HP tags were classified as unphased.", invalid_hp))
    if unknown_sample and (samples or len(rg_samples) > 1):
        warnings.append(tr("Unknown sample for some reads. Check read groups (RG)."))
    if unavailable_mapq:
        warnings.append(
            tr("{} alignments with MAPQ 255 (quality unavailable) were included.", unavailable_mapq)
        )
    if missing_id:
        warnings.append(tr("Unnamed reads were encountered. Their selection depends on file order."))
    if missing_bases:
        warnings.append(
            tr(
                "{} reads excluded from base comparisons due to missing sequence or required quality.",
                missing_bases,
            )
        )
    (coverage, coverage_hp), *linked_depth = [w.coverage() for w in windows]
    if not any(coverage):
        warnings.append(tr("No aligned bases in this window. Check deletions and reference skips."))
    result = {}
    if second:
        ((depth, depth_hp),) = linked_depth
        w = windows[1]
        result["partner"] = dict(
            region=f"{w.contig}:{w.lo + 1}-{w.hi}",
            coverage=depth,
            coverage_hp=depth_hp,
            sites=w.sites,
            clips=w.obs.clips.rows(),
            insertions=w.obs.insertions.rows(),
            junctions=w.obs.junctions.rows(),
            deletions=w.obs.deletions.rows(),
        )
        if not any(depth):
            warnings.append(tr("No aligned bases in the linked window."))
    return dict(
        result,
        coverage=coverage,
        coverage_hp=coverage_hp,
        analysis=analysis,
        sampling_tsv=audit.table,
        available=available,
        shown=shown,
        rows=rows,
        sites=window.sites,
        warnings=warnings,
        excluded=excluded,
        supplementary=dict(
            included=split_reads,
            eligible=segments if split_reads else excluded["supplementary"],
            joined=joined,
        ),
        omitted_ends=omitted_ends,
        deletions=obs.deletions.rows(),
        multiple_ps=multiple_ps,
        missing_ps=missing_ps,
        read_groups=len(groups),
        samples=len(samples),
        unknown_sample=unknown_sample,
    )
