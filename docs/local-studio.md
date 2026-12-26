# Local Studio

[Guide en français](prise-en-main.md) · [Install on Windows](installation.md) · [First figure](first-figure.md) · [Desktop](../Guide.txt) · [Counting rules](methods.md) · [Prepare a manuscript](manuscript.md)

Double-click **ReadPlate Studio.cmd** in the installed application. Keep the companion window and the original browser tab open. English is the default. Choose **Français** to switch the interface in place. Error messages follow the chosen language. The engine reports and methods stay in English.

The browser controls a local engine. The file picker selects files on this computer. The separate [synthetic demo](web-studio.md) can only use its built-in examples.

## First run in five steps

1. On **Home**, click **Run example**. This renders the 64 bp synthetic deletion from the BAM. Allow time for WSL on the first run.
2. In **Explore**, check **240** eligible, **90** displayed and **150** omitted. The blue HP1 rows give 78 exact matches among 120 target overlaps. Of the 45 displayed HP1 overlaps, 32 are exact. The 13 other blue alignments have different endpoints.
   Select **Show all reads** to draw all 240 eligible alignments. Check the row spacing, then choose **Restore row limits**. The original 90 rows return. If the panel exceeds the [full display limits](cli.md#show-every-eligible-row), use **Inspect all reads** to explore the omitted rows.
3. In **Sampling alerts**, find `57D` at 1157–1213. Click **Inspect**. **Next** steps through four omitted alignments. Reset the search and look for `57N` at the same first base. There are no matches.
4. Choose **Back to locus**. The same 90 rows and the same zoom remain. A different display seed requires a new render.
5. In **Export**, click **Save verified bundle**. Pick a private parent folder. ReadPlate creates a new subfolder. Keep the nine original files together and [verify them independently](validation.md#verify-a-saved-export).

## Open a local BAM or CRAM

Use **Open BAM or CRAM** on Home or **Edit panel** in Explore. The native picker may open behind the browser. Choose a local coordinate-sorted, single-sample BAM or CRAM. For CRAM, select the original local FASTA. Keep the matching CRAI beside the alignment file. Avoid network paths and redirected folders. A missing index is built in temporary storage.

| Control | How to use it |
| --- | --- |
| Contigs | Read the BAM or CRAM header without a FASTA. Choosing a contig starts at base 1. Adjust both endpoints for your locus. |
| Region | Use `contig:start-end`, 1-based inclusive, up to 100,000 bp. The optional target deletion uses `start-end` within that window. |
| Structural events, linked window and genes | Mark an inversion, a tandem duplication, an insertion or a translocation instead of a deletion, and draw a second window with the same reads. See [structural events](methods.md#structural-events). |
| FASTA, BED, GTF / GFF3, VCF | Match the reference assembly. FASTA supports mismatch display. BED3/4 uses 0-based half-open intervals. A GTF or GFF3 draws one transcript per gene. Adding a VCF can annotate sites without assigning phase. |
| Phasing | Use existing HP tags or explicitly choose WhatsHap with a matching reference and phased VCF. Reassignment uses a working copy. Check sample and phase-block warnings. |
| Eligibility and phasing | Set MAPQ, duplicate and quality filters, flank length, tolerance, probes and display limits. **Join split reads** puts the segments of each read on one row and counts it once. See [eligibility and sampling](methods.md) and [split reads](methods.md#split-reads). |
| Events and mismatches | Set alternate count, fraction and base quality thresholds, and control insertion and clip markers. |
| Size, colours and depth | Set physical dimensions, DPI, text, row fill, palette and coverage scale. The standard fill is 0.8. |
| Linked detail | Enter a smaller region in the same interval. The engine retains the selection and order of the parent. A new independent selection requires changing Region and clearing the detail field. |

Press **Ctrl+Enter** to apply settings. The editor holds a draft until you apply it. Closing it discards those edits. A failed or cancelled render keeps both the draft and the current figure. If a source changes, Studio withdraws the results that used it. Choose **Reopen the last settings** in Explore, then render again before inspecting or exporting.

## Inspect without changing the sample

- Use **+**, **−** and **0** in Explore to magnify or fit the engine SVG. Hover for full alignment depth. Click a displayed row to inspect it. Zoom changes the viewport only.
- **Evidence** rescans the parent interval when needed. Filter by operation, position, HP or display status. Use **Previous**, **Next** or the arrow keys. The inspection strip uses recorded alignment geometry. It omits substitutions and never enters the export.
- A CIGAR search without a position matches an entire operation, such as `57D`. With a position, D and N use the first affected base. For I and S, enter the boundary after a base. The position filter uses the audited events, including the configured minimum lengths for insertions and clips. Studio flags a malformed search instead of reporting zero matches.
- A gap indicates D. A thin bridge indicates N. A dashed bridge links the segments of a split read. A dark end continues in another segment. Dotted extensions project unaligned sequence. A target overlap count can differ from a window total. An em dash means there is no denominator.
- A rescan above 20,000 rows or 16 MiB fails without returning a partial list. Narrow the parent interval. A linked zoom keeps its original parent.

## Compare two panels

**Compare** keeps the active panel as A. Configure B with another BAM or CRAM, or a different phasing mode for the same file. Both tracks need the same parent interval, linked detail, panel width and matching reference FASTA. When reference files differ, ReadPlate checks their bytes. Check assembly provenance yourself. Depth scales are independent. Compare the reported counts for each track. Vertical neighbours and HP labels across inputs do not establish correspondence. Evidence always refers to A.

## Design a plate

[Try the A–F walkthrough](first-plate.md) to compare a 46 mm panel with a 55 mm panel and check which counts should stay the same.

1. Choose **Studio → A–F example** or add a panel from Explore. If you have already customized A or B in Export, select that version and choose **Add this version to plate**. This adds a copy. Existing panels keep their settings.
2. Choose **Style all panels**. The values shown initially come from the first panel. Each change applies that field to every panel. When styles differ, **Use A throughout** copies the visual settings of the first plate panel across the plate. It preserves titles, coordinates, alignment filters, phasing, row limits and seed.
3. Set the total print width, resolution, type size and **Row fill**. The engine updates the SVG after a short pause. Wait for **Verified preview**. A failed change keeps the previous proof visible. The current draft cannot be exported until rendering succeeds. **Reset changes** restores the settings from when you entered the designer.
4. Choose **Save style** to download `ReadPlate-style.json`. **Load style** accepts this file in another plate or in **Export → Customize figure**. A standalone panel needs **Update preview** after loading. The [portable style](cli.md#reuse-a-print-style) excludes titles, genomic intervals and source paths. Keep patient details out of its filename.
5. Switch to **Layout → Free layout**. Select a frame, drag it or resize its lower right corner. For an exact position, type X, Y, width and height in millimetres. X and Y start at the upper left of the page body, below the automatic header. Use **Left**, **Centre**, **Right**, **Full width** or **Below previous** to align the selected frame. Frames may touch. Overlaps stop composition.
6. For example, start with one 180 mm panel, add a linked detail and set its width to 110 mm. Choose **Below previous** and then **Right**. The detail uses the original parent interval and filters. Editing either job independently later can change its selection. Keep the two scientific settings identical. Returning to **Grid** replaces free positions with equal cells.
7. Check the unobstructed SVG below the layout diagram. Open [Print check](validation.md#check-the-printed-page) and **Manuscript caption**. **Back to plate** returns to the job list. If the preview was pending, choose **Compose plate** to finish it.

## Save and reopen a plate

1. Choose **Add to plate** or **Linked detail** in Explore. Alternatively, start with **A–F example** in Studio. The latter runs WhatsHap and creates the linked F panel.
2. Drag rows or use **Move up** and **Move down**. Edit settings with the pencil. **Open in Explore** renders an individual job. Choose the number of columns, width, panel height, depth policy and legend.
3. **Compose plate** checks the layout. After changing a job or layout, compose again. Until then the previous version stays in view, but you cannot save or export it. Check text size, axis limits, omission warnings and the final PDF at print size.
4. Choose **Save revision**. When A or B is open, **Include open tracks and verified export settings** saves their source bindings and accepted customizations with the plate. Clear it to save only the plate. Finish pending edits first. The resulting directory contains private paths and checksums. Treat the whole directory as confidential. Preserve the source data and indexes in place.
5. Choose **Open revision** and select its `project.json`. Studio checks integrity, restores any saved A/B views and approved export settings, and recomposes. The CLI replays the plate. Desktop can reopen the plate and retain free positions for an unchanged panel count. Edit free positions in Local Studio. Use [Desktop](../Guide.txt) for an explicit working copy if a source changed. For [CLI replay](cli.md), use the project file from the revision.

## What to save

| Goal | Command | What it preserves |
| --- | --- | --- |
| Verify or reproduce the current panel | In **Export**, choose **Panel A** or **Track B**, then **Save verified bundle** | The three figures and six companion files from the last accepted preview. Save a bundle for each customized track. |
| Send only the requested artwork | **Export → Save selection** | Selected article formats and the applicable legend. Retain the complete bundle separately for verification. |
| Check the entire composed plate | **Export → Plate → Save verified bundle** | Plate artwork, layout report, panel reports, methods and legend. Keep single-panel bundles for the three per-panel tables. |
| Reopen and edit a multi-panel project | **Studio → Save revision** | Plate jobs, layout, optional A/B views with verified print settings, private bindings and checksums. Keep the original panel bundles for byte-level verification. |

A private revision may reveal the original file paths. Inspect even selected article files for identifiers. To [verify a bundle](validation.md#verify-a-saved-export), substitute the actual new folder that contains `report.json` or `plate.json`.

~~~powershell
.\ReadPlate.cmd --verify "results/journal" --json
~~~

## Customize a figure before export

1. In **Export**, select **Panel A** or **Track B** and choose **Customize figure**. Each track keeps its own export copy. To change a multi-panel layout, use **Studio** and compose the plate again.
2. Choose **90**, **135** or **180 mm** to set the width only. For a worked example, use **135 mm** wide, **52 mm** high and **600 dpi**, with **Row fill** at **85%** and text on **Auto**. You can also adjust the palette, labels and depth by haplotype. Use a short title without identifying details.
3. Choose **Update preview** or press **Ctrl+Enter**. While changes are pending, the left side shows the last verified figure. If the new settings fail or you cancel, the previous preview stays available. **Discard pending edits** returns to that version.
4. Inspect the new SVG and warnings. **2×** enlarges the view only. The footer gives the physical dimensions and actual PNG pixel count. Choose **Back to export** and save the complete bundle or the selected article files.

**Check the proof.** The limits are 55–250 mm wide, 30–160 mm high, 150–1,200 dpi and 45 million pixels per panel. If the combination exceeds the pixel limit, reduce the PNG resolution or dimensions. Type can be set to 4–12 pt. Row fill ranges from 20% to 100%, with 80% as the default. Where independent phase sets prevent a group comparison, check the warning and use total depth.

The engine reuses the analysis when it is still in memory. It checks the counts and the depth, mismatch and sampling tables against the source before accepting a new preview. The SVG you save is the engine file shown on screen. The PDF, PNG, methods and settings come from that same render. [Replay the saved settings from the CLI](cli.md#fit-a-journal-column).

**Restore original figure** returns to the source panel. Explore, Evidence, Compare and the composed plate retain their own settings. Replacing B clears B's export copy. Replacing A also retires the comparison, so save both customized bundles first. Use **Add this version to plate** or [edit the plate style](#design-a-plate) to transfer settings explicitly.

## Stop, recover or switch interfaces

Use **Alt+1** through **Alt+6** to switch between Home, Explore, Evidence, Compare, Studio and Export. The number row works without **Shift** on AZERTY keyboards. **Quick guide** includes **Clear workspace**. Clearing discards the session's active bindings and unsaved work. Saved exports and revisions remain.

Closing or reloading the tab ends access. The browser asks for confirmation if the editor, the plate or a panel holds unsaved work. The companion accepts a single launch, expires an unused launch after 90 seconds and closes after 30 minutes without activity. Typing, clicking and scrolling in the tab count as activity. Moving the pointer does not. A warning appears five minutes before the session closes. Choose **Keep working** to continue. Prefer **End session**. Studio stops an engine that does not answer within six seconds of a cancellation. The next render starts a new one. If the browser exits unexpectedly, press **Ctrl+C** in the companion window or close that window. Each route deletes the rendered working files. After a crash, the next start deletes them, as described in [data handling](../SECURITY.md#local-studio-sessions).

If the local browser is restricted, use **ReadPlate.cmd** to start Desktop. It also provides batch management, annotation lookup and specialist tracks. No installation of a hosted service is required.
