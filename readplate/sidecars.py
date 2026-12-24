"""Index candidates shared by the Windows application and Linux engine."""

from pathlib import Path


def sidecars(path, role):
    path = Path(path)
    if role == "bam":
        suffix = path.suffix.lower()
        extensions = (".crai",) if suffix == ".cram" else (".bai", ".csi")
        if suffix not in (".cram", ".bam"):
            extensions += (".crai",)
        return [
            candidate for ext in extensions for candidate in (Path(str(path) + ext), path.with_suffix(ext))
        ]
    suffixes = {"fasta": (".fai", ".gzi"), "vcf": (".tbi", ".csi")}
    return [Path(str(path) + ext) for ext in suffixes.get(role, ())]
