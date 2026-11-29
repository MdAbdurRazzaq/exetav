"""TRC-022C: expected Git metadata-discovery failures must not escape as tracebacks.

`rev-parse --absolute-git-dir` and `rev-parse --git-common-dir` are run after `--show-toplevel`
has succeeded. If Git fails, times out or overflows on either one, the trust boundary cannot be
confirmed. Inspection must then stop (no HEAD, branch, config audit or status), the report must say
so with an explicit `unknown` finding, and the working-tree state must stay unknown
(`status_inspected` false, `dirty` null).

Failures are injected at `run_bounded`, the single Git chokepoint, so the production
`_run_git` error wrapping is exercised. Synthetic repositories only.

Boundaries these tests also protect:
    * only `GitError` is an expected failure; other exceptions are programming errors and propagate;
    * input errors (exit 2) and independent contradictions (exit 1) keep their precedence;
    * a metadata failure never produces exit 0 or a clean working-tree claim.
"""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from siftelo import cli, gitinspect, preflight
from siftelo.report import to_json, to_markdown

STOPPED_AFTER_METADATA = ("--verify", "symbolic-ref", "config", "status")
FAILURES = ("exited with 128", "command timed out after 10s", "output exceeded 262144 bytes",
            "git executable not found on PATH")


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, {"docs/a.md": "a\n"}, branch="main")
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {head_of(self.repo)}\n")
        exclude_from_status(self.repo, "handoff.md")

    def _inject(self, token: str, reason: str):
        """Patch `run_bounded` so a Git call whose argv contains `token` fails; record every argv."""
        real = gitinspect.run_bounded
        self.argvs: list[list[str]] = []

        def maybe_fail(argv, **kwargs):
            self.argvs.append(list(argv))
            if token in argv:
                raise gitinspect.GitError(reason)
            return real(argv, **kwargs)

        return mock.patch.object(gitinspect, "run_bounded", side_effect=maybe_fail)

    def _ran(self, token: str) -> bool:
        return any(token in argv for argv in self.argvs)


class MetadataFailureIsUnknown(_Base):
    def _assert_stopped_unknown(self, report: preflight.PreflightReport, failed_key: str) -> None:
        self.assertEqual(report.errors, [])
        repo = report.repository
        self.assertIs(repo["is_repo"], True)
        self.assertIs(repo["status_inspected"], False)
        self.assertIs(repo["dirty"], None)
        self.assertEqual(repo["changed_files"], [])
        self.assertIsNone(repo["head"])
        self.assertIsNone(repo["branch"])
        self.assertTrue(repo["blocked_reason"], "the report must carry an explicit reason")
        self.assertIn(failed_key, repo["blocked_reason"])
        unknown = [f for f in report.findings if f.status == "unknown" and f.category == "repository"]
        self.assertIn("git-metadata", [f.subject for f in unknown])
        # Nothing after the failed call may have run: no HEAD, branch, config audit or status.
        for later in STOPPED_AFTER_METADATA:
            self.assertFalse(self._ran(later), f"{later!r} ran after a metadata failure")
        # No revision claim of any kind is made against an unconfirmed repository.
        self.assertFalse([f for f in report.findings if f.subject in ("head", "branch")])
        self.assertEqual(report.exit_code(), 3)
        self.assertEqual(report.readiness()["outcome"], "review_required")

    def test_absolute_git_dir_failure(self) -> None:
        for reason in FAILURES:
            with self.subTest(reason=reason), self._inject("--absolute-git-dir", reason):
                report = preflight.run_preflight(self.repo, "handoff.md")
                self._assert_stopped_unknown(report, "absolute_git_dir")
                self.assertFalse(self._ran("--git-common-dir"), "common dir queried after git dir failed")
                self.assertIn(reason, report.repository["blocked_reason"])

    def test_git_common_dir_failure(self) -> None:
        for reason in FAILURES:
            with self.subTest(reason=reason), self._inject("--git-common-dir", reason):
                report = preflight.run_preflight(self.repo, "handoff.md")
                self._assert_stopped_unknown(report, "git_common_dir")
                self.assertIn(reason, report.repository["blocked_reason"])

    def test_empty_output_is_a_failure_not_the_current_directory(self) -> None:
        # An empty path would otherwise resolve to the process working directory.
        real = gitinspect.run_bounded

        def empty_for_git_dir(argv, **kwargs):
            return b"\n" if "--absolute-git-dir" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=empty_for_git_dir):
            repo = gitinspect.inspect_repository(self.repo)
        self.assertIsNone(repo.git_dir)
        self.assertTrue(repo.blocked_reason)
        self.assertIs(repo.status_inspected, False)
        self.assertIsNone(repo.dirty_value())

    def test_partial_metadata_is_not_reported(self) -> None:
        with self._inject("--git-common-dir", "exited with 128"):
            repo = gitinspect.inspect_repository(self.repo)
        self.assertIsNone(repo.git_dir)
        self.assertIsNone(repo.common_dir)
        self.assertIsNone(repo.head)

    def test_no_uncaught_exception_through_the_cli_in_both_formats(self) -> None:
        for token in ("--absolute-git-dir", "--git-common-dir"):
            for fmt in ("json", "markdown"):
                with self.subTest(token=token, fmt=fmt), self._inject(token, "exited with 128"):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        code = cli.main(["--project-root", str(self.repo), "--handoff", "handoff.md",
                                         "--format", fmt])
                    self.assertEqual(code, 3)
                    if fmt == "json":
                        data = json.loads(out.getvalue())
                        self.assertIs(data["repository"]["dirty"], None)
                        self.assertIs(data["repository"]["status_inspected"], False)
                        self.assertEqual(data["exit_code"], 3)
                        self.assertIs(data["readiness"]["verified_readiness"], False)
                    else:
                        text = out.getvalue()
                        self.assertRegex(text, r"(?m)^- Working tree dirty: unknown\b")
                        self.assertNotRegex(text, r"(?m)^- Working tree dirty: no\b")
                        self.assertIn("Working tree status inspected: no", text)
                        self.assertIn("git-metadata", text)

    def test_output_is_deterministic(self) -> None:
        outputs = []
        for _ in range(2):
            with self._inject("--git-common-dir", "exited with 128"):
                report = preflight.run_preflight(self.repo, "handoff.md")
            outputs.append((to_json(report), to_markdown(report)))
        self.assertEqual(outputs[0], outputs[1])

    def test_no_failure_means_no_change(self) -> None:
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertIs(report.repository["status_inspected"], True)
        self.assertIs(report.repository["dirty"], False)
        self.assertEqual(report.exit_code(), 0)


class PrecedenceIsPreserved(_Base):
    def test_independent_contradiction_still_exits_1(self) -> None:
        write(self.repo, "handoff.md",
              f"Branch: main\nHEAD: {head_of(self.repo)}\nSee [gone](docs/missing.md)\n")
        with self._inject("--absolute-git-dir", "exited with 128"):
            report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(report.readiness()["outcome"], "contradiction_found")
        self.assertIs(report.repository["dirty"], None)
        self.assertIs(report.repository["status_inspected"], False)

    def test_input_error_still_exits_2_without_running_git(self) -> None:
        with self._inject("--absolute-git-dir", "exited with 128"):
            report = preflight.run_preflight(self.repo, "no-such-handoff.md")
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual(report.repository, {})
        self.assertEqual(self.argvs, [])


class ProgrammingErrorsStillPropagate(_Base):
    def test_non_git_errors_are_not_suppressed(self) -> None:
        real = gitinspect._run_git

        for exc in (ValueError("bug"), RuntimeError("bug"), KeyError("bug"), OSError("disk")):
            for key in ("absolute_git_dir", "git_common_dir"):
                def boom(cwd, k, _key=key, _exc=exc):
                    if k == _key:
                        raise _exc
                    return real(cwd, k)

                with self.subTest(exc=type(exc).__name__, key=key):
                    with mock.patch.object(gitinspect, "_run_git", side_effect=boom):
                        with self.assertRaises(type(exc)):
                            gitinspect.inspect_repository(self.repo)


class TrustBoundaryUnchanged(_Base):
    def test_toplevel_failure_keeps_its_existing_meaning(self) -> None:
        with self._inject("--show-toplevel", "exited with 128"):
            report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertIs(report.repository["is_repo"], False)
        self.assertEqual(report.exit_code(), 3)
        self.assertIs(report.repository["dirty"], None)

    def test_successful_metadata_for_ordinary_repo_still_inspects_status(self) -> None:
        state = gitinspect.inspect_repository(self.repo)
        self.assertTrue(state.git_dir and state.common_dir)
        self.assertIs(state.status_inspected, True)


if __name__ == "__main__":
    unittest.main()
