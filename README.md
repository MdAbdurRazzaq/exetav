# Exetav

> **Ground your next move.**
>
> Built for developers. Grounded in evidence.

Exetav (display wordmark: `exetav`) is a lightweight, deterministic, local-first developer tool that verifies Markdown
AI-agent handoffs against actual Git repository evidence before development continues. It is a small, **read-only**
command-line preflight. It answers one question:

> Does this Markdown handoff still match the real Git repository?

An open-source product by Marsh Technologies. The name is a coined word, inspired by the Greek idea of careful
examination; it is not a literal Greek word.

**Exetav was called Siftelo.** Siftelo 0.1.0 and 0.2.0 are published under the old name and stay as released. Exetav is a
separate Python distribution with its own package (`exetav`) and command (`exetav`); it installs nothing named `siftelo`.
The old command, `python -m siftelo` and `import siftelo` are **not** provided by Exetav: if you used them, change your
commands and imports (see [`beta/MIGRATING-FROM-SIFTELO.md`](beta/MIGRATING-FROM-SIFTELO.md)). The rename itself changes no verification rule, exit
code, readiness rule or approval rule. The intentional corrections since 0.2.0 are described in the release notes.
Use the project's GitHub links below; these do not establish the availability of a separate website.

It reads the handoff, an optional JSON manifest and the repository. It reports each factual
reference with a conservative status and an overall outcome. It is designed not to run project tests,
not to write to the repository or to any other file, and not to run commands or programs supplied by the
repository; it runs only a fixed set of read-only Git commands (see `beta/SECURITY-GUIDANCE.md`). The test suite
checks these behaviours for the cases it covers. It uses only the Python standard library.

**New here?** Start with [`beta/START-HERE-EXETAV.md`](beta/START-HERE-EXETAV.md): install, a synthetic
demonstration and the expected results, for Windows and Linux.

**Version: Exetav 0.3.2.** This document describes Exetav 0.3.2, a security and correctness release. Publication status: see the project's [GitHub releases page](https://github.com/MdAbdurRazzaq/exetav/releases); this document does not state that a `v0.3.2` release exists. It is a beta, not a production certification. The JSON schema and exit codes are unchanged; some inputs now give a different result, as described in [`beta/RELEASE-NOTES-0.3.2.md`](beta/RELEASE-NOTES-0.3.2.md). **If you use 0.3.1 or earlier, read "Users of earlier versions" there.** This document does not describe a package-index install. Hosted validation results are described under "Tested and untested", each with the commit it ran at; a result for one commit does not validate another commit.
The changes since Siftelo 0.2.0 are in [`beta/RELEASE-NOTES-0.3.0.md`](beta/RELEASE-NOTES-0.3.0.md), [`beta/RELEASE-NOTES-0.3.1.md`](beta/RELEASE-NOTES-0.3.1.md) and [`beta/RELEASE-NOTES-0.3.2.md`](beta/RELEASE-NOTES-0.3.2.md); how the release files are built is
in [`beta/BUILD-PROCEDURE.md`](beta/BUILD-PROCEDURE.md). Exetav 0.3.1 was published as the [`v0.3.1` GitHub prerelease](https://github.com/MdAbdurRazzaq/exetav/releases/tag/v0.3.1) (2026-12-17), from commit `2489639`. The repository is `MdAbdurRazzaq/exetav` (renamed from `siftelo`).

**Historical: Siftelo 0.2.0 was published as the [GitHub prerelease `v0.2.0`](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0)** (published 2026-12-01; not on PyPI) and is the
last release published under the name Siftelo (historical). The earlier release, **0.1.0** (early public beta), remains published and unchanged;
it receives no backported fixes. Pre-publication wording in the packaged documents ("release candidate", "not published",
"hosted CI not run") is a historical record. Since 0.1.0 it adds: JSON report `schema_version` 3
(tri-state `repository.dirty`; see `beta/JSON-REPORT-V3.md`), a `git-metadata` `unknown` result instead of a crash
when Git cannot report where its metadata lives, an `unknown` result instead of a crash when the operating system
refuses access to Git metadata, evidence or referenced files, every `HEAD:`/`Commit:`/`SHA:` and `Branch:` line
checked on its own, decorated metadata (a bold key or a backtick-quoted value) read instead of silently ignored, and a Markdown
coverage notice, and the optional `template` command (`siftelo template` in 0.2.0, `exetav template` from 0.3.0). The consumer-visible changes are listed in
`beta/RELEASE-NOTES-0.2.0.md` (a pre-publication record). Hosted CI [run 46499949582](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/46499949582) on the 0.2.0 source passed all six
jobs (GitHub-hosted Ubuntu and Windows, Python 3.11, 3.12 and 3.13). See "Tested and untested" for the local and
independent results and for what has not been run.

**Not a sandbox.** Exetav reduces specific risks it has tested. It does not make an untrusted
repository safe to open, and a result is not a security decision or an approval.

## Install

### Exetav 0.3.2

Get the files from the [`v0.3.2` release on the project's GitHub releases page](https://github.com/MdAbdurRazzaq/exetav/releases): download
`exetav-0.3.2-py3-none-any.whl` (the wheel, required) and `SHA256SUMS.txt` into one new folder. The source distribution
(`exetav-0.3.2.tar.gz`) is optional and is verified separately. **Use only files from that release.** If the release or these files are not
there, no release is available from this document: do not use a copy from any other source, and do not install from a package index (this document does not describe one). Do not mix these files with the Siftelo 0.2.0 files.

**Do not install the wheel unless the check below succeeds. If a hash does not match, do not install that file.**

Windows (PowerShell), in the folder that holds the files:

```powershell
$line = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'exetav-0\.3\.1-py3-none-any\.whl$' }
$expected = ($line -split '\s+')[0]
$actual = (Get-FileHash -Algorithm SHA256 .\exetav-0.3.2-py3-none-any.whl).Hash
if ($line -and $actual -eq $expected) { 'WHEEL OK' } else { 'WHEEL MISMATCH: do not install' }
```

```powershell
# Only after the check printed WHEEL OK.
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\exetav-0.3.2-py3-none-any.whl
.\.venv\Scripts\exetav.exe --version
```

Linux (bash), in the folder that holds the files:

```bash
grep 'exetav-0\.3\.1-py3-none-any\.whl$' SHA256SUMS.txt | sha256sum -c -
```

```bash
# Only after the check printed "exetav-0.3.2-py3-none-any.whl: OK".
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./exetav-0.3.2-py3-none-any.whl
.venv/bin/exetav --version
```

Expected output of the version command: `exetav 0.3.2`. A matching hash proves only that the file equals the line in the
`SHA256SUMS.txt` you downloaded with it; it does not prove who made either file. The command is `exetav`, and `python -m exetav` works too.
The full guide, including the source-tree route and troubleshooting, is `beta/INSTALLATION.md`.

### Siftelo 0.2.0 (historical release, published under the old name; for migration only)

From the [`v0.2.0` GitHub release](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0). Download
`siftelo-0.2.0-py3-none-any.whl` (the wheel, required) and `SHA256SUMS.txt` into one folder. The source distribution
(`siftelo-0.2.0.tar.gz`) is optional; download it only if you want it, and verify it separately (step 3).
Do not mix these files with the 0.1.0 release files.

**Do not install the wheel unless step 2 prints `WHEEL OK`. If a hash does not match, do not install that file.**
Download it again, and report the mismatch if it still does not match.

Windows (PowerShell), in the folder that holds the files:

```powershell
# 2. Verify the wheel (required). Install only if this prints WHEEL OK.
$line = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'siftelo-0\.2\.0-py3-none-any\.whl$' }
$expected = ($line -split '\s+')[0]
$actual = (Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0-py3-none-any.whl).Hash
if ($line -and $actual -eq $expected) { 'WHEEL OK' } else { 'WHEEL MISMATCH: do not install' }
```

```powershell
# 3. Verify the optional source distribution (only if you downloaded it).
$line2 = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'siftelo-0\.2\.0\.tar\.gz$' }
$expected2 = ($line2 -split '\s+')[0]
$actual2 = (Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0.tar.gz).Hash
if ($line2 -and $actual2 -eq $expected2) { 'SDIST OK' } else { 'SDIST MISMATCH: do not install' }
```

```powershell
# 4. Install the wheel, only after step 2 printed WHEEL OK.
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\siftelo-0.2.0-py3-none-any.whl
.\.venv\Scripts\siftelo.exe --version
```

Linux (bash), in the folder that holds the files:

```bash
# 2. Verify the wheel (required). Continue only if this prints "siftelo-0.2.0-py3-none-any.whl: OK".
grep 'siftelo-0\.2\.0-py3-none-any\.whl$' SHA256SUMS.txt | sha256sum -c -
```

```bash
# 3. Verify the optional source distribution (only if you downloaded it). Extract it only if this prints OK.
grep 'siftelo-0\.2\.0\.tar\.gz$' SHA256SUMS.txt | sha256sum -c -
```

Run the install block below only if the wheel check in step 2 printed `siftelo-0.2.0-py3-none-any.whl: OK`.

```bash
# 4. Install the wheel, only after step 2 printed OK.
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./siftelo-0.2.0-py3-none-any.whl
.venv/bin/siftelo --version
```

If a check prints `MISMATCH`, `FAILED` or an error, or prints nothing, do not install. The check that finds no
matching line exits with an error, so an absent wheel line is not a pass.

Expected output of the version command: `siftelo 0.2.0`. The full walk-through is `beta/START-HERE-EXETAV.md`;
the full install guide, including the source-tree route and troubleshooting, is `beta/INSTALLATION.md`.

## Run

The commands in this section are for **Exetav 0.3.2** (`exetav`). With the published Siftelo 0.2.0 the same options are used with the `siftelo` command.

```powershell
exetav --project-root <repo> --handoff <handoff.md> [--manifest <manifest.json>] [--format json|markdown]
```

- `--project-root`: the approved root. Project content (handoff, links, evidence, manifest) is read
  only inside it. The root must hold its own `.git` directory or pointer file; Exetav does not
  search upward.
- `--handoff` and `--manifest`: relative to the project root, or absolute and inside it.
- `--format`: `markdown` (default) or `json`, written to stdout. There is no output-file option;
  redirect stdout if you want a copy.
- `--allow-external-git-metadata`: approves Git metadata outside the root (linked worktrees,
  `--separate-git-dir`). Off by default. Approve only metadata you control. It does not approve project content
  outside the root.

### Exit codes

| code | outcome | meaning |
|---|---|---|
| 0 | `no_contradiction_detected` | the checks found no contradiction. **This is not verified readiness** and authorises nothing. |
| 1 | `contradiction_found` | at least one `stale` or `rejected` item |
| 2 | `error` | the handoff or manifest could not be processed, or the usage was wrong |
| 3 | `review_required` | nothing contradicted, but items are unknown, unverified, pending or blocked |

Both output formats carry a `readiness` object with `verified_readiness: false` and
`authorizes_actions: false`. Exetav does not certify readiness and does not authorise an action.

### Starter template (optional)

`exetav template` prints an unfilled Markdown handoff template to stdout, using the existing supported grammar.
It reads no repository, runs no subprocess and makes no network call. Its Branch and HEAD values are empty. It is not a
required format; see `beta/STRUCTURED-HANDOFF.md`.

Two different steps have two different results:

- **Generating** the template (`exetav template`) prints text and exits **0**. Exit 0 there means only that the text
  was printed. Nothing was read from a repository or checked.
- **Checking** a copy of the template (`exetav --project-root <repo> --handoff <file>`) normally exits **3** (review
  required) under valid verification conditions, because its Branch and HEAD values are empty and its items are
  `unknown`. A higher-priority result takes precedence: a contradiction (exit 1) or an input error (exit 2). An unfilled
  copy is never reported as verified.

The handoff must be inside the approved project root (the `--project-root` folder). A handoff outside it exits 2.
When the working-tree status is inspected successfully, an untracked handoff that Git does not ignore makes the report
say `Working tree dirty: yes` (`dirty: true` in JSON). A handoff that Git ignores does not.

**Keeping the handoff out of the working-tree check.** A new handoff is an untracked file, so the first check of it
reports the working tree as changed, which is an `unknown` finding: the check exits 3 unless a higher-priority result (a contradiction, exit 1, or an input error, exit 2) applies. Committing it is not the answer: a commit
moves HEAD, so a `HEAD:` line written before the commit is then `stale`. To keep the handoff and manifest out of the check
without committing them, list them in `.git/info/exclude`, Git's local ignore file that is never committed (you edit it;
Exetav never writes it), for example the two lines `handoff.md` and `manifest.json`. When nothing else has changed, the
report then says `Working tree dirty: no`. Since SIF-DEV-010 the working-tree finding says so when the handoff or manifest
is itself the untracked change. This works only for untracked files; a file Git already tracks is not affected.

**Text encoding.** The handoff and the manifest are read as UTF-8. Exactly one optional leading UTF-8 byte-order mark is accepted
(before SIF-DEV-010 it hid the first line of a handoff); two or more leading marks are refused with exit 2 and nothing is checked
(SIF-DEV-010A). UTF-16 and UTF-32 text is refused with exit 2 (`... is not UTF-8 text`)
and nothing is checked. Which encoding `>` and `Out-File` write depends on the PowerShell version and its settings (Windows
PowerShell 5.1 documents UTF-16 LE as its default; the shell used for SIF-DEV-010 had a UTF-8 default, so that default was
not reproduced, while `Out-File -Encoding Unicode` was tested and is refused). The creation command below writes UTF-8
whatever the shell's defaults are, so prefer it to `exetav template > handoff.md` in PowerShell. Other bytes that are not valid UTF-8 are replaced and
named in an `unknown` finding with the first line that holds one; that finding makes the check exit 3 (review required) when no
higher-priority contradiction (exit 1) or input error (exit 2) applies.

The command accepts only the standard help options, `-h` and `--help`. Any other argument, such as `--format` or
`--project-root`, is refused with exit 2.

Create a new handoff file without overwriting an existing one, inside the project root. PowerShell (Windows PowerShell
5.1 or PowerShell 7). This writes UTF-8 without a byte-order mark, and it fails if `handoff.md` already exists. If
`exetav` is not on `PATH`, use the full path to `exetav.exe` in the virtual environment:

```powershell
$path = Join-Path (Get-Location) 'handoff.md'
$text = (exetav template) -join "`n"
$bytes = (New-Object System.Text.UTF8Encoding $false).GetBytes($text + "`n")
$file = [System.IO.File]::Open($path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
try { $file.Write($bytes, 0, $bytes.Length) } finally { $file.Dispose() }
```

Linux and macOS (bash). `noclobber` makes the redirection fail if `handoff.md` already exists:

```bash
set -o noclobber
exetav template > handoff.md
```

## Statuses

| status | meaning |
|---|---|
| `verified_metadata` | checked against Git metadata, file existence, or a SHA-256 match |
| `stale` | a recorded fact contradicts the repository now (includes missing files) |
| `rejected` | a reference points outside the root (symlink, junction, `..`, absolute, device name, colon); not followed |
| `unknown` | cannot be established safely here (detached HEAD, dirty tree, blocked Git metadata, ...) |
| `agent_reported` | the handoff author's claim, a test-success statement, or a manifest-recorded approval. **Not verified.** |

## Demonstration

This walk-through uses the **published Siftelo 0.2.0** files and its `siftelo` command. Exetav 0.3.0 uses the same steps with `exetav` and `exetav-0.3.1` file names.

The demonstration takes about five minutes and uses two made-up repositories. The builder is in the source
distribution (`examples/`), not in the wheel, so verify `siftelo-0.2.0.tar.gz` (step 3 above) and extract it first, only after its check printed OK. The complete commands for
Windows and Linux, with the expected exit code for each run, are in `beta/START-HERE-EXETAV.md` (sections 4 and 5).

In short (Windows, PowerShell, in the folder that holds the downloaded files and the virtual environment):

Verify the source distribution first (step 3 above). Extract it only after this prints `SDIST OK`:

```powershell
$line2 = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match 'siftelo-0\.2\.0\.tar\.gz$' }
$expected2 = ($line2 -split '\s+')[0]
$actual2 = (Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0.tar.gz).Hash
if ($line2 -and $actual2 -eq $expected2) { 'SDIST OK' } else { 'SDIST MISMATCH: do not extract' }
```

Extract and build only after `SDIST OK`:

```powershell
mkdir src
tar -xzf .\siftelo-0.2.0.tar.gz -C .\src
python .\src\siftelo-0.2.0\examples\build_demo.py .\demo
python .\src\siftelo-0.2.0\examples\build_demo.py .\demo-stale --stale
.\.venv\Scripts\siftelo.exe --project-root .\demo\interrupted-work --handoff handoff.md --manifest manifest.json
.\.venv\Scripts\siftelo.exe --project-root .\demo-stale\interrupted-work --handoff handoff.md --manifest manifest.json
```

The correct build exits **3** (a person should review the listed items). The stale build exits **1** (a recorded
fact no longer matches the repository). `beta/QUICKSTART.md` explains each step.

## Name and compatibility

### Siftelo to Exetav (0.3.0, EXE-DEV-011)

| item | Siftelo 0.1.0 and 0.2.0 (published) | Exetav 0.3.0 |
|---|---|---|
| product name | Siftelo | Exetav |
| console command | `siftelo` | `exetav`. There is **no** `siftelo` command. |
| module invocation | `python -m siftelo` | `python -m exetav`. `python -m siftelo` is **not** provided. |
| Python distribution | `siftelo` | `exetav` (a different distribution: not an upgrade of `siftelo`) |
| import package | `siftelo` | `exetav`. `import siftelo` is **not** provided. |
| `--version` output | `siftelo 0.2.0` | `exetav 0.3.0` |
| Markdown report title | `# Siftelo Handoff Preflight` | `# Exetav Handoff Preflight` |
| JSON `schema` | `siftelo/preflight-report`, `schema_version` 3 | **unchanged**: `siftelo/preflight-report`, `schema_version` 3 |
| manifests and handoffs | supported formats | same formats; input handling and findings can differ as described in the 0.3.0 release notes |

Intentional breaks: every old invocation path above is removed on purpose, so scripts, CI jobs and code that call `siftelo`,
`python -m siftelo` or `import siftelo`, or match the old Markdown title or `siftelo 0.x` version text, must be changed. The
two distributions own different files, so they can be installed together (`beta/MIGRATING-FROM-SIFTELO.md`).

### TraceCue to Siftelo (0.1.0, historical)

Siftelo was called TraceCue during development (milestones TRC-004 to TRC-013; earlier milestones
used the name agent-project-navigator). The rename is listed below. No verification logic, exit code, readiness rule or approval rule changed.

| before (TRC-004 to TRC-013, as TraceCue) | now (Siftelo 0.1.0 and later) |
|---|---|
| `python -m tracecue` | `python -m siftelo` |
| console command `tracecue` | `siftelo` (no alias kept) |
| import path `tracecue` | `siftelo` |
| distribution name `tracecue` | `siftelo` |
| JSON `schema` `tracecue/preflight-report` | `siftelo/preflight-report` (`schema_version` 2 in 0.1.0; 3 from 0.2.0, see `beta/JSON-REPORT-V3.md`) |
| Markdown title `# TraceCue Handoff Preflight` | `# Siftelo Handoff Preflight` |

Consumers that match the JSON `schema` string or the module, command or distribution name must
update them. Earlier names (`agent-project-navigator`, `apn-*`) are historical; the milestone
identifiers in reports and test comments are kept as references.

## Tested and untested

**Exetav 0.3.2.** All 12 hosted configurations, including Git 2.32.0, passed at the released commit `883899003516cff8bff016d2daca35cb01db45fa`, in a private pre-publication run; one macOS Intel job ran in a second attempt. Details, local and independent results and what this does not establish are in `beta/LIMITATIONS.md`, section 1.

**Exetav 0.3.1 hosted validation.** All 12 configurations passed at the released commit `2489639d63aa798be144dc244b75841cc9d06a65` in [run 50066598501](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50066598501), across two attempts: ten in attempt 1, and the two macOS Apple silicon jobs (Python 3.11 and 3.13), which no runner had picked up, in an owner-approved second attempt that ran only those two. The configurations are Ubuntu, Windows and macOS Apple silicon on Python 3.11, 3.12 and 3.13, macOS Intel on Python 3.11 and 3.13, and Git 2.32.0 on Ubuntu 22.04 with Python 3.13. Each ran 839 tests from the repository and from the extracted source distribution with no failures; skips are platform-specific.

**Released files.** The files of the [`v0.3.1` GitHub prerelease](https://github.com/MdAbdurRazzaq/exetav/releases/tag/v0.3.1) were built on Windows. The released wheel is byte-identical to the wheel the three hosted Windows jobs built. Linux and macOS builds of the same commit give a wheel with different bytes. The source distribution is reproducible by content within an operating system family, not by archive bytes (`beta/BUILD-PROCEDURE.md`). After publication, ChatGPT independently installed the released wheel on Linux and verified both entry points, `exetav` and `python -m exetav` (reported to the owner; not produced in this workspace). The released files were not installed on macOS.

The earlier run [50000515981](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50000515981) at `4eac4f7` (11 standard jobs, without Git 2.32.0) is superseded by the result above.

**Exetav 0.3.0 results.** Earlier development runs below used `0.3.0rc1`; the final version change affects version reporting, not verification behavior.

- Linux, Python 3.13.5, Git 2.47.3 (independent review, EXE-DEV-012A source tree `24450116`): 799 tests, 770 passed, 29 skipped, 0 failures. The subsequent editorial-only corrections do not change runtime code, tests, dependencies or workflows. This is not hosted validation or a build of the release artifacts.

- Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this workspace, EXE-DEV-011 rename): 799 tests, 782 passed, 17 skipped, 0 failures. The accepted baseline `a4b71ec` is 782 tests (765 passed, 17 skipped); the 17 added tests cover the Exetav package identity and the removal of the old invocation paths. A differential of the accepted baseline (module `siftelo`) against this tree (module `exetav`) over 65 comparisons with asserted exit codes and contents found 29 byte-identical and 36 differing only in declared product-name changes (Markdown title, help and version text, template and suggestion wording), 0 unexpected and no exit-code change. The 34-case differential against v0.2.0 is unchanged (23 identical, 11 expected, 0 unexpected). The independent Linux run above covers the final-version source before the editorial-only corrections; no hosted run covers that source yet.
- Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this workspace, SIF-DEV-010): 765 tests, 748 passed, 17 skipped, 0 failures (the SIF-DEV-005A baseline of 725 tests gave 708 passed, 17 skipped, 0 failures, reproduced here on a clean export before any change). The 40 new tests are in three files (`test_sif_dev010_*.py`); one existing test fixture (`test_unreadable_manifest_is_an_input_error`) was adjusted because the manifest loader now reads bytes. The 34-case differential against v0.2.0: 23 identical, 11 expected, 0 unexpected (unchanged). The 99 harness self-tests ran with the baseline export supplied: 2 skipped, 0 failures. The two records below are the earlier ones.
- Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this workspace, after SIF-DEV-005A): 725 tests, 708
  passed, 17 skipped (POSIX-only file names and permission bits, and two case-sensitive-file-system tests), 0 failures.
  The extracted source distribution ran the same 725 tests (18 skipped: the CI-driver test needs `beta/proposed-ci`, which
  the sdist does not carry). The strengthened differential against the v0.2.0 source: 34 cases, 23 identical, 11 expected
  differences, 0 unexpected. (The earlier SIF-DEV-003 figure was 713 tests; SIF-DEV-005 added 11 tests.)
- Linux, Debian 12 container, Python 3.11.2, Git 2.39.5, case-sensitive file system (agent-reported, SIF-DEV-005, run in
  this workspace; not a hosted run): 725 tests, 691 passed, 34 skipped (Windows-only and case-insensitive-only tests, and
  one test that needs a Git with the `worktree-prune` maintenance task), 0 failures. The 34-case differential: 27
  identical, 7 expected, 0 unexpected; the same 34 cases under simulated case-insensitive resolution: 23 identical,
  11 expected, 0 unexpected. This is **not** the independent Linux review below.
- **GitHub-hosted results for the candidate (stated as accepted in the SIF-DEV-010 authorisation; this workspace did not query GitHub, so they are not independently re-verified here).**
  Run `47554566645` at `94dd5dd` (historical failure, kept): 3 of 11 jobs passed, 8 failed. After the SIF-DEV-005 corrections,
  run `47639155514` at `cb8878e`: 7 of 11 passed and the four macOS jobs failed at the driver's skip comparison. Run
  `47647212496` at `bc2ef39` (the SIF-DEV-007 correction): all four active macOS jobs passed. The runtime source is
  identical at `cb8878e` and `bc2ef39`. Together these show successful hosted coverage of all 11 configurations, **not** one
  successful full-matrix run at one commit. Per-run detail and what it does and does not establish: `beta/CI-PLAN.md`.
- Linux, Python 3.13.5, Git 2.47.3 (independent review of SIF-DEV-002B, not produced in this workspace): the 705-test
  predecessor of this candidate, 677 passed, 28 skipped, 0 failures. That historical run preceded the 8 version-consistency tests; the later independent Linux run above includes them. The skip counts refer to their respective runs.
- **Not run:** any hosted runner for the SIF-DEV-010 corrections (they changed runtime source, so the hosted coverage above
  applies to the runtime source of `bc2ef39`, not to this tree); a single full-matrix run at one final commit; an
  exact-commit release build; the cause of the two earlier macOS findings (L-31, L-32) was never established, and the
  macOS jobs that now pass do not explain it; every operating system, Python and Git version outside the matrix. A hosted
  matrix at one final commit is a separate step; this document does not claim that it has passed.

The tables and bullets below were recorded for 0.2.0 and 0.1.0 and are kept as written.

| item | status |
|---|---|
| Python | 0.2.0 hosted run 46499949582: 3.11.9, 3.12.10 and 3.13.17 on Windows; 3.11.18, 3.12.16 and 3.13.18 on Ubuntu (all six jobs passed). 0.2.0 local: 3.13.3 (Windows 11, agent-reported) and 3.13.5 (Linux, independent review). Not run for 0.2.0 locally: 3.11 and 3.12. |
| Git | 0.2.0 hosted run 46499949582: Git 2.56.1 on Ubuntu and 2.56.1.windows.1 on Windows (as recorded by the runner). 0.2.0 local: 2.52.0 (Windows 11, agent-reported) and 2.47.3 (Linux, independent review). Hosted runners used Git 2.56.1 for 0.1.0 history. The 2.32 minimum is a design target, **untested**. |
| Operating systems | 0.2.0: GitHub-hosted Ubuntu (`ubuntu-latest`) and Windows (`windows-latest`) runners, all six jobs passed; local Windows 11 (agent-reported) and Linux (independent review). macOS: **not run**. |

Test results by platform. The first lines are historical results for the **published 0.1.0 release** and are kept
unchanged. The 0.2.0 results follow them. The bullets marked "candidate" were recorded before publication and are kept
as written.

- Windows 11, Python 3.13.3, Git 2.52.0: 227 tests, all passed.
- Linux, Python 3.13.5, Git 2.47.3 (independent review, TRC-014A): 226 passed, 1 skipped (a
  Windows-specific test), 0 failures.
- GitHub-hosted runs, **0.1.0 history only; not a result for the 0.2.0 candidate** (manual run 45613575986 on commit `a83d15d`, TRC-017): Ubuntu and Windows, Python 3.11, 3.12
  and 3.13. Each of the six jobs ran 227 tests and passed, and each ran the offline install and the eight CLI
  demonstration checks.

- **0.2.0 [hosted run 46499949582](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/46499949582) (published source at commit `56128a2`), GitHub-hosted Ubuntu and Windows, Python 3.11,
  3.12 and 3.13:** all six jobs passed. In each job the approved CI driver ran the 465-test suite in the repository and
  again from the extracted source distribution, and every driver check passed (including two clean-build wheel
  reproductions, the offline install, and the eight demonstration checks). The hosted logs record test counts, not skip
  counts, so the five POSIX-only skips on Windows are not confirmed by them. The hosted archive checksums differ from
  the published assets; see `beta/LIMITATIONS.md`, L-25.
- **0.2.0 release candidate (pre-publication record, kept as written), Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this
  workspace):** 465 tests: 460 passed and 5 were skipped (the POSIX permission-bit tests, which need a POSIX system),
  0 failures. The local wheel and source-distribution build, offline installation and synthetic demonstrations were
  also run here. **Not run for this candidate here:** macOS, other Python versions, other Git versions, and
  GitHub-hosted runners.
- **0.2.0 release candidate (pre-publication record), Linux, Python 3.13.5, Git 2.47.3, unprivileged account (independent review,
  not produced in this workspace):** 465 tests discovered, 460 passed, 5 Windows-only skips, 0 failures, in 17.306
  seconds. All five POSIX permission-bit tests passed. The reviewer also confirmed the offline installation and the
  installed template checks.
- **Preceding candidate (TRC-023C, version string 0.1.0, 399 tests), Linux, Python 3.13.5, Git 2.47.3, unprivileged
  user (independent review, not produced in this workspace):** 394 passed, 5 Windows-specific tests skipped, 0
  failures; the five POSIX permission-bit tests passed and the wheel installed offline. This is evidence for the
  predecessor of 0.2.0, not for 0.2.0 itself.

Both 0.1.0 runs covered the extracted-sdist tests, the offline installation, the CI driver and the eight
CLI demonstration checks (two synthetic examples, correct and stale builds, Markdown and JSON).

## Privacy and security

- The source contains no network code, and Exetav does not write files. Its report can contain absolute local paths,
  the branch name, changed file names (up to 200) and quoted handoff lines. Read `beta/PRIVACY.md`
  before you share a report.
- Read `beta/SECURITY-GUIDANCE.md` before you point Exetav at a repository you do not control.
- Vulnerability reporting: see `SECURITY.md`. Do not open a public issue for a security problem.
- Feedback and bug reports: GitHub Issues, as described in `CONTRIBUTING.md`. Use synthetic examples only.

## Limitations

**New in 0.3.2.** These change results compared with 0.3.1:

- Without `--allow-external-git-metadata`, a symbolic link or junction inside the Git metadata (other than `hooks` and
  `lfs`) that leads outside the root, an outside `commondir`, or a `.git` that itself resolves outside the root now
  blocks Git inspection (exit 3).
- On Windows, a junction anywhere in the working tree that leads outside the root, including in an ignored folder,
  means no working-tree status. The flag does not change this: it approves Git metadata, not project content.
- A `Branch:` value is compared exactly: only spaces and tabs end it, and only a matching pair of quotes is removed.
  A line such as `Branch: "main` is now `stale`.

Exetav is still not a sandbox. These checks run before Git, so they cannot stop a change made in between, and they
do not see hard links or bind mounts (`beta/LIMITATIONS.md`, L-40 to L-42).

The most important limits (full list in `beta/LIMITATIONS.md`):

- Only exact `Blocked:` / `Blocker:` markers are read as blockers. Free-form wording is not inferred.
- Fenced and indented code blocks are skipped. Link checks confirm existence only.
- Repositories with per-worktree config, filters (for example Git LFS), includes or alternates get
  no working-tree status. This is deliberate and can look noisy.
- Exetav ignores system and global Git configuration, so on Windows a checkout that Git converted from LF to
  CRLF (`core.autocrlf=true`) can be listed as modified while plain `git status` says clean. It is reported,
  never hidden. A `.gitattributes` or a repository-local `core.autocrlf` gives a machine-independent answer
  (`beta/QUICKSTART.md`, section 4.1).
- `Branch:`, `HEAD:`, `Commit:` and `SHA:` are read in plain, quoted, single-backtick and bold-key forms; a recognised
  line with an unreadable value, or a key in unsupported emphasis, is an `unknown` warning, never silently ignored
  (`beta/QUICKSTART.md`, section 4.2a).
- Every `HEAD:`, `Commit:` and `SHA:` line is a claim about the **current** revision. Historical revisions have no
  syntax and are not read (`beta/QUICKSTART.md`, section 4.2).
- Submodules are not inspected. Reports are heuristic and may miss unusual phrasing.
- **A reference written as `file:line`.** In an Evidence section `src/a.py:42` is `rejected` (a colon in a path can name an
  NTFS alternate data stream) and exits 1, although the handoff does not contradict anything. The rule is a security
  boundary and is unchanged; since SIF-DEV-010 the suggestion says what to write instead. `src/a.py#L10` in backticks is
  `stale` (a link's `#fragment` is removed, a backticked path's is not). A target that starts with letters and a colon and has
  no slash before it (`a.py:42`, `C:\x`, `C:/x`) is read as a URL-like scheme and ignored without a finding. See
  `beta/LIMITATIONS.md` L-35 and L-36.
- **New in 0.3.0.** Changed file names are read exactly from Git's NUL-delimited status. A reference
  whose letter case differs from the file system's stored name is now `stale` (it used to verify on Windows and
  macOS), and one whose spelling cannot be established is `unknown`; a reference to a directory is still not
  inspected (`unknown`). A stale reference may show a staged-rename
  candidate as a suggestion; that is text only and proves nothing. Details: `beta/LIMITATIONS.md`.
- A file that exists, or whose SHA-256 matches a recorded hash, is **not** evidence that what it says is true or
  current. Exetav does not verify deployment health, readiness, test success or security. See
  `beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md` for a synthetic example (a `404` observation: exit 3, then exit 1 once the
  file is altered).

## Tests

Standard `unittest`, using temporary synthetic Git repositories:

```powershell
python -m unittest discover -s tests
```

The suite contains 907 tests in 0.3.2 (839 in 0.3.1; 799 at 0.3.0; 782 at the accepted baseline plus 17 identity and namespace tests in `tests/test_exe_dev011_identity.py`; 765 at SIF-DEV-010; 725 at SIF-DEV-005A; 713 before SIF-DEV-005; 465 in 0.2.0). Tests that need one platform are skipped on the other. On the Windows 11 machine
used for the candidate (agent-reported), the 5 POSIX permission-bit tests are skipped and the 4 tests that remove access
with a Windows ACL run. The accepted v0.2.0 independent Linux validation (Linux, Python 3.13.5, Git 2.47.3, unprivileged
account) ran the 5 POSIX permission-bit tests, and they passed; its 5 skips were Windows-only tests (see "Tested and
untested"). The hosted runs on GitHub-hosted Windows and Ubuntu passed the full suite, but their logs record test counts,
not skip counts. The permission tests are skipped
when run as root, because root ignores permission bits.

## Licence and copyright

Licensed under the Apache License, Version 2.0. See `LICENSE`.
Copyright 2026 Marsh. The notice is in `NOTICE`, which ships in the wheel and the source
distribution alongside `LICENSE`. The owner has given a good-faith confirmation of rights and provenance (not an absolute warranty); see `beta/LICENSING.md`.

## Scope

A local proof of value for a beta. It does not include an MCP adapter, a database, a dashboard,
cloud sync, test execution, or readiness certification. This document does not describe a package-index install: none is established here, no
account or publisher is recorded and the name is not reserved (`beta/LIMITATIONS.md` L-38).
