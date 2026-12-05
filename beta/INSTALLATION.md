# Siftelo 0.2.0: installation

> **Release-candidate note (SIF-DEV-003).** This source tree is the local, unpublished release candidate `0.3.0rc1`. The currently supported public release is **0.2.0** (GitHub prerelease `v0.2.0`). The instructions in sections 1 to 8 install the public 0.2.0 from its release page and stay correct until 0.3.0 is published. To inspect the local candidate, use section 9.

Status: Siftelo 0.2.0 is published as the GitHub prerelease `v0.2.0` (published 2026-12-01). It is not on PyPI or any
other package index. The v0.2.0 release page is the current status. Older pre-publication wording in this guide is
historical.

**Versions.** This guide installs 0.2.0 from the [`v0.2.0` release](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0) assets. The earlier release, 0.1.0, also remains
published, with files named `siftelo-0.1.0-...` and its own `SHA256SUMS.txt`; do not mix the two sets of files or
their checksums. The report `schema_version` tells you which you are running: 2 for 0.1.0, 3 for 0.2.0
(`siftelo --format json`). A wheel you build yourself from this source tree is also named `siftelo-0.2.0-...` but is
not the release wheel unless its SHA-256 matches the release `SHA256SUMS.txt` (see section 3).

## 1. Requirements

| requirement | tested | declared or designed for | not tested |
|---|---|---|---|
| Python | 0.2.0 hosted run 46499949582: 3.11, 3.12 and 3.13 on GitHub-hosted Windows and Ubuntu (all six jobs passed; patch versions 3.11.9/3.12.10/3.13.17 on Windows, 3.11.18/3.12.16/3.13.18 on Ubuntu). 0.2.0 local: 3.13.3 (Windows 11, agent-reported); 3.13.5 (Linux, independent review). | `>=3.11` (declared) | 3.11 and 3.12 on a local machine (hosted only) |
| Git | 0.2.0 hosted run 46499949582: 2.56.1 (Ubuntu) and 2.56.1.windows.1 (Windows). 0.2.0 local: 2.52.0 (Windows 11, agent-reported); 2.47.3 (Linux, independent review). | 2.32 or newer (design target; the trust boundary relies on features from 2.32) | every other version, including the 2.32 floor |
| Operating system | GitHub-hosted Windows (`windows-latest`) and Ubuntu (`ubuntu-latest`) runners, run 46499949582; local Windows 11 (agent-reported) and Linux (independent review) | Windows and Linux | macOS (not run) |
| Dependencies | none | standard library only | none |

Tested results are in the README ("Tested and untested"). For 0.2.0, hosted CI run 46499949582 passed all six jobs. The
local Linux result is an independent review (465 tests discovered, 460 passed, 5 Windows-only skips, 0 failures), and
the Windows 11 result is agent-reported from the development workspace (465 discovered, 460 passed, 5 POSIX-only
skips). Earlier Linux results (TRC-014 and TRC-023C) and the 0.1.0 hosted runs were for earlier releases.

Siftelo uses only the Python standard library. Nothing is downloaded at run time.

## 2. Release wheel first (recommended)

Use the 0.2.0 release wheel. Do not build your own copy unless no release wheel is available for your use
(section 3). Every step below runs with no network access once the files are on disk.

### 2.1 Get the release files

Download the files from the `v0.2.0` release page into one new folder, for example `C:\siftelo-download`:

* `siftelo-0.2.0-py3-none-any.whl`, the wheel (required for installation);
* `SHA256SUMS.txt`, the checksums, published with the files (required for verification);
* `siftelo-0.2.0.tar.gz`, the source distribution (optional, for the demonstration and for review; download it only if
  you want it, and verify it separately in section 2.2).

### 2.2 Verify the checksums (wheel first, then the optional source distribution)

Verify the wheel first. The wheel check is a separate step, and you must see `WHEEL OK` (Windows) or the `OK` line
(Linux) before you install. Run these in the folder that holds the files:

```powershell
cd C:\siftelo-download
# Verify the wheel (required). Install only if this prints WHEEL OK.
$line = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'siftelo-0\.2\.0-py3-none-any\.whl$' }
$expected = ($line -split '\s+')[0]
$actual = (Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0-py3-none-any.whl).Hash
if ($line -and $actual -eq $expected) { 'WHEEL OK' } else { 'WHEEL MISMATCH: do not install' }
```

```powershell
# Verify the optional source distribution separately (only if you downloaded it).
$line2 = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'siftelo-0\.2\.0\.tar\.gz$' }
$expected2 = ($line2 -split '\s+')[0]
$actual2 = (Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0.tar.gz).Hash
if ($line2 -and $actual2 -eq $expected2) { 'SDIST OK' } else { 'SDIST MISMATCH: do not install' }
```

On Linux, in the same folder:

```bash
# Verify the wheel (required). Install only if this prints "siftelo-0.2.0-py3-none-any.whl: OK".
grep 'siftelo-0\.2\.0-py3-none-any\.whl$' SHA256SUMS.txt | sha256sum -c -
# Verify the optional source distribution separately (only if you downloaded it).
grep 'siftelo-0\.2\.0\.tar\.gz$' SHA256SUMS.txt | sha256sum -c -
```

If a check prints `MISMATCH`, `FAILED` or an error, or prints nothing, it has not passed.

**Do not install a file after a checksum mismatch.** The hash must match its line exactly. Download the file again from
the [`v0.2.0` release](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0). If it still does not match, report
the mismatch and stop.

### 2.3 Install into a new isolated environment, offline (only after the wheel check passed)

A new virtual environment keeps Siftelo out of the system-wide Python. `--no-index` and `--no-deps` stop pip from
contacting any index and from installing anything else, because Siftelo has no dependencies. Run this only after
section 2.2 printed `WHEEL OK` (Windows) or the wheel's `OK` line (Linux):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --no-index --no-deps .\siftelo-0.2.0-py3-none-any.whl
```

On Linux, run the install only after the wheel check above printed `siftelo-0.2.0-py3-none-any.whl: OK`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./siftelo-0.2.0-py3-none-any.whl
```

### 2.4 Check the installed command

```powershell
.venv\Scripts\siftelo.exe --version
```

Expected: `siftelo 0.2.0`, exit 0. Then continue with section 7.

## 3. Build the wheel from source (only when no published wheel is available)

Build the wheel from a source tree. The build below uses the `setuptools` already installed in the
interpreter, so it needs no network access. Check that it is 84.1.0 or newer, the minimum in `pyproject.toml`:
`python -c "import setuptools; print(setuptools.__version__)"`. The release build uses `setuptools` 84.2.1.
Earlier candidates were built with 80.9.0, which has known advisories, and are superseded.

```powershell
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

Then install it into a new virtual environment, with no index, exactly as in section 2.3, using `dist\siftelo-0.2.0-py3-none-any.whl`.
A wheel you built yourself has no published checksum to compare. Keep it separate from the release files. Wheel
bytes depend on the source line endings, so a build from a CRLF checkout differs from the release wheel, which
was built from an LF export (see `LIMITATIONS.md`, L-25).

Building the wheel from the source tree writes `build/` and `src/siftelo.egg-info/` there. Build from a
copy if you need the tree left clean.

Avoid `pip install .` on a machine without network access: it runs the build in an isolated environment
and downloads the build backend.

## 4. Install from the source distribution

The source distribution contains the same package, the tests, the synthetic examples and the beta
documents. Verify it first with the source-distribution check in section 2.2. Extract it only after that check printed
`SDIST OK` (Windows) or the sdist's `OK` line (Linux); do not extract it after a mismatch. Then extract it into a new
folder and build the wheel as in section 3. Do not
install from an unpacked source folder into a system-wide Python.

## 5. Run without installing (source tree)

From the root of a copy of the source tree, in PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m siftelo --version
python -m siftelo --project-root <path-to-repo> --handoff <handoff.md>
```

`--project-root` must contain its own `.git` directory or pointer file. Siftelo does not search upward.

## 6. Verify the installed command

```powershell
.venv\Scripts\siftelo.exe --help
.venv\Scripts\siftelo.exe --version
```

Then run the synthetic demonstration in `beta/QUICKSTART.md`. The demonstration exit codes (3, and 1 for the
stale build) are the expected results.

**Generating and checking are different steps.** `siftelo template` prints an unfilled handoff template to stdout and
exits **0**. That exit code means only that the text was printed; nothing was checked. The command accepts only `-h`
and `--help`; any other argument is refused with exit 2. The safe creation commands (no overwrite, UTF-8 without a
byte-order mark) are in `README.md` under "Starter template".

Checking a copy with `siftelo --project-root <repo> --handoff <file>` is a separate step. A copy that is still unfilled
normally exits **3** (review required) under valid verification conditions, because its Branch and HEAD values are
empty. A higher-priority result takes precedence: a contradiction (exit 1) or an input error (exit 2). Exit 0 from a
check still does not mean verified readiness.

The handoff must be inside the approved project root (`--project-root`). A handoff outside it exits 2. When the
working-tree status is inspected successfully, an untracked handoff that Git does not ignore makes the report
`Working tree dirty: yes`. A handoff that Git ignores does not.

Complete the file, then run the check on it. See `beta/STRUCTURED-HANDOFF.md` for the supported grammar.

## 7. Uninstall

```powershell
.venv\Scripts\python.exe -m pip uninstall siftelo
```

Or delete the virtual environment folder.

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| A hash does not match `SHA256SUMS.txt` | **Do not install that file.** Download it again from the `v0.2.0` release page. If it still does not match, report it and stop. |
| Exit 3, and the report says the project root has no `.git` of its own | The folder is not the root of a Git repository (Siftelo does not search upward). Point `--project-root` at the folder that holds `.git`. |
| Exit 2 | The handoff or manifest could not be processed (the report's `## Errors` section says why), or the command line was wrong (the usage message goes to stderr). |
| The report shows Git-related items as `unknown` | Git could not be run or its output was refused. Confirm that `git --version` works in the same terminal. |
| The Repository section shows `Working tree dirty: unknown (not inspected)` | The working tree was not inspected, so the tool makes no claim about it. The `Why not inspected:` line gives the reason. `unknown` never means clean. |
| `pip` tries to reach the network | You used `pip install .` or `pip wheel` without `--no-build-isolation`. Use the commands in sections 2.3 or 3. |
| Exit 3 on the demonstration builds | Expected: the handoffs list pending approvals and unverified claims. Exit 3 is not a failure. |

## 9. Inspecting the local 0.3.0rc1 candidate (reviewers only)

The candidate is not published, so there is no download page, no release `SHA256SUMS.txt` and no package-index name for it.
This section is for a reviewer who was handed the candidate files directly. Do not give these files to end users.

1. Put `siftelo-0.3.0rc1-py3-none-any.whl` and the `SHA256SUMS.txt` that came with it in one new folder. Obtain the expected
   checksum from the person who built the candidate over a channel that is separate from the files themselves.
2. Verify the wheel exactly as in section 2.2, using the candidate's file name. **Do not install if the check fails.**
3. Install into a new virtual environment offline, as in section 2.3: `python -m pip install --no-index --no-deps <wheel>`.
4. Check: `siftelo --version` must print `siftelo 0.3.0rc1`; `siftelo --help` exits 0. The report `schema_version` is still 3.
5. The checksum is specific to one build. A wheel built on another operating system or from another commit can differ and
   still be correct; see `beta/BUILD-PROCEDURE.md` for what is and is not reproducible.

Installing from a package index (`pip install siftelo`) does not work today for any version. If a release is ever published
there, this guide will be updated; until then any such command would not find the project.
