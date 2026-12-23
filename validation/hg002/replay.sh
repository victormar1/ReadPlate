#!/usr/bin/env bash
# Explicit, standalone replay. The app and CI never invoke this script.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
root=$(cd -- "$here/../.." && pwd -P)
case "${1:-}:$#" in
  --fetch:2) work=$(realpath -m -- "$2") ;;
  --local:3) inputs=$(realpath -e -- "$2"); work=$(realpath -m -- "$3") ;;
  *) echo "Usage: bash replay.sh --fetch NEW_DIR | --local DATA_DIR NEW_DIR" >&2; exit 2 ;;
esac
if [[ "$work" == "$root" || "$work" == "$root/"* || -e "$work" || -L "$work" ]]; then
  echo "Choose a new directory outside the ReadPlate checkout." >&2
  exit 2
fi
cd -- "$root"
py="$root/.venv/bin/python"
"$py" -c 'import pysam, matplotlib'
command -v samtools >/dev/null
mkdir -- "$work"

fetch() {
  curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 2 --connect-timeout 30 -o "$1" "$2"
}

fetch_inputs() {
  local giab ont hifi type url
  giab=https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio/HG002_NA24385_son/v5.0q
  ont=https://ont-open-data.s3.amazonaws.com/giab_2023.05/analysis/variant_calling/hg002_sup_all/hg002.haplotagged.bam
  hifi=https://giab.s3.amazonaws.com/data/AshkenazimTrio/HG002_NA24385_son/PacBio_HiFi-Revio_20231031/HG002_PacBio-HiFi-Revio_20231031_48x_GRCh38-GIABv3.bam
  local regions=(chr20:245390-245500 chr20:20295780-20296350 chr20:37361500-37362100 chr20:61950500-61952000)
  fetch chr20.fa.gz https://hgdownload.soe.ucsc.edu/goldenPath/hg38/chromosomes/chr20.fa.gz
  fetch checksum.md5 "$giab/checksum.md5"
  for type in smvar stvar; do
    fetch "$type.bed" "$giab/HG002_GRCh38_v5.0q_$type.benchmark.bed"
    fetch "$type.vcf.gz" "$giab/HG002_GRCh38_v5.0q_$type.vcf.gz"
  done
  mkdir remote_indexes
  fetch remote_indexes/ont.bai "$ont.bai"
  fetch remote_indexes/hifi.bai "$hifi.bai"
  sha256sum --check "$here/sources.sha256"
  gzip -dc chr20.fa.gz > chr20.fa
  samtools faidx chr20.fa
  for type in ont hifi; do
    url=$ont
    if [[ "$type" == hifi ]]; then url=$hifi; fi
    # Use the remote BAM index only for the four disjoint regions.
    samtools view --no-PG -b -X -o "$type.bam" "$url" "remote_indexes/$type.bai" "${regions[@]}"
    samtools index "$type.bam"
  done
}

if [[ "$1" == --fetch ]]; then
  mkdir "$work/data"
  (cd "$work/data" && fetch_inputs)
else
  ln -s -- "$inputs" "$work/data"
fi
cp -- "$here"/{standard.json,full.json,panels.tsv} "$work/"
for mode in standard full; do
  "$py" -m readplate --compose "$work/$mode.json" --out "$work/$mode"
done
"$py" -m readplate --batch "$work/panels.tsv" --out "$work/panels" --digest-inputs
"$py" tools/verify_hg002.py "$work"
