"""Optional local tracks from observed N, supplementary records and MM/ML tags."""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import pysam

from . import __version__
from .cram import (
    check_reference,
    is_cram,
    open_alignment,
    reference_methods,
    reference_warnings,
    require_reference,
)
from .engine import PRIVATE, RUNTIME, staged_output
from .messages import tr
from .settings import region_parts
from .sources import index_warning, indexed_bam, indexed_fasta, input_file, new_target


def _skips(read, lo, hi, junctions, counts):
    cigar = read.cigartuples
    pos = read.reference_start
    for i, (op, size) in enumerate(cigar):
        if op == 3 and pos < hi and pos + size > lo:
            if i and i + 1 < len(cigar) and cigar[i - 1][0] in (0, 7, 8) and cigar[i + 1][0] in (0, 7, 8):
                junctions[pos + 1, pos + size][int(read.is_reverse)] += 1
            else:
                counts["unanchored_skips"] += 1
        if op in (0, 2, 3, 7, 8):
            pos += size


def _mods(read, lo, hi, minimum, sites, qc):
    """Offsets in modified_bases are in stored SEQ orientation, including on reverse reads."""
    tags = [key for key in ("MM", "Mm") if read.has_tag(key)]
    if not tags:
        qc["missing_mm"] += 1
        return
    qc["with_mm"] += 1
    if (
        len(tags) != 1
        or (read.has_tag("ML") and read.has_tag("Ml"))
        or not read.query_length
        or (read.has_tag("MN") and read.get_tag("MN") != read.query_length)
    ):
        qc["invalid_mm"] += 1
        return
    try:
        explicit = read.modified_bases
    except (ValueError, TypeError, OverflowError):
        explicit = None
    if explicit is None:
        qc["invalid_mm"] += 1
        return
    if not explicit:
        qc["empty_mm"] += 1
        return
    mapped = read.get_reference_positions(full_length=True)
    if len(mapped) != read.query_length:
        qc["invalid_mm"] += 1
        return
    # Validate the full record before adding any calls. A collision on the same
    # read, strand, modification and query base is not independent evidence.
    calls = {}
    for (base, strand, code), observations in explicit.items():
        for offset, ml in observations:
            key = (offset, base, strand, str(code))
            if (
                key in calls
                or not 0 <= offset < len(mapped)
                or not -1 <= ml <= 255
                or strand not in (0, 1)
                or base not in ("A", "C", "G", "T", "U", "N")
                or not re.fullmatch(r"[a-zA-Z]|\d+", str(code))
            ):
                qc["invalid_mm"] += 1
                return
            calls[key] = ml
    for (offset, base, strand, code), ml in calls.items():
        pos = mapped[offset]
        if pos is None:
            qc["unmapped_calls"] += 1
        elif not lo <= pos < hi:
            qc["outside_calls"] += 1
        else:
            key = (pos + 1, base, "-" if strand else "+", code)
            sites[key]["unknown" if ml < 0 else "at_or_above" if ml >= minimum else "below"] += 1


def _sa_positions(read, chrom, qc):
    """Only keep same-contig descriptors. Never return SA strings in output."""
    if not read.has_tag("SA"):
        return set()
    value = read.get_tag("SA")
    if not isinstance(value, str):
        qc["invalid_sa"] += 1
        return set()
    records = set()
    for field in value.rstrip(";").split(";"):
        parts = field.split(",")
        if (
            len(parts) != 6
            or not parts[1].isdigit()
            or parts[2] not in ("+", "-")
            or not re.fullmatch(r"(?:[1-9][0-9]*[MIDNSHP=X])+", parts[3])
            or not parts[4].isdigit()
            or not parts[5].isdigit()
        ):
            qc["invalid_sa"] += 1
            continue
        if parts[0] == chrom:
            records.add((parts[1], parts[2], parts[3]))
        elif not read.is_supplementary:
            qc["other_contig_sa_entries"] += 1
    return records


def _segment(read, chrom, qc):
    key = str(read.reference_start + 1), "-" if read.is_reverse else "+", read.cigarstring
    return key, read.reference_end, _sa_positions(read, chrom, qc)


def _links(primaries, supplements, qc):
    result = Counter()
    for identity, others in supplements.items():
        primary = primaries.get(identity)
        if primary is None:
            qc["no_unique_primary"] += len(others)
            continue
        if not primary:
            qc["nonreciprocal"] += len(others)
            continue
        p, end, sa = primary
        identities = Counter(key for key, _, _ in others)
        for s, other_end, reverse_sa in others:
            if identities[s] != 1 or s == p:
                qc["ambiguous_segments"] += 1
            elif s not in sa or p not in reverse_sa:
                qc["nonreciprocal"] += 1
            else:
                result[int(p[0]), end, p[1], int(s[0]), other_end, s[1]] += 1
                qc["reciprocal"] += 1
    keys = (
        "primary_start",
        "primary_end",
        "primary_strand",
        "supplementary_start",
        "supplementary_end",
        "supplementary_strand",
    )
    return [
        dict(zip(keys, segment), count=count)
        for segment, count in sorted(result.items(), key=lambda x: (-x[1], x[0]))
    ]


def _aggregate(bam, chrom, start, end, mapq, min_ml, fasta=None):
    lo, hi = start - 1, end
    qc = Counter(
        {
            k: 0
            for k in (
                "primary",
                "supplementary",
                "reciprocal",
                "missing_mm",
                "with_mm",
                "invalid_mm",
                "unmapped_calls",
                "outside_calls",
                "unanchored_skips",
            )
        }
    )
    primaries, supplements = {}, defaultdict(list)
    junctions, sites = defaultdict(Counter), defaultdict(Counter)
    with open_alignment(bam, fasta) as src:
        rg = {r["ID"]: r.get("SM") for r in src.header.to_dict().get("RG", [])}
        samples = set()
        for r in src.fetch(chrom, lo, hi):
            if r.is_unmapped or r.is_secondary or not r.cigartuples or r.mapping_quality < mapq:
                continue
            group = r.get_tag("RG") if r.has_tag("RG") else None
            if rg.get(group):
                samples.add(rg[group])
                if len(samples) > 1:
                    raise ValueError(tr("Multiple SM samples. Split the file by sample."))
            if r.mapping_quality == 255:
                qc["mapq255"] += 1
            key = (group, r.query_name, r.flag & 192)
            named = r.query_name and r.query_name != "*"
            if r.is_supplementary:
                qc["supplementary"] += 1
                if named:
                    supplements[key].append(_segment(r, chrom, qc))
                else:
                    qc["unnamed_supplementary"] += 1
                continue
            qc["primary"] += 1
            if r.has_tag("SA"):
                qc["primary_with_sa"] += 1
            if named:
                # Keep only a sentinel for non-SA records. Their identities
                # still matter when checking uniqueness for supplementary pairs.
                if key in primaries:
                    primaries[key] = None
                else:
                    primaries[key] = _segment(r, chrom, qc) if r.has_tag("SA") else ()
            _skips(r, lo, hi, junctions, qc)
            _mods(r, lo, hi, min_ml, sites, qc)
    links = _links(primaries, supplements, qc)
    jumps = [
        dict(
            start=a, end=b, count=c.total(), forward=c[0], reverse=c[1], contained=(start <= a and b <= end)
        )
        for (a, b), c in sorted(junctions.items(), key=lambda x: (-x[1].total(), x[0]))
    ]
    mods = [
        dict(
            pos=pos,
            canonical=base,
            strand=strand,
            code=code,
            at_or_above=c["at_or_above"],
            below=c["below"],
            unknown=c["unknown"],
        )
        for (pos, base, strand, code), c in sorted(sites.items())
    ]
    warnings = []
    if qc["mapq255"]:
        warnings.append(tr("Alignments with MAPQ 255 (quality unavailable) are included."))
    if qc["invalid_mm"]:
        warnings.append(tr("Some invalid or inconsistent MM/ML annotations were skipped."))
    if not qc["primary"]:
        warnings.append(tr("No eligible primary alignment in this window."))
    if qc["supplementary"] != qc["reciprocal"]:
        warnings.append(tr("Some supplementary segments have no unambiguous reciprocal SA link."))
    if not (jumps or links or mods):
        warnings.append(
            tr("No usable observations on any track. This does not establish biological absence.")
        )
    return dict(
        readplate=__version__,
        region=f"{chrom}:{start}-{end}",
        mapq=mapq,
        min_ml=min_ml,
        primary_count=qc["primary"],
        qc=dict(qc),
        junctions=jumps,
        supplementary=links,
        modifications=mods,
        warnings=warnings,
    )


def _draw(folder, report, dpi):
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as Curve
    from matplotlib.ticker import MaxNLocator, StrMethodFormatter

    from .render import FORMATS, INK, Figure, save_figure, style

    _, a, b = region_parts(report["region"])
    jumps = [j for j in report["junctions"] if j["contained"]][:6]
    links = report["supplementary"][:5]
    sites = sorted(
        report["modifications"],
        key=lambda m: (-(m["at_or_above"] + m["below"] + m["unknown"]), m["pos"], m["code"]),
    )[:7]
    sites.sort(key=lambda m: m["pos"])
    chart = dict(junctions=len(jumps), supplementary=len(links), modifications=len(sites))
    report["plotted"] = chart
    if any(len(report[k]) > n for k, n in chart.items()):
        report["warnings"].append(tr("Display limited. See report.json for all aggregates."))
    # Heights are in points. Each segment pair occupies a separate line.
    tracks = []
    if jumps:
        tracks.append(("CIGAR N  ·  complete skips", 24 + len(jumps) * 10))
    if links:
        tracks.append(("Reciprocal SA  ·  primary / supplementary spans", 6 + len(links) * 17))
    if sites:
        tracks.append((f"Explicit MM  ·  ML ≥ {report['min_ml']} / below / unknown", 6 + len(sites) * 13))
    width = 392
    height = 50 + sum(24 + h for _, h in tracks) if tracks else 112
    with style():
        fig = Figure(figsize=(width / 72, height / 72))

        def text(x, top, value, **kw):
            fig.text(
                x / width, 1 - top / height, value, color=INK, fontsize=kw.pop("size", 7), va="center", **kw
            )

        title = report["region"]
        if len(title) > 42:
            title = title[:16] + "…" + title[-24:]
        text(12, 12, title, size=9 if len(title) < 33 else 7, weight="bold")
        text(
            width - 11, 12, f"{report['primary_count']:,} primary   ·   MAPQ ≥ {report['mapq']}", ha="right"
        )
        if not tracks:
            text(12, 40, "No displayable observations in this interval", weight="bold", size=9)
            text(
                12,
                57,
                "Only complete N skips, reciprocal same-window SA pairs and mapped MM entries are plotted.",
            )
            text(12, 72, "Missing tags or records do not establish biological absence.")
            text(
                12,
                91,
                f"Primary with MM   {report['qc']['with_mm']}     ·     Supplementary records   {report['qc']['supplementary']}",
            )
        top = 23
        for i, (label, h) in enumerate(tracks):
            key = [k for k in chart if chart[k]][i]
            text(12, top + 5, label, weight="bold", size=8)
            text(width - 11, top + 5, f"{chart[key]} / {len(report[key])} groups", ha="right")
            top += 14
            ax = fig.add_axes((24 / width, 1 - (top + h) / height, 238 / width, h / height))
            ax.set(xlim=(a - 0.5, b + 0.5), ylim=(0, h))
            ax.spines[["top", "right", "left"]].set_visible(False)
            ax.set_yticks([])
            if i + 1 == len(tracks):
                ax.xaxis.set_major_locator(MaxNLocator(nbins=3, integer=True))
                ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
                ax.tick_params(labelsize=7, length=2, color=INK)
            else:
                ax.set_xticks([])
            if key == "junctions":
                for j, skip in enumerate(jumps):
                    left, right = skip["start"] - 0.5, skip["end"] + 0.5
                    arc_height = h - 9 - j * 10
                    path = Curve(
                        [(left, 1), ((left + right) / 2, 2 * arc_height - 1), (right, 1)],
                        [Curve.MOVETO, Curve.CURVE3, Curve.CURVE3],
                    )
                    ax.add_patch(PathPatch(path, fill=False, lw=0.9, ec="#146F80"))
                    ax.text(
                        (left + right) / 2,
                        arc_height,
                        str(j + 1),
                        ha="center",
                        va="center",
                        size=6,
                        color=INK,
                        bbox=dict(fc="white", ec="none", pad=0.1),
                    )
                    text(
                        271,
                        top + 9 + j * 10,
                        f"{j + 1}   {skip['start']}–{skip['end']}  ×{skip['count']}",
                        size=6.4,
                    )
            elif key == "supplementary":
                for j, link in enumerate(links):
                    center = top + 10 + j * 17
                    for d, prefix, col in ((-2.7, "primary", "#1F77B4"), (2.7, "supplementary", "#E86825")):
                        left, right = link[prefix + "_start"] - 0.5, link[prefix + "_end"] + 0.5
                        y = h - (center - top) - d
                        ax.plot([left, right], [y, y], lw=2.6, color=col, solid_capstyle="butt")
                    text(
                        271,
                        center,
                        f"P {link['primary_strand']}   /   S {link['supplementary_strand']}     ×{link['count']}",
                    )
            else:
                for j, m in enumerate(sites):
                    y = 9 + 13 * j
                    ax.axhline(h - y, lw=0.4, color="#DCE3EB")
                    ax.plot([m["pos"]], [h - y], marker="o", ms=3.8, color="#734588", clip_on=False)
                    code = m["canonical"] + m["strand"] + m["code"]
                    text(
                        271,
                        top + y,
                        f"{m['pos']}  {code}    {m['at_or_above']} / {m['below']} / {m['unknown']}",
                        size=6.4,
                    )
            top += h + 10
        if tracks:
            text(
                12,
                height - 7,
                "Coordinates in bp, 1-based inclusive. Counts describe alignments and explicit annotations.",
                size=6.6,
            )
        report["exports"] = save_figure(fig, folder, "figure", FORMATS, dpi)
        fig.clear()


def run(bam, region: str, out, *, fasta=None, mapq: int = 20, min_ml: int = 128, dpi: int = 600):
    """Render a separate local aggregate figure. Never persist read identities."""
    chrom, start, end = region_parts(region)
    if type(mapq) is not int or type(min_ml) is not int or not (0 <= mapq <= 255 and 0 <= min_ml <= 255):
        raise ValueError(tr("MAPQ and ML must be integers between 0 and 255."))
    if type(dpi) is not int or not 150 <= dpi <= 1200:
        raise ValueError(tr("Choose a resolution of 150–1,200 dpi."))
    target = new_target(out)
    PRIVATE.mkdir(exist_ok=True, parents=True)
    os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")
    with tempfile.TemporaryDirectory(dir=PRIVATE, prefix="special-") as work:
        # htslib otherwise prints read identifiers for malformed MM/ML records.
        old_verbosity = pysam.set_verbosity(0)
        try:
            source = input_file(bam, "BAM/CRAM")
            require_reference(source, fasta)
            path, index = indexed_bam(source, Path(work), chrom, start, end)
            reference = verified = None
            if is_cram(path):
                reference, fai = indexed_fasta(input_file(fasta, "FASTA"), Path(work))
                verified = check_reference(path, reference, chrom, {})
            report = _aggregate(path, chrom, start, end, mapq, min_ml, reference)
            if reference:
                report.update(alignment_format="CRAM", cram_m5_matched=verified, fasta_index=fai)
                report["warnings"].extend(index_warning(fasta, fai, "fasta"))
                report["warnings"].extend(reference_warnings(verified))
            report["bam_index"] = index
            report["warnings"].extend(index_warning(source, index))
        finally:
            pysam.set_verbosity(old_verbosity)
    methods = (
        f"ReadPlate {__version__}, pysam {pysam.__version__}. {report['region']}, 1-based inclusive. "
        f"Mapped, non-secondary alignments with CIGAR and MAPQ ≥ {mapq} were included. "
        "Duplicates, QC-fail and MAPQ 255 were retained if otherwise eligible. No display sampling.\n\n"
        "Primary N operations with immediately adjacent aligned bases on both sides were counted by "
        "skipped interval. D operations were excluded. Only fully contained skips are drawn. "
        "An N does not establish that a transcript junction is genuine.\n\n"
        "The separate SA view requires observed primary and supplementary records in this window "
        "with the same read name, read group and mate bits and reciprocal SA descriptions "
        "matching contig, starting position, strand and CIGAR. Blue and orange lines are reference "
        "spans, not depth or haplotypes. One primary may contribute several segment pairs.\n\n"
        "Only explicitly listed MM calls from primary records were mapped through the CIGAR. "
        f"Counts are grouped by reference position, canonical base, strand and code at ML ≥ {min_ml}, "
        "below threshold, or unknown ML. Unlisted positions are not classified. Missing tags are "
        "not negative observations. No rate or modification status is inferred.\n\n"
        "Figure limits are six contained N intervals, five segment pairs and seven MM groups ranked "
        "by observation count, not ML. The report retains all groups.\n"
    )
    if verified is not None:
        methods += "\n" + reference_methods(verified) + "\n"
    with staged_output(target) as folder:
        _draw(folder, report, dpi)
        (folder / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (folder / "methods.txt").write_text(methods, encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="Local N, SA and MM/ML tracks from observed alignments.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bam")
    source.add_argument("--cram", dest="bam")
    parser.add_argument("--fasta")
    for name in ("region", "out"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--mapq", type=int, default=20)
    parser.add_argument("--min-ml", type=int, default=128)
    parser.add_argument("--dpi", type=int, default=600)
    pysam.set_verbosity(0)
    try:
        report = run(**vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, pysam.SamtoolsError):
        parser.error("Cannot read or export. Check the BAM or CRAM, permissions and free space.")
    print(f"{report['region']} · {report['primary_count']} primary alignments.")
    for warning in report["warnings"]:
        print(warning)


if __name__ == "__main__":
    main()
