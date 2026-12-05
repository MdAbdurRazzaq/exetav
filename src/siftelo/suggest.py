"""Advisory rename suggestions for stale references (SIF-B02).

A reference that no longer resolves is `stale`. When Git itself reports that the file was renamed (a staged
rename in `git status`), the stale finding's existing `suggestion` text can name the new location. That is all
this module does. It is text on a finding that is already stale:

* it never changes a finding's status, category, subject, message or evidence, any count, the readiness
  outcome, the exit code, the schema or a JSON key;
* it never makes stale evidence verified: the candidate is not added to the checks, is never reported as
  existing, and is never hashed;
* it never rewrites the handoff or the manifest;
* it never states that a Git rename report is proof that the file is the same file or that its content is
  still valid. Git's rename pairing is a similarity heuristic.

Source of information. Only the rename records already returned by the corrected `status --porcelain=v1 -z`
parser (SIF-B17): `ChangedFile.origin` is the old path, `ChangedFile.path` the new one. No Git command is
added. Committed renames (`git diff` since an asserted revision) are deliberately NOT implemented in this
version; see the SIF-DEV-002 report for the security reasons. A plain move that Git has not paired
(` D` plus `??`), a rewrite, an unstaged change, an unreadable status or an untrusted repository state all
produce no suggestion. No basename guessing, no similarity search, no hash search, no tree scan.

A candidate is named only if all of these hold, each checked here:

* it is a safe path inside the project root (`paths.resolve_within`) in canonical `/` form;
* it is a regular file, not a symlink, not a directory, and not the handoff or the manifest;
* its spelling is exact on disk (`casecheck`, SIF-B18), so a wrongly cased candidate is never offered;
* its name is at most `MAX_CANDIDATE_LENGTH` characters.

Bounds: at most `MAX_CANDIDATES` (3) candidates are named, and at most `MAX_CANDIDATE_CHECKS` candidate
validations are made in one run. When anything is unavailable, ambiguous, or over a bound, the original
suggestion is returned unchanged. The renderers escape the untrusted candidate name (`report.safe_text`).

Isolation (SIF-DEV-002A R02). A suggestion validates its candidate with its OWN `CaseVerifier`, with its own
work bounds and its own listing cache. It never shares the verifier that performs the primary evidence checks:
listing a candidate's directories would otherwise spend the primary scan budget, and a later primary check could
degrade from `verified_metadata` to `unknown` merely because a suggestion was requested. The worst case is that
a run does up to twice the bounded listing work; a suggestion that exhausts its own bounds simply returns the
original text.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Iterable

from . import casecheck
from .paths import PathSafetyError, resolve_within

MAX_CANDIDATES = 3
MAX_CANDIDATE_CHECKS = 300
MAX_CANDIDATE_LENGTH = 120

_ADVICE = ("This reference is still reported as stale. Correct the handoff yourself, then run siftelo again. "
           "A Git rename report is a heuristic; it is not proof that the file is the same file or that its "
           "content is still valid.")


def rename_index(files: Iterable) -> dict[str, list[str]]:
    """Map each old path to the new path(s) Git reports for it, from `ChangedFile` records.

    Only STAGED rename records (`R` in the index column, the first status character) that carry an origin are
    used. A work-tree-side ` R` (an intent-to-add pairing) is not a staged rename, and copies are not renames:
    the original still exists.
    """
    index: dict[str, list[str]] = {}
    for changed in files:
        origin = getattr(changed, "origin", None)
        if origin is None or changed.status[:1] != "R":
            continue
        index.setdefault(origin, []).append(changed.path)
    for destinations in index.values():
        destinations.sort()
    return index


class RenameSuggester:
    """Extends the suggestion of a stale, missing path when Git reports a staged rename from it."""

    def __init__(self, root: Path, index: dict[str, list[str]], verifier: casecheck.CaseVerifier | None = None,
                 *, excluded: set[Path] | None = None) -> None:
        """`verifier` must not be the verifier used for primary checks. By default the suggester builds its own."""
        self.root = Path(os.path.realpath(root))
        self.index = index
        self.verifier = verifier if verifier is not None else casecheck.CaseVerifier(self.root)
        self.excluded = excluded or set()
        self.checks_left = MAX_CANDIDATE_CHECKS

    def extend(self, base: str | None, relative: str) -> str | None:
        """`base` followed by an advisory candidate sentence, or `base` unchanged when there is nothing to add."""
        destinations = self.index.get("/".join(Path(relative).parts))
        if not destinations:
            return base
        valid: list[str] = []
        for destination in destinations:
            if self.checks_left <= 0:
                break
            self.checks_left -= 1
            if self._acceptable(destination):
                valid.append(destination)
                if len(valid) >= MAX_CANDIDATES:
                    break
        if not valid:
            return base
        if len(valid) > 1:
            text = ("Several possible new locations were reported (suggestion only, none selected, not "
                    "verified; paths relative to the project root): " + ", ".join(valid) + ". Git reports "
                    "staged renames from this path. ")
        else:
            text = (f"Possible new location (suggestion only, not verified; path relative to the project "
                    f"root): {valid[0]}. Git reports a staged rename from this path. ")
        return f"{base} {text}{_ADVICE}" if base else f"{text}{_ADVICE}"

    def _acceptable(self, destination: str) -> bool:
        if not destination or len(destination) > MAX_CANDIDATE_LENGTH:
            return False
        parts = Path(destination).parts
        if "/".join(parts) != destination:  # only canonical, `/`-separated, root-relative names
            return False
        try:
            resolved = resolve_within(self.root, destination)
            if resolved in self.excluded:
                return False
            mode = os.lstat(self.root.joinpath(*parts)).st_mode  # lstat: a symlink is not a regular file
        except (PathSafetyError, OSError, ValueError):
            return False
        if not stat.S_ISREG(mode):
            return False
        if self.verifier.verify(parts).outcome != casecheck.EXACT:
            return False
        return True
