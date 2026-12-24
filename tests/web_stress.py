"""Generate an indexed synthetic test file in a new disposable directory."""

import sys
from array import array
from pathlib import Path

import pysam


def make_fixture(folder):
    folder.mkdir()
    bam = folder / "large.bam"
    header = {
        "HD": {"VN": "1.6", "SO": "coordinate"},
        "SQ": [{"SN": "background", "LN": 300_000_000}]
        + [{"SN": name, "LN": 2_000_000} for name in ("edge", "dense", "caps", "overflow")],
        "RG": [{"ID": "synth", "SM": "synthetic"}],
    }
    # Uncompressed BGZF puts the first requested interval beyond the 256 MiB fetch budget.
    with pysam.AlignmentFile(bam, "wb0", header=header) as out:

        def template(tid, cigar, length, hp=0):
            read = pysam.AlignedSegment(out.header)
            read.query_sequence = ("ACGT" * ((length + 3) // 4))[:length]
            read.query_qualities = array("B", [38]) * length
            read.reference_id = tid
            read.mapping_quality = 60
            read.cigarstring = cigar
            read.set_tag("RG", "synth")
            if hp:
                read.set_tag("HP", hp)
                read.set_tag("PS", 123)
            return read

        def write(read, index, start):
            read.reference_start = start
            read.query_name = f"synthetic_{read.reference_id}_{index}"
            out.write(read)

        background = template(0, "10000M", 10000)
        for i in range(22000):
            write(background, i, 10000 * i)
        edge = [template(1, "49996M5D49999M", 99995, 1), template(1, "100000M", 100000, 2)]
        for i in range(60):
            write(edge[i % 2], i, 0)
        dense = [template(2, "100M", 100, hp) for hp in (1, 2)]
        for i in range(20000):
            write(dense[i % 2], i, 200)
        write(dense[0], 20000, 300)
        caps = [template(3, "100M", 100, hp) for hp in (1, 2, 0, 0)]
        for i in range(2000):
            write(caps[i // 500], i, 200)
        overflow = template(4, "100M", 100, 1)
        for i in range(501):
            write(overflow, i, 1000)

    pysam.index(str(bam))
    pysam.index("-c", str(bam))
    assert bam.stat().st_size > 256 * 1024**2
    print(f"Synthetic BAM, {bam.stat().st_size:,} bytes")
    with pysam.AlignmentFile(bam) as source:
        assert source.count("edge", 0, 100000) == 60
        assert source.count("dense", 200, 300) == 20000
        assert source.count("dense", 200, 301) == 20001
        assert source.count("caps", 200, 300) == 2000
        assert source.count("overflow", 1000, 1100) == 501


if __name__ == "__main__":
    make_fixture(Path(sys.argv[1]))
