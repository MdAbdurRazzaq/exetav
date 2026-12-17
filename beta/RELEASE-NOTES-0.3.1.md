# Exetav 0.3.1: release notes

**Ground your next move.** 0.3.1 is a small follow-up to 0.3.0. It makes the missing-reference advice say where Exetav
looked, fixes how a POSIX file name with a literal backslash is shown, and records the repository address. These notes
describe the version; they do not state where it is published. Release files, when a `v0.3.1` release exists, are its
assets on the project's GitHub releases page (`README.md`, "Install"). Publication status is given by the project's GitHub releases page; this document does not describe a package-index install.

## Summary

- **Verdicts, exit codes and the JSON report are unchanged.** `status`, `category`, `subject`, `message`, `evidence`,
  counts, exit codes 0 to 3, every JSON key and `schema_version` 3 are the same as in 0.3.0. Only one advisory text
  changes (below).
- **Suggestion text changes for one case.** A `stale` missing reference gains one sentence naming the location Exetav
  looked up. A consumer that matches the whole `suggestion` string must match its prefix instead (see below).
- **The package metadata names the renamed repository.** The project URLs now point at `MdAbdurRazzaq/exetav`.
- **Source code.** Compared with the published 0.3.0 tree, `src/exetav/` changes only for the lookup diagnostic (section 1 to 3 below) and the version string. The 0.3.1 release commit changes `src/` only in the version string.
- No new dependency, no network access, no new Git command.

## Changes since 0.3.0

### 1. The missing-reference advice names the lookup location (EXE-DEV-001)

Before, a reference missing from the working tree was reported as `stale` with only the generic advice, so an author
could not tell why a path that exists on disk was reported missing. The advice now adds one sentence:

- for a Markdown link: ` Looked for 'docs/gone.md' (relative to the project root; a Markdown link is resolved from the handoff's own directory).`
- for a backticked path: ` Looked for 'docs/gone.md' (relative to the project root; a backticked path is not resolved from the handoff's directory).`

The sentence is added only after the path has passed containment. A rejected reference, an existing file, a directory
and a manifest evidence finding get exactly the advice they had before. A rename suggestion and the fragment hint still
follow the generic advice, unchanged.

### 2. POSIX file names with a literal backslash (EXE-DEV-001B, EXE-DEV-001C)

On POSIX a backslash is a file-name character, not a separator. The lookup sentence says so when it applies, and the
JSON and Markdown output show such a name without ambiguity. A Markdown link still treats a backslash as a separator,
as before.

### 3. Long lookup locations

The sentence is left out when the displayed location is empty or `.`, is absolute, contains a `..` segment, or is longer than 200 characters, so the advice stays short.
The finding keeps its status and every other field.

### 4. Repository address in the package metadata

The project URLs in the package metadata (`Homepage`, `Source`, `Issues`, `Security`) now name `MdAbdurRazzaq/exetav`.
The change is a separate commit so that it can be reviewed on its own. Earlier release notes and the Siftelo 0.1.0 and
0.2.0 records keep the addresses they had when they were published.

## Compatibility

- **Consumers that match suggestion text.** A consumer that compares the whole `suggestion` of a missing reference with
  the 0.3.0 text will see a difference. Match the generic advice as a prefix, `Update or remove the reference in the
  handoff.`, and treat the rest as advisory text. Nothing else in the report changes.
- **Scripts.** No command, option, exit code or JSON key changes. The distribution, package and command names are
  still `exetav`. Scripts from Siftelo 0.2.0 need the migration described in `beta/MIGRATING-FROM-SIFTELO.md`.

## Known limitation added (L-39)

On Windows, a symbolic link inside the project whose target does not exist, and whose target is spelled through an
alias of the project root, is reported `rejected` rather than `stale`. Windows cannot fully resolve a path that does
not exist, so Exetav cannot show that the target stays inside the root, and it refuses it. The link is not followed and
its target is not shown. The same alias is followed normally when the target exists. This is the behaviour of 0.3.0 as
well. See `beta/LIMITATIONS.md`, L-39. The exact cause of the earlier hosted Windows failure was not confirmed.

## Validation status

- **Validation commit `4eac4f7`** (before the version declaration and the metadata links), hosted run
  [50000515981](https://github.com/MdAbdurRazzaq/exetav/actions/runs/50000515981): all 11 standard jobs passed. These
  are the Windows, Ubuntu and macOS jobs on Python 3.11 to 3.13, including macOS arm64 Python 3.13. Each job ran the
  unit suite, the CI-tool tests, the differential harness self-tests, the 34-case differential against v0.2.0 (native and
  simulated case-insensitive resolution), packaging, reproducibility checks and offline installation. The Git 2.32.0
  job was not requested for that run.
- **The tagged release commit** must pass its own hosted validation, including the Git 2.32.0 job, before publication. Until a run of that commit passes, these notes do not claim that it was validated.
- **Known gaps.** An independent reviewer ran native Linux checks on the validation commit `4eac4f7` (the focused
  diagnostic module, the targeted expectation and overlay tests, the four corpus fixtures and the harness module). The
  complete native differential was not run there, because the v0.2.0 baseline was not available to the reviewer.
- Earlier runs (0.3.0 and the diagnostics candidate) are recorded in `README.md` and `beta/LIMITATIONS.md`; the 0.3.0
  notes are in `beta/RELEASE-NOTES-0.3.0.md`.

## Files

Release files, when published, are `exetav-0.3.1-py3-none-any.whl` (the wheel), `exetav-0.3.1.tar.gz` (the source
distribution) and `SHA256SUMS.txt`. Checksums of files built locally are not the release checksums (`beta/LIMITATIONS.md`,
L-29). Use the files from the release only.
