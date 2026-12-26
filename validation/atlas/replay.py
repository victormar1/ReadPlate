"""Rebuild the public long-read atlas in a fresh external directory. No clinical inputs."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from string import ascii_uppercase
from xml.etree import ElementTree as ET

import pysam

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from benchmark_hg002 import check_insertions, indels, independent_depth
from verify_hg002 import (
    GROUPS,
    TOL,
    alignments,
    check_depth,
    check_rows,
    frame,
    interval,
    points,
    require,
    table,
)

VIENNA = "HG00268 HG00513 HG00731 HG02554 HG02953 NA12878 NA19129 NA19238 NA19331 NA19347".split()
GIAB = ["ont", "hifi"]
RNA = ["K562-1", "K562-2"]
SAMPLES = {"vienna": VIENNA, "giab": GIAB, "encode": RNA}


def record_digest(path):
    """Exclude changing program headers, retain order, flags, tags and bases."""
    sha = hashlib.sha256()
    with pysam.AlignmentFile(path, "rb") as bam:
        for record in bam:
            sha.update((record.to_string() + "\n").encode())
    return sha.hexdigest()


def prepare_data(work, local, targets):
    data = work / "data"
    data.mkdir()
    if local is None:
        from acquire import fetch

        fetch(work, targets, SAMPLES)
    expected = {
        name: digest
        for digest, name in (line.split() for line in (HERE / "records.sha256").read_text().splitlines())
    }
    for group in SAMPLES.values():
        for sample in group:
            path = data / (sample + ".bam")
            if local:
                src = local / path.name
                require(src.is_file() and not src.is_symlink(), f"Missing public slice {sample}")
                shutil.copyfile(src, path)
            require(record_digest(path) == expected[sample], f"Public record mismatch for {sample}")
            subprocess.run(["samtools", "index", path], check=True)


def plans(targets):
    paired = {"giab": [], "encode": []}
    for item in targets:
        study = item["study"]
        members = [(item, sample) for sample in SAMPLES[study]]
        if study == "vienna":
            kind = "deletion" if item["op"] == "D" else "insertion"
            size = int(item["length"])
            title = f"1KG ONT   /   {size:,} bp {kind} target   /   {item['region']}"
            yield item["id"], title, members
        else:
            paired[study].extend(members)
    yield "giab", "HG002   /   Oxford Nanopore and PacBio HiFi   /   GRCh38 chr20", paired["giab"]
    yield "encode", "K562   /   PacBio long-read RNA   /   Two ENCODE replicates", paired["encode"]


def recipe(item, sample, title=None):
    if title is None:
        if item["op"] == "N":
            title = f"{item['gene']}   /   Replicate {sample[-1]}"
        elif item["study"] == "giab":
            tech = "ONT" if sample == "ont" else "HiFi"
            title = f"{tech}   /   {int(item['length']):,} bp {item['op']} target"
        else:
            title = sample
    settings = dict(
        region=item["region"],
        title=title,
        depth_scale=True,
        mismatches=False,
        labels=item["study"] == "giab",
        clips=item["op"] != "N",
    )
    if item["op"] == "D":
        a, n = int(item["anchor"]), int(item["length"])
        settings["deletion"] = f"{a + 1}-{a + n}"
    return dict(bam=f"data/{sample}.bam", settings=settings)


def draw(work, name, title, jobs, height, dpi=300):
    from readplate.audit import verify_bundle
    from readplate.batch import load_plan
    from readplate.engine import Session

    path = work / (name + ".json")
    options = dict(
        columns=2,
        width_mm=190,
        panel_height_mm=height,
        dpi=dpi,
        shared_depth=False,
        legend=True,
        title=title,
    )
    path.write_text(json.dumps(dict(jobs=jobs, options=options), indent=2) + "\n", encoding="utf-8")
    folder = work / name
    with Session() as session:
        session.compose(**load_plan(path), out=folder)
    require(verify_bundle(folder)["status"] == "matched", "Bundle verification failed")
    reports = json.loads((folder / "panels.json").read_text(encoding="utf-8"))
    require(len(reports) == len(jobs), "Incomplete plate")
    svg = ET.parse(folder / "plate.svg")
    return reports, {e.attrib["id"]: e for e in svg.iter() if "id" in e.attrib}


def skips(read, first, last):
    pos = read.reference_start
    for op, size in read.cigartuples:
        if op == 3 and pos < last and pos + size > first:
            yield max(first, pos), min(last, pos + size)
        if op in (0, 2, 3, 7, 8):
            pos += size


def check_bridges(ids, prefix, rows, first, last):
    """Recover every N segment from its two plotted endpoints, including clipped skips."""
    left, right, top, base = frame(ids[prefix + "alignments"])
    pitch = (base - top) / max(12, len(rows))
    want = [(i, a, b) for i, (_, read) in enumerate(rows) for a, b in skips(read, first, last)]
    paths = ids.get(prefix + "skips", [])
    require(len(paths) == len(want), "Skip count mismatch")
    for path, (i, a, b) in zip(paths, want, strict=True):
        ends = points(path)
        for (x, y), pos in zip(ends, (a, b), strict=True):
            require(
                abs((x - left) * (last - first) / (right - left) - (pos - first)) < TOL, "Wrong N boundary"
            )
            require(abs((y - top) / pitch - 0.5 - i) < TOL, "Wrong N row")
    return len(want)


def audit(work, item, sample, report, ids, letter):
    """Independent checks from the public slice, samtools and the vector paths."""
    path = work / "data" / (sample + ".bam")
    region = item["region"]
    chrom, span = region.split(":")
    first, last = interval(span)
    groups = alignments(path, first, last, chrom)
    counts, _ = independent_depth(path, region, groups, first, last)
    available = {hp: len(group) for hp, group in groups.items()}
    unassigned = 10 if available["1"] + available["2"] >= 20 else 90
    shown = {hp: min(n, unassigned if hp == "0" else 45) for hp, n in available.items()}
    require(report["region"] == region and not report["multiple_ps"], "Unexpected grouping or region")
    require(report["available"] == available and report["shown"] == shown, "Count mismatch")
    rows = [(hp, read) for hp in GROUPS for read in groups[hp][: shown[hp]]]
    prefix = f"panel-{letter}-"
    check_depth(ids, prefix, counts)
    blocks = check_rows(ids, prefix, rows, first, last)
    ticks = check_insertions(ids, rows, first, last, prefix)
    bridges = check_bridges(ids, prefix, rows, first, last)
    require(bridges == report["sampled_events"]["skips"], "Skip report mismatch")

    def hits(read):
        if item["op"] == "N":
            return any(skips(read, first, last))
        return (item["op"], int(item["anchor"]), int(item["length"])) in indels(read)

    eligible = sum(available.values())
    matching = sum(hits(r) for group in groups.values() for r in group)
    visible = sum(hits(r) for _, r in rows)
    return dict(
        id=item["id"],
        sample=sample,
        region=region,
        operation=item["op"],
        eligible=eligible,
        shown=len(rows),
        with_op=matching,
        shown_with_op=visible,
        peak=max(counts),
        positions=len(counts),
        blocks=blocks,
        insertion_marks=ticks,
        skip_bridges=bridges,
        excluded=sum(report["excluded"].values()),
        low_mapq=report["excluded"]["low_mapq"],
        supplementary_excluded=report["excluded"]["supplementary"],
        sampling_alerts=report["analysis"]["sampling"]["flag_count"],
    )


def highlights(work, targets):
    """Re-use selected observations. These pages do not add independent trials."""
    by_id = {t["id"]: t for t in targets}
    selections = [
        ("GIAB-D1917", "ont", "HG002   /   ONT   /   1,917 bp"),
        ("GIAB-D1917", "hifi", "HG002   /   HiFi   /   1,917 bp"),
        ("SvimAsm00161479", "HG00513", "HG00513   /   ONT   /   6,065 bp"),
        ("SvimAsm00161479", "NA12878", "NA12878   /   ONT   /   6,065 bp"),
        ("ENST00000547408.5", "K562-1", "K562   /   MYL6 RNA   /   Replicate 1"),
        ("ENST00000547408.5", "K562-2", "K562   /   MYL6 RNA   /   Replicate 2"),
    ]
    jobs = [recipe(by_id[key], sample, label) for key, sample, label in selections]
    reports, ids = draw(
        work, "overview", "ReadPlate    /    Public long reads    /    GRCh38", jobs, 47, 160
    )
    for letter, (key, sample, _), report in zip(ascii_uppercase, selections, reports):
        audit(work, by_id[key], sample, report, ids, letter)

    jobs = []
    for key, sample, label in (
        ("GIAB-D6320", "hifi", "HG002   /   HiFi"),
        ("SvimAsm00161479", "HG02953", "HG02953   /   ONT"),
    ):
        for split, caption in ((False, "Primary only"), (True, "Split reads")):
            job = recipe(by_id[key], sample, label + "   /   " + caption)
            job["settings"]["split_reads"] = split
            jobs.append(job)
    reports, ids = draw(work, "split", "Split reads    /    GRCh38", jobs, 47, 160)
    # Since 0.4.0 a read with rearranged segments shares a row. In D one
    # more gap is linked on that row. The six segment ends are separate marks.
    for letter, job, report, peak, links_expected, ends_expected in zip(
        "ABCD", jobs, reports, (65, 66, 42, 45), (0, 9, 0, 11), (0, 0, 0, 6), strict=True
    ):
        # Confirm both depth policies against the original records. No sequence
        # is imputed across a join. This does not independently validate chaining.
        split = job["settings"]["split_reads"]
        flags = [] if split else ["-G", "0x800"]
        region = job["settings"]["region"]
        cmd = [
            "samtools",
            "depth",
            "-aa",
            "-q",
            "0",
            "-Q",
            "20",
            "-g",
            "0x600",
            *flags,
            "-r",
            region,
            work / job["bam"],
        ]
        chrom, span = region.split(":")
        first, last = interval(span)
        counts = []
        for i, line in enumerate(subprocess.check_output(cmd, text=True).splitlines(), first + 1):
            contig, pos, count = line.split()
            require(contig == chrom and int(pos) == i, "Bad split-read coordinate")
            counts.append(int(count))
        require(len(counts) == last - first and max(counts) == peak, "Split-read depth changed")
        check_depth(ids, f"panel-{letter}-", counts)
        links = len(ids.get(f"panel-{letter}-split-links", []))
        ends = len(ids.get(f"panel-{letter}-segment-ends", []))
        marks = report["sampled_events"]
        require(links == marks["splits"] == links_expected, f"Split link mismatch in {letter}")
        require(ends == marks.get("joins", 0) == ends_expected, f"Segment end mismatch in {letter}")


def render(work, targets):
    rows = []
    for name, title, members in plans(targets):
        print(f"Rendering {name}", flush=True)
        jobs = [recipe(item, sample) for item, sample in members]
        reports, ids = draw(work, name, title, jobs, 42 if name == "encode" else 49)
        for letter, (item, sample), report in zip(ascii_uppercase, members, reports):
            try:
                result = audit(work, item, sample, report, ids, letter)
            except Exception as exc:
                raise ValueError(f"{name} {letter} ({sample}) failed") from exc
            rows.append(dict(plate=name, panel=letter, **result))
        print(f"Verified {len(rows)} panels", flush=True)
    require(len(rows) == 100, "Unexpected study size")
    with (work / "results.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        {
            k: sum(r[k] for r in rows)
            for k in ("eligible", "shown", "positions", "blocks", "insertion_marks", "skip_bridges")
        }
    )
    require(
        (work / "results.tsv").read_bytes() == (HERE / "results.tsv").read_bytes(),
        "Reference results changed",
    )
    highlights(work, targets)
    print("All 100 records matched. Overview and split-read comparison verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--fetch", action="store_true", help="Download the fixed public sources")
    source.add_argument("--local", type=Path, help="Use the data folder of a previous run")
    parser.add_argument("--out", type=Path, required=True, help="Fresh directory outside the checkout")
    args = parser.parse_args()
    work = args.out.resolve()
    if work.is_relative_to(ROOT) or args.out.is_symlink() or work.exists():
        parser.error("Choose a new directory outside the checkout.")
    os.umask(0o077)
    work.mkdir(parents=True)
    targets = table(HERE / "targets.tsv")
    prepare_data(work, args.local, targets)
    render(work, targets)


if __name__ == "__main__":
    main()
