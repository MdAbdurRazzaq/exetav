# Siftelo 0.3.0: release notes (DRAFT, unpublished)

> **Draft for the owner's review.** Nothing described here is released. The source tree is the local candidate `0.3.0rc1`. The currently
> supported public release is **0.2.0**. Platform results below are those actually obtained. A hosted validation was run once (run
> 47554566645, commit `94dd5dd`): 3 Windows jobs passed and 8 failed; the corrections of SIF-DEV-005 have not run on a hosted runner.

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

## Remaining limitations

- Rename suggestions cover **staged** renames only. A rename already committed, or an unstaged move, produces no suggestion.
- Case folding uses `str.casefold` and the operating system must confirm the two names are one object; unusual file systems (Unicode
  normalisation, Windows 8.3 short names) yield `unknown`, not `stale`. Normalisation behaviour was simulated, not run on macOS.
- Everything in `beta/LIMITATIONS.md` remains. The new or updated items are L-28 to L-33; L-31 (macOS, unresolved) matters most.

## Validation actually performed

| platform | what ran | result |
|---|---|---|
| Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported, this workspace, SIF-DEV-005) | the complete CI driver (run before SIF-DEV-005A; 724 tests then, 725 now): 724 tests; the same 724 from the extracted sdist; 99 harness self-tests; 29 CI-tool self-tests; wheel and sdist build; offline install; demonstrations; 34-case differential against v0.2.0 | 707 passed, 17 skipped, 0 failures; sdist 18 skipped; differential 23 identical, 11 expected, 0 unexpected |
| Linux Debian 12 container, Python 3.11.2, Git 2.39.5, case-sensitive (agent-reported, this workspace, SIF-DEV-005; not a hosted run) | 725 tests; 99 harness and 37 tool self-tests; 34-case differential, real and with simulated case-insensitive resolution | 691 passed, 34 skipped, 0 failures; differential 27/7/0 real, 23/11/0 simulated |
| Linux, Python 3.13.5, Git 2.47.3 (independent review of the 705-test predecessor) | 705 tests; focused four-case differential | 677 passed, 28 skipped, 0 failures; 0 unexpected |
| GitHub-hosted run 47554566645 (commit `94dd5dd`, before SIF-DEV-005) | 11 jobs | **3 Windows jobs passed, 8 failed** (3 Ubuntu, 4 macOS, Git 2.32.0); corrections are local and not re-run |
| macOS, Git 2.32.0 | **failed in the hosted run; not explained or re-run** | |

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
