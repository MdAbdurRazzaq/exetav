"""EXE-DEV-006F: a branch is verified only when the stated name is the current branch's name, exactly.

Synthetic repositories only.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from helpers import exclude_from_status, git, make_repo, temp_dir

from exetav import gitinspect, preflight, report as report_module

NBSP = "\u00a0"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.repo = make_repo(Path(self._tmp.__enter__()))
        exclude_from_status(self.repo, "handoff.md", "manifest.json")

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def run_with(self, handoff: str | bytes, *, expected_branch: str | None = None,
                 symbolic_ref: bytes | None = None) -> preflight.PreflightReport:
        data = handoff.encode("utf-8") if isinstance(handoff, str) else handoff
        (self.repo / "handoff.md").write_bytes(data)
        manifest = None
        if expected_branch is not None:
            manifest = Path("manifest.json")
            (self.repo / manifest).write_text(json.dumps(
                {"schema_version": 1, "repository": {"expected_branch": expected_branch}}), encoding="utf-8")
        real = gitinspect.run_bounded

        def fake(argv: list[str], **options: object) -> bytes:
            if symbolic_ref is not None and "symbolic-ref" in argv:
                return symbolic_ref
            return real(argv, **options)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            return preflight.run_preflight(self.repo, Path("handoff.md"), manifest)

    @staticmethod
    def statuses(result: preflight.PreflightReport) -> list[str]:
        return [f.status for f in result.findings if f.subject == "branch"]


class GitNameTests(_Base):
    def test_white_space_at_the_end_of_the_branch_is_kept(self) -> None:
        for suffix in (NBSP, "\u3000", "\u2003"):
            with self.subTest(suffix=ascii(suffix)):
                name = "topic" + suffix
                git(self.repo, "checkout", "-q", "-B", name)
                wrong = self.run_with("Branch: topic\n")
                self.assertEqual(wrong.repository["branch"], name)
                self.assertEqual(self.statuses(wrong), ["stale"])
                self.assertEqual(self.statuses(self.run_with(f"Branch: {name}\n")), ["verified_metadata"])
                self.assertEqual(self.statuses(self.run_with(f"Branch: `{name}`\n")), ["verified_metadata"])
                self.assertEqual(self.statuses(self.run_with("", expected_branch=name)), ["verified_metadata"])
                self.assertEqual(self.statuses(self.run_with("", expected_branch="topic")), ["stale"])

    def test_bytes_that_are_not_utf8_never_equal_a_replacement_character(self) -> None:
        raw = b"refs/heads/topic\xff\n"
        for handoff, expected in (("Branch: topic\ufffd\n", "stale"), (b"Branch: topic\xff\n", "unknown")):
            with self.subTest(handoff=ascii(handoff)):
                result = self.run_with(handoff, symbolic_ref=raw)
                self.assertEqual(result.repository["branch"], "topic\udcff")
                self.assertEqual(self.statuses(result), [expected])
                for text in (report_module.to_json(result), report_module.to_markdown(result)):
                    text.encode("utf-8")

    def test_undecodable_handoff_bytes_do_not_verify_a_literal_replacement_character(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "topic\ufffd")
        self.assertEqual(self.statuses(self.run_with(b"Branch: topic\xff\n")), ["unknown"])
        self.assertEqual(self.statuses(self.run_with("Branch: topic\ufffd\n")), ["verified_metadata"])

    def test_a_tag_with_the_same_name_does_not_change_the_branch_name(self) -> None:
        git(self.repo, "tag", "main")
        self.assertEqual(self.run_with("Branch: main\n").repository["branch"], "main")

    def test_head_on_a_ref_that_is_not_a_branch_verifies_nothing(self) -> None:
        git(self.repo, "tag", "release")
        git(self.repo, "symbolic-ref", "HEAD", "refs/tags/release")
        result = self.run_with("Branch: release\n")
        self.assertIsNone(result.repository["branch"])
        self.assertEqual(self.statuses(result), ["unknown"])

    def test_output_that_may_be_cut_short_gives_no_branch(self) -> None:
        for output in (b"", b"\n", b"refs/heads/main", b"refs/heads/\n"):
            with self.subTest(output=output):
                result = self.run_with("Branch: main\n", symbolic_ref=output)
                self.assertIsNone(result.repository["branch"])
                self.assertEqual(self.statuses(result), ["unknown"])


class StatedNameTests(_Base):
    def test_a_different_name_is_never_verified(self) -> None:
        for value in ("main" + NBSP, NBSP + "main", "main\u3000", "main'", '"main', "'main\"", "main`x",
                      "`main" + NBSP + "`", "`" + NBSP + "main`"):
            with self.subTest(value=ascii(value)):
                self.assertEqual(self.statuses(self.run_with(f"Branch: {value}\n")), ["stale"])

    def test_supported_forms_still_verify(self) -> None:
        for line in ("Branch: main", "Branch:main", "Branch:\tmain\t", "Branch: main  (current)", "Branch: 'main'",
                     'Branch: "main"', "Branch: `main`", "Branch: ` main `", "**Branch:** main", "- Branch: main",
                     "> Branch: `main` and more"):
            with self.subTest(line=line):
                self.assertEqual(self.statuses(self.run_with(line + "\n")), ["verified_metadata"])

    def test_revision_values_are_read_as_before(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        result = self.run_with(f"HEAD:{NBSP}{head}{NBSP}(current)\n")
        self.assertEqual([f.status for f in result.findings if f.subject == "head"], ["verified_metadata"])


if __name__ == "__main__":
    unittest.main()
