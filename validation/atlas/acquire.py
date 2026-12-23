"""Fixed public sources only. Invoked by replay.py --fetch, never on application startup."""

import gzip
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pysam
from benchmark_hg002 import URLS
from verify_hg002 import M5, require

HERE = Path(__file__).resolve().parent
VIENNA = "https://1kg-ont-vienna.s3.amazonaws.com/hg38/"
NIST = "https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio/HG002_NA24385_son/v5.0q/"
UCSC = "https://hgdownload.soe.ucsc.edu/goldenPath/hg38/"
ENCODE = "https://encode-public.s3.amazonaws.com/2021/01/23/"


def urls(samples):
    sources = {
        "chr20.fa.gz": UCSC + "chromosomes/chr20.fa.gz",
        "gencode.gz": UCSC + "database/wgEncodeGencodeCompV47.txt.gz",
        "svim.asm.hg38.bcf": "https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/"
        "1KG_ONT_VIENNA/release/v1.1/svim-asm-hg38/svim.asm.hg38.bcf",
        "stvar.vcf.gz": NIST + "HG002_GRCh38_v5.0q_stvar.vcf.gz",
        "stvar.bed": NIST + "HG002_GRCh38_v5.0q_stvar.benchmark.bed",
        "K562-1.bam": ENCODE + "346080a1-ebc3-498d-abb3-8de6895f214b/ENCFF661OEY.bam",
        "K562-2.bam": ENCODE + "e032dacf-4af2-4a53-8804-54ae409916dd/ENCFF645UVN.bam",
    }
    sources.update({f"{tech}.bai": url + ".bai" for tech, url in URLS.items()})
    sources.update({f"indexes/{s}.crai": VIENNA + s + ".hg38.cram.crai" for s in samples["vienna"]})
    return sources


def verify_files(inputs, sources):
    hashes = {
        name: digest
        for digest, name in (line.split() for line in (HERE / "sources.sha256").read_text().splitlines())
    }
    require(sources.keys() == hashes.keys(), "Unexpected set of public files")
    for name in sources:
        digest = hashlib.sha256()
        with (inputs / name).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        require(digest.hexdigest() == hashes[name], f"Source changed: {name}")


def verify_targets(inputs, targets):
    """Check event identity, anchor, REF sequence and the named transcript spans."""
    with gzip.open(inputs / "chr20.fa.gz", "rb") as f:
        require(f.readline().strip() == b">chr20", "Unexpected FASTA")
        seq = b"".join(f.read().split()).upper()
    require(hashlib.md5(seq).hexdigest() == M5, "Unexpected reference chromosome")
    with gzip.open(inputs / "gencode.gz", "rt") as f:
        rna = {t["id"]: t for t in targets if t["study"] == "encode"}
        for line in f:
            fields = line.split("\t")
            if fields[1] in rna:
                t = rna.pop(fields[1])
                region = f"{fields[2]}:{int(fields[4]) + 1}-{fields[5]}"
                require(t["gene"] == fields[12] and t["region"] == region, "Transcript span mismatch")
        require(not rna, "Missing ENCODE window annotation")
    with (inputs / "stvar.bed").open() as bed:
        intervals = [tuple(map(int, line.split()[1:3])) for line in bed if line.startswith("chr20\t")]
    for study, source in (("vienna", "svim.asm.hg38.bcf"), ("giab", "stvar.vcf.gz")):
        selected = {int(t["anchor"]): t for t in targets if t["study"] == study}
        found = set()
        # A sequential stream avoids requiring an unpinned sidecar index.
        with (inputs / source).open("rb") as stream, pysam.VariantFile(stream, drop_samples=True) as calls:
            for event in calls:
                pos = event.pos
                if event.contig != "chr20" or pos not in selected or not event.alts:
                    continue
                t = selected[pos]
                if study == "vienna" and event.id != t["id"]:
                    continue
                ref, alt = event.ref, event.alts[0]
                delta = int(t["length"]) * (1 if t["op"] == "I" else -1)
                if len(alt) - len(ref) != delta:
                    continue
                end = pos + len(ref) - 1
                require(
                    len(event.alts) == 1 and min(len(ref), len(alt)) == 1 and alt[0] == ref[0],
                    "Invalid anchor",
                )
                require(seq[pos - 1 : end] == ref.encode(), "REF mismatch")
                if study == "giab":
                    require(any(a < pos and b >= end for a, b in intervals), "Target outside benchmark BED")
                require(pos not in found, "Ambiguous target")
                found.add(pos)
        require(found == selected.keys(), f"Missing {study} target")


def extract(inputs, data, targets, samples):
    """Read indexed intervals once per sample. Never materialize whole DNA genomes."""
    reference = inputs / "chr20.fa"
    with gzip.open(inputs / "chr20.fa.gz", "rb") as src, reference.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    subprocess.run(["samtools", "faidx", reference], check=True)
    for study, names in samples.items():
        regions = [t["region"] for t in targets if t["study"] == study]
        for sample in names:
            print(f"Extracting {sample}", flush=True)
            out = data / (sample + ".bam")
            cmd = ["samtools", "view", "-M", "--no-PG", "-b", "-o", out]
            if study == "vienna":
                cmd.extend(
                    [
                        "-T",
                        reference,
                        "-X",
                        VIENNA + sample + ".hg38.cram",
                        inputs / "indexes" / (sample + ".crai"),
                    ]
                )
            elif study == "giab":
                cmd.extend(["-X", URLS[sample], inputs / (sample + ".bai")])
            else:
                local = inputs / (sample + ".bam")
                subprocess.run(["samtools", "index", local], check=True)
                cmd.append(local)
            subprocess.run(
                [*cmd, *regions], check=True, cwd=inputs, env={**os.environ, "REF_PATH": str(reference)}
            )


def fetch(work, targets, samples):
    inputs = work / "sources"
    (inputs / "indexes").mkdir(parents=True)
    sources = urls(samples)
    for name, url in sources.items():
        print(f"Downloading {name}", flush=True)
        subprocess.run(
            [
                "curl",
                "--disable",
                "-fsSL",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "2",
                "--max-filesize",
                "650000000",
                "--connect-timeout",
                "30",
                "-o",
                inputs / name,
                url,
            ],
            check=True,
        )
    verify_files(inputs, sources)
    verify_targets(inputs, targets)
    extract(inputs, work / "data", targets, samples)
