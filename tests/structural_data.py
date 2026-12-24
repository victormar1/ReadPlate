"""Hand-built molecules with structural events, shared by several test modules.

Every simulated molecule is a list of reference intervals with a strand, in
the order of the molecule. The records follow from it, never from the engine.
"""

import sys
import tempfile
import unittest
from pathlib import Path

import pysam

from readplate.alignments import extract

LENGTH = 60_000
CONTIGS = ("synA", "synB")


def records(name, pieces, *, reverse=False, primary=None, tags=None, mapq=None, hard=True):
    """Align one molecule. A piece is (contig, start, end, strand), 0-based half-open.

    An integer piece stands for bases of the molecule that align nowhere.
    """
    if reverse:  # The other strand of the same molecule, as sequenced half of the time.
        pieces = [p if isinstance(p, int) else (*p[:3], "-" if p[3] == "+" else "+") for p in pieces[::-1]]
    total = sum(p if isinstance(p, int) else p[2] - p[1] for p in pieces)
    aligned, offset = [], 0
    for piece in pieces:
        if isinstance(piece, int):
            offset += piece
            continue
        contig, start, end, strand = piece
        before, after = offset, total - offset - (end - start)
        aligned.append((contig, start, end, strand, before, after))
        offset += end - start
    if primary is None:
        primary = max(range(len(aligned)), key=lambda i: aligned[i][2] - aligned[i][1])
    result = []
    for i, (contig, start, end, strand, before, after) in enumerate(aligned):
        clip = "S" if i == primary or not hard else "H"
        left, right = (after, before) if strand == "-" else (before, after)
        cigar = (f"{left}{clip}" if left else "") + f"{end - start}M" + (f"{right}{clip}" if right else "")
        flag = (0 if i == primary else 2048) | (16 if strand == "-" else 0)
        result.append(
            dict(
                name=name,
                contig=contig,
                start=start,
                cigar=cigar,
                flag=flag,
                mapq=60 if mapq is None else mapq[i],
                tags=dict(tags or {}) if i == primary else {},
            )
        )
    for i, record in enumerate(result):
        others = [r for j, r in enumerate(result) if j != i]
        if others:
            record["tags"]["SA"] = "".join(
                f"{r['contig']},{r['start'] + 1},{'-' if r['flag'] & 16 else '+'},"
                f"{r['cigar'].replace('H', 'S')},{r['mapq']},0;"
                for r in others
            )
    return result


def write(path, items):
    header = {
        "HD": {"VN": "1.6", "SO": "coordinate"},
        "SQ": [{"SN": name, "LN": LENGTH} for name in CONTIGS],
        "RG": [{"ID": "g", "SM": "s"}],
    }
    with pysam.AlignmentFile(str(path), "wb", header=header) as out:
        for item in sorted(items, key=lambda r: (CONTIGS.index(r["contig"]), r["start"])):
            read = pysam.AlignedSegment(out.header)
            read.query_name, read.flag = item["name"], item["flag"]
            read.reference_id, read.reference_start = CONTIGS.index(item["contig"]), item["start"]
            read.mapping_quality, read.cigarstring = item["mapq"], item["cigar"]
            read.query_sequence = "A" * read.infer_query_length()
            read.set_tag("RG", "g")
            for tag, value in item["tags"].items():
                read.set_tag(tag, value)
            out.write(read)
    pysam.index(str(path))
    return path


HP1, HP2 = {"HP": 1, "PS": 5}, {"HP": 2, "PS": 5}


def inversion():
    whole = [("synA", 9500, 11000, "+"), ("synA", 11000, 13000, "-"), ("synA", 13000, 14000, "+")]
    left = [("synA", 9000, 11000, "+"), ("synA", 12200, 13000, "-")]
    right = [("synA", 11000, 11900, "-"), ("synA", 13000, 15000, "+")]
    shifted = [("synA", 9400, 11003, "+"), ("synA", 12100, 12998, "-")]
    return [
        *(records(f"whole{i}", whole, reverse=i % 2 == 1, tags=HP1) for i in range(4)),
        *(records(f"left{i}", left, reverse=i % 2 == 1, tags=HP1) for i in range(3)),
        *(records(f"right{i}", right, tags=HP1) for i in range(2)),
        records("shifted", shifted, tags=HP1),
        # Reference reads. The first two cross one boundary each, the third both of them.
        records("ref-left", [("synA", 9000, 12500, "+")], tags=HP2),
        records("ref-right", [("synA", 11500, 15000, "+")], tags=HP2),
        records("ref-both", [("synA", 9000, 15000, "+")], tags=HP2),
        # Five bases past the boundary do not show that the reference continues.
        records("short", [("synA", 9000, 11005, "+")], tags=HP2),
        # Inside the interval and away from both boundaries.
        records("inside", [("synA", 11500, 12500, "+")], tags=HP2),
    ]


def duplication():
    whole = [("synA", 9500, 13000, "+"), ("synA", 11000, 14500, "+")]
    crossing = [("synA", 11800, 13000, "+"), ("synA", 11000, 11700, "+")]
    return [
        *(records(f"whole{i}", whole, reverse=i % 2 == 1, tags=HP1) for i in range(5)),
        *(records(f"crossing{i}", crossing, tags=HP1) for i in range(2)),
        # Compatible with both alleles, since the first copy continues into the second.
        records("one-side", [("synA", 9200, 12000, "+")], tags=HP2),
        records("spanning", [("synA", 9200, 15000, "+")], tags=HP2),
    ]


def insertion():
    def one(name, cigar, tags, start=9000):
        return [dict(name=name, contig="synA", start=start, cigar=cigar, flag=0, mapq=60, tags=tags)]

    return [
        *(one(f"exact{i}", "2000M320I2000M", HP1) for i in range(4)),
        one("shifted", "2004M317I2000M", HP1),
        one("elsewhere", "2030M200I2000M", HP1),
        records("split", [("synA", 9000, 11000, "+"), 320, ("synA", 11000, 13000, "+")], tags=HP1),
        one("reference", "2000M4I2000M", HP2),
        one("ends", "2000M300S", HP2),
    ]


def translocation():
    """A balanced exchange after synA:11000 and synB:30000."""
    a, b = {"HP": 1, "PS": 5}, {"HP": 2, "PS": 5}
    return [
        *(
            records(
                f"ab{i}",
                [("synA", 9500, 11000, "+"), ("synB", 30000, 31000, "+")],
                reverse=i % 2 == 1,
                tags=a,
            )
            for i in range(4)
        ),
        *(
            records(f"ba{i}", [("synB", 28000, 30000, "+"), ("synA", 11000, 12000, "+")], tags=b)
            for i in range(3)
        ),
        *(records(f"a{i}", [("synA", 9000, 13000, "+")], tags=b) for i in range(2)),
        records("b", [("synB", 28000, 32000, "+")], tags=a),
    ]


class RearrangementTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def bam(self, *molecules, name="reads"):
        return write(self.root / f"{name}.bam", [r for molecule in molecules for r in molecule])

    def target(self, path, region=("synA", 9001, 16000), **options):
        data = extract(path, *region, split_reads=True, **options)
        return data["analysis"]["target"], data


if __name__ == "__main__":
    kinds = dict(
        inversion=inversion, duplication=duplication, insertion=insertion, translocation=translocation
    )
    write(sys.argv[2], [record for molecule in kinds[sys.argv[1]]() for record in molecule])
