"""Compute, plot and write a complete, path-free methods record."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from collections import OrderedDict
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from . import __version__
from .alignments import extract
from .audit import file_digest
from .cram import check_reference, is_cram, reference_methods, reference_warnings, require_reference
from .examples import ROOT
from .inspection import InspectionRows
from .messages import tr
from .observations import mixed_phase_sets
from .phasing import haplotag, local_vcf
from .settings import Settings, region_parts
from .sources import (
    bed_features,
    index_warning,
    indexed_bam,
    indexed_fasta,
    input_file,
    new_target,
    source_stamp,
    variant_positions,
)
from .splits import recurrence

RUNTIME = ROOT / ".runtime"
PRIVATE = ROOT / ".private"

# Explicitly list rendering-only keys so new scientific options invalidate old
# analyses without requiring the author to remember to change this list.
STYLE = frozenset(
    "width_mm height_mm row_fill dpi hp1 hp2 grey labels depth_scale "
    "title tick_step clip_after depth_by_hp grayscale depth_max font_pt".split()
)
SOURCES = {"bam": "BAM/CRAM", "fasta": "FASTA", "bed": "BED", "vcf": "VCF"}


def validated_job(bam, settings, fasta=None, vcf=None, bed=None, sample=None):
    s = Settings(**settings)
    s.validate()
    if not bam:
        raise ValueError(tr("Select a BAM or CRAM file."))
    if s.phase == "whatshap" and not (vcf and fasta):
        raise ValueError(tr("WhatsHap requires a phased VCF and the reference FASTA."))
    if sample is not None and not isinstance(sample, str):
        raise ValueError(tr("Invalid sample name."))
    paths = dict(bam=bam, fasta=fasta, vcf=vcf, bed=bed)
    files = {key: input_file(path, SOURCES[key]) for key, path in paths.items() if path}
    require_reference(files["bam"], files.get("fasta"))
    return s, files


def stamp(paths):
    return tuple((name, source_stamp(path, name)) for name, path in sorted(paths.items()))


def job_stamp(job):
    """Resolve the original bindings again, including links and all index candidates."""
    base = {k: v for k, v in job.items() if k not in ("zoom", "out")}
    return stamp(validated_job(**base)[1])


@contextmanager
def staged_output(out):
    """Write all products on their destination filesystem before publication."""
    target = new_target(out)
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".readplate-", dir=target.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        yield stage
        # A concurrent export must not be overwritten. Renaming a non-empty
        # directory will also fail if another writer committed first.
        stage.rename(new_target(target))


def _filter_text(s):
    policies = [
        ("exclude_duplicates", "Marked duplicates"),
        ("exclude_qcfail", "QC-fail records"),
        ("exclude_mapq255", "Records with MAPQ 255"),
    ]
    return (
        ". ".join(
            label
            + " were "
            + ("excluded" if getattr(s, key, False) else "retained when otherwise eligible")
            for key, label in policies
        )
        + ". "
    )


def _split_text(s, stats):
    split = stats["supplementary"]
    if s.split_reads:
        return (
            f"Supplementary alignments were included ({split['eligible']} eligible). Consecutive segments "
            "of one read on the same strand, in reference order and without reference overlap, were joined "
            f"into one row and counted once ({split['joined']} joined rows). Other segments keep their own row. "
            "A supplementary alignment takes HP and PS from its primary record when both overlap the window. "
            "Dashed links mark the reference interval between joined segments. They are neither D nor N "
            "operations and add no depth. "
        )
    if split["eligible"]:
        return (
            f"{split['eligible']} otherwise eligible supplementary alignment(s) were not counted. A large "
            "event reported as separate alignment records has no D operation and can appear as lost depth. "
        )
    return ""


def _methods(s, stats):
    phase = stats["phase"]
    if s.phase == "whatshap":
        phase_text = (
            f"WhatsHap {phase['version']} haplotag replaced any existing assignments in a "
            f"temporary subset of reads using {phase['markers']} phased biallelic marker(s) "
            "from one phase block across the span of primary reads overlapping the window. "
            "Linked-read propagation was disabled."
        )
        if phase["ignore_read_groups"]:
            phase_text += " Read groups were ignored."
        if not phase["explicit_PS"]:
            phase_text += " Phased genotypes without PS were treated as one implicit block."
        if phase.get("excluded_target"):
            phase_text += (
                f" Markers whose REF interval overlapped the target were omitted "
                f"({phase['excluded_markers']} excluded)."
            )
    else:
        phase_text = f"Groups were read from {stats.get('alignment_format', 'BAM')} HP tags. No phasing was performed."
    if "cram_m5_matched" in stats:
        phase_text = reference_methods(stats["cram_m5_matched"]) + " " + phase_text
    counts = ", ".join(
        f"{label} {stats['shown'][k]}/{stats['available'][k]}"
        for k, label in (("1", "HP1"), ("2", "HP2"), ("0", "unassigned"))
    )
    text = [
        f"ReadPlate {__version__}  |  {s.region} (1-based, both endpoints included)",
        f"{'Primary and supplementary' if s.split_reads else 'Primary'} mapped alignments with a CIGAR "
        f"and MAPQ ≥ {s.mapq} were included. "
        + _filter_text(s)
        + _split_text(s, stats)
        + "Depth counts all included M, = and X bases before sampling, without a base quality cutoff "
        "or mate-overlap correction. The maximum in the full analysis window was "
        f"{stats['max_depth']:,}×.",
        phase_text + " Only integer HP 1 and 2 were grouped. Other alignments are unassigned. "
        "Haplotype labels are local to a phase block and do not establish parental origin.",
        f"Shown/eligible alignments were {counts}. Within each group, reads were ranked by SHA-256 "
        f"of seed ({s.seed}), read group, query name and mate bits (FLAG & 192), separated by NUL, "
        "with file order for missing names or ties. No allele, span, CIGAR or base entered the ranking. "
        "Row counts do not estimate allele fractions.",
        f"Read blocks are drawn to scale at {s.row_fill:.0%} row height. D is an empty gap. N is a thin grey bridge. "
        "Partial reads end at the observed boundary. Guides are user annotations, not variant calls.",
    ]
    mixed = mixed_phase_sets(stats.get("analysis", {}).get("phase_sets", []))
    audit = (stats.get("analysis") or {}).get("sampling")
    if audit and audit["subsampled"]:
        text.append(
            "The sampling audit compared alignment proportions within each HP group before and after "
            f"sampling. It screened D, N, {'split links, ' if s.split_reads else ''}I (≥ {s.min_ins} bp) and terminal S (≥ {s.min_clip} bp) by boundary and length, with side for S. "
            "The denominator was all group alignments in the parent window, or overlapping alignments for "
            "the exact target. Flags indicate an absolute shift of at least 10 percentage points or the "
            "loss of every supporting row for a screened pattern, even a single occurrence. "
            f"Of {audit['flag_count']} flagged comparisons, {audit['omitted_count']} lost all support "
            f"from the displayed rows, including {audit['singleton_count']} with one supporting alignment. "
            "A pattern can be counted in both pooled and phase-specific checks. "
            "The report lists up to 25 flags."
            + (
                " At least one event screen reached its limit of 4,096 distinct signatures."
                if audit["incomplete"]
                else ""
            )
        )
    preflight = stats.get("preflight") or {}
    if "depth_limit" in preflight:
        detail = (
            f"Displayed depth scale 0–{preflight['depth_limit']:,}×. The peak within the "
            f"displayed interval was {preflight['max_depth']:,}×."
        )
        if preflight.get("depth_by_hp"):
            detail += " Depth was stacked by HP group, including unassigned alignments."
        if s.grayscale:
            detail += " Greyscale was used, from dark HP1 to intermediate HP2 and light unassigned reads."
        text.append(detail)
    if stats["multiple_ps"] or stats["missing_ps"]:
        text.append(
            "Multiple or missing PS tags were detected. The two HP groups may not represent consistent haplotypes."
        )
    if mixed:
        text.append(
            "Row limits apply to pooled HP labels. The sampling audit also checks individual phase sets. "
            "HP labels are not interchangeable between blocks. Depth is reported as a total only."
        )
    target = (stats.get("analysis") or {}).get("target")
    if target:
        total = target["total"]
        text.append(
            f"Target interval {target['start']}–{target['end']} (inclusive). "
            f"Among {total['eligible']} eligible alignments before sampling, "
            f"{total['exact']} had a deletion matching both boundaries exactly "
            f"under the specified rules (anchor {target['anchor']} bp). "
            f"Near matches are counted separately (tolerance {target['tolerance']} bp). "
            "An insertion within or touching the target or at an observed deletion boundary "
            "excludes a simple deletion match. Counts describe alignment operations and do not establish a genotype."
        )
        strata = target["by_ps"] if mixed else {"": target["by_hp"]}
        for ps, counts in strata.items():
            text.append(
                (f"Block {ps}. " if ps else "")
                + "Exact deletions / eligible alignments overlapping the target were "
                + ", ".join(
                    f"{label} {counts[key]['exact']}/{counts[key]['eligible']}"
                    for key, label in (("1", "HP1"), ("2", "HP2"), ("0", "unassigned"))
                )
                + "."
            )
        if s.split_reads:
            matches = target["split_matches"]
            text.append(
                "Joined segments matching the target / eligible alignments overlapping it were "
                + (
                    f"{sum(matches.values())}/{total['eligible']} in total"
                    if mixed
                    else ", ".join(
                        f"{label} {matches[key]}/{target['by_hp'][key]['eligible']}"
                        for key, label in (("1", "HP1"), ("2", "HP2"), ("0", "unassigned"))
                    )
                )
                + ". The reference gap had to match both boundaries within the tolerance, with read bases "
                "shared by both segments placed on either side. The exact deletion count excludes them."
            )
    if s.clips:
        text.append(
            f"Dotted lines project terminal soft-clipped lengths ≥ {s.min_clip} bp. "
            "These bases are unaligned. Their projections do not measure deletion length. "
            "Only clips projecting into the parent window enter the sampling screen."
        )
    if s.insertions:
        text.append(f"Ticks mark insertions ≥ {s.min_ins} bp. Tick width does not encode length.")
    if stats["has_reference"] and s.mismatches:
        text.append(
            f"Non-reference bases were highlighted at sites with callable A/C/G/T depth ≥ {s.min_depth}, "
            f"combined non-reference support ≥ {s.min_alt} and fraction ≥ {s.min_fraction:g}, "
            f"base quality ≥ {s.min_baseq} (missing qualities accepted at zero). "
            "Coverage bars show all callable bases at these sites. "
            "Marks are enlarged for visibility and are not genotype calls."
        )
    if stats["vcf_sites_1based"]:
        text.append(
            "Diamonds mark supplied VCF POS anchors (PASS or unfiltered, all genotypes). "
            "They do not assign haplotypes."
        )
    if stats["bed_features"]:
        text.append("Annotated intervals are from the supplied BED track (zero-based, half-open).")
    if stats.get("zoom"):
        text.append(
            f"Linked detail {stats['zoom']}. The displayed selection and analysis counts refer "
            "to the parent panel. All intervals are drawn at their displayed scale."
        )
    proof = preflight.get("fidelity", {})
    if proof.get("status") == "verified":
        text.append(
            f"SVG paths were checked against {proof['rows']} selected rows "
            f"({proof['blocks']} aligned blocks), displayed skips, split links and soft clips, and "
            f"pre-sampling depth at {proof['depth_positions']} reference positions. "
            "This geometric check does not validate genotype or phase."
        )
    return "\n\n".join(text) + "\n"


def _report(pile, stats, zoom=None):
    if zoom:
        stats["zoom"] = zoom
    private = ("sampling_tsv", "coverage", "coverage_hp", "rows", "sites", "deletions")
    stats.update({k: v for k, v in pile.items() if k not in private})
    stats.update(
        max_depth=max(pile["coverage"]),
        min_depth=min(pile["coverage"]),
        mismatching_sites=len(pile["sites"]),
        sampled_events={
            k: sum(len(r[k]) for r in pile["rows"])
            for k in ("dels", "skips", "splits", "clips", "ins", "mm")
        },
    )
    return stats


def _write_results(out, settings, pile, stats, features, variants, zoom=None):
    from .render import draw

    s = settings
    if zoom:
        draw(out, s, pile, features, variants, zoom=zoom)
    else:
        draw(out, s, pile, features, variants)
    _report(pile, stats, zoom)
    s.save(out / "settings.json")
    (out / "methods.txt").write_text(_methods(s, stats), encoding="utf-8")
    chrom, start, _ = s.validate()
    with (out / "depth.tsv").open("w", encoding="utf-8") as file:
        by_hp = None if mixed_phase_sets(pile["analysis"]["phase_sets"]) else pile.get("coverage_hp")
        file.write("contig\tposition_1based\t" + ("hp1\thp2\tunassigned\t" if by_hp else "") + "depth\n")
        for pos, depth in enumerate(pile["coverage"], start):
            group = [by_hp[h][pos - start] for h in ("1", "2", "0")] if by_hp else []
            file.write("\t".join(map(str, (chrom, pos, *group, depth))) + "\n")
    with (out / "mismatches.tsv").open("w", encoding="utf-8") as file:
        file.write("contig\tposition_1based\tref\tA\tC\tG\tT\n")
        for site in pile["sites"]:
            cells = [chrom, site["pos0"] + 1, site["ref"], *(site["counts"][b] for b in "ACGT")]
            file.write("\t".join(map(str, cells)) + "\n")
    (out / "sampling.tsv").write_text(pile["sampling_tsv"], encoding="utf-8")
    stats["preflight"]["support_sha256"] = {
        name: file_digest(out / name)
        for name in ("settings.json", "methods.txt", "depth.tsv", "mismatches.tsv", "sampling.tsv")
    }
    (out / "report.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


class Session:
    """One local workspace. Cache indices and bounded, path-free analysis results.

    Request processing is deliberately serial. The renderer is free to mutate
    the current panel's warnings and preflight, never the cached original.
    """

    def __init__(self, progress=None):
        self.progress = progress or (lambda step: None)
        self._indices = OrderedDict()
        self._reference_checks = {}
        self._analyses = OrderedDict()
        self.cached = False
        self.last_rows = []
        self.inspection_token = self._inspection_identity = self._prepared_stamp = None
        self.root = PRIVATE / "tmp"
        self.root.mkdir(exist_ok=True, parents=True)
        os.environ["MPLCONFIGDIR"] = str(RUNTIME / "mpl")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.clear()

    def clear(self):
        self._reference_checks.clear()
        self._analyses.clear()
        self.last_rows = []
        self.inspection_token = self._inspection_identity = self._prepared_stamp = None
        self.cached = False
        while self._indices:
            _, (_, temp) = self._indices.popitem()
            temp.cleanup()

    def _index(self, role, path, region):
        key = (role, source_stamp(path, role))
        if key in self._indices:
            self._indices.move_to_end(key)
            return self._indices[key][0]
        self.progress(
            tr("Checking the index for ") + ("CRAM" if role == "bam" and is_cram(path) else role.upper())
        )
        temp = tempfile.TemporaryDirectory(prefix="index-", dir=self.root)
        try:
            if role == "bam":
                data = indexed_bam(path, Path(temp.name), *region, progress=self.progress)
            else:
                data = indexed_fasta(path, Path(temp.name))
            self._indices[key] = (data, temp)
        except BaseException:
            temp.cleanup()
            raise
        if len(self._indices) > 8:
            _, ((alias, _), expired) = self._indices.popitem(last=False)
            for entry in [key for key in self._reference_checks if key[0] == alias]:
                del self._reference_checks[entry]
            expired.cleanup()
        return data

    def prepare(self, bam, settings, fasta=None, vcf=None, bed=None, sample=None, zoom=None):
        self.progress(tr("Checking source files"))
        s, files = validated_job(bam, settings, fasta, vcf, bed, sample)
        identity = stamp(files)
        scientific = {k: v for k, v in asdict(s).items() if k not in STYLE}
        key = (identity, sample, json.dumps(scientific, sort_keys=True))
        self.cached = key in self._analyses
        if self.cached:
            self.progress(tr("Reusing alignments in memory"))
            self._analyses.move_to_end(key)
            data = self._analyses[key]
        else:
            data = self._analyse(s, files, sample)
            if identity != stamp(files):
                raise ValueError(tr("An input changed during processing. Run the analysis again."))
            if len(self._analyses) >= 8:
                self._analyses.popitem(last=False)
            self._analyses[key] = data
        self._prepared_stamp = identity
        return dict(settings=s, zoom=zoom or None, **deepcopy(data))

    def _analyse(self, s, files, sample, inspection=None):
        region = s.validate()
        chrom, start, end = region
        bam, idx = self._index("bam", files["bam"], region)
        fasta = fai = None
        if "fasta" in files:
            fasta, fai = self._index("fasta", files["fasta"], region)
        bed, vcf = files.get("bed"), files.get("vcf")
        kind = "CRAM" if is_cram(bam) else "BAM"
        verified = None
        if kind == "CRAM":
            self.progress(tr("Checking the CRAM reference sequence"))
            verified = check_reference(bam, fasta, chrom, self._reference_checks)
        phase = {"method": f"{kind} HP tags only"}
        with tempfile.TemporaryDirectory(prefix="job-", dir=self.root) as tmp:
            work = Path(tmp)
            if s.phase == "whatshap":
                self.progress(tr("Assigning haplotypes with WhatsHap"))
                bam, phase = haplotag(bam, vcf, fasta, s.region, work, sample=sample, **s.phase_options())
            self.progress(tr("Computing depth and counts before sampling"))
            pile = extract(bam, chrom, start, end, fasta=fasta, inspection=inspection, **s.options())
            for key, n in phase.get("excluded_before_tagging", {}).items():
                pile["excluded"][key] += n
            shared = recurrence(pile.pop("omitted_ends") + phase.pop("omitted_ends", []))
            if not s.split_reads:
                omitted = pile["excluded"]["supplementary"]
                pile["supplementary"]["eligible"] = omitted
                if shared >= max(3, sum(pile["available"].values()) / 50):
                    pile["warnings"].append(
                        tr(
                            "{} of {} uncounted supplementary alignments end at the same position. A large deletion can appear as lost depth. Enable split reads to include them.",
                            shared,
                            omitted,
                        )
                    )
            features = bed_features(bed, chrom, start, end) if bed else []
            variants = []
            if vcf and s.annotate_vcf:
                readable = local_vcf(vcf, work, chrom, start - 1, end)
                variants = variant_positions(readable, chrom, start, end)
                if not variants:
                    pile["warnings"].append(tr("No PASS or unfiltered VCF sites in this window."))
        pile["warnings"].extend(index_warning(files["bam"], idx))
        pile["warnings"].extend(index_warning(files.get("fasta"), fai, "fasta"))
        pile["warnings"].extend(reference_warnings(verified))
        if bed and not features:
            pile["warnings"].append(tr("No BED intervals in this region."))
        if not pile["available"]["1"] + pile["available"]["2"]:
            pile["warnings"].append(tr("No phase assigned. All reads are grey."))
        if s.phase == "whatshap" and not phase["explicit_PS"]:
            pile["warnings"].append(
                tr("VCF without PS. Phased genotypes are treated as one implicit block.")
            )
        comparison = phase.get("comparison") or {}
        if comparison.get("status") == "no_overlap":
            pile["warnings"].append(tr("No phase marker overlapped the excluded target."))
        elif comparison.get("status") == "unavailable":
            pile["warnings"].append(tr("The comparison before and after target exclusion is unavailable."))
        if s.ignore_rg:
            pile["warnings"].append(
                tr("WhatsHap ignored read groups. Check sample identity across inputs.")
            )
        stats = dict(
            readplate=__version__,
            pysam=version("pysam"),
            matplotlib=version("matplotlib"),
            region=s.region,
            coordinates="1-based inclusive",
            phase=phase,
            bam_index=idx,
            has_reference=bool(fasta),
            fasta_index=fai,
            bed_features=len(features),
            has_vcf=bool(vcf),
            vcf_sites_1based=[x + 1 for x in variants],
        )
        if verified is not None:
            stats.update(alignment_format=kind, cram_m5_matched=verified)
        return dict(pile=pile, stats=stats, features=features, variants=variants)

    def render(self, out, **job):
        new_target(out)
        started = perf_counter()
        panel = self.prepare(**job)
        prepared = perf_counter()
        self.progress(tr("Drawing and exporting PDF, SVG and PNG"))
        with staged_output(out) as stage:
            _write_results(stage, **panel)
            if self._prepared_stamp != job_stamp(job):
                raise ValueError(tr("An input changed during processing. Run the analysis again."))
        self.last_rows = panel["pile"]["rows"]
        self._inspection_identity = (
            self._prepared_stamp,
            job.get("sample"),
            asdict(panel["settings"]),
            panel["zoom"],
        )
        self.inspection_token = secrets.token_hex(16)
        self.timing = dict(prepare=round(prepared - started, 3), export=round(perf_counter() - prepared, 3))
        return panel["stats"]

    def inspect_rows(self, job, token=None):
        """Rescan the entire parent window without storing or exporting its rows."""
        base = {k: v for k, v in job.items() if k not in ("out", "zoom")}
        s, files = validated_job(**base)
        zoom, sample = job.get("zoom") or None, base.get("sample")
        if zoom:
            chrom, start, end = s.validate()
            zchrom, first, last = region_parts(zoom)
            if zchrom != chrom or first < start or last > end:
                raise ValueError(tr("The zoom must fit within the original region."))
        identity = stamp(files)
        if token is not None and (
            token != self.inspection_token
            or (identity, sample, asdict(s), zoom) != self._inspection_identity
        ):
            raise ValueError(tr("The source or preview changed. Render again before inspecting the rows."))

        inspection = InspectionRows()
        data = self._analyse(s, files, sample, inspection=inspection)
        if identity != stamp(validated_job(**base)[1]):
            raise ValueError(tr("An input changed during processing. Run the analysis again."))
        pile = data["pile"]
        if token is not None and pile["rows"] != self.last_rows:
            raise ValueError(tr("The source or preview changed. Render again before inspecting the rows."))
        report = _report(pile, data["stats"], zoom)
        report["zoom"] = zoom
        return dict(rows=inspection.finish(pile), report=report)

    def compose(self, jobs, out, options=None):
        from .compose import compose

        if not isinstance(jobs, list) or not jobs or len(jobs) > 26:
            raise ValueError(tr("A plate requires 1–26 panels."))
        new_target(out)
        panels = []
        initial = [job_stamp(job) for job in jobs]
        for i, job in enumerate(jobs, 1):
            self.progress(tr("Preparing panel {}/{}", i, len(jobs)))
            panels.append(self.prepare(**job))
            if self._prepared_stamp != initial[i - 1]:
                raise ValueError(tr("An input changed during processing. Run the analysis again."))
        self.progress(tr("Assembling the vector plate"))
        with staged_output(out) as stage:
            report = compose(stage, panels, **(options or {}))
            reports, methods = [], []
            for i, panel in enumerate(panels):
                stats = _report(panel["pile"], panel["stats"], panel["zoom"])
                stats["settings"] = asdict(panel["settings"])
                stats["zoom"] = panel["zoom"]
                if report.get("panels"):
                    stats["preflight"] = report["panels"][i]
                reports.append(stats)
                methods.append(f"Panel {chr(65 + i)}\n" + _methods(panel["settings"], stats))
            (stage / "panels.json").write_text(
                json.dumps(reports, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            (stage / "methods.txt").write_text("\n".join(methods), encoding="utf-8")
            report["support_sha256"] = {
                name: file_digest(stage / name) for name in ("panels.json", "methods.txt")
            }
            (stage / "plate.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            if initial != [job_stamp(job) for job in jobs]:
                raise ValueError(tr("An input changed during processing. Run the analysis again."))
        return report


def run(bam, out, settings, fasta=None, vcf=None, bed=None, sample=None, zoom=None):
    """Single-use compatibility entry point."""
    with Session() as session:
        return session.render(
            out, bam=bam, settings=settings, fasta=fasta, vcf=vcf, bed=bed, sample=sample, zoom=zoom
        )
