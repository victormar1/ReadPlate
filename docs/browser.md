# ReadPlate Web

**Analyze an indexed BAM or CRAM and export a figure entirely in your browser.** [Open ReadPlate Web](https://readplate.pubmatcher.fr/) or [download the standalone HTML](#get-the-file). The same analysis code, CRAM decoder, fonts and two synthetic BAMs are included in both versions.

[Input checklist](#choose-the-files) · [Try it offline](#try-it-offline) · [Export and replay](#reproduce-the-result) · [Limits](#evidence-and-limits)

## Use the website

The [website](https://readplate.pubmatcher.fr/) opens on a synthetic BAM. Choose **Open your files** to select [local files](#choose-the-files). The browser reads the indexed window, analyzes it and creates the downloads on your computer. **Try the demo** opens [five precomputed examples](https://readplate.pubmatcher.fr/demo.html) in a separate tab so the current workspace stays open.

The host and its proxy can see page requests. The application does not send them the files, regions, results or settings you enter. Keep identifiers out of URLs. For sensitive data, use an approved, verified offline copy and follow your institution’s [data handling rules](../SECURITY.md#standalone-web-application).

## Get the file

Choose **Save offline app** on the website, or download [ReadPlate-Web-0.6.0.html](https://github.com/victormar1/ReadPlate/releases/download/v0.6.0/ReadPlate-Web-0.6.0.html) and its [SHA-256 checksum](https://github.com/victormar1/ReadPlate/releases/download/v0.6.0/ReadPlate-Web-0.6.0.html.sha256) from [the release](https://github.com/victormar1/ReadPlate/releases/tag/v0.6.0). Both methods give you the same standalone application, without the open session or website links. You can also [build it from source](#build-from-source).

Use a recent version of Chrome on a desktop or laptop, as in our automated tests. For sensitive work, use an approved offline workstation. The app needs only the HTML at run time.

Before opening a downloaded copy, compare its SHA-256 with the value supplied by the release or your administrator through a trusted channel. Run one of these commands in the download folder. If the values differ, stop and check the file’s source.

| System | Command |
| --- | --- |
| Windows PowerShell | `Get-FileHash .\ReadPlate-Web-0.6.0.html -Algorithm SHA256` |
| Linux | `sha256sum ReadPlate-Web-0.6.0.html` |
| macOS | `shasum -a 256 ReadPlate-Web-0.6.0.html` |

## Which version am I using?

| What you opened | Where the analysis happens |
| --- | --- |
| [Website](https://readplate.pubmatcher.fr/) with **Open your files**, or `ReadPlate-Web-0.6.0.html` with **Open files** | The browser reads the selected local files, calculates depth and sampling alerts, draws the figure and creates the downloads. |
| [Public demo](https://readplate.pubmatcher.fr/demo.html) or `docs/demo.html` | Five examples use precomputed results. [Demo guide](web-studio.md) |
| [Local Studio](local-studio.md) launched by `ReadPlate Studio.cmd` | The browser controls the installed engine on Windows through WSL. Choose it for WhatsHap, linked details, full plate editing and verified export bundles. |

## Try it offline

1. Disconnect from the network and open the HTML file from disk. The first example runs from the embedded BAM each time. **Explore** shows 90 of 240 eligible alignments.
2. Under **Sampling alerts**, choose **Browse all**, filter for `57D` and select the result. In **Evidence**, four supporting alignments are marked **Omitted**. Select **Back to locus → All rows**. The drawing expands to 240 rows and the depth trace stays the same.
3. Choose **Restore limits**. Select **Export → Vector PDF** or **Editable SVG**. Save **Sampling TSV** and **Methods + captions** to keep the counts with the figure.
4. Save **Project JSON** to replay the analysis. **On this device → Save offline app** saves a fresh copy of the application without the open session. Your project and downloads can still contain sensitive information.

[How we test offline use](validation.md#browser-only-checks) · [Data handling](../SECURITY.md#standalone-web-application)

## Choose the files

| Alignment | Required companion files | Example selection |
|---|---|---|
| BAM | BAI or CSI. For base differences add an uncompressed FASTA and FAI. | `reads.bam`, `reads.bam.bai` |
| CRAM | CRAI and the original uncompressed reference FASTA with its FAI. | `reads.cram`, `reads.cram.crai`, `ref.fa`, `ref.fa.fai` |

Select the files together or add them in separate passes. **Read header** becomes available when the required types are present. The browser reads the supplied CRAI and decodes the overlapping CRAM slices on the device. It never follows a reference URL from the header and creates no intermediate BAM. Keep the four files available for project replay.

If the reference check fails, confirm that you selected the original assembly, sequence and matching FASTA index. For a file access error, reopen local copies in a recent Chrome or Edge. If an index appears older than the alignment file, verify its origin before continuing.

## Make a figure

1. Keep the application and your files in approved local folders. Opening a new dataset replaces the current workspace. [Save a project](#reproduce-the-result) first if needed.
2. Select **Open your files** on the website or **Open files** in the standalone HTML. Choose a single-sample, coordinate-sorted alignment file and its companion files from the [input table](#choose-the-files). Optional BED3/4 and VCF tracks accept plain UTF-8 or gzip text. Select **Read header**. Check the contigs, assembly and index provenance. A matching contig length cannot establish assembly identity.
3. Enter a region such as `syn1:1001-1360` and, optionally, a target deletion such as `1157-1220`. Both ends are included and the first base is 1. BED starts at 0 and excludes its right endpoint. Select **Analyze window**.
4. Use **Observed deletions** for up to ten recurring D operations inside the current window. Selecting one fills the target field. Apply it with **Analyze window**. A CIGAR event can reflect noise or a different placement. It does not establish a variant or a genotype.
5. Check full counts, exclusions, warnings and **Evidence** before interpreting the figure. The target denominator is the number of eligible alignments overlapping the target in that group. In Evidence or Sampling alerts, enter a complete operation such as `57D` to match that length exactly. **All rows** uses the same filters. Moving or zooming reanalyzes the interval and can change which reads appear. Changes to filters require **Analyze window** or **Discard edits** before you can export. A failed or cancelled analysis leaves the previous figure in place.
6. **Add to plate** saves the analyzed window as a panel. **Studio** edits titles, order, column count and print width. Use **Explore** to analyze more windows from the same files. Inspect **Export** at the final print size and save the desired formats.

## Reproduce the result

Choose **Project JSON** to reopen a set of up to eight panels in Web. Choose **CLI settings** to take the active panel to the installed engine. The download from the [synthetic demo](web-studio.md#build-a-demo-plate) is a separate format.

- **Export → Project JSON** stores settings, titles, input roles and result fingerprints. Select the JSON with the original inputs to replay it in the same version. Use **Reopen a synthetic project** for built-in examples. All panels must reproduce before they replace the open workspace. A fingerprint covers the window evidence, derived marks, exclusions and reference slice. A separate checksum detects accidental edits to the project, even if they leave the counts unchanged. Older projects without this checksum require confirmation. Check their settings manually. Neither check authenticates a project or proves that the entire alignment file is unchanged.
- **Explore → CLI settings** exports a single analysis preset. To use the same CRAM in the installed CLI, run `--config settings.json --cram reads.cram --fasta reference.fa` with your own paths and a fresh output directory. Recheck sampling if the original CRAM omitted read names. For the first synthetic example, use the following command and choose a new output directory.

~~~powershell
.\ReadPlate.cmd --config "ReadPlate-settings.json" --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/web-replay --brief --json
.\ReadPlate.cmd --verify results/web-replay --json
~~~

The CLI and browser have independent renderers. Compare counts and events across the two renderers. Image hashes can differ. Only the installed engine produces bundles for `--verify`. Save the original inputs, Web version and methods with each analysis. Treat all outputs as sensitive, including project files, which contain genomic coordinates.

## Evidence and limits

- The browser reads indexed BGZF blocks by local file slices. It needs a valid index and does not create one. Older index timestamps trigger a warning. The reader rejects missing BGZF end markers, offsets beyond the BAM and inconsistent record boundaries encountered while reading. A wrong or stale index can still give plausible results. Confirm its origin before drawing conclusions.
- CRAM 2.1, 3.0 and 3.1 use [@gmod/cram](https://github.com/GMOD/cram-js) with embedded WebAssembly codecs. The reader checks the EOF marker, selected index entries, available block checksums and the slice reference digest where present. It also compares embedded reference bases to the supplied FASTA. The Web app requires a local FASTA and FAI even for embedded references. Some slices have no reference checksum. A matching length alone cannot establish reference identity. Missing original read names may change deterministic sampling compared with another encoding. D, N, clipping and insertion positions follow reconstructed CIGARs. CRAM does not preserve the original distinction between M, = and X.
- Use a plain or gzip CRAI up to 32 MiB (64 MiB expanded). The decoder limits a query to 512 slices and 192 MiB of indexed slice data. A reference request is limited to 8 MiB and the decoder has a 64 MiB reference budget. A single large slice can exceed a limit even for a short visible window.
- The [counting rules](methods.md) cover eligibility, anchor and tolerance settings, the MAPQ 20 default, depth before sampling, SHA-256 selection and the 45-row default for each HP label. Web uses HP tags already present in the alignment file. Its PS numbers are window-local aliases in first-observed order. Do not compare HP or PS numbers across blocks or panels. Missing tags remain unassigned. VCF provides annotations only.
- **Evidence** includes omitted rows. The sampling table contains omissions and shifts of at least 10 percentage points, including separate checks within phase sets when applicable. Counts describe alignments and individual checks can overlap. A 4,096-signature inventory limit can make the audit incomplete. Heed warnings.
- Current bounds are 100,000 bp and 20,000 fetched records per window. Full display accepts 500 rows per HP and 1,000 unassigned rows. Up to eight panels share one dataset. The BAM parser caps index size and compressed bytes per fetch at 256 MiB each. Memory limits also apply. Narrow the window or use the installed CLI if necessary.
- FASTA must be uncompressed with a matching FAI. The reader checks the contig header within 64 KiB of the indexed offset, line width and contig end. BED and VCF text each have a 16 MiB limit before and after decompression, with up to 200 overlapping annotations per track. Use a matching small regional track. VCF records with a missing ALT (`.`) do not add a mark. Check the figure for counts of omitted labels and overlapping marks. Long labels can be shortened.
- PDF and SVG share vector geometry. PDF uses standard, unembedded Helvetica and supports Windows-1252 text. Use SVG for other scripts. PNG is rendered at 300 or 600 dpi, with a 45 megapixel limit. For dense coverage the drawing preserves column extremes while the depth TSV keeps each position.
- **Studio** and **Export** flag a target narrower than two PNG pixels, subpixel gaps or base spans, and row spacing below one pixel. The methods and report include these warnings. Check the vector file at high magnification or draw a narrower window. The warnings cannot predict every collision or a journal's final downsampling.
- Use [Local Studio](local-studio.md) or the [CLI](cli.md) for WhatsHap, joins across supplementary alignments, or missing index creation in working storage. Use the CLI for resumable batches.
- Browser support requires a secure context, Web Crypto, Web Workers, DecompressionStream and local File access. CRAM decoding also needs WebAssembly SIMD. The automated workflow covers desktop Chrome. For a local HTML file, the page reads the requested byte ranges asynchronously and transfers them to a disposable worker. This allows indexed reads on browsers that restrict access to files from workers. When hosted, the worker reads the selected files directly.
- The [optional stress test](../CONTRIBUTING.md#browser-checks) uses a synthetic BAM larger than the per-window read budget. Test the browser and input sizes you plan to use before relying on the output. A WebKit automation run does not establish support for Safari or iOS.

## Build from source

This section is for the person preparing the HTML. Use the [source](installation.md#get-the-source) of the intended version, Python 3.10 or later, Node.js 22 and npm on the build machine. The first build with `--install` fetches the packages pinned by [browser.lock](../browser.lock) into `.runtime/` with installation scripts disabled. Later builds can omit `--install` and run offline. The HTML embeds the local decoder, codecs and [notices](cram-notices.md).

On Windows run these commands from the repository root.

~~~powershell
py -3.13 -B tools/build_web.py --install
Get-FileHash dist/ReadPlate-Web-0.6.0.html -Algorithm SHA256
Start-Process dist/ReadPlate-Web-0.6.0.html
~~~

On Linux use `python3 -B tools/build_web.py --install` and `(cd dist && sha256sum -c ReadPlate-Web-0.6.0.html.sha256)`. Copy the HTML alone to the analysis machine. Protect any copies of the checksum through a separate trusted channel.

## Static hosting

Use the [site builder](../tools/build_site.py) from a checkout that includes the hosted navigation. Prepare the [locked build dependencies](#build-from-source) first. Run `python -B tools/build_site.py --out dist/site` with a new output directory. Serve only the generated public files over HTTPS. The [site pages](../tools/site_pages.py) add navigation and metadata around the existing scripts. **Save offline app** must reproduce the standalone HTML byte for byte. Use a dedicated origin without other scripts, service workers, analytics, URL parameters, form endpoints or shared application state. Provide a download and an independently trusted digest where appropriate. Distribute source and license information with the build as required by the [license](../LICENSE).

The official website maps these paths to static files. Redirect `/index.html` to `/` and both guide paths without a trailing slash to the corresponding URL with a slash. Return 404 for unlisted routes. Use the site builder from the branch being deployed, since older release archives predate these pages.

| Public path | File | Content |
|---|---|---|
| `/` | `index.html` | Browser application |
| `/demo.html` | `demo.html` | Five synthetic examples |
| `/guide/` and `/fr/` | `guide.html` and `fr.html` | [English](https://readplate.pubmatcher.fr/guide/) and [French](https://readplate.pubmatcher.fr/fr/) guides |
| `/del64.png` and `/readplate.svg` | Same filenames | Reviewed synthetic figure and logo |
| `/robots.txt` and `/sitemap.xml` | Same filenames | Crawl rules and the four public page URLs |

Keep the canonical URLs, language links and sitemap on the official origin. Private mirrors and staging servers need access controls. A robots directive is not a privacy control. Keep session details and data paths out of page URLs, metadata and the sitemap. On the guides, block scripts and allow same-origin images only. The JSON-LD is descriptive data. Neither the application nor the demo needs an image request.

Keep the embedded content security policy intact. A server policy can further restrict it. Allow WebAssembly compilation (`'wasm-unsafe-eval'` in `script-src`) for the CRAM codecs, the worker from `blob:`, the bundled fonts from `data:` and local images from `blob:` or `data:`. Set `script-src-attr 'none'` and keep the script hash from the build. Do not reuse the synthetic demo's worker-blocking policy. Set `Content-Security-Policy: frame-ancestors 'none'` as a response header, plus `Referrer-Policy: no-referrer` and `X-Content-Type-Options: nosniff`. Restrict HTTP methods to GET and HEAD. Never expose the checkout, a data folder, Local Studio or its worker service.

The initial request can reveal ordinary connection metadata. A host that changes the document can change its behavior. Review [security considerations](../SECURITY.md) before introducing personal data. Tests of one version and browser cannot establish legal compliance or guarantee the behavior of another host.
