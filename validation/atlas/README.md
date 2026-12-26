# Public long-read atlas

[Overview PDF](overview.pdf) · [Ten genomes](#ten-genomes-at-the-same-locus) · [Two platforms](#one-genome-on-two-platforms) · [RNA](#two-long-read-rna-replicates) · [Split reads](#what-changes-with-split-reads) · [Counts](results.tsv) · [Replay](#replay-the-atlas) · [Sources](#sources-and-reuse)

**100 panels, ten vector plates, 17 distinct GRCh38 windows.** Start with the overview. Each pair changes one aspect of the comparison. Look at the numeric depth maxima before comparing track heights. Each panel has its own scale.

[![HG002 on two platforms, HG00513 and NA12878 at the same locus, and two K562 MYL6 RNA replicates.](overview.png)](overview.pdf)

- **A–B** show the same 1,917 bp target in two HG002 alignments. Blue and orange reflect the HP tags supplied in each BAM. An HP number has local meaning within its phase set.
- **C–D** show two public genomes at one 6,065 bp target. Ten eligible HG00513 alignments have this exact gap. NA12878 has no exact match. All eligible alignments in both windows are visible.
- **E–F** show the same MYL6 window in two K562 RNA replicates. Follow the thin bridges between aligned blocks. Each one traces a reference skip (`N`).

These are new ReadPlate analyses of released alignments. The publications and public catalogues identify the sources and targets. The panel selection, figures and counts below are specific to this atlas.

## Ten genomes at the same locus

Eight [1KG ONT Vienna](#sources-and-reuse) structural variant records define eight chromosome 20 windows. Each PDF uses the same ten methods-development samples in the same order. Their eligible rows have no usable HP tags in these windows. Grey is intentional.

| A | B | C | D | E | F | G | H | I | J |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HG00268 | HG00513 | HG00731 | HG02554 | HG02953 | NA12878 | NA19129 | NA19238 | NA19331 | NA19347 |

| Plate PDF | Target | 1-based anchor | Panels with an exact operation | Where to look |
| --- | ---: | ---: | ---: | --- |
| [SvimAsm00161479](SvimAsm00161479.pdf) | 6,065 bp D | 7,116,134 | 7/10 | Compare the nearly empty interval in B with the continuous coverage in F. |
| [SvimAsm00161636](SvimAsm00161636.pdf) | 62 bp D | 10,150,114 | 3/10 | Compare A, F and G at the same narrow gap. |
| [SvimAsm00161750](SvimAsm00161750.pdf) | 1,146 bp I | 13,065,907 | 1/10 | Only G has an exact anchor and length match, on one alignment. Other ticks mark other insertions. |
| [SvimAsm00162212](SvimAsm00162212.pdf) | 2,682 bp D | 21,305,452 | 4/10 | Compare A–C with G–H in the [HG002 plate](giab.pdf) at the same coordinates. |
| [SvimAsm00163411](SvimAsm00163411.pdf) | 100 bp D | 37,361,786 | 1/10 | In A, ten eligible alignments have the exact operation. |
| [SvimAsm00164060](SvimAsm00164060.pdf) | 305 bp I | 49,963,267 | 1/10 | In A, one of the 67 eligible alignments has the exact operation. |
| [SvimAsm00164424](SvimAsm00164424.pdf) | 6,006 bp D | 55,859,554 | 6/10 | Compare the different endpoints in A and B with the open interval in D. |
| [SvimAsm00165005](SvimAsm00165005.pdf) | 305 bp D | 61,951,232 | 8/10 | Compare B and G with their neighbours. Both lack an exact gap. |

The operation column asks whether **any** eligible alignment has the specified CIGAR anchor, type and length. A target can be present in the study catalogue while no alignment in an individual file matches it exactly. A purple tick marks an insertion site. Its width does not encode the number of inserted bases.

## One genome on two platforms

[Open the eight-panel HG002 PDF](giab.pdf) · [GIAB benchmark and alignments](#sources-and-reuse)

The left column uses Oxford Nanopore and the right column uses PacBio HiFi. Each cell below gives the number of alignments with the exact operation **before → after** display sampling. The target names are local shorthand for records in the draft GIAB v5.0q benchmark.

| Panels | GRCh38 chr20 target | ONT | HiFi | What to compare |
| --- | --- | ---: | ---: | --- |
| A–B | D 6,045,050–6,046,966 | 24 → 21 | 18 → 18 | Partial alignments and depth at the boundaries |
| C–D | I 296 bp after 7,719,012 | 18 → 17 | 16 → 16 | Insertion markers in the two HP groups |
| E–F | D 16,098,405–16,104,724 | 18 → 18 | 19 → 19 | [Including supplementary alignments](#what-changes-with-split-reads) |
| G–H | D 21,305,453–21,308,134 | 87 → 62 | 50 → 50 | Grey rows in G and available HP tags in H |

An exact operation can disappear from some rows when the display cap applies. The depth trace still uses every eligible alignment. See the [separate 100-window study](../hg002/expanded/README.md) for a controlled comparison of three display caps.

## Two long-read RNA replicates

[Open the twelve-panel K562 PDF](encode.pdf) · [ENCODE experiment ENCSR983KDL](https://www.encodeproject.org/experiments/ENCSR983KDL/)

Left and right are PacBio poly(A)+ RNA replicates 1 and 2. A GENCODE transcript span locates each window. Reads are selected by window overlap. A row can have several skips, and a skip can extend past the edge of the window.

| Panels | Window | Eligible, left / right | Drawn N bridges, left / right |
| --- | --- | ---: | ---: |
| A–B | ACTB | 4,844 / 4,842 | 78 / 165 |
| C–D | GAPDH | 3,420 / 4,107 | 442 / 487 |
| E–F | MYL6 | 1,323 / 2,003 | 267 / 246 |
| G–H | RPL13A | 849 / 1,213 | 479 / 475 |
| I–J | RPS24 | 3,524 / 6,201 | 150 / 112 |
| K–L | TPM1 | 91 / 90 | 563 / 576 |

All twelve panels display 90 rows. In J only 90 of 6,201 eligible alignments are visible, while L displays every eligible alignment. G and H exclude 1,597 and 2,291 low-MAPQ records respectively. Gene labels locate the examples. These counts cannot establish gene expression, isoform identity or splice-junction accuracy.

## What changes with split reads

[![Two paired views with primary alignments on the left and supplementary alignments enabled on the right.](split.png)](split.pdf)

In the [archived comparison PDF](split.pdf), HG002 HiFi at the 6,320 bp target gains nine visible links in A–B and peak depth changes from 65× to 66×. HG02953 ONT at the 6,065 bp target gains ten visible links in C–D and the peak changes from 42× to 45×.

Since 0.4.0, replaying D puts rearranged segments of the same read on one row. The replay retains all ten earlier links and draws one more between parts of a read. It checks the eleven dashed links and six segment ends separately against the SVG and report. Peak depth stays at 45×.

The right column enables [`--split-reads`](../../docs/methods.md#split-reads). A dashed link connects records from one read. Only aligned bases add to depth. The link contributes no bases and does not establish a deletion. A dotted red extension projects soft-clipped sequence. The overview and this comparison reuse existing windows and are excluded from the 100-panel totals.

## Read the tables

[targets.tsv](targets.tsv) defines 18 entries. The shared 2,682 bp window accounts for the difference between 18 entries and 17 distinct intervals. Coordinates are GRCh38, 1-based inclusive. For a deletion of length `n` anchored at `p`, the affected interval is `p + 1` through `p + n`. An insertion follows `p`.

[results.tsv](results.tsv) has one row per plate letter and file, keyed by `plate` and `panel`.

| Columns | Interpretation |
| --- | --- |
| `eligible`, `shown` | All primary alignments passing the window filters, then rows drawn. Partial overlaps count even if they do not reach the target. |
| `with_op`, `shown_with_op` | Rows with at least one matching operation before and after sampling. D and I require an exact CIGAR anchor and length. N requires any skip intersecting the window. |
| `peak`, `positions` | Peak aligned depth before sampling and number of bases checked in the panel. |
| `blocks`, `insertion_marks`, `skip_bridges` | Individual SVG features across the selected rows. One row can contribute many features. |
| `excluded`, `low_mapq`, `supplementary_excluded` | Total exclusions and two of the reasons. See the replay's panel reports for the full breakdown. |
| `sampling_alerts` | Alerts from all screened events, including the loss of the only supporting row in a group. A flag may concern an event other than the chosen target. |

These raw CIGAR counts do not normalize alternate representations, check inserted sequence, impose flanking anchors or apply ReadPlate's [target classification](../../docs/methods.md). An operation may occur next to other operations. Zero matches cannot rule out a variant. The sample of windows was curated to show different drawing problems. It cannot measure calling accuracy or population frequency.

The main plates use primary alignments with MAPQ ≥20, no extra duplicate or QC-fail filter and no base-quality filter. The seed is 0. The cap is 45 per tagged HP and 90 unassigned, reduced to 10 unassigned when at least 20 eligible alignments carry HP1 or HP2. No phasing was added. Base differences are off. Terminal clips are enabled for DNA only. In SvimAsm00164424 panel B the report reaches its 1,024-entry event histogram limit. The independent operation counts rescan the alignments directly.

## Replay the atlas

Use a [configured Linux or WSL checkout](../../docs/installation.md#linux-engine), `curl` and `samtools` with HTTPS support. Run from the repository root. Choose a new directory outside the checkout. Allow about 2 GB of disk space. The fetch downloads the two RNA BAMs and supporting files and reads only indexed windows from the remote DNA alignments. The application and CI never run it automatically.

~~~bash
.venv/bin/python validation/atlas/replay.py --fetch --out ../atlas-run
~~~

To repeat the rendering and checks offline using the 14 verified slices from that run, choose a new output directory.

~~~bash
.venv/bin/python validation/atlas/replay.py --local ../atlas-run/data --out ../atlas-repeat
~~~

To use a single window in a new figure, run the ordinary CLI on an extracted slice. This example reproduces the region and deletion target in overview panel C. The standalone layout differs from the plate.

~~~bash
.venv/bin/python -m readplate --bam ../atlas-run/data/HG00513.bam \
  --region chr20:7113001-7125300 --deletion 7116135-7122199 \
  --depth-scale --title "HG00513 / ONT" --out ../atlas-example --json
.venv/bin/python -m readplate --verify ../atlas-example --json
~~~

Expect 21 eligible primary alignments in the window. Of these, 15 overlap the target, ten match exactly and five are undetermined. All are unassigned. If you also use `--inspect`, it suggests `--split-reads` here. That mode includes supplementary records and gives a different denominator. The command above keeps the primary-only setting used in the atlas.

The [retrieval script](acquire.py) checks [download hashes](sources.sha256), reference alleles and transcript spans. The [replay](replay.py) checks [ordered record hashes](records.sha256) independent of BAM compression and program headers. It writes the recipes, complete PDF/SVG/PNG bundles, reports and a fresh results table outside Git. A changed input or measurement stops the run. The scripts do not refresh baselines.

The [validation guide](../../docs/validation.md#public-long-read-atlas) describes the independent SVG and depth checks. The eight Vienna plate names match their IDs. The other recipes are `giab.json`, `encode.json`, `overview.json` and `split.json`. To regenerate a plate separately, run `.venv/bin/python -m readplate --compose ../atlas-run/encode.json --out ../atlas-rna --json`.

## Sources and reuse

ReadPlate extracted the listed windows from public files on 23 December 2026, filtered and sampled the alignments and generated these illustrations and aggregate counts. Cite the applicable providers and observe their terms when reusing the outputs. The [software license](../../LICENSE) covers the scripts. Raw alignments, read names and per-read sequences are excluded from the repository.

**1000 Genomes ONT Vienna.** Schloissnig S et al. [Structural variation in 1,019 diverse humans based on long-read sequencing](https://pubmed.ncbi.nlm.nih.gov/40702182/). Nature (2025). [DOI](https://doi.org/10.1038/s41586-025-09290-7). We used the ten samples designated for methods development in the [project reuse policy](https://github.com/1kg-ont-vienna/sv-analysis#data-reuse-policy), the [IGSR collection](https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1KG_ONT_VIENNA/) and [SVIM-asm hg38 v1.1](https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1KG_ONT_VIENNA/release/v1.1/svim-asm-hg38/). DNA came from the Coriell Institute for Medical Research. The project requests this acknowledgement.

> These data were generated at the Institute of Molecular Pathology (Vienna, Austria) with funds provided by Boehringer-Ingelheim.

**HG002.** Hansen NF et al. [A complete diploid human genome benchmark for personalized genomics](https://pubmed.ncbi.nlm.nih.gov/42561913/). Cell (2026). Targets come from the [draft GIAB GRCh38 v5.0q benchmark](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio/HG002_NA24385_son/v5.0q/). HG002 corresponds to NA24385 from the NIGMS Human Genetic Cell Repository at Coriell. The alignments come from [Oxford Nanopore Technologies Benchmark Datasets, GIAB 2023.05](https://epi2me.nanoporetech.com/giab-2023.05/) and [NIST GIAB and PacBio, Revio 48×](https://giab.s3.amazonaws.com/data/AshkenazimTrio/HG002_NA24385_son/PacBio_HiFi-Revio_20231031/README_HG002-PacBio-Revio.md). The [ONT registry](https://registry.opendata.aws/ont-open-data/) specifies [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Keep attribution and restrict reuse of HG002 ONT material to noncommercial purposes. This includes the corresponding panels in the overview and HG002 plate. [Further credits and terms](../hg002/README.md#sources-and-reuse).

**ENCODE.** We thank the ENCODE Consortium and the laboratory of Ali Mortazavi at UC Irvine (UM1HG009443) for [ENCSR983KDL](https://www.encodeproject.org/experiments/ENCSR983KDL/) ([DOI](https://doi.org/10.17989/ENCSR983KDL)), K562 PacBio Sequel II long-read RNA alignments [ENCFF661OEY](https://www.encodeproject.org/files/ENCFF661OEY/) and [ENCFF645UVN](https://www.encodeproject.org/files/ENCFF645UVN/). See the [ENCODE data use policy](https://www.encodeproject.org/about/data-use-policy/), [citation guidance](https://www.encodeproject.org/help/citing-encode/), [integrative analysis](https://pubmed.ncbi.nlm.nih.gov/22955616/) and portal papers from [2020](https://pubmed.ncbi.nlm.nih.gov/31713622/) and [2025](https://pubmed.ncbi.nlm.nih.gov/41168159/).

**Reference and coordinates.** UCSC Genome Browser [hg38 chromosome 20](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/chromosomes/) and [GENCODE v47 comprehensive transcripts](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/wgEncodeGencodeCompV47.txt.gz).
