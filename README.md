# Siftelo

> **Clarity before action.**

Siftelo is a small, **read-only** command-line preflight. It answers one question:

> Does this Markdown handoff still match the real Git repository?

It reads the handoff, an optional JSON manifest and the repository. It reports each factual
reference with a conservative status and an overall outcome. It is designed not to run project tests,
not to write to the repository or to any other file, and not to run commands or programs supplied by the
repository; it runs only a fixed set of read-only Git commands (see `beta/SECURITY-GUIDANCE.md`). The test suite
checks these behaviours for the cases it covers. It uses only the Python standard library.

**New here?** Start with [`beta/START-HERE-SIFTELO.md`](beta/START-HERE-SIFTELO.md): install, a synthetic
demonstration and the expected results, for Windows and Linux.

**Status: 0.2.0 release candidate, not published.** The published release is still **0.1.0** (early public beta, a
wheel and a source distribution on the GitHub release, not on PyPI). This tree is version 0.2.0. It has not been
pushed, tagged, released or uploaded anywhere, so a wheel or source distribution built from it is a **candidate**
and its files (`siftelo-0.2.0-...`) are not a published release. Since 0.1.0 it adds: JSON report `schema_version` 3
(tri-state `repository.dirty`; see `beta/JSON-REPORT-V3.md`), a `git-metadata` `unknown` result instead of a crash
when Git cannot report where its metadata lives, an `unknown` result instead of a crash when the operating system
refuses access to Git metadata, evidence or referenced files, every `HEAD:`/`Commit:`/`SHA:` and `Branch:` line
checked on its own, decorated metadata (a bold key or a backtick-quoted value) read instead of silently ignored, and a Markdown
coverage notice, and the optional `siftelo template` command. The proposed release notes, including every
consumer-visible change, are in `beta/RELEASE-NOTES-0.2.0.md`. The exact candidate source distribution was
independently reviewed on Linux (465 tests discovered, 460 passed, 5 Windows-only skips, 0 failures) and was
agent-reported on Windows 11 in this workspace (465 discovered, 460 passed, 5 POSIX-only skips). Hosted CI for this
candidate has not been run or authorised;
see "Tested and untested" for what has and has not been run.

**Not a sandbox.** Siftelo reduces specific risks it has tested. It does not make an untrusted
repository safe to open, and a result is not a security decision or an approval.

## Install

From the candidate files you were given (0.2.0 is not on any release page or index). Check both the wheel and the
source distribution against the `SHA256SUMS.txt` supplied with them first, then install the wheel into a new virtual
environment with no network access. Do not mix them with the published 0.1.0 files.

Windows (PowerShell):

```powershell
Get-FileHash -Algorithm SHA256 .\siftelo-0.2.0-py3-none-any.whl, .\siftelo-0.2.0.tar.gz
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\siftelo-0.2.0-py3-none-any.whl
.\.venv\Scripts\siftelo.exe --version
```

Linux (bash):

```bash
sha256sum siftelo-0.2.0-py3-none-any.whl siftelo-0.2.0.tar.gz
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./siftelo-0.2.0-py3-none-any.whl
.venv/bin/siftelo --version
```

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
It reads no repository, runs no subprocess and makes no network call. Its Branch and HEAD values are empty. An
unfilled copy is review required under normal valid verification conditions (exit 3, with `unknown` findings). It is
never reported as verified. Generating the template does not mean that anything was checked. It is not a required
format; see `beta/STRUCTURED-HANDOFF.md`.

The command accepts only the standard help options, `-h` and `--help`. Any other argument, such as `--format` or
`--project-root`, is refused with exit 2.

Create a new handoff file without overwriting an existing one. PowerShell (Windows PowerShell 5.1 or PowerShell 7).
This writes UTF-8 without a byte-order mark, and it fails if `handoff.md` already exists. If `siftelo` is not on
`PATH`, use the full path to `siftelo.exe` in the virtual environment:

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
distribution (`examples/`), not in the wheel, so extract `siftelo-0.2.0.tar.gz` first. The complete commands for
Windows and Linux, with the expected exit code for each run, are in `beta/START-HERE-SIFTELO.md` (sections 4 and 5).

In short (Windows, PowerShell, in the folder that holds the downloaded files and the virtual environment):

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

| item | status |
|---|---|
| Python | 0.2.0 candidate: 3.13.3 (Windows 11, agent-reported) and 3.13.5 (Linux, independent review). Other Python versions: **not run** for this candidate. 3.11, 3.12 and 3.13 on GitHub-hosted runners: **0.1.0 history only**. |
| Git | 0.2.0 candidate: 2.52.0 (Windows 11, agent-reported) and 2.47.3 (Linux, independent review). Hosted runners used Git 2.56.1 for 0.1.0 history. The 2.32 minimum is a design target, **untested**. |
| Operating systems | 0.2.0 candidate: Windows 11 (agent-reported) and Linux (independent review). macOS: **not run**. Ubuntu and Windows GitHub-hosted runners: **0.1.0 history only**. |

Test results by platform. The first three lines are historical results for the **published 0.1.0 release** and are
kept unchanged; the 0.2.0 candidate is listed after them.

- Windows 11, Python 3.13.3, Git 2.52.0: 227 tests, all passed.
- Linux, Python 3.13.5, Git 2.47.3 (independent review, TRC-014A): 226 passed, 1 skipped (a
  Windows-specific test), 0 failures.
- GitHub-hosted runs, **0.1.0 history only; not a result for the 0.2.0 candidate** (manual run 45613575986 on commit `a83d15d`, TRC-017): Ubuntu and Windows, Python 3.11, 3.12
  and 3.13. Each of the six jobs ran 227 tests and passed, and each ran the offline install and the eight CLI
  demonstration checks.

- **0.2.0 release candidate (unpublished), Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, produced in this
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

## Tests

Standard `unittest`, using temporary synthetic Git repositories:

```powershell
python -m unittest discover -s tests
```

The suite contains 465 tests. Tests that need one platform are skipped on the other. On the Windows 11 machine
used for the candidate, 5 POSIX permission-bit tests are skipped and the 4 tests that remove access with a Windows
ACL run. On Linux, one older Windows-specific test and the 4 ACL tests are skipped, and the POSIX permission tests
run (measured on Linux only for the preceding candidate; see "Tested and untested"). The permission tests are skipped
when run as root, because root ignores permission bits.

## Licence and copyright

Licensed under the Apache License, Version 2.0. See `LICENSE`.
Copyright 2026 Marsh. The notice is in `NOTICE`, which ships in the wheel and the source
distribution alongside `LICENSE`. The owner has given a good-faith confirmation of rights and provenance (not an absolute warranty); see `beta/LICENSING.md`.

## Scope

A local proof of value for a beta. It does not include an MCP adapter, a database, a dashboard,
cloud sync, test execution, or readiness certification. It is not published on PyPI.
