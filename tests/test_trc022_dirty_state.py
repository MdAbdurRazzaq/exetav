"""TRC-022A regression tests for the tri-state working-tree `dirty` contract.

Written before any production change and run against unmodified v0.1.0 to establish RED.
Synthetic repositories only, created in temporary directories. Nothing is executed from a
repository, and no Git helper or filter is installed.

Proposed contract (review gate: TRC-022A report):
    inspected, clean   -> dirty is false     Markdown "Working tree dirty: no"
    inspected, dirty   -> dirty is true      Markdown "Working tree dirty: yes"
    not inspected      -> dirty is null      Markdown "Working tree dirty: unknown"
`status_inspected` is kept. `changed_files` stays an empty list when status was not
inspected, so it must never be read as evidence of a clean tree.

Test groups
    DirtyContract         the core contract. RED on v0.1.0 wherever status is not inspected.
    ExplanationContract   Markdown must say why status was not inspected. Proposed; decision-gated.
    SchemaVersionProposal pins the proposed JSON report schema_version. Decision-gated.
    CompatibilityGuards   behaviour that must NOT change. Passes before and after the fix.

Corrections to the first draft (see the TRC-022A report, section 4):
    * The linked-worktree fixture is hermetic. Git for Windows ships `core.autocrlf=true` in
      its system config, so a plain `git worktree add` writes CRLF. Siftelo runs Git with the
      system and global config disabled, so on a fresh checkout it sees that file as modified,
      while plain `git status` reports clean. The draft's "approved worktree is clean" case
      still passed, but only because the fixture's own plain `git status` refreshes the index
      as a side effect; remove that call and the case reports dirty. The worktree is now
      created with `core.autocrlf=false`, and cleanliness is checked under Siftelo's own
      isolated Git environment, so the result no longer depends on that side effect.
    * "status was never run" is observed at `run_bounded`, the single Git chokepoint, not by
      wrapping `_run_git` and reading `call.args[1]`.
    * Failures are injected at `run_bounded`, so the real `_run_git` error wrapping is used.
    * A dirty-unknown case must produce a specific `unknown` finding, not just any `unknown`.
    * The schema_version assertion is separate from the dirty-contract tests.
    * Added paths: .git pointer that is not a pointer, empty .git, root mismatch, common dir
      outside the root, object alternates, config-audit failure, real output-limit overflow,
      truncated changed_files, and the exit-2 input-error report.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import cli, gitinspect, manifest, preflight
from siftelo import report as report_module
from siftelo.report import to_json, to_markdown


def _siftelo_view_status(root: Path) -> str:
    """`git status` as Siftelo sees it: no system or global config, no inherited GIT_* variables."""
    env = gitinspect.safe_environment(ceiling=os.path.realpath(root.parent))
    proc = subprocess.run(["git", "status", "--porcelain=v1", "--untracked-files=all"], cwd=str(root),
                          env=env, capture_output=True, text=True, check=True, shell=False)
    return proc.stdout.strip()


def _repository_section(markdown: str) -> str:
    start = markdown.index("## Repository")
    return markdown[start:markdown.index("## Summary", start)]


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, {"docs/a.md": "a\n"}, branch="main")
        self._handoff(self.repo, "main")
        # Linked worktrees share this exclude file with the main checkout.
        exclude_from_status(self.repo, "handoff.md")

    def _handoff(self, root: Path, branch: str) -> None:
        write(root, "handoff.md", f"Branch: {branch}\nHEAD: {head_of(root)}\n")

    def _worktree(self, name: str = "wt", branch: str = "wtb") -> Path:
        wt = self.tmp / name
        # core.autocrlf=false: see the module docstring. Without it the fixture is not clean on Windows.
        git(self.repo, "-c", "core.autocrlf=false", "worktree", "add", "-q", "-b", branch, str(wt))
        self._handoff(wt, branch)
        self.assertEqual(_siftelo_view_status(wt), "",
                         "fixture error: the worktree must be clean under Siftelo's isolated Git view")
        return wt

    def _plain_root(self, name: str, **files: str) -> Path:
        root = self.tmp / name
        root.mkdir()
        write(root, "handoff.md", "Narrative handoff.\n")
        for rel, text in files.items():
            write(root, rel, text)
        return root

    def _git_calls(self, fn):
        """Run `fn()` and return (its result, every Git argv passed to `run_bounded`)."""
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv, **kwargs):
            argvs.append(list(argv))
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            return fn(), argvs

    def _fail_git(self, token: str, reason: str):
        """Patch `run_bounded` so any Git call whose argv contains `token` fails with `reason`."""
        real = gitinspect.run_bounded

        def maybe_fail(argv, **kwargs):
            if token in argv:
                raise gitinspect.GitError(reason)
            return real(argv, **kwargs)

        return mock.patch.object(gitinspect, "run_bounded", side_effect=maybe_fail)

    def _check(self, root: Path, *, inspected: bool, dirty: bool | None, expected_exit: int,
               approve: bool = False, unknown_subject: str | None = None):
        report = preflight.run_preflight(root, "handoff.md", allow_external_git_metadata=approve)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.exit_code(), expected_exit)

        data = json.loads(to_json(report))
        self.assertEqual(data["schema"], "siftelo/preflight-report")
        # The key must be present, and bool is not interchangeable with None.
        self.assertIn("dirty", report.repository)
        self.assertIn("dirty", data["repository"])
        for repo in (report.repository, data["repository"]):
            self.assertIs(repo["status_inspected"], inspected)
            self.assertIs(repo["dirty"], dirty)

        markdown = to_markdown(report)
        self.assertIn(f"- Working tree status inspected: {'yes' if inspected else 'no'}", markdown)
        dirty_lines = [ln for ln in markdown.splitlines() if ln.startswith("- Working tree dirty: ")]
        self.assertEqual(len(dirty_lines), 1, dirty_lines)
        if dirty is None:
            # An explanatory suffix is allowed; the state token itself must be exactly "unknown".
            self.assertRegex(dirty_lines[0], r"^- Working tree dirty: unknown(?:\b.*)?$")
            self.assertNotRegex(markdown, r"(?m)^- Working tree dirty: no\b")
        else:
            self.assertEqual(dirty_lines[0], f"- Working tree dirty: {'yes' if dirty else 'no'}")

        self.assertIs(data["readiness"]["verified_readiness"], False)
        self.assertIs(data["readiness"]["authorizes_actions"], False)
        self.assertEqual(data["exit_code"], expected_exit)

        if dirty is None:
            # An empty list here is "not inspected", never "clean".
            self.assertEqual(data["repository"]["changed_files"], [])
            unknown = [f for f in report.findings if f.category == "repository" and f.status == "unknown"]
            self.assertTrue(unknown, "an uninspected tree must carry a repository-level unknown finding")
            if unknown_subject is not None:
                self.assertIn(unknown_subject, [f.subject for f in unknown])
        return report


class DirtyContract(_Base):
    # --- inspected: these pass on v0.1.0 and must keep passing ------------------------------
    def test_ordinary_clean(self) -> None:
        self._check(self.repo, inspected=True, dirty=False, expected_exit=0)

    def test_ordinary_modified(self) -> None:
        write(self.repo, "docs/a.md", "changed\n")
        self._check(self.repo, inspected=True, dirty=True, expected_exit=3)

    def test_ordinary_untracked(self) -> None:
        write(self.repo, "untracked.txt", "new\n")
        self._check(self.repo, inspected=True, dirty=True, expected_exit=3)

    def test_dirty_is_true_when_changed_files_are_truncated(self) -> None:
        for i in range(gitinspect.MAX_CHANGED_FILES_REPORTED + 5):
            write(self.repo, f"u/{i:04d}.txt", "u\n")
        report = self._check(self.repo, inspected=True, dirty=True, expected_exit=3)
        self.assertTrue(report.repository["changed_files_truncated"])
        self.assertEqual(len(report.repository["changed_files"]), gitinspect.MAX_CHANGED_FILES_REPORTED)

    def test_approved_worktree_clean_then_dirty(self) -> None:
        wt = self._worktree()
        head, status = head_of(wt), _siftelo_view_status(wt)
        self._check(wt, inspected=True, dirty=False, expected_exit=0, approve=True)
        self.assertEqual((head_of(wt), _siftelo_view_status(wt)), (head, status))
        write(wt, "docs/a.md", "changed\n")
        status = _siftelo_view_status(wt)
        self._check(wt, inspected=True, dirty=True, expected_exit=3, approve=True)
        self.assertEqual((head_of(wt), _siftelo_view_status(wt)), (head, status))

    # --- not inspected: RED on v0.1.0 (dirty is false, Markdown says "no") -------------------
    def test_linked_worktree_denied_is_unknown_and_status_never_runs(self) -> None:
        wt = self._worktree()
        report, argvs = self._git_calls(lambda: self._check(
            wt, inspected=False, dirty=None, expected_exit=3, unknown_subject="git-metadata"))
        self.assertFalse([a for a in argvs if "status" in a], "status must not run when metadata is denied")
        self.assertIn("outside the project root", report.repository["blocked_reason"])

    def test_cli_default_boundary_both_formats(self) -> None:
        wt = self._worktree()
        for output_format in ("json", "markdown"):
            with self.subTest(output_format=output_format):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = cli.main(["--project-root", str(wt), "--handoff", "handoff.md",
                                     "--format", output_format])
                self.assertEqual(code, 3)
                if output_format == "json":
                    repo = json.loads(buf.getvalue())["repository"]
                    self.assertIn("dirty", repo)
                    self.assertIs(repo["dirty"], None)
                    self.assertIs(repo["status_inspected"], False)
                else:
                    self.assertRegex(buf.getvalue(), r"(?m)^- Working tree dirty: unknown\b")
                    self.assertNotRegex(buf.getvalue(), r"(?m)^- Working tree dirty: no\b")

    def test_non_repository(self) -> None:
        report = self._check(self._plain_root("plain"), inspected=False, dirty=None, expected_exit=3,
                             unknown_subject="git")
        self.assertIs(report.repository["is_repo"], False)

    def test_git_pointer_file_that_is_not_a_pointer(self) -> None:
        root = self._plain_root("badptr", **{".git": "this is not a gitdir pointer\n"})
        self._check(root, inspected=False, dirty=None, expected_exit=3, unknown_subject="git-metadata")

    def test_empty_git_directory(self) -> None:
        root = self._plain_root("emptygit")
        (root / ".git").mkdir()
        report = self._check(root, inspected=False, dirty=None, expected_exit=3, unknown_subject="git")
        self.assertIs(report.repository["is_repo"], False)

    def test_root_mismatch_core_worktree_redirect(self) -> None:
        # core.worktree makes Git report a different toplevel; inspection stops before any status.
        redir = make_repo(self.tmp / "redir", {"a.txt": "a\n"}, branch="main")
        self._handoff(redir, "main")
        other = self.tmp / "redirected-worktree"
        other.mkdir()
        git(redir, "config", "core.worktree", str(other))
        report, argvs = self._git_calls(lambda: self._check(
            redir, inspected=False, dirty=None, expected_exit=3, unknown_subject="working-tree"))
        self.assertFalse([a for a in argvs if "status" in a])
        self.assertIn("root", [f.subject for f in report.findings if f.status == "unknown"])

    def test_common_dir_outside_root(self) -> None:
        # The git dir is inside the root, but its commondir points outside it.
        origin = make_repo(self.tmp / "forigin", {"a.txt": "a\n"}, branch="main")
        git(origin, "-c", "core.autocrlf=false", "worktree", "add", "-q", "-b", "fb", str(self.tmp / "fwt-src"))
        root = self.tmp / "froot"
        root.mkdir()
        shutil.copytree(origin / ".git" / "worktrees" / "fwt-src", root / "meta")
        write(root / "meta", "commondir", str(origin / ".git") + "\n")
        write(root / "meta", "gitdir", str(root / ".git") + "\n")
        write(root, ".git", "gitdir: meta\n")
        write(root, "a.txt", "a\n")
        write(root, "handoff.md", f"Branch: fb\nHEAD: {head_of(origin)}\n")
        report = self._check(root, inspected=False, dirty=None, expected_exit=3, unknown_subject="git-metadata")
        self.assertIn("common directory lies outside", report.repository["blocked_reason"])

    def test_object_alternates_denied(self) -> None:
        other = make_repo(self.tmp / "other", {"x.txt": "x\n"}, branch="main")
        alternates = self.repo / ".git" / "objects" / "info" / "alternates"
        alternates.parent.mkdir(parents=True, exist_ok=True)
        alternates.write_text(str(other / ".git" / "objects") + "\n", encoding="utf-8", newline="\n")
        self._check(self.repo, inspected=False, dirty=None, expected_exit=3, unknown_subject="git-metadata")

    def test_unsafe_config_skips_status(self) -> None:
        # Synthetic config only: no executable filter or helper is installed.
        git(self.repo, "config", "core.repositoryformatversion", "1")
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        report, argvs = self._git_calls(lambda: self._check(
            self.repo, inspected=False, dirty=None, expected_exit=3, unknown_subject="working-tree"))
        self.assertFalse([a for a in argvs if "status" in a])
        self.assertIn("worktreeConfig", report.repository["status_skip_reason"] or "")

    def test_config_audit_failure_is_unknown(self) -> None:
        with self._fail_git("config", "exited with 1"):
            report = self._check(self.repo, inspected=False, dirty=None, expected_exit=3,
                                 unknown_subject="working-tree")
        self.assertIn("could not be audited", report.repository["status_skip_reason"] or "")

    def test_failed_status_is_unknown(self) -> None:
        for reason in ("exited with 1", "command timed out after 10s", "output exceeded 262144 bytes"):
            with self.subTest(reason=reason), self._fail_git("status", reason):
                report = self._check(self.repo, inspected=False, dirty=None, expected_exit=3,
                                     unknown_subject="working-tree")
                self.assertTrue(any(reason in note for note in report.repository["notes"]),
                                report.repository["notes"])

    def test_real_output_limit_overflow_is_unknown_not_clean(self) -> None:
        for i in range(60):
            write(self.repo, f"untracked-{i:03d}-" + "x" * 30 + ".txt", "u\n")
        with mock.patch.object(gitinspect, "MAX_OUTPUT_BYTES", 2048):
            report = self._check(self.repo, inspected=False, dirty=None, expected_exit=3,
                                 unknown_subject="working-tree")
        self.assertTrue(any("status unavailable" in n and "exceeded" in n
                            for n in report.repository["notes"]), report.repository["notes"])


class ExplanationContract(_Base):
    """The Markdown Repository section must say why status was not inspected (proposed)."""

    def _section(self, root: Path, *, approve: bool = False) -> str:
        report = preflight.run_preflight(root, "handoff.md", allow_external_git_metadata=approve)
        self.assertEqual(report.errors, [])
        return _repository_section(to_markdown(report))

    def _assert_explained(self, section: str, expected_text: str | None = None) -> None:
        has_note = any(ln.startswith("- Note:") for ln in section.splitlines())
        has_suffix = re.search(r"(?m)^- Working tree dirty: unknown\s*[(:—-]\s*\S", section)
        self.assertTrue(has_note or has_suffix, f"no explanation of the inspection limit:\n{section}")
        if expected_text is not None:
            self.assertIn(expected_text, section)

    def test_denied_linked_worktree_is_explained(self) -> None:
        self._assert_explained(self._section(self._worktree()), "outside the project root")

    def test_unsafe_config_is_explained(self) -> None:
        git(self.repo, "config", "core.repositoryformatversion", "1")
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        self._assert_explained(self._section(self.repo), "worktreeConfig")

    def test_failed_status_is_explained(self) -> None:
        with self._fail_git("status", "command timed out after 10s"):
            self._assert_explained(self._section(self.repo), "command timed out after 10s")

    def test_object_alternates_denial_is_explained(self) -> None:
        other = make_repo(self.tmp / "other", {"x.txt": "x\n"}, branch="main")
        alternates = self.repo / ".git" / "objects" / "info" / "alternates"
        alternates.parent.mkdir(parents=True, exist_ok=True)
        alternates.write_text(str(other / ".git" / "objects") + "\n", encoding="utf-8", newline="\n")
        self._assert_explained(self._section(self.repo), "alternates")

    def test_explanation_is_not_added_when_status_was_inspected(self) -> None:
        section = self._section(self.repo)
        self.assertIn("- Working tree dirty: no", section)
        self.assertNotIn("unknown", section)


class SchemaVersionProposal(_Base):
    """Decision-gated: remove or adjust if the review gate does not adopt schema_version 3."""

    def test_report_schema_version_is_3(self) -> None:
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(json.loads(to_json(report))["schema_version"], 3)


class CompatibilityGuards(_Base):
    """Must hold before and after the fix."""

    def test_manifest_schema_is_not_changed(self) -> None:
        self.assertEqual(manifest.SUPPORTED_VERSION, 1)

    def test_report_schema_identifier_is_not_changed(self) -> None:
        self.assertEqual(report_module.SCHEMA, "siftelo/preflight-report")

    def test_input_error_report_makes_no_dirty_claim(self) -> None:
        report = preflight.run_preflight(self.repo, "missing-handoff.md")
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual(report.repository, {})
        self.assertNotIn("dirty", json.loads(to_json(report))["repository"])
        self.assertNotIn("Working tree dirty", to_markdown(report))

    def test_exit_codes_for_uninspected_tree_stay_review_required(self) -> None:
        wt = self._worktree()
        report = preflight.run_preflight(wt, "handoff.md")
        self.assertEqual(report.readiness()["outcome"], "review_required")
        self.assertEqual(report.exit_code(), 3)

    def test_uninspected_tree_never_reaches_exit_zero(self) -> None:
        git(self.repo, "config", "core.repositoryformatversion", "1")
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        self.assertNotEqual(preflight.run_preflight(self.repo, "handoff.md").exit_code(), 0)


if __name__ == "__main__":
    unittest.main()
