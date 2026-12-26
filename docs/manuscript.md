# From a verified figure to a manuscript

Use the original engine exports from [Local Studio](local-studio.md), [Desktop or the CLI](first-figure.md). The standalone browser demo illustrates the workflow with synthetic data. Keep the original export directory before editing the artwork.

## A caption you can check

The example uses [synthetic alignments](../examples/del64/figure.pdf) and the [matching report](../examples/del64/report.json). Replace the numbers, reference and sample description when preparing a different figure.

> **Synthetic deletion at syn1:1157–1220.** Blue and orange rows show primary alignments tagged HP1 and HP2, respectively. Gaps follow the observed CIGAR deletions. The guides mark the 64 bp target. Of 120 eligible HP1 alignments overlapping the target, 78 had a deletion matching both boundaries. The other 42 HP1 alignments had deletions with different boundaries. All 120 HP2 alignments spanned the interval without a deletion. The drawing shows 45 rows per group. Depth above the rows uses all 240 eligible alignments.

Use `analysis.target.by_hp` for the counts in the caption. The [compact CLI answer](cli.md#read-the-json-answer) also gives `summary.target.HP1.matching` and `summary.target.HP1.overlapping`. With nonzero tolerance or split reads, separate exact, near and joined support in the full report before describing an exact match. Report `shown_by_hp` separately when discussing the drawing. In this example, 32 of 45 displayed HP1 alignments match the target. [Four omitted alignments](first-figure.md#find-the-omitted-57d) carry a shorter deletion. An alignment count is not a count of independent molecules.

## Methods for this example

> ReadPlate 0.6.0 rendered syn1:1001–1360 (1-based, inclusive) from a synthetic coordinate-sorted BAM. We retained primary mapped alignments with a CIGAR and MAPQ ≥20, including otherwise eligible duplicates, QC-fail records and records with MAPQ 255. We grouped alignments by existing HP tags. We counted aligned M, = and X bases before sampling, without overlap correction. Rows were selected by deterministic ranking within each HP group (seed 0, cap 45). Exact support required one deletion matching both target boundaries, without an additional flank requirement. We inspected sampling alerts and checked exported SVG geometry against the selected rows and full depth.

Start from the run's actual [methods file](../examples/del64/methods.txt). Add the assembly, aligner and version, data provenance and any filtering performed upstream. Record whether WhatsHap was run, which markers were eligible and how phase blocks were handled. A VCF used only for annotations does not phase reads. Follow the [classification rules](methods.md#deletion-support) for compound events and partial spans.

## Fit the submission size

In [Local Studio](local-studio.md#customize-a-figure-before-export), choose the panel in **Export** and set its physical size before saving. For example, [render a 135 × 52 mm panel at 600 dpi](cli.md#fit-a-journal-column) and compare its three TSVs to the original. The default synthetic panel and this wider version both show 90 rows from 240 eligible alignments. Keep the new `settings.json` with its own artwork.

For a multi-panel figure, set the **total** width in the [plate recipe](cli.md#compose-a-vector-plate). Compose again and check the smallest text and gaps at the final page size. Styling one panel in Export leaves the composed plate unchanged.

## Check a plate caption

Open `legend.txt` or expand **Manuscript caption** in Local Studio. For each marked panel, compare the pre-sampling totals with `analysis.target` in `panels.json`. The draft identifies matching and alternative events and unclassified overlaps. It distinguishes exact, tolerated and joined matches. With independent phase sets, use the pooled denominator and review the block counts before writing about a specific haplotype.

A linked detail repeats its parent counts. Do not count the parent and detail as independent observations. Add assembly, data provenance and a nonidentifying sample description as appropriate. Recheck the [printed page](validation.md#check-the-printed-page) after external artwork edits.

## Before submission

- [ ] **Confirm the denominator.** Distinguish all eligible alignments in the window from those overlapping the target. Use an undefined fraction for an empty group. For independent phase sets, report each block separately. HP1 can switch between blocks.
- [ ] **Check omissions.** Inspect the eligible rows. A report lists at most 25 alerts. A single panel also includes all detected alerts in `sampling.tsv`. If a rare pattern matters, search by CIGAR operation, position and length. Document the preselected seed, the display cap and any relevant [sampling alerts](validation.md#read-the-sampling-alerts).
- [ ] **Check paired views.** Give the source, grouping method, depth scale and denominators for each panel. Matching row positions across independent BAMs do not establish molecule identity.
- [ ] **Inspect the final size.** In the PDF and SVG, check narrow gaps, read ends, N bridges, labels, projected clips, scale and panel order. In the PNG, check the intended print dimensions. State whether depth axes are shared. Monitor blank rows in a linked detail.
- [ ] **Verify and preserve the original.** Run [`--verify`](validation.md#verify-a-saved-export) on the complete directory. It compares files with the saved report. Check `report.unverified_formats` and confirm `preflight.fidelity.status` in the saved panel report separately. Keep manual edits in a separate copy and record the changes.
- [ ] **Check what leaves the workstation.** Inspect visible text, coordinates, metadata and filenames. Follow the [data boundaries](../SECURITY.md). Keep the underlying analysis and original inputs private.

## What to retain

| Purpose | Keep together |
| --- | --- |
| Check a single panel | Original PDF, SVG, PNG, `report.json`, `settings.json`, `methods.txt`, `depth.tsv`, `mismatches.tsv` and `sampling.tsv` |
| Check a plate | Requested artwork, `plate.json`, `panels.json`, `legend.txt` and `methods.txt`. Save panel exports separately for per-base tables. |
| Recreate a figure | Original inputs and indexes, their identities, assembly, full command or saved recipe, software version, precise commit and environment locks. A private Studio revision includes `project.json`, `sources.local.json` and `checksums.json`. |

Use the [citation metadata](../CITATION.cff) for the software version and include the sampling, filtering and phasing choices in the manuscript. [Verification limits](validation.md#what-export-checks-cover) · [Documentation](README.md)
