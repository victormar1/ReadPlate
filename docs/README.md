# ReadPlate documentation

[**Prise en main en français**](prise-en-main.md) · [Install or upgrade](installation.md) · [What changed in 0.6.0](../CHANGELOG.md)

**Start in your browser.** [Open ReadPlate Web](https://readplate.pubmatcher.fr/) or [get the offline HTML](browser.md#get-the-file). Use a bundled synthetic BAM or [choose local BAM or CRAM files](browser.md#choose-the-files). The browser reads the selected window, measures depth, checks sampling and exports figures on your device. See the illustrated walkthrough in [English](https://readplate.pubmatcher.fr/guide/) or [French](https://readplate.pubmatcher.fr/fr/), or [try it without a network connection](browser.md#try-it-offline).

**With the installed engine**, follow [your first figure](first-figure.md) from a synthetic BAM to a verified export. Find four alignments missing from the drawing, then [adjust the print layout](local-studio.md#customize-a-figure-before-export) or [repeat the 135 mm example from the CLI](cli.md#fit-a-journal-column).

## Prepare a manuscript plate

- [Make your first six-panel plate](first-plate.md). Check a linked detail and resolve a hidden label without changing the read selection.
- [Apply one style to all panels](local-studio.md#design-a-plate), arrange unequal frames and add a linked detail.
- [Reuse a print style from the CLI](cli.md#reuse-a-print-style) and [specify positions in millimetres](cli.md#place-panels-in-millimetres).
- [Review print warnings](validation.md#check-the-printed-page), [check a caption](manuscript.md#check-a-plate-caption) and [reopen a private revision](local-studio.md#save-and-reopen-a-plate).

## Choose a workflow

| Starting point | What you can save | What to keep for another session |
| --- | --- | --- |
| [ReadPlate Web](browser.md) online or offline with local indexed files | Vector PDF, editable SVG, PNG, counts, methods, sampling table and up to eight panels | Web project JSON and the original local files for [browser replay](browser.md#reproduce-the-result) |
| [Public demo](web-studio.md) with five synthetic examples | Demo downloads | Use the built-in examples again. The demo JSON describes a snapshot. |
| [Local Studio](local-studio.md) on Windows | Verified panel or plate, selected article files and private plate revisions | [Private revision](local-studio.md#what-to-save) for the layout and open tracks. Keep bundles for the original export files. |
| [Desktop](../Guide.txt) on Windows | Panel archives, plates, revisions and batches | Full export, original inputs and [revision](cli.md#replay-a-studio-revision) |
| [CLI](cli.md) on Windows, Linux or WSL | Panel, plate or batch | Input files, versions and command, [panel settings](cli.md#reuse-a-configuration), [plate recipe](cli.md#compose-a-vector-plate) or [batch TSV](cli.md#validate-and-resume-a-batch) |

## Use the application

| Question | Guide |
| --- | --- |
| How do I install, repair or upgrade? | [Windows, Linux and offline setup](installation.md) |
| How do I use a CRAM in the CLI or Desktop? | [Reference checks, temporary indexes and commands](cli.md#read-a-cram-directly) |
| Which desktop button do I need? | Run **ReadPlate.cmd**. [English walkthrough](../Guide.txt) · [French help](../studio/guide.fr.txt) · [Language selection](installation.md#choose-an-interface) |
| How do I rerun a figure or a whole series? | [CLI and recipes](cli.md) · [Six-panel example](../examples/plate.json) · [Batch TSV](../examples/batch.tsv) |
| Can my AI assistant do it? | [Message to send, privacy and checks](ai-assistants.md) · [Instructions for the assistant](../AGENTS.md) |
| Which inputs and operations are supported? | [Scope and limitations](scope.md) · [Additional tracks](special.md) |

## Check a result

- [Read the counting rules](methods.md) for phase, alignment classes, coordinates and denominators.
- [Inspect sampling alerts](validation.md#read-the-sampling-alerts) and [find four omitted reads](first-figure.md#find-the-omitted-57d) before interpreting a compact sample.
- [Verify a saved export](validation.md#verify-a-saved-export) and distinguish checksum agreement from geometric fidelity.
- [Prepare a manuscript](manuscript.md) with an example caption, a methods paragraph and print checks.
- [Browse 100 public DNA and RNA panels](../README.md#public-long-reads) and [check the measurements](validation.md#public-long-read-atlas). Compare platforms, samples, RNA replicates and split-read settings.
- [Explore the HG002 sampling benchmarks](validation.md#public-hg002-validation). Public datasets and replay scripts stay separate from the application kits.

## Project resources

[Repository home](../README.md) · [Get help](../SUPPORT.md) · [Data handling](../SECURITY.md) · [Contributing](../CONTRIBUTING.md) · [Changelog](../CHANGELOG.md) · [Citation](../CITATION.cff)
