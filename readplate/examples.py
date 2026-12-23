"""Demo presets shared by Windows and WSL. Data are wholly synthetic."""

from dataclasses import asdict
from pathlib import Path

from .settings import Settings

ROOT = Path(__file__).resolve().parents[1]
# Arbitrary positions on a random sequence, 1-based inclusive. They follow no
# real gene or sample.
CONTIG = "syn1"
DELETION = (1157, 1220)
SMALL_DELETION = (3052, 3055)
CLIP_AFTER = 5232
SNP = 5291
_TARGET = "{}-{}".format(*DELETION)
DEMOS = {
    "del64": ("Délétion de 64 pb", dict(region="syn1:1001-1360", deletion=_TARGET)),
    "del4": (
        "Délétion de 4 pb",
        dict(region="syn1:3001-3096", deletion="{}-{}".format(*SMALL_DELETION)),
    ),
    "clips": ("Soft clips et SNP", dict(region="syn1:5001-5420", clip_after=CLIP_AFTER)),
    "unphased": ("Sans phase + VCF annoté", dict(region="syn1:5001-5420")),
    "whatshap": (
        "WhatsHap sur BAM sans HP",
        dict(region="syn1:1001-1360", phase="whatshap", deletion=_TARGET, annotate_vcf=False),
    ),
}


def demo_job(key):
    data = ROOT / "examples" / "data"
    no_tags = key in ("unphased", "whatshap")
    return dict(
        bam=str(data / ("untagged.bam" if no_tags else "demo.bam")),
        fasta=str(data / "reference.fa"),
        bed=str(data / "exons.bed"),
        vcf=str(data / "variants.vcf") if no_tags else "",
        settings=asdict(Settings(**DEMOS[key][1])),
    )
