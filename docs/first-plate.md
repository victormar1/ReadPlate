# Your first six-panel plate

Use one [synthetic recipe](../examples/plate.json) to see how a figure can pass file verification and still need a layout change. You will make two versions of the same plate and keep the read selection fixed.

[Install the engine](installation.md) · [First single panel](first-figure.md) · [Guide en français](prise-en-main.md#contrôler-la-planche-exemple)

## Render the original

On Windows, open **ReadPlate Studio.cmd**, choose **Studio → A–F example** and compose the plate. Use the grid with two columns, a width of 180 mm, a panel height of 46 mm, 600 dpi, shared depth and a legend. Expand **Print check** and **Manuscript caption**. Use **Export plate** to save the complete result.

For the same exercise from the command line, run the following from the installed ReadPlate folder. On Linux or in WSL, replace `.\ReadPlate.cmd` with `.venv/bin/python -m readplate`. Choose fresh output folders.

~~~powershell
.\ReadPlate.cmd --compose examples/plate.json --out results/plate-A-F --json
.\ReadPlate.cmd --verify results/plate-A-F --json
~~~

Open `plate.pdf` at the intended print size. In the verification output, expect `report.status` to be `matched`, `report.unverified_formats` to be empty and `report.panels` to contain six entries. The files agree with the saved reports.

| Panels | What to check in the artwork | What to check in the reports |
| --- | --- | --- |
| A and B | A 64 bp gap and a 4 bp gap occupy different fractions of their windows. Read the axes before comparing gap widths. | Each panel draws 90 of 240 eligible alignments. In A, 78 of 120 HP1 overlaps have the exact boundaries. |
| C and D | C has dotted clip projections. D has grey rows even with a VCF track. | C displays 100 rows. D displays 90. A variant annotation alone does not assign phase. |
| E | HP colours come from an explicit WhatsHap run on synthetic data. | Check the assignment method in `panels.json` before comparing with A. |
| F | The detail enlarges bases 1121–1280 while retaining A's row order. | F has 158 aligned blocks versus 201 in A. The caption uses the parent window's target counts. Do not count F as another observation. |

[Full expected counts](validation.md#replay-the-synthetic-cases) · [How to check the caption](manuscript.md#check-a-plate-caption)

## Restore the missing label

With the locked v0.6.0 engine, `plate.json` reports `print_check.status` as `review`. Look for `hidden_labels` in panel C, then check `panels[2].omitted_badges`. The renderer left out the `Unph.` badge to avoid a collision. Those unassigned rows still contribute to the figure.

In Studio, keep the grid and increase **panel height** from 46 to **55 mm**. Compose again and save separately. For the CLI, save the following as `taller.json` in the working folder.

~~~json
{
  "schema": "readplate.style.v1",
  "settings": { "height_mm": 55 }
}
~~~

~~~powershell
.\ReadPlate.cmd --compose examples/plate.json --style taller.json --out results/plate-taller --json
.\ReadPlate.cmd --verify results/plate-taller --json
~~~

The style sets the height of each panel in the grid. The page stays 180 mm wide and grows to about 183 mm tall. Check your journal's height limit. In the taller export, look for the restored badge on C, an empty `omitted_badges` list and `print_check.status` equal to `clear`. Review the PDF yourself even when this check passes.

Compare `available`, `shown` and `analysis` for each entry of the two `panels.json` files. They should agree. The artwork and its hashes change with the layout. If a warning remains, follow the [print checks](validation.md#check-the-printed-page) and inspect the affected label. Keep the filters and seed fixed.

## Keep the evidence

Keep each folder's seven files together. The three graphics are `plate.pdf`, `plate.svg` and `plate.png`. The other four files are `plate.json`, `panels.json`, `legend.txt` and `methods.txt`. Save the input recipe and style alongside the folders for replay. A generated `plate.json` describes the output. Pass the original recipe to `--compose`.

For an editable Studio session, [save a private revision](local-studio.md#save-and-reopen-a-plate) as well. Review the draft caption, source permissions and [data handling guidance](../SECURITY.md) before sharing any artwork.
