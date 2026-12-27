# Contributing to ReadPlate

Read the [community guidelines](CODE_OF_CONDUCT.md) and [support guide](SUPPORT.md). Start with a [bundled synthetic example](README.md#choose-an-example). Describe what you expected, what happened and how to reproduce it. Use the [bug report](.github/ISSUE_TEMPLATE/bug.md), [feature proposal](.github/ISSUE_TEMPLATE/request.md) or [pull request](.github/pull_request_template.md) template as appropriate.

**Use synthetic inputs for development and tests.** Keep research data, names, private paths, screenshots and diagnostic logs out of GitHub. [Report sensitive problems privately](SECURITY.md#reporting-a-problem).

ReadPlate is licensed under the [GNU GPL, version 3 or later](LICENSE). By contributing, you agree that your contribution is distributed under the same terms. Only submit work you have the right to share.

## Prepare a clone

[Install the locked dependencies](docs/installation.md) in a full Git checkout on an unsynced local drive. The engine supports Python 3.12 and 3.10, so avoid syntax and library features newer than 3.10. Work on a focused branch. Run commands from the project root. Keep code, documentation and commit messages in English. When changing a control or engine message, update the matching [desktop translations](studio/language.py), [engine translations](readplate/messages.py), browser text and help where applicable.

Before committing, check your Git author identity and the destination of your branch. Use a short, imperative [commit subject](.githooks/commit-msg), such as `fix(render): preserve partial reads at observed boundaries`. The [private destination hook](#optional-private-destination-checks) is for maintainers who use a dedicated release checkout. Contributors can run all the local checks below without that binding or a GitHub token.

## Test a change

Run the Linux engine checks on Linux or in WSL.

~~~bash
.venv/bin/python -B -m unittest discover -s tests -q
.venv/bin/python -B tests/cli_flow.py
.venv/bin/python -m readplate --diagnose --json
.venv/bin/python -m readplate --verify examples/del64 --json
.venv/bin/python -m readplate --batch examples/batch.tsv --validate-only
~~~

On Windows, run `.\tools\check.ps1` in PowerShell. This includes the WSL suite, the command launcher and the desktop workflows. The browser check runs separately. Use the Ruff version in [quality.lock](quality.lock) for linting and formatting.

~~~bash
ruff check desktop.py readplate studio tests tools validation/atlas
ruff format --check desktop.py readplate studio tests tools validation/atlas
~~~

### Documentation checks

Keep the [documentation index](docs/README.md), [first figure](docs/first-figure.md), [first plate](docs/first-plate.md) and [French walkthrough](docs/prise-en-main.md) aligned with the actual controls. Use the bundled synthetic files for every runnable example. Test commands in fresh output directories. Check the counts against the generated reports, including the distinction between survey, target and displayed counts.

~~~bash
.venv/bin/python -B -m unittest -q tests.test_doc_links tests.test_badges tests.test_assistants tests.test_reference_panels tests.test_kit
~~~

Run the [link test](tests/test_doc_links.py) in an unpacked kit as well. The kit omits the public validation archives. Keep the README's atlas links compatible with [the kit builder](tools/kit.py).

### Browser checks

Install Node.js 22, npm and Chrome for this test. The first command installs the build dependencies and test driver pinned by [browser.lock](browser.lock) under `.runtime/` and runs the test. The second runs it again without installing anything. The application itself does not require Node.js.

~~~bash
.venv/bin/python -B tools/browser_test.py --install
.venv/bin/python -B tools/browser_test.py
~~~

On Windows replace `.venv/bin/python` with `.\.desktop\Scripts\python.exe`. The [Chrome test](tests/web_flow.cjs) drives Local Studio with the actual companion and worker. A test picker supplies only synthetic paths. It covers language switching, omitted reads, panel comparison, plate composition, saved revisions, customized A and B previews and verified exports. It also opens the [standalone demo](docs/web-studio.md) offline and checks the five examples and downloads.

Append `--web-only` for the [ReadPlate Web](docs/browser.md) tests. They cover the standalone file and the [hosted entry points](docs/browser.md#static-hosting) in a simulated HTTPS context. Keep the source in `web/`, generate the single-file build with `python -B tools/build_web.py` and leave generated artifacts under `dist/`. The suite generates temporary synthetic CRAMs with the installed engine environment (WSL on Windows). It checks indexed BAM and CRAM parity, bad references and indexes, the scientific calculations, renderer, exports, offline use and project replay. When upgrading the decoder, check the tag type guard and the local-only module substitutions in `web/bundle.cjs`. It exercises a local document, simulated HTTPS and a [private loopback instance](tests/web_private.cjs). The temporary server serves only the generated HTML on a random path and port at `127.0.0.1`. The test checks for additional requests, browser storage, stale filters, cancellation and damaged inputs. Keep the older synthetic-only demo independent of real file selection.

Append `--web-only --stress` to repeat the browser limits test with a 346 MB synthetic BAM and its BAI and CSI indexes. Allow 500 MB of free space. It uses the installed Python engine environment for fixture generation (WSL on Windows) and removes the temporary files on exit. The test checks all 100,000 depth positions, the 20,000-record boundary, cancellation, full display and recovery after errors.

### Scientific changes

Include a minimal synthetic counterexample with an independently calculated expected result. Distinguish the eligible alignments, the displayed sample and the marks in the final graphic. Record coordinate conventions, filtering, phase blocks, denominators and sampling seed. Update [counting rules](docs/methods.md) and generated methods text when the rules change.

For drawing changes, run the [SVG geometry tests](tests/test_svg_audit.py) and [independently counted fixture](tests/test_figure_fidelity.py). Keep the checker independent of the renderer. Inspect short and long deletions at print size. Include relevant edge cases such as linked details, stacked depth and exports without SVG. For inspection changes, check the worker response fields, source changes, size limits and absence of row data in saved reports. See [validation](docs/validation.md) for what each check establishes.

## Check outgoing history

Stage only the files for your change. Inspect their names, contents, binary metadata and commit messages. Use `python3` version 3.10 or later for these repository checks, or `py -3.13` on Windows.

~~~bash
git diff --cached --stat
git diff --cached --check
git diff --cached
python3 -B tools/repo_check.py --all
~~~

The [repository checker](tools/repo_check.py) reads the Git index. It checks allowed paths and modes, likely credentials, local paths and email addresses, including those in PNG and PDF metadata, and the hashes in [examples.lock](examples.lock). Change a fixture hash only after checking the regenerated file, its metadata and its provenance. Use the bytes stored in the Git index.

The [public long-read atlas](docs/validation.md#public-long-read-atlas), [HG002 figures](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002) and [100-window study](https://github.com/victormar1/ReadPlate/tree/main/validation/hg002/expanded) contain pinned results from public data. Reproduce them outside the checkout. Preserve the source attribution, checksums and reuse conditions. Never stage the alignments, replay workspace or intermediate files. Keep downloads opt-in and out of CI. Review every changed derivative and its metadata before updating the allowlist in `tools/repo_check.py`.

Before pushing, inspect every commit since the intended base. In this example `origin/main` is your up-to-date base. Substitute the corresponding branch if yours differs.

~~~bash
git log --oneline origin/main..HEAD
git log -p --stat origin/main..HEAD
python3 -B tools/push_check.py --range "$(git rev-parse origin/main)" "$(git rev-parse HEAD)"
~~~

The range scan includes merged branches and files removed by later commits. It accepts the email address in your commit identity, which becomes public with the commit. To keep yours private, use the `noreply` address from your GitHub email settings. If it finds sensitive material, keep the branch local and prepare a clean series. If the material has already left the workstation, follow the [incident steps](SECURITY.md#reporting-a-problem).

The [CI workflow](.github/workflows/ci.yml) runs synthetic checks on pull requests, pushes to `main` and manual runs. The Linux jobs test the full engine on Python 3.12 and 3.10. The Windows job covers what works without WSL: repository checks, the launcher, the desktop environment and an offscreen window. Rendering through WSL on Windows needs a local run of `tools/check.ps1`. Pushes and pull requests also check the incoming commit range. The workflow has read-only repository access. Keep actions pinned to full commit IDs. Include the checks you ran, their outcomes and any platform you could not test in your pull request.

## Optional private destination checks

For a dedicated release checkout, maintainers can enable [the repository hooks](.githooks). The pre-push hook requires an authenticated GitHub CLI, a full clone and a single HTTPS remote named `origin`. Confirm the repository name and numeric ID independently before replacing the values below. The example uses Bash.

~~~bash
git config --local readplate.privateRepository OWNER/REPOSITORY
git config --local readplate.privateRepositoryId NUMERIC_ID
git config --local readplate.expectedVisibility private
git config --local push.default nothing
git config --local core.hooksPath .githooks
~~~

The hooks check staged files and commit messages locally. Before transfer they verify the live repository identity, expected visibility, default branch and URLs, then inspect outgoing history and annotated release tags. If a check fails, confirm the destination and fetch the complete history before retrying. This configuration is local to the checkout.

`readplate.expectedVisibility` is `private` or `public`, and `private` when unset. A push stops if the live repository has any other visibility. **Change it only after deliberately making the repository public**, once you have reviewed its full history.

~~~bash
git config --local readplate.expectedVisibility public
~~~

The hook is stricter than the range scan and refuses commits that carry a personal email address. Merge outside contributions on GitHub instead of pushing them from this checkout.

## Release checklist

For the first public opening, also follow the [visibility checklist](docs/publication.md). Treat the repository, the GitHub release and the hosted app and demo as separate decisions.

1. Match the application version, [release badge](docs/badges/version.svg), [citation](CITATION.cff) with its release date, [changelog](CHANGELOG.md), synthetic reports and [demo data](docs/web-studio.md#refresh-the-examples).
2. In a clean Windows release checkout, prepare the [wheel cache](docs/installation.md#build-an-offline-kit), verify restricted access to `.git/` and `.private/`, and run `.\tools\check.ps1 -Release` with Ruff and the repository hooks enabled. Run the separate Chrome test.
3. [Build the source and offline ZIPs](docs/installation.md#build-an-offline-kit). Verify `SHA256SUMS` and the full commit ID in each `REVISION.txt`. Test a fresh installation, the diagnostic and the six-panel plate. Keep the offline ZIP to yourself unless you also meet the [terms of every package it contains](docs/installation.md#build-an-offline-kit).
4. After the selected commit on `main` passes CI, point a new annotated `vX.Y.Z` tag at that exact commit. Preserve existing tags. Keep local builds, backups and research workspaces out of Git.
