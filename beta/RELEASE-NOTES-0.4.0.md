# Exetav 0.4.0: release notes (draft, not published)

0.4.0 is a local candidate. It has not been independently reviewed, hosted-validated or released.

## What changes

| In a handoff | 0.3.2 | 0.4.0 |
|---|---|---|
| `src/a.py:42`, `:10-20`, `:3:7` | `rejected`, exit 1 | the file is checked; the position is reported as not checked |
| `src/a.py#L10` in backticks | `stale`, exit 1 | the same |
| `src/a.py#L10` in a link | verified, position not mentioned | verified, position reported as not checked |
| `a.py:42`, `Makefile:3` (file exists) | no finding | the file is checked |
| `missing.py:2`, `example.com:80` | no finding | `unknown`, exit 3 |
| `10.0.0.1:80` | `rejected`, exit 1 | `unknown`, exit 3 |
| `C:/x`, `c:5` | no finding | `unknown`, exit 3 |
| `CON.txt:3` with no slash | no finding | `rejected`, exit 1 |
| `[r](<src/a.py>)` | `stale`, exit 1 | the file is checked |
| `[r](src/a.py "title")`, `[r](src/a.py )` | not read | the file is checked |

A `rejected` result for traversal, an absolute path or a device name with a position now gives that reason instead of
"colon in path". Manifest evidence, commands, options, exit-code meanings and `schema_version` 3 are unchanged.

**Check before upgrading:** a handoff with a titled or angle-bracket link to a missing file was silent or misreported and
can now be `stale` (exit 1). See `STRUCTURED-HANDOFF.md`, section 12, and `LIMITATIONS.md`.
