"""Index candidates shared by the Windows application and Linux engine."""

from pathlib import Path


def sidecars(path, role):
    path = Path(path)
    if role == "bam":
        return [
            candidate
            for ext in (".bai", ".csi")
            for candidate in (Path(str(path) + ext), path.with_suffix(ext))
        ]
    suffixes = {"fasta": (".fai", ".gzi"), "vcf": (".tbi", ".csi")}
    return [Path(str(path) + ext) for ext in suffixes.get(role, ())]
