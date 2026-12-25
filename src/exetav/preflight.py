"""Preflight orchestration: compare a Markdown handoff with the real repository.

Statuses (most important first when sorting):
  stale              a reference or recorded fact contradicts the repository now
  rejected           a reference points outside the approved root (not followed)
  unknown            the tool cannot establish the fact (detached HEAD, dirty tree,
                     pending approval, config that blocks inspection, ...)
  agent_reported     an author's claim, an author-reported blocker (``Blocked:``/``Blocker:``)
                     or a manifest-recorded approval; NOT verified
  verified_metadata  a fact checked against repository metadata or a file's
                     existence/hash. Test outcomes are never verified_metadata.

Readiness outcomes (see `_readiness`):
  error                    the handoff or manifest could not be processed (exit 2)
  contradiction_found      a stale or rejected finding exists (exit 1)
  review_required          nothing contradicted, but unknown items, approvals or
                           unverified claims need a human (exit 3)
  no_contradiction_detected the checks found no contradiction (exit 0). This is
                           NOT verified readiness and authorises nothing.

The tool never executes project tests, never writes to the repository or
anywhere else, and never reads files outside the approved root.
"""

from __future__ import annotations

import hashlib
import os
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import casecheck, gitinspect, suggest, textio
from .handoff import HandoffDocument, Reference, is_url, parse_handoff, split_position
from .manifest import Manifest, ManifestError, load_manifest
from .paths import PathSafetyError, _check_windows_components, resolve_within

MAX_HASH_BYTES = 50 * 1024 * 1024
MAX_HANDOFF_BYTES = 1024 * 1024
MAX_FINDINGS = 500
MAX_TEXT = 300

STATUS_ORDER = {"stale": 0, "rejected": 1, "unknown": 2, "agent_reported": 3, "verified_metadata": 4}

EXIT_CODES = {"no_contradiction_detected": 0, "contradiction_found": 1, "error": 2, "review_required": 3}


@dataclass
class Finding:
    status: str
    category: str  # repository | evidence | reference | approval | claim | manifest | handoff
    subject: str
    message: str
    evidence: str  # file:line or manifest path, used as an evidence reference
    suggestion: str | None = None

    def sort_key(self) -> tuple:
        return (STATUS_ORDER[self.status], self.category, self.subject, self.message, self.evidence)

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "category": self.category,
            "subject": self.subject,
            "message": self.message,
            "evidence": self.evidence,
            "suggestion": self.suggestion,
        }


@dataclass
class PreflightReport:
    project_root: str
    handoff: str
    manifest: str | None
    repository: dict = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    truncated: bool = False

    def counts(self) -> dict[str, int]:
        out = {k: 0 for k in STATUS_ORDER}
        for f in self.findings:
            out[f.status] += 1
        return out

    def readiness(self) -> dict:
        return _readiness(self)

    def exit_code(self) -> int:
        return EXIT_CODES[self.readiness()["outcome"]]


def _readiness(report: PreflightReport) -> dict:
    counts = report.counts()
    reasons: list[str] = []
    if report.errors:
        outcome = "error"
        reasons.append(f"{len(report.errors)} input error(s); nothing was checked")
    elif counts["stale"] or counts["rejected"]:
        outcome = "contradiction_found"
        if counts["stale"]:
            reasons.append(f"{counts['stale']} stale finding(s)")
        if counts["rejected"]:
            reasons.append(f"{counts['rejected']} rejected reference(s)")
    else:
        approval_unknown = [f for f in report.findings if f.category == "approval" and f.status == "unknown"]
        other_unknown = [f for f in report.findings if f.status == "unknown" and f.category != "approval"]
        blockers = [f for f in report.findings if f.category == "blocker"]
        checked = [f for f in report.findings if f.category == "task_done"]
        unverified = counts["agent_reported"] - len(blockers) - len(checked)
        if counts["unknown"] or counts["agent_reported"]:
            outcome = "review_required"
            if other_unknown:
                reasons.append(f"{len(other_unknown)} item(s) could not be established")
            if approval_unknown:
                reasons.append(f"{len(approval_unknown)} approval item(s) pending or unrecorded (not authorisation)")
            if unverified:
                reasons.append(f"{unverified} unverified claim(s) or recorded approval(s)")
            if blockers:
                reasons.append(f"{len(blockers)} unresolved blocker(s) recorded by the author (not verified)")
            if checked:
                reasons.append(f"{len(checked)} checked item(s) marked done by the author (not verified as resolved)")
        else:
            outcome = "no_contradiction_detected"
            reasons.append("no stale, rejected, unknown or unverified items were found")
    return {
        "outcome": outcome,
        "verified_readiness": False,
        "authorizes_actions": False,
        "reasons": reasons,
    }


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."


def _sha256_file(path: Path) -> tuple[str | None, str | None]:
    """Return (digest, note). digest is None when the file is too large."""
    try:
        if path.stat().st_size > MAX_HASH_BYTES:
            return None, f"file exceeds {MAX_HASH_BYTES} bytes; hash not computed"
    except OSError as exc:
        return None, f"cannot stat file: {exc.strerror or exc}"
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
    except OSError as exc:
        return None, f"cannot read file: {exc.strerror or type(exc).__name__}"
    return h.hexdigest(), None


_OWN_FILE_HINT = (" The handoff or manifest itself is untracked and not ignored, so it counts as a change. To keep it "
                  "out of this check without committing it (a commit moves HEAD), list it in .git/info/exclude, "
                  "Git's local ignore file.")


def _own_file_hint(changed_files: list, own_files: frozenset[str]) -> str:
    """Extra sentence when the handoff or manifest is itself an untracked change (SIF-DEV-010). Text only."""
    if any(c.status == "??" and c.path in own_files for c in changed_files):
        return _OWN_FILE_HINT
    return ""


def _check_repository(report: PreflightReport, root: Path, handoff: HandoffDocument,
                      manifest: Manifest | None, findings: list[Finding],
                      allow_external_git_metadata: bool = False,
                      own_files: frozenset[str] = frozenset()) -> gitinspect.RepoState:
    repo = gitinspect.inspect_repository(root, allow_external_git_metadata=allow_external_git_metadata)
    inspected = repo.status_inspected is True
    report.repository = {
        "is_repo": repo.is_repo,
        "root": repo.root,
        "head": repo.head,
        "branch": repo.branch,
        "git_dir": repo.git_dir,
        "common_dir": repo.common_dir,
        "blocked_reason": repo.blocked_reason,
        "status_inspected": inspected,
        "status_skip_reason": repo.status_skip_reason,
        # Tri-state (TRC-022B): true or false only after successful inspection, otherwise null.
        "dirty": repo.dirty_value(),
        # Listed only after successful inspection; an uninspected tree lists nothing.
        "changed_files": [{"status": c.status, "path": c.path} for c in repo.changed_files] if inspected else [],
        "changed_files_truncated": bool(repo.changed_files_truncated) and inspected,
        "notes": repo.notes,
    }
    if not repo.is_repo:
        findings.append(Finding("unknown", "repository", "git", "project root is not an inspectable Git repository",
                                "repository", "Point --project-root at a directory that holds its own .git."))
        return repo
    if repo.blocked_reason:
        # Trust boundary: nothing beyond discovery was run, so no revision or status claim is made.
        findings.append(Finding("unknown", "repository", "git-metadata", _clip(repo.blocked_reason),
                                "repository", "Review the metadata location; approve it explicitly if it is expected."))
        return repo

    if repo.root and Path(repo.root).resolve() != root.resolve():
        # HEAD, branch and status belong to the enclosing repository. Comparing the handoff
        # against them would be a guess, so no revision check is made: the result is unknown.
        findings.append(Finding("unknown", "repository", "root",
                                f"project root {root} is inside repository {repo.root}",
                                "repository", "Pass the repository root explicitly if this is unintended."))
        findings.append(Finding("unknown", "repository", "working-tree",
                                "revision and working-tree checks skipped: project root is not the repository root",
                                "repository", "Run the preflight from the repository root."))
        return repo

    expected_heads = []
    if manifest and manifest.expected_head:
        expected_heads.append(("manifest", manifest.expected_head, "manifest:repository.expected_head"))
    # Every distinct handoff assertion (HEAD:, Commit:, SHA:) is checked on its own, so the result cannot
    # depend on which line comes first (TRC-022E). A value repeated on several lines is one finding, cited
    # at its first line.
    seen_revisions: set[str] = set()
    for assertion in handoff.revisions:
        if assertion.value not in seen_revisions:
            seen_revisions.add(assertion.value)
            expected_heads.append(("handoff", assertion.value, f"handoff:{assertion.line}"))
    if not expected_heads:
        findings.append(Finding("unknown", "repository", "head",
                                "no supported current revision assertion (HEAD, Commit or SHA) was found",
                                "handoff", "Add a line such as 'HEAD: 3f2a9c1' (7 to 40 hex digits) or a manifest "
                                           "expected_head if the current revision should be checked. This does "
                                           "not establish that the handoff has no revision metadata; unsupported "
                                           "wording is not read."))
    for source, expected, evidence in expected_heads:
        if repo.head is None:
            findings.append(Finding("unknown", "repository", "head", "HEAD could not be resolved",
                                    evidence, "Check that the repository has at least one commit."))
        elif repo.head.lower().startswith(expected.lower()) or expected.lower().startswith(repo.head.lower()):
            findings.append(Finding("verified_metadata", "repository", "head",
                                    f"{source} revision {expected[:12]} matches HEAD {repo.head[:12]}",
                                    evidence))
        else:
            findings.append(Finding("stale", "repository", "head",
                                    f"{source} current-state revision {expected[:12]} does not match repository "
                                    f"HEAD {repo.head[:12]}",
                                    evidence, "Establish which revision is authoritative before changing "
                                               "anything. A mismatch shows the two disagree; it does not show "
                                               "which one is correct. Then correct the handoff or the repository "
                                               "and re-run preflight."))

    # Each explicit source is checked independently against the repository, as HEAD is above. Every distinct
    # handoff `Branch:` value is checked on its own, so the result cannot depend on which line comes first
    # (TRC-023C). A conflicting value is therefore reported, never silently ignored. A value repeated on
    # several lines is one finding, cited at its first line.
    branch_sources: list[tuple[str, str, str]] = []
    if manifest and manifest.expected_branch:
        branch_sources.append(("manifest", manifest.expected_branch, "manifest:repository.expected_branch"))
    seen_branches: set[str] = set()
    for assertion in handoff.branches:
        if assertion.value not in seen_branches:
            seen_branches.add(assertion.value)
            branch_sources.append(("handoff", assertion.value, f"handoff:{assertion.line}"))
    if not branch_sources:
        findings.append(Finding("unknown", "repository", "branch",
                                "no supported current branch assertion (Branch:) was found",
                                "handoff", "Add a line such as 'Branch: main' or a manifest expected_branch if the "
                                           "current branch should be checked. This does not establish that the "
                                           "handoff has no branch metadata; unsupported wording is not read."))
    for source, expected_branch, evidence in branch_sources:
        if source == "handoff" and handoff.lossy and "\ufffd" in expected_branch:
            findings.append(Finding("unknown", "repository", "branch",
                                    f"{source} branch {expected_branch!r} holds bytes that are not UTF-8, so the "
                                    "stated name is not known", evidence, "Save the handoff as UTF-8."))
        elif repo.branch is None:
            findings.append(Finding("unknown", "repository", "branch",
                                    f"current branch is unresolved (HEAD is detached); {source} states current "
                                    f"branch {expected_branch!r}",
                                    evidence, "Review whether the stated branch or the detached state is "
                                              "authoritative before changing anything. Unknown means this check "
                                              "could not verify the branch; it does not mean the statement is false."))
        elif repo.branch == expected_branch:
            findings.append(Finding("verified_metadata", "repository", "branch",
                                    f"{source} branch {expected_branch!r} matches current branch {repo.branch!r}",
                                    evidence))
        else:
            findings.append(Finding("stale", "repository", "branch",
                                    f"{source} current-state branch {expected_branch!r} does not match current "
                                    f"branch {repo.branch!r}",
                                    evidence, "Review which branch is authoritative for this handoff before "
                                              "changing branches. A mismatch shows the two disagree; it does not "
                                              "show which one is correct. Then re-run preflight."))

    if not repo.status_inspected:
        reason = repo.status_skip_reason or "working-tree status unavailable"
        findings.append(Finding("unknown", "repository", "working-tree",
                                _clip(f"working-tree status not inspected: {reason}"),
                                "repository",
                                "Review the repository configuration manually; uncommitted state is unknown."))
    elif repo.dirty:
        shown = ", ".join(f"{c.status.strip() or c.status}:{c.path}" for c in repo.changed_files[:10])
        more = " (truncated)" if repo.changed_files_truncated or len(repo.changed_files) > 10 else ""
        findings.append(Finding("unknown", "repository", "working-tree",
                                _clip(f"{len(repo.changed_files)} changed or untracked path(s){more}: {shown}"),
                                "repository",
                                "Uncommitted changes are not covered by the recorded revision; review them."
                                + _own_file_hint(repo.changed_files, own_files)))
    return repo


def _link_relative(handoff_rel: str, target: str) -> str:
    """The root-relative POSIX path a Markdown link names, relative to the handoff's own directory."""
    if target.startswith(("/", "\\")) or PurePosixPath(target).is_absolute():
        raise PathSafetyError(f"absolute link target rejected: {target!r}")
    base = PurePosixPath(handoff_rel).parent.as_posix()
    joined = posixpath.normpath(posixpath.join(base, target.replace("\\", "/")))
    if joined == ".." or joined.startswith("../"):
        raise PathSafetyError(f"link escapes approved root: {target!r}")
    return joined


def _resolve_link(root: Path, handoff_rel: str, target: str) -> Path:
    """Resolve a Markdown link relative to the handoff's own directory, inside `root` only."""
    return resolve_within(root, _link_relative(handoff_rel, target))


def _handoff_directory_prefix(handoff_rel: str, joined: str) -> int:
    """How many leading components of a link's path are the handoff's own directory, as given on the command line.

    Those components were not written in the handoff, so their spelling is not checked (SIF-B18)."""
    count = 0
    for base_part, part in zip(PurePosixPath(handoff_rel).parent.parts, PurePosixPath(joined).parts):
        if base_part != part:
            break
        count += 1
    return count


def _spelling_finding(category: str, subject: str, what: str, case: casecheck.CaseResult,
                      evidence: str) -> Finding | None:
    """SIF-B18: a finding when the path's letter case could not be shown to be portable, else None.

    A positively established case mismatch is `stale` (the same handoff is stale on a case-sensitive checkout).
    Anything uncertain is `unknown`; nothing uncertain is ever `verified_metadata`.
    """
    if case.outcome == casecheck.EXACT:
        return None
    if case.outcome == casecheck.MISMATCH:
        return Finding("stale", category, subject,
                       _clip(f"{what} exists only with a different letter case; on disk: {case.actual}"), evidence,
                       "Spell the path exactly as it is on disk, or rename the file. The current spelling "
                       "resolves only on case-insensitive file systems.")
    if case.outcome == casecheck.UNREADABLE and case.error is not None:
        return _unexaminable(category, subject, case.error, evidence)
    return Finding("unknown", category, subject,
                   _clip(f"{what} resolves, but its exact letter case on disk could not be confirmed: {case.reason}"),
                   evidence, "Compare the spelling with the real file name yourself. Unknown means this check "
                             "could not confirm the spelling, not that it is wrong.")


def _unexaminable(category: str, subject: str, exc: OSError, evidence: str) -> Finding:
    """An `unknown` finding for a path the operating system would not let the tool examine (TRC-023C)."""
    return Finding("unknown", category, subject,
                   _clip(f"path could not be examined: {exc.strerror or type(exc).__name__}"), evidence,
                   "Check the permissions of the path; its state is unknown.")


def _present(path: Path) -> bool:
    """True when something exists at `path`; an access failure counts as present (it is not known to be missing)."""
    try:
        return path.exists()
    except OSError:
        return True


_LOCATOR_RE = re.compile(r"^(?P<path>[^:]*[^:\s]):\d+(?:[-:]\d+)?$")
_FRAGMENT_HINT = (" A '#' fragment is removed from a link target but not from a backticked path; write the file "
                  "path alone, or use a link.")


def _locator_hint(target: str) -> str:
    """SIF-DEV-010: advice when a rejected target ends in a source-line locator (`file:42`, `file:10-20`, `file:3:7`).

    Text only. The target is still rejected: a colon in a path is a security-boundary rule (NTFS alternate data
    streams), and the line is not checked either way."""
    match = _LOCATOR_RE.match(target)
    if not match:
        return ""
    return (f" This looks like a source-line locator (file:line). References are checked as file paths only; "
            f"write '{match.group('path')}' without the suffix.")


MAX_LOOKUP_DISPLAY = 200
_LOOKUP_CONVENTION = {
    "link": "a Markdown link is resolved from the handoff's own directory",
    "evidence_path": "a backticked path is not resolved from the handoff's directory",
}
_BACKSLASH_IS_A_NAME = "a backslash in it is a literal file-name character on this platform"


def _lookup_note(kind: str, relative: str) -> str:
    """EXE-DEV-001: one sentence naming the project-root-relative path that a missing reference was looked up at.

    `relative` is the path `_check_one_reference` has ALREADY passed to `resolve_within` successfully, so containment
    is established before this text exists. The sentence shows that lexical path only, the way the NATIVE lookup reads
    it (`Path(relative)`, written with `/`; `.` segments and doubled separators removed): never the resolved real
    path, a symlink target, the project root or any absolute path. A backslash is a directory separator for the native
    lookup on Windows, so it is shown as `/` there; on POSIX it is an ordinary file-name character, so it is shown as
    written, with a clause that says so, and is never turned into a separator (EXE-DEV-001B). A Markdown link was
    already normalised to `/` by `_link_relative`, so it never carries one. It is advisory text on a finding that is
    already `stale`; it reads nothing from the file system, and a path that is empty, unsafe in form or longer than
    `MAX_LOOKUP_DISPLAY` gets no sentence.
    """
    convention = _LOOKUP_CONVENTION.get(kind)
    if convention is None:
        return ""
    shown = Path(relative).as_posix()
    if (shown in ("", ".") or len(shown) > MAX_LOOKUP_DISPLAY or shown.startswith("/")
            or ".." in shown.split("/")):
        return ""
    if "\\" in shown:  # only possible where the native separator is "/": the backslash is part of a name
        convention = f"{_BACKSLASH_IS_A_NAME}; {convention}"
    return f" Looked for '{shown}' (relative to the project root; {convention})."


def _check_one_reference(root: Path, handoff_rel: str, ref: Reference, findings: list[Finding],
                         verifier: casecheck.CaseVerifier | None = None,
                         suggester: suggest.RenameSuggester | None = None) -> None:
    evidence = f"handoff:{ref.line}"
    target, position = ref.target, ref.position
    written = target + position
    if ref.form == "drive":  # EXE-DEV-010: reported, and never looked up
        findings.append(Finding("unknown", "reference", written,
                                "drive-letter reference: not supported, so it was not checked", evidence,
                                "Write the path relative to the project root."))
        return
    form = ref.form
    if _too_long(written):
        _not_looked_up(handoff_rel, ref.kind, "reference", written, target, _TOO_LONG, _TOO_LONG_ADVICE,
                       findings, evidence)
        return
    if (ref.kind == "evidence_path" and (position.startswith("#") or form == "mixed") and ":" not in written
            and _is_literal_file(root, written)):
        target, position, form = written, "", "plain"  # a file whose name really ends like a fragment
    if form == "mixed":  # EXE-DEV-010A: nothing is looked up
        _not_looked_up(handoff_rel, ref.kind, "reference", target, target.partition("#")[0],
                       "the position is malformed or there is more than one, so nothing was verified",
                       "Write the path with at most one position, such as 'src/name.py:42' or 'src/name.py#L42'.",
                       findings, evidence)
        return
    slashless = bool(position) and form in ("ambiguous", "bare")
    note = f"; the suffix '{position}' was not checked (no line or column is verified)" if position else ""
    if ref.fragment:
        note = f"; the fragment '{_clip(ref.fragment)}' was not checked"

    def not_found(reason: str) -> None:
        """A slash-less `name:3` with no such file: it may be a URI or a host and port, so never `stale`."""
        if form == "ambiguous":
            findings.append(Finding("unknown", "reference", written,
                                    _clip(f"ambiguous: a file with a line number, or a host and port; {reason}, "
                                          "so nothing was verified"), evidence,
                                    "For a file, write a path with a slash, such as './name:3'."))
        elif ref.kind == "link" and not is_url(written):  # the colon rejection of earlier releases, not looked up
            findings.append(Finding("rejected", "reference", written,
                                    _clip(f"colon in path rejected: {_link_relative(handoff_rel, written)!r}"),
                                    evidence, "Use a path inside the project root." + _locator_hint(written)))

    try:
        relative = _link_relative(handoff_rel, target) if ref.kind == "link" else target
        resolved = resolve_within(root, relative)
    except PathSafetyError as exc:
        findings.append(Finding("rejected", "reference", written, _clip(str(exc)), evidence,
                                "Use a path inside the project root."
                                + ("" if position else _locator_hint(written))))
        return
    except OSError as exc:
        findings.append(_unexaminable("reference", target, exc, evidence))
        return
    try:
        exists = resolved.exists()
        is_dir = exists and resolved.is_dir()
    except OSError as exc:
        findings.append(_unexaminable("reference", target, exc, evidence))
        return
    if slashless and (not exists or is_dir):
        not_found(f"'{target}' is a directory" if is_dir else f"no file '{target}' was found")
        return
    if not exists:
        advice = "Update or remove the reference in the handoff." + _lookup_note(ref.kind, relative)
        if suggester is not None:  # SIF-B02: advisory text only; the finding stays stale
            advice = suggester.extend(advice, relative)
        if ref.kind == "evidence_path" and "#" in target:
            advice += _FRAGMENT_HINT
        findings.append(Finding("stale", "reference", target,
                                "referenced path does not exist" + note, evidence, advice))
        return
    if is_dir:
        # A directory is not inspected, so its spelling is not a claim this check makes either: the outcome is the
        # v0.2.0 one, whatever the letter case (SIF-DEV-002A R05). Only files get the exact-spelling check below.
        findings.append(Finding("unknown", "reference", target,
                                "referenced path is a directory; not inspected" + note, evidence))
        return
    if verifier is not None:  # SIF-B18: the spelling must be exact, not merely resolvable
        prefix = _handoff_directory_prefix(handoff_rel, relative) if ref.kind == "link" else 0
        case = verifier.verify(Path(relative).parts, trusted_prefix=prefix)
        if slashless and case.outcome == casecheck.MISMATCH:  # the same answer as on a case-sensitive system
            not_found(f"no file '{target}' was found with this letter case")
            return
        problem = _spelling_finding("reference", target, "referenced path", case, evidence)
        if problem is not None:
            problem.message = _clip(problem.message + note)
            findings.append(problem)
            return
    message = "referenced file exists" + note
    if slashless:
        message = (f"a file with this name exists; the suffix '{position}' was not checked (no line or column is "
                   "verified, and if a host and port was meant, it was not checked)")
    findings.append(Finding("verified_metadata", "reference", target, message, evidence))


# Longer references are not looked up: the path walk makes one system call for every component, so a reference with
# very many of them does not finish. No path this long can be shown to have the right letter case either (casecheck).
MAX_REFERENCE_LENGTH = 4096
MAX_REFERENCE_COMPONENTS = 128


def _too_long(path: str) -> bool:
    return (len(path) > MAX_REFERENCE_LENGTH
            or path.count("/") + path.count("\\") >= MAX_REFERENCE_COMPONENTS)


def _not_looked_up(handoff_rel: str, kind: str, category: str, subject: str, path: str, message: str,
                   advice: str, findings: list[Finding], evidence: str, *, positions: bool = True) -> None:
    """A reference that is judged from its text alone. What `resolve_within` rejects from the text is still
    `rejected` (a path that leaves the root, a colon that is not a position, a reserved or altered Windows name, a
    NUL byte); everything else is `unknown`. Nothing is read."""
    name = split_position(path)[0] if positions else path  # a manifest path is never split
    try:
        if ":" in name:
            raise PathSafetyError(f"colon in path rejected: {name!r}")
        if kind == "link":
            relative = _link_relative(handoff_rel, path)
        elif path.startswith(("/", "\\")) or ".." in path.replace("\\", "/").split("/"):
            raise PathSafetyError(f"absolute path or parent traversal rejected: {path!r}")
        else:
            relative = path
        if "\x00" in relative:
            raise PathSafetyError("path contains NUL byte")
        _check_windows_components(split_position(relative)[0] if positions else relative)
    except PathSafetyError as exc:
        findings.append(Finding("rejected", category, subject, _clip(str(exc)), evidence,
                                "Use a path inside the project root."))
        return
    findings.append(Finding("unknown", category, subject, message, evidence, advice))


_TOO_LONG = (f"the path is too long to check (more than {MAX_REFERENCE_LENGTH} characters or "
             f"{MAX_REFERENCE_COMPONENTS} parts), so nothing was verified")
_TOO_LONG_ADVICE = "Write the path as it is in the project."


def _is_literal_file(root: Path, name: str) -> bool:
    try:
        return resolve_within(root, name).is_file()
    except (PathSafetyError, OSError):
        return False


def _check_references(root: Path, handoff: HandoffDocument, handoff_rel: str,
                      findings: list[Finding], verifier: casecheck.CaseVerifier | None = None,
                      suggester: suggest.RenameSuggester | None = None) -> None:
    for ref in handoff.references:
        _check_one_reference(root, handoff_rel, ref, findings, verifier, suggester)


def _digest_once(path: Path, known: dict) -> tuple[str | None, str | None]:
    """`_sha256_file`, reading a file once per run however many manifest entries name it (EXE-MISSION-003).

    A digest is reused only while the file's identity, size and times are unchanged, and never across runs."""
    try:
        before = path.stat()
    except OSError:
        return _sha256_file(path)
    if not before.st_ino:  # no stable identity on this file system
        return _sha256_file(path)
    key = (str(path), before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
    if key in known:
        return known[key], None
    digest, note = _sha256_file(path)
    if digest is not None:
        known[key] = digest
    return digest, note


def _check_manifest_evidence(root: Path, manifest: Manifest, findings: list[Finding],
                             verifier: casecheck.CaseVerifier | None = None,
                             suggester: suggest.RenameSuggester | None = None) -> None:
    known: dict = {}
    for i, entry in enumerate(manifest.evidence):
        evidence = f"manifest:evidence[{i}]"
        if _too_long(entry.path):
            _not_looked_up(handoff_rel="", kind="evidence_path", category="evidence", subject=entry.path,
                           path=entry.path, message=_TOO_LONG, advice=_TOO_LONG_ADVICE, findings=findings,
                           evidence=evidence, positions=False)
            continue
        try:
            resolved = resolve_within(root, entry.path)
        except PathSafetyError as exc:
            findings.append(Finding("rejected", "evidence", entry.path, _clip(str(exc)), evidence,
                                    "Use a repository-relative path inside the project root."))
            continue
        except OSError as exc:
            findings.append(_unexaminable("evidence", entry.path, exc, evidence))
            continue
        try:
            is_file = resolved.is_file()
        except OSError as exc:
            findings.append(_unexaminable("evidence", entry.path, exc, evidence))
            continue
        if not is_file:
            advice = "Regenerate the evidence file or correct the manifest path."
            if suggester is not None and not _present(resolved):  # a directory is not "missing": no suggestion
                advice = suggester.extend(advice, entry.path)
            findings.append(Finding("stale", "evidence", entry.path, "evidence file is missing", evidence, advice))
            continue
        if verifier is not None:  # SIF-B18: checked before hashing, so a wrongly cased path is never "matched"
            problem = _spelling_finding("evidence", entry.path, "evidence file",
                                        verifier.verify(Path(entry.path).parts), evidence)
            if problem is not None:
                findings.append(problem)
                continue
        if entry.sha256 is None:
            findings.append(Finding("verified_metadata", "evidence", entry.path,
                                    "evidence file exists; no hash recorded", evidence))
            continue
        digest, note = _digest_once(resolved, known)
        if digest is None:
            findings.append(Finding("unknown", "evidence", entry.path, note or "hash unavailable", evidence))
        elif digest == entry.sha256:
            findings.append(Finding("verified_metadata", "evidence", entry.path,
                                    "SHA-256 matches manifest", evidence))
        else:
            findings.append(Finding("stale", "evidence", entry.path,
                                    f"SHA-256 mismatch: recorded {entry.sha256[:12]}, actual {digest[:12]}",
                                    evidence, "The evidence changed after it was recorded; re-review it."))


def _check_claims_and_approvals(handoff: HandoffDocument, manifest: Manifest | None,
                                findings: list[Finding]) -> None:
    for claim in handoff.test_claims:
        findings.append(Finding("agent_reported", "claim", f"handoff:{claim.line}",
                                _clip(f"test-success claim in prose (not executed or verified): {claim.text}"),
                                f"handoff:{claim.line}",
                                "Run the tests yourself or attach a captured test log with a hash."))
    if manifest:
        for claim in manifest.claims:
            if claim.status == "verified_metadata":
                findings.append(Finding("unknown", "claim", claim.id,
                                        "manifest marks this claim verified_metadata; this tool cannot verify "
                                        "claims beyond metadata", f"manifest:claims[{claim.id}]"))
            else:
                findings.append(Finding("agent_reported", "claim", claim.id, _clip(claim.text),
                                        f"manifest:claims[{claim.id}]"))

    for item in handoff.pending_approvals:
        findings.append(Finding("unknown", "approval", "handoff", _clip(f"pending approval: {item.text}"),
                                f"handoff:{item.line}", "Obtain the approval before the related action."))

    approvals = manifest.approvals if manifest else []
    for approval in approvals:
        if approval.status == "pending":
            findings.append(Finding("unknown", "approval", approval.id,
                                    _clip(f"approval recorded as pending: {approval.description}"),
                                    f"manifest:approvals[{approval.id}]",
                                    "Do not perform the gated action until this is granted."))
        else:
            findings.append(Finding("agent_reported", "approval", approval.id,
                                    _clip(f"recorded as granted by the manifest author; not verified and "
                                          f"not an authorisation: {approval.description}"),
                                    f"manifest:approvals[{approval.id}]",
                                    "Verify the approval with its source before relying on it."))

    publication_recorded = any(a.id == "publication" for a in approvals)
    mentions_publication = any(
        "publish" in item.text.lower() or "publication" in item.text.lower()
        for item in handoff.pending_approvals
    )
    if mentions_publication and not publication_recorded:
        findings.append(Finding("unknown", "approval", "publication",
                                "handoff mentions publication approval but manifest records none",
                                "handoff", "Record the publication approval state in the manifest."))


def _check_blockers(handoff: HandoffDocument, findings: list[Finding]) -> None:
    """Author-reported unresolved conditions. Recorded for review; never verified or resolved here."""
    for blocker in handoff.blockers:
        findings.append(Finding("agent_reported", "blocker", "unresolved",
                                _clip(f"unresolved blocker, author-reported and not verified: {blocker.text}"),
                                f"handoff:{blocker.line}",
                                "Resolve the blocker, or record how it was resolved. This tool cannot tell "
                                "whether it still applies."))


def _check_checked_items(handoff: HandoffDocument, findings: list[Finding]) -> None:
    """Checked tasks carrying a marker: surfaced for review. Never an active blocker, never resolved."""
    for item in handoff.checked_items:
        findings.append(Finding("agent_reported", "task_done", f"handoff:{item.line}",
                                _clip(f"checked task ({item.kind}) marked done by the author; not verified "
                                      f"as resolved: {item.text}"),
                                f"handoff:{item.line}",
                                "Confirm the item is resolved and record the evidence. A ticked box is "
                                "not proof."))


def _relative_to_root(root: Path, given: str | Path, what: str) -> str:
    """Return a posix path relative to `root`, or raise ValueError when outside it."""
    path = Path(given)
    # Resolve absolute inputs first so 8.3 short names and symlinked prefixes compare correctly.
    rel = Path(os.path.realpath(path)).relative_to(root) if path.is_absolute() else path
    resolve_within(root, str(rel).replace("\\", "/"))  # containment and symlink checks
    return str(rel).replace("\\", "/")


def _rename_suggester(root: Path, repo: gitinspect.RepoState,
                      handoff_rel: str, manifest_rel: str | None) -> suggest.RenameSuggester | None:
    """A rename suggester, only when the working-tree status was inspected for exactly this project root.

    The suggester builds its own `CaseVerifier` (own bounds, own cache). It must never share the verifier of the
    primary checks: advisory text may not spend the budget that decides a finding's status (SIF-DEV-002A R02).

    Anything less (not a repository, blocked metadata, a blocked config audit, a failed or malformed status,
    an enclosing repository) means the rename records cannot be trusted, so there is no suggester.
    """
    if not (repo.is_repo and repo.status_inspected and not repo.blocked_reason and repo.root):
        return None
    if Path(repo.root).resolve() != root.resolve():
        return None
    excluded: set[Path] = set()
    for rel in (handoff_rel, manifest_rel):
        if rel:
            try:
                excluded.add(resolve_within(root, rel))
            except (PathSafetyError, OSError):
                pass
    return suggest.RenameSuggester(root, suggest.rename_index(repo.changed_files), excluded=excluded)


def run_preflight(project_root: str | Path, handoff_path: str | Path,
                  manifest_path: str | Path | None = None, *,
                  allow_external_git_metadata: bool = False) -> PreflightReport:
    root = Path(project_root).resolve()
    report = PreflightReport(project_root=str(root), handoff=str(handoff_path),
                             manifest=str(manifest_path) if manifest_path else None)

    if not root.is_dir():
        report.errors.append(f"project root is not a directory: {root}")
        return report

    try:
        handoff_rel = _relative_to_root(root, handoff_path, "handoff")
    except (ValueError, PathSafetyError) as exc:
        report.errors.append(f"handoff must lie inside the project root: {exc}")
        return report
    except OSError as exc:
        report.errors.append(f"cannot read handoff: {exc.strerror or type(exc).__name__}")
        return report
    handoff_file = root / handoff_rel
    try:
        handoff_found = handoff_file.is_file()
    except OSError as exc:
        report.errors.append(f"cannot read handoff: {exc.strerror or type(exc).__name__}")
        return report
    if not handoff_found:
        report.errors.append(f"handoff not found: {handoff_path}")
        return report
    try:
        with handoff_file.open("rb") as fh:
            raw = fh.read(MAX_HANDOFF_BYTES + 1)  # one byte more shows that the limit is passed
    except OSError as exc:
        report.errors.append(f"cannot read handoff: {exc.strerror or exc}")
        return report
    if len(raw) > MAX_HANDOFF_BYTES:
        report.errors.append("handoff exceeds 1 MiB")
        return report
    if textio.looks_like_wide_text(raw):
        report.errors.append(textio.not_utf8_text_message("handoff"))
        return report
    if textio.has_repeated_utf8_bom(raw):
        report.errors.append(textio.repeated_bom_message("handoff"))
        return report
    text, bad_line = textio.decode_lossy(textio.strip_utf8_bom(raw))
    handoff = parse_handoff(text, handoff_rel)
    if bad_line is not None:
        handoff.lossy = True
        # Not silent (SIF-DEV-010): undecodable bytes were replaced, so text may be altered or hidden.
        handoff.warnings.append(f"handoff is not valid UTF-8 (first undecodable byte on line {bad_line}); "
                                "those bytes were replaced and the text there may be altered or hidden. "
                                "Save the file as UTF-8.")

    manifest = None
    manifest_rel: str | None = None
    if manifest_path is not None:
        try:
            manifest_rel = _relative_to_root(root, manifest_path, "manifest")
        except (ValueError, PathSafetyError) as exc:
            report.errors.append(f"manifest must lie inside the project root: {exc}")
            return report
        except OSError as exc:
            report.errors.append(f"cannot read manifest: {exc.strerror or type(exc).__name__}")
            return report
        try:
            manifest = load_manifest(root / manifest_rel)
        except ManifestError as exc:
            report.errors.append(f"manifest rejected: {exc}")
            return report

    findings: list[Finding] = []
    verifier = casecheck.CaseVerifier(root)  # one set of work bounds for the whole run (SIF-B18)
    own_files = frozenset(p.replace("\\", "/") for p in (handoff_rel, manifest_rel) if p)
    repo = _check_repository(report, root, handoff, manifest, findings, allow_external_git_metadata, own_files)
    suggester = _rename_suggester(root, repo, handoff_rel, manifest_rel)
    _check_references(root, handoff, handoff_rel, findings, verifier, suggester)
    if manifest:
        _check_manifest_evidence(root, manifest, findings, verifier, suggester)
    _check_claims_and_approvals(handoff, manifest, findings)
    _check_blockers(handoff, findings)
    _check_checked_items(handoff, findings)
    for warning in handoff.warnings:
        findings.append(Finding("unknown", "handoff", "metadata", _clip(warning), "handoff"))

    findings.sort(key=Finding.sort_key)
    if len(findings) > MAX_FINDINGS:
        report.truncated = True
        findings = findings[:MAX_FINDINGS]
    report.findings = findings
    return report
