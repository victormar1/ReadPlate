"""Verify an HG002 replay against GIAB, the public BAMs and the recorded results.

Run on Linux with pysam and samtools. This read-only audit deliberately imports
no application code. Coordinates in the checks are zero-based, half-open.
"""

import argparse
import csv
import gzip
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import pysam

RECORD = Path(__file__).resolve().parents[1] / "validation" / "hg002"
GROUPS = ("1", "2", "0")
PLATFORMS = {"data/ont.bam": "ONT", "data/hifi.bam": "HiFi"}
# SHA-256 of the four slices in order, serialized as SAM by the pinned pysam.
# Exclude headers and compression, which vary with the retrieval tool.
RECORDS = {
    "ONT": "5a54f4ef35d1f2efe20203c317ef608e103b69b4d84b6d4939894182fabedbbb",
    "HiFi": "2636c1152716bc602e22482701c1a9636d36c38dd3b17c47f0ebde1f7e59b60f",
}
CHROM = "chr20"
M5 = "b18e6c531b0bd70e949a7fc20859cb01"
TOL = 1e-4  # SVG rounding after conversion back to bp, row or depth units
HEADROOM = 1.035  # axis height divided by the peak depth


def require(condition, message):
    if not condition:
        raise ValueError(message)


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def interval(text):
    first, last = map(int, text.split("-"))
    require(1 <= first <= last, "Invalid 1-based inclusive interval")
    return first - 1, last


def verify_targets(data, jobs):
    """Check all four anchored VCF deletions against the GRCh38 benchmark regions."""
    targets = Counter(interval(job["deletion"]) for job in jobs)
    require(len(targets) == 4 and set(targets.values()) == {2}, "Expected four paired targets")
    with (data / "chr20.fa").open("rb") as fasta:
        require(fasta.readline().split()[0] == b">chr20", "Wrong FASTA contig")
        seq = b"".join(fasta.read().split()).upper()
    require(hashlib.md5(seq).hexdigest() == M5, "Incorrect reference sequence")
    for bam, platform in PLATFORMS.items():
        with pysam.AlignmentFile(data / Path(bam).name, "rb") as stream:
            contig = next(c for c in stream.header.to_dict()["SQ"] if c["SN"] == CHROM)
            require(contig["LN"] == len(seq), "BAM contig length differs from FASTA")
            if "M5" in contig:
                require(contig["M5"] == M5, "BAM reference checksum differs from FASTA")
            digest = hashlib.sha256()
            for record in stream:
                digest.update((record.to_string() + "\n").encode())
            require(digest.hexdigest() == RECORDS[platform], f"Unexpected {platform} alignment records")

    checksums = (data / "checksum.md5").read_text().splitlines()
    found = Counter()
    for category in ("smvar", "stvar"):
        for suffix, published in (("vcf.gz", "vcf.gz"), ("bed", "benchmark.bed")):
            digest = hashlib.md5((data / f"{category}.{suffix}").read_bytes()).hexdigest()
            name = f"HG002_GRCh38_v5.0q_{category}.{published}"
            require(f"{digest}  {name}" in checksums, f"GIAB checksum mismatch for {name}")
        regions = []
        with (data / f"{category}.bed").open() as bed:
            for line in bed:
                if line.startswith(CHROM + "\t"):
                    regions.append(tuple(map(int, line.split()[1:3])))
        with gzip.open(data / f"{category}.vcf.gz", "rt") as vcf:
            for line in vcf:
                if not line.startswith(CHROM + "\t"):
                    continue
                _, pos, _, ref, alt, _, status, _, fmt, sample = line.rstrip().split("\t")
                # POS (1-based) is the anchor immediately before the deleted bases.
                a = int(pos)
                b = a + len(ref) - 1
                if (a, b) not in targets or alt != ref[0] or (b - a >= 50) != (category == "stvar"):
                    continue
                gt = sample.split(":")[fmt.split(":").index("GT")]
                require(gt in ("0|1", "1|0") and status in (".", "PASS"), "Unexpected benchmark genotype")
                require(seq[a - 1 : b] == ref.encode(), "VCF reference allele differs from FASTA")
                require(any(x <= a - 1 and y >= b for x, y in regions), "VCF allele outside benchmark BED")
                found[a, b] += 1
    require(found == Counter(targets.keys()), "Expected exactly one benchmark record per target")


def priority(read):
    """Sort all alignments independently using ReadPlate's documented seed-zero rule."""
    rg = read.get_tag("RG") if read.has_tag("RG") else ""
    key = "\0".join(("0", rg, read.query_name, str(read.flag & 192)))
    return hashlib.sha256(key.encode()).digest()


def alignments(path, first, last, chrom=CHROM):
    groups = {hp: [] for hp in GROUPS}
    with pysam.AlignmentFile(path, "rb") as bam:
        for read in bam.fetch(chrom, first, last):
            if read.flag & (4 | 256 | 2048) or read.mapping_quality < 20 or not read.cigartuples:
                continue
            tag = read.get_tag("HP") if read.has_tag("HP") else None
            hp = str(tag) if isinstance(tag, int) and tag in (1, 2) else "0"
            groups[hp].append(read)
    return {hp: sorted(reads, key=priority) for hp, reads in groups.items()}


def support(reads, target):
    eligible = exact = 0
    for read in reads:
        if read.reference_start >= target[1] or read.reference_end <= target[0]:
            continue
        eligible += 1
        cursor = read.reference_start
        for op, size in read.cigartuples:
            if op == 2 and (cursor, cursor + size) == target:
                exact += 1
                break
            if op in (0, 2, 3, 7, 8):
                cursor += size
    return eligible, exact


def blocks(read, first, last):
    """Clip htslib aligned blocks and join neighbours separated only by an insertion."""
    spans = []
    for start, end in read.get_blocks():
        a, b = max(first, start), min(last, end)
        if a >= b:
            continue
        if spans and spans[-1][1] == a:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    return spans


def depth(workspace, job, folder, first, last, groups):
    require(re.fullmatch(r"panel-" + job["id"] + r"-[a-f0-9]+", folder), "Unexpected batch directory")
    rows = table(workspace / "panels" / folder / "depth.tsv")
    # Restore QC-fail and duplicate records, exclude supplementary alignments.
    flags = ["-aa", "-q", "0", "-Q", "20", "-g", "0x600", "-G", "0x800"]
    cmd = ["samtools", "depth", *flags, "-r", job["region"], str(workspace / job["bam"])]
    output = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()
    require(len(output) == len(rows) == last - first, "Incomplete depth series")
    expected = []
    by_hp = {hp: [0] * len(rows) for hp in GROUPS}
    for hp, reads in groups.items():
        for read in reads:
            for a, b in blocks(read, first, last):
                for pos in range(a, b):
                    by_hp[hp][pos - first] += 1
    for i, (line, row) in enumerate(zip(output, rows)):
        chrom, pos, count = line.split()
        require(chrom == row["contig"] == CHROM, "Depth contig mismatch")
        require(int(pos) == int(row["position_1based"]) == first + i + 1, "Depth position mismatch")
        counts = [int(row[k]) for k in ("hp1", "hp2", "unassigned")]
        require(counts == [by_hp[k][i] for k in GROUPS], "Depth by HP differs from BAM")
        require(sum(counts) == int(count) == int(row["depth"]), "Depth differs from samtools")
        expected.append(int(count))
    return expected


def points(node, offset=(0, 0)):
    require(node is not None and "transform" not in node.attrib, "Missing or transformed SVG path")
    xy = []
    tokens = node.get("d", "").strip().rstrip("Zz").split()
    for i in range(0, len(tokens), 3):
        bits = tokens[i : i + 3]
        require(len(bits) == 3 and bits[0] == ("L" if xy else "M"), "Unexpected SVG command")
        xy.append((float(bits[1]) + offset[0], float(bits[2]) + offset[1]))
    return xy


def frame(node):
    xs, ys = zip(*points(node.find("./{*}g/{*}path")))
    return min(xs), max(xs), min(ys), max(ys)


def check_depth(ids, prefix, counts):
    left, right, top, base = frame(ids[prefix + "coverage"])
    scale = "".join(ids[prefix + "depth-scale"].itertext()).strip()
    require(scale == f"Max {max(counts):,}×", "Depth scale mismatch")
    outline = points(ids[prefix + "depth-outline"].find("./{*}path"))
    use = ids[prefix + "depth-fill"].find(".//{*}use")
    target = use.attrib["{http://www.w3.org/1999/xlink}href"]
    require(target.startswith("#") and "transform" not in use.attrib, "Unexpected fill")
    fill = points(ids[target[1:]], (float(use.get("x", "0")), float(use.get("y", "0"))))
    # Axis edges, path vertices and the fill's <use> offset are each rounded
    # to six decimals in points. Bound their combined error in depth units.
    peak = max(counts)
    depth_tol = min(0.001, max(TOL, 2e-6 * peak * HEADROOM / (base - top)))
    for path in (outline, fill):
        decoded = []
        values = [
            ((x - left) * len(counts) / (right - left), (base - y) * peak * HEADROOM / (base - top))
            for x, y in path
        ]
        for (x0, y0), (x1, y1) in zip(values, values[1:]):
            a, b = round(x0), round(x1)
            require(max(abs(x0 - a), abs(x1 - b)) < TOL, "Off-grid depth step")
            require(0 <= a <= len(counts) and 0 <= b <= len(counts), "Out-of-range depth step")
            if a == b:
                continue
            if b < a:
                require(path is fill and max(abs(y0), abs(y1)) < depth_tol, "Unexpected backwards line")
                continue
            require(a == len(decoded) and abs(y0 - y1) < TOL, "Sloping or discontinuous step")
            decoded.extend([y0] * (b - a))
        require(len(decoded) == len(counts), "Missing bases in SVG")
        require(all(abs(a - b) < depth_tol for a, b in zip(decoded, counts)), "SVG depth differs from BAM")


def check_rows(ids, prefix, rows, first, last):
    expected = Counter(
        (hp, i, a, b) for i, (hp, read) in enumerate(rows) for a, b in blocks(read, first, last)
    )
    left, right, top, base = frame(ids[prefix + "alignments"])
    pitch = (base - top) / max(12, len(rows))
    actual = Counter()
    for hp in GROUPS:
        for path in ids.get(prefix + "reads-hp" + hp, []):
            vertices = points(path)
            xs, ys = zip(*vertices)
            require(len(vertices) == 4 and len(set(xs)) == len(set(ys)) == 2, "Invalid SVG read rectangle")
            bounds = [(x - left) * (last - first) / (right - left) for x in (min(xs), max(xs))]
            require(all(abs(x - round(x)) < TOL for x in bounds), "Off-grid read boundary")
            a, b = (first + round(x) for x in bounds)
            line = ((max(ys) + min(ys)) / 2 - top) / pitch - 0.5
            require(abs(line - round(line)) < TOL, "Off-grid alignment row")
            require(abs((max(ys) - min(ys)) / pitch - 0.8) < TOL, "Unexpected row height")
            actual[hp, round(line), a, b] += 1
    require(expected == actual, "SVG blocks differ from the expected ordered BAM blocks")
    return sum(actual.values())


def plate(workspace, mode):
    base = workspace / mode
    reports = json.loads((base / "panels.json").read_text(encoding="utf-8"))
    require(len(reports) == 8, "Missing panel")
    svg = ET.parse(base / "plate.svg")
    ids = {e.attrib["id"]: e for e in svg.iter() if "id" in e.attrib}
    return reports, ids


def check_panel(job, groups, counts, first, target, report, ids, standard):
    require(report["region"] == job["region"], "Unexpected window")
    require(not report["multiple_ps"] and not report["missing_ps"], "Unexpected phase set layout")
    t = report["analysis"]["target"]
    require((t["start"] - 1, t["end"]) == target, "Unexpected target")
    require(t["anchor"] == 0 and t["tolerance"] == 5, "Unexpected target rule")
    rows = []
    for hp, reads in groups.items():
        shown = reads[: (10 if hp == "0" else 45)] if standard else reads
        require(len(reads) == report["available"][hp], "Available counts mismatch")
        require(len(shown) == report["shown"][hp], "Displayed counts mismatch")
        for subset, key in ((reads, "by_hp"), (shown, "shown_by_hp")):
            record = t[key][hp]
            require(
                support(subset, target) == (record["eligible"], record["exact"]), "Target count mismatch"
            )
        rows.extend((hp, read) for read in shown)
    prefix = f"panel-{job['id']}-"
    check_depth(ids, prefix, counts)
    return len(rows), check_rows(ids, prefix, rows, first, first + len(counts))


def verify(workspace):
    jobs = table(RECORD / "panels.tsv")
    results = table(RECORD / "results.tsv")
    letters = list("ABCDEFGH")
    require([j["id"] for j in jobs] == [r["panel"] for r in results] == letters, "Expected panels A–H")
    manifest = json.loads((workspace / "panels" / "batch.json").read_text(encoding="utf-8"))
    require(
        manifest["order"] == letters and not manifest["errors"] and manifest["status"] == "complete",
        "Invalid panel batch",
    )
    verify_targets(workspace / "data", jobs)
    views = {name: plate(workspace, name) for name in ("standard", "full")}
    totals = Counter()
    for i, (job, result) in enumerate(zip(jobs, results)):
        letter = job["id"]
        require(job["bam"] in PLATFORMS and job["region"].startswith(CHROM + ":"), "Unexpected input")
        first, last = interval(job["region"].split(":")[1])
        target = interval(job["deletion"])
        groups = alignments(workspace / job["bam"], first, last)
        folder = manifest["panels"][letter]["folder"]
        counts = depth(workspace, job, folder, first, last, groups)
        eligible, exact = support((read for group in groups.values() for read in group), target)
        numeric = dict(
            target_eligible=eligible,
            exact=exact,
            window_eligible=sum(map(len, groups.values())),
            depth_positions=len(counts),
        )
        for mode, (reports, ids) in views.items():
            report = reports[i]
            summary = report["analysis"]["target"]["total"]
            require((summary["eligible"], summary["exact"]) == (eligible, exact), "Target total mismatch")
            rows, n = check_panel(job, groups, counts, first, target, report, ids, mode == "standard")
            numeric[mode + "_rows"] = rows
            numeric[mode + "_blocks"] = n
        measured = dict(
            panel=letter,
            platform=PLATFORMS[job["bam"]],
            region=job["region"],
            target=job["deletion"],
            **{key: str(v) for key, v in numeric.items()},
        )
        require(measured == result, f"Panel {letter} differs from results.tsv")
        totals.update(numeric)
    print(
        f"Verified 4 targets, 8 panels, {totals['depth_positions']} depth positions. "
        f"Standard: {totals['standard_rows']} rows, {totals['standard_blocks']} blocks. "
        f"Full: {totals['full_rows']} rows, {totals['full_blocks']} blocks."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workspace", type=Path, help="Local HG002 workspace with data, panels, standard and full"
    )
    try:
        verify(parser.parse_args().workspace.resolve())
    except ValueError as exc:
        parser.exit(1, f"HG002 verification failed. {exc}\n")
    except (OSError, KeyError, ET.ParseError, subprocess.CalledProcessError, StopIteration):
        parser.exit(1, "HG002 verification failed. Check the workspace files, indexes and samtools.\n")
