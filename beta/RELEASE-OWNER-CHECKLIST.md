# Exetav: owner checklist before publication (written for 0.2.0, published as Siftelo)

> **Post-publication update.** Siftelo 0.2.0 was published as the GitHub prerelease `v0.2.0` on 2026-12-01, after the
> owner decisions recorded in the GitHub release description: the name was retained after preliminary screening (not a
> formal trademark clearance); private vulnerability reporting was configured and verified (test-report delivery not
> recorded); the pinned Actions were approved for the completed hosted validation; hosted run 46499949582 passed all six
> jobs; the local packages were chosen as the release artifacts; and final publication was approved. The table below is
> the pre-publication record and is kept unchanged.

Status: **all items below are pending.** None of them has been verified or approved by this work. The candidate
is not published. Nothing here has been pushed, tagged, released, uploaded to PyPI, or announced. Each item moves to
done only when the owner has verified it or approved it in writing.

| # | Item | Status | What is known now | What the owner must do |
|---|---|---|---|---|
| 1 | Trademark and name clearance (`LIMITATIONS.md` L-02, historical record for the name Siftelo; current Exetav status in L-38) | **Pending** | Preliminary GitHub, PyPI and npm checks found no obvious conflict. A basic EUIPO word search was not a clearance. | Obtain a clearance review of the name (this row was written for `siftelo`; for `exetav`, preliminary screening is documented separately and no definitive legal clearance exists) for the intended jurisdictions, and record the result. |
| 2 | Private vulnerability reporting (L-14, `SECURITY.md`) | **Pending** | The GitHub reporting endpoint was not verified; an earlier check returned 404. | Enable private vulnerability reporting on the repository, submit a test report, and confirm it arrives privately. |
| 3 | Review of pinned GitHub Actions (L-21, `.github/workflows/ci-manual-validation.yml`) | **Pending** | Actions are pinned to full commit SHAs (checkout v7.0.1, setup-python v7.1.0). Their bundled code was inspected statically, not built or run. | Review the pinned action code at those commits, and approve or change the pins. |
| 4 | Authorised hosted CI validation | **Pending** | The manual workflow has not been run for the 0.2.0 candidate. The 0.1.0 hosted runs are historical. | Authorise a manual run of the workflow for this candidate. Record the run ID and the six job results. |
| 5 | Final release approval | **Pending** | The candidate is validated locally and by independent reviewers, as recorded in the evidence bundle. Publication, tagging, PyPI upload and any public announcement are not approved. | Decide whether to publish. Do not publish until items 1 to 4 are resolved or accepted in writing. |

## Notes for the owner

- Do not name or describe any private trial project in public release material without your approval. The public
  release notes do not do so.
- The published 0.1.0 files are preserved. Do not mix 0.1.0 and 0.2.0 files or their checksums.
- Version naming (L-22) is an open owner decision: the candidate uses the plain number `0.2.0`, with no pre-release
  suffix.

## Exetav 0.3.0 release candidate: decisions still open (opened as SIF-DEV-003, updated in EXE-DEV-012)

> **Historical.** This section records the 0.3.0 candidate, including its 11-configuration requirement. It is not the
> current requirement: 0.3.1 required 12 configurations (`beta/CI-PLAN.md`).

Nothing below has been done. Each item needs an explicit owner approval.

1. Review `beta/RELEASE-NOTES-0.3.0.md` (draft) and the intentional behaviour changes in it.
2. Approve a final hosted validation run (updated in SIF-DEV-010): commit or push a branch containing the final candidate, then dispatch
   `ci-manual-validation` with `include_macos` and `include_git_floor` both true (11 jobs). Earlier hosted runs (accepted results: run
   47554566645 at `94dd5dd`, 3 of 11, historical failure; run 47639155514 at `cb8878e`, 7 of 11; run 47647212496 at `bc2ef39`, the four
   active macOS jobs) show all 11 configurations passing, but in two runs at two commits, and not for the SIF-DEV-010 changes. A single
   full-matrix run at the final commit is still required after the final identity is approved.
3. Decide the line-ending policy (`.gitattributes`, `beta/BUILD-PROCEDURE.md` section 6).
4. Decide whether to publish 0.3.0 only as a GitHub release, or also to a package index. A package-index release needs: a name and
   trademark decision (preliminary Exetav screening is documented separately and no definitive legal clearance exists; see `LIMITATIONS.md` L-38), accounts with two-factor authentication, review of three new actions, two GitHub environments, pending
   publishers, and a TestPyPI rehearsal with a pre-release version before any production upload (plan in the SIF-DEV-003 evidence).
5. Approve the Handoff Lab fourth scenario and any website text separately.
