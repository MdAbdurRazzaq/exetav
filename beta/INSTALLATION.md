# Siftelo 0.2.0 release candidate: installation

Status: 0.2.0 **release candidate, not published**. The files are given to named testers with a `SHA256SUMS.txt`.
They are not on a GitHub release or any package index.

**Candidate and published release.** This guide installs the 0.2.0 candidate files. The published release is still
0.1.0, with files named `siftelo-0.1.0-...` and its own `SHA256SUMS.txt`; do not mix the two sets of files or
their checksums. The report `schema_version` tells you which you are running: 2 for 0.1.0, 3 for 0.2.0
(`siftelo --format json`). A wheel you build yourself from this source tree is also named `siftelo-0.2.0-...` but is
not the candidate wheel unless its SHA-256 matches the candidate `SHA256SUMS.txt` (see section 3).

## 1. Requirements

| requirement | tested | declared or designed for | not tested |
|---|---|---|---|
| Python | 0.2.0 candidate: 3.13.3 (Windows 11, agent-reported); 3.13.5 (Linux, independent review). 0.1.0 history only: 3.11, 3.12 and 3.13 on GitHub-hosted Windows and Ubuntu runners | `>=3.11` (declared) | 0.2.0 on 3.11 and 3.12; 0.2.0 on GitHub-hosted runners (not run) |
| Git | 2.52.0 (Windows 11, agent-reported); 2.47.3 (Linux, independent review) | 2.32 or newer (design target; the trust boundary relies on features from 2.32) | every other version, including the 2.32 floor |
| Operating system | Windows 11 (agent-reported) and Linux (independent review) | Windows and Linux | macOS (not run) |
| Dependencies | none | standard library only | none |

Tested results are in the README ("Tested and untested"). For the 0.2.0 candidate source distribution, the Linux
result is an independent review (465 tests discovered, 460 passed, 5 Windows-only skips, 0 failures), and the Windows
11 result is agent-reported from this workspace (465 discovered, 460 passed, 5 POSIX-only skips). Hosted CI has not
been run for this candidate. Earlier Linux results (TRC-014 and TRC-023C) and hosted runs were for earlier releases.

Siftelo uses only the Python standard library. Nothing is downloaded at run time.

## 2. Supplied wheel first (recommended)

Use the candidate wheel you were given. Do not build your own copy unless no wheel is available for your use
(section 3). Every step below runs with no network access once the files are on disk.

### 2.1 Get the candidate files

Put the files you were given into one new folder, for example `C:\siftelo-download`:

* `siftelo-0.2.0-py3-none-any.whl`, the wheel;
* `siftelo-0.2.0.tar.gz`, the source distribution (optional, for the demonstration and for review);
* `SHA256SUMS.txt`, the checksums for both files, supplied with them.

### 2.2 Verify the checksums before installing

Compute the hashes, then compare each one with its line in `SHA256SUMS.txt`:

```powershell
cd C:\siftelo-download
Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0-py3-none-any.whl, .\siftelo-0.2.0.tar.gz
Get-Content .\SHA256SUMS.txt
```

The hash must match the line for that file exactly. If it does not match, do not install the file. Ask for it
again from the person who supplied it, and report the mismatch.

### 2.3 Install into a new isolated environment, offline

A new virtual environment keeps Siftelo out of the system-wide Python. `--no-index` and `--no-deps` stop pip from
contacting any index and from installing anything else, because Siftelo has no dependencies:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --no-index --no-deps .\siftelo-0.2.0-py3-none-any.whl
```

On Linux, use `python3 -m venv .venv` and `.venv/bin/python -m pip install --no-index --no-deps ./siftelo-0.2.0-py3-none-any.whl`.

### 2.4 Check the installed command

```powershell
.venv\Scripts\siftelo.exe --version
```

Expected: `siftelo 0.2.0`, exit 0. Then continue with section 7.

## 3. Build the wheel from source (only when no published wheel is available)

Build the wheel from a source tree. The build below uses the `setuptools` already installed in the
interpreter, so it needs no network access. Check that it is 84.1.0 or newer, the minimum in `pyproject.toml`:
`python -c "import setuptools; print(setuptools.__version__)"`. The candidate build uses `setuptools` 84.2.1.
Earlier candidates were built with 80.9.0, which has known advisories, and are superseded.

```powershell
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

Then install it into a new virtual environment, with no index, exactly as in section 2.3, using `dist\siftelo-0.2.0-py3-none-any.whl`.
A wheel you built yourself has no supplied checksum to compare. Keep it separate from the candidate files. Wheel
bytes depend on the source line endings, so a build from a CRLF checkout differs from the candidate wheel, which
was built from an LF export (see `LIMITATIONS.md`, L-25).

Building the wheel from the source tree writes `build/` and `src/siftelo.egg-info/` there. Build from a
copy if you need the tree left clean.

Avoid `pip install .` on a machine without network access: it runs the build in an isolated environment
and downloads the build backend.

## 4. Install from the source distribution

The source distribution contains the same package, the tests, the synthetic examples and the beta
documents. To use it, extract it into a new folder and build the wheel as in section 3. Do not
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

To start a handoff, create a new file from the unfilled template. The template checks nothing, and an unfilled copy
is review required under normal valid verification conditions. The command accepts only `-h` and `--help`; any other
argument is refused with exit 2. The safe creation commands (no overwrite, UTF-8 without a byte-order mark) are in
`README.md` under "Starter template". Complete the file, then run `siftelo` on it. See
`beta/STRUCTURED-HANDOFF.md` for the supported grammar.

## 7. Uninstall

```powershell
.venv\Scripts\python.exe -m pip uninstall siftelo
```

Or delete the virtual environment folder.

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| A hash does not match `SHA256SUMS.txt` | Do not install that file. Ask for it again from the person who supplied it. If it still does not match, report it. |
| Exit 3, and the report says the project root has no `.git` of its own | The folder is not the root of a Git repository (Siftelo does not search upward). Point `--project-root` at the folder that holds `.git`. |
| Exit 2 | The handoff or manifest could not be processed (the report's `## Errors` section says why), or the command line was wrong (the usage message goes to stderr). |
| The report shows Git-related items as `unknown` | Git could not be run or its output was refused. Confirm that `git --version` works in the same terminal. |
| The Repository section shows `Working tree dirty: unknown (not inspected)` | The working tree was not inspected, so the tool makes no claim about it. The `Why not inspected:` line gives the reason. `unknown` never means clean. |
| `pip` tries to reach the network | You used `pip install .` or `pip wheel` without `--no-build-isolation`. Use the commands in sections 2.3 or 3. |
| Exit 3 on the demonstration builds | Expected: the handoffs list pending approvals and unverified claims. Exit 3 is not a failure. |
