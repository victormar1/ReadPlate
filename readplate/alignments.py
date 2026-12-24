"""Local, single-window pileup. Input coordinates are 1-based inclusive.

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
from .inspection import InspectionRows, SamplingAudit
from .messages import tr
from .observations import EXCLUSIONS, Observations, exclusion, mixed_phase_sets
from .settings import MAX_HP_ROWS, MAX_UNASSIGNED_ROWS, all_rows_fit, analysis_positions
from .splits import SPLIT, breakpoints, chains, identity

_GROUPS = (1, 2, 0)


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


def _walk(read, hp, lo, hi, depth_delta, ref, counts, min_baseq, clip_size, ins_size, obs):
    probes = dict.fromkeys(obs.positions, "outside")
    row = dict(
        hp=hp,
        blocks=[],
        dels=[],
        skips=[],
        clips=[],
        ins=[],
        mm=[],
        full_dels=[],
        full_skips=[],
        splits=[],
        full_splits=[],
        probe_calls=probes,
    )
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
                row.setdefault("_target_insertions", []).append(pos)
            if size >= obs.min_ins and lo <= pos <= hi:
                obs.insertions.add(hp, pos, size)
                row.setdefault("_insertions", []).append((pos, size))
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
                    row.setdefault("_soft", []).append((pos, size, side))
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
    inspection: InspectionRows | None = None,
) -> dict:
    """Count all eligible primary alignments and sample independently per HP.

    With split_reads, eligible supplementary records also count. Colinear
    segments of one read share a single row and a single count.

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
    target, positions = analysis_positions(deletion, probes, start, end)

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
    lo, hi = start - 1, end
    first_ps, multiple_ps = None, False
    missing_ps = invalid_hp = missing_id = missing_bases = unavailable_mapq = 0
    samples, groups = set(), set()
    unknown_sample = segments = joined = 0
    omitted_ends = []
    with open_alignment(bam, fasta) as source:
        if contig not in source.references:
            raise ValueError(
                tr("Contig absent from alignment file. Check the exact name, including any chr prefix.")
            )
        length = source.get_reference_length(contig)
        if hi > length:
            raise ValueError(tr("The requested end exceeds the contig length ({} bp).", length))
        ref = _reference(fasta, contig, length, lo, hi) if fasta is not None else None
        if mismatches and ref is None:
            warnings.append(tr("Without FASTA, base differences are hidden."))
        obs = Observations(target, positions, anchor, tolerance, lo, ref, min_clip, min_ins)
        counts = {b: [0] * (hi - lo) for b in "ACGT"} if ref is not None and mismatches else {}
        depth_delta = {hp: [0] * (hi - lo + 1) for hp in _GROUPS}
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
        if split_reads:
            linked = {
                identity(read, group_of(read))
                for read in source.fetch(contig, lo, hi)
                if read.is_supplementary and not reason_for(read)
            }

        def eligible():
            nonlocal unknown_sample, segments, joined
            split = []
            for ordinal, read in enumerate(source.fetch(contig, lo, hi)):
                reason = reason_for(read)
                if reason:
                    excluded[reason] += 1
                    if reason == "supplementary":
                        omitted_ends.extend(breakpoints(read, lo, hi))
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
            for ordinal, read, size in chains(split):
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
                    if first_ps is None:
                        first_ps = ps
                    elif ps != first_ps:
                        multiple_ps = True
                else:
                    missing_ps += 1
            available[str(hp)] += 1
            unavailable_mapq += read.mapping_quality == 255
            missing_id += not read.query_name or read.query_name == "*"
            if (counts or positions) and (
                not read.query_length or (min_baseq and read.query_qualities is None)
            ):
                missing_bases += 1
            row = _walk(
                read,
                hp,
                lo,
                hi,
                depth_delta[hp],
                ref,
                counts,
                min_baseq,
                min_clip if clips else None,
                min_ins if insertions else None,
                obs,
            )
            obs.observe(read, row, ps)
            audit.observe(row)
            pool = pools[hp]
            rank = _rank(read, rg, seed, ordinal)
            if inspection is not None or len(pool) < cap[hp] or (pool and rank > pool[0][:2]):
                row.update(
                    index=sum(available.values()),
                    start=read.reference_start + 1,
                    end=read.reference_end,
                    cigar=read.cigarstring,
                )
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
    sites = _sites(ref, counts, lo, min_depth, min_alt, min_fraction) if counts else []
    keep = {s["pos0"] for s in sites}
    rows, shown = [], {}
    for hp in _GROUPS:
        selected = sorted(pools[hp], reverse=True)[: cap[hp]]
        shown[str(hp)] = len(selected)
        for _, _, row in selected:
            row["mm"] = [mm for mm in row["mm"] if mm[0] in keep]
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
    )
    for i, row in enumerate(rows, 1):
        row.pop("_soft", None)
        row.pop("_insertions", None)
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
    if target and not analysis["target"]["total"]["eligible"]:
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
    coverage_hp = {str(hp): list(accumulate(delta[:-1])) for hp, delta in depth_delta.items()}
    coverage = list(map(sum, zip(*coverage_hp.values())))
    if not any(coverage):
        warnings.append(tr("No aligned bases in this window. Check deletions and reference skips."))
    return dict(
        coverage=coverage,
        coverage_hp=coverage_hp,
        analysis=analysis,
        sampling_tsv=audit.table,
        available=available,
        shown=shown,
        rows=rows,
        sites=sites,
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
