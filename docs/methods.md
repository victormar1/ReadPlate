# How to read a ReadPlate figure

ReadPlate displays observed alignment operations. Use the **full counts** in `report.json` to describe the input alignments. Use the **displayed counts** to explain what fits on the page. A figure alone cannot establish genotype, parental origin or the biological cause of a gap.

[Command line](cli.md) · [Sampling alerts](validation.md#read-the-sampling-alerts) · [Additional tracks](special.md) · [Synthetic methods record](../examples/del64/methods.txt)

## A worked example

In the [synthetic 64 bp panel](../examples/del64/figure.pdf), the dashed guides enclose bases 1157 through 1220 on `syn1`. The selected window contains 120 eligible alignments in each of HP1 and HP2. All overlap the target. For HP1, the [report](../examples/del64/report.json) records the following counts with seed 0, no minimum anchor and zero tolerance.

| Question | Report field | Count |
|---|---|---:|
| How many HP1 alignments have a deletion with exactly these endpoints? | `analysis.target.by_hp.1.exact` | 78 of 120 |
| How many have another overlapping deletion? | `analysis.target.by_hp.1.other` | 42 of 120 |
| How many exact deletions appear in the sampled rows? | `analysis.target.shown_by_hp.1.exact` | 32 of 45 |
| How many other deletions appear? | `analysis.target.shown_by_hp.1.other` | 13 of 45 |

The short blue lines extending into the marked interval are aligned bases. Each gap starts and ends where that alignment's CIGAR places it. ReadPlate leaves the boundaries as observed even when they differ from the guides. The [depth table](../examples/del64/depth.tsv) includes the rows left out of the picture. Changing the seed can alter which rows are visible while preserving this table.

### Which number belongs in a caption?

| Stage | Field | Meaning in this example |
| --- | --- | --- |
| Regional survey | `report.deletions[0].alignments` | 120 alignments in a cluster of overlapping deletions. The representative boundaries occur on 78 (`same_boundaries`). |
| Rendered target | `summary.target.HP1.matching` divided by `summary.target.HP1.overlapping` | 78 of 120 HP1 alignments match the target with the default exact-boundary rule. |
| Drawing | `analysis.target.shown_by_hp["1"].exact` | 32 of 45 displayed HP1 rows have the exact deletion. |
| Sampling audit | `analysis.sampling.flags` and `sampling.tsv` | All four HP1 rows with `57D` at 1157–1213 are absent from this selection. |

Use the rendered target for the caption. The [survey](cli.md#look-before-drawing) proposes boundaries and can use split segments. In the compact answer, `matching` can also include near or joined matches when those modes apply. Use the full target breakdown for an exact-only claim. Where phase blocks are independent, report counts within each block.

## Coordinates and inputs

| Input or result | Convention |
|---|---|
| Region, zoom, deletion target, probes, depth and mismatch tables | 1-based positions, both endpoints included. A region can contain 1–100,000 bases. |
| BED3 or BED4 | Tab-separated, 0-based start, exclusive end. The optional fourth field labels the feature. Use one transcript to avoid overlapping features on the single track. |
| VCF diamonds | Distinct `POS` anchors in the window with ALT and PASS or unfiltered status, irrespective of genotype. A diamond shows the anchor only. |
| `after`, `--clip-after` | Boundary after that many reference bases. Zero means before the first base. |
| Internal drawing intervals | 0-based, half-open. Public target, junction and breakpoint tables give 1-based inclusive bases. |

Supply a coordinate-sorted, single-sample BAM or CRAM. Match the assembly and exact contig names across inputs. ReadPlate checks the requested contig and length against the FASTA when supplied. Matching lengths alone cannot verify assembly identity. There is no coordinate conversion between assemblies.

For BAM, ReadPlate tries existing, up-to-date CSI or BAI indexes, then builds a temporary CSI if necessary. An index older than its BAM counts as out of date. Each temporary index adds a warning to the report, since a large BAM can take time to index at every run. For a plain or BGZF FASTA, missing or stale indexes are built in temporary storage. A VCF may be plain text, gzip or indexed BGZF. An unindexed VCF can require a sequential scan. Temporary indexes belong to the local session. The source files stay in place.

The installed engine decodes CRAM with pysam and HTSlib. It accepts a CRAI beside the CRAM (`reads.cram.crai` or `reads.crai`). A missing, older or structurally unreadable index triggers a temporary CRAI build. Confirm that the index belongs to the exact file. A plausible index from a different file can pass structural checks. Rebuilding an index on a large file can take time.

Use the original plain or BGZF FASTA, including any decoys. For a regional query the FASTA must cover all CRAM contig names at matching lengths. ReadPlate checks the entire selected contig against the header M5 when present, caches the sequence digest for the current indexed FASTA in the session and rejects mismatches. Missing M5 produces a warning. A FASTA is required even with an embedded reference or when hiding mismatches. Only the header can be inspected without it.

The analysis uses decoded records. CRAM may reconstruct CIGAR matches without the original distinction between M, = and X. Discarded read names, qualities or tags cannot be recovered. Check selection and split-read linkage when comparing encodings. WhatsHap works on a temporary regional BAM extracted from the original alignment file.

## From BAM records to depth and rows

1. **Filter records.** The standard panel uses mapped primary alignments overlapping the window, with a CIGAR and MAPQ ≥ 20 by default. Overlapping mates count separately. [Split reads](#split-reads) need a separate option. Duplicates, QC failures and MAPQ 255 (unavailable) are retained unless explicitly excluded. `excluded` records the first applicable reason per excluded record. `analysis.qc` describes retained records. More than one known sample among eligible records triggers an error. Missing or incomplete read groups can hide a mixture.
2. **Count depth.** At each reference base, count `M`, `=` and `X` across all eligible alignments before sampling. The depth calculation ignores base quality. Reference skips, deletions, clips and insertions contribute zero. A record spanning a window via a skip or deletion can count as available with no aligned base there.
3. **Choose display rows.** Rank independently within HP1, HP2 and unassigned by ascending SHA-256 digest of the UTF-8 string made from decimal seed, RG (empty if absent), query name and decimal `FLAG & 192`, separated by NUL bytes. File order breaks ties and supplies an ordinal for a missing query name. Allele, CIGAR, bases, span and position do not enter the ranking. The default cap is 45 per HP. The automatic unassigned cap is 10 if at least 20 eligible alignments have HP1 or HP2, otherwise twice `per_hp`. These caps make row proportions unsuitable for estimating allele fractions.
4. **Draw the selection.** The renderer groups the selected rows by phase set and retains the HP ordering within each set. Selection is capped by HP across the window, so a small phase set can be absent from the sample. A linked zoom clips the same rows to a smaller interval. Some rows may be empty in the zoom. Analysis counts and TSV files still refer to the parent window.

**Print settings.** Changing dimensions, resolution, row fill, text or palette in [Local Studio's export editor](local-studio.md#customize-a-figure-before-export) preserves the selection. The engine checks the analysis and the three TSVs before accepting a preview. Zooming the browser viewport only changes magnification. A linked detail retains the parent sample, whereas an independent region starts a fresh selection.

**All eligible rows.** `--all-reads` preserves eligibility, depth and ordering and draws every eligible row. The renderer stops above 500 rows in either HP group or 1,000 unassigned rows. A full view can still contain hidden marks, overlapping features and empty rows in linked details. Check the settings and final size.

**Independent phase sets.** When a window contains several PS blocks, or assigned HP rows both with and without a PS, ReadPlate checks sampling separately within each block and HP label. This can reveal losses that cancel in the pooled totals. Read `analysis.target.by_ps` beside `shown_by_ps` and check for the optional `ps` field on a sampling flag. Generic signatures are capped at 4,096 for the pooled screen and independently at 4,096 across all blocks. Explicit target counts are checked separately, and `analysis.target.split_matches_by_ps` gives the joined segments that match in each block.

For these windows ReadPlate plots only total depth and exports it in `depth.tsv`, even when stacked depth was requested. All rows still contribute. Check `preflight.depth_by_hp` for the effective display mode.

### Reading individual marks

| Mark | Meaning |
|---|---|
| Filled block | `M`, `=` or `X` at reference scale. Default height is 80% of a row. A partial alignment ends at its observed boundary. |
| White gap | An internal `D` leaves a gap. White space may also lie outside an alignment. Check target counts and endpoints to distinguish them. |
| Thin grey bridge | `N`, a reference skip, excluded from deletion support. |
| Dashed link | Two joined records of one [split read](#split-reads). It adds no depth and is neither `D` nor `N`. |
| Lighter block | A segment aligned on the other strand, between the two breakpoints of an inversion. |
| Dark end | The read continues in another segment, elsewhere in the window, in the linked window or beyond. |
| Divided row | Segments of one read that cover the same reference bases, as in a tandem duplication. They share the height of one row. |
| Dotted extension | Terminal `S` of at least 30 bp by default. The projection shows unaligned length. It assigns no reference bases and cannot measure deletion size. Hard clips are omitted. |
| Insertion tick | `I` of at least 5 bp by default. The tick marks a boundary. See `analysis.insertions` for lengths. |
| Dashed guide | User-specified event or boundary. Changing a guide does not reshape a read. |
| Base mark | Non-reference base at a site passing the thresholds below. The mark may be enlarged for visibility. |

The clip histogram includes observed boundaries at the edges of the parent window. The sampling screen only includes projections with positive width in that window. A direct query requires an overlapping alignment. A zoom inherits the parent's selection and can therefore show an incoming clip whose aligned bases end just outside the zoom.

Event histograms in `analysis` retain up to 1,024 distinct keys per type. Check `omitted_events` for overflow before using them. Histograms count operations. A single alignment can contribute multiple operations.

## Deletion support

Set `--deletion 1157-1220` to classify alignments by their relationship to that interval. In `analysis.target` the denominator `eligible` includes **every eligible alignment whose reference span overlaps the target**, including partial and skipped spans. `outside` counts window records that miss the target. The target denominator can therefore differ from `available`. A zero denominator means there were no observations in that group.

The [classifier](../readplate/observations.py) uses full operation endpoints even when the displayed window clips them. It assigns each overlapping alignment one class, applying these rules in order.

**Small indels.** Real reads have deletions and insertions of a few bases in almost any long interval. For a target of at least 40 bases, those shorter than 20 bases are set aside before the rules below. They count again when they add up to half of the target or more, because an aligner can cut one deletion in pieces. A shorter target keeps every indel. ReadPlate Web applies the same rule.

| Class | Decision |
|---|---|
| `complex` | More than one deletion or split junction overlapping the target, or a skip together with either. |
| `skip` | A skip overlaps the target with no overlapping deletion or split junction. |
| `partial` | The span misses part of the target after the checks above. |
| `complex` | A full span with no overlapping deletion or split junction has an insertion strictly inside the target. |
| `unanchored` | The alignment lacks the required contiguous aligned sequence on either flank. |
| `complex` | An insertion touches either observed deletion or split boundary or lies within the target including either boundary, even for a one-base target. A failed positive anchor check above retains precedence. |
| `split` | One split junction overlaps the target. Used only with `--split-reads`. |
| `continuous` | The alignment spans the target without an overlapping deletion and passes the preceding checks. |
| `exact` | One deletion matches both target boundaries. |
| `near` | One deletion differs at one or both boundaries and the larger absolute discrepancy is at most `--tolerance` bp. |
| `other` | The remaining single overlapping deletion exceeds tolerance. |

`--anchor` requires that many contiguous `M`, `=` or `X` bases on each side of the observed deletion, or of the target for a continuous span. An insertion or padding operation immediately next to the boundary interrupts a positive anchor. Flanks can extend outside the displayed window. Both anchor and tolerance default to zero. Increasing tolerance can move records from `other` to `near`. It never increases `exact`. Breakpoint histograms can include operations from complex or unanchored alignments.

## Split reads

Aligners often report a large deletion as two records of the same read, one primary and one supplementary. Neither record contains a `D`. With the default primary-only filter, the read then covers one side of the event, the depth of that haplotype drops next to the breakpoints and the target counts show no deletion. ReadPlate warns when at least three of the omitted supplementary records, and at least 2% of the eligible alignments, are clipped within 10 bases of the same position in the window. Scattered records, common in long reads, raise no warning. `excluded.supplementary` always gives their total number.

`--split-reads` adds these records to the analysis. An inversion, a tandem duplication, a translocation or a [linked window](#linked-windows) turns it on, since none of them fits in one alignment.

- **Filters.** Each record must pass the MAPQ and flag filters by itself. Secondary records stay excluded.
- **One read, one row, one count.** All the records of a read that overlap the drawn windows share one row, whatever their strands and positions. They are recognized by query name, read group and mate bits. When several primary records share these, or when the records disagree on the length of the read, each record keeps its own row.
- **Junctions.** ReadPlate orders the records along the sequenced molecule. The two ends that meet between consecutive records define a junction. Its kind follows from their strands and positions alone. See [structural events](#structural-events).
- **Window.** A record outside the drawn windows is not read. Choose windows that contain both breakpoints.
- **Haplotype.** A supplementary record takes HP and PS from its primary record. If the primary lies outside the window or fails a filter, the tags of the supplementary record itself are used. With WhatsHap, such a record stays unassigned.
- **Depth.** The bases of every record count once each. A duplicated base counts twice for a read that aligns there twice. The interval between two records adds nothing.

A deletion junction that overlaps the target is classed as `split`, never `exact`. `analysis.target.split_matches` counts the junctions that match both target boundaries within `--tolerance`. When both records align the same read bases, typically because of microhomology, the reference gap is shorter than the deletion by that number of bases. ReadPlate then accepts any placement of the shared bases. `analysis.split_junctions` lists the observed junctions. Its `unaligned` field gives the read bases between the two records, negative when they are shared and positive when extra bases separate them. Extra bases do not affect the match, so check this field before describing a simple deletion.

The [SA track](special.md) shows reciprocal segment pairs of any orientation.

## Structural events

Mark one event per panel. Every read counts once.

| Event | Option | What the read shows |
|---|---|---|
| Deletion | `--deletion 1157-1220` | A `D` operation, or two segments that skip the interval. Inside one window, the [deletion classes](#deletion-support) apply. |
| Inversion | `--inversion 5001-9000` | Two segments on opposite strands that meet at one boundary of the interval. Either breakpoint is enough. |
| Tandem duplication | `--duplication 5001-9000` | Two segments on the same strand, where the read leaves the end of the interval and enters its start again. |
| Insertion | `--insertion 5000:320` | An `I` operation, or two segments that meet with unaligned bases between them. The position is the last reference base before the inserted sequence. |
| Translocation | `--translocation 5000,7000` | Two segments on two contigs. Requires a [linked window](#linked-windows). The positions are the last base before each breakpoint, in the main window and in the linked one. |

These names describe how the segments of a read are arranged on the reference. They do not establish the rearrangement of the genome. Template switching during library preparation can imitate an inversion, and a repeat can imitate a duplication.

Outside a deletion in one window, a read is informative when it reaches a boundary. The denominator `eligible` counts the reads with an alignment that covers or touches one of the two boundaries, and the reads that show the event. The [classifier](../readplate/events.py) assigns the first class that applies.

| Class | Decision |
|---|---|
| `unanchored` | The read shows the event, with fewer than `--anchor` contiguous aligned bases on either side of the junction. |
| `exact`, `near` | The read shows the event at the marked boundaries, or within `--tolerance`. Shared bases can be placed on either side. For an insertion, position and length must both agree. |
| `other` | The read shows the same kind of event elsewhere. An inversion, a duplication or a deletion must overlap the marked interval. An insertion must lie within 50 bases and have at least half of the marked length. |
| `complex` | Another kind of junction lies within 20 bases of a boundary. For a duplication, an insertion of at least half its length inside or next to the interval also counts, since aligners can report the extra copy that way. |
| `continuous` | One alignment crosses a boundary with at least 20 bases on each side and no gap of 20 bases or more there. For a duplication, one alignment must cross **both** boundaries, because the reads of a duplicated copy also cross one of them. |
| `partial` | None of the above. The read stops at the boundary, or a duplication cannot be excluded. |

The classes keep the names of the deletion classes. `skip` and `split` stay at zero. `analysis.rearrangements` lists the observed junctions with their contigs, positions, facing sides, reference length and `unaligned` read bases. An inversion breakpoint keeps its two sides, `LL` or `RR`, so its two ends are listed separately. When a read folds back, its two halves align to the same place on opposite strands and leave less than 20 bases between them. That is not counted as an inversion. `--inspect` reports it as a warning.

A read counts even if only one of its records passes the filters. It then shows no junction. If the other record has a low MAPQ, the read becomes `partial` or `continuous`, not `exact`. Compare `excluded.low_mapq` before describing a low count.

## Linked windows

`--partner contig:start-end` draws a second window beside the first one, in the same panel. Use it for a translocation, or for an event whose two breakpoints lie more than 100,000 bases apart. The two windows cannot overlap. Each one can hold up to 100,000 bases.

- A row is the same read in both windows. A read seen in one window only leaves the other half of its row empty.
- `available` and the target counts include every read with an eligible alignment in either window.
- The horizontal scales are proportional to the two lengths, and the depth scale is shared.
- Local observations stay separate. The report gives depth, clips, insertions and alternate bases of the second window under `partner`. `depth.tsv` and `mismatches.tsv` hold both windows, the main one first. Probes and the clip guide apply to the main window.
- Existing HP tags are used as they are. WhatsHap assigns one window at a time and is refused here. Two windows rarely share a phase set. HP1 in one phase set and HP1 in another are not the same chromosome copy.

## Gene models

`--genes` reads a local GTF or GFF3, plain or compressed. An up-to-date tabix index is used when present. Without one, the file is read from the start.

ReadPlate draws one transcript per gene. It prefers MANE Select, then Ensembl canonical, then the longest coding sequence and the longest exonic sequence. `--transcripts` takes a comma-separated list of genes or transcripts, with or without the version. A named transcript is always drawn. Coding exons are thicker than the rest, a thin line marks the introns and arrows give the strand. Genes that overlap use up to four lines. The report lists the transcripts drawn under `genes`, and a warning gives the number left out. Gene coordinates in the report are 1-based inclusive.

A gene model is an annotation of the reference. Two genes joined by a translocation in the figure do not establish a transcribed fusion.

## Bases, sites and probes

Base differences require a matching FASTA and enabled mismatch display. At a position with an A/C/G/T reference, count callable A/C/G/T observations across all eligible groups. The default thresholds are at least 20 callable bases, at least 5 combined non-reference observations and a combined non-reference fraction of at least 0.10. A site must have a difference even with all thresholds set to zero. Missing qualities are accepted only at `--min-baseq 0`.

Colored depth bars show the callable base composition at retained sites. Their sum may be smaller than raw depth. `mismatches.tsv` lists those sites only. An empty table can reflect missing reference, disabled highlighting or insufficient support.

`--probes` examines up to 16 distinct positions independently of the site thresholds. A probe distinguishes A/C/G/T, deletion, reference skip, uncallable and outside the alignment. A pair contributes a base combination only if **the same alignment** has a callable base at both probes. This records co-observation without assigning phase.

## Haplotype assignment and annotation

**Input checks.** An eligible record with zero reference consumption, a zero-length operation or an invalid clipping order stops the analysis. Read-group IDs that resolve to conflicting sample names in the window are rejected. Numeric and text phase-set tags are distinct even if their printed values agree.

**Existing tags.** The default `--phase hp` groups integer HP 1 and 2. Other records remain grey, even if a VCF has been supplied. Phase sets receive local labels such as `P1` in encounter order. Multiple or missing PS tags limit the interpretation of HP labels. HP1 can switch sides between blocks. Neither HP label establishes parental origin.

**Local reassignment.** `--phase whatshap` runs WhatsHap haplotag with linked-read propagation disabled. It removes HP, PS and PC from a temporary copy of eligible alignments, keeping their full lengths. Marker selection spans the outermost alignment coordinates, so a marker outside the panel can inform assignment.

- Supply the matching FASTA and a phased VCF. Select `--sample` for a multi-sample VCF. A known alignment sample name must match. Use `--ignore-rg` only when read groups are incomplete and independent evidence establishes that both inputs describe the same single sample.
- Candidate markers require diploid phased `0|1` or `1|0`, biallelic A/C/G/T sequences, PASS or unfiltered record and sample status, and REF matching the FASTA. Duplicate or overlapping retained markers are rejected.
- One phase block is allowed across the retained markers. Without PS, distinct PID values can still trigger rejection. In the absence of explicit block information, phased genotypes are treated as one implicit block. Reads can remain unassigned.
- `--exclude-target` removes markers whose REF interval overlaps the deletion target, or the first listed probe when no deletion was specified. The job fails if no informative marker remains. `phase.comparison` reports aggregate assignments before and after exclusion when comparable. Removing a target marker tests dependence on that marker. It cannot establish independent biological validation.

## Before submitting a figure

- Check `warnings`, `analysis.qc`, `available`, `shown` and the full target classes in `report.json`. Use `panels.json` for a plate. Check the phase method, number of phase sets and unassigned counts.
- Inspect `preflight` for final dimensions, depth limits, row and base size, omitted features and export checks. Inspect the PDF at the intended print width. Use a smaller region or a linked zoom for short deletions. Compare numeric maxima when panels have independent depth scales.
- Retain the exact source versions, assembly, tool versions, settings, seed and output reports in private storage. Save the original recipe for any zoom or plate. `methods.txt` provides an English account of the run. Inspect user-entered titles, coordinates, annotations and aggregate tables before sharing any output.
