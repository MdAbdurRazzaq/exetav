"""TRC-023C stage 2: expected filesystem-access failures at metadata and configuration inspection boundaries.

Independent reproduction: a synthetic repository whose `.git/worktrees` directory cannot be listed made
`blocking_local_config` raise `PermissionError` (errno 13), which escaped `inspect_repository` and ended the CLI
with a traceback instead of a report.

Contract under test:
    * an access failure while the configuration is being audited means the audit is incomplete, so the
      working-tree status is never run: `status_inspected` is false, `dirty` is null, no files are listed, and the
      report carries an `unknown` finding that says why;
    * an access failure on the boundary checks that decide whether metadata is inside the root (object alternates)
      is a blocked boundary, like the other failures TRC-022C handles;
    * a check that cannot be made is never read as "not present": an unreadable `config.worktree` location is not
      a clean audit;
    * only `OSError` is handled, and only around the filesystem calls themselves. A programming error propagates;
    * unreadable evidence files, referenced paths and input files become `unknown` findings or input errors
      (exit 2) instead of tracebacks;
    * contradiction precedence is independent of any of this, JSON and Markdown stay valid, and the report schema
      versions are unchanged.

Two kinds of test are used. Controlled failure injection patches a single Python filesystem call for a single
path name, so it is portable and needs no privileges. The `Real*` classes then remove access in a synthetic
temporary repository (chmod on POSIX, an ACL deny for the current user on Windows) and are skipped when the
platform cannot make the failure happen, for example when running as root. No real repository is touched.
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
import pathlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `exetav`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from exetav import gitinspect, manifest as manifest_module, preflight, report as report_module
from exetav.report import to_json, to_markdown

SRC = Path(__file__).resolve().parent.parent / "src"


def denied(path: object) -> PermissionError:
    return PermissionError(errno.EACCES, "Permission denied", str(path))


@contextlib.contextmanager
def failing_path_method(name: str, when, exc_factory=denied):
    """Make `pathlib.Path.<name>` raise for the paths `when(path)` selects; delegate for every other path."""
    original = getattr(pathlib.Path, name)

    def wrapper(self, *args, **kwargs):
        if when(self):
            raise exc_factory(self)
        return original(self, *args, **kwargs)

    with mock.patch.object(pathlib.Path, name, wrapper):
        yield


@contextlib.contextmanager
def failing_lstat(suffix: str, exc_factory=denied):
    """Make `os.lstat` / `os.stat` raise for paths ending in `suffix`; delegate for everything else."""
    real_lstat, real_stat = os.lstat, os.stat

    def wrap(real):
        def inner(path, *args, **kwargs):
            if str(path).replace("\\", "/").endswith(suffix):
                raise exc_factory(path)
            return real(path, *args, **kwargs)
        return inner

    with mock.patch("os.lstat", wrap(real_lstat)), mock.patch("os.stat", wrap(real_stat)):
        yield


def _is_worktrees(p: pathlib.Path) -> bool:
    return p.name == "worktrees" and p.parent.name == ".git"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, {"a.txt": "a\n"}, branch="main")
        self.head = head_of(self.repo)
        exclude_from_status(self.repo, "handoff.md", "manifest.json")
        (self.repo / ".git" / "worktrees").mkdir()

    def _handoff(self, text: str | None = None, root: Path | None = None) -> None:
        write(root or self.repo, "handoff.md", text if text is not None
              else f"Branch: main\nHEAD: {self.head}\n")

    def _preflight(self, manifest: dict | None = None, *, handoff: str | None = None):
        self._handoff(handoff)
        manifest_path = None
        if manifest is not None:
            write(self.repo, "manifest.json", json.dumps(manifest))
            manifest_path = "manifest.json"
        report = preflight.run_preflight(self.repo, "handoff.md", manifest_path)
        return report

    def _assert_valid_outputs(self, report: preflight.PreflightReport) -> dict:
        data = json.loads(to_json(report))
        self.assertEqual(data["schema_version"], 3)
        self.assertIsInstance(to_markdown(report), str)
        return data

    def _assert_unknown_status(self, report: preflight.PreflightReport) -> dict:
        repo = report.repository
        self.assertIs(repo["status_inspected"], False)
        self.assertIs(repo["dirty"], None)
        self.assertEqual(repo["changed_files"], [])
        self.assertFalse(repo["changed_files_truncated"])
        self.assertTrue(repo["status_skip_reason"])
        data = self._assert_valid_outputs(report)
        unknown = [f for f in report.findings
                   if f.status == "unknown" and f.category == "repository" and f.subject == "working-tree"]
        self.assertEqual(len(unknown), 1, [f.as_dict() for f in report.findings])
        self.assertIn("not inspected", unknown[0].message)
        self.assertIn("could not be audited", unknown[0].message)
        self.assertRegex(unknown[0].message, "Permission denied|Access is denied")
        return data


class ConfigAuditAccessFailures(_Base):
    """Controlled injection into `blocking_local_config`."""

    def _inspect_with(self, injector) -> tuple[gitinspect.RepoState, list[str]]:
        calls: list[str] = []
        real = gitinspect._run_git

        def spy(cwd, key):
            calls.append(key)
            return real(cwd, key)

        with injector, mock.patch.object(gitinspect, "_run_git", spy):
            state = gitinspect.inspect_repository(self.repo)
        return state, calls

    def test_unlistable_worktrees_directory_is_an_unknown_status_not_a_traceback(self) -> None:
        injector = failing_path_method("iterdir", _is_worktrees)
        state, calls = self._inspect_with(injector)
        self.assertIs(state.status_inspected, False)
        self.assertIs(state.dirty_value(), None)
        self.assertEqual(state.changed_files, [])
        self.assertIn("local config could not be audited", state.status_skip_reason)
        self.assertIn("Permission denied", state.status_skip_reason)
        self.assertNotIn("status", calls, "status must not run when the configuration audit is incomplete")
        self.assertIsNone(state.blocked_reason)
        self.assertEqual(state.head, self.head, "HEAD and branch were read before the audit and are kept")
        self.assertEqual(state.branch, "main")

    def test_the_audit_failure_is_reported_through_preflight(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight()
        self.assertEqual(report.errors, [])
        self._assert_unknown_status(report)
        self.assertEqual(report.exit_code(), 3)
        self.assertEqual(report.readiness()["outcome"], "review_required")

    def test_markdown_explains_the_unknown_state(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            text = to_markdown(self._preflight())
        self.assertIn("Working tree status inspected: no", text)
        self.assertIn("could not be audited", text)
        self.assertNotIn("Traceback", text)

    def test_a_dirty_working_tree_is_not_reported_when_the_audit_failed(self) -> None:
        write(self.repo, "a.txt", "changed\n")
        write(self.repo, "new.txt", "untracked\n")
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight()
        self._assert_unknown_status(report)
        self.assertNotIn("changed or untracked", " ".join(f.message for f in report.findings))

    def test_is_dir_failure_on_the_worktrees_directory(self) -> None:
        with failing_path_method("is_dir", _is_worktrees):
            report = self._preflight()
        self._assert_unknown_status(report)

    def test_failure_on_one_linked_worktree_entry(self) -> None:
        (self.repo / ".git" / "worktrees" / "one").mkdir()
        with failing_path_method("is_dir", lambda p: p.name == "one" and p.parent.name == "worktrees"):
            report = self._preflight()
        self._assert_unknown_status(report)

    def test_an_unexaminable_config_worktree_location_is_not_read_as_absent(self) -> None:
        # os.path.lexists would have reported False here and let status run on an unaudited configuration.
        (self.repo / ".git" / "worktrees" / "one").mkdir()
        injector = failing_lstat("worktrees/one/config.worktree")
        state, calls = self._inspect_with(injector)
        self.assertIs(state.status_inspected, False)
        self.assertIn("could not be audited", state.status_skip_reason)
        self.assertNotIn("status", calls)

    def test_an_unexaminable_git_dir_config_worktree_location_fails_closed(self) -> None:
        state, calls = self._inspect_with(failing_lstat(".git/config.worktree"))
        self.assertIs(state.status_inspected, False)
        self.assertNotIn("status", calls)

    def test_other_access_errors_are_handled_the_same_way(self) -> None:
        for number, text in ((errno.EIO, "Input/output error"), (errno.ELOOP, "Too many levels of symbolic links")):
            with self.subTest(errno=number):
                def factory(path, n=number, t=text):
                    return OSError(n, t, str(path))
                with failing_path_method("iterdir", _is_worktrees, factory):
                    state = gitinspect.inspect_repository(self.repo)
                self.assertIs(state.status_inspected, False)
                self.assertIs(state.dirty_value(), None)
                self.assertIn("could not be audited", state.status_skip_reason)

    def test_programming_errors_are_not_suppressed(self) -> None:
        for exc in (TypeError("bug"), AttributeError("bug"), RuntimeError("bug"), KeyError("bug")):
            with self.subTest(exc=type(exc).__name__):
                with failing_path_method("iterdir", _is_worktrees, lambda p, e=exc: e):
                    with self.assertRaises(type(exc)):
                        gitinspect.inspect_repository(self.repo)

    def test_a_readable_directory_is_unchanged(self) -> None:
        state = gitinspect.inspect_repository(self.repo)
        self.assertIs(state.status_inspected, True)
        self.assertIs(state.dirty_value(), False)
        (self.repo / ".git" / "worktrees" / "one").mkdir()
        self.assertIs(gitinspect.inspect_repository(self.repo).status_inspected, True)

    def test_a_real_config_worktree_file_is_still_blocked_with_its_own_reason(self) -> None:
        (self.repo / ".git" / "worktrees" / "one").mkdir()
        (self.repo / ".git" / "worktrees" / "one" / "config.worktree").write_text("[core]\n", encoding="utf-8")
        state = gitinspect.inspect_repository(self.repo)
        self.assertIs(state.status_inspected, False)
        self.assertIn("config.worktree present", state.status_skip_reason)
        self.assertNotIn("could not be audited", state.status_skip_reason)

    def test_blocking_local_config_raises_git_error_only(self) -> None:
        git_dir = self.repo / ".git"
        with failing_path_method("iterdir", _is_worktrees):
            with self.assertRaises(gitinspect.GitError) as ctx:
                gitinspect.blocking_local_config(self.repo, git_dir, git_dir)
        self.assertNotIsInstance(ctx.exception, OSError)
        self.assertIn("Permission denied", str(ctx.exception))
        self.assertNotIn(str(self.tmp), str(ctx.exception), "the message must not echo the absolute path")


class PrecedenceIsIndependent(_Base):
    def test_a_stale_revision_still_gives_exit_1(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight(handoff=f"Branch: main\nHEAD: {'0' * 40}\n")
        self.assertEqual(report.exit_code(), 1)
        self._assert_unknown_status(report)

    def test_a_stale_branch_still_gives_exit_1(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight(handoff=f"Branch: other\nHEAD: {self.head}\n")
        self.assertEqual(report.exit_code(), 1)
        self._assert_unknown_status(report)

    def test_a_missing_reference_still_gives_exit_1(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[x](missing.md)\n")
        self.assertEqual(report.exit_code(), 1)
        self._assert_unknown_status(report)

    def test_a_rejected_reference_still_gives_exit_1(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[x](../outside.md)\n")
        self.assertEqual(report.exit_code(), 1)

    def test_no_contradiction_means_exit_3_never_0(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight()
        self.assertEqual(report.exit_code(), 3)
        self.assertNotEqual(report.readiness()["outcome"], "no_contradiction_detected")

    def test_matching_facts_stay_verified_next_to_the_unknown(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            report = self._preflight()
        verified = sorted(f.subject for f in report.findings if f.status == "verified_metadata")
        self.assertEqual(verified, ["branch", "head"])

    def test_deterministic_output(self) -> None:
        with failing_path_method("iterdir", _is_worktrees):
            first, second = to_json(self._preflight()), to_json(self._preflight())
        self.assertEqual(first, second)
        self.assertNotIn("Traceback", first)


class AlternatesAccessFailure(_Base):
    def _alternates_failure(self):
        return failing_lstat("objects/info/alternates")

    def test_unexaminable_alternates_block_the_boundary(self) -> None:
        with self._alternates_failure():
            state = gitinspect.inspect_repository(self.repo)
        self.assertTrue(state.is_repo)
        self.assertIn("alternates", state.blocked_reason)
        self.assertIn("could not be examined", state.blocked_reason)
        self.assertIs(state.status_inspected, False)
        self.assertIs(state.dirty_value(), None)
        self.assertIsNone(state.head, "nothing beyond the boundary check runs")

    def test_it_is_reported_as_unknown_git_metadata(self) -> None:
        with self._alternates_failure():
            report = self._preflight()
        self.assertEqual(report.errors, [])
        blocked = [f for f in report.findings if f.subject == "git-metadata"]
        self.assertEqual([f.status for f in blocked], ["unknown"])
        self.assertIs(report.repository["status_inspected"], False)
        self.assertIs(report.repository["dirty"], None)
        self.assertEqual(report.exit_code(), 3)
        self._assert_valid_outputs(report)

    def test_a_contradicting_reference_still_wins(self) -> None:
        with self._alternates_failure():
            report = self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[x](missing.md)\n")
        self.assertEqual(report.exit_code(), 1)

    def test_an_existing_alternates_file_is_still_blocked_for_its_own_reason(self) -> None:
        info = self.repo / ".git" / "objects" / "info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "alternates").write_text("", encoding="utf-8")
        state = gitinspect.inspect_repository(self.repo)
        self.assertIn("alternates may read objects", state.blocked_reason)


class NearbyFilesystemAccessFailures(_Base):
    """The same failure class one step away: evidence, references and input files."""

    def test_unreadable_evidence_file_is_unknown_not_a_traceback(self) -> None:
        write(self.repo, "ev.log", "evidence\n")
        digest = "0" * 64
        manifest = {"schema_version": 1, "evidence": [{"path": "ev.log", "sha256": digest}]}
        with failing_path_method("open", lambda p: p.name == "ev.log"):
            report = self._preflight(manifest)
        self.assertEqual(report.errors, [])
        evidence = [f for f in report.findings if f.category == "evidence"]
        self.assertEqual([f.status for f in evidence], ["unknown"])
        self.assertIn("cannot read file", evidence[0].message)
        self.assertEqual(report.exit_code(), 3)
        self._assert_valid_outputs(report)

    def test_unreadable_evidence_does_not_hide_a_contradiction(self) -> None:
        write(self.repo, "ev.log", "evidence\n")
        manifest = {"schema_version": 1, "evidence": [{"path": "ev.log", "sha256": "0" * 64},
                                                      {"path": "gone.log"}]}
        with failing_path_method("open", lambda p: p.name == "ev.log"):
            report = self._preflight(manifest)
        self.assertEqual(report.exit_code(), 1)

    def test_a_reference_that_cannot_be_examined_is_unknown(self) -> None:
        write(self.repo, "doc.md", "x\n")
        with failing_path_method("exists", lambda p: p.name == "doc.md"):
            report = self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[d](doc.md)\n")
        refs = [f for f in report.findings if f.category == "reference"]
        self.assertEqual([f.status for f in refs], ["unknown"])
        self.assertIn("could not be examined", refs[0].message)
        self.assertEqual(report.exit_code(), 3)
        self._assert_valid_outputs(report)

    def test_a_manifest_evidence_path_that_cannot_be_examined_is_unknown(self) -> None:
        write(self.repo, "ev.log", "evidence\n")
        manifest = {"schema_version": 1, "evidence": [{"path": "ev.log"}]}
        with failing_path_method("is_file", lambda p: p.name == "ev.log"):
            report = self._preflight(manifest)
        evidence = [f for f in report.findings if f.category == "evidence"]
        self.assertEqual([f.status for f in evidence], ["unknown"])
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_manifest_is_an_input_error(self) -> None:
        write(self.repo, "manifest.json", json.dumps({"schema_version": 1}))
        self._handoff()
        # SIF-DEV-010: the manifest is now read as bytes (to detect a byte-order mark or UTF-16). The injected
        # failure is applied to every reading method, so the test does not depend on which one the loader uses.
        with failing_path_method("read_text", lambda p: p.name == "manifest.json"),                 failing_path_method("read_bytes", lambda p: p.name == "manifest.json"),                 failing_path_method("open", lambda p: p.name == "manifest.json"):
            report = preflight.run_preflight(self.repo, "handoff.md", "manifest.json")
        self.assertEqual(report.exit_code(), 2)
        self.assertTrue(any("cannot read manifest" in e for e in report.errors))
        self._assert_valid_outputs(report)

    def test_unexaminable_handoff_is_an_input_error(self) -> None:
        self._handoff()
        with failing_path_method("is_file", lambda p: p.name == "handoff.md"):
            report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.exit_code(), 2)
        self.assertTrue(report.errors)
        self._assert_valid_outputs(report)

    def test_programming_errors_in_these_paths_are_not_suppressed(self) -> None:
        write(self.repo, "doc.md", "x\n")
        with failing_path_method("exists", lambda p: p.name == "doc.md", lambda p: RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[d](doc.md)\n")

    def test_missing_files_are_still_stale_not_unknown(self) -> None:
        report = self._preflight(handoff=f"Branch: main\nHEAD: {self.head}\n[d](nope.md)\n")
        refs = [f for f in report.findings if f.category == "reference"]
        self.assertEqual([f.status for f in refs], ["stale"])


def _cli(*args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run([sys.executable, "-m", "exetav", *args], capture_output=True, text=True, env=env,
                          stdin=subprocess.DEVNULL, timeout=120)


class _RealAccessBase(_Base):
    """Remove real access inside the synthetic repository. Restores it before the temp dir is removed."""

    def _deny(self, target: Path, *, directory: bool) -> None:
        raise NotImplementedError

    def _restore(self, target: Path) -> None:
        raise NotImplementedError

    def _remove_access(self, target: Path, *, directory: bool) -> None:
        self.addCleanup(self._restore, target)  # registered after tmp cleanup, so it runs first
        self._deny(target, directory=directory)

    def _require_effective(self, check) -> None:
        try:
            check()
        except PermissionError:
            return
        self.skipTest("this environment does not enforce the access restriction (for example running as root)")


@unittest.skipUnless(os.name == "posix", "POSIX permission bits")
@unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root bypasses permission bits")
class RealPosixPermissions(_RealAccessBase):
    def _deny(self, target: Path, *, directory: bool) -> None:
        target.chmod(0o000)

    def _restore(self, target: Path) -> None:
        target.chmod(0o755 if target.is_dir() or not target.exists() else 0o644)

    def test_unreadable_worktrees_directory(self) -> None:
        worktrees = self.repo / ".git" / "worktrees"
        self._remove_access(worktrees, directory=True)
        self._require_effective(lambda: list(worktrees.iterdir()))
        report = self._preflight()
        self.assertEqual(report.errors, [])
        data = self._assert_unknown_status(report)
        self.assertIs(data["repository"]["dirty"], None)
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_worktrees_directory_through_the_cli(self) -> None:
        worktrees = self.repo / ".git" / "worktrees"
        self._remove_access(worktrees, directory=True)
        self._require_effective(lambda: list(worktrees.iterdir()))
        self._handoff()
        proc = _cli("--project-root", str(self.repo), "--handoff", "handoff.md", "--format", "json")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIs(json.loads(proc.stdout)["repository"]["dirty"], None)

    def test_unreadable_entry_inside_worktrees(self) -> None:
        entry = self.repo / ".git" / "worktrees" / "one"
        entry.mkdir()
        self._remove_access(entry, directory=True)
        self._require_effective(lambda: list(entry.iterdir()))
        report = self._preflight()
        self.assertIs(report.repository["status_inspected"], False)
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_evidence_file(self) -> None:
        target = write(self.repo, "ev.log", "evidence\n")
        self._remove_access(target, directory=False)
        self._require_effective(lambda: target.read_bytes())
        report = self._preflight({"schema_version": 1, "evidence": [{"path": "ev.log", "sha256": "0" * 64}]})
        self.assertEqual([f.status for f in report.findings if f.category == "evidence"], ["unknown"])
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_manifest_file(self) -> None:
        target = write(self.repo, "manifest.json", json.dumps({"schema_version": 1}))
        self._remove_access(target, directory=False)
        self._require_effective(lambda: target.read_bytes())
        self._handoff()
        report = preflight.run_preflight(self.repo, "handoff.md", "manifest.json")
        self.assertEqual(report.exit_code(), 2)


@unittest.skipUnless(os.name == "nt" and __import__("shutil").which("icacls"), "Windows ACLs via icacls")
class RealWindowsAcl(_RealAccessBase):
    """An ACL deny entry for the current user, set on a path inside the synthetic repository only."""

    def _user(self) -> str:
        return os.environ.get("USERNAME", "")

    def _icacls(self, target: Path, *args: str) -> None:
        proc = subprocess.run(["icacls", str(target), *args], capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            self.skipTest(f"icacls could not change the ACL: {proc.stdout.strip()[:100]}")

    def _deny(self, target: Path, *, directory: bool) -> None:
        if not self._user():
            self.skipTest("no USERNAME in the environment")
        self._icacls(target, "/deny", f"{self._user()}:({'RD' if directory else 'R'})")

    def _restore(self, target: Path) -> None:
        if self._user() and target.exists():
            subprocess.run(["icacls", str(target), "/remove:d", self._user()], capture_output=True, text=True,
                           timeout=60)

    def test_unreadable_worktrees_directory(self) -> None:
        worktrees = self.repo / ".git" / "worktrees"
        self._remove_access(worktrees, directory=True)
        self._require_effective(lambda: list(worktrees.iterdir()))
        report = self._preflight()
        self.assertEqual(report.errors, [])
        data = self._assert_unknown_status(report)
        self.assertIs(data["repository"]["dirty"], None)
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_worktrees_directory_through_the_cli(self) -> None:
        worktrees = self.repo / ".git" / "worktrees"
        self._remove_access(worktrees, directory=True)
        self._require_effective(lambda: list(worktrees.iterdir()))
        self._handoff()
        proc = _cli("--project-root", str(self.repo), "--handoff", "handoff.md", "--format", "json")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIs(json.loads(proc.stdout)["repository"]["dirty"], None)

    def test_unreadable_evidence_file(self) -> None:
        target = write(self.repo, "ev.log", "evidence\n")
        self._remove_access(target, directory=False)
        self._require_effective(lambda: target.read_bytes())
        report = self._preflight({"schema_version": 1, "evidence": [{"path": "ev.log", "sha256": "0" * 64}]})
        self.assertEqual([f.status for f in report.findings if f.category == "evidence"], ["unknown"])
        self.assertEqual(report.exit_code(), 3)

    def test_unreadable_manifest_file(self) -> None:
        target = write(self.repo, "manifest.json", json.dumps({"schema_version": 1}))
        self._remove_access(target, directory=False)
        self._require_effective(lambda: target.read_bytes())
        self._handoff()
        report = preflight.run_preflight(self.repo, "handoff.md", "manifest.json")
        self.assertEqual(report.exit_code(), 2)


class SchemaStability(unittest.TestCase):
    def test_schema_versions_are_unchanged(self) -> None:
        self.assertEqual(report_module.SCHEMA_VERSION, 3)
        self.assertEqual(manifest_module.SUPPORTED_VERSION, 1)


if __name__ == "__main__":
    unittest.main()
