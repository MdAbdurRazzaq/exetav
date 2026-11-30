# Structured handoff guidance (0.2.0 candidate)

This guide shows one way to write a handoff that Siftelo can check. It is **guidance, not a required format**.
Siftelo reads any Markdown handoff, and it reads only the explicit markers described here. Nothing in this guide
generates a handoff automatically, and no repository state is written for you. The author decides what to say and
what to verify.

## 1. Sections, kept apart

Write each kind of statement under its own heading so a reader (or a reviewer) can tell them apart.

| Section | What it holds | How Siftelo treats it |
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

- The unit tests passed on the author's machine. Not re-executed by Siftelo.

## Blockers and approvals

- Blocked: waiting for the reviewer's decision on the public wording.
- Pending approval: publish the summary publicly.

## Next steps

1. Review the evidence files.
2. Decide on the publication approval.
```

Run it with:

```powershell
siftelo --project-root . --handoff handoff.md
```

## 3. Optional manifest example

A manifest adds checks that the Markdown cannot express, such as an evidence hash and a claim status. It is optional.
The schema is version 1 (`beta/JSON-REPORT-V3.md` covers the report, and `src/siftelo/manifest.py` holds the
authoritative field list). Unknown fields are refused. Replace the placeholder `sha256` with a real 64-character
hex digest before you run Siftelo: a malformed value is an input error (exit 2), not a finding.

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
  claims. Siftelo does not parse other narrative results, such as "all green" or "reviewed by a colleague", and
  produces no finding for them.

Unsupported (not read as assertions, and never inferred to be one):

- `Previous HEAD:`, `Parent:`, or any key in the middle of a sentence.
- A SHA or branch name in ordinary prose, or inside a fenced or indented code block.
- A line that starts with a key wrapped in emphasis the grammar does not read, such as `**Branch: main**`. Siftelo
  names such a line in a warning instead of ignoring it silently.

## 6. Historical references

Siftelo does not infer historical context from headings, prose or trailing words. A `HEAD:`, `Commit:`, `SHA:` or
`Branch:` line is a current-state assertion wherever it appears. Under a heading such as "Historical milestone", an
old revision on a `Commit:` line is still checked, and a mismatch is reported as `stale` (exit 1).

To record history without an assertion, write it in prose or as `Previous HEAD:` with no supported key, as in the
example above. Siftelo then records nothing about it.

## 7. Scope of external Git metadata approval

By default Siftelo reads Git metadata only inside the project root. A linked worktree or a separate Git directory
keeps its metadata outside the root, and that metadata is reported as `unknown`.

`--allow-external-git-metadata` approves reading that metadata. It widens only the Git-metadata boundary. It does not
let Siftelo read project content outside the root, and the full configuration audit still runs. Give the flag only
when you know where the metadata lives.

## 8. How results are read

- Exit 0: no contradiction. This is **not** verified readiness, and it authorises nothing.
- Exit 1: a contradiction (a `stale` or `rejected` item).
- Exit 2: input error.
- Exit 3: review required. `unknown` means insufficient verification. It is not a false statement.

Before you change a branch or a revision, decide which repository state is authoritative. Then correct either the
handoff or the repository, and run Siftelo again.
