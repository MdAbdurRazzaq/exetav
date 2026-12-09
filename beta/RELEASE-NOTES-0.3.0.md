# Siftelo 0.3.0: release notes (DRAFT, unpublished)

> **Draft for the owner's review.** Nothing described here is released. The source tree is the local candidate `0.3.0rc1`. The currently
> supported public release is **0.2.0**. Platform results below are those actually obtained, and each says who produced it. Hosted
> validation so far (accepted results, recorded from the SIF-DEV-010 authorisation): run 47554566645 at `94dd5dd` passed 3 of 11 jobs
> (historical failure); run 47639155514 at `cb8878e` passed 7 of 11, the four macOS jobs failing at the driver's skip comparison; run
> 47647212496 at `bc2ef39` passed all four active macOS jobs. The runtime source is identical at the last two commits, so all 11
> configurations have passed on hosted runners, but there is **no single full-matrix run at one final commit**. The SIF-DEV-010
> changes below altered runtime source and have not run on a hosted runner; a final hosted matrix is required after the final
> identity and release candidate are approved.

## Summary

0.3.0 makes four changes to what Siftelo reads and reports, adds one documented example, and keeps the report schema (`schema_version`
3), every JSON key, and the exit-code meanings (0, 1, 2, 3) unchanged. It adds no dependency, no network access and no new Git command.

## What is new

- **Changed file names are read exactly (B17).** Working-tree status is now read from Git's NUL-delimited output
  (`git status --porcelain=v1 -z`). File names with spaces, non-ASCII characters, backslashes or a literal ` -> ` are reported as they
  are; 0.2.0 printed Git's quoted escapes (for example `caf/303/251.txt`) and rewrote backslashes. A malformed or truncated status
  record makes the working tree "not inspected" rather than clean. Names that are not valid UTF-8 are kept as an escaped lone surrogate
  and a note is added; the JSON is valid but strict consumers may reject such a name (documented, no schema change).
- **Reference spelling is checked against the file system (B18).** A reference whose letter case differs from the stored name now
  reports `stale`. On Windows and macOS, where the file system resolves the wrong-case name, 0.2.0 verified it. Exactness is proved only by a directory entry, never by a
  probe, and nothing is ever `verified_metadata` unless the spelling is established.
- **Advisory rename suggestions (B02).** When a reference is `stale` because the file is gone and Git reports a **staged** rename from that
  path, the finding's suggestion text names the new location. The finding stays `stale`; nothing is counted, hashed or verified; no
  status, count, readiness or exit code changes. It is a heuristic, not proof of identity.
- **Deployment observation guidance and example (B15/B05).** `beta/STRUCTURED-HANDOFF.md` (sections 9 and 10),
  `beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md` and a synthetic builder (`examples/deployment-evidence/build_example.py`) show how to record an
  external observation as a hashed evidence file with an `agent_reported` claim: unchanged, exit 3; edited after hashing, exit 1.
  The example makes no network request. A present or hash-matching file shows only that the file is unchanged, not that what it says
  is true or current. Siftelo does not verify deployment health, readiness, test success or security.
- **Text encodings are handled, not guessed (SIF-DEV-010).** Exactly one optional leading UTF-8 byte-order mark (written by Windows PowerShell 5.1 `-Encoding UTF8`
  and, in the shell used here, by `>` and `Out-File`; also by Notepad) is accepted in the handoff and in the manifest; two or more leading marks are an input error (exit 2, SIF-DEV-010A). Before, it hid the first line of a handoff, so a `Blocked:`,
  `Pending approval:` or `Branch:` on line 1 was silently unread (exit 0 was possible with a manifest). UTF-16 and UTF-32 text
  (UTF-16 LE is the documented default of `>` and `Out-File` in Windows PowerShell 5.1, not reproduced here; `Out-File -Encoding Unicode` was reproduced and writes UTF-16 LE; UTF-32 is not a default of that shell) is refused with exit 2 and a message that says to save as UTF-8; before,
  the handoff was not read at all and exit 0 was possible when a manifest supplied the branch and HEAD. Other undecodable bytes in a
  handoff are still replaced, but an `unknown` finding now names the first line (review required, exit 3, when no higher-priority contradiction or input error applies; never a silent clean result).
- **Clearer next-step text (SIF-DEV-010).** The advice for a missing `Branch:` or `HEAD:` line now shows a concrete example line (the old
  `<name>` and `<sha>` placeholders were shown as `\x3cname\x3e`). The working-tree finding says when the handoff or manifest itself is
  the untracked change and how to keep it out of the check (`.git/info/exclude`). A rejected `file:42` reference and a backticked
  `file#L10` reference now say what to write instead. Only suggestion text changed; no status, count or exit code.
- **Release engineering.** `pyproject.toml` gains project links; the CI driver and the manual workflow were extended
  (`beta/CI-PLAN.md`); `beta/BUILD-PROCEDURE.md` documents how the packages are built and what is reproducible.

## Intentional behaviour changes (please read)

1. A wrong-case **file** reference is `stale` (it makes the exit code 1) instead of verified. A wrong-case **directory**
   reference is unchanged from 0.2.0: `unknown`, "a directory; not inspected".
2. On a file system where a directory cannot be listed or exceeds 50,000 entries, references into it are `unknown` (exit 3) where 0.2.0
   verified them by existence. This is deliberate: correctness over speed.
3. Changed-file names in `repository.changed_files[*].path` and in the working-tree finding differ for non-ASCII and backslash names.
4. Suggestion text on `stale` findings may differ. Only the text.
5. Each run may list directories twice as much as before (the suggester has its own bounded verifier).
6. A manifest that starts with exactly one UTF-8 byte-order mark is accepted (0.2.0 rejected it as malformed JSON); one that starts with two or more is
   rejected with a message that names the repeated mark. A manifest in UTF-16 or
   UTF-32 is still rejected, now with a message that names the encoding.
7. A handoff that starts with exactly one UTF-8 byte-order mark is read from its first line (0.2.0 and the earlier candidate dropped that line).
   Two or more leading marks exit 2: the second mark would otherwise stay in front of line 1 and hide a `Blocked:` or `Pending approval:` there (SIF-DEV-010A).
   A handoff in UTF-16 or UTF-32 exits 2 (it exited 3, or 0 with a manifest, because it was not read). A handoff with other invalid
   UTF-8 gains one `unknown` finding, so a result that was exit 0 only because those bytes hid text is now exit 3.

## Remaining limitations

- Rename suggestions cover **staged** renames only. A rename already committed, or an unstaged move, produces no suggestion.
- Case folding uses `str.casefold` and the operating system must confirm the two names are one object; unusual file systems (Unicode
  normalisation, Windows 8.3 short names) yield `unknown`, not `stale`. Normalisation behaviour was simulated, not run on macOS.
- Everything in `beta/LIMITATIONS.md` remains. The new or updated items are L-28 to L-36; L-31 (macOS cause never established) and L-35
  (`file:line` references are `rejected`) matter most.
- Not changed, recorded for the owner: an Evidence reference written `src/a.py:42` is `rejected` (exit 1) and a drive-letter or
  `name.ext:42` target is ignored without a finding. Accepting a source-line locator would change a security-boundary rule, so it is a
  decision, not a correction (`beta/LIMITATIONS.md` L-35, L-36).

## Validation actually performed

| platform | what ran | result |
|---|---|---|
| Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, this workspace, SIF-DEV-005) | the complete CI driver (run before SIF-DEV-005A; 724 tests then, 725 now): 724 tests; the same 724 from the extracted sdist; 99 harness self-tests; 29 CI-tool self-tests; wheel and sdist build; offline install; demonstrations; 34-case differential against v0.2.0 | 707 passed, 17 skipped, 0 failures; sdist 18 skipped; differential 23 identical, 11 expected, 0 unexpected |
| Linux Debian 12 container, Python 3.11.2, Git 2.39.5, case-sensitive (agent-reported, this workspace, SIF-DEV-005; not a hosted run) | 725 tests; 99 harness and 37 tool self-tests; 34-case differential, real and with simulated case-insensitive resolution | 691 passed, 34 skipped, 0 failures; differential 27/7/0 real, 23/11/0 simulated |
| Linux, Python 3.13.5, Git 2.47.3 (independent review of the 705-test predecessor) | 705 tests; focused four-case differential | 677 passed, 28 skipped, 0 failures; 0 unexpected |
| GitHub-hosted run 47554566645 (commit `94dd5dd`, before SIF-DEV-005) (accepted result, not re-queried here) | 11 jobs | **3 Windows jobs passed, 8 failed** (3 Ubuntu, 4 macOS, Git 2.32.0): historical failure, kept |
| GitHub-hosted run 47639155514 (commit `cb8878e`, SIF-DEV-005 and 005A corrections) (accepted result) | 11 jobs | **7 passed**; the four macOS jobs failed at the driver's skip comparison |
| GitHub-hosted run 47647212496 (commit `bc2ef39`, SIF-DEV-007 correction) (accepted result) | the four active macOS jobs | **all four passed**. Runtime source identical to `cb8878e`. With the previous row: all 11 configurations have passed, in two runs at two commits; **not** one full-matrix run at one commit |
| macOS (the two findings L-31, L-32 of the first hosted run) | the cause was never established; the hosted macOS jobs now pass | |
| Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, this workspace, SIF-DEV-010 corrections) | 765 tests (725 + 40 new); the 34-case differential; 99 harness self-tests with the baseline export | 748 passed, 17 skipped, 0 failures; differential 23 identical, 11 expected, 0 unexpected; harness 2 skipped, 0 failures. **No hosted run covers these changes.** Not run: Linux, macOS, wheel and sdist builds (the hash-pinned setuptools 84.2.1 was not available offline) |

## Installing and upgrading

- **Today (nothing is published for 0.3.0):** there is nothing to install. Keep using 0.2.0 from its release page.
- **If the owner publishes 0.3.0 as a GitHub release:** follow `beta/INSTALLATION.md` for the new file names: download the wheel and
  `SHA256SUMS.txt`, verify the wheel's checksum **before** installing, then `pip install --no-index --no-deps <wheel>` into a new virtual
  environment. Upgrading from 0.2.0 needs no configuration change; existing handoffs and manifests keep working, and the JSON schema
  version is still 3.
- **If a package-index release is ever authorised:** the wording will be decided then. Note that when the only version on an index is
  a pre-release, a plain `pip install siftelo` installs it (PEP 440), so a release candidate must not be the first upload to the
  production index. These commands are **not** valid today.

## Thanks

Two of these changes started with feedback from external developers who tried the public release and commented publicly: the
deployment-evidence guidance and example, and the staged-rename suggestion. Thank you. Siftelo's maintainers made the design choices and
any mistakes are theirs.
