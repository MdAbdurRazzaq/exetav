"""EXE-DEV-006B: the `.git` pointer file is read with a bound, and is judged the way Git reads it.

The pointer belongs to the untrusted repository. Two properties are required of the pre-check that runs
before any Git command:

* reading it costs a bounded amount of memory, and a pointer over the bound is refused, never cut short;
* the target it judges is the target Git would follow: the whole content minus trailing line ends.

Synthetic repositories only.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tracemalloc
import unittest
from pathlib import Path
from unittest import mock

from helpers import can_symlink, git, make_repo, temp_dir, write

from exetav import cli, gitinspect

LIMIT = 64 * 1024  # stated here, not imported: a change of the bound must be a deliberate test change
PREFIX = b"gitdir: "


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(os.path.realpath(self._tmp.__enter__()))
        self.root = self.tmp / "root"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def pointer(self, content: bytes) -> Path:
        dotgit = self.root / ".git"
        dotgit.write_bytes(content)
        return dotgit

    def inspect_without_git(self, content: bytes) -> gitinspect.RepoState:
        """Inspect a pointer and assert that no Git command was run."""
        self.pointer(content)
        with mock.patch.object(gitinspect, "_run_git", side_effect=AssertionError("Git was run")) as run:
            state = gitinspect.inspect_repository(self.root)
        run.assert_not_called()
        self.assertIsNotNone(state.blocked_reason)
        self.assertIs(state.status_inspected, False)
        self.assertIsNone(state.dirty_value())
        return state


class BoundedReadTests(_Base):
    def test_large_pointer_is_not_loaded_into_memory(self) -> None:
        dotgit = self.pointer(PREFIX + b"meta\n" + b"A" * (16 * 1024 * 1024))
        tracemalloc.start()
        try:
            with self.assertRaises(gitinspect.GitError):
                gitinspect._metadata_location(dotgit)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 1024 * 1024)

    def test_pointer_over_the_limit_is_refused(self) -> None:
        # A valid first line followed by line ends: cutting it at the bound would yield a usable target.
        content = PREFIX + b"meta\n"
        state = self.inspect_without_git(content + b"\n" * (LIMIT + 1 - len(content)))
        self.assertIn(f"larger than {LIMIT} bytes", state.blocked_reason)

    def test_pointer_at_the_limit_is_read(self) -> None:
        content = PREFIX + b"meta"
        dotgit = self.pointer(content + b"\n" * (LIMIT - len(content)))
        self.assertEqual(gitinspect._metadata_location(dotgit), self.root / "meta")

    def test_long_target_is_parsed_whole(self) -> None:
        # Longer than the former 4096-byte window: the part past it decides where the target is.
        dotgit = self.pointer(PREFIX + b"inner" + b"/." * 2100 + b"/../../outside\n")
        self.assertEqual(gitinspect._metadata_location(dotgit), self.tmp / "outside")

    def test_long_target_leaving_the_root_is_blocked_before_git(self) -> None:
        state = self.inspect_without_git(PREFIX + b"inner" + b"/." * 2100 + b"/../../outside\n")
        self.assertIn("outside the project root", state.blocked_reason)


class MalformedPointerTests(_Base):
    def test_malformed_pointers_are_blocked_before_git(self) -> None:
        cases = {
            "empty file": b"",
            "no target": PREFIX,
            "only a line end": PREFIX + b"\r\n",
            "no space after the colon": b"gitdir:meta\n",
            "second line": PREFIX + b"meta\nmore\n",
            "blank line then text": PREFIX + b"meta\n\nmore",
            "carriage return inside": PREFIX + b"meta\rmore\n",
            "NUL byte": PREFIX + b"meta\0more\n",
            "byte-order mark": b"\xef\xbb\xbf" + PREFIX + b"meta\n",
        }
        for name, content in cases.items():
            with self.subTest(name):
                state = self.inspect_without_git(content)
                self.assertIn("could not be located safely", state.blocked_reason)


class LegitimatePointerTests(_Base):
    def test_line_endings_and_path_forms(self) -> None:
        absolute = os.fsencode(str(self.tmp / "elsewhere"))
        cases = {
            "LF": (PREFIX + b"meta\n", self.root / "meta"),
            "CRLF": (PREFIX + b"meta\r\n", self.root / "meta"),
            "no line end": (PREFIX + b"meta", self.root / "meta"),
            "repeated line ends": (PREFIX + b"meta\n\n", self.root / "meta"),
            "parent relative": (PREFIX + b"../elsewhere\n", self.tmp / "elsewhere"),
            "absolute": (PREFIX + absolute + b"\n", self.tmp / "elsewhere"),
            "spaces and non-ASCII": (PREFIX + "my meta \u00e9\u4e2d/x\n".encode("utf-8"),
                                     self.root / "my meta \u00e9\u4e2d" / "x"),
        }
        for name, (content, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(gitinspect._metadata_location(self.pointer(content)), expected)

    def test_real_linked_worktree(self) -> None:
        origin = make_repo(self.tmp / "origin")
        checkout = self.tmp / "linked \u00e9"
        git(origin, "worktree", "add", "-q", "-b", "side", str(checkout))
        blocked = gitinspect.inspect_repository(checkout)
        self.assertIn("outside the project root", blocked.blocked_reason)
        allowed = gitinspect.inspect_repository(checkout, allow_external_git_metadata=True)
        self.assertIsNone(allowed.blocked_reason)
        self.assertIs(allowed.status_inspected, True)
        self.assertEqual(allowed.branch, "side")

    def test_real_separate_git_dir_inside_root(self) -> None:
        git(self.root, "init", "-q", "-b", "main", "--separate-git-dir", str(self.root / "meta"))
        state = gitinspect.inspect_repository(self.root)
        self.assertIsNone(state.blocked_reason)
        self.assertIs(state.status_inspected, True)


@unittest.skipUnless(os.name == "posix", "names with line ends, trailing spaces or raw bytes are POSIX names")
class PosixExactTargetTests(_Base):
    """Git follows the exact name. A trimmed or re-encoded name must not be what the pre-check judges."""

    def setUp(self) -> None:
        super().setUp()
        if not can_symlink(self.tmp):
            self.skipTest("symlinks unavailable")
        self.outside = make_repo(self.tmp / "other") / ".git"

    def _link(self, name: str) -> None:
        (self.root / "meta").mkdir()  # the in-root decoy that a trimmed reading would find
        os.symlink(self.outside, self.root / name)

    def test_trailing_space_is_part_of_the_name(self) -> None:
        self._link("meta ")
        state = self.inspect_without_git(PREFIX + b"meta \n")
        self.assertIn("outside the project root", state.blocked_reason)

    def test_leading_space_is_part_of_the_name(self) -> None:
        self._link(" meta")
        state = self.inspect_without_git(PREFIX + b" meta\n")
        self.assertIn("outside the project root", state.blocked_reason)

    def test_undecodable_byte_is_part_of_the_name(self) -> None:
        name = os.fsdecode(b"meta\xff")
        try:
            self._link(name)
        except OSError:
            self.skipTest("file system refuses names that are not UTF-8")
        (self.root / "meta\ufffd").mkdir()
        state = self.inspect_without_git(PREFIX + b"meta\xff\n")
        self.assertIn("outside the project root", state.blocked_reason)
        # The reason carries the raw byte as a surrogate: both output formats must still render.
        write(self.root, "handoff.md", "Branch: main\n")
        for fmt in ("json", "markdown"):
            with self.subTest(fmt):
                buffer = io.BytesIO()
                out = io.TextIOWrapper(buffer, encoding="utf-8")
                with contextlib.redirect_stdout(out):
                    code = cli.main(["--project-root", str(self.root), "--handoff", "handoff.md",
                                     "--format", fmt])
                    out.flush()
                self.assertEqual(code, 3)
                if fmt == "json":
                    json.loads(buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
