"""EXE-DEV-006E: a link inside the Git directory must not lead Git outside the project root.

Symbolic links, and on Windows junctions, are followed by Git wherever they sit in its metadata. Without
approval every one has to end inside the project root, or no Git command runs. Synthetic repositories only.
"""

from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import can_symlink, git, make_repo, temp_dir, write

from exetav import gitinspect, preflight


def link_dir(target: Path, link: Path) -> None:
    """A directory redirection that needs no privilege: a junction on Windows, a symbolic link elsewhere."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(os.path.realpath(self._tmp.__enter__()))
        self.repo = make_repo(self.tmp)
        self.dotgit = self.repo / ".git"

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def move_and_link(self, relative: str, parent: Path | None = None) -> Path:
        """Move `.git/<relative>` to `parent` (default: outside the root) and link it back."""
        source = self.dotgit / relative
        source.mkdir(parents=True, exist_ok=True)
        target = (parent or self.tmp / "outside") / relative.replace("/", "-")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        link_dir(target, source)
        return target

    def inspect(self, **kwargs: bool) -> tuple[gitinspect.RepoState, list[list[str]]]:
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv: list[str], **options: object) -> bytes:
            argvs.append(argv)
            return real(argv, **options)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            return gitinspect.inspect_repository(self.repo, **kwargs), argvs

    def assert_blocked_before_git(self, expected: str = "outside the project root") -> None:
        state, argvs = self.inspect()
        self.assertEqual(argvs, [])
        self.assertIsNotNone(state.blocked_reason)
        self.assertIn(expected, state.blocked_reason)
        self.assertIsNone(state.head)
        self.assertIsNone(state.branch)
        self.assertIs(state.status_inspected, False)

    def assert_inspected(self, **kwargs: bool) -> gitinspect.RepoState:
        state, _ = self.inspect(**kwargs)
        self.assertIsNone(state.blocked_reason)
        self.assertIs(state.status_inspected, True, state.notes)
        return state


class ExternalRedirectionTests(_Base):
    def test_directory_links_that_leave_the_root_are_blocked(self) -> None:
        for relative in ("objects", "refs", "refs/heads", "objects/pack", "info", "logs", "worktrees"):
            with self.subTest(relative):
                self.tearDown()
                self.setUp()
                self.move_and_link(relative)
                self.assert_blocked_before_git()

    def test_link_reached_through_an_internal_link_is_blocked(self) -> None:
        store = self.move_and_link("objects", self.repo / "store")
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        link_dir(outside, store / "zz")
        self.assert_blocked_before_git()

    def test_link_inside_a_common_directory_within_the_root_is_blocked(self) -> None:
        meta = self.repo / "meta"
        shutil.move(str(self.dotgit), str(meta))
        entry = self.repo / "entry"
        entry.mkdir()
        shutil.copy(meta / "HEAD", entry / "HEAD")
        write(entry, "commondir", "../meta\n")
        write(self.repo, ".git", "gitdir: entry\n")
        outside = self.tmp / "objects-outside"
        shutil.move(str(meta / "objects"), str(outside))
        link_dir(outside, meta / "objects")
        self.assert_blocked_before_git()

    def test_external_common_directory_is_blocked_before_git(self) -> None:
        outside = self.tmp / "common"
        shutil.copytree(self.dotgit, outside)
        write(self.dotgit, "commondir", str(outside) + "\n")
        self.assert_blocked_before_git("common directory lies outside the project root")

    def test_file_links_that_leave_the_root_are_blocked(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("file symbolic links unavailable")
        git(self.repo, "pack-refs", "--all")
        for relative in ("HEAD", "config", "index", "packed-refs"):
            with self.subTest(relative):
                source = self.dotgit / relative
                outside = self.tmp / f"file-{relative}"
                shutil.move(str(source), str(outside))
                os.symlink(outside, source)
                self.assert_blocked_before_git()
                source.unlink()
                shutil.move(str(outside), str(source))

    def test_dangling_link_that_points_outside_is_blocked(self) -> None:
        target = self.move_and_link("logs")
        shutil.rmtree(target)
        self.assert_blocked_before_git()

    def test_verdict_is_unknown_and_exit_three(self) -> None:
        write(self.repo, "handoff.md", "Branch: main\n")
        self.move_and_link("objects")
        report = preflight.run_preflight(self.repo, Path("handoff.md"))
        self.assertEqual(report.exit_code(), 3)
        self.assertEqual([f.status for f in report.findings if f.subject == "git-metadata"], ["unknown"])
        self.assertFalse([f for f in report.findings if f.status == "verified_metadata"])


class FailClosedTests(_Base):
    def test_more_entries_than_the_limit_is_blocked(self) -> None:
        with mock.patch.object(gitinspect, "MAX_METADATA_ENTRIES", 3, create=True):
            self.assert_blocked_before_git("more than 3 entries")

    def test_directory_that_cannot_be_listed_is_blocked(self) -> None:
        real = os.scandir

        def deny(path: object):
            if Path(os.fspath(path)).name == "objects":
                raise PermissionError(13, "Permission denied")
            return real(path)

        with mock.patch.object(gitinspect.os, "scandir", side_effect=deny):
            self.assert_blocked_before_git("Permission denied")

    def test_unlistable_worktrees_is_left_to_the_configuration_audit(self) -> None:
        (self.dotgit / "worktrees").mkdir()

        def deny(real):
            def listing(path: object = "."):
                if Path(os.fspath(path)).name == "worktrees":
                    raise PermissionError(13, "Permission denied")
                return real(path)

            return listing

        # `Path.iterdir`, used by the audit, lists through `os.listdir` up to 3.12 and `os.scandir` from 3.13.
        with mock.patch.object(gitinspect.os, "scandir", side_effect=deny(os.scandir)):
            with mock.patch.object(gitinspect.os, "listdir", side_effect=deny(os.listdir)):
                state, argvs = self.inspect()
        self.assertIsNone(state.blocked_reason)
        self.assertEqual(state.branch, "main")
        self.assertIs(state.status_inspected, False)
        self.assertIn("could not be audited", state.status_skip_reason)
        self.assertFalse([a for a in argvs if "status" in a])

    def test_link_back_to_an_ancestor_terminates(self) -> None:
        link_dir(self.dotgit, self.dotgit / "refs" / "loop")
        state, _ = self.inspect()
        self.assertIsNone(state.blocked_reason)


class LegitimateAndApprovedTests(_Base):
    def test_links_that_stay_inside_the_root_are_inspected(self) -> None:
        self.move_and_link("objects", self.repo / "store")
        self.move_and_link("refs", self.repo / "store")
        self.assert_inspected()

    def test_directories_git_does_not_read_here_may_be_shared(self) -> None:
        for relative in ("hooks", "lfs"):
            with self.subTest(relative):
                self.move_and_link(relative)
                self.assert_inspected()

    def test_the_same_names_deeper_down_are_checked(self) -> None:
        self.move_and_link("refs/hooks")
        self.assert_blocked_before_git()

    def test_approval_permits_external_metadata(self) -> None:
        self.move_and_link("objects")
        self.move_and_link("refs")
        state = self.assert_inspected(allow_external_git_metadata=True)
        self.assertEqual(state.branch, "main")

    def test_approval_does_not_relax_the_configuration_audit(self) -> None:
        self.move_and_link("objects")
        git(self.repo, "config", "filter.x.clean", "cat")
        state, argvs = self.inspect(allow_external_git_metadata=True)
        self.assertIs(state.status_inspected, False)
        self.assertIn("filter.x.clean", state.status_skip_reason)
        self.assertFalse([a for a in argvs if "status" in a])


if __name__ == "__main__":
    unittest.main()
