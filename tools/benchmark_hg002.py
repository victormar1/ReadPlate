"""Reproduce the 100-locus HG002 display audit. All work files stay outside Git."""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import io
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

import pysam
from verify_hg002 import (
    CHROM,
    GROUPS,
    M5,
    alignments,
    blocks,
    check_depth,
    check_rows,
    require,
    table,
)

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "validation" / "hg002"
URLS = {
    "ont": "https://ont-open-data.s3.amazonaws.com/giab_2023.05/analysis/variant_calling/"
    "hg002_sup_all/hg002.haplotagged.bam",
    "hifi": "https://giab.s3.amazonaws.com/data/AshkenazimTrio/HG002_NA24385_son/"
    "PacBio_HiFi-Revio_20231031/HG002_PacBio-HiFi-Revio_20231031_48x_GRCh38-GIABv3.bam",
}
CATEGORIES = ("cluster", "deletion", "insertion", "repeat")


def candidates(data):
    """Select from the benchmark alone, before touching alignment records."""
    for line in (CASE / "sources.sha256").read_text().splitlines():
        sha, name = line.split("  ")
        if name != "chr20.fa.gz":
            require(hashlib.sha256((data / name).read_bytes()).hexdigest() == sha, f"Changed input {name}")
    with (data / "chr20.fa").open("rb") as fasta:
        require(fasta.readline().split()[0] == b">chr20", "Wrong FASTA contig")
        seq = b"".join(fasta.read().split()).upper()
    require(hashlib.md5(seq).hexdigest() == M5, "Reference mismatch")
    rows = []
    for kind in ("smvar", "stvar"):
        bed = [
            tuple(map(int, line.split()[1:3]))
            for line in (data / f"{kind}.bed").read_text().splitlines()
            if line.startswith("chr20\t")
        ]
        raw = io.BytesIO((data / f"{kind}.vcf.gz").read_bytes())
        with gzip.GzipFile(fileobj=raw) as stream:
            for line in stream:
                if not line.startswith(b"chr20\t"):
                    continue
                _, pos, _, ref, alt, _, flag, info, fmt, sample = line.decode().rstrip().split("\t")
                if flag not in (".", "PASS") or sample.split(":")[fmt.split(":").index("GT")] not in (
                    "1|0",
                    "0|1",
                ):
                    continue
                length = abs(len(ref) - len(alt))
                if not 1 <= length <= 500 or (length >= 50) != (kind == "stvar"):
                    continue
                if set(ref + alt) - set("ACGT") or not (alt == ref[0] or ref == alt[0]):
                    continue
                start = int(pos) - 1
                end = start + len(ref)
                idx = bisect.bisect_right(bed, (start, len(seq))) - 1
                if idx < 0 or end > bed[idx][1]:
                    continue
                require(seq[start:end] == ref.encode(), "Benchmark REF mismatch")
                rows.append((start, end, "D" if len(ref) > 1 else "I", "TRF" in info.split(";"), length))
    return sorted(rows)


def select(data):
    pool = defaultdict(list)
    rows = candidates(data)
    for i, (start, end, op, repeat, length) in enumerate(rows):
        if length < 5:
            continue
        # The longest allowed REF is 501 bp. Include clusters across both size classes.
        lo = bisect.bisect_left(rows, (start - 551,))
        hi = bisect.bisect_left(rows, (end + 51,))
        clustered = any(a != start and b + 50 >= start for a, b, *_ in rows[lo:hi])
        if clustered:
            label = "cluster"
        elif repeat:
            label = "repeat"
        else:
            label = "deletion" if op == "D" else "insertion"
        rank = hashlib.sha256(f"{start}|{op}|{length}".encode()).digest()
        pool[label, length >= 50].append((rank, i))
    selected = []
    for label in CATEGORIES:
        for large in (False, True):
            needed = 12 if large else 13
            for _, idx in sorted(pool[label, large]):
                start, end, op, repeat, length = rows[idx]
                pos = start + 1
                if any(abs(pos - r["anchor"]) < 5000 for r in selected):
                    continue
                selected.append(
                    dict(
                        stratum=label,
                        anchor=pos,
                        op=op,
                        length_bp=length,
                        trf=int(repeat),
                        region=f"chr20:{pos - 100}-{end + 100}",
                    )
                )
                needed -= 1
                if not needed:
                    break
            require(needed == 0, "Insufficient candidates")
    return sorted(selected, key=lambda x: x["anchor"])


def write_table(path, rows):
    with path.open("x", encoding="ascii", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def acquire(data, work, targets):
    """Use one multi-region iterator per technology. A long read is fetched only once."""
    work.mkdir(mode=0o700)
    write_table(work / "targets.tsv", targets)

    def fetch(tech):
        out = work / f"{tech}.bam"
        index = data / "remote_indexes" / f"{tech}.bai"
        regions = [row["region"] for row in targets]
        command = ["samtools", "view", "-X", "-M", "--no-PG", "-b", "-o", out, URLS[tech], index, *regions]
        subprocess.run(command, cwd=work, check=True)
        subprocess.run(["samtools", "index", out], cwd=work, check=True)
        print(f"Extracted {tech} slices ({out.stat().st_size:,} bytes)", flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(fetch, URLS))


RECORDS = {
    "ont": "a29eaac994debc9fe668c2726cff8674fdd97c1cbcd6d89455ab50e90ae4b5ff",
    "hifi": "00535f843f70d7fda8487242fe2daa32ed66ba5d7d8c8d3ce399768549152edd",
}
VIEWS = {"default": (45, None), "full": (500, 1000), "stress": (12, 12)}


def verify_records(work, tech):
    digest = hashlib.sha256()
    with pysam.AlignmentFile(work / f"{tech}.bam", "rb") as bam:
        contig = next(c for c in bam.header.to_dict()["SQ"] if c["SN"] == CHROM)
        require(contig["LN"] == 64_444_167, "Contig length mismatch")
        if "M5" in contig:
            require(contig["M5"] == M5, "BAM reference mismatch")
        for record in bam:
            digest.update((record.to_string() + "\n").encode())
    require(digest.hexdigest() == RECORDS[tech], f"Unexpected {tech} slices")


def independent_depth(path, region, groups, first, last):
    flags = ["-aa", "-q", "0", "-Q", "20", "-g", "0x600", "-G", "0x800"]
    cmd = ["samtools", "depth", *flags, "-r", region, path]
    raw = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()
    require(len(raw) == last - first, "Incomplete samtools output")
    contig = region.split(":")[0]
    total = []
    for pos, line in enumerate(raw, first + 1):
        chrom, base, depth = line.split()
        require(chrom == contig and pos == int(base), "Bad samtools coordinate")
        total.append(int(depth))
    by_hp = {hp: [0] * len(raw) for hp in GROUPS}
    for hp, reads in groups.items():
        for read in reads:
            for a, b in blocks(read, first, last):
                for i in range(a - first, b - first):
                    by_hp[hp][i] += 1
    require(total == list(map(sum, zip(*by_hp.values()))), "Group depth differs from samtools")
    return total, by_hp


def indels(read):
    cursor = read.reference_start
    for op, size in read.cigartuples:
        if op in (1, 2):
            yield ("I" if op == 1 else "D"), cursor, size
        if op in (0, 2, 3, 7, 8):
            cursor += size


def check_insertions(ids, rows, first, last, prefix="panel-1-"):
    """Independently recover every visible insertion marker's span and row."""
    from verify_hg002 import frame, points

    left, right, top, base = frame(ids[prefix + "alignments"])
    pitch = (base - top) / max(len(rows), 12)
    scale = (right - left) / (last - first)
    half = max(0.44, (last - first) / 670)
    expected = []
    for i, (_, read) in enumerate(rows):
        runs = blocks(read, first, last)
        for op, pos, size in indels(read):
            if op != "I" or size < 5 or not first <= pos <= last:
                continue
            for a, b in runs:
                if a <= pos <= b:
                    expected.append((i, max(a, pos - half), min(b, pos + half)))
                    break
    paths = ids.get(prefix + "base-and-insertion-marks", [])
    require(len(paths) == len(expected), "Wrong number of insertion marks")
    for path, (row, a, b) in zip(paths, expected):
        xx, yy = zip(*points(path))
        observed = ((min(xx) - left) / scale + first, (max(xx) - left) / scale + first)
        line = ((max(yy) + min(yy)) / 2 - top) / pitch - 0.5
        require(
            max(abs(line - row), abs(observed[0] - a), abs(observed[1] - b)) < 1e-4,
            "Insertion marker mismatch",
        )
    return len(expected)


def check_sampling(pile, groups, rows, first, last):
    """Independently check every pooled HP loss for D and I, including singletons."""
    audit = pile["analysis"]["sampling"]
    require(audit["subsampled"] == (pile["available"] != pile["shown"]), "Sampling status mismatch")
    require(not audit["incomplete"], "Incomplete indel audit")

    def signatures(hp, read):
        return {
            (hp, op, pos, size)
            for op, pos, size in indels(read)
            if (op == "I" and size >= 5 and first <= pos <= last)
            or (op == "D" and pos < last and pos + size > first)
        }

    displayed = {key for hp, read in rows for key in signatures(hp, read)}
    expected = Counter(
        key
        for hp, reads in groups.items()
        for read in reads
        for key in signatures(hp, read)
        if key not in displayed
    )
    observed = {}
    for flag in csv.DictReader(io.StringIO(pile["sampling_tsv"]), delimiter="\t"):
        op = flag["kind"]
        if flag["ps"] or flag["reason"] != "omitted" or op not in ("D", "I", "target"):
            continue
        # The target can replace a generic D when both denominators agree.
        # A target-only loss may also leave a non-qualifying raw D on screen.
        pos = int(flag["after"]) if op == "I" else int(flag["start"]) - 1
        key = flag["hp"], "D" if op == "target" else op, pos, int(flag["length"])
        if op == "target" and (key in displayed or int(flag["eligible"]) != len(groups[key[0]])):
            continue
        require(int(flag["selected"]) == 0, "Omission with displayed support")
        observed[key] = int(flag["full"])
    require(observed == expected, "Indel omissions differ from the independently ranked rows")
    return len(expected), sum(n == 1 for n in expected.values())


def audit(task):
    from readplate.alignments import extract
    from readplate.render import draw
    from readplate.settings import Settings

    directory, tech, job = task
    path = directory / f"{tech}.bam"
    region = job["region"]
    start, last = map(int, region.split(":")[1].split("-"))
    first = start - 1
    anchor, length = job["anchor"], job["length_bp"]
    event = (job["op"], anchor, length)
    groups = alignments(path, first, last)
    total, by_hp = independent_depth(path, region, groups, first, last)
    available = {hp: len(reads) for hp, reads in groups.items()}
    result = dict(anchor=anchor, platform=tech, depth_positions=len(total))
    omissions = {}
    for mode, (per_hp, unphased) in VIEWS.items():
        settings = Settings(
            region=region,
            all_reads=mode == "full",
            per_hp=per_hp,
            unphased=unphased,
            depth_scale=True,
            mismatches=False,
            labels=False,
            deletion=f"{anchor + 1}-{anchor + length}" if job["op"] == "D" else "",
        )
        limit = (
            unphased
            if unphased is not None
            else (10 if available["1"] + available["2"] >= 20 else 2 * per_hp)
        )
        rows = [(hp, r) for hp in GROUPS for r in groups[hp][: limit if hp == "0" else per_hp]]
        if mode == "full":
            require(len(rows) == sum(available.values()), "Full view exceeded its row limit")
        expected = {hp: sum(tag == hp for tag, _ in rows) for hp in GROUPS}
        pile = extract(path, CHROM, start, last, **settings.options())
        require(pile["available"] == available and pile["shown"] == expected, "Count mismatch")
        require(pile["coverage"] == total and pile["coverage_hp"] == by_hp, "Depth mismatch")
        exact = sum(event in indels(r) for _, r in rows)
        omissions[mode] = check_sampling(pile, groups, rows, first, last)
        if job["op"] == "D":
            shown = pile["analysis"]["target"]["shown_by_hp"]
            require(exact == sum(v["exact"] for v in shown.values()), "Exact deletion mismatch")
        else:
            require(
                exact == sum([anchor, length] in r["ins"] for r in pile["rows"]), "Exact insertion mismatch"
            )
        with tempfile.TemporaryDirectory(dir=directory, prefix="panel-") as tmp:
            info = draw(Path(tmp), settings, pile, [], [], formats=("svg",))
            evidence = info["fidelity"]
            require(evidence["status"] == "verified", "Missing SVG postflight")
            svg = ET.parse(Path(tmp) / "figure.svg")
        ids = {e.attrib["id"]: e for e in svg.iter() if "id" in e.attrib}
        check_depth(ids, "panel-1-", total)
        nblocks = check_rows(ids, "panel-1-", rows, first, last)
        require(
            nblocks == evidence["blocks"] and len(rows) == evidence["rows"], "Postflight count mismatch"
        )
        result[mode + "_rows"] = len(rows)
        result[mode + "_exact"] = exact
        result[mode + "_blocks"] = nblocks
        result[mode + "_ticks"] = check_insertions(ids, rows, first, last)
    return result, omissions


def compare(path, actual):
    """Compare fields as text so a checkout with CRLF works too."""
    expected = table(path)
    observed = [{k: str(v) for k, v in row.items()} for row in actual]
    require(len(observed) == len(expected), f"Wrong row count: {path.name}")
    for i, (new, old) in enumerate(zip(observed, expected), start=2):
        require(new == old, f"{path.name} differs at line {i}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--fetch", action="store_true", help="Fetch bounded public slices into a NEW work directory"
    )
    source.add_argument("--local", action="store_true", help="Reuse a previous work directory offline")
    parser.add_argument(
        "data", type=Path, help="Public source data directory from the four-window HG002 replay"
    )
    parser.add_argument("work", type=Path, help="External directory for the expanded audit")
    parser.add_argument("--workers", type=int, default=4, help="Parallel rendering processes (default 4)")
    args = parser.parse_args()
    data = args.data.resolve(strict=True)
    work = args.work.resolve()
    if work.is_relative_to(ROOT) or work.is_relative_to(data) or args.work.is_symlink():
        parser.error("Choose a separate directory outside the checkout and source data.")
    if args.fetch and work.exists():
        parser.error("--fetch requires a new work directory.")
    if args.local and not work.is_dir():
        parser.error("--local requires a work directory from a previous fetch.")
    if args.workers < 1:
        parser.error("--workers must be positive.")
    os.umask(0o077)
    targets = select(data)
    compare(CASE / "expanded" / "targets.tsv", targets)
    print(f"Verified {len(targets)} benchmark targets.", flush=True)
    if args.fetch:
        acquire(data, work, targets)
    compare(work / "targets.tsv", targets)
    for tech in URLS:
        verify_records(work, tech)
    os.environ["MPLCONFIGDIR"] = str(work / "mpl")
    sys.path.insert(0, str(ROOT))
    tasks = [(work, tech, row) for row in targets for tech in URLS]
    results, losses = [], []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (row, omissions) in enumerate(pool.map(audit, tasks), 1):
            losses.append(omissions)
            results.append(row)
            if i % 25 == 0:
                print(f"Verified {i}/{len(tasks)} locus-platform pairs.", flush=True)
    compare(CASE / "expanded" / "results.tsv", results)
    out = work / "results.tsv"
    if out.exists():
        compare(out, results)
    else:
        write_table(out, results)
    print(f"{sum(r['depth_positions'] for r in results):,} depth positions, {len(VIEWS) * len(tasks)} SVGs")
    for mode in VIEWS:
        counts = {k: sum(r[f"{mode}_{k}"] for r in results) for k in ("rows", "blocks", "ticks")}
        lost = sum(0 == r[f"{mode}_exact"] < r["full_exact"] for r in results)
        total, singletons = (sum(x[mode][i] for x in losses) for i in (0, 1))
        print(f"{mode}: {counts}, {lost} panels lost all exact matches during sampling")
        print(f"{total} pooled indel omissions verified, including {singletons} singletons")


if __name__ == "__main__":
    main()
