"""Local CRAM access. Never let a header choose a reference for decoding."""

from __future__ import annotations

import gzip
import hashlib
import zlib
from contextlib import contextmanager
from pathlib import Path

import pysam

from .messages import tr


def is_cram(path):
    path = Path(path)
    if path.suffix.lower() in (".cram", ".bam"):
        return path.suffix.lower() == ".cram"
    with path.open("rb") as stream:
        return stream.read(4) == b"CRAM"


def require_reference(path, fasta):
    if is_cram(path) and not fasta:
        raise ValueError(tr("CRAM decoding requires the original local reference FASTA. Use --fasta."))


def check_cram(path):
    # AlignmentFile.check_truncation only checks BGZF. Require the CRAM EOF container too.
    try:
        with path.open("rb") as stream:
            if stream.read(6) not in (b"CRAM\x02\x01", b"CRAM\x03\x00", b"CRAM\x03\x01"):
                raise ValueError(tr("Expected a CRAM 2.1, 3.0 or 3.1 file."))
        pysam.quickcheck(str(path))
    except (OSError, pysam.SamtoolsError):
        raise ValueError(tr("Unreadable or truncated CRAM. Check the original file.")) from None


def valid_crai(index, size, contigs):
    """Check all rows before passing offsets to HTSlib. No records are decoded."""
    try:
        with index.open("rb") as stream:
            compressed = stream.read(2) == b"\x1f\x8b"
        opener = gzip.open if compressed else open
        previous = 0
        with opener(index, "rb") as stream:
            while line := stream.readline(256):
                if len(line) >= 256:
                    return False
                tid, start, span, container, offset, length = map(int, line.split())
                if not (-1 <= tid < contigs and 26 <= container < size and container >= previous):
                    return False
                if offset < 0 or length <= 0 or container + offset + length > size:
                    return False
                if tid >= 0 and (start < 1 or span < 0):
                    return False
                previous = container
        return previous > 0
    except (ValueError, EOFError, OSError, zlib.error):
        return False


def _reference_md5(ref, chrom, length):
    """SAM M5 is a sequence identifier. Bound memory even on a whole chromosome."""
    digest = hashlib.md5(usedforsecurity=False)
    chunk = 4 * 1024 * 1024
    for start in range(0, length, chunk):
        end = min(start + chunk, length)
        bases = ref.fetch(chrom, start, end)
        if len(bases) != end - start:
            raise ValueError(tr("Incomplete FASTA sequence for this window."))
        digest.update(bases.upper().encode("ascii"))
    return digest.hexdigest()


def check_reference(path, fasta, chrom, cache):
    """Validate the entire dictionary before HTSlib can decode a multi-reference slice.

    Cache only sequence identifiers within the owning Session. Its private FASTA
    alias is replaced on any change to the source file or either index.
    """
    require_reference(path, fasta)
    try:
        with (
            path.open("rb") as stream,
            pysam.AlignmentFile(stream.fileno(), "rc") as source,
            pysam.FastaFile(str(fasta), filepath_index=str(fasta) + ".fai") as ref,
        ):
            lengths = dict(zip(ref.references, ref.lengths))
            if chrom not in source.references or any(
                lengths.get(name) != length for name, length in zip(source.references, source.lengths)
            ):
                raise ValueError(tr("Use the original FASTA with all CRAM contigs and matching lengths."))
            entry = next(sq for sq in source.header.to_dict()["SQ"] if sq["SN"] == chrom)
            expected = entry.get("M5")
            if not expected:
                return False
            key = (fasta, chrom)
            if key not in cache:
                cache[key] = _reference_md5(ref, chrom, lengths[chrom])
            if cache[key] != expected.lower():
                raise ValueError(tr("The FASTA sequence differs from the CRAM reference (M5 mismatch)."))
            return True
    except (OSError, KeyError, StopIteration, UnicodeError):
        raise ValueError(tr("Cannot verify the CRAM reference. Check the FASTA and its index.")) from None


def reference_warnings(verified):
    if verified is False:
        return [tr("No M5 checksum for this CRAM contig. Confirm the original FASTA before interpreting.")]
    return []


def reference_methods(verified):
    status = (
        "The selected FASTA contig matched the CRAM header M5 checksum."
        if verified
        else "The selected CRAM contig had no header M5 checksum."
    )
    return "CRAM alignments were decoded with the supplied local FASTA. " + status


@contextmanager
def open_alignment(path, fasta):
    """Use a local indexed reference explicitly on every CRAM read path."""
    cram = is_cram(path)
    require_reference(path, fasta)
    if cram and not Path(str(fasta) + ".fai").is_file():
        raise ValueError(tr("FASTA index (.fai) missing."))
    try:
        with pysam.AlignmentFile(
            str(path),
            "rc" if cram else "rb",
            require_index=True,
            reference_filename=str(fasta) if cram else None,
        ) as source:
            if source.is_cram != cram or not (source.is_cram or source.is_bam):
                raise ValueError(tr("The alignment format does not match the file extension."))
            yield source
    except OSError:
        if not cram:
            raise
        raise ValueError(tr("CRAM decoding failed. Check the CRAM, CRAI and original FASTA.")) from None
