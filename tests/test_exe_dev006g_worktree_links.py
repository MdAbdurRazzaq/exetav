"""EXE-DEV-006G: `git status` must not be led outside the project root by the working tree or the `.git` file.

Git for Windows walks into a junction as if it were a directory, so outside file names reached the report.
Such a tree is now reported as not inspected, never filtered. A symbolic link is listed, not followed, and
stays ordinary content. Junction tests run everywhere: outside Windows a symbolic link stands in for the
junction through a patched predicate. Synthetic repositories only.
"""

from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import can_symlink, git, make_repo, temp_dir, write

from exetav import gitinspect, preflight
from exetav.report import to_json


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(os.path.realpath(self._tmp.__enter__()))
        self.repo = make_repo(self.tmp, {"README.md": "synthetic\n", "sub/kept.txt": "kept\n"})
        self.outside = self.tmp / "outside"
        write(self.outside, "external-name.txt", "x\n")

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def junction(self, target: Path, link: Path) -> None:
        """A junction on Windows. Elsewhere a symbolic link that the check is told to treat as one."""
        link.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
            return
        os.symlink(target, link, target_is_directory=True)
        for name, value in (("_CHECK_WORKTREE", True), ("_is_traversed", lambda entry: entry.is_symlink())):
            patcher = mock.patch.object(gitinspect, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def inspect(self, **kwargs: bool) -> tuple[gitinspect.RepoState, list[list[str]]]:
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv: list[str], **options: object) -> bytes:
            argvs.append(argv)
            return real(argv, **options)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            return gitinspect.inspect_repository(self.repo, **kwargs), argvs

    def assert_not_inspected(self, expected: str = "outside the project root", **kwargs: bool) -> None:
        state, argvs = self.inspect(**kwargs)
        self.assertFalse([a for a in argvs if "status" in a], "status must not run")
        self.assertIs(state.status_inspected, False)
        self.assertIsNone(state.dirty)
        self.assertIsNone(state.dirty_value())
        self.assertEqual(state.changed_files, [])
        self.assertIn(expected, state.status_skip_reason or "")
        self.assertEqual(state.branch, "main")

    def assert_inspected(self, **kwargs: bool) -> list[str]:
        state, _ = self.inspect(**kwargs)
        self.assertIs(state.status_inspected, True, state.notes)
        return [f.path for f in state.changed_files]


class WorkingTreeJunctionTests(_Base):
    def test_untracked_junction_that_leaves_the_root(self) -> None:
        self.junction(self.outside, self.repo / "linked")
        self.assert_not_inspected()

    def test_tracked_directory_replaced_by_a_junction(self) -> None:
        shutil.rmtree(self.repo / "sub")
        self.junction(self.outside, self.repo / "sub")
        self.assert_not_inspected()

    def test_deep_and_ignored_junctions(self) -> None:
        write(self.repo, ".gitignore", "ignored/\n")
        for relative in ("a/b/c/linked", "ignored/linked"):
            with self.subTest(relative):
                link = self.repo / relative
                self.junction(self.outside, link)
                self.assert_not_inspected()
                os.rmdir(link) if os.name == "nt" else link.unlink()

    def test_dangling_junction_that_points_outside(self) -> None:
        gone = self.tmp / "gone"
        gone.mkdir()
        self.junction(gone, self.repo / "linked")
        gone.rmdir()
        self.assert_not_inspected()

    def test_external_metadata_approval_does_not_cover_project_content(self) -> None:
        self.junction(self.outside, self.repo / "linked")
        self.assert_not_inspected(allow_external_git_metadata=True)

    def test_report_names_nothing_outside_and_is_not_clean(self) -> None:
        self.junction(self.outside, self.repo / "linked")
        head = git(self.repo, "rev-parse", "HEAD")
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {str(head).strip()}\n")
        report = preflight.run_preflight(self.repo, "handoff.md", None)
        self.assertNotIn("external-name", to_json(report))
        self.assertIsNone(report.repository["dirty"])
        self.assertEqual([f.status for f in report.findings if f.subject == "working-tree"], ["unknown"])
        self.assertEqual(report.exit_code(), 3)

    def test_junction_that_stays_inside_the_root_is_inspected(self) -> None:
        self.junction(self.repo / "sub", self.repo / "again")
        self.assertIn("again/kept.txt" if os.name == "nt" else "again", self.assert_inspected())

    def test_junction_back_to_an_ancestor_terminates(self) -> None:
        self.junction(self.repo, self.repo / "sub" / "loop")
        state, _ = self.inspect()
        self.assertIsNone(state.blocked_reason)

    def test_more_entries_than_the_bound_is_not_inspected(self) -> None:
        with mock.patch.object(gitinspect, "_CHECK_WORKTREE", True, create=True):
            with mock.patch.object(gitinspect, "MAX_WORKTREE_ENTRIES", 1, create=True):
                self.assert_not_inspected("more than 1 entries")

    def test_unlistable_directory_is_not_inspected(self) -> None:
        real = os.scandir

        def deny(path: object = "."):
            if Path(os.fspath(path)).name == "sub":
                raise PermissionError(13, "Permission denied")
            return real(path)

        with mock.patch.object(gitinspect, "_CHECK_WORKTREE", True, create=True):
            with mock.patch.object(gitinspect.os, "scandir", side_effect=deny):
                self.assert_not_inspected("Permission denied")


class OrdinaryContentTests(_Base):
    def test_clean_tree_is_still_clean(self) -> None:
        self.assertEqual(self.assert_inspected(), [])

    def test_symbolic_link_to_an_outside_directory_is_listed_not_followed(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("symbolic links cannot be created here")
        os.symlink(self.outside, self.repo / "linked", target_is_directory=True)
        self.assertEqual(self.assert_inspected(), ["linked"])

    def test_approved_external_git_directory_behind_a_junction(self) -> None:
        external = self.tmp / "metadata"
        shutil.move(str(self.repo / ".git"), str(external))
        self.junction(external, self.repo / ".git")
        state, _ = self.inspect()
        self.assertIsNotNone(state.blocked_reason)
        state, _ = self.inspect(allow_external_git_metadata=True)
        self.assertIs(state.status_inspected, True, state.notes)


class PointerFileTests(_Base):
    """The `.git` file itself must be inside the root before it is opened."""

    def inspect_without_reading_the_pointer(self) -> gitinspect.RepoState:
        with mock.patch.object(gitinspect, "_read_gitfile_target",
                               side_effect=AssertionError("the pointer file was opened")):
            state, argvs = self.inspect()
        self.assertEqual(argvs, [])
        self.assertIn("outside the project root", state.blocked_reason)
        return state

    def separate_pointer(self, where: Path) -> None:
        """A `.git` pointer to in-root metadata, itself a symbolic link to a file at `where`."""
        shutil.move(str(self.repo / ".git"), str(self.repo / "metadata"))
        where.write_text(f"gitdir: {(self.repo / 'metadata').as_posix()}\n", encoding="utf-8", newline="\n")
        os.symlink(where, self.repo / ".git")

    def test_pointer_file_that_resolves_outside_is_not_opened(self) -> None:
        dotgit = self.repo / ".git"
        shutil.move(str(dotgit), str(self.repo / "metadata"))
        write(self.repo, ".git", "gitdir: metadata\n")
        real = gitinspect._real
        outside = self.outside / "pointer"
        with mock.patch.object(gitinspect, "_real",
                               side_effect=lambda p: outside if Path(p) == dotgit else real(p)):
            self.inspect_without_reading_the_pointer()

    def test_symbolic_link_pointer_to_an_outside_file(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("symbolic links cannot be created here")
        self.separate_pointer(self.outside / "pointer")
        self.inspect_without_reading_the_pointer()
        state, _ = self.inspect(allow_external_git_metadata=True)
        self.assertIsNone(state.blocked_reason)
        self.assertEqual(state.branch, "main")

    def test_symbolic_link_pointer_that_stays_inside(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("symbolic links cannot be created here")
        self.separate_pointer(self.repo / "pointer")
        state, _ = self.inspect()
        self.assertIsNone(state.blocked_reason)
        self.assertEqual(state.branch, "main")


if __name__ == "__main__":
    unittest.main()
