"""Time regional inspection on two temporary synthetic BAMs under Linux or WSL."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

import pysam

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from readplate import __version__
from readplate.brief import survey
from readplate.engine import Session


def fixture(path, count, clipped):
    header = dict(HD={"VN": "1.6", "SO": "coordinate"}, SQ=[dict(SN="synDeep", LN=2000)])
    with pysam.AlignmentFile(str(path), "wb", header=header) as out:
        for i in range(count):
            read = pysam.AlignedSegment(out.header)
            read.query_name = f"synthetic-{i:08d}"
            read.reference_id = 0
            read.reference_start = 550
            read.mapping_quality = 60
            if clipped:
                read.cigarstring = "260M40S"
            elif i % 10 == 0:
                read.cigarstring = "120M80D180M"
            elif i % 25 == 0:
                read.cigarstring = "150M32I118M"
            else:
                read.cigarstring = "300M"
            read.query_sequence = "ACGT" * 75
            read.set_tag("HP", 1 + i % 2)
            read.set_tag("PS", 100)
            out.write(read)
    pysam.index(str(path))


def measure(path, count, clipped, repeats=3):
    fixture(path, count, clipped)
    times, digests = [], set()
    for _ in range(repeats):
        start = perf_counter()
        with Session() as session:
            answer = survey(session, str(path), {"region": "synDeep:501-1000"})
        times.append(perf_counter() - start)
        if sum(answer["eligible"].values()) != count:
            raise RuntimeError("The survey lost eligible alignments.")
        digests.add(hashlib.sha256(json.dumps(answer, sort_keys=True).encode()).hexdigest())
    if len(digests) != 1:
        raise RuntimeError("Repeated inspections returned different reports.")
    return dict(
        reads=count,
        median_seconds=round(median(times), 3),
        seconds=[round(t, 3) for t in times],
        report_sha256=digests.pop(),
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="readplate-survey-") as work:
        report = {"readplate": __version__}
        for name, count, clipped in (("softclips", 8_000, True), ("deep", 1_000_000, False)):
            report[name] = measure(Path(work) / f"{name}.bam", count, clipped)
        print(json.dumps(report, indent=2))
