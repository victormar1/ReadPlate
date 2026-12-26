# Command-line guide

The CLI is optional. We recommend it for manuscript figures, repeated analyses and pipelines. [Desktop](../Guide.txt) and [Local Studio](local-studio.md) can also save a private revision that you can [replay here](#replay-a-studio-revision).

Run the examples from the ReadPlate directory after [installation](installation.md). Paths starting with `examples/` refer to the [included synthetic fixtures](../examples/data). Paths under `data/` are placeholders for your own files. Keep real inputs and outputs on private storage outside the checkout. In PowerShell, `.\ReadPlate.cmd` launches the desktop without arguments and runs the CLI with arguments. On Linux or in WSL, use `.venv/bin/python -m readplate` and forward slashes.

[Journal layout](#fit-a-journal-column) · [Read the JSON answer](#read-the-json-answer) · [Counting rules](methods.md) · [Sampling alerts](validation.md#read-the-sampling-alerts) · [Additional tracks](special.md) · [Plate recipe](../examples/plate.json) · [Batch template](../examples/batch.tsv)

## Render, replay and verify

Choose one shell. Start with two unused output directories. The second command reuses the saved settings and supplies the same synthetic inputs explicitly.

**Windows PowerShell**

~~~powershell
.\ReadPlate.cmd --demo del64 --out results/original --brief --json
.\ReadPlate.cmd --config results/original/settings.json --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/replay --brief --json
.\ReadPlate.cmd --verify results/replay --json
~~~

**Linux or WSL**

~~~bash
.venv/bin/python -m readplate --demo del64 --out results/original --brief --json
.venv/bin/python -m readplate --config results/original/settings.json \
  --bam examples/data/demo.bam --fasta examples/data/reference.fa \
  --bed examples/data/exons.bed --out results/replay --brief --json
.venv/bin/python -m readplate --verify results/replay --json
~~~

Look for `report.status` equal to `matched`, 90 displayed rows out of 240 and 201 aligned blocks. Open `results/replay/figure.pdf` to see the panel. Verification checks the saved bundle. To compare the two runs, compare the files themselves. The [CLI test](../tests/cli_flow.py) checks all nine files byte for byte within the same installation.

## Check the installation

~~~powershell
.\ReadPlate.cmd --version
.\ReadPlate.cmd --diagnose --json
.\ReadPlate.cmd --help
~~~

A successful diagnostic returns `ok: true` with `report.render`, `report.cram` and `report.whatshap` true. It renders three synthetic panels with PDF, SVG and PNG output, checks CRAM 3.1 decoding, CRAI access, the reference checksum, group counts and the exact deletion count, and runs WhatsHap on a BAM without HP tags. The diagnostic uses temporary local files.

## Verify an existing export

~~~powershell
.\ReadPlate.cmd --verify examples/del64 --json
~~~

Give `--verify` a complete, trusted panel or plate directory. ReadPlate checks SHA-256 hashes for the requested graphics, legend and supporting files against the report. It also checks the consistency of panel counts without opening the sources. Check `unverified_formats` for any graphics without a recorded hash. A mismatch returns a nonzero exit code. Keep edited artwork separately. To repeat the geometry checks against the analysis, render a fresh export from your inputs. See [verification limits](validation.md#verify-a-saved-export).

For `examples/del64`, expect `ok` to be true and `report.status` to be `matched`. The first entry in `report.panels` summarizes 90 displayed rows out of 240 eligible alignments, 201 aligned blocks and 360 depth positions. The 118 sampling alerts include 112 omitted patterns supported by a single row. The SVG matches the selected rows.

## Read a CRAM directly

Use the coordinate-sorted CRAM and the original local FASTA. The installed engine reads CRAM 2.1, 3.0 and 3.1. You can list the contigs without a reference. Every regional operation needs the FASTA, even with embedded bases or `--no-mismatches`.

~~~powershell
.\ReadPlate.cmd --inspect --cram "data/reads.cram" --json
.\ReadPlate.cmd --inspect --cram "data/reads.cram" --fasta "data/reference.fa" --region chr20:1000001-1000400 --json
.\ReadPlate.cmd --cram "data/reads.cram" --fasta "data/reference.fa" --region chr20:1000001-1000400 --out results/cram-panel --brief --json
.\ReadPlate.cmd --verify results/cram-panel --json
~~~

Replace the example paths and coordinates with your own. Keep `reads.cram.crai` or `reads.crai` next to the CRAM. The installed engine can build a temporary index if necessary. The first request on a chromosome may take longer while the engine checks the [reference sequence](methods.md#coordinates-and-inputs).

Use the same options for `--special`, `--split-reads` and WhatsHap. For a saved Web preset, add `--config settings.json` in place of `--region`. Either `--bam` or `--cram` supplies the alignment input. Use only one. TSV columns, JSON jobs, desktop revisions and the worker keep the keys `bam` for the alignment path and `fasta` for the reference. A plate can mix both formats.

A full CRAM report records `alignment_format`, `bam_index` (the CRAI status), `fasta_index` and `cram_m5_matched`. A false M5 result indicates a missing header checksum. A checksum mismatch stops the analysis.

## Look before drawing

~~~powershell
.\ReadPlate.cmd --inspect --bam examples/data/demo.bam --json
.\ReadPlate.cmd --inspect --bam examples/data/demo.bam --region syn1:1001-1360 --json
~~~

`--inspect` draws nothing and writes no export. Without a region, inspect `report.contigs` for the first 100 names in JSON (30 in the text preview) and check the index status. `report.assembly` uses the length of chromosome 1 as a hint for GRCh38, GRCh37, T2T-CHM13v2.0, GRCm39 or GRCm38. It is null for `syn1`. Confirm the assembly from the source records.

With a region, it also counts the eligible alignments of each group and lists the deletions of 20 bp or more seen on at least two alignments. It considers D operations and the gaps between [split segments](methods.md#split-reads). Deletions that overlap by more than half of both lengths are listed together under their most frequent boundaries.

It then lists the other [structural events](methods.md#structural-events) seen on at least two reads: inversions, tandem duplications, insertions of 20 bp or more, translocations and deletions that lead out of the window. The SA tag of each read tells where its other segments align, so an event is listed even when its second breakpoint lies far away or on another contig. Each entry ends with the options that draw it, including the linked window when one is needed. Reads that fold back at one place leave no interval to mark, so a warning names them instead. These are observations from the alignments. Inspection does not call variants.

**Read the first suggestion for the synthetic BAM.** The top entry in `report.deletions` groups 120 alignments. Of these, 78 have the most frequent pair of boundaries (`same_boundaries`). The entry's `options` give `--region syn1:1001-1360 --deletion 1157-1220`. To reproduce the target counts, run the following commands.

~~~powershell
.\ReadPlate.cmd --bam examples/data/demo.bam --region syn1:1001-1360 --deletion 1157-1220 --out results/target --brief --json
.\ReadPlate.cmd --verify results/target --json
~~~

With the default filters, `summary.target.HP1` gives 78 matching and 42 other deletions among 120 overlaps. Only 32 of those 78 exact matches appear in the drawing. Use the [rendered panel's counts](methods.md#a-worked-example) for a caption.

Each list (`report.deletions` and `report.events`) contains up to ten entries. Check `deletions_omitted`, `events_omitted` and `warnings` in `report` before treating a list as complete. An empty list can reflect the survey thresholds or the boundaries of the window.

`--mapq` and the `--exclude-*` filters apply here as they do to a figure. If no supplementary alignments pass those filters, inspection reuses the primary analysis. It still checks SA tags for links to other windows. At high depth, the warning about shared clipped ends uses a histogram of positions. Every eligible occurrence contributes to the count.

## Render a panel

~~~powershell
.\ReadPlate.cmd --demo del64 --out results/panel-A --brief --json
.\ReadPlate.cmd --demo del4 --zoom syn1:3040-3070 --brief --json
.\ReadPlate.cmd --demo clips --per-hp 30 --depth-by-hp --depth-scale --brief --json
.\ReadPlate.cmd --bam examples/data/demo.bam --region syn1:1001-1360 --brief --json
~~~

For a region with annotations, deletion support and base observations, run the following command.

~~~powershell
.\ReadPlate.cmd --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --region syn1:1001-1360 --deletion 1157-1220 --anchor 5 --tolerance 2 --probes "1120,1190,1300" --title "Synthetic deletion" --brief --json
~~~

### Mark an inversion, a duplication, an insertion or a translocation

Mark one event per panel. The counts per haplotype follow [these rules](methods.md#structural-events).

~~~powershell
.\ReadPlate.cmd --bam "data/reads.bam" --region chr2:1000001-1012000 --inversion 1004001-1008000 --out results/inversion --brief --json
.\ReadPlate.cmd --bam "data/reads.bam" --region chr2:1000001-1012000 --duplication 1004001-1008000 --out results/duplication --brief --json
.\ReadPlate.cmd --bam "data/reads.bam" --region chr2:1000001-1004000 --insertion 1002000:320 --tolerance 10 --out results/insertion --brief --json
~~~

For breakpoints on two contigs, or too far apart for one window, add the second window with `--partner`. The same reads keep the same rows in both.

~~~powershell
.\ReadPlate.cmd --bam "data/reads.bam" --genes "data/genes.gtf.gz" --region chr2:1000001-1008000 --partner chr5:2000001-2008000 --translocation "1004000,2003500" --out results/translocation --brief --json
~~~

`--genes` draws the gene models of each window from a GTF or GFF3 of the same assembly. Choose them with `--transcripts "GENE1,GENE2"`.

The Windows launcher resolves relative command-line paths from its own directory. Quote paths containing spaces, titles and comma-separated lists. Use a period as the decimal separator. Use local paths on private storage. URLs and UNC paths are rejected.

**Choose a new directory for `--out`.** Render, compose, track and batch commands create a timestamped directory under `results` when the option is omitted. Only a batch with `--resume` can reuse an existing output directory.

Open `report.json` after rendering. Under `analysis.sampling`, compare `full / eligible` with `selected / shown` for flagged events. Check `incomplete` and `truncated` before drawing conclusions. Under `preflight.fidelity`, inspect the row, block and depth counts checked against the SVG. The [validation guide](validation.md#read-the-sampling-alerts) explains each threshold and scope.

### Show every eligible row

Use the same inputs, region and filters for both views. The second command keeps the default seed and removes only the display caps.

~~~powershell
.\ReadPlate.cmd --demo del64 --brief --json --out results/compact
.\ReadPlate.cmd --demo del64 --all-reads --brief --json --out results/all
~~~

Compare `summary.shown` with `summary.eligible`. The two panels contain 90 and 240 rows respectively. Both use the same depth and target counts. At high density, check the PDF at final size and increase `--height-mm` or `--dpi` if needed.

### Panel settings

| Option | Default and use |
|---|---|
| `--region` | `contig:start-end`, 1-based inclusive, up to 100,000 bp. Match the exact alignment contig name. |
| `--bam`, `--cram`, `--fasta`, `--bed`, `--vcf` | Supply one sorted single-sample BAM or CRAM. The reference is required for CRAM and WhatsHap. BED and VCF add a feature track and site anchors. |
| `--mapq` | Minimum mapping quality, 20. Use `--exclude-duplicates`, `--exclude-qcfail` and `--exclude-mapq255` to tighten filtering. |
| `--split-reads` | Off. Count supplementary alignments and draw the segments of one read on a shared row. Use it for deletions too large for a single alignment. Always on for an inversion, a duplication, a translocation or a linked window. See [split reads](methods.md#split-reads). |
| `--all-reads` | Show all eligible rows. Stops above 500 rows in either HP group or 1,000 unassigned rows. Omit explicit row caps. Use `--no-all-reads` or supply a cap to override a saved full view. |
| `--per-hp`, `--unphased`, `--seed` | Display cap per HP, 45. The unassigned cap is automatic unless supplied. Seed defaults to 0. Depth uses all eligible alignments. |
| `--deletion`, `--anchor`, `--tolerance` | Target interval `start-end` within the window, required aligned flank length on each side and allowed endpoint discrepancy for a separate near-match count. Both thresholds default to 0 bp. |
| `--inversion`, `--duplication` | Interval `start-end` of the event, instead of `--deletion`. See [structural events](methods.md#structural-events). |
| `--insertion` | `position:length`. The position is the last reference base before the inserted sequence. |
| `--partner`, `--translocation` | Second window `contig:start-end`, and the last base before each breakpoint as `"position,position"`. See [linked windows](methods.md#linked-windows). |
| `--genes`, `--transcripts` | Local GTF or GFF3 to draw one transcript per gene, and an optional list of genes or transcripts. |
| `--probes` | One to 16 distinct positions within the window. Pair counts require callable bases on the same alignment. |
| `--min-depth`, `--min-alt`, `--min-fraction`, `--min-baseq` | Mismatch thresholds. Defaults are 20 callable bases, 5 combined non-reference bases, fraction 0.10 and base quality 0. Requires FASTA. |
| `--min-clip`, `--min-ins`, `--clip-after` | Show terminal soft clips from 30 bp and insertions from 5 bp. An optional guide marks the boundary after a specified base. |
| `--zoom` | Subregion on the same contig. Rows and analysis counts come from the parent region. A row can have no aligned bases in the detail. |
| `--depth-by-hp`, `--depth-scale`, `--depth-max` | Stack groups, display the scale or set a ceiling. A ceiling below the observed peak is rejected. |
| `--width-mm`, `--height-mm`, `--dpi` | Default 90 × 44.5 mm at 600 dpi. Width 55–250 mm, height 30–160 mm and 150–1,200 dpi, subject to a 45 million pixel limit per panel. |
| `--row-fill`, `--font-pt`, `--tick-step` | Relative row height 0.2–1 (default 0.8), automatic type size unless set to 4–12 pt, and axis interval in bases. |
| `--hp1`, `--hp2`, `--grey`, `--grayscale` | Quote colors such as `"#1F77B4"`. In grayscale, use the base tables to distinguish substitutions. |

Use `--no-clips`, `--no-insertions`, `--no-mismatches` or `--no-labels` to disable individual layers. See [settings.py](../readplate/settings.py) for all field names, types and bounds.

### Fit a journal column

This recipe uses the same synthetic inputs and row selection as `del64`. It sets a 135 × 52 mm panel, fills 85% of each row, darkens HP1 and stacks depth by group. Quote hex colours in both shells.

~~~powershell
.\ReadPlate.cmd --demo del64 --width-mm 135 --height-mm 52 --dpi 600 --row-fill 0.85 --hp1 "#16558A" --depth-by-hp --title "Synthetic deletion" --out results/journal --brief --json
.\ReadPlate.cmd --verify results/journal --json
.\ReadPlate.cmd --config results/journal/settings.json --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/journal-replay --brief --json
.\ReadPlate.cmd --verify results/journal-replay --json
~~~

Expect 90 of 240 rows, 201 aligned blocks and 360 depth positions in both verification results. Open the PDF at final size. Compare `depth.tsv`, `mismatches.tsv` and `sampling.tsv` with the default panel to check that the layout change preserved the evidence. Replaying a customized [Local Studio](local-studio.md#customize-a-figure-before-export) export follows the same steps. Use its saved `settings.json` and the inputs for that panel.

### Reuse a configuration

~~~powershell
.\ReadPlate.cmd --config examples/del64/settings.json --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --width-mm 88 --font-pt 6 --dpi 600 --brief --json
~~~

`settings.json` includes the region and its guides. Supply source paths again. If changing regions, remove or update any target, probes and clip guide in a private copy of the preset. Supply a linked zoom separately. Explicit flags override preset values. JSON uses underscores where CLI names use hyphens, as in `depth_by_hp` and `--depth-by-hp`. A demo accepts setting overrides but cannot be combined with `--config` or input files.

### Files to keep

A standard single-panel bundle contains **nine files**. Keep the originals in one folder for `--verify`. `--brief` changes only the answer printed to the terminal. It leaves all nine files in place.

| Panel output | Use |
|---|---|
| `figure.pdf`, `figure.svg`, `figure.png` | Vector PDF for print, editable SVG and raster preview or submission. Check SVG fonts on the destination system. |
| `settings.json`, `methods.txt` | Reusable panel settings and an English methods record. |
| `report.json` | Versions, phase method, index status, eligible and displayed counts, exclusions, observations under `analysis` and rendering checks under `preflight`. |
| `sampling.tsv` | One row per detected sampling alert, including alerts beyond the 25 shown in the report. An empty table has a header. [Column definitions](validation.md#read-the-sampling-alerts). |
| `depth.tsv`, `mismatches.tsv` | Total depth at each base, plus per-group depth where phase sets permit. A separate table lists callable A/C/G/T counts at retained mismatch sites. |

## Distinguish annotation from assignment

~~~powershell
.\ReadPlate.cmd --demo unphased --brief --json
.\ReadPlate.cmd --demo whatshap --brief --json
.\ReadPlate.cmd --bam examples/data/untagged.bam --region syn1:1001-1360 --phase whatshap --fasta examples/data/reference.fa --vcf examples/data/variants.vcf --no-annotate-vcf --brief --json
~~~

The first demo shows VCF anchors on a BAM without HP tags. The second runs WhatsHap. The final command supplies the files explicitly and hides the VCF diamonds. In the default `--phase hp` mode, adding a VCF leaves existing HP assignments unchanged.

`--phase whatshap` requires a matching reference and phased VCF. Choose `--sample` for a multi-sample VCF. Only one phase block is accepted across the eligible read span. The original alignment file stays untouched. See the [marker and read group requirements](methods.md#haplotype-assignment-and-annotation) before enabling `--ignore-rg`.

To check dependence on the target, add `--exclude-target` in WhatsHap mode. This removes markers whose REF overlaps `--deletion` or, without a deletion, the first listed probe. See `phase.excluded_markers` and `phase.comparison` in the report. The operation fails if no informative marker remains.

## Render additional tracks

~~~powershell
.\ReadPlate.cmd --demo-tracks --out results/tracks --json
.\ReadPlate.cmd --special --bam examples/data/demo.bam --region syn1:1001-1360 --mapq 20 --min-ml 128 --out results/empty-tracks --json
~~~

These commands produce three figures, `methods.txt` and `report.json`. The specialist output has its own schema and cannot be passed to `--verify`. The dedicated synthetic demo exercises reference skips, reciprocal supplementary segments and explicit MM/ML annotations. The ordinary deletion example in the second command has no displayable observations on these tracks. See [additional tracks](special.md) for counting rules and display limits.

## Validate and resume a batch

~~~powershell
.\ReadPlate.cmd --batch examples/batch.tsv --validate-only --json
.\ReadPlate.cmd --batch examples/batch.tsv --out results/series --digest-inputs --json
.\ReadPlate.cmd --batch examples/batch.tsv --out results/series --digest-inputs --resume --json
~~~

A UTF-8 TSV describes one panel per row. The following example uses literal tabs. If saved in the project root, its file paths point to the supplied fixtures.

~~~text
id	bam	fasta	region	deletion	zoom
A	examples/data/demo.bam	examples/data/reference.fa	syn1:3001-3096	3052-3055	syn1:3040-3070
~~~

Use absolute paths or paths relative to the TSV. The [bundled batch](../examples/batch.tsv) uses `demo` in place of input files. Settings use JSON field names. Leave cells blank for defaults and use `true` or `false` for booleans. Optional `id` values are case-insensitively unique ASCII aliases of 1–48 characters, starting with a letter or digit and allowing hyphens and underscores thereafter. Keep aliases generic.

Validation checks every row, settings, paths, required CRAM reference paths and alignment dictionary bounds before rendering. Other compatibility and phasing checks occur during analysis. A failed render leaves successful panels available. Inspect `batch.json` for the TSV digest, ordering, progress and row errors. Changes to the TSV during a run make that run incomplete. Resume with the desired TSV. Removed aliases and failed replacements stay out of the active results.

A resumed batch reuses a panel only if the job, ReadPlate version, source and index metadata, and hashes of all nine products match. `--digest-inputs` additionally computes full SHA-256 hashes of the source files and their indexes, which can take time on large BAMs. Once enabled this mode persists on resume. Run a single writer per output directory. Changes produce a new panel directory and preserve earlier results.

## Compose a vector plate

~~~powershell
.\ReadPlate.cmd --compose examples/plate.json --out results/plate-A-F --json
~~~

The [A–F recipe](../examples/plate.json) combines five examples and a linked detail. [Check all six panels and restore a missing label](first-plate.md) with a single style setting.

To create a two-panel plate with a shared legend, save the following as `plan.json` and run `.\ReadPlate.cmd --compose plan.json --out results/detail --json`.

~~~json
{
  "jobs": [
    {"demo": "del64"},
    {"demo": "del64", "zoom": "syn1:1121-1280"}
  ],
  "options": {
    "columns": 2, "width_mm": 180, "panel_height_mm": 46, "dpi": 600,
    "shared_depth": true, "legend": true, "title": "Synthetic alignments",
    "formats": ["pdf", "svg"]
  }
}
~~~

Supply 1–26 jobs and 1–4 columns. Here `width_mm` sets the width of the **whole plate**. Set `panel_height_mm` for individual panel height. A file-based job accepts `bam` (BAM or CRAM), `fasta` (required for CRAM), optional `bed`, `vcf` and `sample`, and a `settings` object including `region`. Put `zoom` alongside `settings`. The JSON file's directory anchors relative paths. For a linked parent and detail, keep sources, scientific settings and seed identical. A shared legend requires compatible palettes. With `shared_depth` disabled, compare numeric depth maxima across panels.

The default formats are `plate.pdf`, `plate.svg` and `plate.png`. The example above selects only the two vector formats. The output `plate.json` describes layout and `panels.json` contains panel settings and reports. Retain the **input recipe** separately for replay. `legend.txt` and `methods.txt` are in English.

Each entry of `panels.json` includes the parent-window sampling audit at `analysis.sampling` and the plotted-window SVG result at `preflight.fidelity`. The same SVG result appears under `panels[i].fidelity` in `plate.json`. All panels share the whole plate's SVG digest. Omitting SVG sets `status` to `not_checked`.

### Reuse a print style

Save a UTF-8 file named `journal-style.json`, or choose **Save style** in [Local Studio](local-studio.md#design-a-plate). Here is a 180 mm example.

~~~json
{
  "schema": "readplate.style.v1",
  "settings": {
    "width_mm": 180, "height_mm": 52, "dpi": 600,
    "font_pt": 6, "row_fill": 0.85, "hp1": "#16558A"
  }
}
~~~

~~~powershell
.\ReadPlate.cmd --demo del64 --style journal-style.json --out results/styled --brief --json
.\ReadPlate.cmd --verify results/styled --json
~~~

Supply at least one setting. The other allowed keys are `hp2`, `grey`, `grayscale`, `labels` and `depth_by_hp`. A style has an 8 KiB limit and excludes titles, paths, coordinates, sampling and analysis filters. For a single panel, the style overrides the preset or `--config`. Explicit panel options take precedence. Check the final width against the single-panel limit of 250 mm.

With `--compose`, colours, type and row settings apply to all jobs. Width and DPI apply to the entire plate. Height sets the default grid cell height. Explicit frames retain their own dimensions and must fit the selected width. Keep both files to reproduce the combination.

### Place panels in millimetres

Save the following as `layout.json`. A spans the page, B enlarges the centre of A using the same parent window and selection, and C shows an independent example.

~~~json
{
  "jobs": [
    {"demo": "del64"},
    {"demo": "del64", "zoom": "syn1:1121-1280"},
    {"demo": "del4"}
  ],
  "options": {
    "width_mm": 180,
    "frames": [
      {"x": 0, "y": 0, "width": 180, "height": 52},
      {"x": 0, "y": 52, "width": 110, "height": 58},
      {"x": 110, "y": 52, "width": 70, "height": 50}
    ]
  }
}
~~~

~~~powershell
.\ReadPlate.cmd --compose layout.json --style journal-style.json --out results/plate-free --json
.\ReadPlate.cmd --verify results/plate-free --json
~~~

Give one frame per job in letter order. The upper left of the page body is (0, 0), below any header. X increases to the right and Y downwards. Use nonnegative numbers in millimetres. Each frame must be at least 55 mm wide, 30–160 mm high and fit inside the plate width of 55–400 mm. Edges may touch. Overlapping frames stop composition. Remove `frames` to return to the grid. Page height follows the lowest frame and any header and legend. The raster pixel limit still applies.

Check `plate.json` for [print warnings](validation.md#check-the-printed-page) and read the [draft caption](manuscript.md#check-a-plate-caption) in `legend.txt`. A verified file can still contain text too small for the final column.

### Replay a Studio revision

Use **Compose → Save** in Desktop or **Save revision** in Local Studio. Keep the entire revision together, including `project.json`, `sources.local.json` and `checksums.json`. Preserve the original source files and any referenced local annotations. The CLI checks revision integrity and input metadata before rendering. A warning blocks automatic replay. Open the revision in the desktop app to inspect differences. CLI replay draws only the plate. Local Studio also restores any A/B views and approved export settings saved with it.

~~~powershell
$revision = Read-Host "Full path to project.json"
.\ReadPlate.cmd --compose "$revision" --out results/studio-replay --json
~~~

## Automate locally

### Read the JSON answer

For one figure, `--brief` implies `--json` and returns only `ok`, `out` and `summary` on success. The saved files are identical. Use `--json` alone for inspection, verification, plates, batches and special tracks.

`summary.sampling` gives the number of omitted patterns by type, up to three examples and the name of the full alert table. `details_truncated` means that only the highlights fit in the report. `incomplete` means an inventory limit was reached during screening. If `next_step` is `render_all`, reuse the same command with a new `--out` and replace both row limits with `--all-reads`. For `inspect_rows`, use Studio to check the omitted rows. For `narrow_window`, the parent exceeds 20,000 eligible rows. Choose a smaller parent window if appropriate. This can change the selection. Studio also limits inspection responses to 16 MiB. A null value means every eligible row is already included. The survey from `--inspect --region` uses its own settings, including split-read detection. Use the render summary to describe a figure.

Use `--json` on a run to return structured output on stdout. Check the process exit code, the `ok` field, warnings and any per-row errors. A failure gives a `code` and an `error` that names the option to correct without repeating its value.

| Field | Content |
|---|---|
| `ok` | `true` if the command succeeded |
| `out` | The output directory, for commands that write files |
| `summary` | For a panel, eligible and displayed counts, excluded alignments, target counts per group, warnings and a draft `caption` |
| `report` | Operation-specific details. A standard single render with `--json` includes the full saved report. `--brief` omits this field on success. |

`summary.target` gives five counts per group. `matching` adds exact deletions, near matches within `--tolerance` and joined segments that match the target. `other_deletion` has other boundaries, `no_deletion` is aligned across the interval (for another event, `other_inversion`, `no_inversion` and so on) and `undetermined` covers partial, complex, skipped and unanchored alignments. Together they equal `overlapping`. `summary.target.kind` names the event. An insertion has a `position` and a translocation has `breakpoints` in place of `interval`. The [counting rules](methods.md#structural-events) define each class. With several phase sets, or when tagged assignments mix known and missing PS values, the counts are given for `all` groups together, then for HP1 and HP2 of each block in `summary.target.phase_sets`. A block of a linked window also names its `contig`.

For an AI assistant, see [AI assistants](ai-assistants.md).

Keep logs private. Titles, coordinates, aliases and aggregates can be sensitive even in reports without read identifiers.

The desktop uses a local JSON Lines worker in WSL. Start it with `.venv/bin/python -u -m readplate --worker`. Send one UTF-8 object per line, each with a unique string or integer `id` and an `op`. The worker echoes the ID on progress messages and on the final response containing `ok`. A failed request includes `code` and `error`. Messages are in English by default. Set `READPLATE_LANG=fr` in the worker's environment for French.

~~~jsonl
{"id":1,"op":"inspect","bam":"examples/data/demo.bam"}
{"id":2,"op":"render","job":{"bam":"examples/data/demo.bam","settings":{"region":"syn1:1001-1360","deletion":"1157-1220"},"out":"results/worker-panel"}}
{"id":3,"op":"clear"}
~~~

`render` takes `out` inside `job`. Other operations take the destination at the request root. `compose` accepts `jobs` and `options` with actual source paths in place of the CLI's demo shorthand. `batch` takes `manifest` and optional `resume`, `digest_inputs` and `validate_only`. `special` takes `bam`, `region`, `fasta` for CRAM and optionally `mapq`, `min_ml` and `dpi`. `diagnose` runs the three synthetic checks.

For private row inspection, use the same worker session. After a successful `render`, send `op: "inspect_rows"` with a fresh request ID, the matching `job` and the returned `inspection_token` at the request root. This rescans the parent region. It can return up to 20,000 eligible alignments within a 16 MiB budget. Keep the transient response private and disable logging of request and response bodies. Use `inspect` for the contig list alone.

Requests run sequentially. Send `{"id":3,"op":"cancel"}` to cancel an active or queued request with that ID. `clear` drops cached session data. Close stdin to exit after pending work finishes.
