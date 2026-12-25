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
| `[r](src/a.py#intro)` | verified, fragment not mentioned | verified, fragment reported as not checked |
| `[r](src/a.py#L0)`, `#L5-L2` in a link | verified or `stale`, fragment dropped | `unknown`, exit 3 |
| `src/a.py#L0` in backticks, `src/a.py:2#L3` | `stale` or `rejected` (or verified, in a link), exit 0 or 1 | `unknown`, exit 3 |
| `src/a.py:stream#L2` | `rejected`, exit 1 | `rejected`, exit 1 |
| a path of more than 4096 characters or 128 parts | checked (could take very long) | not looked up: `unknown`, exit 3, or `rejected` when its text alone shows it |

A `rejected` result for traversal, an absolute path or a device name with a position now gives that reason instead of
"colon in path". Commands, options, exit-code meanings and `schema_version` 3 are unchanged. Manifest evidence gets the
same verdicts as before, except for the length limit above; a file named by many entries is now read once per run.

Parsing of large handoff files is faster and no longer slows down sharply on unusually long lines.

**Check before upgrading:** a handoff with a titled or angle-bracket link to a missing file was silent or misreported and
can now be `stale` (exit 1). See `STRUCTURED-HANDOFF.md`, section 12, and `LIMITATIONS.md`.

## Upgrading from 0.3.2

1. Install only from the release's own files and verify the wheel against its `SHA256SUMS.txt` first (`INSTALLATION.md`).
   Nothing is published for 0.4.0 yet.
2. Run your existing handoffs once and compare the results with 0.3.2 before relying on exit codes in automation.
3. A new `unknown` (exit 3) usually means a reference is now read that was ignored before, or has a malformed position.
4. No configuration, manifest or report format has to change. To go back, reinstall 0.3.2.
