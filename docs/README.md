# ReadPlate documentation

Start with [your first figure](first-figure.md). It takes one synthetic deletion from the BAM to a verified export and shows how to find two alignments the drawing omitted.

## Use the application

| Question | Guide |
| --- | --- |
| How do I install, repair or upgrade? | [Windows, Linux and offline setup](installation.md) |
| How do I open an indexed BAM or CRAM without installing the engine? | [ReadPlate Web, offline file and project replay](browser.md) |
| How do I use a CRAM in the CLI or Desktop? | [Reference checks, temporary indexes and commands](cli.md#read-a-cram-directly) |
| How do I work with the installed engine in a browser? | Run **ReadPlate Studio.cmd** after installation. [Local Studio guide](local-studio.md) |
| Which desktop button do I need? | Run **ReadPlate.cmd**. [English walkthrough](../Guide.txt) · [French help](../studio/guide.fr.txt) · [Language selection](installation.md#choose-an-interface) |
| How do I rerun a figure or a whole series? | [CLI and recipes](cli.md) · [Six-panel example](../examples/plate.json) · [Batch TSV](../examples/batch.tsv) |
| Can my AI assistant do it? | [Message to send, privacy and checks](ai-assistants.md) · [Instructions for the assistant](../AGENTS.md) |
| Can I try ReadPlate without installing it? | [Launch the demo](https://readplate.pubmatcher.fr/) with five synthetic examples. The [walkthrough](web-studio.md) also explains how to run it offline. |
| Which inputs and operations are supported? | [Scope and limitations](scope.md) · [Additional tracks](special.md) |

## Check a result

- [Read the counting rules](methods.md) for phase, alignment classes, coordinates and denominators.
- [Inspect sampling alerts](validation.md#read-the-sampling-alerts) and [find four omitted reads](first-figure.md#find-the-omitted-57d) before interpreting a compact sample.
- [Verify a saved export](validation.md#verify-a-saved-export) and distinguish checksum agreement from geometric fidelity.
- [Prepare a manuscript](manuscript.md) with an example caption, a methods paragraph and print checks.
- [Browse 100 public DNA and RNA panels](../README.md#public-long-reads) and [check the measurements](validation.md#public-long-read-atlas). Compare platforms, samples, RNA replicates and split-read settings.
- [Explore the HG002 sampling benchmarks](validation.md#public-hg002-validation). Public datasets and replay scripts stay separate from the application kits.

## Project resources

[Repository home](../README.md) · [Data handling](../SECURITY.md) · [Contributing](../CONTRIBUTING.md) · [Changelog](../CHANGELOG.md) · [Citation](../CITATION.cff)
