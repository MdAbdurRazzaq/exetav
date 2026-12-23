# Exetav: continuous-integration plan (active, manual trigger only)

> **Hosted results for the candidate (accepted results, recorded in SIF-DEV-010 from its authorisation; this workspace did not query GitHub).** Run 47554566645 (SIF-DEV-004, commit `94dd5dd`): 3 of 11 jobs passed, 8 failed (historical failure, kept). Run 47639155514 (commit `cb8878e`): 7 of 11 passed; the four macOS jobs failed at the driver's skip comparison. Run 47647212496 (commit `bc2ef39`): all four active macOS jobs passed. The runtime source is identical at `cb8878e` and `bc2ef39`. Together: successful hosted coverage of all 11 configurations, **not** one successful full-matrix run at one commit. The first-run macOS findings (L-31, L-32) were never explained. See "Hosted results after SIF-DEV-005" at the end. The SIF-DEV-010 changes altered runtime source and have not run on a hosted runner.
>
> **Version note.** This document describes Exetav `0.3.2`. Publication status: see the project's GitHub releases page. Statements about Siftelo `0.2.0` are historical records of the release published under the old name. This document does not state whether any release page, package-index project or website exists: check the project's GitHub releases page. Hosted-validation results are quoted only where they are recorded in `beta/LIMITATIONS.md` and `README.md`; none is claimed here for the final commit. The workflow and driver below were prepared for 0.3.0 and have **not** been run at a final commit. Everything below that says "six jobs" and "465 tests" describes the 0.2.0 run; the 0.3.0 changes are in the section "Changes for the 0.3.0 candidate". The workflow reports hashes in its job logs and uploads no artifact, so it does not retain downloadable release files (see `beta/BUILD-PROCEDURE.md` section 7).

Status: the workflow is in `.github/workflows/ci-manual-validation.yml` and has run twice on GitHub-hosted runners:
run [45613575986](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/45613575986) (0.1.0 history, all six jobs
passed) and run [46499949582](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/46499949582) (0.2.0 at commit
`56128a2`, all six jobs passed). The 0.2.0 release is [v0.2.0](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0). It runs only when a
person starts it from the Actions tab. It never runs on a push or a pull request. Nothing here publishes, uploads
or tags anything.

## Files

- `.github/workflows/ci-manual-validation.yml`: the workflow. Manual trigger only, six jobs, read-only, no artifacts
  and no cache.
- `beta/proposed-ci/ci_check.py`: the driver that does every check. It is portable (Windows and Linux) and runs
  without a shell. It was run locally on Windows 11 (TRC-014, TRC-014A, TRC-016B, TRC-017). Linux results come from
  an independent review of the TRC-014 candidate, not from this workspace. The hosted result is run 45613575986
  (listed in `README.md`, "Tested and untested").

## Goal

Show that the source passes its tests, that the wheel reproduces and the source distribution works, that the
installed command runs, and that the demonstrations exit with the expected codes. CI does not certify readiness
and does not replace human review.

## Matrix

| Axis | Values | Why |
|---|---|---|
| OS | `windows-latest`, `ubuntu-latest` | Local Windows 11 (3.13.3) and Linux (3.13.5, independent review) have run the suite. The GitHub-hosted runs (TRC-017 and run 46499949582) passed on `windows-latest` and `ubuntu-latest`. |
| Python | 3.11, 3.12, 3.13 | `requires-python >=3.11`. All three passed on GitHub-hosted runners (TRC-017 and run 46499949582). Only 3.13 has been run on a local machine. |
| Git | the runner's default Git | The tool needs Git 2.32 or newer by design. Run 46499949582 used Git 2.56.1 (Ubuntu) and 2.56.1.windows.1 (Windows). The floor is untested. |

Six jobs in total. At most three run at once, and each job has a 20-minute timeout.

## Trigger, permissions and cost

- Trigger: `workflow_dispatch` only. There is no push or pull-request trigger, so nothing runs without a person
  starting it.
- Permissions: `contents: read`. No secrets. No deployment or publication credentials.
- No artifact upload and no cache. Results are read from the job logs.
- Cost: GitHub Free, no payment method on file (checked on 2026-11-25). Included compute covers about 31 runs of
  the expected cost and about 12 runs of the worst case. Without a payment method, Actions stops once the included
  compute is used up; it is not billed. See `beta/LIMITATIONS.md`, L-21.

## What the driver checks, in order

Every command below must give the expected exit code. Any other code fails the job, with the last lines of its
output.

1. Record the Python version and `git --version`.
2. Run the unit tests in the repository: `python -m unittest discover -s tests`, expected 0. The job log shows the
   `Ran N tests` line.
3. Build the wheel and the source distribution twice, each from a clean copy of the distribution inputs, with
   `SOURCE_DATE_EPOCH` set to the commit time. The two wheel hashes must match. The sdist hash is reported only.
4. Check the wheel's contents: only the `exetav` package and the `exetav-<version>.dist-info` metadata, with the single `exetav` console entry point and nothing named `siftelo`; the licence file present; the
   metadata carries `License-Expression: Apache-2.0`.
5. Extract the sdist into a new folder and run the unit tests there, expected 0. The job log shows the `Ran N tests`
   line for this run too.
6. Rebuild the wheel from the extracted sdist. Its hash must match the clean-copy wheel.
7. Create a fresh virtual environment and install the wheel with `--no-index --no-deps`. Run `exetav --version`
   (expected `exetav <version>`; `python -m exetav --version` must print the same and `python -m siftelo` must not exist) and `exetav --help`, both expected 0.
8. Build the two demonstrations from the extracted sdist's `examples/`: the correct build and the `--stale` build.
   Run `exetav` on each example, in Markdown and JSON. Expected: correct build 3, stale build 1.
9. Write the wheel, the sdist, `SHA256SUMS.txt` and the demonstration reports to the artifacts folder. The workflow
   prints `SHA256SUMS.txt` into the job log.

Each job also logs the runner image, the platform, the Python executable, the pip and Git versions, and the
installed setuptools version.

## Actions, pinned and reviewed as far as possible

Each action is pinned to a full commit SHA, with the release tag as a comment.

| Action | Pinned tag | Runtime | Pinned commit |
|---|---|---|---|
| `actions/checkout` | v7.0.1 | node24 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | v7.1.0 | node24 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |

Earlier pins (checkout v4.4.0, setup-python v5.6.0, and upload-artifact v4.6.2) used the deprecated node20
runtime and were replaced. `upload-artifact` is no longer used, because the workflow uploads nothing.

Scope of the review (TRC-016B): the bundled entry points (`dist/index.js` for checkout; `dist/setup/index.js` and
`dist/cache-save/index.js` for setup-python) and their `@actions/*` dependencies were inspected statically. The
bundles were not rebuilt from source and were not executed. The cache post-step does nothing unless a `cache`
input is set, and the workflow sets none. No advisory was found for these tags in the GitHub advisory data or
OSV. A pinned commit only fixes which code runs; it is not a safety verdict. Before activation, the owner reviewed the
action code at these commits and approved it for the completed 0.2.0 hosted validation (run 46499949582). Any change to
a pin needs owner review before the next hosted run.

## Build backend

- The workflow installs `setuptools==84.2.1` with `--only-binary=:all: --require-hashes --no-deps`, from the
  official package index (PyPI). The wheel checksum is listed in the workflow file.
- The minimum in `pyproject.toml` is `setuptools>=84.1.0`. That excludes the affected releases: GHSA-h35f-9h28-mq5c
  / CVE-2026-59890 (fixed in 83.0.0; the earlier 80.9.0 pin falls in this range) and GHSA-xmj3-9gf7-h52w (affected
  from 38.2.2 up to 84.1.0).
- The earlier release candidate (TRC-014A and TRC-015A) was built with setuptools 80.9.0. The current release
  build uses 84.2.1, so the release baseline was re-established in TRC-016B; the new checksums are in the
  TRC-016B report, not in this file.
- The driver calls the setuptools backend directly. No separate `build` frontend is installed.

## Network use

- The GitHub actions use the network: `actions/checkout` fetches the repository, and `actions/setup-python`
  provisions Python on the runner.
- The `pip install` of the pinned setuptools downloads from PyPI, and is verified by hash.
- The build and the offline wheel install (`--no-index`) use no network.

## What the plan does not do

- It does not publish to any package index, create a release, post a comment, or tag a version.
- It does not run any tool on a handoff from outside the repository.
- It does not use secrets, caches or artifact uploads.

## Open items

- Any change to the pinned action code needs owner review before the next hosted run. Setuptools 84.2.1 is
  approved in TRC-016B.
- The first hosted run (run 45613575986) and the 0.2.0 hosted run (run 46499949582) each passed all six jobs. The
  Linux result from the independent review is not a hosted run.
- GitHub parsed and ran the workflow in TRC-017. No local YAML parser has been run on it.
- Generated setuptools metadata (`PKG-INFO`, `setup.cfg`, `*.egg-info`) stays in the sdist on purpose. It is normal
  setuptools output (TRC-013).

## Changes for the 0.3.0 candidate (SIF-DEV-003; prepared, not run)

- **Version.** The driver reads the version from `pyproject.toml`; there is no second copy. A test pins `pyproject.toml`, the
  package `__version__` and the driver together.
- **Inputs.** The clean copies are made with LF line endings, so a CRLF Windows checkout builds the same wheel as an LF checkout
  (`--line-endings preserve` disables this for diagnosis). Cause and scope: `beta/BUILD-PROCEDURE.md`.
- **Timeouts.** One unittest run may take 3600 s (the Windows 11 machine needed about 15 minutes for 705 tests, and 949 s for 724 in SIF-DEV-005; the 0.2.0 hosted
  Windows driver step took 266 to 405 s for 465 tests, twice). The job limit is 60 minutes, up from 20.
- **Test reporting.** Both test runs are verbose; each writes its log and a per-test skip inventory, and the driver fails if the
  skip lines do not add up to the reported skip count or if the repository and the sdist ran different tests.
- **Package checks.** Exact wheel member set, `RECORD` hashes, metadata (name, canonical PEP 440 version, `Requires-Python`,
  licence expression and files, no `Requires-Dist`), no credential patterns or local development paths, sdist top-level
  allow-list and forbidden path components, a clean environment holding only `exetav`, and the new deployment-evidence
  demonstration (exit 3, then 1).
- **Differential.** With `--baseline-src` (an LF export of the `v0.2.0` tag's `src`), the driver runs the 99 harness self-tests (90 before SIF-DEV-005) and
  the strengthened 34-case differential (`beta/proposed-ci/differential/`). The workflow passes it on every job.
- **Optional jobs.** `include_macos` adds `macos-15` (Apple silicon) and `macos-15-intel` with Python 3.11 and 3.13, all standard
  runners that are free for public repositories. `include_git_floor` adds `ubuntu-22.04` with Git 2.32.0 built from the
  SHA-256-verified release tarball. Both default to off. The Git 2.32.0 job has never run; its build step may need adjusting.
- **Unchanged.** Manual trigger only, `contents: read`, no secrets, no artifact upload, no cache, the two action pins (still the
  latest releases, no published advisory), setuptools 84.2.1 with hashes (still the latest release, no published advisory).

## SIF-DEV-005: corrections after hosted run 47554566645 (local, not yet run on a hosted runner)

Hosted run [47554566645](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/47554566645) of the candidate (`94dd5dd`): the three
Windows jobs passed; the three Ubuntu jobs, the four macOS jobs and the Git 2.32.0 job failed. Nothing was published or released.

| finding | what failed | what is established | local correction |
|---|---|---|---|
| R08 | Ubuntu: `test_wrong_case_directory_component_becoming_verified_is_caught` | **Confirmed.** On a case-sensitive file system a wrong-case reference does not resolve, so the mutation changes no output | capability probe (not an OS name), a deterministic case overlay for the differential (`--case-overlay`, simulation only) and a second, simulated 34-case pass in the driver; comparator and permitted-change rules unchanged |
| R09 | macOS: `test_composed_and_decomposed_unicode_are_different_names_and_not_normalised` | Exetav's status parser is exact (**confirmed**). Why only the composed name reached Git's index on macOS is **a hypothesis** (Git precomposes command-line arguments) | names staged through stdin; the strict test skips by index-content capability; byte-level and oracle tests added; no normalisation added |
| R10 | macOS: `test_config_worktree_detected_when_path_contains_glob_characters` (`status_inspected=True`) | **Cause not established.** The fixture was fragile (**confirmed**: a hand-made `.git/worktrees/w1` without `gitdir` is stale to Git and `git worktree prune` removes it, which reproduces the hosted symptom). That Git's background maintenance did this on macOS is **a hypothesis**, not reproduced | genuine linked-worktree fixture, maintenance disabled in test Git runs, fixture-integrity assertions with a self-diagnosing message; the security boundary and its assertion are unchanged |
| R11 | Git 2.32.0 tarball: `curl: (92) HTTP/2 stream 0 was not closed cleanly` | a single unretried HTTP/2 download | `fetch_git_source.sh`: HTTP/1.1, 3 attempts per URL, 900 s budget, three official kernel.org URLs, pinned SHA-256 retained, a mismatch is never retried (not yet exercised against the real hosts) |
| R12 | evidence step failed after a driver failure | **Confirmed.** It read files that exist only after a full success | `record_evidence.py`: reports partial evidence after a failure (the driver's failure stays the failure); fails when a successful driver left required evidence missing |

Local results after the SIF-DEV-005 corrections (before SIF-DEV-005A, which added one product test, 725 in all): Windows 11, Python 3.13.3, Git 2.52.0: the complete driver passed (724 tests, 17 skipped; the extracted
sdist 724, 18 skipped; 99 harness self-tests, 2 skipped; 29 CI-tool self-tests; 34-case differential 23 identical, 11 expected, 0 unexpected).
Debian 12 container, Python 3.11.2, Git 2.39.5: 724 tests, 34 skipped, 0 failures; harness 99 tests, 0 skipped; differential 27/7/0 real and 23/11/0 simulated.
The macOS findings need a macOS measurement; the stored proposal (a diagnostic workflow) is **not** part of this repository and has not been requested or run.

### SIF-DEV-005A: macOS diagnostic inside this workflow (local, not yet run on a hosted runner)

GitHub dispatches a manual workflow only if it exists on the default branch, so no separate diagnostic workflow was added. The optional
macOS jobs (`include_macos`) gained two steps that run **before** the driver, with the inputs, pins, permissions, trigger and runners unchanged:

1. `beta/proposed-ci/macos_diagnostic.py` (standard library only, synthetic data in temporary directories, no network, 30 s per subprocess, at most 20
   repetitions, 420 s deadline). R09: the original `update-index --cacheinfo` argument staging, stdin staging and `git add`, each with
   `core.precomposeunicode` true, false and default; index entries, `ls-files -z` and `status -z` bytes, and whether `_parse_status_z` returns exactly them.
   R10: a genuine linked-worktree fixture evaluated with the candidate **and the v0.2.0 baseline**: fixture presence and metadata paths before and after,
   `status_inspected`, and whether `git status` ran (a `git` shim on `PATH`). The old hand-made entry is measured as a control. Results: conclusive (exit 0),
   finding (1), inconclusive (2); a measurement error is never reported as success. No cause is asserted for the original macOS failure.
2. The targeted tests, with top-level module names (`unittest discover -s tests -p ...`; the tests import `helpers` as a module): the R09 module once and the R10 boundary class five times.

The driver step runs afterwards whatever the diagnostic did (`!cancelled()` and the backend and baseline steps succeeded). The R09 strict test now skips only when
Git holds **exactly one** of the two expected index entries; zero, unexpected or more than two entries fail it, and its raw-output oracle must be non-empty.
Intended next hosted run: one dispatch with `include_macos` and `include_git_floor` both true (11 jobs).


## Hosted results after SIF-DEV-005 (recorded in SIF-DEV-010)

> **Historical.** The 11-configuration matrix and requirement in this section applied to the 0.3.0 candidate. The 0.3.1
> release required 12 (see "Exetav 0.3.1 release validation" below).

These three results are accepted results stated in the SIF-DEV-010 authorisation. They were not re-queried from GitHub in this workspace,
so the table is a record of what was stated, not an independent verification.

| run | commit | result | what it establishes |
|---|---|---|---|
| 47554566645 | `94dd5dd` | 3 of 11 passed (the Windows jobs); 8 failed | historical failure, kept; led to SIF-DEV-005 |
| 47639155514 | `cb8878e` | 7 of 11 passed; the four macOS jobs failed at the driver's skip comparison | the Windows, Ubuntu and Git 2.32.0 jobs passed (the seven that did not fail are the 3 Windows, 3 Ubuntu and 1 Git 2.32.0 job: derived from 11 minus the four macOS failures) |
| 47647212496 | `bc2ef39` | all four active macOS jobs passed | the SIF-DEV-007 correction (`bc2ef39`) fixed the macOS skip comparison; the runtime source is identical at `cb8878e` and `bc2ef39` |

**What this does and does not show.** Every one of the 11 configurations has passed on a hosted runner, but in two runs at two commits. It is
**not** a single successful full-matrix run at one final commit, and it covers the runtime source of `bc2ef39`. SIF-DEV-010 changed runtime
source (`src/exetav/textio.py` (then `src/siftelo/textio.py`) is new; `preflight.py` and `manifest.py` changed), so none of these runs covers the current tree.

**Required before any release:** after the final identity and the release candidate are approved, one hosted run of the full matrix
(`include_macos` and `include_git_floor` both true, 11 jobs) at the final commit, with the run id and the eleven job results recorded.
The cause of the first-run macOS findings (L-31, L-32) was never established; passing macOS jobs do not explain it.

## Exetav 0.3.1 release validation (recorded after publication)

[run 50066598501](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50066598501) at commit `2489639d63aa798be144dc244b75841cc9d06a65` with `include_macos` and `include_git_floor` true: all 12
configurations passed. Attempt 1 passed ten; the two cancelled macOS Apple silicon jobs passed in attempt 2. Released as
the [`v0.3.1` GitHub prerelease](https://github.com/MdAbdurRazzaq/exetav/releases/tag/v0.3.1). The sections above are earlier records and are kept as written.

## Jobs cancelled by the infrastructure before they ran

A hosted job can be cancelled because no runner picks it up. It then has tested nothing: the run is incomplete and the
release stays blocked. A targeted retry is allowed only when **all** of these are true, checked **before** retrying for
**every** job the retry command would run again:

1. The job's conclusion is `cancelled`, it ran **no step** and was assigned no runner, and GitHub's annotation gives an
   infrastructure reason (for example "not acquired by Runner of type hosted").
2. No job in the run **failed**. A job that executed any step is not covered, whatever its conclusion.
3. The owner specifically authorises the retry, naming the run and each of those jobs.

`gh run rerun <run-id> --failed` takes every failed or cancelled job in the run. Use it only if each of them has been
checked and named; otherwise do not use it. If any one job does not qualify or is not authorised, do not retry it.

Then:

- Retry once, in the same run, at the same commit and with the same inputs: `gh run rerun <run-id> --failed`, or
  `gh run rerun --job <job-id>` for one job. Do not dispatch a new workflow or change the candidate.
- Check that the new attempt executed only the authorised jobs, and read their logs against the usual criteria.
- Keep the first attempt's record. Report the result as passing across two attempts, not as one clean run.
- If a retried job is cancelled again or fails, stop. Any further retry needs a new owner decision.

**A test failure is never waived** by this procedure, and it never turns a failed check into an infrastructure problem.
Every required configuration must have a successful result before publication.
