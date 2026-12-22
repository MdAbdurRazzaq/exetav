# Exetav quick start (synthetic demonstration)

> **Version note.** This walkthrough uses the published Siftelo 0.2.0 commands and file names. For Exetav 0.3.1, use `beta/START-HERE-EXETAV.md` and the README install steps, which replace `siftelo` with `exetav`. Statements about Siftelo `0.2.0` are historical records of the release published under the old name. This document does not state whether any release page, package-index project or website exists: check the project's GitHub releases page. Hosted-validation results are quoted only where they are recorded in `beta/LIMITATIONS.md` and `README.md`; none is claimed here for the final commit. File names below are those of Siftelo 0.2.0. For Exetav 0.3.0, substitute `exetav` and `0.3.0` in the command, wheel and source-distribution names (see `beta/INSTALLATION.md`).
>

> **Naming (EXE-DEV-011).** The product is now **Exetav**. The published 0.2.0 was released as Siftelo, so the 0.2.0 file and command names (`siftelo-0.2.0-...`, `siftelo`, `python -m siftelo`) are kept where these instructions install or run that release. The Exetav candidate provides only `exetav` and `python -m exetav`: it has no `siftelo` command, module or import, so use `exetav` wherever you run the candidate. Moving between the two distributions is explained in `beta/MIGRATING-FROM-SIFTELO.md`.

This walk-through uses two synthetic repositories that `examples/build_demo.py` creates. It touches no real
project and needs no network access. It takes about a minute.

## 0. Install the supplied wheel first

Install the release wheel as described in `README.md` ("Install") and `beta/INSTALLATION.md`: check its SHA-256 against
`SHA256SUMS.txt`. Install it only if the check passes, into a new virtual environment with `--no-index --no-deps`. The commands below
then use the installed `siftelo.exe`.

The demonstration builder is not in the wheel. It is in the source distribution, `siftelo-0.2.0.tar.gz`. Verify that
archive against `SHA256SUMS.txt` first, as in `beta/INSTALLATION.md` section 2.2, and extract it into a new folder, for
example `C:\siftelo-src`, only after its check has printed OK.
The commands below assume that the current folder is the extracted `siftelo-0.2.0` folder and that `.venv` was
created inside it, in PowerShell:

```powershell
cd C:\siftelo-src\siftelo-0.2.0
python -m venv .venv
.venv\Scripts\python.exe -m pip install --no-index --no-deps C:\siftelo-download\siftelo-0.2.0-py3-none-any.whl
```

If you have no supplied wheel and are working from a source tree instead, follow `beta/INSTALLATION.md`, section 5,
and replace `.venv\Scripts\siftelo.exe` below with `python -m siftelo` after `$env:PYTHONPATH = "src"`.

## 1. Build the correct demonstration

Choose a new folder that does not exist yet. The builder refuses an existing folder and writes nothing outside
the one you choose.

```powershell
python examples\build_demo.py C:\siftelo-demo
```

It prints the paths of two new Git repositories, `interrupted-work` and `axe-core-synthetic`, each with a
`handoff.md` and a `manifest.json`. Its own exit code is 0 when the build finishes.

## 2. Run the preflight on the correct build

```powershell
.venv\Scripts\siftelo.exe --project-root C:\siftelo-demo\interrupted-work --handoff handoff.md --manifest manifest.json
.venv\Scripts\siftelo.exe --project-root C:\siftelo-demo\axe-core-synthetic --handoff handoff.md --manifest manifest.json
```

Each run prints a Markdown report to the screen and exits with code **3** (`review_required`). The handoffs
list pending approvals and unverified claims, which is what the demonstration is meant to show.

Exit 3 is not a pass. It means "a person should review these items". It is not verified readiness.

To keep a copy of a report, redirect stdout:

```powershell
.venv\Scripts\siftelo.exe --project-root C:\siftelo-demo\axe-core-synthetic --handoff handoff.md --manifest manifest.json --format json > report.json
```

## 3. Build the stale variant and see a contradiction

The stale build moves HEAD after recording it and edits one evidence file. Build it into another new folder:

```powershell
python examples\build_demo.py C:\siftelo-demo-stale --stale
.venv\Scripts\siftelo.exe --project-root C:\siftelo-demo-stale\axe-core-synthetic --handoff handoff.md --manifest manifest.json
.venv\Scripts\siftelo.exe --project-root C:\siftelo-demo-stale\interrupted-work --handoff handoff.md --manifest manifest.json
```

Both runs exit with code **1** (`contradiction_found`). Each report marks two things as `stale`: the HEAD
recorded in the handoff and manifest (the repository has moved on), and the SHA-256 of one evidence file (its
content changed). Each stale item names the value it expected and the value it found.

## 4. Read the report

Look for these things:

1. The `Readiness` section: `Verified readiness: no` and `Authorises actions: no`. These values are fixed in this release.
   The `Coverage notice` below it lists what the checks do not cover.
2. The `Findings`: each has a status (see `README.md`, "Statuses").
3. The exit code: the table in `README.md` says what each code means.
4. Exetav writes nothing. The report is printed to the screen only, and the demonstration files are unchanged.

### 4.1 Working tree: yes, no or unknown

The `Repository` section has one line for the working tree:

* `- Working tree dirty: yes` means the status was inspected and uncommitted or untracked changes exist.
* `- Working tree dirty: no` means the status was inspected and the tree is clean.
* `- Working tree dirty: unknown (not inspected)` means the status was not inspected. A `Why not inspected:` line
  gives the reason, for example blocked Git metadata, a repository configuration that is not audited, a root
  mismatch, or a failed status command.

`unknown` never means clean. An empty list of changed files means nothing when the status was not inspected.
In JSON, the same fact is `repository.dirty` being `null`, with `status_inspected` false. The migration notes are
in `beta/JSON-REPORT-V3.md`.

**Windows checkouts that converted line endings.** Git for Windows is commonly installed with `core.autocrlf=true`
in its system configuration. Exetav deliberately ignores system and global Git configuration, so it does not apply
that conversion. In a checkout that was converted from LF to CRLF, plain `git status` can report a clean tree while
Exetav lists the same files as modified (`dirty: yes`). Exetav cannot tell this from a real edit, so it reports
the files rather than hiding them. This is a conservative false positive, never a false "clean". To get the same
answer on every machine, record the policy in the repository: commit a `.gitattributes` (for example
`* text=auto eol=crlf`, or `eol=lf`), or set `core.autocrlf` in the repository's own `.git/config`. Exetav reads
both. The state of Git's cached file information can also change the result for converted files, so run the same
check twice with an unchanged tree before reading anything into a difference.

### 4.2 HEAD, Commit and SHA lines are current revision assertions

A `HEAD:`, `Commit:` or `SHA:` line in the handoff (the three keys mean the same thing here) is a claim that the
revision named is the current one. It is not a history record. Exetav compares **every** such line with the
repository's current HEAD, each on its own: a match gives `verified_metadata`, and a different HEAD gives `stale`.
A value repeated on several lines is reported once. The order of the lines does not change the result.

Only hexadecimal strings of 7 to 40 characters are accepted. Any other value is reported as an `unknown` warning.
An abbreviated SHA and a full SHA agree when one is a prefix of the other, so `HEAD: 3f2a9c1` and
`Commit: 3f2a9c1d...` (the full value) are not in conflict.

**Historical revisions are not read.** Only the exact keys above, at the start of a line outside a code block, are
current-state assertions. Exetav does not infer history from wording. A line such as `Previous HEAD: ...`,
`Base: ...` or "rolled back from `3f2a9c1`" is ordinary text and is not checked. If you want to record an earlier
revision, write it in prose or in a code block, and do not use `HEAD:`, `Commit:` or `SHA:` for it: a list item
`- Commit: <old sha>` is treated as a claim about the current revision and is reported as `stale`.
Exetav has no syntax for "historical revision" and does not add one in this release.

### 4.2a Supported notation for `Branch:`, `HEAD:`, `Commit:` and `SHA:` (decorated metadata)

The four keys are read in plain text and in the common Markdown spellings below. The same rules apply to all four
keys and to every line, so a decorated line is never ignored while a plain one is checked. The key is not
case-sensitive.

| spelling | example |
|---|---|
| plain | `Branch: main` |
| quoted value | `Branch: 'main'` or `Branch: "main"` |
| inline-code value (one backtick each side) | ``Branch: `main` `` |
| bold key, colon inside or outside the bold | `**Branch:** main` or `**Branch**: main` (`__` works like `**`) |
| bold key and inline-code value | ``**HEAD:** `3f2a9c1` `` |
| after a list marker or blockquote markers | `- **Branch:** main`, `1. HEAD: 3f2a9c1`, `> **Commit:** 3f2a9c1` |

Only the first value on the line is read, so `Branch: main (current)` gives `main`. A branch value in inline code
is compared exactly as written, apart from spaces just inside the backticks.

**Unreleased (in this source tree, not in the published 0.3.1).** A plain `Branch:` value ends only at a space or tab, so a no-break space or a backtick
stays part of the name, and only a matching pair of surrounding quotes is removed. A stated name that holds bytes
which are not UTF-8 is `unknown`. Revision values are read as before.

**Nothing that is recognised is dropped.** A key with an empty value (`Branch:`, ``HEAD: ` ` ``), an unterminated
or double-backtick value (``Branch: `main``, ``Branch: ``main`` ``) or a revision that is not 7 to 40 hex digits
gives one `unknown` warning on the handoff (exit code 3 unless something is contradicted). A line that starts with
a key wrapped in emphasis the notation does not read, such as `**Branch: main**`, `*Branch:* main` or `_HEAD:_ abc1234`,
also gives one `unknown` warning that it was not read. Rewrite those lines in one of the spellings above.

**Not read, and not warned about:** a key in the middle of a sentence ("the **Branch:** `x` was deleted"),
`Previous HEAD:`, other keys such as `Branch name:`, and anything inside a fenced or indented code block. This is
not a general Markdown parser. The exact grammar is in the module docstring of `exetav/handoff.py`.

### 4.3 Conflicting values

If the handoff's revision lines cannot all name the same commit, an `unknown` warning on the handoff says so and
lists the values. That is in addition to the per-line check, not instead of it. When Git can be inspected, at most
one of the conflicting values can match HEAD, so the others are `stale` and the result is a contradiction
(exit code 1). When Git cannot be inspected (blocked metadata, not a repository, no commits), no value is compared
and the warning alone gives exit code 3. The manifest's `expected_head` is checked independently of the handoff.

`Branch:` lines follow the same rule (TRC-023C). **Every distinct `Branch:` value is compared with the actual
branch, each on its own.** The comparison is exact and case-sensitive, as Git branch names are, and a value repeated
on several lines is one finding. A repository has only one current branch, so two different `Branch:` values
cannot both be true: the one that does not match is `stale` (exit code 1) and an `unknown` warning on the handoff
names the conflict. The order of the lines does not change the result. Before this change only the first
`Branch:` line was compared, so `Branch: main` followed by `Branch: other` exited 3 while the reverse order exited 1;
both now exit 1. If the branch cannot be read (a detached HEAD) each distinct value is `unknown`, and when Git cannot
be inspected (blocked metadata, not a repository) no branch is compared and the warning alone gives exit code 3.
The manifest's `expected_branch` is checked independently of the handoff.

### 4.4 Escaping in the Markdown report

Markdown output is made safe for one line of text. Line breaks and control characters appear as visible escapes
such as `\n` or `\x1b`. Backticks appear as `\x60`. In ordinary text, square and angle brackets appear as `\x5b`,
`\x5d`, `\x3c` and `\x3e`, so untrusted text cannot start a link or an HTML element.

A backslash is shown as `\x5c` when it would otherwise combine with the next character into one of those escapes.
For example, a Windows path containing `\t` appears with `\x5ct`. This is a display convention, not a change to the
path.

For an exact path or a value you will reuse, do not copy it from the Markdown. Use the JSON report instead
(`--format json`), parse it, and read the decoded string values, for example `repository.root`, `project_root`
and `findings[].message`.

### 4.5 Using it on your own handoff: the first run, and what to do next

The first check of a handoff you have just written often exits **3** for reasons that are not about your content (exit 1 for a contradiction and exit 2 for an input error take precedence over it):

1. **The handoff is itself an untracked file.** The `working-tree` finding lists `??:handoff.md`, and (since SIF-DEV-010) says so. Do
   not commit the handoff to clear it: a commit moves HEAD, so a `HEAD:` line written before the commit becomes `stale`. Instead
   list the names in `.git/info/exclude`, Git's local, never-committed ignore file (you edit it; Exetav never writes it). In
   PowerShell, in the repository root: `Add-Content .git\info\exclude "handoff.md"` and the same for `manifest.json`. A file Git
   already tracks is not affected by this.
2. **No `Branch:` or `HEAD:` line.** Each missing line is an `unknown` finding with an example line to add.
3. **A directory in Evidence.** `src/` or `tests` is `unknown` ("a directory; not inspected"); name a file instead.

Then read the exit code (`README.md`): **0** nothing contradicted (not readiness), **1** fix the `stale` or `rejected` item named in
the report and run again, **2** fix the input (the message names it), **3** a person reviews the `unknown` and `agent_reported` items.

Things that look like contradictions but are about how a reference is written:

- `src/parser.py:42` in Evidence is `rejected` ("colon in path"; exit 1). Write `src/parser.py`.
- `src/parser.py#L10` in backticks is `stale`. A link `[x](src/parser.py#L10)` is fine (the fragment is removed); a backticked path is not.
- A reference that differs from the file only in letter case is `stale` (`Utils.py` against `utils.py`).

Text encoding: save the handoff and the manifest as UTF-8. Exactly one optional leading byte-order mark is accepted; two or more exit 2. UTF-16 (for example from `Out-File -Encoding Unicode`, or the
default of `>` in a Windows PowerShell 5.1 configured that way) exits 2 with "is not UTF-8 text"; re-save the file as UTF-8. Bytes that are not valid UTF-8 give an `unknown` finding naming the first line; that is review required (exit 3) unless a contradiction (exit 1) or an input error (exit 2) takes precedence.

## 5. Clean up

Delete the demonstration folders when you have finished:

```powershell
Remove-Item -Recurse -Force C:\siftelo-demo, C:\siftelo-demo-stale
```

Check the path before you run it. The command deletes everything inside the folders you name.

## Expected results at a glance

| run | exit code |
|---|---|
| correct build, `interrupted-work` | 3 |
| correct build, `axe-core-synthetic` | 3 |
| stale build, `axe-core-synthetic` | 1 |
| stale build, `interrupted-work` | 1 |

The builder itself exits 0 for both variants.
