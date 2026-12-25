# Exetav 0.4.0: release notes

0.4.0 checks `file:line` references and reads large or unusual input faster. It is a beta, not a production
certification. Release files, when a `v0.4.0` release exists, are its assets on the project's GitHub releases page
(`README.md`, "Install"). This document does not describe a package-index install.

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

## Known limits

* A manifest near its 512 KiB limit that names thousands of missing paths still takes tens of seconds, and hashing
  time grows with the size of the files a manifest names (`LIMITATIONS.md`, L-44 and L-46). For input you did not
  write, use a timeout.
* Run Exetav when nothing else is writing to the repository (L-46).

## Upgrading from 0.3.2

1. Download `exetav-0.4.0-py3-none-any.whl` and `SHA256SUMS.txt` from the `v0.4.0` release into one new folder.
2. Verify the wheel as `README.md` ("Install") shows. Do not install it if the check does not print `WHEEL OK`
   (Windows) or `OK` (Linux).
3. In the environment that holds 0.3.2, run
   `python -m pip install --no-index --no-deps --upgrade ./exetav-0.4.0-py3-none-any.whl`, or install into a new one.
4. `exetav --version` must print `exetav 0.4.0`.
5. Run your existing handoffs once and compare with 0.3.2 before relying on exit codes in automation. A new `unknown`
   (exit 3) usually means a reference that was ignored before is now read, or has a malformed position.

No configuration, manifest or report format changes. To go back, verify the 0.3.2 wheel against the 0.3.2
`SHA256SUMS.txt` and run `python -m pip install --no-index --no-deps --force-reinstall ./exetav-0.3.2-py3-none-any.whl`.
