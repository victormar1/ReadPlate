# Security and research data

ReadPlate processes BAM and CRAM files locally. Regional CRAM reads require an explicit local reference FASTA. Keep reference files, indexes and temporary storage on an approved drive. Use only synthetic examples in issues, pull requests, tests and demonstrations. Treat the full contents of a real analysis as sensitive, including outputs that omit read names.

## Reporting a problem

**Do not describe a vulnerability or data exposure in an issue, pull request or discussion.** Sign in to GitHub and open [Report a vulnerability](https://github.com/victormar1/ReadPlate/security/advisories/new) if [private reporting is enabled](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability). Check that you are using the private form.

If the form is unavailable, [request a private channel](https://github.com/victormar1/ReadPlate/issues) with just the words “Please provide a private contact for a security report.” Leave the public issue body empty. Wait for a private channel before sharing details. For a research data incident, also follow your institution's reporting process promptly.

Include the affected version, platform, interface and impact. Reproduce the problem with a bundled example if possible. Keep identifiers, sequences, private paths, credentials, screenshots and unredacted logs out of the report.

If sensitive material enters a commit or log, stop further transfers, restrict access and tell the maintainers through the same private channel. Follow the relevant incident process and rotate exposed credentials. Deleting a file from the latest commit leaves earlier copies in history, existing clones and backups.

## What stays off GitHub

| Material | Handling |
| --- | --- |
| Research inputs, indexes, read names and sample identifiers | Keep them on approved local storage outside the checkout and synced folders. Use a separate private workspace for each analysis. |
| Figures, labels, captions and coordinates | Inspect every file before sharing. Even a small window can disclose sensitive information. |
| Project revisions, batch output, logs and screenshots | Keep locally. The source bindings in `sources.local.json` can include file paths, aliases and sample names. |
| Reports and reusable settings | Check regions, titles, probes and user-entered values before reuse. Removing paths alone cannot anonymize these files. |
| Inspection screens and worker responses | Keep private. CIGARs, orientations, MAPQ, phase sets and target categories can reveal sample-specific patterns. Avoid recording worker input and output. |
| Installation caches and offline kits | Keep separate from analysis outputs. Check hashes and the exact source revision before use. |

### Public benchmark boundary

The [HG002 benchmarks](docs/validation.md#public-hg002-validation) and [public long-read atlas](docs/validation.md#public-long-read-atlas) include real public alignment patterns, coordinates and public dataset identifiers. The repository checks pin the reviewed figures and tables by digest. Keep their attribution, source checksums and reuse conditions with them. Both application kits exclude the public studies and their replay tools. The built-in examples remain synthetic.

For an optional replay, follow each study's download and reuse instructions in a separate workspace. Keep its inputs, logs and intermediate files out of Git.

## Standalone Web application

[ReadPlate Web](docs/browser.md) uses local files, a dedicated worker and in-memory project state. The embedded policy pins the inline script, allows a local blob worker and WebAssembly compilation for the CRAM codecs, and disables network connections, forms and external resources. No analytics, service worker or remote asset is needed. **Save offline app** recreates the static build. Other downloads can reveal coordinates, labels, counts or alignment information.

The [hosted app](https://readplate.pubmatcher.fr/) reads selected files in the browser. The demo and documentation links open separate pages. The [public guides](https://readplate.pubmatcher.fr/guide/) use only a static synthetic figure and logo. The sitemap lists the application, the demo and two guides. It contains no session URLs. A hosted page requires trusting the delivered code and can leave access logs. For sensitive data, obtain an approved HTML file and verify its checksum independently before going offline. Keep the workstation, browser extensions, download locations and backups within institutional rules. Clearing a session releases the application's references. It does not erase browser history, swap, crashes, downloads or operating system caches. A Web project fingerprint checks recomputed window evidence only. Keep the source files and their indexes together and verify their provenance separately.

## Local processing

Desktop starts a worker over standard input and output in WSL. Local Studio uses the same worker protocol and opens a temporary listener on `127.0.0.1` at a random port. Rendering requires no external service. Missing indexes are created in working storage. Mounts and sync clients can still transfer files. The Windows installer restricts `.private/`. Source directories, outputs, Git metadata and backups have separate access controls.

**Inspect alignments** rescans the parent interval. The transient response excludes read names, sequence strings, base-quality strings and ranking digests. The saved panel and plate reports omit per-row inspection data but can contain precise event positions, aggregate counts and phase information. The SVG checksum can identify matching copies of a figure.

[Export verification](docs/validation.md#verify-a-saved-export) compares files and counts with the saved report without reopening genomic inputs. Keep a trusted reference copy separately. The check cannot establish authorship or detect coordinated replacement of a bundle and its reports.

After an interruption, inspect `.private/preview-*`, `.private/special-*`, `.private/tmp/` and temporary `.readplate-*` directories near the output. Close active jobs before cleanup. Preserve `.private/annotations/`, original sources and saved revisions needed for replay. ReadPlate provides no secure erasure or additional disk encryption.

### AI assistants

ReadPlate contacts no AI service. If you ask an assistant to run it, that assistant can send commands, coordinates, counts and figures to its provider. `--inspect` and `--json` leave out sample names, read names and sequences, but an assistant with access to your files can open them directly. Follow the rules of your institution. See [AI assistants](docs/ai-assistants.md#before-you-share-patient-data).

### Local Studio sessions

Open **ReadPlate Studio.cmd** on a trusted workstation. A private launch file submits a single-use ticket. Authenticated requests from the original tab use a temporary session key. Neither key appears in the address bar. Picker choices stay with the host. The browser receives session handles, file basenames and scientific results. Local Studio requests no external browser assets and sets no cookies or persistent application storage.

Treat each [customized panel bundle](docs/local-studio.md#what-to-save) as research data. The saved settings can include a title and coordinates. Tables and reports can reveal rare patterns. A revision can include open A/B views and verified export settings as well as the plate. It contains private source paths. Clear **Include open tracks and verified export settings** to omit those views. A [print style](docs/cli.md#reuse-a-print-style) contains only visual settings. Use a neutral filename. Closing the tab does not erase files you chose to save.

Use a trusted browser profile. Extensions, synchronized clipboards, operating-system file histories and screen capture can expose data. Browser translation and enhanced spell checking send page text to the browser vendor. Local Studio marks its page as untranslatable and turns spell checking off. Do not override these settings on a page that shows patient data. The browser may record a local startup filename or loopback address. The protocol cannot protect against a compromised local account. Do not serve Local Studio to a network, proxy its port or forward it to a remote computer.

Save your work, then choose **End session** to close the companion. Closing the tab requests shutdown. If the tab is gone, press **Ctrl+C** in the companion window or close that window. Unused launch tickets expire after 90 seconds and sessions after 30 minutes without requests. The tab sends requests only during a calculation or while you type, click or scroll, so an unattended session still closes.

Ending the session, by any of these routes, deletes the figures and reports that it rendered into `.private/studio-*`. After a crash, a forced stop or a power cut, the next start deletes them. It never touches the folder of another open companion. The companion reports a folder that has no owner record and leaves it in place. Close every Studio window, then check and delete it yourself.

### Standalone demo

The [online demo](https://readplate.pubmatcher.fr/demo.html) uses five embedded synthetic examples and offers no file upload. The web host or proxy can record the initial page request, including the visitor's IP address. Use synthetic annotations only. Downloads can include labels you enter. To avoid a web request, open [demo.html](docs/demo.html) from disk. [Deployment instructions](docs/web-studio.md#hosting-the-synthetic-demo) cover the standalone file only. The demo served from this branch pins its script by SHA-256, binds its controls through event listeners and disallows inline event handlers. Regenerating the synthetic data also updates the script hash. Older source archives retain the policy shipped with their release.

## Hosted service

The public website serves static files over HTTPS. The file picker and analysis run in the browser. The application allows a local worker and WebAssembly for CRAM. The demo needs neither. Both pages block data connections, form submissions and framing. Their styles use inline declarations for layout and figure rendering. The server allows only GET and HEAD and runs without root privileges or writable access to the site files. Check each published build and its response headers independently of the source tree. These controls do not certify a workstation or establish regulatory compliance.

## Dependency scope in 0.6.0

A pinned version and a matching hash identify a dependency. They do not establish that it is free of vulnerabilities. Review the [engine](requirements.lock), [desktop](desktop.lock) and [browser](browser.lock) locks before approving a deployment.

- The engine pins Pillow 12.3.0. Upstream has published advisories including [PNG metadata processing](https://github.com/python-pillow/Pillow/security/advisories/GHSA-g4qv-2jxx-769h). The [export path](readplate/render.py) writes the graphics before the [proof step](readplate/proof.py) opens the newly rendered PNG. Use a private, trusted output directory. Keep this environment dedicated to ReadPlate and do not use it to inspect images from other people.
- The standalone Web build pins esbuild 0.27.4. The [Windows development server advisory](https://github.com/advisories/GHSA-g7r4-m6w7-qqqr) concerns the server. The [builder](web/bundle.cjs) uses the build API and starts no esbuild server. Keep that server disabled.

For a managed workstation, have the dependency set reviewed against local requirements. If a policy requires patched packages, wait for a tested lock update. Changing an installed package independently can invalidate the rendering baselines.

## Development and network access

- Installing from source downloads [pinned wheels](wheels.lock) from PyPI. The offline kit needs no download. Preparing the separate [browser test](CONTRIBUTING.md#browser-checks) installs a locked driver from npm.
- The [repository checks](CONTRIBUTING.md#check-outgoing-history) inspect staged blobs, permitted paths, modes, synthetic fixtures and pinned public derivatives. They flag common credential and private path patterns. They cannot reliably recognize identifying free text. Inspect outgoing metadata, names and messages yourself.
- The [optional maintainer hooks](CONTRIBUTING.md#optional-private-destination-checks) use GitHub CLI to check the destination before a push. An unconfigured clone or web edit can bypass local checks. Ignored files may still exist in a checkout.
- The [CI workflow](.github/workflows/ci.yml) runs after transfer on GitHub-hosted Linux and Windows runners. It uses read-only repository permissions, requires no project secrets and includes no publishing or artifact upload step. Keep real inputs and private diagnostic output out of workflow inputs and logs.
