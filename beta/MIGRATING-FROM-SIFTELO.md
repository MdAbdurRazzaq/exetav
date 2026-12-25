# Migrating from Siftelo to Exetav

> **Ground your next move.** Exetav is the new public name of the tool that was published as Siftelo (0.1.0 and 0.2.0). This
> page is written for Exetav 0.4.0 (0.3.0 behaviour is described where it differs). **It does not state that a release page, a package-index project, a renamed repository or a
> website exists:** the repository keeps its current address until a rename is separately authorised, and release files are the
> assets on the project's GitHub releases page. Commands for Exetav are marked "Exetav"; commands for the published Siftelo release are marked "Siftelo 0.2.0".

## 1. What changed and what did not

| | Siftelo 0.1.0 / 0.2.0 (published) | Exetav 0.4.0 |
|---|---|---|
| Product name | Siftelo | Exetav |
| Python distribution (what `pip` installs) | `siftelo` | `exetav` (a **different** distribution) |
| Console command | `siftelo` | `exetav`. There is no `siftelo` command. |
| Module invocation | `python -m siftelo` | `python -m exetav`. There is no `python -m siftelo`. |
| Import package | `import siftelo` | `import exetav`. There is no `siftelo` package. |
| `--version` text | `siftelo 0.2.0` | `exetav 0.4.0` |
| Markdown report title | `# Siftelo Handoff Preflight` | `# Exetav Handoff Preflight` |
| JSON `schema`, `schema_version` | `siftelo/preflight-report`, 3 | **unchanged** |
| Handoff and manifest formats | | **unchanged**; input handling is stricter in some cases (see 0.3.0 release notes) |
| Verification rules, exit codes (0, 1, 2, 3), readiness and authorisation guarantees | | **unchanged by the rename**; intentional corrections since 0.2.0 can change findings and exit outcomes |

The old invocation paths are removed **on purpose**. Exetav does not install a `siftelo` alias, a `siftelo` module or a
`siftelo` package, so no old command, module path or import keeps working after you switch.

## 2. What you must change

- Replace `siftelo ...` with `exetav ...` in scripts, CI jobs, hooks and documentation.
- Replace `python -m siftelo` with `python -m exetav`.
- Replace `import siftelo` / `from siftelo ...` with `exetav`. The internal API was never a documented public API.
- Update anything that matches the old Markdown title `# Siftelo Handoff Preflight` or the version text `siftelo 0.x`.
- Nothing that reads the JSON report needs to change: the `schema` string is still `siftelo/preflight-report`, version 3.
- Pin `exetav`, not `siftelo`, in requirement files once an Exetav release exists.

## 3. Moving an existing installation

Installing the `exetav` distribution does **not** upgrade, replace or remove an installed `siftelo` distribution, and installing
`siftelo` does not touch `exetav`. They are two independent distributions with different files and commands, so they can be
installed side by side and removed independently.

1. Install the Exetav wheel (verify its checksum first, as in `beta/INSTALLATION.md`), ideally into a new virtual environment.
2. Check `exetav --version` (expected `exetav 0.4.0`) and `python -m exetav --version`.
3. Run `exetav` on a handoff you already checked with `siftelo`. The exit code, statuses and JSON should match, apart from the
   changes listed in `beta/RELEASE-NOTES-0.3.0.md`, `beta/RELEASE-NOTES-0.3.1.md`, `beta/RELEASE-NOTES-0.3.2.md` and `beta/RELEASE-NOTES-0.4.0.md`, including changed finding and suggestion text. Review any differences before relying on the result.
4. When satisfied, remove Siftelo: `python -m pip uninstall siftelo` in the environment that holds it.

## 4. Limits

- The old `siftelo` distribution and its published 0.1.0 and 0.2.0 releases are unchanged and keep their old names.
- The 0.3.0 package metadata records the repository address `MdAbdurRazzaq/siftelo`; from 0.3.1 it records `MdAbdurRazzaq/exetav`. Follow the project's GitHub links;
  this document does not establish the availability of a separate website.
- Exetav, like Siftelo, reports whether a handoff still matches Git evidence. It does not verify readiness, certify security
  or authorise anything.
