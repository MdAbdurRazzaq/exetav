# Siftelo: continuous-integration plan (active, manual trigger only)

> **Release-candidate note (SIF-DEV-003).** This source tree is the local, unpublished release candidate `0.3.0rc1`. The currently supported public release is **0.2.0** (GitHub prerelease `v0.2.0`). The workflow and driver were prepared for the candidate in SIF-DEV-003; they have **not** been run for it. Everything below that says "six jobs" and "465 tests" describes the 0.2.0 run; the changes for the candidate are listed in the section "Changes for the 0.3.0 candidate".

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
4. Check the wheel's contents: only the `siftelo` package and its metadata; the licence file present; the
   metadata carries `License-Expression: Apache-2.0`.
5. Extract the sdist into a new folder and run the unit tests there, expected 0. The job log shows the `Ran N tests`
   line for this run too.
6. Rebuild the wheel from the extracted sdist. Its hash must match the clean-copy wheel.
7. Create a fresh virtual environment and install the wheel with `--no-index --no-deps`. Run `siftelo --version`
   (expected `siftelo 0.2.0`) and `siftelo --help`, both expected 0.
8. Build the two demonstrations from the extracted sdist's `examples/`: the correct build and the `--stale` build.
   Run `siftelo` on each example, in Markdown and JSON. Expected: correct build 3, stale build 1.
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
- **Timeouts.** One unittest run may take 3600 s (the Windows 11 machine needed about 15 minutes for 705 tests; the 0.2.0 hosted
  Windows driver step took 266 to 405 s for 465 tests, twice). The job limit is 60 minutes, up from 20.
- **Test reporting.** Both test runs are verbose; each writes its log and a per-test skip inventory, and the driver fails if the
  skip lines do not add up to the reported skip count or if the repository and the sdist ran different tests.
- **Package checks.** Exact wheel member set, `RECORD` hashes, metadata (name, canonical PEP 440 version, `Requires-Python`,
  licence expression and files, no `Requires-Dist`), no credential patterns or local development paths, sdist top-level
  allow-list and forbidden path components, a clean environment holding only `siftelo`, and the new deployment-evidence
  demonstration (exit 3, then 1).
- **Differential.** With `--baseline-src` (an LF export of the `v0.2.0` tag's `src`), the driver runs the 90 harness self-tests and
  the strengthened 34-case differential (`beta/proposed-ci/differential/`). The workflow passes it on every job.
- **Optional jobs.** `include_macos` adds `macos-15` (Apple silicon) and `macos-15-intel` with Python 3.11 and 3.13, all standard
  runners that are free for public repositories. `include_git_floor` adds `ubuntu-22.04` with Git 2.32.0 built from the
  SHA-256-verified release tarball. Both default to off. The Git 2.32.0 job has never run; its build step may need adjusting.
- **Unchanged.** Manual trigger only, `contents: read`, no secrets, no artifact upload, no cache, the two action pins (still the
  latest releases, no published advisory), setuptools 84.2.1 with hashes (still the latest release, no published advisory).
