# Your first ReadPlate figure

Four alignments in the synthetic `del64` example carry a 57 bp deletion. None appears in the default figure. Render the panel, find those rows and verify your saved files.

[Guide en français](prise-en-main.md) · [Installation](installation.md) · [Reference figure](../examples/del64/figure.pdf) · [Reference report](../examples/del64/report.json)

## Try the same example entirely in a browser

Open [ReadPlate Web](browser.md#try-it-offline) from disk. It analyzes the synthetic BAM again on each launch. Find the four omitted rows, export a vector figure and save a Web project without installing the engine. The steps below use the installed engine to produce a bundle for `--verify`.

## Render the synthetic panel

We recommend the [command line](#command-line) for repeatable runs. To work without a terminal, choose [Local Studio](#local-studio) or the [Windows desktop](#windows-desktop). Keep the defaults of seed 0 and 45 rows per haplotype. The panel covers `syn1:1001-1360` and marks bases 1157–1220 inclusive as the 64 bp target.

### Local Studio

1. Open **ReadPlate Studio.cmd** on Windows. Select **Home → Run example**.
2. In **Explore**, check that 90 of 240 eligible alignments are displayed. In **Sampling alerts**, find `57D` at 1157–1213. Choose **Inspect** to examine the four omitted rows in **Evidence**.
3. Choose **Back to locus**, then **Export → Panel A → Save verified bundle**. Select a private parent directory. Use the new subfolder for [verification](#verify-the-export).
4. To prepare a second version, [customize the print settings](local-studio.md#customize-a-figure-before-export) and save a separate bundle.

Keep the session open until the files are saved. The [standalone browser demo](web-studio.md) lets you explore the example without installing the engine. Use the installed application for the verified bundle.

### Windows desktop

1. Double-click **ReadPlate.cmd**. In **Explore**, select **Demo · 64 bp deletion**.
2. Click **Render preview** (**Ctrl+Enter**) to run the engine. The initial preview can come from the bundled example.
3. Check **Shown / eligible** for **45 / 120** in both HP1 (blue) and HP2 (orange).
4. Click **Archive panel** and choose an existing private folder. **Open folder** opens the new `ReadPlate_…` subfolder. Keep its path for verification, then [find the omitted rows](#find-the-omitted-57d).

### Command line

Run from the ReadPlate folder. Choose a fresh output name if `results/first-figure` exists.

**Windows PowerShell**

~~~powershell
.\ReadPlate.cmd --demo del64 --out results/first-figure --brief --json
~~~

**Linux or WSL**

~~~bash
.venv/bin/python -m readplate --demo del64 --out results/first-figure --brief --json
~~~

## Find the omitted 57D

Open `figure.pdf`. The depth trace uses all 240 eligible alignments, while the panel shows 90 rows.

**On the desktop**

1. Choose **Inspect alignments** (**Ctrl+I**), then **Find…** (**Ctrl+F**).
2. Set **Operation** to **D** (deletion), **First base (1-based)** to `1157` and **Length (bp)** to `57`. Click **Find reads**.
3. Check for **4 → 0 rows**. Use **1 / 4 →** to visit the next match. All four alignments show `57D` in the CIGAR and **Omitted** in the row details.

**In `report.json`**

Find the `D` entry in `analysis.sampling.flags` starting at `1157` with length `57`. Check for `full = 4`, `selected = 0` and `reason = omitted`. Compare it with the exact target counts for group `1` in `analysis.target.by_hp` and `analysis.target.shown_by_hp`.

| HP1 deletion | Eligible HP1 rows | Displayed HP1 rows |
| --- | ---: | ---: |
| `64D` at 1157–1220, exact target | 78 / 120 | 32 / 45 |
| `57D` at 1157–1213, ends seven bases earlier | 4 / 120 | 0 / 45 |

The shorter `57D` belongs to the 42 HP1 alignments with other deletion boundaries. The remaining 120 eligible alignments are HP2 and span the target without a deletion. With the default exact-boundary rule, the [brief CLI answer](cli.md#read-the-json-answer) gives `summary.target.HP1.matching = 78` and `summary.target.HP1.overlapping = 120`. Use each group's overlapping count when reporting the result.

The panel omits **150 rows** in total. The audit reports **118 alerts** because it checks patterns within groups. A row can contribute to multiple checks. The four `57D` rows account for one of those alerts. [How selection works](methods.md#from-bam-records-to-depth-and-rows)

## Verify the export

Check **your new folder** from the ReadPlate directory. If you used a graphical interface, replace `results/first-figure` in the commands below with the path of the saved folder containing `report.json`. Keep the quotes around paths with spaces.

**Windows PowerShell**

~~~powershell
.\ReadPlate.cmd --verify "results/first-figure" --json
~~~

**Linux or WSL**

~~~bash
.venv/bin/python -m readplate --verify results/first-figure --json
~~~

Expect `ok` to be `true`, `report.status` to be `matched` and `report.unverified_formats` to be empty. Check `report.panels[0]` for 90 displayed rows, 201 aligned blocks, 360 depth positions and 118 sampling flags, including 112 supported by one row. In `sampling.tsv`, find `kind=D`, `start=1157` and `length=57`. Its four supporting rows are all absent. To see them in context, use **Show all reads** or [render a second panel](cli.md#show-every-eligible-row).

Rendering checks the selected rows and full depth against the SVG. [Verification](validation.md#verify-a-saved-export) checks file hashes and counts against the trusted report without reopening the BAM.

## Reproduce the panel

Keep the [nine original files](cli.md#files-to-keep) together and save artwork edits separately. Preserve the matching [synthetic inputs](../examples/data). Record the commit from `git rev-parse HEAD` in a checkout or `REVISION.txt` in a [packaged kit](installation.md#build-an-offline-kit).

Supply the inputs again with your saved `settings.json` and choose a new output folder. On Linux or in WSL, replace `.\ReadPlate.cmd` with `.venv/bin/python -m readplate`.

~~~powershell
.\ReadPlate.cmd --config "results/first-figure/settings.json" --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/replay --brief --json
.\ReadPlate.cmd --verify results/replay --json
~~~

Compare the new report with the HP1 counts above. Next, [fit a journal column](cli.md#fit-a-journal-column) or [compose the six-panel plate](cli.md#compose-a-vector-plate).
