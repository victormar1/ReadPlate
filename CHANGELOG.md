# Changelog

## 0.1.0 - 2026-12-23

Initial release of ReadPlate for producing and checking alignment figures.

- Render scaled CIGAR blocks and full-depth coverage from a coordinate-sorted BAM. Group reads by phase set and haplotype, keep unassigned reads separate or run WhatsHap with a phased VCF and reference.
- Join the primary and supplementary segments of split reads with `--split-reads`, so that a deletion too long for one alignment is counted and drawn. The option is off by default. A warning appears when omitted segments recur at one breakpoint.
- Inspect individual alignments, including rows omitted from the drawing. Compare two tracks and compose multi-panel figures with linked detail views.
- Save PDF, SVG and PNG with counts, settings and methods. Check saved bundles against their recorded digests.
- Run the same engine from the command line, Windows desktop or Local Studio. Explore five synthetic examples in the [browser demo](https://readplate.pubmatcher.fr/).
- Preview a BAM with `--inspect`. It lists contigs, the genome assembly, reads per haplotype and observed deletions, with the options that draw each one.
- Work with an AI assistant. [AGENTS.md](AGENTS.md) holds its instructions, also printed by `--agent-guide`. JSON answers start with a short summary and a draft caption.
- Available under GPL-3.0-or-later. `CITATION.cff` holds the reference to cite.
