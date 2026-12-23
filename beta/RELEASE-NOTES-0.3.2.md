# Exetav 0.3.2: release notes

0.3.2 is a security and correctness release. It tightens what Exetav will read and what it will call a match. Release
files, when a `v0.3.2` release exists, are its assets on the project's GitHub releases page (`README.md`, "Install").
This document does not describe a package-index install.

## Users of earlier versions

**Affected:** 0.2.0 (Siftelo), 0.3.0 and 0.3.1. The behaviours below were reproduced on Windows with the released wheels
of those three versions. 0.1.0 was not tested; treat it as affected. Earlier releases receive no backported fixes.

**Who is at risk:** you, if you run Exetav on a repository or a handoff that someone else prepared, for example a
downloaded project or an AI agent's output. No way to run code through these behaviours was found.

| Behaviour in 0.3.1 and earlier | Effect | Platforms |
|---|---|---|
| A symbolic link or junction inside `.git`, a `.git` that is a link, or a path ending in unusual white space, leads outside the project | Revision, branch and file state come from a repository outside the project, without `--allow-external-git-metadata` | Junctions: Windows. Links: all (reproduced on Windows only) |
| A junction in the working tree leads outside the project | **File names from outside the project appear in the report** | Windows |
| White space or punctuation in a branch name or `Branch:` line is dropped | A handoff naming a different branch is reported as verified | All |
| A very large handoff or `.git` file is read into memory whole | Memory exhaustion | All |

**What to do**

1. Upgrade to 0.3.2.
2. Until then, do not run an earlier version on a repository or handoff you did not create. If you must, clone the
   repository from its remote address into a new folder first and use a handoff whose size you have checked. Such a clone
   recreates neither the links inside `.git` nor junctions. Do not clone from the suspect folder itself.
3. If you shared a report that an earlier version produced from someone else's repository, check its changed-file names
   and branch name for information about your own machine.
4. Treat a past `verified_metadata` result for a branch from an untrusted handoff as unconfirmed; run it again.

## Compatibility

Commands, options, exit codes, JSON keys and `schema_version` 3 are unchanged. Some results change:

| Situation | 0.3.2 | What to do |
|---|---|---|
| A link inside `.git` (not `hooks` or `lfs`) leads outside the project, as in some shared-object-store layouts | Git inspection blocked, exit 3 | Pass `--allow-external-git-metadata` if you made the layout and trust it |
| Windows: a junction anywhere in the working tree leads outside the project, including in an ignored folder such as `node_modules` | No working-tree status, exit 3 unless something is contradicted | Remove the junction or check a clean clone. The flag does not change this |
| Windows: more than 500,000 working-tree entries, or a directory that cannot be listed | No working-tree status | Check a clean clone |
| More than 200,000 entries in Git metadata, or an entry that cannot be examined | Git inspection blocked | As above |
| `Branch:` value with an unmatched quote, a trailing backtick or a no-break space | `stale` | Write the exact branch name, optionally in matching quotes or one pair of backticks |
| A tag has the same name as the branch | The branch is reported as `main`, not `heads/main` | None |
| `.git` pointer file over 64 KiB or not in Git's form | Git inspection blocked | None expected for repositories Git created |

## What changed

- The `.git` pointer file is read with a size limit and judged as Git reads it; a `.git` that resolves outside the
  project is not opened without approval.
- Paths reported by Git are judged without trimming.
- The handoff and the manifest are read only up to their limits.
- Links inside the Git metadata must stay inside the project, and are checked before Git runs.
- On Windows, `status` is not run when a junction in the working tree leads outside the project.
- A branch is verified only under its exact name.

No new dependency, no network access. One Git command changed form: `symbolic-ref` no longer passes `--short`.

## Limits that remain

Exetav is **not a sandbox**. The new checks run before Git, so a change made in between is not seen. Hard links and Linux
bind mounts are not detected. A `.git` file in a subfolder can make Git examine a directory outside the project (no
outside file name was listed in a probe). See `beta/LIMITATIONS.md`, L-11 and L-40 to L-42, and
`beta/SECURITY-GUIDANCE.md`.

## Validation status

See `beta/LIMITATIONS.md`, section 1. Results apply only to the commit each names.

## Files

Release files, when published, are `exetav-0.3.2-py3-none-any.whl`, `exetav-0.3.2.tar.gz` and `SHA256SUMS.txt`.
Checksums of files built elsewhere are not the release checksums (`beta/LIMITATIONS.md`, L-29).
