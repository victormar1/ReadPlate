"""Short answers for the command line and for AI assistants. Nothing here draws or saves a file."""

from __future__ import annotations

import shlex
from collections import Counter

from .cram import is_cram, open_alignment
from .events import NEED_SEGMENTS
from .inspection import MAX_ROWS
from .links import grouped, observed
from .observations import mixed_phase_sets, split_offset
from .settings import Settings, region_parts
from .sidecars import sidecars
from .sources import alignment_header, input_file

WIDEST = 100_000  # Bases in one window.
GROUPS = (("1", "HP1"), ("2", "HP2"), ("0", "unassigned"))
# Length of chromosome 1. Coordinates from another assembly would point elsewhere.
ASSEMBLIES = {
    248956422: "GRCh38",
    249250621: "GRCh37",
    248387328: "T2T-CHM13v2.0",
    195154279: "GRCm39",
    195471971: "GRCm38",
}


def named(counts):
    return {name: counts[key] for key, name in GROUPS}


def _blocks(analysis):
    return sum(block["ps"] != "—" for block in analysis["phase_sets"])


def _sampling(pile):
    """Keep enough evidence for the next action without returning individual reads."""
    audit = pile["analysis"]["sampling"]
    action = None
    if audit["subsampled"]:
        if audit["can_show_all"]:
            action = "render_all"
        elif sum(pile["available"].values()) > MAX_ROWS:
            action = "narrow_window"
        else:
            action = "inspect_rows"
    examples = [f for f in audit["flags"] if f["reason"] == "omitted"][:3]
    return dict(
        subsampled=audit["subsampled"],
        omitted=audit["omitted_count"],
        singletons=audit["singleton_count"],
        omitted_by_kind=audit["omitted_by_kind"],
        examples=examples,
        incomplete=audit["incomplete"],
        details_truncated=audit["truncated"],
        next_step=action,
        replace_row_limits_with=["--all-reads"] if action == "render_all" else [],
    )


def summary(stats, settings=None):
    """The counts to report, taken before sampling. The full report keeps every class."""
    analysis = stats["analysis"]
    result = dict(
        region=stats["region"],
        eligible=named(stats["available"]),
        shown=named(stats["shown"]),
        phase_sets=_blocks(analysis),
        excluded={reason: count for reason, count in stats["excluded"].items() if count},
        target=None,
        sampling_alerts=analysis["sampling"]["flag_count"],
        sampling=dict(_sampling(stats), table="sampling.tsv"),
        warnings=stats["warnings"],
    )
    if linked := stats.get("partner"):
        result["partner"] = linked["region"]
    target = analysis["target"]
    if target:
        result["target"] = _marked(target, region_parts(stats["region"])[0])
        kind = result["target"]["kind"]
        rows = [(name, target["by_hp"][key], target["split_matches"][key]) for key, name in GROUPS]
        if mixed_phase_sets(analysis["phase_sets"]):
            # HP labels can switch between blocks. Adding them up per label means nothing.
            rows = [("all", target["total"], sum(target["split_matches"].values()))]
            result["target"]["phase_sets"] = [
                dict(
                    phase_set=block["ps"],
                    **({"contig": block["contig"]} if "contig" in block else {}),
                    **{
                        name: _counts(kind, target["by_ps"][block["ps"]][hp], joined[hp])
                        for hp, name in GROUPS[:2]
                    },
                )
                for block in analysis["phase_sets"]
                if block["ps"] in target["by_ps"] and block["ps"] != "—"
                for joined in [target["split_matches_by_ps"][block["ps"]]]
            ]
        for name, count, joined in rows:
            result["target"][name] = _counts(kind, count, joined)
    result["caption"] = _caption(result, stats, settings or Settings())
    return result


def _counts(kind, count, joined):
    return {
        "overlapping": count["eligible"],
        "matching": count["exact"] + count["near"] + joined,
        f"other_{kind}": count["other"] + count["split"] - joined,
        f"no_{kind}": count["continuous"],
        "undetermined": sum(count[k] for k in ("skip", "partial", "complex", "unanchored")),
    }


def _marked(target, chrom):
    """Kind and place of the event, as marked on the figure."""
    kind, first = target.get("kind", "deletion"), target["start"]
    result = dict(kind=kind)
    if kind == "insertion":
        result.update(position=f"{chrom}:{first}", length_bp=target["length"])
    elif kind == "translocation":
        partner = target["partner"]
        result.update(breakpoints=[f"{chrom}:{first}", f"{partner['contig']}:{partner['start']}"])
    else:
        result.update(
            interval=f"{chrom}:{first}-{target['end']}", length_bp=target["end"] - target["start"] + 1
        )
    return dict(result, tolerance_bp=target["tolerance"])


def _grouped(region):
    """Thousands separators in the coordinates only."""
    chrom, _, numbers = region.rpartition(":")
    return f"{chrom}:" + "-".join(f"{int(n):,}" for n in numbers.split("-"))


def place(target):
    """Readable place of a marked event."""
    if target["kind"] == "translocation":
        return " and ".join(map(_grouped, target["breakpoints"]))
    return f"{_grouped(target.get('interval') or target['position'])} ({target['length_bp']:,} bp)"


def plate_evidence(analysis, region):
    """Describe full target overlaps, even for an inset that hides a breakpoint."""
    target = analysis.get("target")
    parts = []
    if target:
        event = _marked(target, region_parts(region)[0])
        kind = event["kind"]
        where = place(event)
        tolerance = event["tolerance_bp"]
        parts.append(f"Marked {kind} at {where}.")
        if tolerance:
            parts.append(f"Matches allow a tolerance of {tolerance} bp.")
        mixed = mixed_phase_sets(analysis["phase_sets"])
        groups = (
            [("all groups", target["total"], sum(target["split_matches"].values()))]
            if mixed
            else [(name, target["by_hp"][key], target["split_matches"][key]) for key, name in GROUPS]
        )
        for label, counts, joined in groups:
            figures = _counts(kind, counts, joined)
            n = figures["overlapping"]
            if not n:
                continue
            match = figures["matching"]
            details = [f"{counts['exact']} exact"]
            if counts["near"]:
                details.append(f"{counts['near']} within tolerance")
            if joined:
                details.append(f"{joined} from joined segments")
            text = f"{label} had {match} matches among {n} eligible overlaps"
            if kind != "deletion" or target.get("partner"):
                text = f"{label} had {match} matches among {n} eligible reads reaching a breakpoint"
            if kind == "insertion":
                text = f"{label} had {match} matches among {n} eligible reads reaching the site"
            if match:
                text += " (" + ", ".join(details) + ")"
            other = figures["other_" + kind]
            if other:
                text += f", {other} with a different {kind}"
            if figures["undetermined"]:
                text += f", {figures['undetermined']} undetermined"
            parts.append(text + ".")
        if not any(counts["eligible"] for _, counts, _ in groups):
            parts.append("No eligible row reached the target.")
        if mixed:
            parts.append("Counts combine independent phase sets. Compare HP labels only within a block.")
    sample = analysis.get("sampling", {})
    if n := sample.get("omitted_count"):
        parts.append(f"Sampling left no supporting row in {n} event {'check' if n == 1 else 'checks'}.")
    if sample.get("incomplete"):
        parts.append("The sampling audit covered only part of the event inventory.")
    return " ".join(parts)


def _listed(items):
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def _caption(result, stats, s):
    """A factual draft. It states counts and leaves the interpretation to the author."""
    target, window = result["target"], [n for n, count in result["eligible"].items() if count]
    text = [f"Read alignments at {_grouped(stats['region'])}."]
    if target:
        text = [f"Read alignments at {place(target)}."]
    if stats.get("partner"):
        text.append(
            f"The two windows, {_grouped(stats['region'])} and {_grouped(stats['partner']['region'])}, "
            "show the same reads in the same rows."
        )
    if stats.get("zoom"):
        text.append(
            f"The drawing is a detail of {_grouped(stats['region'])} limited to {_grouped(stats['zoom'])}."
        )
    phased = window != ["unassigned"]
    default = Settings()
    if not phased:
        text.append("No alignment has a haplotype assignment.")
    elif s.phase == "whatshap":
        text.append(f"Haplotypes were assigned with WhatsHap {stats['phase']['version']}.")
    else:
        text.append(f"Haplotypes come from the HP tags of the {stats.get('alignment_format', 'BAM')}.")
    if (
        phased
        and not s.grayscale
        and all(getattr(s, k) == getattr(default, k) for k in ("hp1", "hp2", "grey"))
    ):
        colours = {"HP1": "blue", "HP2": "orange", "unassigned": "grey"}
        text.append(_listed([f"{name} is {colours[name]}" for name in window]) + ".")
    if target:
        groups = {name: count for name, count in target.items() if isinstance(count, dict)}

        def fractions(key):
            return _listed(
                [
                    f"{count[key]} of {count['overlapping']}" + (f" {name}" if name != "all" else "")
                    for name, count in groups.items()
                    if count["overlapping"] and (key == "matching" or count[key])
                ]
            )

        kind, tolerance = target["kind"], target["tolerance_bp"]
        article = "An" if kind[0] == "i" else "A"
        # A deletion inside one window has an interval to overlap. Other events have boundaries to reach.
        overlap = kind == "deletion" and not stats.get("partner")
        unit = "alignments" if overlap else "reads"
        if any(count["overlapping"] for count in groups.values()):
            exact = {
                "insertion": ("of exactly this length and position", "of this length and position"),
                "translocation": ("with exactly these breakpoints", "of these breakpoints"),
            }.get(kind, ("with exactly these boundaries", "of these boundaries"))
            bounds = f"within {tolerance} bp {exact[1]}" if tolerance else exact[0]
            reached = (
                "that overlap the interval"
                if overlap
                else "that reach it"
                if kind == "insertion"
                else "that reach a boundary"
            )
            text.append(
                f"{article} {kind} {bounds} is present on {fractions('matching')} {unit} {reached}."
            )
            blocks = []
            for block in target.get("phase_sets", ()):
                where = block["phase_set"] + (f" ({block['contig']})" if "contig" in block else "")
                parts = [
                    f"{block[name]['matching']} of {block[name]['overlapping']} {name}"
                    for name in ("HP1", "HP2")
                    if block[name]["overlapping"]
                ]
                if parts:
                    blocks.append(f"{_listed(parts)} {unit} in phase set {where}")
            if 0 < len(blocks) <= 4:
                text.append(f"This is {_listed(blocks)}.")
        if any(count[f"other_{kind}"] for count in groups.values()):
            other = "another length or position" if kind == "insertion" else "other boundaries"
            text.append(
                f"{article} {kind} with {other} {'overlaps it' if overlap else 'is present'} "
                f"on {fractions(f'other_{kind}')} {unit}."
            )
        if any(count["undetermined"] for count in groups.values()):
            text.append(
                f"{fractions('undetermined')} {unit} end inside the interval or cannot be classified."
                if overlap
                else f"{fractions('undetermined')} {unit} cannot be classified."
            )
        for name, count in groups.items():
            if name in window and not count["overlapping"]:
                text.append(
                    f"No {name} alignment overlaps the interval."
                    if overlap
                    else f"No {name} read reaches a boundary."
                )
    kinds = "primary and supplementary" if s.split_reads else "primary"
    text.append(
        f"Counts use {kinds} alignments with mapping quality of at least {s.mapq}, before display sampling."
    )
    rows = [f"{result['shown'][name]} of {result['eligible'][name]} {name}" for name in window]
    text.append(f"The drawing shows {_listed(rows)} alignments.")
    if result["sampling"]["omitted"]:
        text.append(
            "In at least one group, sampling omitted all rows supporting an observed alignment pattern."
        )
    drawn = stats["sampled_events"]
    if drawn["splits"]:
        text.append("Dashed lines join the segments of one split read.")
    if drawn.get("joins"):
        text.append("Dark ends mark where a segment continues in another one of the same read.")
    if drawn.get("inverted"):
        text.append("A lighter tint marks the inverted segment.")
    if stats.get("genes") or (stats.get("partner") or {}).get("genes"):
        text.append("Gene models show one transcript per gene.")
    text.append(f"The top track shows the depth of all {sum(result['eligible'].values()):,} alignments.")
    if phased:
        text.append("HP labels do not indicate parental origin.")
    text.append(f"Drawn with ReadPlate {stats['readplate']}.")
    return " ".join(text)


def assembly(contigs):
    length = contigs.get("chr1") or contigs.get("1")
    return ASSEMBLIES.get(length)


def candidates(deletions, splits):
    """Group observed deletions around their most frequent boundaries.

    An event joins a group when the overlap exceeds half of both intervals.
    Two separate deletions of one alignment can therefore never join the same
    group, and each alignment counts once.
    """
    events = [(row, False) for row in deletions]
    for row in splits:
        # Read bases aligned on both sides belong to one of them. The deletion is longer than the gap.
        events.append((dict(row, end=row["end"] + max(0, -row["unaligned"])), True))
    groups = []
    for row, split in sorted(events, key=lambda e: (-e[0]["count"], e[0]["start"], e[0]["end"])):
        a, b = row["start"], row["end"]
        for group in groups:
            shared = min(b, group["end"]) - max(a, group["start"]) + 1
            if 2 * shared > max(b - a + 1, group["length_bp"]):
                break
        else:
            group = dict(
                start=a,
                end=b,
                length_bp=b - a + 1,
                alignments=0,
                same_boundaries=0,
                split_alignments=0,
                by_group=dict.fromkeys((name for _, name in GROUPS), 0),
            )
            groups.append(group)
        group["alignments"] += row["count"]
        group["split_alignments"] += row["count"] * split
        same = (a, b) == (group["start"], group["end"])
        if split:
            gap = a - 1, b - max(0, -row["unaligned"]), row["unaligned"]
            same = split_offset(gap, group["start"] - 1, group["end"]) == 0
        group["same_boundaries"] += row["count"] * same
        for key, name in GROUPS:
            group["by_group"][name] += row["by_hp"][key]
    groups = [group for group in groups if group["alignments"] > 1]
    return sorted(groups, key=lambda g: (-g["alignments"], g["start"]))


def _stops(clips, total, known=()):
    """Clipped ends shared by many alignments, once joined segments and known events are set aside."""
    warnings = []
    for side in ("right", "left"):
        # Length and strand can differ at one position. Keep the original order
        # for ties and never expand the histogram into one entry per alignment.
        ends = Counter()
        for row in clips:
            if row["side"] == side:
                ends[row["after"]] += row["count"]
        threshold = max(3, total / 20)
        if sum(ends.values()) < threshold:
            continue
        # The warning threshold uses a 10 bp span. Choose the most surrounded
        # observed position separately, looking 10 bp in both directions.
        shared = max(sum(ends[q] for q in range(p, p + 11)) for p in ends)
        if shared < threshold:
            continue
        middle = max(ends, key=lambda p: (sum(ends[q] for q in range(p - 10, p + 11)), ends[p]))
        if any(abs(middle - pos) <= 10 for pos in known):
            continue
        warnings.append(
            f"{shared} alignments stop near position {middle} and the rest of each read is clipped. "
            "Inspect a wider region to see whether the reads continue further."
        )
    return warnings


def _windows(a, b, region, length):
    """One window that holds both boundaries, or two of them beyond the limit of a panel."""
    _, start, end = region
    if start <= a and b <= end:
        return [(start, end)]
    size = b - a + 1
    if size <= WIDEST:
        pad = min(max(500, size // 4), (WIDEST - size) // 2)
        return [(max(1, a - pad), min(length, b + pad))]
    half = max(1, min(end - start + 1, size // 2) // 2)
    return [(max(1, x - half + 1), min(length, x + half)) for x in (a, b)]


def _options(kind, first, second, region, lengths, filters, split):
    """A command that draws this event. Each boundary is a contig and a number of bases on its left."""
    chrom, start, end = region
    if kind == "translocation":
        (_, a), (other, b) = sorted((first, second), key=lambda item: item[0] != chrom)
        half = (end - start + 1) // 2
        windows = [(start, end), (max(1, b - half + 1), min(lengths[other], b + half))]
        mark = f"{a},{b}"
    else:
        a, b, other = first[1], second[1], chrom
        if kind == "insertion":
            windows, mark = [(start, end)], f"{a}:{b}"
        else:
            windows, mark = _windows(a + 1, b, region, lengths[chrom]), f"{a + 1}-{b}"
    words = ["--region", "{}:{}-{}".format(chrom, *windows[0]), *filters]
    if len(windows) > 1:
        words += ["--partner", "{}:{}-{}".format(other, *windows[1])]
    if split or kind in NEED_SEGMENTS or len(windows) > 1:
        words.append("--split-reads")
    return shlex.join([*words, "--" + kind, mark])


def _event(group, region, lengths, filters, split):
    """An event other than a deletion inside the window, with the command that draws it."""
    kind, chrom = group["kind"], region[0]
    first, second = (group["contig"], group["first"]), (group["partner"], group["second"])
    if kind == "insertion":
        place = dict(position=f"{chrom}:{first[1]}", length_bp=second[1])
    elif kind == "translocation":
        ends = sorted((first, second), key=lambda item: item[0] != chrom)
        place = dict(breakpoints=[f"{contig}:{pos}" for contig, pos in ends])
    else:
        place = dict(interval=f"{chrom}:{first[1] + 1}-{second[1]}", length_bp=second[1] - first[1])
    return dict(
        kind=kind,
        **place,
        alignments=group["alignments"],
        same_boundaries=group["same_boundaries"],
        split_alignments=group["split_alignments"],
        by_group=named(group["by_hp"]),
        options=_options(kind, first, second, region, lengths, filters, split),
    )


def _missing(groups, region, bam, fasta):
    """Name the breakpoints outside the window where the file has no alignments, as in an extract."""
    warnings = []
    chrom, start, end = region
    with open_alignment(bam, fasta) as source:
        for group in groups:
            if group["kind"] == "insertion":
                continue
            for contig, pos in ((group["contig"], group["first"]), (group["partner"], group["second"])):
                if contig == chrom and start - 1 <= pos <= end:
                    continue
                if next(source.fetch(contig, max(0, pos - 1), pos + 1), None) is None:
                    warnings.append(
                        f"The file has no alignments near {contig}:{pos}, where {group['alignments']} reads "
                        "continue. A figure needs them to count this event. Use the complete file."
                    )
    return warnings


def _folded(groups, region):
    """Name the main places where reads fold back. They explain clipped ends, not an event."""
    chrom, start, end = region
    return [
        f"{group['alignments']} reads fold back near {chrom}:{group['second']}. Both halves align there on "
        "opposite strands, so there is no interval to mark."
        for group in groups
        if start - 1 <= group["second"] <= end
    ][:3]


def survey(session, bam, settings, fasta=None):
    """List contigs without a reference. Require it for regional CRAM queries."""
    path = input_file(bam, "BAM/CRAM")
    header = alignment_header(path)
    contigs = dict(zip(header.references, header.lengths))
    cram = is_cram(path)
    samples = {group["SM"] for group in header.to_dict().get("RG", []) if group.get("SM")}
    report = dict(
        alignment_format="CRAM" if cram else "BAM",
        assembly=assembly(contigs),
        contig_count=len(contigs),
        contigs=[dict(name=name, length=size) for name, size in list(contigs.items())[:100]],
        samples=len(samples),
        has_index=any(file.is_file() for file in sidecars(path, "bam")),
        warnings=[],
    )
    if not settings.get("region"):
        return report
    filters = []
    for key, value in settings.items():
        if key != "region" and value is not False:
            filters += ["--" + key.replace("_", "-"), *([] if value is True else [str(value)])]
    region = region_parts(settings["region"])
    rules = {
        key: settings.get(key, getattr(Settings(), key))
        for key in ("mapq", "exclude_duplicates", "exclude_qcfail", "exclude_mapq255")
    }
    passes = {}
    for split in (False, True):
        try:
            panel = session.prepare(bam, dict(settings, split_reads=split, mismatches=False), fasta=fasta)
        except ValueError:
            if split:
                raise
            continue  # The window may hold supplementary records only. If not, the next pass fails too.
        pile = panel["pile"]
        found = candidates(pile["deletions"], pile["analysis"]["split_junctions"])
        source = session.aligned(path, fasta, region)
        passes[split] = panel, found, grouped(*observed(*source, region, split=split, **rules))
        # Supplementary is the last exclusion, after all quality filters.
        # With none to add, both passes see the very same records, including
        # SA tags that can point to another window. Keep their suggestions.
        if not split and not pile["excluded"]["supplementary"]:
            passes[True] = passes[False]
            break
    # Supplementary records are needed to see a large event. Without one,
    # count as a figure drawn with the default settings would.
    folded = [group for group in passes[True][2] if group["kind"] == "fold"]
    for _, _, groups in passes.values():
        groups[:] = [group for group in groups if group["kind"] != "fold"]
    split = False not in passes or any(
        group["split_alignments"] for groups in passes[True][1:] for group in groups
    )
    panel, found, groups = passes[split]
    pile = panel["pile"]
    # A single alignment shows these events, so both passes can count them.
    plain = passes[False][1:] if False in passes else ()
    alike = [group for groups in plain for group in groups if not group["split_alignments"]]
    # An event that both passes count alike does not need the supplementary records.
    needed = [group not in alike for group in found]
    events = [_event(group, region, contigs, filters, group not in alike) for group in groups]
    chrom, start, end = region
    for group, extra in zip(found, needed):
        ends = (chrom, group["start"] - 1), (chrom, group["end"])
        group["options"] = _options("deletion", *ends, region, contigs, filters, extra)
    ends = ("contig", "first"), ("partner", "second")
    known = [g[k] for g in groups + folded for c, k in ends if g[c] == chrom]
    if cram:
        report["cram_m5_matched"] = panel["stats"]["cram_m5_matched"]
    report.update(
        region=f"{chrom}:{start}-{end}",
        eligible=named(pile["available"]),
        shown=named(pile["shown"]),
        sampling=_sampling(pile),
        split_reads=split,
        excluded=pile["excluded"],
        phase_sets=_blocks(pile["analysis"]),
        max_depth=max(pile["coverage"]),
        deletions=found[:10],
        deletions_omitted=max(0, len(found) - 10),
        events=events[:10],
        events_omitted=max(0, len(events) - 10),
        warnings=pile["warnings"]
        + _stops(pile["analysis"]["clips"], sum(pile["available"].values()), known)
        + _folded(folded, region)
        + _missing(groups[:10], region, *source),
    )
    return report
