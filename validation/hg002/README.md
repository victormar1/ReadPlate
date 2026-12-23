# Does the figure preserve real alignment boundaries?

**HG002 · GRCh38 chromosome 20 · Four paired windows**

We compared two renderings of four windows in public Oxford Nanopore (ONT) and PacBio HiFi alignments. The standard view shows **500 of 511** eligible alignments. The full view shows **all 511**. In each SVG, every expected aligned block appeared in the correct group and row with both boundaries intact. The [100-window benchmark](expanded/README.md) examines how often sampling hides all exact matches to a target.

| View | Rows | Aligned blocks | Files |
| --- | ---: | ---: | --- |
| Standard, seed 0 | 500 | 1,541 | [PDF](standard.pdf) · [SVG](standard.svg) · [Recipe](standard.json) |
| Full, same filters | 511 | 1,593 | [PDF](full.pdf) · [SVG](full.svg) · [Recipe](full.json) |

[![Standard eight-panel HG002 plate. ONT is on the left and HiFi on the right. From top to bottom the targets span 100, 305, 2 and 101 bases.](standard.svg)](standard.pdf)

## What to look for

The table gives **exact matches / target-overlapping alignments** before sampling. An exact match has a CIGAR deletion with both endpoints at the target boundaries. The denominator includes partial and complex overlaps. Across the eight panels, 498 of 511 eligible alignments overlap a target. The remaining 13 contribute to the window depth where aligned.

| Panels | Deleted bases on chr20, 1-based inclusive | Size | ONT | HiFi |
| --- | --- | ---: | ---: | ---: |
| A / B | 37,361,787–37,361,886 | 100 bp | 33 / 84 | 19 / 39 |
| C / D | 61,951,233–61,951,537 | 305 bp | 18 / 51 | 19 / 41 |
| E / F | 245,444–245,445 | 2 bp | 18 / 85 | 17 / 61 |
| G / H | 20,296,017–20,296,117 | 101 bp | 0 / 97 | 0 / 40 |

- **A and B** show staggered boundaries. A second 44 bp deletion overlaps the 100 bp interval in the benchmark. Some alignments contain several gaps separated by short aligned blocks. HP labels are local to each BAM and can switch between technologies.
- **C and D** show that a straight boundary can be faithful too. In D, all 19 target-overlapping HP1 alignments have the same 305 bp deletion.
- **E and F** use an 80 bp window to make a two-base gap legible. A deletion that extends beyond the target does not count as an exact match.
- **G and H** are a useful counterexample. The benchmark includes a 101 bp deletion and nearby insertions, but neither BAM has a qualifying primary alignment with that exact deletion. This observation alone cannot establish biological absence or equivalence between representations.

[Panel counts and block totals](results.tsv) · [Window definitions](panels.tsv) · [ReadPlate counting rules](../../docs/methods.md)

## What was checked

We selected four heterozygous, single-anchor deletion records from the draft GIAB v5.0q small and structural variant benchmarks. Each record lies inside its corresponding benchmark BED interval. The reference allele matches UCSC hg38 chr20. The coordinates above exclude the VCF anchor. These four deliberately selected contexts cannot estimate genome-wide performance.

We kept mapped, primary, CIGAR-bearing records at MAPQ ≥ 20, including marked duplicates and QC failures. No extra flanking anchor was required. Five bases of tolerance apply only to the separate near-match category. HP tags came directly from the BAMs. Each panel uses its own depth scale.

1. **Selection.** The default caps are 45 per tagged group and 10 unassigned in these windows. Seed 0 drops three rows in A, three in E and five in G. The full recipe raises the caps to 500 per tagged group and 1,000 unassigned, above the observed counts.
2. **Geometry.** The [independent verifier](../../tools/verify_hg002.py) imports no ReadPlate code. It sorts eligible records by the documented priority, clips htslib aligned blocks, joins touching intervals and decodes each SVG rectangle. It checks row order, HP group, 80% row height and both reference boundaries. Both SVGs had zero missing or extra blocks.
3. **Depth.** The four regions cover 1,979 bases per technology. All **3,958 panel positions** agreed across `samtools depth`, the depth tables, independent group counts and the reconstructed depth outlines and fills in both SVGs. The verifier requires rounding errors below 0.0001 base, row or depth unit.

These checks concern the display of a fixed set of alignments. They cannot validate the aligner, genotype, phase, allele frequency or variant caller. Mismatch colors, projected clip lengths and printed pixels fall outside this comparison. Labels may move or be omitted at narrow widths. Inspect the PDF at the intended print size.

## Replay outside the checkout

The [Linux engine](../../docs/installation.md#linux-engine) and Bash are required. Install samtools with HTTPS support for remote slicing, plus curl, gzip and GNU coreutils. Run from the repository root in Linux or WSL. Choose a **new output directory outside the checkout**. The script refuses an existing output path.

~~~bash
bash validation/hg002/replay.sh --fetch ../hg002-replay
~~~

This explicit command downloads the benchmark files, the chromosome reference and remote BAM indexes. It reads four bounded intervals from each large remote BAM using `samtools view -X --no-PG`. It writes local extracts and indexes, renders the two plates and eight individual panels, then runs the verifier. Allow space for several hundred MB. No application startup, test or CI job fetches these data.

To reuse the exact inputs offline, pass the previous `data/` directory and a fresh destination. To repeat only the checks, pass a completed replay directory to the verifier.

~~~bash
bash validation/hg002/replay.sh --local ../hg002-replay/data ../hg002-offline
.venv/bin/python tools/verify_hg002.py ../hg002-offline
~~~

The [source hashes](sources.sha256) pin the downloaded reference, benchmark pairs and BAM indexes. The verifier checks the benchmark files against the NIST manifest, the reference sequence checksum, contig lengths and SHA-256 digests of the sliced records serialized by the pinned pysam. It checks both views against [the recorded totals](results.tsv). A changed source, rendering rule or toolchain warrants investigation before updating any reference result.

The repository includes derived figures, numeric summaries, recipes, source checksums and verification code. The public source files and replay directories stay outside the checkout. The application kits omit this study.

## Sources and reuse

- **Oxford Nanopore Technologies Benchmark Datasets**, accessed 21 December 2026 through the [Registry of Open Data on AWS](https://registry.opendata.aws/ont-open-data/). We used the [GIAB 2023.05](https://epi2me.nanoporetech.com/giab-2023.05/) HG002 SUP haplotagged alignments. The registry lists [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Retain attribution and observe the noncommercial restriction when reusing ONT-derived material. HG002 corresponds to NA24385 from the NIGMS Human Genetic Cell Repository at the Coriell Institute for Medical Research.
- **National Institute of Standards and Technology (NIST), Genome in a Bottle (GIAB)** and PacBio provided the [HG002 PacBio HiFi Revio 2023-10-31 data](https://giab.s3.amazonaws.com/data/AshkenazimTrio/HG002_NA24385_son/PacBio_HiFi-Revio_20231031/README_HG002-PacBio-Revio.md). We used the 48× GRCh38-GIABv3 alignment. See the [NIST data policy](https://www.nist.gov/open/license).
- **NIST GIAB** provided the [draft GRCh38 v5.0q benchmark files](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio/HG002_NA24385_son/v5.0q/). See the [release notes](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio/HG002_NA24385_son/v5.0q/NIST_HG002_v5.0q_variant-benchmarksets_README.md), [T2T Q100 project](https://github.com/marbl/hg002) and the paper that describes this benchmark, Hansen NF et al. A complete diploid human genome benchmark for personalized genomics. Cell 189(16):4857–4875.e31 (2026). [doi:10.1016/j.cell.2026.06.016](https://doi.org/10.1016/j.cell.2026.06.016).
- **UCSC Genome Browser** provided the [hg38 chromosome 20 reference](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/chromosomes/).

On 21 December 2026, the author of ReadPlate extracted the selected intervals, filtered and sampled alignments, computed counts and generated the figures. These derived analyses are independent of the data providers. The terms of the source data above apply to the figures, tables and summaries in this directory. The [ReadPlate license](../../LICENSE) covers the software, including the replay and checking code.
