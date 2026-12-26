# Standalone synthetic demo

[Launch the demo](https://readplate.pubmatcher.fr/) or open [demo.html](demo.html) from disk to work offline. Both versions start in English. Select **FR** for French controls. The demo contains five synthetic examples and cannot open your files.

Select **Synthetic demo** to see how the examples differ from [Local Studio](local-studio.md). The demo uses precomputed results. Use the separate [ReadPlate Web](browser.md) application to analyze an indexed BAM or CRAM without installing the engine. CRAM needs a CRAI, the original FASTA and its FAI. For verified bundles and installed project revisions, [install ReadPlate](installation.md).

Move the pointer across the alignment display to read the genomic position and the full depth at that base. **Paper** switches to a white background for print preview. Neither setting changes the exported figure.

## Find four reads missing from the figure

1. **Explore** opens on the 64 bp deletion at `syn1:1001-1360`. The figure shows **90 of 240** eligible alignments. Toggle **All rows** on and off. The depth trace stays the same because it includes all eligible alignments before sampling.
2. Open **Evidence**, enter `57D` in the CIGAR field and press **Enter**. Select **Omitted**. All four matches remain. Select **Shown** and the count drops to zero.
3. Return to **Omitted** and use **Next** to inspect the CIGAR strings. Each deletion spans `1157–1213` and stops seven bases before the end of the target at `1157–1220`. The reference junction shows the target and a simple shift check. The demo performs no realignment.
4. Choose **Back to locus**. The original 90 rows are still in place. Open **Sampling alerts** to see the same `57D` event, with four occurrences among 120 eligible HP1 reads and none among the 45 displayed. Choose **Inspect** to return to the matching rows in **Evidence**. The demo lists 25 highlights from 118 checks that lost all supporting rows. The [full table](../examples/del64/sampling.tsv) includes 112 losses with a single supporting row.

To try a closer view, click the coordinates in **Explore** or use **+**, **−** and the left and right arrow keys. Zooming crops the existing selection. **Shown** and **Omitted** always refer to the default sample, even when **All rows** is on.

## Build a demo plate

| Space | Try it | What changes |
| --- | --- | --- |
| **Home** | Open another example or choose **New project**. | Opening an example keeps the current plate. Starting a new project replaces it with one panel. |
| **Compare** | Zoom the **HP / WhatsHap** view. | The original HP tags and precomputed WhatsHap result use one genomic axis and separate depth scales. The other layouts split a single synthetic dataset to illustrate the design. |
| **Studio** | Select a panel, choose **Add detail**, add an annotation, reorder the panels and choose **Go to export**. | The initial plate has two panels. **Add to Studio** in Explore selects an existing view if it already appears in the plate. |
| **Export** | Choose a print width and download SVG, PNG, English caption and methods, or JSON. | PNG dimensions correspond to 300 dpi at the chosen width. **PDF** opens browser printing. The JSON describes the design and cannot be replayed by the CLI. |

Press **1** through **6** to switch spaces or **?** for shortcuts. On AZERTY keyboards, the number row works without **Shift**. If a preview blocks downloads or printing, open the standalone HTML file in your browser.

For a reproducible version of the first example, run [the installed two-command example](../README.md#render-and-verify-one-panel). To change type, row fill and PNG resolution on a real panel, open [Local Studio's export editor](local-studio.md#customize-a-figure-before-export). Its preview and archive come from the installed engine.

## What stays in the tab

The page draws its own SVG from embedded synthetic alignment blocks. Once loaded, it works without a network connection. It includes no public HG002 data and runs no variant caller or phasing tool.

Reloading or closing the tab clears edits. Downloaded files remain on your device. **Figure and JSON exports include your annotations.** Use synthetic labels throughout.

## Hosting the synthetic demo

The hosted demo and the offline file use the same self-contained HTML. A web host or reverse proxy can log the initial request, including the visitor's IP address. Keep identifiers and research data out of the demo and its URL.

To update a deployment, select the intended release (replace `v0.5.0` below for a different version) and run the [synthetic checks](../tests/test_demo_html.py) and [Chrome workflow](../tests/web_flow.cjs) first. Extract just the HTML into a new, empty directory from the repository root on Linux or WSL.

```bash
site=$(mktemp -d)
git show v0.5.0:docs/demo.html > "$site/index.html"
sha256sum "$site/index.html"
```

Serve only that file over HTTPS from a read-only directory. Allow GET and HEAD. Keep the embedded content security policy, disable framing and leave uploads and API routes disabled. Never expose the checkout, [Local Studio](local-studio.md), its session files or its worker. Compare the downloaded HTML digest with the local digest and check the language switch, the four omitted 57D reads and both image downloads. Retain the previous file for rollback.

## Refresh the examples

After an intentional change to the bundled examples, run these commands from the repository root in the installed Linux environment.

```bash
.venv/bin/python -B tools/demo_data.py
.venv/bin/python -B -m unittest discover -s tests -p test_demo_html.py
```

The [generator](../tools/demo_data.py) uses only the five built-in jobs. It excludes read names and obtains the base at the synthetic SNP directly from the BAM. Check labels, bounds, counts, sampling alerts and both languages before accepting a new fixture.
