# Additional BAM and CRAM tracks

This separate figure summarizes three observations from a coordinate-sorted BAM or CRAM. It draws supported reference skips, reciprocal primary and supplementary segment pairs, and explicit base modification entries. Empty tracks are omitted. If all three are empty, the figure records that no observations could be displayed.

[Standard panel methods](methods.md) · [Command-line guide](cli.md) · [Synthetic regression tests](../tests/test_special.py)

## Run the synthetic example

In the desktop app, choose **Analyze → Try the three-track demo**. To keep the output, run the following command from the project directory and choose a new destination.

~~~powershell
.\ReadPlate.cmd --demo-tracks --out results/synthetic-tracks --json
~~~

The fixture is generated locally in temporary storage. Expect 17 eligible primary alignments, four distinct supported skip intervals, one reciprocal segment pair and six modification groups. The fixture deliberately includes malformed tags and unmatched segments to exercise warnings.

Use `--special --bam PATH --region CONTIG:START-END` for BAM or `--special --cram PATH --fasta REFERENCE --region CONTIG:START-END` for CRAM. Optional controls are `--mapq` (20), `--min-ml` (128), `--dpi` (600) and `--out`. The result includes vector `figure.pdf` and `figure.svg`, raster `figure.png`, all aggregates in `report.json` and an English `methods.txt`.

For a CRAM, keep the matching CRAI beside the alignment file and supply the original local FASTA. See [CRAM reference checks](cli.md#read-a-cram-directly).

**Keep all five files.** This view has its own aggregate report. The regular panel's sampling tables, SVG geometry audit and `--verify` workflow do not apply. Preserve the command and input versions and check all three formats at their intended size.

## Which records enter this figure?

The region is 1-based inclusive and can cover up to 100,000 bases. The installed engine can build a missing alignment index in temporary storage. The analysis uses all mapped, non-secondary records with a CIGAR that pass the MAPQ threshold. Flagged duplicates, QC failures and MAPQ 255 (unavailable) remain eligible. Only the segment-pair track uses supplementary records.

Supply a single-sample alignment file. Multiple known sample names in the eligible records trigger an error. Missing read groups can conceal a mixture. The report omits read and sample identifiers. Contig names, coordinates and aggregate counts can still be sensitive.

## Read the tracks

### Reference skips · CIGAR N

An arc spans the skipped reference interval. ReadPlate requires a primary `N` operation immediately flanked by `M`, `=` or `X` on both sides. The number after × is the operation count. The arc height separates labels and has no quantitative meaning.

Only fully contained intervals appear in the drawing. `junctions` also records qualifying skips crossing a window edge, with forward and reverse alignment counts. `qc.unanchored_skips` counts excluded skips. The [standard panel](methods.md) records overlapping skips without this extra flank test. A deletion (`D`) never contributes to a skip count. A skip alone cannot establish a splice junction or transcript orientation.

### Reciprocal segments · SA

**Blue marks a primary span and orange a supplementary span.** The signs give alignment orientations. These colors encode record type here and carry no haplotype information. Each line spans the record's full reference extent, including any skips or deletions within it.

Both records must overlap the requested window and share query name, read group and mate bits. ReadPlate requires a unique primary and reciprocal SA descriptions matching the contig, start, strand and exact CIGAR. An isolated SA tag, a partner on another contig, an absent record or an ambiguous match cannot create a pair. One primary can contribute multiple pairs. The `supplementary` table groups pairs by coordinates and orientations. A pair alone cannot establish a structural rearrangement.

### Explicit base modifications · MM/ML

ReadPlate projects explicit `pysam.modified_bases` entries from primary records through the CIGAR. It excludes inserted and soft-clipped bases with no mapped position. The label gives reference position, canonical base, strand returned by pysam in alignment orientation and modification code.

The three counts are `at_or_above`, `below` and `unknown`. The threshold is inclusive and applies to the integer ML byte (0–255). For example, ML 128 counts in the first category at the default cutoff. An explicit entry without ML belongs in the third category.

ReadPlate assigns no state to unlisted sites, including sites omitted under `.` or `?` conventions. Absent or malformed tags provide no negative evidence. See `qc.missing_mm`, `qc.invalid_mm` and `qc.unmapped_calls` when interpreting sparse results. These descriptive counts cannot establish a methylation rate.

## Display limits

The analysis uses every eligible record without row sampling. To keep the figure readable, groups are ranked by observation count. For modifications, the ranking includes all three ML categories.

| Report table | Maximum groups drawn |
|---|---:|
| `junctions` | 6 fully contained skip intervals |
| `supplementary` | 5 reciprocal segment groups |
| `modifications` | 7 position, base, strand and code groups |

Compare `plotted` with the full table lengths in `report.json` and read `qc` and `warnings` before interpreting an absent mark.
