# Siftelo

> **Clarity before action.**

Siftelo is a small, **read-only** command-line preflight. It answers one question:

> Does this Markdown handoff still match the real Git repository?

It reads the handoff, an optional JSON manifest and the repository. It reports each factual
reference with a conservative status and an overall outcome. It is designed not to run project tests,
not to write to the repository or to any other file, and not to run commands or programs supplied by the
repository; it runs only a fixed set of read-only Git commands (see `beta/SECURITY-GUIDANCE.md`). The test suite
checks these behaviours for the cases it covers. It uses only the Python standard library.

**New here?** Start with [`beta/START-HERE-SIFTELO.md`](https://github.com/MdAbdurRazzaq/siftelo/blob/main/beta/START-HERE-SIFTELO.md): install, a synthetic
demonstration and the expected results, for Windows and Linux.

**Release candidate (local, unpublished): this source tree is version `0.3.0rc1`.** The currently supported public release is still
**0.2.0**, below. The candidate has not been tagged, released or uploaded to a package index, and its final identity is not
approved. Before SIF-DEV-010, its runtime source was run on GitHub-hosted runners: all 11 configurations passed, across two
runs at two commits (see "Tested and untested"; there is **no** single full-matrix run at one final commit). The SIF-DEV-010
corrections below changed runtime source and have run locally only, so a new hosted matrix is required after the final
identity and release candidate are approved. The install instructions in this README install the public 0.2.0 from its
release page. The candidate's changes are in `beta/RELEASE-NOTES-0.3.0.md` (a draft), how to inspect it is in
`beta/INSTALLATION.md` section 9, and how it is built is in `beta/BUILD-PROCEDURE.md`.

**Status: Siftelo 0.2.0 is published as the [GitHub prerelease `v0.2.0`](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0)** (published 2026-12-01; not on PyPI) and is the
**actively supported version**. The earlier release, **0.1.0** (early public beta), remains published and unchanged;
it receives no backported fixes. The GitHub release description for
v0.2.0 is the current status. Pre-publication wording in the packaged documents ("release candidate", "not published",
"hosted CI not run") is a historical record. Since 0.1.0 it adds: JSON report `schema_version` 3
(tri-state `repository.dirty`; see `beta/JSON-REPORT-V3.md`), a `git-metadata` `unknown` result instead of a crash
when Git cannot report where its metadata lives, an `unknown` result instead of a crash when the operating system
refuses access to Git metadata, evidence or referenced files, every `HEAD:`/`Commit:`/`SHA:` and `Branch:` line
checked on its own, decorated metadata (a bold key or a backtick-quoted value) read instead of silently ignored, and a Markdown
coverage notice, and the optional `siftelo template` command. The consumer-visible changes are listed in
`beta/RELEASE-NOTES-0.2.0.md` (a pre-publication record). Hosted CI [run 46499949582](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/46499949582) on the 0.2.0 source passed all six
jobs (GitHub-hosted Ubuntu and Windows, Python 3.11, 3.12 and 3.13). See "Tested and untested" for the local and
independent results and for what has not been run.

**Not a sandbox.** Siftelo reduces specific risks it has tested. It does not make an untrusted
repository safe to open, and a result is not a security decision or an approval.

## Install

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

Expected output of the version command: `siftelo 0.2.0`. The full walk-through is `beta/START-HERE-SIFTELO.md`;
the full install guide, including the source-tree route and troubleshooting, is `beta/INSTALLATION.md`.

## Run

```powershell
siftelo --project-root <repo> --handoff <handoff.md> [--manifest <manifest.json>] [--format json|markdown]
```

- `--project-root`: the approved root. Project content (handoff, links, evidence, manifest) is read
  only inside it. The root must hold its own `.git` directory or pointer file; Siftelo does not
  search upward.
- `--handoff` and `--manifest`: relative to the project root, or absolute and inside it.
- `--format`: `markdown` (default) or `json`, written to stdout. There is no output-file option;
  redirect stdout if you want a copy.
- `--allow-external-git-metadata`: approves Git metadata outside the root (linked worktrees,
  `--separate-git-dir`). Off by default. Approve only metadata you control.

### Exit codes

| code | outcome | meaning |
|---|---|---|
| 0 | `no_contradiction_detected` | the checks found no contradiction. **This is not verified readiness** and authorises nothing. |
| 1 | `contradiction_found` | at least one `stale` or `rejected` item |
| 2 | `error` | the handoff or manifest could not be processed, or the usage was wrong |
| 3 | `review_required` | nothing contradicted, but items are unknown, unverified, pending or blocked |

Both output formats carry a `readiness` object with `verified_readiness: false` and
`authorizes_actions: false`. Siftelo does not certify readiness and does not authorise an action.

### Starter template (optional)

`siftelo template` prints an unfilled Markdown handoff template to stdout, using the existing supported grammar.
It reads no repository, runs no subprocess and makes no network call. Its Branch and HEAD values are empty. It is not a
required format; see `beta/STRUCTURED-HANDOFF.md`.

Two different steps have two different results:

- **Generating** the template (`siftelo template`) prints text and exits **0**. Exit 0 there means only that the text
  was printed. Nothing was read from a repository or checked.
- **Checking** a copy of the template (`siftelo --project-root <repo> --handoff <file>`) normally exits **3** (review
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
Siftelo never writes it), for example the two lines `handoff.md` and `manifest.json`. When nothing else has changed, the
report then says `Working tree dirty: no`. Since SIF-DEV-010 the working-tree finding says so when the handoff or manifest
is itself the untracked change. This works only for untracked files; a file Git already tracks is not affected.

**Text encoding.** The handoff and the manifest are read as UTF-8. Exactly one optional leading UTF-8 byte-order mark is accepted
(before SIF-DEV-010 it hid the first line of a handoff); two or more leading marks are refused with exit 2 and nothing is checked
(SIF-DEV-010A). UTF-16 and UTF-32 text is refused with exit 2 (`... is not UTF-8 text`)
and nothing is checked. Which encoding `>` and `Out-File` write depends on the PowerShell version and its settings (Windows
PowerShell 5.1 documents UTF-16 LE as its default; the shell used for SIF-DEV-010 had a UTF-8 default, so that default was
not reproduced, while `Out-File -Encoding Unicode` was tested and is refused). The creation command below writes UTF-8
whatever the shell's defaults are, so prefer it to `siftelo template > handoff.md` in PowerShell. Other bytes that are not valid UTF-8 are replaced and
named in an `unknown` finding with the first line that holds one; that finding makes the check exit 3 (review required) when no
higher-priority contradiction (exit 1) or input error (exit 2) applies.

The command accepts only the standard help options, `-h` and `--help`. Any other argument, such as `--format` or
`--project-root`, is refused with exit 2.

Create a new handoff file without overwriting an existing one, inside the project root. PowerShell (Windows PowerShell
5.1 or PowerShell 7). This writes UTF-8 without a byte-order mark, and it fails if `handoff.md` already exists. If
`siftelo` is not on `PATH`, use the full path to `siftelo.exe` in the virtual environment:

```powershell
$path = Join-Path (Get-Location) 'handoff.md'
$text = (siftelo template) -join "`n"
$bytes = (New-Object System.Text.UTF8Encoding $false).GetBytes($text + "`n")
$file = [System.IO.File]::Open($path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
try { $file.Write($bytes, 0, $bytes.Length) } finally { $file.Dispose() }
```

Linux and macOS (bash). `noclobber` makes the redirection fail if `handoff.md` already exists:

```bash
set -o noclobber
siftelo template > handoff.md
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

The demonstration takes about five minutes and uses two made-up repositories. The builder is in the source
distribution (`examples/`), not in the wheel, so verify `siftelo-0.2.0.tar.gz` (step 3 above) and extract it first, only after its check printed OK. The complete commands for
Windows and Linux, with the expected exit code for each run, are in `beta/START-HERE-SIFTELO.md` (sections 4 and 5).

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

**0.3.0rc1 candidate (local, unpublished).** Evidence, in order of independence:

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
  predecessor of this candidate, 677 passed, 28 skipped, 0 failures. The 8 version-consistency tests added for
  `0.3.0rc1` have not run on Linux. The two skip sets (17 Windows, 28 Linux) do not overlap.
- **Not run:** any hosted runner for the SIF-DEV-010 corrections (they changed runtime source, so the hosted coverage above
  applies to the runtime source of `bc2ef39`, not to this tree); a single full-matrix run at one final commit; an independent
  review of the current suite; the cause of the two earlier macOS findings (L-31, L-32) was never established, and the
  macOS jobs that now pass do not explain it; every operating system, Python and Git version outside the matrix. A final
  hosted matrix is required after the final identity and release candidate are approved.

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
- **0.2.0 release candidate (unpublished, pre-publication record), Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this
  workspace):** 465 tests: 460 passed and 5 were skipped (the POSIX permission-bit tests, which need a POSIX system),
  0 failures. The local wheel and source-distribution build, offline installation and synthetic demonstrations were
  also run here. **Not run for this candidate here:** macOS, other Python versions, other Git versions, and
  GitHub-hosted runners.
- **0.2.0 release candidate (unpublished), Linux, Python 3.13.5, Git 2.47.3, unprivileged account (independent review,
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

- The source contains no network code, and Siftelo does not write files. Its report can contain absolute local paths,
  the branch name, changed file names (up to 200) and quoted handoff lines. Read `beta/PRIVACY.md`
  before you share a report.
- Read `beta/SECURITY-GUIDANCE.md` before you point Siftelo at a repository you do not control.
- Vulnerability reporting: see `SECURITY.md`. Do not open a public issue for a security problem.
- Feedback and bug reports: GitHub Issues, as described in `CONTRIBUTING.md`. Use synthetic examples only.

## Limitations

The most important limits (full list in `beta/LIMITATIONS.md`):

- Only exact `Blocked:` / `Blocker:` markers are read as blockers. Free-form wording is not inferred.
- Fenced and indented code blocks are skipped. Link checks confirm existence only.
- Repositories with per-worktree config, filters (for example Git LFS), includes or alternates get
  no working-tree status. This is deliberate and can look noisy.
- Siftelo ignores system and global Git configuration, so on Windows a checkout that Git converted from LF to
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
- **0.3.0 candidate (unreleased).** Changed file names are read exactly from Git's NUL-delimited status. A reference
  whose letter case differs from the file system's stored name is now `stale` (it used to verify on Windows and
  macOS), and one whose spelling cannot be established is `unknown`; a reference to a directory is still not
  inspected (`unknown`). A stale reference may show a staged-rename
  candidate as a suggestion; that is text only and proves nothing. Details: `beta/LIMITATIONS.md`.
- A file that exists, or whose SHA-256 matches a recorded hash, is **not** evidence that what it says is true or
  current. Siftelo does not verify deployment health, readiness, test success or security. See
  `beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md` for a synthetic example (a `404` observation: exit 3, then exit 1 once the
  file is altered).

## Tests

Standard `unittest`, using temporary synthetic Git repositories:

```powershell
python -m unittest discover -s tests
```

The suite contains 765 tests (725 at SIF-DEV-005A; 713 before SIF-DEV-005; 465 in 0.2.0). Tests that need one platform are skipped on the other. On the Windows 11 machine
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
cloud sync, test execution, or readiness certification. It is not published on PyPI. A possible PyPI release is
prepared but not authorised: nothing has been uploaded, no account or publisher exists, and the name is not reserved.
