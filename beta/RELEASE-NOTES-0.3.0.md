# Exetav 0.3.0: release notes

**Ground your next move.** Exetav is the new name of the tool published as Siftelo (0.1.0 and 0.2.0). 0.3.0 is the first version under the
name Exetav. These notes describe the version; they do not state where it is published. Release files, when a `v0.3.0` release exists, are
its assets on the project's GitHub releases page (`README.md`, "Install"). Hosted validation at one final commit is not claimed here.

## Summary

- **The rename changes names, not behaviour.** The command, Python package and distribution are `exetav`. Verification rules, exit codes
  (0, 1, 2, 3), readiness and authorisation guarantees, the JSON report (`"schema": "siftelo/preflight-report"`, `schema_version` 3, every key) and the
  handoff and manifest formats are unchanged by the rename. The input-handling and verification corrections below can change findings and exit outcomes for older handoffs.
- **Intentional corrections since Siftelo 0.2.0** make some inputs behave differently (listed below). They are not part of the rename.
- No new dependency, no network access and no new Git command beyond one read-only status option (`-z`).

## The rename: what to change

Exetav is a separate distribution. It installs no `siftelo` command, no `python -m siftelo` and no importable `siftelo` package, and it does not
replace Siftelo 0.2.0 in place. Change scripts, CI jobs and code that call `siftelo`, `python -m siftelo` or `import siftelo` to `exetav`,
`python -m exetav` and `import exetav`. Anything that matches the old Markdown title (`# Siftelo Handoff Preflight`, now
`# Exetav Handoff Preflight`) or the `siftelo 0.x` version text must be updated too. Both distributions can be installed side by side.
Steps: `beta/MIGRATING-FROM-SIFTELO.md`.

## Corrections and additions since Siftelo 0.2.0

- **Text encodings are handled, not guessed.** Exactly one leading UTF-8 byte-order mark (written by Windows PowerShell 5.1 `-Encoding UTF8`,
  and by Notepad) is accepted in the handoff and the manifest. Before, it hid the first line of a handoff, so a `Blocked:`, `Pending approval:`
  or `Branch:` on line 1 was silently unread and exit 0 was possible with a manifest. Two or more leading marks are an input error (exit 2).
  UTF-16 and UTF-32 text, and any handoff containing a NUL byte (NUL is representable in UTF-8, but the handoff input policy rejects it), are refused with exit 2 and a message
  that says to save as UTF-8. Other undecodable bytes in a handoff are still replaced, but an `unknown` finding now names the first line
  (exit 3 unless something of higher priority applies; never a silent clean result).
- **Changed file names are read exactly.** Working-tree status uses Git's NUL-delimited output, so names with spaces, non-ASCII characters,
  backslashes or a literal ` -> ` are reported as they are. A malformed status record makes the working tree "not inspected", never clean.
- **Reference spelling is checked against the file system.** A reference whose letter case differs from the stored name is now `stale`
  (it used to verify on Windows and macOS). Exactness is proved only by a directory entry, never by a probe.
- **Advisory rename suggestions.** For a `stale` reference whose file is gone and Git reports a **staged** rename, the suggestion text names
  the new location. The finding stays `stale`; this is a heuristic and proves nothing.
- **Clearer next-step text.** The advice for a missing `Branch:` or `HEAD:` shows a concrete example line; the working-tree finding says
  how to keep the handoff itself out of the check (`.git/info/exclude`); a rejected `file:42` reference says what to write instead.
  Only suggestion text changed.
- **Deployment-observation guidance and example** (`beta/STRUCTURED-HANDOFF.md`, `beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md`, a synthetic builder). A present
  or hash-matching evidence file shows only that the file is unchanged, not that what it says is true. Exetav does not verify deployment health, readiness, test
  success or security.

### Behaviour that differs from Siftelo 0.2.0 (please read)

1. A wrong-case file reference is `stale` (exit 1) instead of verified. A wrong-case directory reference is unchanged (`unknown`, not inspected).
2. A directory that cannot be listed or exceeds 50,000 entries makes references into it `unknown` (exit 3) where 0.2.0 verified them by existence.
3. Changed-file names in `repository.changed_files[*].path` differ for non-ASCII and backslash names; suggestion text on `stale` findings may differ.
4. A manifest or handoff that starts with exactly one UTF-8 mark is accepted (0.2.0 rejected the manifest and dropped the handoff's first line); two or
   more marks exit 2. A UTF-16 or UTF-32 handoff exits 2 (0.2.0 exited 3, or 0 with a manifest, because it was not read), and one with other invalid UTF-8
   gains an `unknown` finding, so a result that was exit 0 only because those bytes hid text is now exit 3.
5. A run may list directories up to twice as often as before.

## Install and upgrade

Download `exetav-0.3.0-py3-none-any.whl` and `SHA256SUMS.txt` from the release assets, verify the wheel's checksum **before** installing, then
`pip install --no-index --no-deps <wheel>` into a new virtual environment (commands for Windows and Linux: `README.md`). This is a migration to a
new distribution name, not an in-place upgrade. No package-index install is described here.

## Known limitations

- Rename suggestions cover staged renames only. Unusual file systems (Unicode normalisation, Windows 8.3 names) yield `unknown`, not `stale`.
- An Evidence reference written `src/a.py:42` is `rejected` (exit 1) and a `name.ext:42` or drive-letter target is ignored without a finding (L-35, L-36): a decision, not a correction.
- The macOS case-handling findings from earlier validation (L-31, L-32) have no established cause.
- Exetav is not a sandbox; a result is not a security decision or approval. All remaining items: `beta/LIMITATIONS.md` (the new or updated items are L-28 to L-38).
- The name Exetav is not cleared for trademark use (L-38).

## Validation (attributed; what ran, and what did not)

- **Local, Windows 11, Python 3.13.3, Git 2.52.0 (agent-reported):** the full suite at the renamed tree ran 799 tests, 782 passed, 17 skipped, 0 failures. A
  differential of the accepted baseline (module `siftelo`) against this tree (module `exetav`) over 65 comparisons found 29 byte-identical, 36
  differing only in declared product-name text, 0 unexpected, no exit-code change; the 34-case differential against the v0.2.0 source is 23 identical, 11 expected, 0 unexpected.
- **Independent review (Linux, Python 3.13.5, Git 2.47.3):** the EXE-DEV-012A source tree `24450116` ran 799 tests, 770 passed,
  29 skipped, 0 failures. Subsequent editorial-only corrections do not change the runtime, tests, dependencies or workflows.
  The earlier EXE-DEV-011A review at `abf9f060` also ran 799 tests (770 passed, 29 skipped) and 57/57 CI-tool tests;
  package ownership was reviewed from source and recorded coexistence evidence, not by independently reinstalling the exact wheels.
- **Hosted (GitHub-hosted runners):** earlier runs of the pre-rename source covered all 11 configurations in two runs at two commits (run 47554566645,
  `94dd5dd`, was a failure kept in the engineering record; 47639155514 at `cb8878e`; 47647212496 at `bc2ef39`; accepted results, recorded in `beta/CI-PLAN.md` and
  `beta/LIMITATIONS.md`). **No single full-matrix hosted run at one final 0.3.0 commit is claimed here.**
- **Not run:** macOS and Linux runs of the renamed tree by this project's own tooling, other Python or Git versions, and any package-index install.

## Thanks

Two of these changes started with feedback from external developers who tried the public release and commented publicly: the deployment-evidence
guidance and example, and the staged-rename suggestion. Thank you. The maintainers made the design choices and any mistakes are theirs.
