# <img src="studio/brand.svg" width="42" alt=""> ReadPlate

[![Synthetic checks on main](https://github.com/victormar1/ReadPlate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/victormar1/ReadPlate/actions/workflows/ci.yml) [![Release v0.5.0](docs/badges/version.svg)](https://github.com/victormar1/ReadPlate/tree/v0.5.0) [![CLI for Windows and Linux](docs/badges/cli.svg)](docs/cli.md) [![HG002, 600 SVGs checked](docs/badges/hg002.svg)](docs/validation.md#public-hg002-validation)

**Turn an alignment file and a genomic interval into a compact, haplotype-aware figure.** ReadPlate draws selected alignments to scale, calculates depth across all eligible reads and lets you inspect omitted rows. Export a vector PDF, editable SVG and high-resolution PNG with the methods and counts.

[**Try the demo**](https://readplate.pubmatcher.fr/) · [100 public panels](#public-long-reads) · [Install](docs/installation.md) · [Command line](docs/cli.md) · [AI assistants](docs/ai-assistants.md) · [Local Studio](docs/local-studio.md) · [First figure](docs/first-figure.md) · [Documentation](docs/README.md) · [Methods](docs/methods.md) · [Validation](docs/validation.md) · [Changelog](CHANGELOG.md)

[![Synthetic 64 bp deletion. Several blue HP1 segments continue into the gap from the right guide. Orange HP2 reads span the target. Depth is calculated before sampling.](examples/del64/figure.png)](examples/del64/figure.pdf)

**Why do some blue lines continue into the gap?** Among the 120 eligible HP1 alignments, 78 have a deletion with exactly the marked boundaries. The other 42 have different endpoints. This drawing shows 32 exact matches and 13 other deletions among 45 HP1 rows. The depth trace uses all 240 eligible alignments across both groups. [Open the SVG](examples/del64/figure.svg) · [Inspect the report](examples/del64/report.json)

**Want to see every row?** Select **Show all reads** in Studio or Desktop, then **Restore row limits** to return to the same selection. For a compact answer for scripts and AI assistants, add `--brief` to a single render. The [command guide](docs/cli.md#read-the-json-answer) explains how to check for missing patterns.

## Open a BAM or CRAM without installing the engine

Open **ReadPlate-Web-0.5.0.html** in a recent desktop browser. Choose **Open files** and select a coordinate-sorted BAM with its BAI or CSI, or a **CRAM with its CRAI and original FASTA + FAI**. Enter the region. The browser decodes the indexed slices locally. All five built-in examples run on synthetic BAMs. The same file works offline. [Build the HTML with one command and follow the walkthrough](docs/browser.md).

Web reads local files in a browser worker. It has no upload endpoint, telemetry or persistent project storage. The browser and the CLI implement the same core counting rules with different renderers. Confirm the assembly and matching index, keep downloads private and read the [limits](docs/browser.md#evidence-and-limits).

## Start here

**We recommend the command line for reproducible analyses.** Keep the command, settings and input versions together to rerun a figure. The CLI is optional. Desktop and Local Studio use the same engine and work without a terminal.

| Your goal | Route |
| --- | --- |
| Render and verify a figure on Windows, Linux or WSL | [Run two commands](#render-and-verify-one-panel), then [replay a saved configuration](docs/cli.md#reuse-a-configuration) or [a Studio revision](docs/cli.md#replay-a-studio-revision). |
| Let your AI assistant do it | Send it [this message](docs/ai-assistants.md#what-to-send). It follows [AGENTS.md](AGENTS.md) to find the event, draw the figure, check it and draft the caption. Read the [privacy note](docs/ai-assistants.md#before-you-share-patient-data) first. |
| Analyze a BAM or CRAM in a browser without a server | [ReadPlate Web](docs/browser.md) opens indexed alignments on this device. Save a plate or replay a project. The installed CLI also accepts both formats. |
| Work with the installed engine in a browser | After [installation](docs/installation.md), double-click **ReadPlate Studio.cmd**. [Inspect the four omitted reads](docs/local-studio.md#first-run-in-five-steps), compare a second BAM or CRAM, compose a plate and save a verified export. |
| Fit a panel to a journal column | In Local Studio, [customize the export](docs/local-studio.md#customize-a-figure-before-export). Check the actual SVG, dimensions and PNG resolution before saving. |
| Try five synthetic examples without installing anything | [Open the online demo](https://readplate.pubmatcher.fr/) or run the [standalone HTML file](docs/demo.html) from disk. The demo has no file upload. [Walkthrough](docs/web-studio.md) |
| Use your own BAM or CRAM on Windows | [Install from source](docs/installation.md#windows-from-source). For a computer without internet access, [build an offline kit](docs/installation.md#offline-kit) on a connected one. Double-click `ReadPlate.cmd`. [Desktop guide](Guide.txt) |
| Prepare a manuscript | [Prepare a caption and methods](docs/manuscript.md), [check the export](docs/validation.md#verify-a-saved-export) and preserve the original recipe. |

**English is the default** in Local Studio and Desktop. Choose **Français** for French controls. Both Windows interfaces run the same WSL engine. Local Studio uses a temporary session on this computer. Save your revision before closing the tab. The CLI and generated manuscript text are in English. Use private, unsynced storage outside the checkout for research files. [Data handling](SECURITY.md)

## Render and verify one panel

After [installation](docs/installation.md), run one of these pairs from the ReadPlate folder. Choose a fresh output directory for each run. For all options, use `--help` with the same launcher.

**PowerShell**

~~~powershell
.\ReadPlate.cmd --demo del64 --out results/first-figure
.\ReadPlate.cmd --verify results/first-figure --json
~~~

**Linux or WSL**

~~~bash
.venv/bin/python -m readplate --demo del64 --out results/first-figure
.venv/bin/python -m readplate --verify results/first-figure --json
~~~

Expect `report.status` to be `matched` with **90 of 240 rows, 201 aligned blocks and 360 depth positions**. The export passes verification even though the display sample omits all four `57D` alignments at 1157–1213. The [sampling table](examples/del64/sampling.tsv) records that omission and others supported by just one alignment. [Find those four reads](docs/first-figure.md#find-the-omitted-57d).

## Choose an example

| Preset | What to look for | Original files |
| --- | --- | --- |
| `del64` | Breakpoint variation and omitted reads | [PDF](examples/del64/figure.pdf) · [SVG](examples/del64/figure.svg) · [Counts](examples/del64/report.json) |
| `del4` | A four-base gap at print size | [PDF](examples/del4/figure.pdf) · [SVG](examples/del4/figure.svg) · [Counts](examples/del4/report.json) |
| `clips` | Projected soft clips and a base difference | [PDF](examples/clips/figure.pdf) · [SVG](examples/clips/figure.svg) · [Counts](examples/clips/report.json) |
| `unphased` | VCF annotations with unassigned grey rows | [PDF](examples/unphased/figure.pdf) · [SVG](examples/unphased/figure.svg) · [Counts](examples/unphased/report.json) |
| `whatshap` | Reads assigned using a phased VCF and FASTA | [PDF](examples/whatshap/figure.pdf) · [SVG](examples/whatshap/figure.svg) · [Counts](examples/whatshap/report.json) |

The [six-panel recipe](examples/plate.json) adds a linked detail that retains the parent selection and row order. The [batch manifest](examples/batch.tsv) produces separate panels. [Additional tracks](docs/special.md) cover reference skips, reciprocal SA links and explicit MM/ML observations.

## Use a BAM or CRAM and a region

~~~bash
.venv/bin/python -m readplate \
  --bam examples/data/demo.bam --region syn1:3001-3096 \
  --fasta examples/data/reference.fa --bed examples/data/exons.bed \
  --deletion 3052-3055 --depth-scale --title "Synthetic 4 bp deletion"
~~~

For [direct CRAM input](docs/cli.md#read-a-cram-directly), use `--cram reads.cram --fasta reference.fa`. Desktop and Local Studio use the same local decoder. Select the original FASTA and keep the CRAI beside the CRAM. No whole-file conversion is needed.

- **Coordinates.** Use a coordinate-sorted, single-sample file and a window up to 100,000 bp. Regions and targets are 1-based inclusive. BED uses zero-based, half-open intervals.
- **Selection.** Depth uses all eligible alignments before sampling. The default filters retain primary records with MAPQ ≥20. For a deletion so large that the aligner splits the reads, add [`--split-reads`](docs/methods.md#split-reads). Mark an inversion, a tandem duplication, an insertion or a translocation with [its own option](docs/cli.md#mark-an-inversion-a-duplication-an-insertion-or-a-translocation). Up to 45 rows per tagged haplotype are drawn using a deterministic ranking independent of the allele.
- **Phase.** Existing HP tags group reads. A VCF alone annotates sites. Request `--phase whatshap` with a suitable phased VCF and matching reference to reassign reads on a working copy. HP labels are local to phase blocks.
- **Interpretation.** D leaves a gap, N has a thin bridge and dotted extensions project unaligned sequence. Visible row proportions cannot establish allele frequency or genotype. [Counting rules and limits](docs/methods.md)

## Public long reads

**What does a gap mean?** Compare a deletion in genomic DNA with a reference skip in RNA. The [public atlas](validation/atlas/README.md) contains 100 panels across 17 GRCh38 windows. Each plate pairs the figure with the [counts before and after sampling](validation/atlas/results.tsv).

![Six GRCh38 panels. HG002 on two sequencing platforms, two 1000 Genomes samples at a 6,065 bp deletion target, and two K562 long-read RNA replicates at MYL6.](validation/atlas/overview.png)

| Overview | What to look for | Full plate |
| --- | --- | --- |
| A–B · HG002 | Compare the 1,917 bp gap on Oxford Nanopore and PacBio HiFi reads. HP colours follow each file's own tags. | [Four targets on two platforms](validation/atlas/giab.pdf) |
| C–D · 1000 Genomes | Ten HG00513 alignments contain the exact 6,065 bp CIGAR deletion. None in NA12878 does. Both panels show every eligible primary alignment. | [Ten samples at this locus](validation/atlas/SvimAsm00161479.pdf) |
| E–F · ENCODE | Thin bridges across MYL6 mark reference skips (`N`). The 90 rows in each panel were selected from 1,323 and 2,003 eligible alignments. | [Six genes in two RNA replicates](validation/atlas/encode.pdf) |

[Overview PDF](validation/atlas/overview.pdf) · [Primary vs split reads](validation/atlas/split.pdf) · [Data sources and citations](validation/atlas/README.md#sources-and-reuse) · [How the figures were checked](docs/validation.md#public-long-read-atlas)

## How well does the drawing preserve rare events?

In the [100-window public HG002 study](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002/expanded), 167 locus–platform pairs had at least one exact CIGAR match. All 167 retained a match at the default display caps. At 12 rows per group, three lost their last match. The [four-window study](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002) shows the original layouts at two densities. Both studies remain separate from application kits.

## Project

[Scope and limitations](docs/scope.md) · [Contributing](CONTRIBUTING.md) · [Data handling](SECURITY.md) · [Citation](CITATION.cff) · [License](#license)

ReadPlate is written by Victor Marin ([ORCID 0009-0000-7439-192X](https://orcid.org/0009-0000-7439-192X)).

### Cite

For a paper, cite [the release](CITATION.cff) used to render the figure. Keep the settings, input versions and original export together. The [manuscript guide](docs/manuscript.md) includes a worked caption and methods paragraph.

If you used `--phase whatshap` or the WhatsHap option in either interface, cite WhatsHap too and give the version recorded in the report.

> Martin M, Patterson M, Garg S, Fischer SO, Pisanti N, Klau GW, Schoenhuth A, Marschall T. WhatsHap: fast and accurate read-based phasing. bioRxiv 085050 (2016). [doi:10.1101/085050](https://doi.org/10.1101/085050)

### License

ReadPlate is free software under the [GNU General Public License, version 3 or later](LICENSE) (`GPL-3.0-or-later`). You may use, study, change and share it. If you distribute a copy or a modified version, keep the license and provide the source code.

**Your figures are yours.** The license covers the program. It does not extend to the figures, tables, reports and methods text you make with it from your own data. You can publish them under any terms your data allow.

These parts have their own terms.

| Part | Terms |
| --- | --- |
| [Interface fonts](studio/fonts/README.md) | SIL Open Font License 1.1, also for the copies embedded in the demo |
| [Public long-read atlas](validation/atlas/README.md#sources-and-reuse) | Follow the source-specific terms and credits. The HG002 Oxford Nanopore material is CC BY-NC 4.0. |
| [HG002 figures and tables](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002) | The [terms of each data source](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002#sources-and-reuse). Oxford Nanopore data are CC BY-NC 4.0, which excludes commercial use. |
| PyQt5, used by Desktop | GPL v3. It is installed separately. |
| WhatsHap, used for optional phasing | MIT. It is installed separately and runs as a separate program. |

Other packages keep the licenses given in their own archives. An [offline kit](docs/installation.md#build-an-offline-kit) lists them with their notices.
