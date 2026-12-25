# Exetav limitations and open issues (public 0.2.0 as Siftelo; Exetav 0.3.0 to 0.4.0)

> **Version note.** This document describes Exetav `0.4.0`. Statements about Siftelo `0.2.0` are historical records of the release published under the old name. This document does not state whether a package-index project or website exists. Exetav 0.3.1 is published as the [`v0.3.1` GitHub prerelease](https://github.com/MdAbdurRazzaq/exetav/releases/tag/v0.3.1); its hosted results are in section 1. Exetav 0.3.2 is published as the [`v0.3.2` GitHub prerelease](https://github.com/MdAbdurRazzaq/exetav/releases/tag/v0.3.2); its results are in section 1. For other releases, see the project's GitHub releases page. Other hosted-validation results apply only to the commit each names. Rows and issues marked "0.3.0" describe Exetav 0.3.0. Everything else describes the earlier Siftelo 0.2.0 and 0.1.0 and is kept as recorded.
Claims here reflect what was tested. Anything not listed as tested is untested. Results labelled 0.1.0 are historical
results for the published release and are kept as they were.

## 1. Tested and untested

**Exetav 0.4.0, before its hosted run.** At commit `77e75c2` (the runtime source of 0.4.0): Windows 11, Python 3.13.3,
Git 2.52.0, 980 tests, no failures, 26 skipped from the repository and 27 from the source distribution
(agent-reported); Linux, 980 tests, 33 skipped, no failures (independent review by ChatGPT, not produced in this
workspace).

**Exetav 0.3.2.** At commit `2b60be0` (the runtime source of 0.3.2 before the version change): Windows 11, Python
3.13.3, Git 2.52.0, 907 tests, 25 skipped, no failures, and a 34-case differential against v0.2.0 with no unexpected
difference (agent-reported); Linux, 907 tests, 32 skipped, no failures (independent review by ChatGPT, not produced in
this workspace). On Linux the junction tests use a symbolic link in place of a junction.

**Exetav 0.3.2 hosted validation.** All 12 configurations passed at the released commit
`883899003516cff8bff016d2daca35cb01db45fa`. The run was made before publication in a private repository, so it cannot
be viewed publicly; its results were transcribed from the job logs. A harness commit there
changed only the workflow file, so that it checked out this commit by its SHA. Configurations: Windows, Ubuntu and
macOS Apple silicon on Python 3.11, 3.12 and 3.13; macOS Intel on Python 3.11 and 3.13; and Git 2.32.0 on Ubuntu 22.04
with Python 3.13. Other jobs used Git 2.56.1 (2.56.1.windows.2 on Windows), and 2.55.0 on macOS Intel. In attempt 1 the
macOS Intel Python 3.11 job was never given a runner and ran no step; a second attempt limited to that job passed. Each
job ran 907 tests from the repository and from the extracted source distribution with no failures. Skips
(repository / source distribution): Windows 28 / 29, Ubuntu 31 / 32, Git 2.32.0 floor 32 / 33, macOS 15 / 16. The CI
tool self-tests (60 in each job; on Windows 59 passed and 1 was skipped), the differential, the packaging checks and offline installation passed
in each job. The three hosted Windows wheels are byte-identical to the released wheel.

**What this does not establish for 0.3.2.**
- Skip reasons were read for one job of each kind (Windows, Ubuntu, macOS, Git 2.32.0); the other lists were compared by
  count only.
- Hosted Windows runners do not enforce some access restrictions, so three real-ACL permission tests are skipped there
  (the injected permission tests ran). They ran in the local Windows release build.
- Linux and macOS builds differ from the released wheel in bytes (L-25). In this workspace the published files were
  installed on Windows only.
- The hosted run tests 0.3.2 only. The behaviours of earlier releases were reproduced on Windows only
  (`RELEASE-NOTES-0.3.2.md`).
- Hard links, Linux bind mounts, changes made between a check and the Git run, and a `.git` file below the project root
  are not covered (L-11, L-40, L-41).

**Exetav 0.3.1 hosted validation.** All 12 configurations, including Git 2.32.0, passed at the released commit `2489639d63aa798be144dc244b75841cc9d06a65` in [run 50066598501](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50066598501). Attempt 1 passed ten; two macOS Apple silicon jobs (Python 3.11 and 3.13) never received a runner and ran, and passed, in an owner-approved second attempt limited to them. The differential, its self-tests, the packaging checks and offline installation passed in each job, and the Windows symlink tests ran on the Windows jobs.

**What this does not establish for 0.3.1.**
- The released wheel was built on Windows and is byte-identical to the hosted Windows wheels. Linux and macOS builds of the same commit differ in wheel bytes. The source distribution matches by member content within an operating system family; its archive bytes are not reproducible (L-23).
- ChatGPT reported installing the released wheel on Linux and verifying `exetav` and `python -m exetav`. That was not produced in this workspace. The released files were not installed on macOS.
- Hosted Windows runners do not enforce some access restrictions, so three permission tests are skipped there. They ran in the local Windows release build.

**Exetav 0.3.0 (these results were recorded as 0.3.0rc1 in SIF-DEV-003, corrected in SIF-DEV-005).** Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported):
725 tests, 708 passed, 17 skipped, 0 failures; the extracted sdist ran the same 725 (18 skipped, see `README.md`); 34-case differential against the
v0.2.0 source: 23 identical, 11 expected, 0 unexpected. After SIF-DEV-010 (agent-reported, same machine): 765 tests, 748 passed, 17 skipped,
0 failures; differential unchanged (23/11/0); the sdist, the wheel and Linux were not re-run for it. Linux, Debian 12 container, Python 3.11.2, Git 2.39.5 (agent-reported, SIF-DEV-005,
not a hosted run): 725 tests, 691 passed, 34 skipped, 0 failures; 34-case differential 27 identical, 7 expected, 0 unexpected (and 23/11/0 with
case-insensitive resolution simulated). Linux, Python 3.13.5, Git 2.47.3 (independent review of the 705-test predecessor): 677 passed, 28 skipped.
**Hosted results (accepted results, recorded in SIF-DEV-010 from its authorisation; this workspace did not query GitHub).** Run 47554566645
(commit `94dd5dd`): 3 Windows jobs passed, 8 failed (3 Ubuntu, 4 macOS, Git 2.32.0): historical failure, kept. Run 47639155514 (commit `cb8878e`):
7 of 11 passed; the four macOS jobs failed at the driver's skip comparison. Run 47647212496 (commit `bc2ef39`): all four active macOS jobs
passed. The runtime source is identical at `cb8878e` and `bc2ef39`. All 11 configurations have therefore passed on hosted runners, in two
runs at two commits: **this is not a single successful full-matrix run at one final commit.** **SIF-DEV-010** changed runtime source
(encoding handling and suggestion text) and has run locally only, so no hosted run covers the current tree. **Not run:** a hosted
matrix for the current tree, the cause of the first-run macOS findings (R09, R10; L-31, L-32), and every platform outside the matrix.
The rows below describe 0.2.0.

Rows that name 0.1.0 describe the published 0.1.0 release. For 0.2.0, hosted CI run 46499949582 (the published source at
commit `56128a2`) passed all six jobs on GitHub-hosted Ubuntu and Windows runners with Python 3.11, 3.12 and 3.13. The
independent Linux review (465 tests discovered, 460 passed, 5 Windows-only skips) and the agent-reported Windows 11 run
(465 discovered, 460 passed, 5 POSIX-only skips) also apply. The hosted logs record test counts, not skip counts.

| item | status |
|---|---|
| Python | **Tested:** 3.13.3 on Windows 11; 3.13.5 on Linux (independent review, TRC-014A). **Tested on GitHub-hosted runners:** 3.11, 3.12 and 3.13 on Windows and Ubuntu (TRC-017, one manual run, all six jobs passed; and 0.2.0 run 46499949582, all six jobs passed). **Not run on a local machine:** 3.11 and 3.12. |
| Git | **Tested:** 2.52.0 on Windows 11; 2.47.3 on Linux (independent review); 2.56.1 on Ubuntu and 2.56.1.windows.1 on Windows (0.2.0 hosted run 46499949582, as recorded by the runners). **Untested:** the 2.32 minimum, and every other version. |
| Operating system | **Tested:** Windows 11 (this workspace) and Linux (independent review, TRC-014A). **Hosted (0.2.0, run 46499949582):** GitHub-hosted Windows (`windows-latest`) and Ubuntu (`ubuntu-latest`) runners. **macOS:** not run. Linux results were not produced in this workspace. |
| Test suite | **Published 0.1.0, Windows 11, Python 3.13.3, Git 2.52.0:** 227 tests, all passed. **Published 0.1.0, Linux, Python 3.13.5, Git 2.47.3 (independent review):** 226 passed, 1 skipped (Windows-specific), 0 failures. **0.2.0 candidate, Windows 11, Python 3.13.3, Git 2.52.0:** 465 tests, 460 passed, 5 POSIX-only skipped, 0 failures. (Historical: an earlier TRC-024A revision of this row gave 436 tests. That figure is superseded; the final 0.2.0 count is 465.) **Preceding candidate (TRC-023C), Linux, Python 3.13.5, Git 2.47.3, unprivileged user (independent review):** 399 tests, 394 passed, 5 Windows-specific skipped, 0 failures, the five POSIX permission tests passed. The 0.2.0 source has an independent Linux review (above); it was not run on Linux in this workspace. |
| Source distribution | 0.1.0 history: the extracted sdist passed the full suite (227 tests) and built a wheel that matched the clean-copy wheel (TRC-013 and TRC-014). 0.2.0: the extracted sdist passed the 465-test suite in every hosted job (run 46499949582) and in the local driver run. |
| Wheel | Built reproducibly on Windows 11 with setuptools 84.2.1 (same hash across two clean builds; TRC-016B). The hosted Linux build and the CRLF-checkout Windows build give different hashes (TRC-017; see L-25). The earlier 80.9.0 build has a different hash and is superseded. Installed offline into a fresh virtual environment. |
| Demonstration | Both synthetic builds exit 3 (correct) and 1 (stale), through the installed command. |

## 2. Known limitations (documented)

- **Not a sandbox.** See `SECURITY-GUIDANCE.md`.
- **Fail-closed false positives.** Repositories with `extensions.worktreeConfig`, filters (for example Git LFS),
  includes or alternates get no working-tree status. Results may look noisier than the repository is.
- **Git metadata that cannot be confirmed is `unknown`.** If Git fails, times out or returns nothing when asked
  where the repository's metadata lives, Exetav stops inspecting that repository. It reports a `git-metadata`
  `unknown` finding, `status_inspected` false and `dirty` null, and exits 3 unless another finding takes
  precedence (TRC-022C). It does not retry or guess.
- **Unreadable metadata and files are `unknown`, not a crash (TRC-023C).** If the operating system refuses access
  while Exetav audits the Git configuration (for example `.git/worktrees` cannot be listed) it does not run
  `status`: `status_inspected` is false, `dirty` is null, and a `working-tree` `unknown` finding says why. If it
  cannot examine the object `alternates` location, the metadata boundary is treated as unconfirmed (a
  `git-metadata` `unknown`). An evidence file or referenced path that cannot be read or examined is an `unknown`
  finding for that item, and an unreadable handoff or manifest is an input error (exit 2). These cases exit 3 unless
  another finding is a contradiction (exit 1). Only access failures (`OSError`) are handled; Exetav never changes
  permissions and does not try to work around a refusal. Tested with real access removal on Windows (an ACL deny
  entry) and with injected failures on every platform; the equivalent POSIX `chmod` tests are in the suite and
  passed on Linux in the independent review (section 1; the five POSIX permission-bit tests).
- **Revision lines are always current-state claims.** Every `HEAD:`, `Commit:` and `SHA:` line is checked against
  the current HEAD on its own, in any order (TRC-022E). There is no syntax for a historical revision, and none is
  inferred from narrative: only the exact keys count. A list of earlier commits must not use those keys.
- **Every `Branch:` line is a current-state claim.** Each distinct `Branch:` value is compared with the actual branch
  on its own, in any order (TRC-023C), exactly and case-sensitively. Two different values cannot both match, so a
  conflict is a contradiction (exit 1) when the branch can be read. This changes the exit code for a handoff that
  repeats `Branch:` with different values: before TRC-023C it depended on which line came first.
- **Metadata notation is fixed and small (TRC-024A).** `Branch:`, `HEAD:`, `Commit:` and `SHA:` are read as plain
  text, with quoted values, with single-backtick inline-code values, with a bold key (`**Branch:**`, `**Branch**:`,
  and the `__` forms) and after list or blockquote markers. Every recognised line is checked, so a contradiction in
  any of these spellings is found. A recognised key with an empty, unterminated, double-backtick or non-hex value, or a
  line that starts with a key in unsupported emphasis (`**Branch: main**`, `*Branch:* main`), is reported as an
  `unknown` warning rather than ignored. Other Markdown (tables, HTML, links, double-backtick code, text in the
  middle of a sentence) is not interpreted, and a value is read from the first token on the line only.
- **Changed file names are read exactly (0.3.0 candidate, SIF-B17).** Working-tree status is read with
  `git status --porcelain=v1 -z`. Names are not quoted, unescaped or altered, and a backslash is no longer rewritten as
  `/`. A byte that is not valid UTF-8 is kept as an escape such as `\udcff` and a note says so. Truncated or malformed
  Git output, or a status pair that Git does not document (for example `?M`), makes the status "not inspected"
  (`dirty` null), never a clean tree. The renderers still escape control and bracket characters in names; JSON keeps
  the exact value. **Interoperability caveat:** that escape is a lone surrogate in a JSON string. It is valid JSON
  syntax and Python and JavaScript parsers keep it, but RFC 8259 says the behaviour of software that receives such a
  string is unpredictable, and a strict parser (one that insists on well-formed Unicode, as I-JSON does) may reject the
  report or replace the character. Exetav does not substitute a valid-looking character, and the schema is
  unchanged. It affects only a changed file whose name is not valid UTF-8.
- **Reference spelling is checked against the file system (0.3.0 candidate, SIF-B18).** This is an intentional change
  of outcome. On a case-insensitive file system a reference whose letter case differs from the stored name (for example
  `Docs/Plan.md` for `docs/plan.md`) was `verified_metadata`; it is now `stale`. A path whose exact spelling cannot be
  established (a directory that cannot be listed, several entries that differ only by case, a name that differs by
  Unicode normalization or a Windows short name, or a work limit) was `verified_metadata` and is now `unknown`.
  A reference to a directory is not inspected, so its letter case is not checked either: it stays `unknown` ("a
  directory; not inspected"), exactly as in 0.2.0, even when written with the wrong case (`Docs/` for `docs`).
  A file beneath a wrongly cased directory (`Docs/plan.md`) is `stale`. Exactness is proved only by a directory entry
  that equals the written name; the absence of a differently cased variant is never taken as proof (a file system
  that ignores Unicode normalization or resolves short names would be accepted wrongly). Every directory on a
  reference's path is therefore listed once, and that listing is cached.
  Exit codes follow the existing rules (a new `stale` gives 1; a new `unknown` gives 3 unless a contradiction
  takes precedence). On a case-sensitive file system an exactly spelled reference is unchanged, unless one of its
  directories cannot be listed or exceeds a work limit; it is then `unknown`, as on any other file system. The check
  is bounded (64 components per reference; 50,000 entries per directory; 250,000 entries and 1,000 directory scans
  per run) and only reads directory entries and file identities (`stat`). It never opens a file. Case folding and
  Unicode normalization nominate a candidate only; the operating system must confirm that two names are one object.
  Tested on Windows 11 (NTFS, case-insensitive). The POSIX tests exist but were skipped on Windows in this workspace;
  **no Linux or macOS run of this change is claimed.**
- **Rename suggestions are advisory text only (0.3.0 candidate, SIF-B02).** When a reference is `stale` and Git
  reports a **staged** rename from that path, the finding's existing `suggestion` may name the new location (at most 3
  candidates; each must be a regular file inside the root, with exact spelling, and not the handoff or the manifest).
  The finding stays `stale`; the candidate is not checked as a reference, never verified and never hashed; no count,
  exit code, schema or JSON key changes. Git's rename pairing is a similarity heuristic, not proof of identity.
  A suggestion checks its candidate with its own bounded verifier, never the one that decides the statuses of the
  report, so requesting or not requesting suggestions cannot change any status, count, readiness or exit code, even
  when a work limit is reached (a run can do up to twice the bounded listing work).
  **Not suggested:** renames that are only committed, unstaged moves, files Git did not pair, a rename Git reports
  as a copy, anything when status could not be inspected.
- **Committed renames are deliberately not suggested (SIF-B02, deferred).** Finding them would need `git diff`
  between an asserted revision and HEAD. That is a new Git command with open risks the project has not reviewed:
  in a partial (promisor) clone a plain `git diff` may fetch missing objects from the remote (observed with Git
  2.52.0 on a local partial clone: the default command started a fetch, and `--no-lazy-fetch`, which Git added in
  2.45.0, made it fail instead), the option that prevents this does not exist in the 2.32 minimum, and repository
  configuration, replace refs and large diffs each need their own bounds. No Git 2.32 run was possible here.
- **Submodules are not inspected.**
- **Alternates are always treated as external metadata.** Some forks and `--reference` clones need approval.
- **Heuristic prose parsing.** Test-success claims are detected by pattern. A real claim phrased unusually is
  missed. `Pending approval:` detection depends on its exact prefix.
- **Blockers are read only from exact `Blocked:` / `Blocker:` lines,** including unchecked task items (`- [ ]`).
  Checked tasks (`- [x]`) are surfaced for review and are never active. Free-form blocker language is not inferred.
  A blocker resolved elsewhere still shows until the handoff is edited. Stacked markers (`- - Blocked:`) are not read.
- **Code is skipped, with simplified rules.** Fenced blocks and four-space indented blocks are not read. The rules
  follow CommonMark for the constructs a handoff uses, not for every construct.
- **Link checks confirm existence only.** Content is not read.
- **CRLF checkout conversion can look like modification (Windows).** Exetav ignores system and global Git
  configuration, so it does not apply a `core.autocrlf=true` policy that Git for Windows installs system-wide.
  A converted checkout can then be reported as modified while plain `git status` says clean. The report is
  conservative (it never hides a change). Whether such a file is flagged can also depend on Git's cached file
  information. A repository-local `core.autocrlf` or a `.gitattributes` is read and gives a machine-independent
  answer. Restoring system or global configuration was rejected: it is untrusted input and would make results
  depend on the machine (TRC-022D; see `QUICKSTART.md` section 4.1).
- **Dirty trees are `unknown`.** Handoffs kept in the working tree produce review items. A handoff or manifest that is itself an
  untracked file makes the check exit 3 until Git ignores it (unless a contradiction, exit 1, or an input error, exit 2, takes precedence); list it in `.git/info/exclude` (README, "Starter template"). A commit
  is not the answer, because it moves HEAD.
- **Test coverage differs by platform.** Section 1 lists the 0.2.0 results. The hosted runs cover GitHub-hosted Windows
  and Ubuntu. The Linux result is an independent review, not a run in this workspace. macOS was not run.
- **Git versions.** See section 1 and `INSTALLATION.md`.

## 3. Open issues

Priority meanings:

- **A** = must be resolved, or the claim must be narrowed, before an external beta.
- **B** = should be resolved before a public release.
- **C** = later.

| ID | Priority | Status (current for 0.2.0; 0.1.0 history kept) | Issue | Proposed action |
|---|---|---|---|---|
| L-01 | A | **Done.** Apache-2.0 selected; `LICENSE`, `NOTICE` and SPDX metadata added. Copyright notice set to `Copyright 2026 Marsh` (owner-approved). **Good-faith rights and provenance confirmation recorded** (not an absolute warranty). | None open. | See section 5 of `LICENSING.md`. |
| L-02 | A | **Historical record about the earlier name Siftelo; it says nothing about Exetav (see L-38).** **Partly.** Owner-reported: GitHub and preliminary web checks found no obvious exact-name conflict. PyPI and npm: no project or package named `siftelo` at the 2026-11-25 checks. Trademark, checked 2026-11-25: EUIPO basic word search for `siftelo` returned no trade marks (a control search for `apple` returned results, so the search worked). UK IPO similar-word search, first page of five (44 results in total): registered similar marks include FINTELO (UK00906632459, Classes 9, 41 and 42) and several SOFTEL marks; the other pages were not reviewed. USPTO word search returned no result. IP India was not searched. On 2026-11-25 the WIPO Global Brand Database page showed a verification challenge, which was not bypassed. **Owner-reported: preliminary WIPO searches were performed on 2026-11-30; their results are not recorded in this repository.** SIFTIA (Classes 42 and 35, owner MiWeb LLC) needs professional review. **Open.** **Current status:** the owner approved retaining the name `Siftelo` after preliminary screening, accepting residual naming uncertainty. This is **not** formal trademark clearance. | Name `Siftelo` not cleared for trademark use; FINTELO and SIFTIA need professional review. | Owner-led checks, including the IP India and WIPO searches, and professional review before any public listing or commercial use. |
| L-06 | B | Open (narrowed). **0.3.0 candidate:** Git 2.52.0 (Windows), 2.47.3 (Linux, independent review of a predecessor) and 2.39.5 (Debian container, agent-reported) have run it locally. The hosted Git 2.32.0 job (built from the checksum-verified release tarball) is one of the seven jobs that did not fail in run 47639155514 at `cb8878e` (derived from the accepted result: 11 jobs, 7 passed, the 4 failures were macOS). That is hosted evidence for `cb8878e` and `bc2ef39` runtime source, not for the SIF-DEV-010 tree. | The Git 2.32 minimum is a design target, not a tested floor. | Test an older Git, or narrow the claim. |
| L-08 | B | **Hosted-tested (TRC-017).** Python 3.11 and 3.12 passed the full driver on GitHub-hosted Windows and Ubuntu runners. Not run on a local machine. **Current (0.2.0):** hosted run [46499949582](https://github.com/MdAbdurRazzaq/siftelo/actions/runs/46499949582) on commit `56128a2` passed all six jobs (Python 3.11, 3.12 and 3.13 on GitHub-hosted Windows and Ubuntu). | The hosted evidence covers one commit and one manual run for each release. | Run the hosted matrix again for any later release, and record the run ID and the six job results. |
| L-09 | B | **Addressed.** This repository holds no historical archives or `handoff.md`; neither is in the sdist or the wheel. | None in this repository. | Keep development material out of any release package. |
| L-10 | B | Open (watch item). | Windows executable lookup from the current directory. One probe did not reproduce it. | Keep as a watch item. Resolving `git` to a full path once at start is a possible follow-up. |
| L-11 | C | Open. | Time-of-check to time-of-use between the metadata check and the Git run. | Document only. |
| L-12 | C | Open. | Only `worktreeConfig` is audited among `extensions.*` keys. | Document only. |
| L-13 | C | Open. | Reports include absolute local paths and changed file names. | Consider a redaction option after the beta. |
| L-14 | C | **Configuration verified; delivery not established.** GitHub Private Vulnerability Reporting is the channel named in `SECURITY.md`. The owner verified its configuration, and ChatGPT reviewed the same configuration, before the v0.2.0 prerelease. **Actual delivery of a test report has not been recorded.** | Test-report delivery through the private channel is not verified. Earlier history: the GitHub endpoint returned 404 while the repository was private (checked 2026-11-25). No code of conduct. | Owner submits a test report through the private channel and confirms it arrives privately. |
| L-15 | B | Open (narrowed by TRC-010). | Untrusted prose escapes square brackets and angle brackets, but not emphasis, table pipes or HTML entities. In a terminal the risk is cosmetic. | Decide whether the report stays terminal-only. If not, escape the remaining Markdown punctuation. |
| L-16 | C | Open. | Escapes are visible text, so a literal `\x1b` looks the same as an escaped ESC. | Accept for a human-read report. Use JSON when exact bytes matter. |
| L-17 | B | Open. | On Windows only the direct Git child is killed. A helper process that inherits the output pipe could keep the reader blocked. The allowlisted commands start no helpers. | Accept for beta and document. Job Objects would be an architectural change. |
| L-18 | B | Open. | HTML comments, setext heading underlines, and headings indented one to three spaces are not modelled by the line scanner. | Document. Model later, with tests, if wanted. |
| L-19 | B | Partly addressed (TRC-011: checkboxes). | Stacked markers (`- - Blocked: x`, `- > Blocked: x`) are not read. This is a false negative. | Owner decision on stacked markers. |
| L-20 | C | Open. | Some invisible or visually altering characters are shown as they are. Bare URLs are not neutralised in prose. | Accept for a human-read terminal report. |
| L-21 | A | **Updated.** The CI workflow is manual-only, in `.github/workflows/`. Its first hosted run (run 45613575986, 0.1.0 history) and its 0.2.0 hosted run (run 46499949582) each passed all six jobs. Actions are pinned to full commit SHAs (checkout v7.0.1, setup-python v7.1.0, both node24). Their code was inspected statically. **Current status:** the owner reviewed the pinned actions and approved them for the completed hosted validation. The install uses setuptools 84.2.1, hash-checked and binary only, and `pyproject.toml` requires 84.1.0 or newer. Hosted runs are limited to the zero-spend, no-payment-method account: Actions stops once the included compute is used, rather than billing. | Two manual hosted runs have passed (runs 45613575986 and 46499949582). Any change to the pinned actions needs owner review before the next hosted run. | See `CI-PLAN.md` and `proposed-ci/`. |
| L-22 | B | **Resolved for 0.2.0.** Versions `0.1.0` and `0.2.0` are plain release numbers. The 0.2.0 release is published as `v0.2.0` with plain version `0.2.0` and no pre-release suffix, and it is marked as a GitHub prerelease. | None for 0.2.0. The owner approved the plain name for the published assets. | Any future change to version naming is an owner decision, made before any upload, since a suffix changes file names. |
| L-23 | B | **New.** Source distribution archive bytes are not reproducible (member contents and names are). **Cause measured (SIF-DEV-003):** setuptools 84.2.1 gives the tar members the modification time of the copied files, not `SOURCE_DATE_EPOCH`, and the gzip header carries the build time. Member names, modes, sizes and contents are identical across builds, and the CI driver now checks a digest over exactly those. | A gzip timestamp and tar member times carry build time. | Accept; compare the member digest in `BUILD-REPORT.json`, not the archive hash. |
| L-24 | B | **New.** The JSON `schema` string and the module, command and distribution names changed (TraceCue to Exetav). | Consumers that match them must update. | Documented in `README.md` ("Name and compatibility"). |
| L-25 | B | **Cause determined (SIF-DEV-003, SIF-B14; see `BUILD-PROCEDURE.md`).** The published 0.2.0 wheel (`1ded5df1...`) is reproduced byte for byte by building the `v0.2.0` commit from LF source on Windows 11 with setuptools 84.2.1 and `SOURCE_DATE_EPOCH` set to the commit time. The same commit built from a CRLF checkout gives `86fd9fa8...`: 13 of 17 wheel members differ (ten modules, `LICENSE`, `NOTICE` and `RECORD`). The earlier "LF" rebuild that gave `86fd9fa8...` was in fact built from CRLF files: `git archive` applies the system `core.autocrlf=true` of Git for Windows. A second, separate cause of cross-platform difference is that setuptools writes `METADATA` in text mode, so it carries CRLF when built on Windows (as in the published wheel); a Linux build is expected to differ for that reason alone (not run here). The 0.3.0 driver builds from LF copies of the inputs. **Original entry (TRC-019):** Wheel bytes depend on the checkout's line endings. The hosted Windows wheel (CRLF checkout) differs from the Linux hosted wheel and from the LF build. The canonical release wheel is built from LF source. **Current (0.2.0):** the published wheel and sdist are the canonical local packages. The hosted runs of run 46499949582 produced wheel and sdist archive checksums that differ from the published assets on both runners. Cross-platform byte-for-byte reproducibility is not established. | A rebuild from a CRLF Windows checkout gives a different wheel hash. | Publish checksums for the canonical wheel and document the difference. A line-ending policy needs its own approval. |
| L-26 | C | **New (TRC-024C), decision recorded.** Deferred. | Markdown output shows a backslash as `\x5c` when it would otherwise combine with the next characters into an escape. A Windows path such as `C:\new` is therefore shown as `C:\x5cnew`, which is harder to read. The escaping protects terminal and Markdown output and is kept. | Defer. A narrower change would need its own review, because it touches the escaping that protects output. JSON output is unaffected and keeps exact bytes. |
| L-27 | C | **New (TRC-024C).** `exetav template` (`siftelo template` in 0.2.0) prints an unfilled handoff template and exits 0 only because the text was printed. It is a starter aid only. | Checking an unfilled copy normally exits 3 (review required) under valid verification conditions, unless a contradiction (exit 1) or an input error (exit 2) takes precedence. Its output is not a check and shows nothing as verified. | Keep it documented as a starter aid. Its exact text is fixed in `src/exetav/template.py`. |
| L-28 | B | **Updated (SIF-DEV-010).** Hosted coverage of the candidate is recorded in section 1: three runs, 11 configurations passed across two runs at two commits (run 47554566645 at `94dd5dd` is a kept historical failure). There is no single full-matrix run at one final commit, and no hosted run covers the SIF-DEV-010 changes. | Windows 11 and a Debian 12 container (Python 3.11.2, Git 2.39.5) have run the corrected candidate locally (agent-reported); an independent Linux review covers a predecessor. | Owner-approved hosted validation after independent review; see `CI-PLAN.md` ("SIF-DEV-005"). |
| L-29 | B | **New (SIF-DEV-003).** The wheel bytes of a release depend on the operating system and the release commit. The release commit's time is the build time stamp, so the candidate's checksums are not the final release's checksums. | A wheel built on Linux differs from one built on Windows (`METADATA` newline); a later commit changes the time stamp. | The release wheel is the file built by the release workflow from the tagged commit, and its checksum is recorded in that run. Do not present a locally built file as the same file. |
| L-30 | C | **New (SIF-DEV-003); historical, about the earlier name Siftelo (see L-38 for Exetav).** No package-index release exists. The name `siftelo` returned HTTP 404 on PyPI and TestPyPI on 2026-12-05, which reserves nothing and clears no trademark. | Another party could register the name at any time. | Owner decisions listed in the publication plan; nothing has been created or uploaded. |
| L-31 | A | **New (SIF-DEV-005, unresolved).** On macOS the test `test_config_worktree_detected_when_path_contains_glob_characters` failed in hosted run 47554566645 (`status_inspected` was True although a per-worktree config was supposed to block the status call). The cause is **not established**. The fixture was fragile (a hand-made `.git/worktrees/w1` entry that Git's `worktree prune` deletes; this reproduces the symptom), but Git's own background maintenance deleting it on macOS was not reproduced. | The fail-closed boundary (`blocking_local_config`) is unchanged and works on Windows and Linux. Whether it holds on macOS is not demonstrated. The fixture was replaced by a genuine linked-worktree entry with integrity assertions so that a rerun distinguishes "fixture lost" from "boundary ignored a present file". | A macOS measurement (proposed, not requested). The corrected test passed on the four hosted macOS jobs of run 47647212496 (accepted result), which does not explain the first failure. Do not describe macOS as supported until the owner decides on a support statement. |
| L-32 | B | **New (SIF-DEV-005).** On macOS only one of two byte-different Unicode spellings of a name reached Git's index in the old test. Exetav's parser does not normalise (tested at byte level on every platform); Git's own argument precomposition (`core.precomposeunicode`) is the leading but **unconfirmed** explanation. | The strict "two names" test now stages through stdin and skips when the index holds one entry; Exetav reports exactly the names Git reports (tested everywhere). Behaviour on a real macOS volume is not measured. | Same macOS measurement. |
| L-33 | C | **New (SIF-DEV-005).** The Linux differential exercises the case-insensitive behaviour (B18) through a simulation (`case_overlay.py`), because a case-sensitive file system cannot resolve a wrong-case name. | The simulation is stated in the report and is test-harness code only; the product is not affected. A real case-insensitive file system (Windows, macOS) is still required for a real result. | Keep the Windows result as the real one. |
| L-34 | B | **New (SIF-DEV-010).** The handoff and the manifest are read as UTF-8 only. Exactly one optional leading UTF-8 byte-order mark is accepted (it used to hide the first line of a handoff and made a manifest malformed); two or more are refused with exit 2 (SIF-DEV-010A: the second would stay in front of line 1 and hide a blocker or approval there). UTF-16 and UTF-32 text (Windows PowerShell 5.1 documents UTF-16 LE, not UTF-32, as the default of `>` and `Out-File`; not reproduced in the SIF-DEV-010 shell, which defaulted to UTF-8 with a byte-order mark; `Out-File -Encoding Unicode` was tested) is refused with exit 2 (before, the handoff was silently unread and exit 0 was possible with a manifest). Other invalid UTF-8 in a handoff is replaced and named in an `unknown` finding (first line only), which makes the check exit 3 when no higher-priority contradiction or input error applies. | No other encoding is detected or converted (for example Windows-1252). A NUL byte is representable in UTF-8 but is rejected by the handoff input policy (exit 2). The undecodable bytes may have hidden text; the finding says so. | Keep. Save handoffs as UTF-8. |
| L-35 | B | **Changed in 0.4.0** (historical for 0.3.2 and earlier). **New (SIF-DEV-010, decision recorded, not changed).** In an Evidence section a reference written `file:line` (`src/a.py:42`, `src/a.py:10-20`) is `rejected` as "colon in path" and the run exits 1, although nothing is contradicted. `src/a.py#L10` in backticks is `stale` (a link's fragment is removed; a backticked path's is not). The rule protects against NTFS alternate data streams and is a security boundary. | Agents write `file:line` references often, so a first handoff can exit 1 for a reason that is not a contradiction. Since SIF-DEV-010 the suggestion names the fix (write the path without the suffix). The classification and exit code are unchanged. | Owner decision: accept a numeric `:line` / `:line-line` suffix by checking the path part only (the boundary applies to the path part unchanged), or keep refusing. Needs its own review and tests. |
| L-36 | C | **Changed in 0.4.0** (historical for 0.3.2 and earlier). **New (SIF-DEV-010, not changed).** A link or backticked evidence target that starts with letters and a colon and has no slash before that colon is read as a URL-like scheme and ignored **without a finding**: `a.py:42`, `C:\Windows\x.ini`, `C:/x`. | A drive-letter reference to a file is neither checked nor reported (nothing is read, so the security boundary holds). `beta/SECURITY-GUIDANCE.md` says drive letters are rejected: that describes the path check applied to manifest evidence and to references that reach it. | Decide whether a drive-letter or `name.ext:N` target should produce an `unknown` finding instead of silence. |
| L-37 | B | **New (EXE-DEV-011).** Exetav is the new public name of Siftelo and a separate distribution with its own `exetav` package and `exetav` command. It installs no `siftelo` command, module or package; those invocation paths are intentionally removed. The JSON `schema` is still `siftelo/preflight-report` (version 3). | Scripts that call `siftelo`, `python -m siftelo` or `import siftelo`, or match the old Markdown title or `siftelo 0.x` version text, break and must be migrated. The 0.3.0 package links record `MdAbdurRazzaq/siftelo`; the availability of a separate website is not established here. | Follow `beta/MIGRATING-FROM-SIFTELO.md`. |
| L-38 | B | **New (EXE-DEV-012A), current Exetav naming status.** Preliminary namespace and trademark screening for the name Exetav has been conducted and is documented separately by the owner; those records are not part of this repository. **No definitive legal trademark clearance has been established**, and none is claimed. Nothing has been reserved or published to a package index, and no package-index install is described by this document. The project links still name the existing repository `MdAbdurRazzaq/siftelo`; a renamed repository and a website are not established by this document. | Another party could hold or register a similar name, and a package-index project could be created by someone else at any time. | Owner decisions and any further name review are tracked outside this document. Do not describe the name as legally cleared. |
| L-39 | B | **New (EXE-DEV-002D), existing behaviour, not changed.** On Windows, a symbolic link inside the project whose target **does not exist** and is spelled through an alias of the project root (observed with a directory junction and with a directory symbolic link) is `rejected`, although the target would be inside the root. Windows cannot fully resolve a path that does not exist, so Exetav cannot show that such a target stays inside the root, and it refuses it. The check is the same in 0.3.0. | A reference to such a link is reported as `rejected` (exit 1) instead of `stale` (exit 1). Containment is not weakened: the link is not followed and its target is not shown. The same alias is followed normally when the target exists. One test failed this way on the GitHub-hosted Windows runners (run 49798466509); the exact cause on those runners was not confirmed. | Keep refusing. Spell link targets from the real project path, or restore the missing target. A change would touch the containment check and needs its own review. |
| L-40 | B | **New (EXE-DEV-006G), 0.3.2.** The redirection checks find symbolic links and Windows junctions. Hard links and Linux bind mounts are not detected, and a change between the check and the Git run is not seen (L-11). That Git for Windows lists a directory symbolic link without following it was observed on one machine. | Do not treat Exetav as a sandbox. |
| L-41 | C | **New (EXE-DEV-006G), 0.3.2; not changed.** A `.git` pointer file below the project root can make `status` examine a Git directory outside the root. In a probe no outside name was listed; the folder was shown as one untracked entry. | Document. |
| L-42 | C | **New (EXE-DEV-006G), 0.3.2.** On Windows `status` is not run when a junction anywhere in the working tree, ignored folders included, leads outside the root (for example a linked package in `node_modules`), when the tree holds more than 500,000 entries, or when a directory cannot be listed (which may include paths over the Windows length limit). Git metadata has a limit of 200,000 entries. | Intended: fail closed. Review if real projects are affected. |
| L-43 | C | **New (0.4.0).** A line or column in a reference is never checked, and neither is any other link fragment. A name with no dot, no slash and no matching file (`redis:6379`, a missing `mytool:3`) is ignored. A reference with more than one position or a malformed `#L` fragment is `unknown` even when the file is missing, so it does not by itself cause exit 1. A reserved URI scheme (`http:`, `file:`, `data:` and others) or `scheme://` is ignored even if a file has that name. A dotted name with a number and no matching file (`example.com:80`) is `unknown`. A dotted host name that begins with a Windows device name (`con.example.com:80`) is `rejected`. A literal POSIX file name containing a colon cannot be referenced. | A handoff that mentions a host and port under Evidence can now exit 3. The POSIX colon-name tests were not run on a POSIX system. | Write file references with a slash, such as `./name:3`. |
| L-44 | C | **New (0.4.0).** A reference or manifest evidence path of more than 4096 characters or 128 parts is not looked up and is `unknown`, or `rejected` when its text alone shows it. A manifest may still hold many entries: each is checked (a file is hashed once per run while it does not change), and a manifest of about 30,000 entries near the 512 KiB limit took about 40 seconds on the development machine. The report repeats a long reference in full. | A very deep path that does not exist was `stale` (exit 1) in 0.3.2 and is now exit 3, when it ran to completion at all. A large manifest is slow. | Keep manifests to the evidence a reviewer needs. An entry limit would change manifest behaviour and is an owner decision. |
| L-46 | C | **New (documented in 0.4.0).** Exetav expects a repository that nothing else is writing to. It reads Git state, files and hashes at different moments, so a change during a run can give a report that matches no single state. A file named by several manifest entries is hashed once per run, and the digest is reused while the file's identity, size and times look unchanged; on Windows those do not show a rewrite that restores the modification time (as `shutil.copy2` over the file does), a memory-mapped write not yet flushed, or some same-size writes in quick succession. The 50 MiB hashing limit is checked before the file is read. There is no total limit on hashing: time grows with the size of the distinct files a manifest names, and hard links and copies are each read. | A file changed during a run can be reported as it was when first read. A large or crafted manifest can keep the command busy for a long time. | Run Exetav when nothing else is writing to the repository, and again after a change. For input you did not write, use a timeout. |

## 4. Not in scope

No MCP adapter, database, dashboard, cloud sync, test execution, or readiness certification.
