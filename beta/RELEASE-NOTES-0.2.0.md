# Siftelo 0.2.0: release notes (pre-publication record)

> **Historical record.** These notes were written while 0.2.0 was an unpublished release candidate. Their statements
> that the candidate is unpublished, that hosted CI has not been run, and that the published release is still 0.1.0
> are superseded by the GitHub release description for v0.2.0 (published 2026-12-01). The text below is kept as written.

Status: **proposed notes for an unpublished release candidate.** Nothing here has been pushed, tagged, released or
uploaded to any index. The published release is still 0.1.0. These notes describe what changed between the 0.1.0
release and this candidate, what consumers will see, and what is still limited. Claims are limited to what was
tested; see "Tested and not tested" below and `README.md`.

## What stays the same

* The four exit codes and their meanings: 0 `no_contradiction_detected`, 1 `contradiction_found`, 2 `error`,
  3 `review_required`. Exit 0 is still not verified readiness and authorises nothing.
* Siftelo is read-only, has no network code, writes no files, and uses only the Python standard library. Python 3.11
  or newer. No runtime dependency was added.
* The JSON `schema` string (`siftelo/preflight-report`) and the manifest schema (version 1).
* It is not a sandbox, and a result is not a security decision or an approval.

## Changes since 0.1.0

### 1. Working-tree state is tri-state, and the JSON report is schema version 3

`repository.dirty` is `true` or `false` only after the working-tree status was successfully inspected. It is `null`
when the tree was not inspected (blocked Git metadata, a repository configuration that is not audited, a failed
status command, a root mismatch, and so on), and `changed_files` is then empty. In 0.1.0 an uninspected tree was
reported as `dirty: false`, which a consumer could read as clean. The Markdown report now says
`Working tree dirty: unknown (not inspected)` with a `Why not inspected:` line, and never infers cleanliness from an
empty list of changed files.

The JSON `schema_version` is **3** (it was 2). Consumers that read `repository.dirty` must accept `null`, and
consumers that match `schema_version` must accept 3. The migration rules and examples are in
`beta/JSON-REPORT-V3.md`. Every Markdown report also carries a short static coverage notice.

### 2. Git metadata failures are an `unknown` result, not a crash

If Git fails, times out, overflows or returns nothing when asked where the repository's metadata lives, Siftelo now
stops inspecting that repository and reports a `git-metadata` `unknown` finding (`status_inspected` false, `dirty`
null). It exits 3 unless a contradiction (exit 1) or an input error (exit 2) takes precedence. In 0.1.0 this ended
in an uncaught exception and no report.

### 3. Filesystem permission failures are handled

If the operating system refuses access while Siftelo audits the Git configuration (for example `.git/worktrees`
cannot be listed), the configuration counts as not audited: status is not run, `dirty` is `null`, and a
`working-tree` `unknown` finding gives the reason. An unreadable object `alternates` location blocks the metadata
boundary. An evidence file or referenced path that cannot be read or examined is an `unknown` finding for that
item. An unreadable handoff or manifest is an input error (exit 2). In 0.1.0 these ended in a traceback. Only
access failures (`OSError`) are handled, nothing broader. Siftelo never changes permissions.

### 4. Fail-closed configuration auditing

Repositories whose configuration Siftelo does not audit (`extensions.worktreeConfig`, filters such as Git LFS,
includes, alternates) still get no working-tree status; that is unchanged. New in 0.2.0: a configuration that could
not be examined at all is treated as unaudited, and an unexaminable location of a `config.worktree` file is no
longer read as "absent" (a fail-open case found while testing), so `status` is never run on a configuration that
was not audited.

### 5. Every revision and branch assertion is checked

* Every distinct `HEAD:`, `Commit:` and `SHA:` value is compared with the current HEAD on its own. Order no longer
  matters, an abbreviated and a full SHA of the same commit are not a conflict, and a value that does not match is
  `stale`. In 0.1.0 only the first valid value was compared.
* Every distinct `Branch:` value is compared with the actual branch on its own, exactly and case-sensitively. A
  conflicting value is `stale`. **Exit-code change:** a handoff with two different `Branch:` values used to exit 3 or
  1 depending on line order; it now exits 1 whenever the branch can be read.
* The manifest's `expected_head` and `expected_branch` are still checked independently. A value repeated on several
  lines is one finding. Warnings about conflicting assertions are deterministic and order-independent.
* Historical revisions have no syntax and are never inferred from wording. `Previous HEAD:` or a SHA in narrative is
  not read. A list of earlier commits must not use `HEAD:`, `Commit:` or `SHA:`.

### 6. Decorated metadata is read, and nothing recognised is dropped

`Branch:`, `HEAD:`, `Commit:` and `SHA:` are read in plain text, with quoted values, with a single-backtick
inline-code value, with a bold key (`**Branch:**`, `**Branch**:`, and the `__` forms), and after list or blockquote
markers. In 0.1.0 and in earlier candidates a line such as ``Branch: `other` `` or `**HEAD:** abc1234` was silently
ignored, so a contradiction could exit 0.

A recognised key with an empty value, an unterminated or double-backtick value, or a revision that is not 7 to 40
hex digits gives one `unknown` warning. A line that starts with a key in emphasis the notation does not read
(`**Branch: main**`, `*Branch:* main`) gives one `unknown` warning that it was not read. The exact grammar is in
`beta/QUICKSTART.md` section 4.2a and the `siftelo.handoff` module docstring. This is not a general Markdown parser,
and narrative text and code blocks are still never read.

### 7. Installation, documentation and reporting

* The install guides put the checksum-verified, offline (`--no-index --no-deps`) wheel install first and explain how to
  tell a candidate wheel from the published 0.1.0 wheel.
* New `beta/JSON-REPORT-V3.md`, new reading notes in `beta/QUICKSTART.md` (working-tree states, revision and branch
  assertions, notation, escaping), and an expanded `beta/LIMITATIONS.md`.
* The test fixtures no longer depend on the machine's Git configuration or inherited `GIT_*` variables.

### 8. Report wording for current-state assertions

Supported `Branch:`, `HEAD:`, `Commit:` and `SHA:` declarations are described as **current-state assertions**. A
`stale` result is a mismatch under that convention: the handoff and the repository disagree, and the report does not
say which one is correct. It does not establish that a historical statement is false. Missing supported assertions
do not establish that the handoff contains no narrative metadata. `unknown` means insufficient verification, not a
false statement. Stale suggestions are review-first: establish which repository state is authoritative before
changing a branch or a revision. The earlier "switch to the expected branch" and "re-read against HEAD" guidance is
replaced. The Markdown report carries a static "Assertion notice" block that states this. No status, category, exit
code or JSON field changed, and the schema version stays 3.

Historical context is still not inferred. A `Commit:` line under a heading such as "Historical milestone" is still a
current-state assertion (exit 1 if it differs), and a trailing word such as "(historical)" is not read.

### 9. Structured handoff guidance and the optional `siftelo template` command (SIF-B10)

* `beta/STRUCTURED-HANDOFF.md` is guidance, not a required format. It separates current repository assertions,
  historical revisions, evidence references, agent-reported test results, and blockers and approvals, and gives a
  copyable handoff example and an optional manifest example. It uses only the existing grammar and manifest schema.
  Nothing in it generates a handoff automatically.
* `siftelo template` prints a deterministic, unfilled Markdown handoff template to stdout. It reads no repository,
  runs no subprocess and makes no network call. Its Branch and HEAD lines are empty, so an unfilled copy is exit 3,
  never verified. The command accepts only `-h` and `--help`; any other argument is refused with exit 2. Existing check invocations
  are unchanged. Exit 0 from `siftelo template` means only that the text was printed.

### 10. Dirty-state values for testing handoffs

Documented precisely in `beta/STRUCTURED-HANDOFF.md`, section 4: an inspected clean tree is `dirty: false`, an
inspected dirty tree is `dirty: true`, and an uninspected tree is `dirty: null`. A detached HEAD does not change the
dirty value; it affects branch verification separately. This restates the rules of section 1 and changes no output.

## Consumer-visible behaviour changes (summary)

| Situation | 0.1.0 | 0.2.0 |
|---|---|---|
| Working tree not inspected | JSON `dirty: false`; Markdown `Working tree dirty: no` | JSON `dirty: null`; Markdown `unknown (not inspected)` with a reason |
| JSON `schema_version` | 2 | 3 |
| Git cannot report its metadata location | traceback, no report | `git-metadata` `unknown`, exit 3 |
| Unreadable `.git/worktrees`, evidence, referenced path | traceback | `unknown` finding, exit 3 (exit 2 for the handoff or manifest) |
| `Branch: main` then `Branch: other` | exit 3 | exit 1 (either order) |
| `HEAD:` lines with different values | first value compared | each distinct value compared; stale value exit 1 |
| ``Branch: `other` ``, `**Branch:** other`, `` HEAD: `deadbee` `` | ignored, exit 0 possible | read and checked; exit 1 on a contradiction |
| `Branch:` with an empty value, or a malformed decorated line | ignored | one `unknown` warning, exit 3 at best |
| `*Branch: main` (star bullet without a space) | read as a bullet | one `unknown` warning that it was not read |
| Wording of `stale`, missing-assertion and detached-HEAD findings | earlier wording | reworded as in section 8; statuses, categories and exit codes unchanged |
| Markdown report | no assertion notice | adds an "Assertion notice" block after the coverage notice |
| `siftelo template` | not a command (usage error) | prints an unfilled template, exit 0; any argument other than `-h` or `--help` exits 2 |

A handoff that was reported clean (exit 0) only because a decorated line was ignored can now report exit 1 or 3.
That is the intended correction.

## Known limitations that remain

* **Platforms.** For the 0.2.0 candidate source distribution, Linux (Python 3.13.5, Git 2.47.3, unprivileged account)
  is an independent review result: 465 tests discovered, 460 passed, 5 Windows-only skips, 0 failures. Windows 11
  (Python 3.13.3, Git 2.52.0) is agent-reported from this workspace: 465 discovered, 460 passed, 5 POSIX-only skips.
  macOS, Python 3.11 and 3.12 on a local machine, Git versions other than those two, the 2.32 floor and GitHub-hosted
  runners have not been run for this candidate. The hosted CI workflow is manual-only and has not been authorised or
  run for this candidate. Hosted results in the README are for the earlier 0.1.0 release.
* **Windows path readability in Markdown.** A backslash that would combine with the next characters into an escape is
  shown as `\`, so `C:
ew` reads as `C:\new`. The escaping protects terminal and Markdown output and is kept;
  the change is deferred (`beta/LIMITATIONS.md`, L-26).
* **Windows CRLF checkouts.** Siftelo ignores system and global Git configuration, so a checkout that Git converted
  from LF to CRLF can be listed as modified while plain `git status` says clean. It is reported, never hidden. A
  repository-local `core.autocrlf` or a `.gitattributes` gives a machine-independent answer.
* **Heuristic parsing.** Only exact markers are read (`Blocked:` / `Blocker:`, `Pending approval:`, the four metadata
  keys). A value is read from the first token on its line. Free-form wording, double-backtick code, tables, HTML,
  stacked markers and nested constructs are not interpreted.
* **Submodules are not inspected.** Link checks confirm existence only. Test claims are never verified.
* **Build reproducibility.** Wheel bytes depend on the source line endings. The candidate is built from an export made
  with `git -c core.autocrlf=false archive`, whose text files are LF and match the committed blobs. The sdist archive
  bytes are not reproducible, although its contents are.
* **Not a sandbox.** See `beta/SECURITY-GUIDANCE.md`.
* **Open owner items, unchanged by this candidate.** Trademark review of the name (L-02), private vulnerability
  reporting (L-14), and review of the pinned CI actions (L-21).

## Tested and not tested

Agent-reported on Windows 11, produced in this workspace: the full unit suite (465 tests, 460 passed, 5 POSIX-only
tests skipped), the same suite inside the extracted source distribution, a reproducible wheel build, an offline
install into a new virtual environment, all four exit codes, and the synthetic demonstrations.

Independent review on Linux (not produced in this workspace): 465 tests discovered, 460 passed, 5 Windows-only
skips, 0 failures, in 17.306 seconds; all five POSIX permission-bit tests passed; the offline installation and the
installed template checks passed.

Not tested: everything under "Platforms" above. Siftelo has no security certification and none is claimed.
