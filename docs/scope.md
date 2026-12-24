# Project scope

ReadPlate draws alignments at a chosen locus using one coordinate-sorted, single-sample BAM or CRAM per panel. The engine is shared by [Local Studio](local-studio.md), the Windows desktop and the Linux CLI.

| Task | Supported | Boundary |
| --- | --- | --- |
| Select a locus | Contig, region, local annotation lookup, up to 16 probes | Up to 100,000 bp per panel. No remote annotation service or whole-genome viewer. |
| Inspect evidence | Alignment depth, alternate bases, indels, soft clips, phase blocks, optional joining of split reads | Counts are per alignment, or per joined split read. Large deletions reported as split reads require `--split-reads`. No molecular deduplication, paired-read merging, genotype or clinical interpretation. |
| Assign phase | Existing integer HP tags or optional WhatsHap on a working copy | A phased VCF alone provides annotation. Reassignment requires a matching reference and one supported block across the read span. |
| Inspect other tracks | N junctions, reciprocal SA links, explicit MM/ML calls | Separate view. No transcript reconstruction or methylation rate inference. |
| Compose a figure | 1–26 panels, up to four columns, linked details, shared or independent depth limits | Vector export checks cannot determine whether a biological interpretation is correct or whether a journal will accept the layout. |
| Repeat an analysis | Reusable settings, revision snapshots, file checksums and resumable TSV batches | File size and time are the default source checks. Use full input digests for a batch when needed. Maintain original sources separately. |
| Browser only | [ReadPlate Web](browser.md) runs offline from a single HTML file | One indexed BAM or CRAM per workspace, original FASTA + FAI required for CRAM, existing HP tags, up to eight panels. See [browser limits](browser.md#evidence-and-limits). |
| Install | Local Windows browser and desktop interfaces with WSL, Linux CLI and a self-built offline kit | Pinned x86-64 wheels. [BAM and CRAM input](cli.md#read-a-cram-directly) with temporary indexing. Regional CRAM queries need the original FASTA. |

[Methods](methods.md) · [Validation](validation.md) · [Desktop guide](../Guide.txt) · [Command line](cli.md)
