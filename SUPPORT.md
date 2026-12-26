# Get help with ReadPlate

[Install or repair](docs/installation.md) · [First figure](docs/first-figure.md) · [Six-panel plate](docs/first-plate.md) · [Guide en français](docs/prise-en-main.md)

**Keep research data off GitHub.** Use a built-in synthetic example. A screenshot, log, command line or file name can reveal a sample, a local account or a genomic interval. For a privacy incident or suspected vulnerability, follow the [private reporting instructions](SECURITY.md#reporting-a-problem).

## Choose the next check

| What happened | Try this first |
| --- | --- |
| The demo has no file picker | The [demo](docs/web-studio.md) contains five precomputed examples. To open local files, use [ReadPlate Web](docs/browser.md#get-the-file) or the [installed engine](docs/installation.md). |
| Windows cannot start the engine | Check the exact [WSL distribution name and folder access](docs/installation.md#check-windows-and-wsl). Run the [diagnostic](docs/installation.md#check-the-result) and check the failing step locally. |
| A CRAM fails to open | Verify the original FASTA and CRAI. [ReadPlate Web](docs/browser.md#choose-the-files) also needs the FAI. [Installed engine requirements](docs/cli.md#read-a-cram-directly) |
| The rows are grey | Check the HP tags. A VCF alone adds annotations. See [phase assignment](docs/cli.md#distinguish-annotation-from-assignment). |
| A count differs from the drawing | Check eligible overlaps, displayed rows and the [sampling table](docs/validation.md#read-the-sampling-alerts). Try the [four missing 57D rows](docs/first-figure.md#find-the-omitted-57d). |
| Verification fails | Use an untouched, complete installed-engine bundle. Preserve the originals and rerun into a new directory. See [verification](docs/validation.md#verify-a-saved-export). |
| Verification passes but a label is missing | Check the print warnings at the intended size. [Restore a badge on panel C](docs/first-plate.md#restore-the-missing-label). |

## Ask for help

Search [existing issues](https://github.com/victormar1/ReadPlate/issues) first. Use the [issue chooser](https://github.com/victormar1/ReadPlate/issues/new/choose) for a reproducible problem or a feature proposal. Include the version, platform, interface, synthetic example, steps and expected and observed results. You can write in English or French.

> ReadPlate 0.6.0, Windows x64, Local Studio. In the 64 bp example I opened Evidence, searched for 57D and selected Omitted. I expected four rows and saw zero.

That is an example of a report. Type the relevant observation yourself. Leave attachments and diagnostic output on your machine. If only real data trigger the issue, describe the file type and the step that failed, then ask for help building a synthetic case.

ReadPlate can help check alignment counts and figure geometry. The project cannot interpret an individual's results or provide clinical advice.
