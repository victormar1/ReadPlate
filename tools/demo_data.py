"""Embed the current engine version and five synthetic examples in the standalone demo."""

import base64
import hashlib
import json
import re
import sys
from pathlib import Path

import pysam

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from readplate import __version__
from readplate.engine import Session
from readplate.examples import CLIP_AFTER, CONTIG, ROOT, SNP, demo_job
from studio.typography import font_faces

HTML = ROOT / "docs/demo.html"
PREFIX = "const cases="
LOCUS = "const locus="
KEYS = ("del64", "del4", "clips", "unphased", "whatshap")


def synthetic_bases(bam):
    """Match each row at the one synthetic SNV without exporting names or inferring from HP."""
    result = {}
    with pysam.AlignmentFile(bam) as source:
        for record in source.fetch(CONTIG, SNP - 1, SNP):
            if record.is_secondary or record.is_supplementary or record.mapping_quality < 20:
                continue
            key = record.reference_start + 1, record.cigarstring, record.is_reverse
            if key in result:
                raise ValueError("Ambiguous synthetic row")
            pairs = record.get_aligned_pairs(matches_only=True)
            index = next(i for i, position in pairs if position == SNP - 1)
            result[key] = record.query_sequence[index]
    return result


def demo_data():
    data = []
    with Session() as worker, pysam.FastaFile(str(ROOT / "examples/data/reference.fa")) as ref:
        for key in KEYS:
            job = demo_job(key)
            inspection = worker.inspect_rows(job)
            start, end = map(int, job["settings"]["region"].split(":")[1].split("-"))
            stats = inspection["report"]["analysis"]
            target = stats.get("target")
            bases = synthetic_bases(job["bam"]) if start <= SNP <= end else {}
            rows = []
            for row in inspection["rows"]:
                ident = row["start"], row["cigar"], bool(row["reverse"])
                rows.append(
                    [
                        row["hp"],
                        row["display_index"] or 0,
                        row["start"],
                        row["end"],
                        row["cigar"],
                        row["mapq"],
                        row["ps_tag"],
                        int(row["reverse"]),
                        row["blocks"],
                        row["clips"],
                        row["ins"],
                        row["target_class"],
                        bases[ident] if bases else None,
                    ]
                )
            data.append(
                dict(
                    a=start,
                    b=end,
                    target=[target["start"], target["end"]] if target else [],
                    seq=ref.fetch(CONTIG, start - 1, end),
                    rows=rows,
                    flags=stats["sampling"]["flags"],
                    flag_count=stats["sampling"]["flag_count"],
                    omitted_count=stats["sampling"]["omitted_count"],
                    singleton_count=stats["sampling"]["singleton_count"],
                )
            )
    return data


def locus_data():
    """Read the markers from the synthetic files, so that the page cannot drift from them."""
    data = ROOT / "examples/data"
    exons = [line.split("\t") for line in (data / "exons.bed").read_text(encoding="ascii").splitlines()]
    with (data / "variants.vcf").open(encoding="ascii") as vcf:
        site = next(line.split() for line in vcf if line.startswith(f"{CONTIG}\t{SNP}\t"))
    genotype, phase_set = site[9].split(":")
    return dict(
        clip=CLIP_AFTER,
        snp=SNP,
        ref=site[3],
        alt=site[4],
        gt=genotype,
        ps=int(phase_set),
        exons=[[int(start), int(end), name] for _, start, end, name in exons],
    )


def updated_html(src):
    start = src.index("/* FONTS */") + len("/* FONTS */")
    src = src[:start] + "\n" + font_faces() + src[src.index("/* END FONTS */") :]
    for prefix, data in (("const version=", __version__), (LOCUS, locus_data()), (PREFIX, demo_data())):
        start = src.index(prefix) + len(prefix)
        end = src.index(";\n", start)
        payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
        src = src[:start] + payload.replace("<", r"\u003c") + src[end:]
    # Re-pin the only executable script when the embedded fixtures or UI change.
    scripts = re.findall(r"<script>(.*?)</script>", src, re.DOTALL)
    if len(scripts) != 1:
        raise ValueError("Expected one demo script")
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode("utf-8")).digest()).decode("ascii")
    src, count = re.subn(r"script-src 'sha256-[^']+';", f"script-src 'sha256-{digest}';", src)
    if count != 1:
        raise ValueError("Missing or duplicate demo script policy")
    return src


if __name__ == "__main__":
    HTML.write_text(updated_html(HTML.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
