"""Read inputs only. Temporary index files belong to the current job."""

from __future__ import annotations

import gzip
import os
import re
import zlib
from pathlib import Path

import pysam

from .messages import tr
from .sidecars import sidecars


def local(value, *, follow=True):
    """Translate a local Windows or Linux path without invoking a shell."""
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError(tr("A local path is required."))
    name = str(value).strip().replace("\\", "/")
    if name.startswith("//") or "://" in name:
        raise ValueError(tr("Only local paths are accepted."))
    if re.match(r"^[A-Za-z]:/", name):
        name = "/mnt/" + name[0].lower() + "/" + name[3:]
    elif re.match(r"^[A-Za-z]:", name):
        raise ValueError(tr("Specify an absolute Windows path after the drive letter."))
    path = Path(name).expanduser().absolute()
    return path.resolve() if follow else path


def new_target(value):
    target = local(value, follow=False)
    if os.path.lexists(target) or target.name in ("", ".", ".."):
        raise ValueError(tr("The output directory already exists. Choose a new name."))
    return target


def source_stamp(path, role):
    """Private cache identity. Sidecar changes must invalidate their aliases too."""
    stamp = []
    for file in [path, *sidecars(path, role)]:
        try:
            stat = file.stat()
            stamp.append(
                (str(file), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            )
        except FileNotFoundError:
            if file == path:
                raise ValueError(tr("A source file is no longer accessible.")) from None
    return tuple(stamp)


def inspect_bam(path):
    """Read the dictionary only. Do not fetch a region or create an index."""
    try:
        with pysam.AlignmentFile(str(input_file(path, "BAM")), "rb") as bam:
            if not bam.is_bam:
                raise ValueError(tr("Expected a BAM file."))
            return dict(zip(bam.references, bam.lengths))
    except (OSError, ValueError) as exc:
        raise ValueError(tr("Unreadable or truncated BAM, or missing contig dictionary.")) from exc


def known_as(name, contigs):
    """The same chromosome under the other common convention, such as chr9 for 9."""
    bare = re.sub("^chr", "", name, flags=re.IGNORECASE)
    names = ("M", "MT") if bare.upper() in ("M", "MT") else (bare,)
    known = {contig.casefold(): contig for contig in contigs}
    for candidate in names:
        for prefix in ("chr", ""):
            if (prefix + candidate).casefold() in known:
                return known[(prefix + candidate).casefold()]
    return None


def input_file(value, label):
    path = local(value)
    if not path.is_file():
        raise ValueError(tr("{} file missing. Check the local path.", label))
    return path


def indexed_bam(path, work, chrom, start, end, progress=lambda step: None):
    alias = work / "reads.bam"
    alias.symlink_to(path)
    try:
        source = pysam.AlignmentFile(str(alias), "rb")
    except (OSError, ValueError) as exc:
        raise ValueError(tr("Unreadable or truncated BAM. Check the file.")) from exc
    with source as bam:
        if not bam.is_bam:
            raise ValueError(tr("Expected a BAM file."))
        if chrom not in bam.references:
            if known := known_as(chrom, bam.references):
                raise ValueError(tr("Contig absent from BAM. This file calls it {}.", known))
            raise ValueError(tr("Contig absent from BAM. Use the exact name, including any chr prefix."))
        if end > bam.get_reference_length(chrom):
            raise ValueError(tr("The requested end exceeds the contig length."))
    for ext in (".csi", ".bai"):
        for candidate in (Path(str(path) + ext), path.with_suffix(ext)):
            if not candidate.is_file() or candidate.stat().st_mtime_ns < path.stat().st_mtime_ns:
                continue
            index = Path(str(alias) + ext)
            index.symlink_to(candidate)
            try:
                with pysam.AlignmentFile(str(alias), "rb", require_index=True) as bam:
                    next(bam.fetch(chrom, start - 1, end), None)
                return alias, "existing " + ext
            except (OSError, ValueError):
                index.unlink()
    progress(tr("Building a temporary BAM index"))
    try:
        pysam.index("-c", str(alias))
    except pysam.SamtoolsError as exc:
        raise ValueError(tr("Indexing failed. Check BAM integrity and coordinate sorting.")) from exc
    return alias, "temporary .csi"


def index_warning(path, index, role="bam"):
    """Rebuilding an index at each run can take minutes. Never do it silently."""
    if not index or not index.startswith("temporary"):
        return []
    if role == "fasta":
        return [tr("The FASTA index is missing or older than the FASTA. A temporary index was built.")]
    if any(file.is_file() for file in sidecars(path, "bam")):
        return [tr("The BAM index is older than the BAM or unreadable. A temporary index was built.")]
    return [tr("No BAM index found. A temporary index was built.")]


def indexed_fasta(path, work):
    with path.open("rb") as src:
        compressed = src.read(2) == b"\x1f\x8b"
    alias = work / ("reference.fa.gz" if compressed else "reference.fa")
    alias.symlink_to(path)
    indexes = [".fai", ".gzi"] if compressed else [".fai"]
    if all(
        Path(str(path) + x).is_file() and Path(str(path) + x).stat().st_mtime_ns >= path.stat().st_mtime_ns
        for x in indexes
    ):
        for ext in indexes:
            Path(str(alias) + ext).symlink_to(Path(str(path) + ext))
        return alias, "existing"
    try:
        pysam.faidx(str(alias))
    except pysam.SamtoolsError as exc:
        raise ValueError(tr("FASTA indexing failed. Use a valid plain text or BGZF FASTA.")) from exc
    return alias, "temporary"


def bed_features(path, chrom, start, end):
    try:
        return _bed_features(path, chrom, start, end)
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as exc:
        raise ValueError(tr("Unreadable BED. Supply UTF-8 text, plain or gzip-compressed.")) from exc


def _bed_features(path, chrom, start, end):
    items = []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as src:
        for i, line in enumerate(src, 1):
            if not line.strip() or line.startswith(("#", "track ", "browser ")):
                continue
            fields = line.rstrip("\r\n").split("\t")
            try:
                a, b = int(fields[1]), int(fields[2])
                if a < 0 or a >= b:
                    raise ValueError()
            except (IndexError, ValueError):
                raise ValueError(
                    tr(
                        "Invalid BED at line {}. Use at least three tab-separated columns and a zero-based start.",
                        i,
                    )
                ) from None
            if fields[0] == chrom and a < end and b >= start:
                label = fields[3] if len(fields) > 3 and fields[3] != "." else ""
                items.append((max(start - 1, a), min(end, b), label))
    return sorted(items)


def variant_positions(path, chrom, start, end):
    """Only site anchors are drawn. No sample genotypes or allele identities."""
    sites = set()
    try:
        with pysam.VariantFile(str(path)) as vcf:
            if vcf.index is not None:
                if chrom not in vcf.header.contigs:
                    return []
                records = vcf.fetch(chrom, start - 1, end)
            else:
                records = vcf
            for rec in records:
                if (
                    rec.contig == chrom
                    and start <= rec.pos <= end
                    and rec.alts
                    and (not rec.filter or "PASS" in rec.filter)
                ):
                    sites.add(rec.pos - 1)
    except (OSError, ValueError, NotImplementedError) as exc:
        raise ValueError(tr("Unreadable VCF. Supply a plain text or BGZF-compressed VCF.")) from exc
    return sorted(sites)
