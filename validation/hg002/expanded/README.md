# Does sampling hide an alignment pattern?

**HG002 · GRCh38 chromosome 20 · 100 paired windows**

We tested **100 distinct windows** in public Oxford Nanopore (ONT) and PacBio HiFi alignments. The two platforms give 200 panels. Rendering each panel at three row caps produced **600 SVGs**. Every expected aligned block and insertion mark matched its source geometry. Depth agreed with `samtools depth` at all **47,480** positions, counted once per window and platform across the three views.

The default caps removed 190 of 12,362 eligible alignment rows. All 167 panels with at least one exact CIGAR match kept at least one. With a cap of 12 rows per group, **three panels lost their last exact match**. Depth still used every eligible alignment.

| View, seed 0 | Visible rows | Aligned blocks | Insertion ticks | Panels sampled / 200 | Panels with an exact match / 200 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default | 12,172 | 22,982 | 4,643 | 31 | 167 |
| Full | 12,362 | 23,413 | 4,717 | 0 | 167 |
| Stress | 4,882 | 8,971 | 1,904 | 192 | 164 |

### Where all exact matches disappeared

All three losses occurred in ONT panels. Each cell below gives exact matches divided by the rows displayed in that window. The full view shows all eligible rows.

| chr20 anchor | Insertion | Full | Default | 12 per group | Omission alert at 12 |
| ---: | ---: | ---: | ---: | ---: | --- |
| 5,590,542 | 17 bp | 1 / 89 | 1 / 83 | 0 / 28 | Yes |
| 22,882,762 | 167 bp | 4 / 83 | 4 / 83 | 0 / 30 | Yes |
| 63,235,393 | 381 bp | 1 / 56 | 1 / 56 | 0 / 25 | Yes |

The four rows carrying the 167 bp insertion all belonged to HP2. The sampling audit flagged all three losses, including the 17 bp and 381 bp insertions with only one supporting row each. The replay checks the group, insertion anchor and length. Check all eligible rows when an uncommon event matters.

[100 targets](targets.tsv) · [200 panel summaries](results.tsv) · [Audit script](../../../tools/benchmark_hg002.py) · [Four illustrated examples](../README.md)

## What counts as a match?

Each panel is one locus on one platform. A row is a primary mapped alignment with a CIGAR and MAPQ ≥ 20, including marked duplicates and QC failures. Long reads can contribute to multiple windows. HP groups follow each BAM independently.

- `anchor` is the 1-based VCF position. An exact deletion is a single CIGAR `D` from `anchor + 1` through `anchor + length_bp`, inclusive. An exact insertion is a single `I` of that length immediately after the anchor. We do not compare inserted sequences, normalize across repeats or combine nearby operations.
- Each view's `_exact` counts displayed rows with that pattern. The `_rows` count covers the entire window, including rows that never reach the anchor. Their ratio cannot estimate an allele fraction. Even with all rows shown, 33 panels had no exact match, including 20 of the 50 cluster panels.
- `_blocks` and `_ticks` count all displayed aligned rectangles and visible insertion markers of at least five bases, including events away from the target. `depth_positions` is the window width, counted once per platform.

## Selection before sampling

The selector uses the draft Genome in a Bottle (GIAB) v5.0q benchmark for chr20 before examining either BAM. It keeps phased heterozygous biallelic indels with a single shared anchor, filter PASS or unset, reference allele matching hg38, and the full reference allele inside the corresponding benchmark BED. Small and structural records use their respective files, split at 50 bp. Each stratum contributes 13 targets of 5–49 bp and 12 of 50–500 bp. This draw produced **50 deletions and 50 insertions** spanning 5–477 bp.

1. **Cluster** takes precedence when another eligible 1–500 bp indel at a different anchor overlaps or lies within 50 bp of the reference interval. This is a proximity rule for challenging contexts. It does not establish a single complex allele.
2. **Repeat** covers remaining records with the benchmark's TRF flag. The other two strata are remaining **deletions** and **insertions** without that flag. Absence of the flag cannot exclude all repetitive sequence.
3. Within each stratum and size class, candidates are ranked by SHA-256 of the zero-based anchor, operation and length. Greedy selection enforces at least 5 kb between anchors across strata. The window includes the VCF reference allele and 100 bp on each side. Coordinates in the TSV are 1-based inclusive.

## Checks and limits

The [independent geometry helpers](../../../tools/verify_hg002.py) sort eligible alignments by seed-zero priority, join touching htslib aligned blocks and recover group, row, height and both boundaries from SVG paths. The audit also reconstructs insertion positions from CIGARs and checks each marker's row and horizontal extent. It checks group depths from aligned blocks, total depth with `samtools depth`, and the numeric scale, fill and outline in each SVG. The renderer's own SVG verification must also pass. Geometry tolerances are below 0.0001 reference base, row or depth unit.

We also reconstructed every missing D and I pattern within each pooled HP label, independently of the 25 highlights. Each check identifies one panel, HP label, operation, boundary and length. D operations overlap the parent window. I operations are at least 5 bp long and anchored within its boundaries. A row contributes once per pattern. The default sample lost **112** patterns, including **108** with a single supporting alignment. The stress sample lost **3,798**, including **3,385** with a single supporting alignment. Every expected omission matched the sampling table. With all eligible rows, there were none. These counts include events away from the target and can include alignment noise.

The standard cap is 45 per tagged group, with 10 unassigned rows when at least 20 reads carry recognized HP tags and 90 otherwise. The full view uses `--all-reads` and requires that all eligible rows fit within 500 per tagged group and 1,000 unassigned. Stress uses 12 per group, including unassigned. All views disable group badges and mismatches for this audit.

These results describe one chromosome, one sample and one seed. They cannot establish how well an aligner or caller performs across a genome, or determine a genotype or phase. The audit does not assess soft-clip projections, every annotation or print legibility. The SVGs are temporary. The repository retains target coordinates, variant descriptors and aggregate counts.

## Replay outside the checkout

Use the [Linux or WSL setup and public sources](../README.md#replay-outside-the-checkout) from the four-window study. From the repository root, run the first command only if you need to acquire those inputs. The second requires a fresh external work directory and downloads bounded slices from the two public BAMs using the existing remote indexes. The local slices occupy about 311 MB. No application startup or CI job runs this audit.

~~~bash
bash validation/hg002/replay.sh --fetch ../hg002-replay
.venv/bin/python tools/benchmark_hg002.py --fetch ../hg002-replay/data ../hg002-100
~~~

Repeat offline with the same external directories. Set `--workers 1` to reduce concurrent memory use.

~~~bash
.venv/bin/python tools/benchmark_hg002.py --local ../hg002-replay/data ../hg002-100
~~~

The tool checks source hashes, reference sequence, extracted SAM record digests, selected targets and every result field. A changed input or expectation stops the replay. The recorded run used Python 3.10.12, pysam 0.24.1 and Matplotlib 3.10.9.

**[Data sources, attribution and reuse terms](../README.md#sources-and-reuse)** apply to this extension, including Oxford Nanopore Technologies Benchmark Datasets (CC BY-NC 4.0), NIST GIAB, PacBio and UCSC. The author of ReadPlate extracted the public windows, sampled alignments, checked the figures and calculated these summaries independently.
