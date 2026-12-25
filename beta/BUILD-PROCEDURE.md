# Exetav build procedure and reproducibility scope

Status: written in SIF-DEV-003 for Exetav `0.3.0`; the same procedure applies to 0.3.1 (EXE-DEV-003), 0.3.2 (EXE-DEV-007) and 0.4.0 (EXE-MISSION-004). It documents how the wheel and the source distribution are
built, and exactly what "reproducible" means for them. It does not publish anything.

## 1. Short version

Build with `beta/proposed-ci/ci_check.py`. It builds twice from clean LF copies of the inputs, checks the packages, rebuilds the wheel
from the source distribution, installs it offline, and runs the demonstrations. The same inputs, the same build time stamp, the same
setuptools and the same operating system family give the same wheel bytes. Different operating systems are **not** claimed to give the
same bytes. The source distribution is reproducible by content, not by archive bytes.

## 2. Why the 0.2.0 wheel hashes differed (SIF-B14)

SIF-DEV-001 found two wheel hashes for the 0.2.0 tree: the published wheel `1ded5df12b8c...da875e` and a "clean LF rebuild"
`86fd9fa8c4d4...427540`. SIF-DEV-003 downloaded the published wheel (46,097 bytes; its SHA-256 matched the release page digest and the
published `SHA256SUMS.txt`) and rebuilt the `v0.2.0` commit (`56128a251dc6...`) in isolated copies on Windows 11, Python 3.13.3,
setuptools 84.2.1 (hash-pinned), `SOURCE_DATE_EPOCH=1796044936` (that commit's time):

| input tree | wheel SHA-256 | equals the published wheel |
|---|---|---|
| LF (`git -c core.autocrlf=false archive`) | `1ded5df12b8cd2f26c52be4e62570d8afde5c519bd9f3b5a0407b2cec9da875e` | **yes, byte for byte** |
| CRLF (a checkout with `core.autocrlf=true`) | `86fd9fa8c4d447d5b81cbfe5c6d5b36d76c3ce389dec66438fcddb5a59427540` | no: 13 of 17 members differ |

In the CRLF build the differing members are the ten Python modules, `LICENSE`, `NOTICE` and `RECORD` (which records their hashes).
`METADATA`, `WHEEL`, `entry_points.txt` and `top_level.txt` are identical, and so are the member order, timestamps, compression type
and file modes. So the published wheel is exactly what the LF source of its commit builds, and the 0.2.0 discrepancy was not a
defect in the published file.

The SIF-DEV-001 hash `86fd9fa8...` was labelled as an LF export. It is the CRLF hash. Git for Windows installs `core.autocrlf=true`
system-wide, and `git archive` honours it: here `git archive 56128a2` produced CRLF in 59 of 59 files, and
`git -c core.autocrlf=false archive 56128a2` produced CRLF in none. SIF-DEV-001's report does not record how its tree was made, so
that is the explanation consistent with every measurement, not a recorded fact.

**A second, independent cause.** setuptools writes `PKG-INFO`/`METADATA` through a text-mode file, so a build on Windows has CRLF line
endings in `METADATA` whatever the source line endings are (the published wheel's `METADATA` has CRLF on all 268 lines; setuptools
84.2.1 `_core_metadata.write_pkg_info`). A Linux build writes LF there. A wheel built on Linux therefore differs from one built on
Windows from the same source. This was derived from the setuptools source and the Windows observation; no Linux build was run in this
workspace. It is consistent with the hosted Linux wheels of run 46499949582 differing from the published wheel (L-25).

## 3. The candidate build procedure

1. Use a clean environment with Python 3.11 or newer and only `setuptools==84.2.1` installed from the hash-pinned requirement
   (`--only-binary=:all: --require-hashes --no-deps`; the two hashes are in `.github/workflows/ci-manual-validation.yml`).
2. From the repository root run:
   `python beta/proposed-ci/ci_check.py --artifacts <new-empty-directory>`
   Optionally add `--baseline-src <LF export of the v0.2.0 src directory>` for the differential, and `--source-date-epoch <n>` outside a
   Git checkout.
3. The build time stamp (`SOURCE_DATE_EPOCH`) is the time of `HEAD`. The driver converts CRLF to LF in the text inputs of the clean
   copy, so a Windows CRLF checkout and an LF checkout of the same commit give the same wheel.
4. The driver fails unless: the two clean-copy wheels are byte-identical; the two sdists have identical members; the wheel has exactly the
   expected members with a correct `RECORD` and valid metadata; the sdist has the expected top level and no forbidden content; the wheel
   rebuilt from the extracted sdist is byte-identical; the clean environment holds only the distribution `exetav` (`exetav` and `python -m exetav` run; no `siftelo` command or module is installed); the tests pass in the repository and
   in the extracted sdist (same test count); and every demonstration exits as expected.
5. `SHA256SUMS.txt` lists the wheel and the sdist. `BUILD-REPORT.json` holds the rest (versions, counts, skip lists, digests).

## 4. What is and is not reproducible

| claim | status |
|---|---|
| Same commit, same OS family, same Python/setuptools/zlib, same time stamp: identical wheel | **Demonstrated** on Windows 11 (the driver's two builds and the rebuild from the sdist; the published 0.2.0 wheel reproduced from its LF source) |
| CRLF checkout builds the same wheel as an LF checkout | **Demonstrated** for the driver (LF-normalised copies); **not** true for a plain `python -m build` in a CRLF tree |
| Windows and Linux builds are identical | **Not true**, expected from the `METADATA` newline; **not run** here |
| Different Python or zlib versions give the same wheel bytes | **Not tested.** Deflate output can depend on the zlib build |
| Wheel hash stays the same after a later commit | **No.** The build time stamp is the commit time, so a new commit changes the zip timestamps. A local build's hash is not the release's hash |
| Source distribution archive bytes | **Not reproducible** (L-23): tar member times and the gzip header carry build time. Member names and contents matched in the EXE-DEV-012 scratch builds, but some modes and timestamps differed; the canonical build must check the actual archive inventory |

**Exetav 0.3.1, observed** (commit `2489639`, [run 50066598501](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50066598501) and the release build):

- *Wheel bytes:* the Windows release build and the three hosted Windows jobs gave the same wheel
  (`ff2616d4...`, the released file). The hosted Linux and macOS jobs gave another (`f920720d...`).
- *Source distribution content:* the member digest (names, types, modes, sizes and contents) was `714dbb6f...` on Windows,
  release build included, and `84157706...` on Linux and macOS. The archive bytes differed in every build.

## 5. Release rule

Publish only the retained, verified artifacts of an explicitly approved canonical build from the exact validated commit.
Record their hashes and provenance. A wheel built on another machine, or a local scratch wheel, is not necessarily the same file.
The procedure for retaining artifacts is proposed in section 7; no publishing workflow is enabled by this document.

## 6. Proposed, not applied: a line-ending policy

A `.gitattributes` containing `* text=auto eol=lf` (and no `-text` exceptions: the repository has no binary files) would make every
checkout LF and remove the dependence on `core.autocrlf` for people who run `python -m build` directly. It changes how contributors'
files are checked out, so it needs an owner decision (L-25 already says a line-ending policy needs its own approval). It was **not**
added. The driver does not need it.

## 7. Retaining release artifacts: current limit and a proposal (not applied)

**Current limit.** The existing hosted validation workflow (`.github/workflows/ci-manual-validation.yml`) uploads nothing: it builds, tests and
prints SHA-256 values for the wheel and source distribution in its job logs. A passing run therefore proves what the build produced, but
leaves no downloadable file to publish, and a file built later on another machine is not guaranteed to match (the wheel is reproducible
from LF sources with a fixed `SOURCE_DATE_EPOCH`; the source distribution archive is not, L-23).

**Proposal, requiring separate owner approval; nothing here is enabled and no workflow is changed.**
1. Choose one exact final commit and have the hosted validation pass at that commit (all 12 configurations since 0.3.1;
   for jobs cancelled before they ran, see `beta/CI-PLAN.md`, "Jobs cancelled by the infrastructure before they ran").
2. In a separately approved step, run the full build driver from that commit's LF export, with the hash-pinned setuptools 84.2.1
   and `SOURCE_DATE_EPOCH` set to the commit time. Select the exact wheel and sdist retained by that validated build, and record their hashes.
3. Retain those files (for example as a workflow artifact with a stated retention period, or as the GitHub release assets of the run that
   built them) and take the release files only from that retained build, never from a later rebuild.
4. Confirm that the canonical build's full package checks and tests passed, and compare wheel hashes with the corresponding hosted
   configuration only when the build environment and inputs match. Investigate unexplained differences; do not claim
   cross-platform wheel or sdist-byte reproducibility. Record `SHA256SUMS.txt` for the retained files.
5. With separate owner approval, tag the same commit and publish those exact files and checksums. A release workflow, if used, stays
   inactive until the owner approves it (`beta/proposed-ci/`).
