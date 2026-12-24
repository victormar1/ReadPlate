"""Short answers for the command line and for AI assistants. Nothing here draws or saves a file."""

from __future__ import annotations

import shlex

from .cram import is_cram
from .inspection import MAX_ROWS
from .observations import mixed_phase_sets
from .settings import Settings, region_parts
from .sidecars import sidecars
from .sources import alignment_header, input_file
from .splits import recurrence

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
    target = analysis["target"]
    if target:
        chrom = region_parts(stats["region"])[0]
        result["target"] = dict(
            interval=f"{chrom}:{target['start']}-{target['end']}",
            length_bp=target["end"] - target["start"] + 1,
            tolerance_bp=target["tolerance"],
        )
        rows = [(name, target["by_hp"][key], target["split_matches"][key]) for key, name in GROUPS]
        if mixed_phase_sets(analysis["phase_sets"]):
            # HP labels can switch between blocks. Adding them up per label means nothing.
            rows = [("all", target["total"], sum(target["split_matches"].values()))]
        for name, count, joined in rows:
            result["target"][name] = dict(
                overlapping=count["eligible"],
                matching=count["exact"] + count["near"] + joined,
                other_deletion=count["other"] + count["split"] - joined,
                no_deletion=count["continuous"],
                undetermined=sum(count[k] for k in ("skip", "partial", "complex", "unanchored")),
            )
    result["caption"] = _caption(result, stats, settings or Settings())
    return result


def _grouped(region):
    chrom, start, end = region_parts(region)
    return f"{chrom}:{start:,}-{end:,}"


def _listed(items):
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def _caption(result, stats, s):
    """A factual draft. It states counts and leaves the interpretation to the author."""
    target, window = result["target"], [n for n, count in result["eligible"].items() if count]
    text = [f"Read alignments at {_grouped(stats['region'])}."]
    if target:
        text = [f"Read alignments at {_grouped(target['interval'])} ({target['length_bp']:,} bp)."]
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

        if any(count["overlapping"] for count in groups.values()):
            bounds = (
                f"within {target['tolerance_bp']} bp of these boundaries"
                if target["tolerance_bp"]
                else "with exactly these boundaries"
            )
            text.append(
                f"A deletion {bounds} is present on {fractions('matching')} alignments that overlap the interval."
            )
        if any(count["other_deletion"] for count in groups.values()):
            text.append(
                f"A deletion with other boundaries overlaps it on {fractions('other_deletion')} alignments."
            )
        if any(count["undetermined"] for count in groups.values()):
            text.append(
                f"{fractions('undetermined')} alignments end inside the interval or cannot be classified."
            )
        for name, count in groups.items():
            if name in window and not count["overlapping"]:
                text.append(f"No {name} alignment overlaps the interval.")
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
    if stats["sampled_events"]["splits"]:
        text.append("Dashed lines join the segments of one split read.")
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
    events = [(row, False) for row in deletions] + [(row, True) for row in splits]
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
        group["same_boundaries"] += row["count"] * ((a, b) == (group["start"], group["end"]))
        for key, name in GROUPS:
            group["by_group"][name] += row["by_hp"][key]
    groups = [group for group in groups if group["alignments"] > 1]
    return sorted(groups, key=lambda g: (-g["alignments"], g["start"]))


def _stops(clips, total):
    """Clipped ends shared by many alignments, once joined segments are set aside."""
    warnings = []
    for side in ("right", "left"):
        ends = [row["after"] for row in clips if row["side"] == side for _ in range(row["count"])]
        shared = recurrence(ends)
        if shared >= max(3, total / 20):
            middle = max(ends, key=lambda p: (sum(abs(p - q) <= 10 for q in ends), ends.count(p)))
            warnings.append(
                f"{shared} alignments stop near position {middle} and the rest of each read is clipped. "
                "Inspect a wider region to see whether the reads continue further."
            )
    return warnings


def _options(group, chrom, start, end, length, filters):
    """A command that draws this deletion, or None beyond the window limit."""
    a, b, size = group["start"], group["end"], group["length_bp"]
    if a < start or b > end:
        room = 100_000 - size
        if room < 0:
            return None
        pad = min(max(500, size // 4), room // 2)
        start, end = max(1, a - pad), min(length, b + pad)
    words = ["--region", f"{chrom}:{start}-{end}", *filters]
    if group["split_alignments"]:
        words.append("--split-reads")
    return shlex.join([*words, "--deletion", f"{a}-{b}"])


def survey(session, bam, settings, fasta=None):
    """List contigs without a reference. Require it for regional CRAM queries."""
    path = input_file(bam, "BAM/CRAM")
    header = alignment_header(path)
    contigs = dict(zip(header.references, header.lengths))
    cram = is_cram(path)
    groups = header.to_dict().get("RG", [])
    report = dict(
        alignment_format="CRAM" if cram else "BAM",
        assembly=assembly(contigs),
        contig_count=len(contigs),
        contigs=[dict(name=name, length=size) for name, size in list(contigs.items())[:100]],
        samples=len({group["SM"] for group in groups if group.get("SM")}),
        has_index=any(file.is_file() for file in sidecars(path, "bam")),
        warnings=[],
    )
    if not settings.get("region"):
        return report
    # Supplementary records are needed to see a large deletion. Without one,
    # count as a figure drawn with the default settings would.
    for split in (True, False):
        panel = session.prepare(bam, dict(settings, split_reads=split, mismatches=False), fasta=fasta)
        pile = panel["pile"]
        found = candidates(pile["deletions"], pile["analysis"]["split_junctions"])
        if any(group["split_alignments"] for group in found):
            break
    chrom, start, end = region_parts(settings["region"])
    filters = []
    for key, value in settings.items():
        if key != "region" and value is not False:
            filters += ["--" + key.replace("_", "-"), *([] if value is True else [str(value)])]
    for group in found:
        group["options"] = _options(group, chrom, start, end, contigs[chrom], filters)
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
        warnings=pile["warnings"] + _stops(pile["analysis"]["clips"], sum(pile["available"].values())),
    )
    return report
