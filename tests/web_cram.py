"""Create CRAM fixtures from synthetic alignments in an empty scratch directory."""

import sys
from pathlib import Path

import pysam


def make_fixtures(folder):
    folder.mkdir()
    data = Path("examples/data")
    ref = data / "reference.fa"

    def convert(source, dest, options):
        cram = folder / f"{dest}.cram"
        pysam.view(
            "--no-PG",
            "-T",
            str(ref),
            "-O",
            "CRAM," + options,
            "-o",
            str(cram),
            str(source),
            catch_stdout=False,
        )
        pysam.index(str(cram))

    for v in ("2.1", "3.0", "3.1"):
        convert(data / "demo.bam", v, "version=" + v)
    convert(data / "demo.bam", "embedded", "version=3.0,embed_ref=1")
    convert(data / "demo.bam", "many", "version=3.0,seqs_per_slice=30,slices_per_container=2")
    header = {
        "HD": {"VN": "1.6", "SO": "coordinate"},
        "SQ": [{"SN": "syn1", "LN": 6000}],
        "RG": [{"ID": "alpha", "SM": "sampleA"}, {"ID": "beta", "SM": "sampleB"}],
    }
    # The first four records span a deletion, an insertion, a skip, and a clip.
    # Position 1157 has one D, one N and two aligned bases. Text and float HP
    # must remain unassigned. The other sample overlaps only at the right edge.
    bam = folder / "operations.bam"
    with pysam.AlignmentFile(bam, "wb", header=header) as out:
        for i, (start, cigar, hp, group) in enumerate(
            (
                (1100, "56M5D64M", 1, "alpha"),
                (1100, "56M7I64M", 2, "alpha"),
                (1100, "56M5N64M", "1", "alpha"),
                (1100, "35S120M", 1.0, "alpha"),
                (1210, "80M", 1, "beta"),
            )
        ):
            r = pysam.AlignedSegment(out.header)
            r.query_name = f"synthetic_private_{i}"
            r.reference_id = 0
            r.reference_start = start
            r.cigarstring = cigar
            r.mapping_quality = 60
            length = r.infer_query_length()
            r.query_sequence = "T" * length
            r.query_qualities = [32] * length
            r.set_tag("RG", group)
            r.set_tag("HP", hp)
            r.set_tag("PS", 100)
            out.write(r)
    pysam.index(str(bam))
    convert(bam, "operations", "version=3.1")


if __name__ == "__main__":
    make_fixtures(Path(sys.argv[1]))
