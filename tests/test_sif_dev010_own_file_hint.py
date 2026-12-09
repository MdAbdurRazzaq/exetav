"""SIF-DEV-010: the working-tree finding says when the handoff or manifest is itself the uncommitted change.

Every first run on a new handoff reported `working-tree: 1 changed or untracked path(s): ??:handoff.md` and exit 3,
with only "review them". Nothing told the author that the file they had just written was the cause, or what to do.
Only the `suggestion` text changes. No status, category, count, exit code or JSON key changes.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import preflight

HINT = "git/info/exclude"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        self.head = head_of(self.repo)
        self.text = f"Branch: main\nHEAD: {self.head[:7]}\n"

    def _tree(self, report):
        found = [f for f in report.findings if f.subject == "working-tree"]
        self.assertEqual(len(found), 1)
        return found[0]


class OwnFileHint(_Base):
    def test_untracked_handoff_gets_the_hint(self) -> None:
        write(self.repo, "handoff.md", self.text)
        report = preflight.run_preflight(self.repo, "handoff.md")
        finding = self._tree(report)
        self.assertIn("??:handoff.md", finding.message)
        self.assertIn("handoff or manifest itself", finding.suggestion)
        self.assertIn(HINT, finding.suggestion)
        self.assertEqual(finding.status, "unknown")
        self.assertEqual(report.exit_code(), 3)

    def test_untracked_manifest_gets_the_hint(self) -> None:
        exclude_from_status(self.repo, "handoff.md")
        write(self.repo, "handoff.md", self.text)
        write(self.repo, "manifest.json", '{"schema_version": 1}')
        report = preflight.run_preflight(self.repo, "handoff.md", "manifest.json")
        self.assertIn(HINT, self._tree(report).suggestion)

    def test_handoff_in_a_subfolder_gets_the_hint(self) -> None:
        write(self.repo, "notes/handoff.md", self.text)
        report = preflight.run_preflight(self.repo, "notes/handoff.md")
        self.assertIn(HINT, self._tree(report).suggestion)

    def test_other_changes_keep_the_original_text(self) -> None:
        exclude_from_status(self.repo, "handoff.md")
        write(self.repo, "handoff.md", self.text)
        write(self.repo, "scratch.txt", "x\n")
        finding = self._tree(preflight.run_preflight(self.repo, "handoff.md"))
        self.assertEqual(finding.suggestion, "Uncommitted changes are not covered by the recorded revision; review them.")

    def test_other_changes_beside_the_handoff_get_both_sentences(self) -> None:
        write(self.repo, "handoff.md", self.text)
        write(self.repo, "scratch.txt", "x\n")
        finding = self._tree(preflight.run_preflight(self.repo, "handoff.md"))
        self.assertTrue(finding.suggestion.startswith("Uncommitted changes are not covered"))
        self.assertIn(HINT, finding.suggestion)

    def test_clean_tree_has_no_working_tree_finding(self) -> None:
        exclude_from_status(self.repo, "handoff.md")
        write(self.repo, "handoff.md", self.text)
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual([f for f in report.findings if f.subject == "working-tree"], [])
        self.assertEqual(report.exit_code(), 0)

    def test_a_tracked_modified_handoff_keeps_the_original_text(self) -> None:
        # `.git/info/exclude` does not affect a tracked file, so the hint would be wrong here.
        write(self.repo, "handoff.md", self.text)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "handoff")
        write(self.repo, "handoff.md", self.text + "more\n")
        finding = self._tree(preflight.run_preflight(self.repo, "handoff.md"))
        self.assertIn("M:handoff.md", finding.message)
        self.assertEqual(finding.suggestion, "Uncommitted changes are not covered by the recorded revision; review them.")


if __name__ == "__main__":
    unittest.main()
