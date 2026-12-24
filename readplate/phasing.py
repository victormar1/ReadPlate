"""Local, opt-in WhatsHap tagging of reads that overlap one panel."""

import gzip
import os
import re
import subprocess
import sys
import tempfile
import zlib
from importlib.metadata import PackageNotFoundError, version
from itertools import zip_longest
from pathlib import Path

import pysam

from .cram import open_alignment
from .messages import tr
from .observations import EXCLUSIONS, exclusion
from .splits import breakpoints


class _Check(ValueError):
    """A validation message suitable for the user and free of input identifiers."""


def _copy_reads(bam, target, chrom, lo, hi, length, ignore_rg, mapq, filters, fasta):
    """Subset by alignment overlap, retaining full reads for flanking markers."""
    left, right, count = length, 0, 0
    omitted_ends = []
    excluded = dict.fromkeys(EXCLUSIONS, 0)
    with open_alignment(bam, fasta) as src:
        if chrom not in src.references or src.get_reference_length(chrom) != length:
            raise _Check(tr("Contig names or lengths differ between the alignments and FASTA."))
        groups = src.header.to_dict().get("RG", [])
        names = {rg["SM"] for rg in groups if rg.get("SM")}
        if len(names) > 1:
            raise _Check(tr("WhatsHap requires a single-sample alignment file here."))
        known = {rg["ID"] for rg in groups if rg.get("SM")}
        with pysam.AlignmentFile(str(target), "wb", template=src) as dst:
            for read in src.fetch(chrom, lo, hi):
                reason = exclusion(read, mapq, *filters)
                if reason:
                    excluded[reason] += 1
                    if reason == "supplementary":
                        omitted_ends.extend(breakpoints(read, lo, hi))
                    continue
                if not ignore_rg and (not read.has_tag("RG") or read.get_tag("RG") not in known):
                    raise _Check(
                        tr(
                            "Missing RG or SM. Ignore read groups only if the alignments and VCF are known to describe the same sample."
                        )
                    )
                if not read.is_supplementary:
                    left = min(left, read.reference_start)
                    right = max(right, read.reference_end or 0)
                for tag in ("HP", "PS", "PC"):
                    read.set_tag(tag, None)
                dst.write(read)
                count += 1
    if right <= left:
        raise _Check(tr("No primary reads in the region to haplotag."))
    pysam.index("-c", str(target))
    return next(iter(names), None), left, right, count, excluded, omitted_ends


def local_vcf(path, directory, chrom, left, right):
    """Keep indexed VCFs seekable. Plain gzip cannot be sought with htslib."""
    indexes = [p for p in (Path(str(path) + ext) for ext in (".tbi", ".csi")) if p.is_file()]
    if indexes and all(p.stat().st_mtime_ns >= path.stat().st_mtime_ns for p in indexes):
        return path
    with path.open("rb") as stream:
        if stream.read(2) != b"\x1f\x8b":
            return path
    target = directory / "interval.vcf"
    prefix = chrom.encode() + b"\t"
    try:
        with gzip.open(path, "rb") as src, target.open("wb") as dst:
            for line in src:
                if line.startswith(b"#") or (
                    line.startswith(prefix) and left < int(line.split(b"\t", 2)[1]) <= right
                ):
                    dst.write(line)
    except (EOFError, ValueError, zlib.error, gzip.BadGzipFile) as exc:
        raise _Check(tr("Unreadable VCF. Supply a plain text or BGZF-compressed VCF.")) from exc
    return target


def _markers(vcf, target, reference, chrom, left, right, sample, bam_sample, exclude_target=None):
    """Build a one-sample VCF with unambiguous diploid GTs for one phase block."""
    path = local_vcf(vcf, target.parent, chrom, left, right)
    length = reference.get_reference_length(chrom)
    markers = []
    removed = 0
    blocks = set()
    with pysam.VariantFile(str(path)) as src:
        names = list(src.header.samples)
        if not sample and len(names) != 1:
            raise _Check(tr("Select a single sample from the phased VCF."))
        sample = sample or names[0]
        if sample not in names:
            raise _Check(tr("The selected sample is absent from the VCF."))
        if bam_sample and bam_sample != sample:
            raise _Check(tr("The VCF sample name does not match the alignment SM tag."))
        if chrom in src.header.contigs:
            if src.header.contigs[chrom].length not in (None, length):
                raise _Check(tr("Contig lengths differ between the VCF and FASTA."))
        elif src.index is not None:
            raise _Check(tr("Contig absent from VCF. Check the name and genome assembly."))
        records = src.fetch(chrom, left, right) if src.index is not None else src
        for record in records:
            if record.chrom != chrom or not left <= record.start < right:
                continue
            call = record.samples[sample]
            gt = call.get("GT")
            if (
                not call.phased
                or gt not in ((0, 1), (1, 0))
                or call.get("FT") not in (None, ".", "PASS")
                or set(record.filter) - {"PASS"}
                or len(record.alleles) != 2
            ):
                continue
            ref, alt = (base.upper() for base in record.alleles)
            if ref == alt or not re.fullmatch("[ACGT]+", ref + alt):
                continue
            if reference.fetch(chrom, record.start, record.start + len(ref)).upper() != ref:
                raise _Check(tr("A VCF REF allele differs from the FASTA. Check the genome assembly."))
            if (
                exclude_target
                and record.start < exclude_target[1]
                and record.start + len(ref) >= exclude_target[0]
            ):
                removed += 1
                continue
            blocks.add((call.get("PS"), call.get("PID") if call.get("PS") is None else None))
            markers.append((record.start, ref, alt, gt))
    if not markers:
        if removed:
            raise _Check(
                tr(
                    "Cannot evaluate independent phase. No informative marker remains after excluding the target."
                )
            )
        raise _Check(
            tr(
                "No phased heterozygous biallelic marker (0|1 or 1|0, PASS or .) within the read span. Disable WhatsHap for annotation only."
            )
        )
    if len(blocks) > 1:
        raise _Check(tr("Multiple phase sets within the read span. Supply a single block."))
    ps, _ = blocks.pop()
    if ps is not None and not isinstance(ps, int):
        raise _Check(tr("FORMAT/PS must be an integer or absent."))

    header = pysam.VariantHeader()
    header.contigs.add(chrom, length=length)
    header.add_sample(sample)
    header.formats.add("GT", 1, "String", "Genotype")
    header.formats.add("PS", 1, "Integer", "Phase set")
    previous_end = -1
    with pysam.VariantFile(str(target), "wz", header=header) as dst:
        for start, ref, alt, gt in sorted(markers):
            if start < previous_end:
                raise _Check(tr("Duplicate or overlapping phased markers. Normalize the VCF."))
            previous_end = start + len(ref)
            record = dst.new_record(contig=chrom, start=start, alleles=(ref, alt))
            call = record.samples[sample]
            call["GT"] = gt
            call.phased = True
            if ps is not None:
                call["PS"] = ps
            dst.write(record)
    pysam.tabix_index(str(target), preset="vcf", csi=True)
    return len(markers), ps is not None, removed


def _run_haplotag(chrom, fasta, variants, reads, tagged, ignore_rg, lo, hi, count):
    # Both inputs have already been restricted to the panel. Use the entire
    # contig to retain flanking markers, including on the first base.
    args = [
        sys.executable,
        "-m",
        "whatshap",
        "haplotag",
        "--ignore-linked-read",
        f"--regions={chrom}",
        "--reference",
        str(fasta),
        "-o",
        str(tagged),
    ]
    if ignore_rg:
        args.append("--ignore-read-groups")
    args.extend([str(variants), str(reads)])
    result = subprocess.run(
        args,
        cwd=tagged.parent,
        env={**os.environ, "TMPDIR": str(tagged.parent)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode:
        raise _Check(tr("WhatsHap failed. Check the assembly, read groups and phased VCF."))
    pysam.index("-c", str(tagged))
    with pysam.AlignmentFile(str(tagged), "rb", require_index=True) as bam:
        if bam.count(chrom, lo, hi, read_callback="nofilter") != count:
            raise _Check(tr("WhatsHap did not return every alignment in the region."))


def _compare_assignments(original, reduced):
    """Compare labels on the same input order, without persisting read identifiers."""
    counts = dict(same=0, switched=0, lost=0, gained=0, unassigned=0)

    def key(r):
        return (
            r.query_name,
            r.flag,
            r.reference_id,
            r.reference_start,
            r.cigarstring,
            r.get_tag("RG") if r.has_tag("RG") else None,
        )

    with pysam.AlignmentFile(str(original)) as before, pysam.AlignmentFile(str(reduced)) as after:
        for a, b in zip_longest(before, after):
            if a is None or b is None or key(a) != key(b):
                return {"status": "unavailable"}
            if a.is_supplementary:  # Inherits the assignment of its primary record later.
                continue
            x = a.get_tag("HP") if a.has_tag("HP") else None
            y = b.get_tag("HP") if b.has_tag("HP") else None
            if x and y:
                status = "same" if x == y else "switched"
            elif x:
                status = "lost"
            else:
                status = "gained" if y else "unassigned"
            counts[status] += 1
    return dict(status="compared", **counts)


def haplotag(
    bam: Path,
    vcf: Path,
    fasta: Path,
    region: str,
    work: Path,
    sample: str | None = None,
    ignore_rg: bool = False,
    mapq: int = 20,
    *,
    exclude_duplicates=False,
    exclude_qcfail=False,
    exclude_mapq255=False,
    split_reads=False,
    exclude_target: tuple[int, int] | None = None,
) -> tuple[Path, dict]:
    """Return a temporary indexed BAM and non-identifying methods metadata.

    The caller owns the temporary directory and its cleanup. Region coordinates
    are one-based inclusive. Never move or index a source in place.
    """
    if not all(p and Path(p).is_file() for p in (bam, vcf, fasta)):
        raise _Check(tr("WhatsHap requires an indexed BAM or CRAM, a phased VCF and an indexed FASTA."))
    bam, vcf, fasta = (Path(p).absolute() for p in (bam, vcf, fasta))
    if not Path(str(fasta) + ".fai").is_file():
        raise _Check(tr("WhatsHap requires a FASTA index (.fai)."))
    match = re.fullmatch(r"([^:\s]+):(\d+)-(\d+)", region)
    if not match:
        raise _Check(tr("Expected a 1-based inclusive region in contig:start-end format."))
    chrom, start, end = match.groups()
    lo, hi = int(start) - 1, int(end)
    if exclude_target is not None and not (
        isinstance(exclude_target, (tuple, list))
        and len(exclude_target) == 2
        and all(type(n) is int for n in exclude_target)
        and lo < exclude_target[0] <= exclude_target[1] <= hi
    ):
        raise _Check(tr("The target excluded from phasing must lie inside the window."))
    try:
        wh_version = version("whatshap")
        folder = Path(tempfile.mkdtemp(prefix="wh-", dir=Path(work).absolute()))
        reads, variants, tagged = (folder / f for f in ("reads.bam", "markers.vcf.gz", "tagged.bam"))
        with fasta.open("rb") as stream:
            if stream.read(2) == b"\x1f\x8b" and not Path(str(fasta) + ".gzi").is_file():
                raise _Check(tr("A .gzi index is required for compressed FASTA."))
        with pysam.FastaFile(str(fasta), filepath_index=str(fasta) + ".fai") as reference:
            if chrom not in reference.references or not 0 <= lo < hi <= reference.get_reference_length(
                chrom
            ):
                raise _Check(tr("Region absent from FASTA or outside contig bounds."))
            name, left, right, count, excluded, omitted_ends = _copy_reads(
                bam,
                reads,
                chrom,
                lo,
                hi,
                reference.get_reference_length(chrom),
                ignore_rg,
                mapq,
                (exclude_duplicates, exclude_qcfail, exclude_mapq255, split_reads),
                fasta,
            )
            n_markers, explicit_ps, removed = _markers(
                vcf, variants, reference, chrom, left, right, sample, name, exclude_target
            )

        _run_haplotag(chrom, fasta, variants, reads, tagged, ignore_rg, lo, hi, count)
        comparison = None
        if removed:
            # The full set may span two phase blocks even when the reduced
            # set is valid. Do not mix those assignments to make a comparison.
            full = folder / "full.vcf.gz"
            baseline = folder / "baseline.bam"
            try:
                with pysam.FastaFile(str(fasta), filepath_index=str(fasta) + ".fai") as reference:
                    _markers(vcf, full, reference, chrom, left, right, sample, name)
                _run_haplotag(chrom, fasta, full, reads, baseline, ignore_rg, lo, hi, count)
                comparison = _compare_assignments(baseline, tagged)
            except _Check:
                comparison = {"status": "unavailable"}
        elif exclude_target:
            comparison = {"status": "no_overlap"}
        return tagged, {
            "method": "WhatsHap haplotag",
            "version": wh_version,
            "ignore_read_groups": ignore_rg,
            "ignore_linked_read": True,
            "markers": n_markers,
            "explicit_PS": explicit_ps,
            "selection": "Biallelic 0|1 or 1|0, PASS or ., one phase block, eligible primary read span",
            "excluded_target": list(exclude_target) if exclude_target else None,
            "excluded_markers": removed,
            "comparison": comparison,
            "previous_HP_removed": True,
            "excluded_before_tagging": excluded,
            "omitted_ends": omitted_ends,
        }
    except PackageNotFoundError:
        raise _Check(tr("WhatsHap is missing from this Python environment.")) from None
    except _Check:
        raise
    except (OSError, ValueError, KeyError, TypeError, EOFError, NotImplementedError, pysam.SamtoolsError):
        raise _Check(tr("Haplotagging failed. Check the files, their indexes and the VCF.")) from None
