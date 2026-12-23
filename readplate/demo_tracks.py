"""Wholly synthetic, optional supplementary and modification tracks."""

from array import array

import pysam


def synthetic_bam(folder):
    """Create a small coordinate-sorted fixture for the optional tracks."""
    header = {
        "HD": {"SO": "coordinate"},
        "SQ": [{"SN": "synA", "LN": 500}],
        "RG": [{"ID": "simGroup", "SM": "PRIVATE_ALIAS"}],
    }
    path = folder / "test-special.bam"
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    with pysam.AlignmentFile(path, "wb", header=header) as bam:

        def add(name, first, cigar, *, flag=0, seq=None, mq=60, sa=None, mm=None, ml=None, mn=None):
            read = pysam.AlignedSegment(bam.header)
            read.query_name = "sim_private_" + name
            read.reference_id = 0
            read.reference_start = first - 1
            read.flag = flag
            read.cigarstring = cigar
            read.mapping_quality = mq
            read.query_sequence = seq or "A" * read.infer_query_length()
            read.set_tag("RG", "simGroup")
            for key, value in (("SA", sa), ("MM", mm), ("MN", mn)):
                if value is not None:
                    read.set_tag(key, value)
            if ml is not None:
                read.set_tag("ML", array("B", ml))
            bam.write(read)

        add("n1", 1, "10M40N25M")
        add("n2", 1, "10M40N25M", flag=16)
        add("d", 1, "10M40D25M")
        add("secondary", 1, "10M40N25M", flag=256)
        add("low", 1, "10M40N25M", mq=19)
        add("other", 6, "15M12N8M")
        add("n3", 8, "30M72N10M")
        add("unanchored", 10, "15M20N")
        # Primary and supplementary exist in the requested window for three
        # names. Only one has a reciprocal description on the same mate.
        add("pair", 11, "20M15S", sa="synA,81,-,15M20S,60,0;")
        add("nonreciprocal", 11, "20M15S", sa="synA,81,-,20S15M,60,0;")
        add("mismatch", 11, "20M15S", flag=64, sa="synA,81,-,20S15M,60,0;")
        add("phantom", 11, "20M15S", sa="synA,88,-,20S15M,60,0;")
        add("cross", 11, "20M15S", sa="elsewhere,99,+,15S20M,60,0;")
        add("invalidsa", 11, "20M15S", sa="invalid;")
        # All six query positions are explicitly tagged. A left clip and
        # insertion are unmapped. D and N advance the reference, not SEQ.
        add(
            "mixed",
            21,
            "1S1M1I1M3D1M2N1M",
            seq="CCCCCC",
            mm="C+m?,0,0,0,0,0,0;",
            ml=[190, 128, 255, 127, 231, 201],
        )
        add("unknown", 21, "3M", seq="CCC", mm="C+m?,0;")
        add("omitted", 21, "3M", seq="CCC", mm="C+m?;")
        add("wrong_mn", 21, "3M", seq="CCC", mm="C+m?,0;", ml=[235], mn=4)
        # Original sequence ACCGCT, stored as its reverse complement.
        add("reverse", 31, "6M", seq="AGCGGT", flag=16, mm="C+m?,0,1;", ml=[5, 250])
        add("pair", 81, "15M20S", flag=2048 + 16, seq="T" * 35, sa="synA,11,+,20M15S,60,0;")
        add("nonreciprocal", 81, "20S15M", flag=2048 + 16)
        add("mismatch", 81, "20S15M", flag=2048 + 16 + 128, sa="synA,11,+,20M15S,60,0;")
        add("notsupp", 81, "5M20N5M", flag=2048)
    return path
