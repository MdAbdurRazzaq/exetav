"""EXE-DEV-006C: a path reported by Git is judged exactly, or inspection stops.

Git writes one path and one line end. Only that line end is removed: white space is part of a name.
Synthetic repositories only.
"""

from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import git, make_repo, temp_dir

from exetav import gitinspect

# Characters that are valid at the end of a name and that `str.strip()` removes.
# Windows does not create the ASCII ones through ordinary paths.
SUFFIXES = ["\u00a0", "\u3000"] + ([" ", "\t"] if os.name == "posix" else [])

# Commands that must not run once the boundary is in doubt.
_AFTER_BOUNDARY = ("HEAD", "symbolic-ref", "config", "status")


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(os.path.realpath(self._tmp.__enter__()))

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def inspect(self, root: Path, *, fake: tuple[str, bytes] | None = None,
                **kwargs: bool) -> tuple[gitinspect.RepoState, list[list[str]]]:
        """Inspect `root`, recording every Git argv. `fake` = (argument, output) replaces one command's output."""
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv: list[str], **options: object) -> bytes:
            argvs.append(argv)
            if fake is not None and fake[0] in argv:
                return fake[1]
            return real(argv, **options)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            return gitinspect.inspect_repository(root, **kwargs), argvs

    def assert_stopped(self, state: gitinspect.RepoState, argvs: list[list[str]]) -> None:
        self.assertIsNotNone(state.blocked_reason)
        self.assertIsNone(state.head)
        self.assertIsNone(state.branch)
        self.assertIs(state.status_inspected, False)
        self.assertIsNone(state.dirty_value())
        self.assertEqual([a for a in argvs if any(t in a for t in _AFTER_BOUNDARY)], [])


class TrimmedPathBypassTests(_Base):
    def _layout(self, suffix: str) -> tuple[Path, Path]:
        """A repository whose common directory is a sibling named like the root plus `suffix`."""
        base = self.tmp / f"case-{ord(suffix):x}"
        base.mkdir()
        root = make_repo(base)
        external = base / (root.name + suffix)
        shutil.copytree(root / ".git", external)
        (root / ".git" / "commondir").write_bytes(os.fsencode(str(external)) + b"\n")
        return root, external

    def test_external_common_directory_is_blocked(self) -> None:
        for suffix in SUFFIXES:
            with self.subTest(suffix=ascii(suffix)):
                root, external = self._layout(suffix)
                state, argvs = self.inspect(root)
                self.assert_stopped(state, argvs)
                self.assertIn("common directory lies outside", state.blocked_reason)
                self.assertEqual(state.common_dir, str(external))

    def test_approved_external_common_directory_is_still_inspected(self) -> None:
        root, external = self._layout("\u00a0")
        state, _ = self.inspect(root, allow_external_git_metadata=True)
        self.assertIsNone(state.blocked_reason)
        self.assertIs(state.status_inspected, True)
        self.assertEqual(state.common_dir, str(external))

    def test_root_whose_name_ends_in_white_space_is_inspected(self) -> None:
        for suffix in SUFFIXES:
            with self.subTest(suffix=ascii(suffix)):
                made = make_repo(self.tmp / f"r{ord(suffix):x}")
                root = made.rename(made.parent / (made.name + suffix))
                state, _ = self.inspect(root)
                self.assertIsNone(state.blocked_reason)
                self.assertEqual(state.root, str(root))
                self.assertIs(state.status_inspected, True)

    @unittest.skipUnless(os.name == "posix", "a line end inside a name is a POSIX name")
    def test_line_end_inside_a_name_is_kept(self) -> None:
        made = make_repo(self.tmp / "nl")
        root = made.rename(made.parent / "two\nlines")
        state, _ = self.inspect(root)
        self.assertIsNone(state.blocked_reason)
        self.assertIs(state.status_inspected, True)


class InvalidReportedPathTests(_Base):
    def test_invalid_output_stops_inspection(self) -> None:
        root = make_repo(self.tmp)
        inside = os.fsencode(str(root / ".git"))
        outputs = {"empty": b"", "only a line end": b"\n", "no line end": inside, "NUL byte": inside + b"\0x\n"}
        for argument in ("--show-toplevel", "--absolute-git-dir", "--git-common-dir"):
            for name, output in outputs.items():
                with self.subTest(argument=argument, output=name):
                    state, argvs = self.inspect(root, fake=(argument, output))
                    self.assertIs(state.is_repo, True)
                    self.assert_stopped(state, argvs)

    def test_bytes_that_are_not_utf8_are_not_replaced(self) -> None:
        # POSIX keeps the byte, so the path is judged as external; Windows cannot decode it. Both stop.
        root = make_repo(self.tmp)
        (root / ("meta\ufffd")).mkdir()
        output = os.fsencode(str(self.tmp)) + b"/outside\xff\n"
        state, argvs = self.inspect(root, fake=("--git-common-dir", output))
        self.assert_stopped(state, argvs)
        if state.common_dir is not None:
            self.assertNotIn("\ufffd", state.common_dir)


if __name__ == "__main__":
    unittest.main()
