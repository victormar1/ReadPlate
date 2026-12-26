# Project scope

ReadPlate draws alignments at a chosen locus using one coordinate-sorted, single-sample BAM or CRAM per panel. The engine is shared by [Local Studio](local-studio.md), the Windows desktop and the CLI on Windows, WSL and Linux. The [synthetic demo](web-studio.md) runs only the five precomputed examples. [ReadPlate Web](browser.md) has its own local browser engine.

| Task | Supported | Boundary |
| --- | --- | --- |
| Select a locus | Contig, region, local annotation lookup, up to 16 probes | Up to 100,000 bp per window. No remote annotation service or whole-genome viewer. |
| Inspect evidence | Alignment depth, alternate bases, indels, soft clips, phase blocks, split reads | Counts are per alignment, or per read with `--split-reads`. No molecular deduplication, paired-read merging, genotype or clinical interpretation. |
| Mark a structural event | Deletion, inversion, tandem duplication, insertion or translocation, counted per haplotype | One event per panel, with up to two [linked windows](methods.md#linked-windows). Named from the arrangement of the segments of each read. No variant calling or breakpoint assembly. |
| Show genes | One transcript per gene from a local GTF or GFF3 | Annotation of the reference only. No remote lookup. |
| Assign phase | Existing integer HP tags or optional WhatsHap on a working copy | A phased VCF alone provides annotation. Reassignment requires a matching reference and one supported block across the read span. |
| Inspect other tracks | N junctions, reciprocal SA links, explicit MM/ML calls | Separate view. No transcript reconstruction or methylation rate inference. |
| Fit a panel to a journal column | [Local Studio](local-studio.md#customize-a-figure-before-export) checks sizes, palette, text, row fill and depth display on a copy of A or B | Include verified settings in a revision. Keep the complete bundles for file verification. |
| Compose a figure | 1–26 panels in a grid of up to four columns or a [free layout](cli.md#place-panels-in-millimetres), portable styles, linked details, print checks and a draft caption | Vector export checks cannot determine whether a biological interpretation is correct or whether a journal will accept the layout. |
| Repeat an analysis | Reusable settings, revision snapshots, file checksums and resumable TSV batches | File size and time are the default source checks. Use full input digests for a batch when needed. Maintain original sources separately. |
| Standalone browser application | [ReadPlate Web](browser.md) runs offline from a single HTML file | One indexed BAM or CRAM per workspace, original FASTA + FAI required for CRAM, existing HP tags, up to eight panels. Marks deletions. Other events, linked windows and genes need the engine. See [browser limits](browser.md#evidence-and-limits). |
| Check an export | [Verify](validation.md#verify-a-saved-export) a complete installed-engine panel or plate against its trusted reports | The check does not reopen the data. A demo download, standalone Web project, article selection or specialist view lacks the required bundle. |
| Install | Local Windows browser and desktop interfaces with WSL, Linux CLI and a self-built offline kit | Pinned x86-64 wheels. [BAM and CRAM input](cli.md#read-a-cram-directly) with temporary indexing. Regional CRAM queries need the original FASTA. |

[Methods](methods.md) · [Validation](validation.md) · [Desktop guide](../Guide.txt) · [Command line](cli.md)
