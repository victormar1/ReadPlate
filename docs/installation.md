# Installation and recovery

**Want to use your own files entirely in a browser?** [Open ReadPlate Web](https://readplate.pubmatcher.fr/) and choose **Open your files**. For offline use, [download and verify the single HTML file](browser.md#get-the-file). The browser needs [indexed input files](browser.md#choose-the-files). You can skip the installation steps below.

**Try the demo** opens [five synthetic examples](web-studio.md) in a separate tab. Install the engine for WhatsHap, automation and verified export bundles.

The desktop application and CLI are installed from **source code**. The first setup downloads the locked packages once. After that, everything runs offline. For a computer without internet access, [build an offline kit](#offline-kit) on a connected one.

| What you want | Prerequisites | Start here |
| --- | --- | --- |
| Desktop, Local Studio and CLI | Windows x64, CPython 3.13 x64 with `py`, WSL with Ubuntu 24.04 or 22.04 | [Windows from source](#windows-from-source) |
| CLI only, on Linux or inside WSL | Linux x86-64 with glibc 2.28 or later, Bash, CPython 3.12 or 3.10 | [Linux engine](#linux-engine) |
| Install without downloads | Same platform prerequisites and a kit you built yourself | [Offline kit](#offline-kit) |

The Linux engine is locked for **CPython 3.12**, the default on Ubuntu 24.04, and **CPython 3.10**, the default on Ubuntu 22.04. Setup picks the one it finds. Both use the same package versions.

Use a fresh, private, writable folder on a local disk outside synced folders. Leave **1.5 GB free after acquiring the wheels**. Run commands from the folder containing `wheels.lock`. The pinned wheels do not cover ARM, Alpine Linux or macOS.

[Check the result](#check-the-result) · [Repair or upgrade](#repair-or-upgrade) · [Your first figure](first-figure.md)

## Windows from source

The Windows desktop and the local browser companion use the same engine, which runs in WSL. Local Studio also needs a modern browser with JavaScript enabled.

### Prepare Windows

1. Install [Python 3.13 (64-bit)](https://www.python.org/downloads/windows/) with the `py` launcher, and [Git for Windows](https://git-scm.com/download/win).
2. Install Ubuntu 24.04 in WSL. If you already use WSL, run `wsl --update` first, because older versions do not offer this release. Then open PowerShell as administrator and run this command. Restart Windows if asked, and open **Ubuntu 24.04** once from the Start menu to create your Linux user.

   ~~~powershell
   wsl --install -d Ubuntu-24.04
   ~~~

   Specify the distribution version so the system Python matches a supported lock. Skip this step if `wsl --list --verbose` already shows a distribution with Ubuntu 24.04 or 22.04.

### Get the source

For **v0.6.0**, [download the source ZIP](https://github.com/victormar1/ReadPlate/archive/refs/tags/v0.6.0.zip) and extract it, or clone the tagged revision below. On Windows choose a short path on a local NTFS drive where WSL can read, write and create Linux symlinks. Use a normal PowerShell window.

~~~powershell
git clone --branch v0.6.0 https://github.com/victormar1/ReadPlate.git
cd ReadPlate
git rev-parse HEAD
~~~

A detached HEAD is expected when cloning a tag. Keep the tag and commit ID with your figure. For development, omit `--branch v0.6.0` to follow `main`. The [online guides](https://github.com/victormar1/ReadPlate/tree/main/docs) follow `main`.

| What you have | What to do next |
| --- | --- |
| GitHub ZIP or clone | Open the folder containing `wheels.lock`. Continue with [Windows prerequisites](#check-windows-and-wsl) or [Linux setup](#linux-engine). Both need a first download of dependencies. |
| Self-built ZIP with `wheels/` and `REVISION.txt` | Check its hash and follow [offline setup](#offline-kit). |
| Just want to explore an example | Open `docs/demo.html` from the extracted folder. For local alignments, [get ReadPlate Web](browser.md#get-the-file). |

### Check Windows and WSL

Check for Python 3.13 x64 and the exact distribution name.

~~~powershell
py -3.13 -I -B -c "import sys; print(sys.version)"
wsl.exe --list --verbose
~~~

ReadPlate looks for a distribution called `Ubuntu`. If yours has another name, such as `Ubuntu-24.04`, tell ReadPlate. The first line applies to this PowerShell window. The second keeps the setting for new windows and for double-clicking the launchers.

~~~powershell
$env:READPLATE_WSL = "Ubuntu-24.04"
[Environment]::SetEnvironmentVariable("READPLATE_WSL", $env:READPLATE_WSL, "User")
~~~

A name can contain only ASCII letters, digits, periods, underscores and hyphens. Now check the engine's Python and its access to this folder.

~~~powershell
wsl.exe -d "$env:READPLATE_WSL" --cd "$PWD" --exec /usr/bin/python3 -I -B -c "import os, platform, sys, venv; print(platform.machine(), sys.version_info[:2], os.path.isfile('tools/install.py'))"
~~~

Expect `x86_64 (3, 12) True`, or `(3, 10)` on Ubuntu 22.04. If you kept the default name, set `$env:READPLATE_WSL = "Ubuntu"` before this check.

### Download the wheels

Fetch the 40 locked wheels once while online. They cover Windows and both engine versions.

~~~powershell
py -3.13 -I -B tools\fetch_wheels.py
~~~

### Install and launch

With `wheels/` in place, run these offline steps in the same PowerShell window.

~~~powershell
.\install.cmd --quiet
.\ReadPlate.cmd --diagnose --json
.\ReadPlate.cmd --verify examples/del64 --json
~~~

The installer checks hashes and WSL access, prepares `.desktop/` and `.venv/`, and tests rendering and haplotagging. Wait for **ReadPlate is ready**. The `--quiet` switch skips the final pause. Run `.\ReadPlate.cmd` without arguments to open the desktop.

Windows setup restricts `.private/` to your account, SYSTEM and local administrators. Other folders and backups [keep their own permissions](../SECURITY.md).

### Choose an interface

| Open on Windows | What to expect |
| --- | --- |
| **ReadPlate.cmd** with arguments | The [command line](cli.md#render-replay-and-verify) is optional and recommended for reproducible runs. It returns an exit code and supports JSON output. |
| **ReadPlate.cmd** | [Desktop](../Guide.txt) opens in English by default. Choose **Français** for a separate French window. Save your work before switching windows. |
| **ReadPlate Studio.cmd** | [Local Studio](local-studio.md) starts the companion and opens a temporary session in the local browser. Keep the companion window and original browser tab open while working. Save your work before closing or reloading the tab. |

For a specific desktop language, choose `fr` or `en` in the PowerShell window used to launch it.

~~~powershell
$env:READPLATE_LANG = "fr"
.\ReadPlate.cmd
~~~

To open Local Studio from PowerShell, quote the spaced filename and use the call operator.

~~~powershell
& ".\ReadPlate Studio.cmd"
~~~

The [standalone demo](web-studio.md) runs separately and only uses its built-in synthetic examples. You can try it without installing either interface.

## Offline kit

**There is no kit to download.** An offline kit is a ZIP that you build from a clone on a connected computer, then carry to one without internet access. It contains the source, the locked wheels, the license and the third-party notices.

1. On the connected computer, clone the repository and [build the kit](#build-an-offline-kit). Copy the offline ZIP and its `SHA256SUMS` to the other computer.
2. There, compare the hash of the ZIP with its line in `SHA256SUMS`. Adjust the filename for your version.

   ~~~powershell
   Get-FileHash .\ReadPlate-0.6.0-offline.zip -Algorithm SHA256
   Get-Content .\SHA256SUMS
   ~~~

3. If the hash matches, extract the entire archive into a fresh folder. Check for `wheels/` beside `wheels.lock`. Keep `REVISION.txt` with the installation to identify the exact source commit.
4. On Windows, [check Windows and WSL](#check-windows-and-wsl), then go straight to [Install and launch](#install-and-launch). With the default distribution name, you can also double-click **install.cmd**. For the Linux CLI alone, follow [Offline Linux setup](#offline-linux-setup).

The kit does not include Python, WSL or Ubuntu. Install them beforehand.

## Linux engine

On Ubuntu 24.04 or 22.04, including inside WSL, install Git and Python, then clone the repository.

~~~bash
sudo apt update && sudo apt install -y git python3
git clone --branch v0.6.0 https://github.com/victormar1/ReadPlate.git
cd ReadPlate
git rev-parse HEAD
~~~

If you already [downloaded the source](#get-the-source), skip the clone and run the next block in the extracted folder. The setup script fetches and verifies 24 wheels including pip, then installs into `.venv/` with your existing filesystem permissions. It needs no other system package.

~~~bash
bash setup-linux.sh
.venv/bin/python -m readplate --diagnose --json
.venv/bin/python -m readplate --verify examples/del64 --json
~~~

### Other distributions

If your distribution has neither CPython 3.12 nor 3.10, as with Ubuntu 26.04, install one beside the system Python and pass it in `PYTHON`. For example, with [uv](https://docs.astral.sh/uv/getting-started/installation/):

~~~bash
uv python install 3.12
PYTHON="$(uv python find 3.12)" bash setup-linux.sh
~~~

Any CPython 3.12 or 3.10 with `venv` works the same way. Keep it installed, because `.venv/` refers to it. The Windows interfaces only use `/usr/bin/python3.12` or `/usr/bin/python3.10` in WSL.

### Offline Linux setup

Use `wheels/` from your kit, or prepare it on a connected machine with **the same revision**. This command fetches the wheels for both Python versions.

~~~bash
python3 -I -B tools/fetch_wheels.py --linux-only
~~~

On the offline machine, place `wheels/` beside `wheels.lock` and run the offline installer.

~~~bash
bash setup-linux.sh --offline
.venv/bin/python -m readplate --diagnose --json
.venv/bin/python -m readplate --verify examples/del64 --json
~~~

## Check the result

- **`--diagnose`** runs fresh synthetic render, CRAM decoding and WhatsHap checks. Look for `ok`, `report.render`, `report.cram` and `report.whatshap` all set to `true`. Check `report.versions` for the installed versions. The initial desktop preview can load from disk.
- **`--verify`** checks the bundled export against its report. Expect `ok` to be `true`, `report.status` to be `matched` and `report.unverified_formats` to be empty.

Next, [render your first figure](first-figure.md), [check a six-panel plate](first-plate.md) or follow the [French walkthrough](prise-en-main.md). If a check fails, see [recovery](#repair-or-upgrade) and [how to get help safely](../SUPPORT.md).

## Repair or upgrade

Before an upgrade, save the complete bundles and a [plate revision](local-studio.md#save-and-reopen-a-plate). Include the open A/B views if you want to restore their accepted export settings. Older revisions contain only the plate. Keep the original inputs at the paths used by the revision. Install the new version in a fresh directory, run both checks above, then [replay a saved example](cli.md#render-replay-and-verify). Keep the previous installation and its version record for older projects.

| Symptom | Action |
| --- | --- |
| Local Studio was reloaded or the tab closed | Start **ReadPlate Studio.cmd** again. Reopen a saved revision or select your files and render again. Use **ReadPlate.cmd** if your browser blocks local sessions. |
| WSL cannot start the engine | Repeat the [distribution and folder check](#check-windows-and-wsl). Check for `/usr/bin/python3.12` or `/usr/bin/python3.10` in that distribution. |
| Setup finds no suitable Python | Use Ubuntu 24.04 or 22.04 in WSL. On another Linux distribution, [pass a suitable interpreter](#other-distributions). |
| `.venv` uses another Python version | A repair keeps the original version. Install a fresh copy to change it, for example after upgrading Ubuntu. |
| Missing wheel | Repeat the online download or restore `wheels/` from a matching verified kit. |
| Hash mismatch or redirected directory | Stop and investigate. Restore a trusted copy to a fresh local folder. Keep the lock files unchanged. |
| Interrupted installation | Close ReadPlate. Preserve work in `.private/` and `.runtime/`. With verified wheels, rerun `.\install.cmd --quiet` or `bash setup-linux.sh --offline`, then repeat the checks. |
| Move, upgrade or package conflict | Install a fresh copy. Virtual environments may contain absolute paths, and repair leaves unrelated packages in place. Keep the previous copy until the replacement passes the checks. |

After reinstalling, [verify your saved exports](validation.md#verify-a-saved-export). Keep originals intact and use a new directory for any new rendering.

## Dependency verification

[The fetch script](../tools/fetch_wheels.py) checks [Linux versions](../requirements.lock) and [Windows versions](../desktop.lock) against [wheel names and SHA-256 hashes](../wheels.lock). It contacts `pypi.org` and `files.pythonhosted.org` only for missing files, rejects redirects and yanked releases, and verifies each download before saving it. The [installer](../tools/install.py) uses only locked local wheels and runs `pip check`.

To check local wheels offline, use the command for your platform. On Linux, give the Python version of your engine.

~~~powershell
py -3.13 -I -B tools\fetch_wheels.py --verify-only
~~~

~~~bash
python3 -I -B tools/fetch_wheels.py --linux-only --python 3.12 --verify-only
~~~

## Build an offline kit

Use a clean Git clone, since a source ZIP has no commit to record. Fill the separate `.runtime/wheels/` cache online, check hashes, versions and notices, then package the current commit. The build runs on Windows or Linux. On Linux, replace `py -3.13` with `python3` and use forward slashes.

~~~powershell
py -3.13 -I -B tools\fetch_wheels.py --for-kit
py -3.13 -B tools\kit.py --check-only
py -3.13 -B tools\kit.py
~~~

The [builder](../tools/kit.py) checks the application version against [CITATION.cff](../CITATION.cff) and the latest numbered [changelog](../CHANGELOG.md) entry. It writes both ZIPs and `SHA256SUMS` together in `dist/ReadPlate-<version>+<commit>/`, using the first 12 characters of the Git commit. **An existing destination stops the build.** Reuse the verified build or preserve it elsewhere before rebuilding.

Both ZIPs made with this builder contain the application, synthetic examples and the full commit hash in `REVISION.txt`. Both also contain the [license](../LICENSE). The offline ZIP adds the wheels, the notices of every third-party package in `notices/` and an inventory in `THIRD-PARTY.md`.

A kit is meant for your own computers. If you pass it on, you also distribute the packages inside it and must meet their licenses. PyQt5 and Qt in particular require access to their source code.
