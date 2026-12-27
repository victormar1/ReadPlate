# Reproducing and checking a figure

ReadPlate counts eligible alignments, selects rows for display and draws those rows. Each step raises a different question.

| Question | Where to check |
| --- | --- |
| Can the browser do the analysis offline? | [Browser-only checks](#browser-only-checks) cover local files, downloads and project replay. |
| Did sampling leave out an event? | Compare [eligible and displayed rows](#compare-the-selected-and-eligible-rows) and read the [sampling alerts](#read-the-sampling-alerts). |
| Did a print change preserve the counts? | [Check a customized panel](#check-a-customized-panel) against the three original TSVs and the analysis. |
| Are the selected blocks in the right place? | Include SVG and inspect the [geometry checks](#what-export-checks-cover). |
| Do the saved files still match their reports? | [Verify the complete export](#verify-a-saved-export) against a trusted record. |
| How closely do the figures match independent counts? | [Replay the synthetic cases](#replay-the-synthetic-cases), [compare public DNA and RNA](#public-long-read-atlas) or examine the [HG002 benchmarks](#public-hg002-validation). |

## Browser-only checks

[ReadPlate Web](browser.md#try-it-offline) has its own decoder and renderer. You can test it with the network disconnected. Open the HTML directly, switch the synthetic `del64` example between 90 and 240 rows and compare the two **Depth TSV** downloads. They should be identical. Save a project before closing the tab, then reopen the HTML and use **Open files → Reopen a synthetic project**. On the [website](https://readplate.pubmatcher.fr/), the first button reads **Open your files**.

Our [Chrome tests](../CONTRIBUTING.md#browser-checks) use synthetic data. Python and Node.js prepare fixtures or automate the tests. The browser does the analysis and export.

| Check | Evidence |
| --- | --- |
| Local file, network disabled | The [offline workflow](../tests/web_offline.cjs) opens an indexed BAM, compares depth and sampling with the installed engine’s reference tables, exports a two-panel PDF, SVG and PNG, then checks that reopening the project reproduces the SVG. |
| Hosted navigation | The [site test](../tests/web_private.cjs) serves the two pages in a simulated HTTPS context, opens a local BAM and downloads the original offline HTML byte for byte. Opening the demo leaves the workspace intact. The browser requests only the two pages. |
| Indexed CRAM | The [CRAM workflow](../tests/web_cram.cjs) compares window fingerprints and depth against BAM for CRAM 2.1, 3.0 and 3.1, checks reference errors and exports a PDF directly from a local CRAM with Chrome offline. |
| Requests and storage | The [isolated browser test](../tests/web_private.cjs) allows the initial HTML request, checks for further network requests and inspects browser storage. **Save offline app** must reproduce the original HTML byte for byte. |
| Large indexed file | The optional [stress test](../tests/web_stress.cjs) checks BAI and CSI, 100,000 depth positions, acceptance of 20,000 records and rejection of 20,001 without partial results. |

These checks cover the tested application and browser. They cannot rule out workstation logging, extensions or synchronized downloads. [Web projects](browser.md#reproduce-the-result) check the recomputed window evidence. The [SVG geometry check](#what-export-checks-cover) and `--verify` below apply to the installed engine.

## Compare the selected and eligible rows

Render the 64 bp synthetic example in **Explore** on Desktop and choose **Inspect alignments**. Select a group and pin a row to inspect its endpoints, strand, CIGAR, MAPQ, HP, numeric PS when available and position in the figure. **Omitted** means that the row passed the filters but was left out of the drawing. The comparison view omits base substitutions. Use the reference-backed panel and count table for those.

In the default example, 78 of 120 eligible HP1 alignments match both deletion boundaries. The panel shows 32 matches among 45 HP1 rows. Four other HP1 alignments carry a 57 bp deletion at 1157–1213. None appears in the figure. [Find the omitted alignments](first-figure.md#find-the-omitted-57d).

Inspection rescans the parent window locally, including when you preview a linked detail. The preview and source metadata must still match. If they change, render again. Inspection stops above 20,000 eligible alignments or the 16 MiB response budget. Choose a smaller **parent** region if necessary. A linked zoom retains the parent selection. The inspection rows stay out of exported reports.

## Benchmark regional inspection

On Linux or in WSL, run `.venv/bin/python -B tools/benchmark_survey.py` from the project folder. It creates two temporary indexed BAMs, one with 8,000 reads clipped at the same end and one with a million primary alignments containing a mix of matches, deletions and insertions. The script times three fresh sessions per case without including fixture generation. It checks the full eligible count and the repeatability of each inspection report.

Compare the reported digests across builds before comparing times on the same machine. The times cover the regional survey only. Startup, figure export, split reads and long, complex alignments can have different costs.

## Read the sampling alerts

Use **Locate alert** in the alignment inspector to step through supporting rows. To check a pattern independently of alerts, choose **Find…**. Enter the first affected base for D or N, or the preceding base for I, then the operation length. The result counts matching rows across groups before and after sampling. This is an exact CIGAR search on the parent interval. It does not impose target anchors, compare inserted sequences or merge neighboring operations. The minimum insertion length still applies.

Open `analysis.sampling` in [report.json](../examples/del64/report.json) or in each entry of `panels.json`. ReadPlate compares alignments bearing the same CIGAR event in HP1, HP2 and unassigned groups separately. Each alignment counts once per distinct event.

When multiple phase sets occur, including a mixture of known and missing PS tags, look for the optional `ps` on a flag. A flag with `ps` describes one block and HP label. A flag without it uses the pooled group. The same event can appear at both levels. Two opposite changes within blocks can cancel in the pooled counts. Compare `analysis.target.by_ps` with `shown_by_ps` when available. [Worked regression cases](../tests/test_ps_sampling.py)

- D and N use full operation boundaries. I and terminal S use the anchor and length, plus the side for S. The default length thresholds are 5 bp for I and 30 bp for S.
- The generic comparison uses all eligible and displayed alignments in the parent window for that group. A named deletion gets its own comparison of **exact** matches with the target overlap and anchor rules.

| Report field | How to read it |
| --- | --- |
| `full / eligible` and `selected / shown` | Fraction carrying the event before and after display sampling. `delta_pp` gives the latter minus the former in percentage points, or null if no row is shown. |
| `reason = omitted` | No selected row carries the event. One or more eligible rows carried it in that group. A single supporting row is enough. |
| `reason = shift` | The absolute difference reaches 10 percentage points, inclusive, and the omission rule did not apply. |
| `flag_count`, `flag_count_by_hp`, `truncated` | Counts cover all detected alerts. The report lists up to 25. Named targets come first. Among other flags, recurrent omissions and proportion changes precede singleton omissions. |
| `omitted_count`, `singleton_count`, `omitted_by_kind` | Total checks that lost all support, how many had one supporting row, and omissions by type. The same alignment can contribute to several checks. |
| `incomplete` | At least one screen exceeded its budget. The pooled screen and the combined per-block screen each retain up to 4,096 distinct signatures. Explicit target counts are checked separately. |

The [single-panel table](../examples/del64/sampling.tsv) lists every detected alert. `hp` is the HP label (0 for unassigned). A blank `ps` indicates a pooled check. `start` and `end` are 1-based inclusive for D, N, split links (J), inversions (INV), duplications (DUP) and the target. A translocation (BND) gives the last base before each breakpoint. For I and S, `after` is the preceding base and `side` distinguishes clip ends. `length` is in bases. A blank `delta_pp` means no row was sampled in the denominator. The table covers the parent window. A plate keeps the per-panel report highlights. Save individual panels for their tables.

Thresholds, geometry and row sampling are separate checks. Insertions and soft clips below the configured length are outside the sampling screen. The audit checks row selection even when the corresponding marks are hidden. If an event matters, inspect all eligible rows, keep the preselected seed and report the full counts. Display fractions cannot establish an allele frequency.

## Check a customized panel

In Local Studio, save the original **Panel A** bundle and then [customize it](local-studio.md#customize-a-figure-before-export). Save the accepted preview in a second folder. For a command-line equivalent, follow the [135 mm recipe](cli.md#fit-a-journal-column).

1. Compare eligible, displayed and excluded counts and the target breakdown. In `del64` the wider print layout still shows 90 of 240 alignments, including 32 of 78 exact HP1 matches.
2. Compare `depth.tsv`, `mismatches.tsv` and `sampling.tsv` byte for byte. The engine checks these tables and the underlying counts before accepting an export preview. The illustrated 135 mm example preserves the original 118 alerts.
3. [Verify each complete folder](#verify-a-saved-export) against its own trusted report. Changing print size can change all three graphics and their hashes. Check the physical dimensions and legibility at final size.
4. Save the panel's own settings for replay. A plate revision can also preserve accepted A/B export settings. Keep the original files for hash verification.

## Check the printed page

Every plate includes `print_check` in `plate.json`. In Local Studio, expand **Print check** under the preview. Each issue identifies a panel or the whole page. `clear` means that these checks raised no issue. `review` asks for a visual check. Neither is a journal acceptance decision.

| Check | What to inspect |
| --- | --- |
| `small_text` | Text smaller than 5 pt at the requested size. `minimum_pt` lists the minimum measured size by panel and page. |
| `overlap`, `outside` | Estimated text boxes overlap by more than 0.5 pt in each direction or extend more than 0.25 pt outside a frame. Check labels, ticks and the legend. Font metrics on the submission system may differ. |
| `thin_rows`, `thin_gaps` | For PNG, nominal strokes below one pixel or a positive gap below half a pixel. Increase panel height or resolution. Check split segments separately. |
| `narrow_target`, `hidden_labels` | Check very narrow intervals and omitted labels in the panel warnings. A linked detail can show a small gap more clearly. |

[Work through a real print warning on synthetic data](first-plate.md#restore-the-missing-label). The default A–F plate passes file verification even though a badge is hidden on C.

Frame collisions block composition. Print warnings allow export after review. The [independent SVG audit](#what-export-checks-cover) checks the shared depth scale against the shortest read stack when panel heights differ.

The [engine tests](../tests/test_webengine.py) cover selection, filters, source changes and independent A/B settings. The [browser workflow](../tests/web_flow.cjs) exercises the preview and save controls.

## What export checks cover

When a regular alignment panel or plate includes SVG, ReadPlate reads the finished SVG and independently projects the selected rows into the plotted window. It checks each continuous aligned rectangle by HP and row, including its height and endpoints. Adjacent aligned operations share a rectangle. Real deletion gaps remain empty between blocks. The check also covers N bridges, projected soft clip endpoints, clipping rectangles, and the depth outline and filled areas, including stacked depth by HP. Depth uses all eligible alignments before sampling. Linked details retain their parent row positions, including blank rows. A mismatch stops the export before the staged files are published.

The check distinguishes dashed links between split segments (`split_links`) from segment end marks (`segment_ends`). These marks add no depth. For a linked partner window, check the geometry of both windows.

Find the evidence in `report.json → preflight.fidelity`, `plate.json → panels[i].fidelity` and `panels.json → [i].preflight.fidelity`. Each verified entry records the SHA-256 of the entire SVG, row and block counts, skips, projected clips, depth span and drawing tolerances in points. The default tolerance is 0.000003 pt. The horizontal check allows additional floating-point rounding at large reference coordinates. A plate exported without SVG records `not_checked` with reason `svg_not_requested`.

The reference for this check is the analysis in memory. Upstream alignment quality, variant calling, haplotype assignment, sampling representativeness, individual insertion and mismatch symbols, colour, text and obscuration by labels remain outside its scope. The separate additional tracks have their own counting rules. PDF and PNG receive file and dimension checks. Inspect every format at final size.

## Verify a saved export

Keep the complete, original export directory and a trusted copy of its reports. ReadPlate uses `report.json` for one panel or `plate.json` for a plate. It checks every requested PDF, SVG and PNG plus the accompanying files. These include the methods, panel settings and tables for one panel, or the legend, methods and per-panel reports for a plate. Use regular files in a directory containing a single export. Each JSON report has a 64 MiB input limit. From the project root, try the [synthetic example](../examples/del64).

~~~powershell
.\ReadPlate.cmd --verify examples\del64 --json
~~~

The command verifies the recorded SHA-256 digests and checks group counts, regions and depth spans. It requires no BAM or reference and exits nonzero on a mismatch. A matching result establishes consistency with those reports. It cannot authenticate coordinated replacement of a bundle and its reports. Matching a PDF or PNG digest does not assess the accuracy of its content. It cannot repeat the geometry check or establish which input produced the figure. To repeat the geometry check, render from the preserved inputs and recipe.

For this example, expect `ok: true`, `report.status` equal to `matched` and an empty `report.unverified_formats` list. The saved `preflight.fidelity.status` in `report.json` is `verified`, with 90 displayed rows, 201 aligned blocks and 360 depth positions. A plate exported without SVG can pass a digest check without a geometric audit. Keep artwork edits in a separate file. Even a formatting-only SVG change can alter the digest.

## Replay the synthetic cases

Run these commands from a [configured Linux or WSL checkout](installation.md#linux-engine). Choose a fresh output directory for the plate.

~~~bash
.venv/bin/python -m readplate --diagnose --json
.venv/bin/python -m readplate --verify examples/del64 --json
.venv/bin/python -m unittest discover -s tests -q
.venv/bin/python -m readplate --compose examples/plate.json --out results/verification --json
.venv/bin/python -m readplate --verify results/verification --json
~~~

Compare the six panels with the expected counts for the [synthetic plate](../examples/plate.json). F retains the parent selection from A. Its block count covers only the detail window.

| Panel | Window | Eligible | Displayed | Aligned blocks |
| --- | --- | ---: | ---: | ---: |
| A · 64 bp deletion | syn1:1001–1360 | 240 | 90 | 201 |
| B · 4 bp deletion | syn1:3001–3096 | 240 | 90 | 147 |
| C · Soft clips | syn1:5001–5420 | 240 | 100 | 166 |
| D · Without HP tags | syn1:5001–5420 | 240 | 90 | 151 |
| E · WhatsHap reassignment | syn1:1001–1360 | 240 | 90 | 201 |
| F · Linked detail of A | syn1:1121–1280 | 240 | 90 | 158 |

On Windows, run `.\tools\check.ps1` for the repository checks, engine suite, Qt workflows, diagnostic and TSV validation. The Qt workflows automate file selection while using the real WSL engine. The unsorted-BAM test intentionally triggers an htslib indexing error. Check the final test result and exit code.

| Check | Expected observation | Evidence |
| --- | --- | --- |
| Synthetic references | All five presets regenerate nine matching files each under the pinned environment | [Replay test](../tests/test_reference_panels.py) and [locked files](../examples.lock) |
| Drawing geometry | Proportional 87 bp and 5 bp gaps, a separate N bridge, partial reads, projected clips and 80% row height | [Coordinates extracted from the SVG](../tests/test_figure_fidelity.py) |
| Export-time verification | A shifted block, bridge, clip, depth trace or fill fails the check. A linked detail can legitimately contain blank rows. | [SVG audit tests](../tests/test_svg_audit.py) |
| Depth before sampling | The depth TSV and SVG trace agree with hand-derived per-position counts across 130 bases, including positions beyond the displayed reads | [Independent synthetic CIGAR fixture](../tests/test_figure_fidelity.py) |
| Sampling | In the 64 bp example, all four eligible HP1 rows carrying a 57 bp deletion are absent at seed 0 | [Example report](../examples/del64/report.json) and [sampling tests](../tests/test_inspection.py) |
| Split reads | Two records of one read restore the flanking depth and share a row. Microhomology, ambiguous names and filtered segments follow the [stated rules](methods.md#split-reads) | [Split read tests](../tests/test_split_reads.py) |
| Structural events | Reads simulated from a rearranged sequence give the expected junction, class and count per haplotype on both strands, for an inversion, a duplication, an insertion and a translocation | [Rearrangement tests](../tests/test_rearrangements.py) and [survey tests](../tests/test_links.py) |
| Gene models | The preferred transcript, strand, exons and lines agree with small GTF and GFF3 files | [Gene tests](../tests/test_genes.py) |
| Annotation and phase | A VCF alone leaves untagged reads grey. WhatsHap assigns groups in the separate phased example | [Phase tests](../tests/test_phasing.py) and [integration tests](../tests/test_plate.py) |
| File integrity | Exports have the requested dimensions, vector geometry and readable PNG data | [Export checks](../readplate/proof.py) and [negative tests](../tests/test_proof.py) |
| Local workflows | Project replay, cache invalidation, batch resume, cancellation and selective export | [Engine session](../tests/test_session.py) and [desktop workflows](../tests/studio_flow.py) |

The independent geometry test uses a separate synthetic BAM. The reference replay test catches changes to familiar exports, including incidental differences in fonts, compression or metadata. When bytes differ, inspect the reported filename, compare the numerical evidence and check the rendered result before considering a baseline update. Reproducing a simulation does not establish accuracy on an arbitrary biological sample.

## Public long-read atlas

The [illustrated atlas](../README.md#public-long-reads) tests whether the drawing reproduces alignments in public files. It covers **100 file–window pairs** in ten plates. The 18 entries in the target list span 17 distinct GRCh38 windows because two collections share the same 2,682 bp target. These purposefully chosen examples include low and high coverage, partial alignments, missing HP tags and zero exact matches.

| Input | Panels | Eligible | Shown | Depth positions | Aligned blocks | Insertion marks | N bridges |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1000 Genomes Vienna ONT · 8 targets × 10 samples | 80 | 2,452 | 2,366 | 326,340 | 58,156 | 1,063 | 0 |
| HG002 · 4 targets × 2 platforms | 8 | 677 | 580 | 44,640 | 4,950 | 116 | 0 |
| ENCODE K562 · 6 windows × 2 RNA replicates | 12 | 32,507 | 1,080 | 93,656 | 5,013 | 33 | 4,040 |
| **Total** | **100** | **35,636** | **4,026** | **464,636** | **68,119** | **1,212** | **4,040** |

Each alignment and reference position counts once per panel in which it occurs. The six-panel overview repeats selected examples. A separate four-panel comparison changes the supplementary alignment policy. Both are excluded from these totals.

### What was checked

1. **Inputs.** The online replay verifies 19 downloaded files, the chromosome 20 sequence, DNA anchors and reference alleles, HG002 benchmark intervals and GENCODE transcript spans. Both online and offline replays verify the ordered SAM record digests of all 14 extracted BAMs. Whole remote DNA archives are accessed by range and have no whole-file digest in this study.
2. **Rows.** A separate reader filters primary alignments at MAPQ ≥20, ranks them at seed 0, reconstructs the display caps and compares counts per HP group. It derives intervals from `pysam.get_blocks()` and checks each rectangle in the final SVG for group, row, height and both endpoints. It also checks the row and extent of each visible insertion mark of at least 5 bp and both endpoints of each clipped reference skip.
3. **Depth.** Every base in each full window is compared across summed aligned blocks, `samtools depth -aa -q 0 -Q 20 -g 0x600 -G 0x800`, the SVG outline and its fill. The integer counts must agree exactly. The SVG check allows rounding in point coordinates, capped at 0.001 depth units even at the 6,134× peak. Each panel has its own vertical scale.
4. **Outputs.** The replay verifies every complete export bundle and compares the rebuilt table byte for byte with the [100 recorded rows](https://github.com/victormar1/ReadPlate/blob/main/validation/atlas/results.tsv). The independent geometry checks operate on SVG. The PDFs are for visual inspection. Rendering and verification both use htslib for alignment decoding, so this cannot detect a shared decoding error.

### Reading the results

In the 80 Vienna panels, **49 had no exact match** to the target CIGAR operation. The targets come from a study-wide catalogue. They do not predict what each sample should contain. Insertions match on anchor and length alone. An exact boundary search can miss alternative placements, combinations of operations and split alignments. The denominator for `eligible` includes partial reads. For an anchored target analysis use the [target counting rules](methods.md).

Sampling raised **5,382 alerts across 18 panels**. An alert can concern any screened event in the panel. In the second RPS24 replicate, 90 of 6,201 eligible alignments were drawn. Of those 90 rows, 88 contained at least one reference skip and produced 112 bridges. These quantities describe different things. No isoform assignment or variant calling was performed.

In the [split-read comparison](https://github.com/victormar1/ReadPlate/blob/main/validation/atlas/split.pdf), the archived panel D shows ten links. Since 0.4.0, replaying D retains those ten links and adds one between parts of a read. The check distinguishes **eleven dashed links** and **six segment ends** in the replay. Peak depth remains 45×. The replay also checks depth with supplementary records included. These checks confirm how the selected records were drawn. Whether those segments belong together depends on the [split-read rules](methods.md#split-reads). See the [archived results and replay notes](https://github.com/victormar1/ReadPlate/blob/main/validation/atlas/README.md).

[Replay the atlas outside the checkout](https://github.com/victormar1/ReadPlate/tree/main/validation/atlas#replay-the-atlas) · [Citations and reuse terms](https://github.com/victormar1/ReadPlate/tree/main/validation/atlas#sources-and-reuse)

## Public HG002 validation

Both benchmarks use public Oxford Nanopore and PacBio HiFi alignments from HG002 on GRCh38 chromosome 20. They assess how faithfully a figure represents the input alignments. They cannot establish genotype, phase or genome-wide performance.

**Four illustrated windows.** In the [eight-panel comparison](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002), 500 of 511 eligible rows appeared at the default caps. All 1,541 sampled blocks and 1,593 full-view blocks matched the BAM-derived expectations. Depth matched `samtools depth` at all 3,958 positions across both platforms. At the 101 bp benchmark deletion, neither BAM contained a qualifying alignment with that exact CIGAR gap.

**100 windows at three display settings.** The [expanded benchmark](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002/expanded) checked blocks and insertion markers in 600 SVGs. This independent check includes insertion marks beyond the routine export audit. Depth agreed with `samtools depth` at all 47,480 positions counted across the two platforms, once per window and platform.

| View, seed 0 | Displayed rows | Aligned blocks | Insertion marks | Panels retaining an exact match |
| --- | ---: | ---: | ---: | ---: |
| Default | 12,172 | 22,982 | 4,643 | 167 / 167 |
| All eligible rows | 12,362 | 23,413 | 4,717 | 167 / 167 |
| 12 per group | 4,882 | 8,971 | 1,904 | 164 / 167 |

The denominator includes only the 167 of 200 locus–platform pairs with an exact CIGAR match before sampling. At 12 rows per group, three panels lost their last exact match. All three losses triggered omission alerts, including the two insertions supported by a single row each. A complete depth trace can therefore accompany a figure that omits an event. Across the whole window, independent checks also recovered all 112 missing insertion and deletion patterns at the default caps, 108 of them supported by just one alignment in the corresponding HP group. These counts include events away from the target.

These are recorded benchmark results. To check a specific build, follow the [four-window replay](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002#replay-outside-the-checkout) and [100-window replay](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002/expanded#replay-outside-the-checkout) from a repository checkout. Both require a separate workspace. See the [source datasets and reuse terms](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002#sources-and-reuse). The built-in demos and automated tests use synthetic data.

## Inspect the plate at final size

1. Open `plate.pdf` at the intended print dimensions. Check the 4 bp deletion in B and verify that the boundary variation in A is still visible in F. A linked zoom preserves row order, including rows with no aligned bases inside the detail.
2. Compare the soft clip projections in C with the unassigned reads in D. Confirm that the legend and the shared depth scale can be read at the final size.
3. Check `panels.json` for eligible and displayed counts, phase method, phase-set warnings, read filters and export checks. Compare with `legend.txt` and `methods.txt`. Inspect the SVG in the editor used for submission because text metrics can change.
4. Save the original exports alongside any manually edited version. Document changes to typography, composition or labels.

## Keep a reproducible record

- Record the software tag, `git rev-parse HEAD`, any uncommitted changes, the reference assembly and the versions from `--diagnose --json`. Retain the matching dependency locks.
- Preserve the original inputs and their indexes privately. Record content digests when exact identity matters. A batch supports `--digest-inputs`. A saved revision uses source size and modification time by default.
- Keep the recipe, settings, original full reports and methods. Choose the sampling seed before inspection. Document exclusions, anchor and tolerance, and whether the target also contributed to haplotagging.
- Save the entire revision directory to replay a Studio project. `project.json` references aliases. `sources.local.json` holds private paths and any sample names. `checksums.json` covers revision files. Preserve any required local annotations.
- Reopen a revision with **Open** or [replay it from the CLI](cli.md). If an integrity check fails, investigate before rebuilding. Match regions and source identities before comparing panels by position.

Use [CITATION.cff](../CITATION.cff) for the tagged release. Include the methodological details needed to reproduce the figure under the applicable data-sharing arrangements.
