"""Rebuild the wholly synthetic ReadPlate demonstration, using no other input.

All positions in the simulation are 1-based inclusive except BAM and BED fields.
The three disjoint read clusters have independent, known phase sets.
"""

import argparse
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import pysam

from .examples import CLIP_AFTER, CONTIG, DELETION, SMALL_DELETION, SNP

SAMPLE = "SYNTHETIC"
BASES = "ACGT"
# PS, visible interval, informative SNPs (position, haplotype carrying ALT).
WINDOWS = (
    (801, 1001, 1360, ((801, 1), (909, 2))),
    (2801, 3001, 3096, ((2801, 2), (2909, 1))),
    (4801, 5001, 5420, ((4801, 1), (4909, 1), (SNP, 2))),
)
EXONS = ((1068, 1119), (1166, 1211), (1298, 1385), (3024, 3081), (4930, 5040), (5196, 5339))
# No simulated error may alter the counts at the events shown in the examples.
QUIET = (DELETION, SMALL_DELETION, (SNP, SNP))


def _alt(base: str) -> str:
    return {"A": "G", "C": "T", "G": "A", "T": "C"}[base]


def _alignment(rng, template, left, right, hp):
    """Simulate CIGARs first, then derive the sequence from the operations."""
    first = left - rng.randint(251, 465)
    last = right + rng.randint(95, 295)
    events = []  # (first reference position, SAM operation, length)
    if left == 1001 and hp == 1:
        # Some shorter gaps end before the right boundary.
        start, end = DELETION
        short = 0 if rng.random() < 0.7 else rng.randint(1, 26)
        events.append((start, 2, end - start + 1 - short))
    elif left == 3001 and hp == 1:
        start, end = SMALL_DELETION
        events.append((start, 2, end - start + 1))
    elif left == 5001 and hp == 2:
        # These reads start at the breakpoint and carry their clip on the left.
        first = CLIP_AFTER + (1 if rng.random() < 0.82 else rng.randint(-3, 6))
        length = rng.randint(38, 64) if rng.random() < 0.9 else rng.randint(66, 110)
        events.append((first, 4, length))

    # Independent sequencing errors, avoiding markers and simulated breakpoints.
    # These are genuine alignment operations, not decoration added to a figure.
    for pos in range(max(left, first + 5), min(last, right) + 1):
        if any(a - 3 <= pos <= b + 3 for a, b in QUIET):
            continue
        if pos > last - 4 or (events and abs(pos - events[-1][0]) <= 4):
            continue
        u = rng.random()
        if u < 0.0026:
            events.append((pos, 2, rng.choice((1, 1, 1, 2, 3))))
        elif u < 0.0034:
            events.append((pos, 1, rng.choice((1, 2, 3, 5, 7))))

    cigar = []
    bases = []
    cursor = first
    for pos, op, length in sorted(events):
        if pos > cursor:
            cigar.append((0, pos - cursor))
            bases.append(template[cursor - 1 : pos - 1])
        cigar.append((op, length))
        if op == 2:
            cursor = pos + length
        else:
            cursor = pos
            bases.append("".join(rng.choices(BASES, k=length)))
    if cursor <= last:
        cigar.append((0, last + 1 - cursor))
        bases.append(template[cursor - 1 : last])
    return first, cigar, "".join(bases)


def _write(folder: Path) -> None:
    rng = Random(7128)
    ref = "".join(rng.choices(BASES, k=6000))
    fa = folder / "reference.fa"
    fa.write_text(
        f">{CONTIG}\n" + "".join(ref[i : i + 60] + "\n" for i in range(0, len(ref), 60)),
        encoding="ascii",
        newline="\n",
    )
    pysam.faidx(str(fa))
    bed = "".join(f"{CONTIG}\t{a - 1}\t{b}\tEx{i}\n" for i, (a, b) in enumerate(EXONS, 1))
    (folder / "exons.bed").write_text(bed, encoding="ascii", newline="\n")
    header = pysam.AlignmentHeader.from_dict(
        {
            "HD": {"VN": "1.6", "SO": "coordinate"},
            "SQ": [{"SN": CONTIG, "LN": len(ref)}],
            "RG": [{"ID": "sim", "SM": SAMPLE, "PL": "ONT"}],
            "CO": ["ReadPlate synthetic simulation. No biological data."],
        }
    )
    reads = []
    with (folder / "variants.vcf").open("w", encoding="ascii", newline="\n") as vcf:
        vcf.write(
            "##fileformat=VCFv4.2\n"
            "##source=ReadPlateSimulation\n"
            f"##contig=<ID={CONTIG},length={len(ref)}>\n"
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{SAMPLE}\n"
        )
        for ps, left, right, markers in WINDOWS:
            templates = {1: list(ref), 2: list(ref)}
            for pos, alt_hp in markers:
                base = ref[pos - 1]
                alt = _alt(base)
                templates[alt_hp][pos - 1] = alt
                gt = "1|0" if alt_hp == 1 else "0|1"
                vcf.write(f"{CONTIG}\t{pos}\t.\t{base}\t{alt}\t60\tPASS\t.\tGT:PS\t{gt}:{ps}\n")
            for hp in (1, 2):
                template = "".join(templates[hp])
                for i in range(120):
                    first, cigar, seq = _alignment(rng, template, left, right, hp)
                    rec = pysam.AlignedSegment(header)
                    rec.query_name = f"sim{len(reads) + 1:05d}"
                    rec.flag = rng.choice((0, 16))
                    rec.reference_id = 0
                    rec.reference_start = first - 1
                    rec.mapping_quality = 60
                    rec.cigartuples = cigar
                    # SAM stores reverse-strand alignments in reference orientation.
                    rec.query_sequence = seq
                    rec.query_qualities = [35] * len(seq)
                    rec.set_tag("RG", "sim")
                    if left != 5001 or i >= 8:
                        rec.set_tag("HP", hp)
                        rec.set_tag("PS", ps)
                    reads.append(rec)

    reads.sort(key=lambda r: r.reference_start)
    for name in ("demo.bam", "untagged.bam"):
        path = folder / name
        with pysam.AlignmentFile(str(path), "wb", header=header) as bam:
            for rec in reads:
                if name == "untagged.bam":
                    rec.set_tag("HP", None)
                    rec.set_tag("PS", None)
                bam.write(rec)
        pysam.index(str(path))


def generate(folder: Path) -> None:
    """Create missing files, allowing identical reruns and refusing overwrites."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        _write(Path(temp))
        missing = []
        for src in Path(temp).iterdir():
            dst = folder / src.name
            if not dst.exists():
                missing.append((src, dst))
            elif dst.stat().st_size != src.stat().st_size or dst.read_bytes() != src.read_bytes():
                raise FileExistsError(f"Refusing to overwrite a different file at {dst}")
        for src, dst in missing:
            with dst.open("xb") as out:
                out.write(src.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the synthetic ReadPlate fixtures.")
    parser.add_argument("folder", type=Path, nargs="?", default=Path("examples/data"))
    generate(parser.parse_args().folder)
