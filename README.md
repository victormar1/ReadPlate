# <img src="studio/brand.svg" width="42" alt=""> ReadPlate

[![Synthetic checks on main](https://github.com/victormar1/ReadPlate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/victormar1/ReadPlate/actions/workflows/ci.yml) [![Release v0.6.0](docs/badges/version.svg)](https://github.com/victormar1/ReadPlate/tree/v0.6.0) [![CLI for Windows and Linux](docs/badges/cli.svg)](docs/cli.md) [![HG002, 600 SVGs checked](docs/badges/hg002.svg)](docs/validation.md#public-hg002-validation)

**Turn a genomic interval into a figure you can check.** ReadPlate draws BAM and CRAM alignments to scale, groups them by haplotype when tags are available and measures depth before selecting rows. Export a vector PDF, editable SVG and high-resolution PNG with the counts, settings and methods.

[**Try the demo**](https://readplate.pubmatcher.fr/) · [**Download v0.6.0 source**](https://github.com/victormar1/ReadPlate/archive/refs/tags/v0.6.0.zip) · [Install](docs/installation.md) · [First figure](docs/first-figure.md) · [Guide en français](docs/prise-en-main.md) · [All guides](docs/README.md)

The demo uses five synthetic examples. It has no upload control. For your own files, choose a [local workflow](#start-here). ReadPlate describes alignments. It does not call variants or genotypes.

[![Synthetic 64 bp deletion. Blue HP1 segments have different endpoints inside the marked interval. Orange HP2 rows span it. Open the PDF to inspect the gaps.](examples/del64/figure.png)](examples/del64/figure.pdf)

**Why do some blue lines continue into the gap?** In this synthetic example, 78 of 120 overlapping HP1 alignments have the exact 64 bp deletion and 42 have different boundaries. None of the 120 HP2 alignments has the exact deletion. Only 45 rows per group are drawn. The blue rows show 32 exact matches and miss all four 57 bp deletions.

**See the difference yourself.** In the [demo](https://readplate.pubmatcher.fr/), open **Evidence**, type `57D` in the CIGAR field and press **Enter**. Switch from **Omitted** to **Shown**. The count falls from four to zero. The depth trace still uses all 240 eligible alignments.

[Find the four omitted rows](docs/first-figure.md#find-the-omitted-57d) · [Open the SVG](examples/del64/figure.svg) · [Inspect the counts](examples/del64/report.json) · [Browse 100 public panels](#public-long-reads)

## Start here

The [source ZIP](docs/installation.md#get-the-source) contains code and examples. The installed engine runs on Linux x86-64 or Windows x64 with WSL. After setup you can run it offline. Keep research files and exports in a private, unsynced workspace outside the checkout.

| I want to… | Start with |
| --- | --- |
| Explore the example right now | [Online demo](https://readplate.pubmatcher.fr/) or open `docs/demo.html` from the extracted source. [Demo walkthrough](docs/web-studio.md) |
| Open an indexed BAM or CRAM without installing the engine | [ReadPlate Web](docs/browser.md). [Build the standalone HTML](docs/browser.md#get-the-file) or use a trusted build, then open it locally. Supply the index and, for CRAM, the original FASTA and FAI. |
| Prepare a figure for a journal on Windows | [Install](docs/installation.md#windows-from-source), then open **ReadPlate Studio.cmd**. [Local Studio](docs/local-studio.md) runs the installed engine in WSL and shows the figure in a browser. |
| Use the Windows desktop application | Open **ReadPlate.cmd** after installation. [Desktop guide](Guide.txt) · [Aide en français](studio/guide.fr.txt) |
| Automate, reproduce or verify figures | [Command line](docs/cli.md) on Windows, Linux or WSL. Start with the [two commands below](#render-and-verify-one-panel). [Assistant instructions and privacy](docs/ai-assistants.md) |

## Prepare a plate for a paper

**New in v0.6.0** · Open **ReadPlate Studio.cmd** on Windows and choose **Studio → A–F example**. The six panels use synthetic alignments.

1. Choose **Style all panels**. Set type size, colours and row fill once. The engine refreshes the preview and checks that the counts still agree. **Save style** keeps only print settings, ready for another paper.
2. In **Arrange panels → Free layout**, drag frames, resize them or enter exact dimensions in millimetres. Add a linked detail to enlarge an interval with the same reads in the same order.
3. Review **Print check** and the English **Manuscript caption**. Return to the plate and **Save revision** to keep the layout and accepted export settings for open tracks A and B. Use **Export plate** for artwork.

[Reproduce panels A–F and fix a print warning](docs/first-plate.md) · [Walk through the editor](docs/local-studio.md#design-a-plate) · [Compose a free layout from JSON](docs/cli.md#place-panels-in-millimetres) · [Reuse a print style](docs/cli.md#reuse-a-print-style) · [Read the print checks](docs/validation.md#check-the-printed-page)

Local Studio and Desktop offer English and French controls. Methods and reports are in English. Review [data handling](SECURITY.md) before sharing any files.

## Render and verify one panel

After [installation](docs/installation.md), run one pair from the ReadPlate folder. Use a fresh output directory for each render.

**Windows PowerShell**

~~~powershell
.\ReadPlate.cmd --demo del64 --out results/first-figure --brief --json
.\ReadPlate.cmd --verify results/first-figure --json
~~~

**Linux or WSL**

~~~bash
.venv/bin/python -m readplate --demo del64 --out results/first-figure --brief --json
.venv/bin/python -m readplate --verify results/first-figure --json
~~~

Open `results/first-figure/figure.pdf`. Expect `ok: true` and `report.status` equal to `matched` on verification, with **90 of 240 rows, 201 aligned blocks and 360 depth positions**. This confirms that the saved files agree with the report. The [sampling table](examples/del64/sampling.tsv) still flags the omitted `57D`. Use **Show all reads** or [render all 240 rows](docs/cli.md#show-every-eligible-row) to examine it.

Keep the [nine original files](docs/cli.md#files-to-keep) together. Use [the manuscript guide](docs/manuscript.md) for a worked caption and methods paragraph.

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

Try the same workflow on the included synthetic BAM. On Linux or WSL, replace `.\ReadPlate.cmd` with `.venv/bin/python -m readplate`.

~~~powershell
.\ReadPlate.cmd --inspect --bam examples/data/demo.bam --json
.\ReadPlate.cmd --inspect --bam examples/data/demo.bam --region syn1:1001-1360 --json
.\ReadPlate.cmd --bam examples/data/demo.bam --region syn1:1001-1360 --deletion 1157-1220 --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/from-bam --brief --json
.\ReadPlate.cmd --verify results/from-bam --json
~~~

1. **Check the reference.** Use a coordinate-sorted, single-sample alignment file. Match contig names and assembly. For [CRAM](docs/cli.md#read-a-cram-directly), use `--cram "data/reads.cram" --fasta "data/reference.fa"` with the original FASTA and matching CRAI.
2. **Inspect the interval.** Regions and targets are 1-based inclusive, up to 100,000 bp per window. BED is zero-based, half-open. The [survey](docs/cli.md#look-before-drawing) groups nearby boundaries. Use a suggested event's `options` to mark it, or draw just the region.
3. **Read the counts.** The default selection retains primary alignments with MAPQ ≥20 and draws up to 45 rows per tagged haplotype. Ranking is deterministic and independent of the allele. Use the target overlaps in `summary.target` as denominators. A gap represents D, a thin bridge N and dotted extensions projected clips. [Methods and limitations](docs/methods.md)
4. **Check phase.** Without usable HP tags, reads are grey. A VCF alone annotates sites. [Explicit WhatsHap assignment](docs/cli.md#distinguish-annotation-from-assignment) requires a suitable phased VCF and matching reference. Compare HP labels within each phase block. ReadPlate does not call genotypes or establish parental origin.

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

[Get help](SUPPORT.md) · [Scope and limitations](docs/scope.md) · [What changed](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [Citation](CITATION.cff) · [License](#license)

ReadPlate is written by Victor Marin ([ORCID 0009-0000-7439-192X](https://orcid.org/0009-0000-7439-192X)).

### Cite

**Marin V (2026). ReadPlate: Haplotype-aware alignment figures for scientific manuscripts. Version 0.6.0.** [Source at v0.6.0](https://github.com/victormar1/ReadPlate/tree/v0.6.0) · [Citation metadata](CITATION.cff)

Cite the version used to render the figure. For a development checkout, include the commit ID. Keep the settings, input versions and original export together. The [manuscript guide](docs/manuscript.md) includes a worked caption and methods paragraph.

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
| [Standalone Web codecs and decoder](docs/cram-notices.md) | The build includes third-party notices. Keep them with redistributed copies. |
| PyQt5, used by Desktop | GPL v3. It is installed separately. |
| WhatsHap, used for optional phasing | MIT. It is installed separately and runs as a separate program. |

Other packages keep the licenses given in their own archives. An [offline kit](docs/installation.md#build-an-offline-kit) lists them with their notices.
