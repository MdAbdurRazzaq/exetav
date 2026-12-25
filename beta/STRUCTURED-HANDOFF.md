# Structured handoff guidance (0.2.0 candidate)

This guide shows one way to write a handoff that Exetav can check. It is **guidance, not a required format**.
Exetav reads any Markdown handoff, and it reads only the explicit markers described here. Nothing in this guide
generates a handoff automatically, and no repository state is written for you. The author decides what to say and
what to verify.

**File basics (SIF-DEV-010).** Save the handoff and the manifest as UTF-8; exactly one optional leading byte-order mark is accepted (two or more exit 2). UTF-16 and UTF-32 are refused
(exit 2). Invalid UTF-8 bytes give an `unknown` finding (exit 3 when nothing of higher priority applies). Keep them out of the working-tree check by listing them in `.git/info/exclude` rather than committing them (a commit moves
HEAD). In an Evidence section write a file path alone: `src/parser.py:42` is `rejected` and `src/parser.py#L10` in backticks is `stale`.

## 1. Sections, kept apart

Write each kind of statement under its own heading so a reader (or a reviewer) can tell them apart.

| Section | What it holds | How Exetav treats it |
|---|---|---|
| Current repository assertions | `Branch:`, `HEAD:`, `Commit:` or `SHA:` lines | Read as **current-state** assertions and compared with the repository. A mismatch is `stale`. |
| Historical revisions | Prose, or `Previous HEAD:` lines | **Not read** as assertions. Never compared, never used to decide anything. |
| Evidence references | `[label](relative/path)` links and backticked paths under `## Evidence` | Each path is checked: present, hashed if a manifest gives a hash, or `stale` / `rejected` when it cannot be used. |
| Agent-reported test results | Only sentences that match the recognised test-success pattern (a test, check or CI word followed closely by a pass-type word, such as "the unit tests passed") | Recorded as `agent_reported` claims. Never treated as verified and never re-run. Other narrative results are not parsed and produce no finding. |
| Outstanding blockers and approvals | `Blocked:` / `Blocker:` lines (blockers) and `Pending approval:` lines (approvals) | A blocker is `agent_reported`: the author's statement, not verified and never resolved here. A pending approval is `unknown`: open and not granted. A manifest approval recorded as `pending` is `unknown`; one recorded as granted is `agent_reported` and is not an authorisation. |

## 2. Copyable example

The revision below is a synthetic placeholder. Replace it with the commit you actually checked, and keep the lines
in the grammar shown. Anything this example does not mark is prose.

```markdown
# Handoff: <short title>

## Current repository assertions

Branch: feature/example-branch
HEAD: 0123456789abcdef0123456789abcdef01234567

## Historical revisions

Previous HEAD (historical, not checked): 89abcdef0123456789abcdef0123456789abcdef

## Evidence

- [Test run output](reports/run.txt)
- `reports/summary.md`

## Agent-reported test results

- The unit tests passed on the author's machine. Not re-executed by Exetav.

## Blockers and approvals

- Blocked: waiting for the reviewer's decision on the public wording.
- Pending approval: publish the summary publicly.

## Next steps

1. Review the evidence files.
2. Decide on the publication approval.
```

Run it with:

```powershell
exetav --project-root . --handoff handoff.md
```

## 3. Optional manifest example

A manifest adds checks that the Markdown cannot express, such as an evidence hash and a claim status. It is optional.
The schema is version 1 (`beta/JSON-REPORT-V3.md` covers the report, and `src/exetav/manifest.py` holds the
authoritative field list). Unknown fields are refused. Replace the placeholder `sha256` with a real 64-character
hex digest before you run Exetav: a malformed value is an input error (exit 2), not a finding.

```json
{
  "schema_version": 1,
  "repository": {
    "expected_head": "0123456789abcdef0123456789abcdef01234567",
    "expected_branch": "feature/example-branch"
  },
  "evidence": [
    {"path": "reports/run.txt", "sha256": "<64 hex characters from sha256sum>", "label": "test run output"}
  ],
  "approvals": [
    {"id": "publication", "description": "Publish the summary publicly", "status": "pending"}
  ],
  "claims": [
    {"id": "tests-passed", "text": "Unit tests passed (agent-reported)", "status": "agent_reported"}
  ]
}
```

## 4. Dirty-state semantics for testing handoffs

The working-tree state is reported separately from the handoff text. Use these values when you read a report
(`repository.dirty` in JSON, `Working tree dirty:` in Markdown):

| Situation | JSON `repository.dirty` | Markdown line |
|---|---|---|
| Status inspected, tree clean | `false` | `Working tree dirty: no` |
| Status inspected, tree dirty | `true` | `Working tree dirty: yes` |
| Status not inspected | `null` | `Working tree dirty: unknown (not inspected)`, with a `Why not inspected:` line |

`null` is never clean. A detached HEAD does not change the dirty value. It affects **branch** verification
separately: the branch finding is `unknown`, because no current branch exists to compare.

## 5. Recognised and unsupported patterns

Recognised (read as current-state assertions):

- `Branch: <name>`, `HEAD: <hex>`, `Commit: <hex>`, `SHA: <hex>`, at the start of a line, optionally bold, in a list
  item or a blockquote, with an optional backticked value. Revisions are 7 to 40 hex characters.
- Anything after the value, such as `(current)`, is not read.
- Test-success sentences: a test, check or CI word followed closely by a pass-type word. These become `agent_reported`
  claims. Exetav does not parse other narrative results, such as "all green" or "reviewed by a colleague", and
  produces no finding for them.

Unsupported (not read as assertions, and never inferred to be one):

- `Previous HEAD:`, `Parent:`, or any key in the middle of a sentence.
- A SHA or branch name in ordinary prose, or inside a fenced or indented code block.
- A line that starts with a key wrapped in emphasis the grammar does not read, such as `**Branch: main**`. Exetav
  names such a line in a warning instead of ignoring it silently.

## 6. Historical references

Exetav does not infer historical context from headings, prose or trailing words. A `HEAD:`, `Commit:`, `SHA:` or
`Branch:` line is a current-state assertion wherever it appears. Under a heading such as "Historical milestone", an
old revision on a `Commit:` line is still checked, and a mismatch is reported as `stale` (exit 1).

To record history without an assertion, write it in prose or as `Previous HEAD:` with no supported key, as in the
example above. Exetav then records nothing about it.

## 7. Scope of external Git metadata approval

By default Exetav reads Git metadata only inside the project root. A linked worktree or a separate Git directory
keeps its metadata outside the root, and that metadata is reported as `unknown`.

`--allow-external-git-metadata` approves reading that metadata. **From 0.3.2.** Links inside the metadata are
covered by the same approval. It widens only the Git-metadata boundary. It does not
let Exetav read project content outside the root, and the full configuration audit still runs. Give the flag only
when you know where the metadata lives.

## 8. How results are read

- Exit 0: no contradiction. This is **not** verified readiness, and it authorises nothing.
- Exit 1: a contradiction (a `stale` or `rejected` item).
- Exit 2: input error.
- Exit 3: review required. `unknown` means insufficient verification. It is not a false statement.

Before you change a branch or a revision, decide which repository state is authoritative. Then correct either the
handoff or the repository, and run Exetav again.

## 9. Deployment and other external observations

Something seen outside the repository, such as a production route, a dashboard or a hosted build, can be recorded as
a file and linked as evidence. Exetav then does only two things with it: it checks that the file exists, and, if a
manifest gives a hash, it checks that the file still has the recorded bytes.

- A present file, or a matching hash, shows that the file is unchanged since the hash was recorded. It does **not**
  show that what the file says is true, and it does not show that it is still current.
- Exetav does not contact any server and does not verify deployment health, readiness, test success or security.
- Record the observation in the file itself: the URL, the UTC time, the result, the method, and the commit.
- Keep what the file says as a manifest claim with status `agent_reported`. It stays the author's claim, and while it
  is under review the exit code is 3.
- A sentence such as "the route is live" in the handoff prose is not parsed. A handoff made only of such prose and
  matching `Branch:` and `HEAD:` lines exits 0, and that exit says nothing about the route.

`beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md` walks through a synthetic example (a merged commit, a production route that
returned 404, an observation file, a manifest with its hash and an `agent_reported` claim) with the real exit codes:
3 for the unaltered file, 1 once the file is altered. The example uses a reserved `.invalid` domain, and no request is made.

## 10. Changed files in the report (0.3.0 candidate)

The working-tree status is read from Git in its NUL-delimited form (`status --porcelain=v1 -z`). A changed path is
reported exactly as Git names it. A name with a space, a quote, a backslash, a tab, a newline, a literal ` -> ` or
a non-ASCII character is no longer quoted, unescaped or altered (before this change a backslash was rewritten as
`/`). A byte that is not valid UTF-8 is not replaced by a lookalike character: it is kept and shown as an escape such
as `\udcff`, with a note in the report. If Git's output is truncated or malformed, the status is treated as **not
inspected** (`dirty` is `null`), never as a clean tree.

When a reference in the handoff is stale and Git reports a **staged** rename from that path, the existing
`suggestion` on that finding may name the new location. This is text only: the finding stays `stale`, the candidate
is not checked as a reference and is never marked verified, and no count, exit code or JSON key changes. A Git
rename report is a similarity heuristic, not proof that the file is the same file. Renames that are only committed
(visible in `git diff` against an earlier revision), unstaged moves and files that Git did not pair produce no
suggestion in this version.

On a case-insensitive file system (the default on Windows and macOS) a reference with the wrong letter case, such as
`Docs/Plan.md` for a file named `docs/plan.md`, used to resolve and count as present. It is now compared with the
exact spelling on disk. A mismatch is `stale`; a path whose spelling cannot be established (for example a directory
that cannot be listed, or a name that cannot be compared safely) is `unknown`. A reference to a directory is not
inspected and stays `unknown` whatever its letter case. See `beta/LIMITATIONS.md`.

## 11. Path conventions (0.3.1)

A Markdown link is resolved from the handoff's own directory. A backticked path is always resolved from the project
root. Write the same path form that the rule for its kind expects, or the check reports the reference as missing and
names the location it looked up.

For a handoff at `.handoff/handoff.md`, a link `[A](evidence/a.txt)` is looked up at `.handoff/evidence/a.txt`; the
backticked path `` `evidence/a.txt` `` is looked up at `evidence/a.txt`. Use `../evidence/a.txt` in the link, or the
root-relative form in backticks, to point at the file. On POSIX a backslash in a backticked path is a literal file-name
character, and the message says so.

## 12. Line references and link forms (0.4.0)

One position at the end of a reference is removed before anything is looked up. The finding names the path and says the
position was not checked. Exetav never opens a referenced file to find a line.

| Written | Read as |
|---|---|
| `src/a.py:42`, `:10-20`, `:3:7`, `#L5`, `#L5-L9`, `#L5C2-L9C4` | the file `src/a.py` |
| `a.py:2`, `Makefile:3`, `runme:3` when that file exists | the file; a host and port, if meant, is not checked |
| `missing.py:2`, `example.com:80`, `Rakefile:3` when no such file exists | `unknown`: ambiguous, nothing verified |
| `redis:6379` and other names with no dot, no slash and no such file | ignored (a link that is not URL-like, such as `[r](my_file:3)`, stays `rejected`) |
| `src/a.py:2#L3`, `src/a.py#L2:3`, `src/a.py#L0`, `#L5-L2`, `#L2-` | `unknown`: more than one position or a malformed one, nothing verified |
| `src/a.py:stream#L2` | `rejected`: a colon that is not a position |
| `http:80`, `file:3`, `data:3`, `ssh:22`, anything with `scheme://` | ignored: a URI, even if a file has that name |
| `C:/x`, `c:5` (drive letters) | `unknown`; never looked up |

**Positions.** Numbers are ASCII, start at 1 and have at most seven digits, and a range must not run backwards.
Anything else after a colon, such as `:0` or `:20-10`, is not a position, and the colon is treated as before
(`rejected`, or ignored for a URL-like name). A backticked path whose real file name ends like a `#L` fragment is
checked as that file.

**Other link fragments.** A link's `#intro` is removed, and the message says it was not checked. In backticks,
`src/a.py#intro` is the file name as written.

**Reserved schemes.** `about`, `data`, `doi`, `fax`, `file`, `ftp`, `ftps`, `geo`, `git`, `http`, `https`, `isbn`,
`javascript`, `localhost`, `magnet`, `mailto`, `news`, `nntp`, `sip`, `sips`, `skype`, `sms`, `ssh`, `tel`, `urn`,
`ws`, `wss`, `xmpp`, in any letter case. To reference a file with such a name and a position, write a path with a
slash: `./data:3`.

A colon that is part of a position never reaches the file system. Other colons are refused by the path check before
any file access, so `src/a.py:stream` is `rejected` and `src/a.py:2` is always line 2 of `src/a.py`. A manifest evidence
path is never split into a position: a colon in it is `rejected`.

**Length.** A reference or manifest evidence path of more than 4096 characters or 128 parts is not looked up. It is
`unknown`, unless its text alone shows that it must be `rejected`: it leaves the root, holds a colon that is not a
position, or holds a reserved Windows device name or a name ending in a dot or a space. Links inside the file system
cannot be judged without a lookup.

**Links.** `[label](destination)`, where the destination may be written `<docs/my file.md>` and may be followed by a
title in quotes or parentheses. Nothing else of Markdown is understood: no reference-style links, backslash escapes,
nested brackets or parentheses, or links split over lines.
