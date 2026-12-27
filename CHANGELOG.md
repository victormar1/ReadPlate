# Changelog

## 0.6.0 - 2026-12-26

- Save portable print styles from Local Studio and apply them to a panel or an entire plate. The CLI accepts the same file with `--style`. The style format excludes data paths, titles, coordinates, sampling and evidence filters.
- Adjust a plate in Local Studio with live engine previews. Add a verified export copy of A or B to the plate, synchronize styles and reset changes. Save complete private revisions that can restore both open tracks and their accepted export settings.
- Place and resize panels freely in millimetres. Use the mouse or numeric inputs, align frames and add linked details. Reject overlaps and preserve the physical depth scale across panels of different sizes. Existing grid recipes still work.
- Check final text size, potential label collisions, clipping, PNG line spacing and narrow targets. Review the results in Studio or `plate.json`. SVG fidelity and file integrity remain separate checks.
- Expand the English `legend.txt` with pre-sampling target counts, alternative boundaries, undetermined overlaps, phase-block cautions and omissions. Linked details label their source counts.

## 0.5.0 - 2026-12-26

- Customize panel A and track B independently in Local Studio before export. Preview print dimensions, typography, colours, row fill and depth with the rendering engine. Restore the original figure at any time.
- Save the verified preview as article files or a complete bundle. The comparison, evidence and plate keep their original settings. The export checks counts and the depth, mismatch and sampling tables against the source panel.
- Speed up regional inspection when no supplementary records pass the filters. Retain links to other windows from SA tags. Count recurrent clipped ends directly from their histogram, including at high depth.
- Update the public atlas replay for the split-read layout introduced in 0.4.0. Check dashed links and segment ends separately.
- Keep the language switch responsive while Local Studio verifies a panel during navigation.

## 0.4.0 - 2026-12-24

- Mark an inversion, a tandem duplication, an insertion or a translocation and count it per haplotype, as for a deletion. Use `--inversion`, `--duplication`, `--insertion` or `--translocation`, or the event menu in Desktop.
- Draw two linked windows in one panel with `--partner`. The same reads keep the same rows, for breakpoints on two contigs or more than 100,000 bases apart.
- Draw genes from a GTF or GFF3 with `--genes`. ReadPlate prefers the MANE Select transcript of each gene. `--transcripts` chooses others. Names that would overlap are left out with a warning.
- List every structural event of a region with `--inspect`, with the options that draw it. SA tags reveal breakpoints that lie outside the region. `--split-reads` is suggested when the counts depend on it. A region that holds only supplementary alignments no longer stops with an error.
- Give each read one row and one count with `--split-reads`, whatever the arrangement of its segments. Version 0.3.0 kept separate rows for inverted, duplicated and overlapping segments, so their counts can differ.
- Shade inverted segments, mark the ends that continue elsewhere and stack segments that cover the same bases.
- Set aside indels shorter than 20 bases when the marked deletion has at least 40. Version 0.3.0 left most reads without the deletion as undetermined, since real reads have small indels in any long interval. Counts of `no_deletion`, `other_deletion` and `undetermined` can therefore differ, in ReadPlate Web too.
- Warn when `--inspect` finds a breakpoint whose other side is missing from the file, as in a regional extract.
- Give the target counts of each phase set when a panel holds several, in the caption and in `summary.target.phase_sets`.
- Draw rows at full height next to a haplotype divider, and fit event names and axis ticks to short windows.
- Check the second window, the joined ends and the divided rows in the saved SVG.

## 0.3.0 - 2026-12-24

- Open CRAM directly in the CLI, Desktop and Local Studio. Use `--cram` with the original `--fasta` for regional analysis. Verify the selected contig against M5 when available, use adjacent CRAI files or temporary indexes, and support mixed BAM and CRAM plates.
- Add ReadPlate Web as one self-contained HTML file. Open an indexed BAM or CRAM from disk, examine coverage and alignments, and compare the compact sample with the full evidence. The browser uses a disposable worker and requires no local server.
- Decode CRAM 2.1, 3.0 and 3.1 with the matching CRAI, FASTA and FAI on the user's device. Read BAM with BAI or CSI and an optional FASTA with FAI. Support BED and VCF annotations. Use existing HP and PS tags. The installed engine remains available for WhatsHap, split reads and batches.
- Assemble up to eight panels and save vector PDF, SVG, high-resolution PNG, methods, counts and sampling tables. Replay a Web project against reselected inputs or export a window configuration for the CLI.
- Check the browser calculations against synthetic CLI results. Test an offline file, simulated HTTPS and a temporary loopback instance.
- Check project settings and panel fingerprints before replay. Prevent exports with unapplied filters. Flag unresolved PNG details, overlapping annotations and inconsistent input indexes.
- Flag sampling omissions even when a single alignment carries the pattern. Include the counts and per-panel `sampling.tsv` in verification. Preserve the seed, display ranking and full depth.
- Add **Show all reads** to Desktop and Studio, `--all-reads` to the CLI and `--brief` for compact machine-readable results.

## 0.1.0 - 2026-12-23

Initial release of ReadPlate for producing and checking alignment figures.

- Render scaled CIGAR blocks and full-depth coverage from a coordinate-sorted BAM. Group reads by phase set and haplotype, keep unassigned reads separate or run WhatsHap with a phased VCF and reference.
- Join the primary and supplementary segments of split reads with `--split-reads`, so that a deletion too long for one alignment is counted and drawn. The option is off by default. A warning appears when omitted segments recur at one breakpoint.
- Inspect individual alignments, including rows omitted from the drawing. Compare two tracks and compose multi-panel figures with linked detail views.
- Save PDF, SVG and PNG with counts, settings and methods. Check saved bundles against their recorded digests.
- Run the same engine from the command line, Windows desktop or Local Studio. Explore five synthetic examples in the [browser demo](https://readplate.pubmatcher.fr/demo.html).
- Preview a BAM with `--inspect`. It lists contigs, the genome assembly, reads per haplotype and observed deletions, with the options that draw each one.
- Work with an AI assistant. [AGENTS.md](AGENTS.md) holds its instructions, also printed by `--agent-guide`. JSON answers start with a short summary and a draft caption.
- Available under GPL-3.0-or-later. `CITATION.cff` holds the reference to cite.
