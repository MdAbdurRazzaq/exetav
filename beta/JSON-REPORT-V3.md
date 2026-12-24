# JSON report: schema version 3 (migration from version 2)

This note applies to `exetav --format json` (`siftelo --format json` in 0.2.0). It covers the one field whose meaning changed in
`schema_version` 3, and shows how a consumer can support both versions.

## What did not change

* The schema identifier stays `"schema": "siftelo/preflight-report"`.
* The manifest schema stays at `schema_version` 1.
* Finding categories, statuses, readiness values and exit codes are unchanged.
* No new JSON field was added. The Markdown coverage notice is not in the JSON.

## What changed

Only `repository.dirty` changed. In version 2 it was a boolean even when the working tree was not
inspected, and `false` then meant "clean". That was a defect. In version 3 the field is tri-state.

| Situation | `repository.status_inspected` | `repository.dirty`, version 2 | `repository.dirty`, version 3 | `repository.changed_files` |
|---|---|---|---|---|
| Status successfully inspected, tree clean | `true` | `false` | `false` | `[]`, meaningful |
| Status successfully inspected, tree dirty | `true` | `true` | `true` | the listed paths (at most 200; `changed_files_truncated` says when more exist) |
| Status not inspected (blocked metadata, skipped config, configuration audit that could not be completed, failed command, root mismatch, not a repository) | `false` | `false` (wrongly implies clean) | `null` | `[]`, no evidentiary meaning |
| Input error (exit 2) | the `repository` object is `{}` | key absent | key absent | absent |

Version 3 never reports `false` for an uninspected tree. `null` means "not established".

## Rules for every consumer

1. Read `schema_version` first. Accept `2` and `3`. Reject any other value.
2. Use explicit identity checks: `is True`, `is False`, `is None`. Do not test truthiness. `None`,
   `False` and `[]` are all falsy, and a falsy value is not a clean result.
3. An empty `changed_files` list is evidence of a clean tree only after successful inspection, that is
   when `status_inspected is True` and `dirty is False`. Never infer cleanliness from the list alone.
4. The `repository` object can be `{}` (exit 2 input errors), or a key can be absent. Treat either as unknown.

## Example: one function for both versions

```python
import json

SUPPORTED_SCHEMA_VERSIONS = (2, 3)


def working_tree_state(report: dict) -> str:
    """Return "clean", "dirty" or "unknown". Uses explicit identity checks only."""
    version = report.get("schema_version")
    if version not in SUPPORTED_SCHEMA_VERSIONS:  # `True` is not 2 or 3 under `in`, so it is rejected
        raise ValueError(f"unsupported schema_version: {version!r}")

    repo = report.get("repository")
    if not isinstance(repo, dict):
        return "unknown"  # input-error report: nothing was inspected

    if repo.get("status_inspected") is not True:
        # Version 2 reports dirty=false here, which is NOT a clean result.
        # Version 3 reports dirty=null. Both map to "unknown".
        return "unknown"

    dirty = repo.get("dirty")
    if dirty is True:
        return "dirty"
    if dirty is False:
        return "clean"
    return "unknown"  # missing or invalid value: never clean


if __name__ == "__main__":
    text = open("report.json", encoding="utf-8").read()
    print(working_tree_state(json.loads(text)))
```

### What a version 2 consumer must change

A consumer that reads only `dirty` treats a version 2 uninspected tree as clean. For example, this
logic is wrong for version 2 and must not be kept:

```python
# WRONG for schema_version 2: an uninspected tree also has dirty == false here.
clean = report["repository"]["dirty"] is False
```

Check `status_inspected is True` first, as in the function above.

## Example output

Abridged from the synthetic examples. Values such as paths and HEAD vary by machine.

Inspected, clean tree (version 3):

```json
"repository": {
  "branch": "main",
  "changed_files": [],
  "changed_files_truncated": false,
  "dirty": false,
  "status_inspected": true,
  "status_skip_reason": null
},
"schema_version": 3
```

Uninspected tree, approval not given (version 3):

```json
"repository": {
  "blocked_reason": "Git metadata lies outside the project root (...); approve it with --allow-external-git-metadata",
  "changed_files": [],
  "changed_files_truncated": false,
  "dirty": null,
  "status_inspected": false,
  "status_skip_reason": null
},
"schema_version": 3
```

The same uninspected tree in version 2 (what release 0.1.0 emitted). Do not read `dirty` as clean here:

```json
"repository": {
  "changed_files": [],
  "dirty": false,
  "status_inspected": false
},
"schema_version": 2
```

## Markdown

The Markdown report has no schema version. Its equivalent line is:

* `- Working tree dirty: yes` or `- Working tree dirty: no` after successful inspection.
* `- Working tree dirty: unknown (not inspected)` otherwise, followed by a `Why not inspected:` line that
  gives the reason. A missing, invalid or inconsistent record is shown as
  `unknown (state missing or inconsistent)`. It is never shown as `no`.

## 0.3.0 candidate: no schema change

The 0.3.0 candidate keeps `schema_version` 3, every key and every exit-code meaning. Values can differ in three
documented cases (see `beta/LIMITATIONS.md`):

* `repository.changed_files[].path` is the exact name Git reports (SIF-B17). A backslash is no longer rewritten as
  `/`, and a name that is not valid UTF-8 contains a lone surrogate escape such as `\udcff` (`json.dumps` writes it
  as `\udcff`). No key is added; a rename's origin path is not serialised. A lone surrogate escape is valid JSON
  syntax and is kept by Python and JavaScript parsers, but RFC 8259 calls the behaviour of software receiving it
  unpredictable and a strict parser (for example one that requires well-formed Unicode, as I-JSON does) may reject the
  report or replace the character. Exetav never substitutes a valid-looking character and does not change the schema
  for this rare case; a consumer that must accept every report should tolerate it.
* A reference or manifest evidence path whose letter case differs from the file system's stored name is `stale`
  instead of `verified_metadata`, and one whose spelling cannot be established is `unknown` (SIF-B18). A reference
  to a directory is not inspected and stays `unknown` ("a directory; not inspected"), whatever its letter case.
* The `suggestion` text of a stale reference may name a staged-rename candidate (SIF-B02). It is text only, and
  `summary`, `readiness` and the exit code are unaffected.

## Support statement

Version 2 is what the published 0.1.0 release emits; version 3 is emitted from 0.2.0. Consumers that match the `schema` string should keep
doing so. Migrate to version 3 by applying the rules above, not by changing the schema check.

## 0.3.1: suggestion text only

Version 0.3.1 keeps `schema_version` 3, every key, every status and every exit-code meaning. The only change to
report content is the `suggestion` text of a `stale` missing-reference finding. It gains one sentence after the
generic advice, `Looked for '<path>' (relative to the project root; ...)`, which names the location the check
looked up. The generic advice stays first, and a rename suggestion or fragment hint follows it unchanged.

No sentence is added when the displayed path is empty or `.`, is absolute, contains a `..` segment, or is longer than 200 characters; when the path is rejected; or for a manifest evidence finding. A consumer that matches the whole `suggestion` string must match its prefix instead, because the
sentence can change with the reference's spelling.

## 0.3.2: same schema, stricter results

Version 0.3.2 keeps `schema_version` 3, every key, every status and every exit-code meaning. Some inputs give different
values: `repository.blocked_reason` and `repository.status_skip_reason` have new causes, `repository.branch` is the exact
name (a tag with the same name no longer changes it to `heads/<name>`), and a `Branch:` line is compared exactly. See
`beta/RELEASE-NOTES-0.3.2.md`.

## 0.4.0: same schema, different reference results

No key, status or exit-code meaning changes. What `subject` holds for a handoff reference depends on the result:

| Result | `subject` |
|---|---|
| a file or directory was looked up (`verified_metadata`, `stale`, directory `unknown`) | the path, without a position or a removed link fragment |
| `rejected`; drive letter, ambiguous name, or malformed or repeated position (`unknown`) | the reference as written (a link without angle brackets or title) |

`message` says when a position or link fragment was not checked, and repeats the fragment (shortened if long).
Do not match a finding to the handoff by comparing `subject` with the written text; use `evidence`.
