"""Convert a synthetic BAM to an indexed CRAM with the installed engine environment."""

import sys

import pysam


def convert(bam, fasta, cram):
    pysam.view(
        "--no-PG", "-T", str(fasta), "-O", "CRAM,version=3.0", "-o", str(cram), str(bam), catch_stdout=False
    )
    pysam.index(str(cram))


if __name__ == "__main__":
    convert(*sys.argv[1:])
