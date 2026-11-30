"""TRC-024C stage 1: report wording for current-state assertions, and historical/current examples.

Synthetic repositories only. No status, category, exit code or schema version changes here; these tests pin
the reworded messages and the representative behaviour the independent review reproduced.
"""

from __future__ import annotations

import json
import unittest

from helpers import (exclude_from_status, head_of, make_repo, temp_dir, write)
from siftelo import preflight, report as report_module


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        from pathlib import Path
        self.repo = make_repo(Path(self._tmp.name))
        write(self.repo, "a.txt", "second\n")
        from helpers import git
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "second")
        self.cur = head_of(self.repo)
        self.old = git_rev(self.repo, "HEAD~1")
        exclude_from_status(self.repo, "handoff.md")

    def _run(self, text: str, manifest: str | None = None):
        write(self.repo, "handoff.md", text)
        return preflight.run_preflight(self.repo, "handoff.md", manifest)


def git_rev(repo, rev: str) -> str:
    from helpers import git
    return git(repo, "rev-parse", rev)


def _findings(report, subject: str, status: str | None = None):
    return [f for f in report.findings if f.subject == subject and (status is None or f.status == status)]


class StaleWording(_Base):
    def test_stale_head_states_current_state_convention(self) -> None:
        report = self._run(f"HEAD: {self.old}\n")
        stale = _findings(report, "head", "stale")
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0].message,
                         f"handoff current-state revision {self.old[:12]} does not match repository HEAD "
                         f"{self.cur[:12]}")
        self.assertIn("does not show which one is correct", stale[0].suggestion)
        self.assertNotIn("Re-read", stale[0].suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_stale_branch_is_review_first_not_switch_instructions(self) -> None:
        report = self._run("Branch: other\n")
        stale = _findings(report, "branch", "stale")
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0].message,
                         "handoff current-state branch 'other' does not match current branch 'main'")
        self.assertIn("Review which branch is authoritative", stale[0].suggestion)
        self.assertNotIn("Switch to", stale[0].suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_detached_head_branch_guidance_is_review_first(self) -> None:
        from helpers import git
        git(self.repo, "checkout", "-q", "--detach", self.cur)
        report = self._run("Branch: main\n")
        unknown = [f for f in _findings(report, "branch", "unknown") if "detached" in f.message]
        self.assertEqual(len(unknown), 1)
        self.assertIn("does not mean the statement is false", unknown[0].suggestion)
        self.assertNotIn("Check out", unknown[0].suggestion)
        self.assertEqual(report.exit_code(), 3)


class MissingWording(_Base):
    def test_missing_revision_does_not_claim_absence_of_metadata(self) -> None:
        report = self._run("# Handoff\n\nNo revision line here.\n")
        missing = [f for f in _findings(report, "head", "unknown")
                   if f.message == "no supported current revision assertion (HEAD, Commit or SHA) was found"]
        self.assertEqual(len(missing), 1)
        self.assertIn("does not establish that the handoff has no revision metadata", missing[0].suggestion)
        self.assertEqual(report.exit_code(), 3)

    def test_missing_branch_does_not_claim_absence_of_metadata(self) -> None:
        report = self._run(f"HEAD: {self.cur}\n")
        missing = [f for f in _findings(report, "branch", "unknown")
                   if f.message == "no supported current branch assertion (Branch:) was found"]
        self.assertEqual(len(missing), 1)
        self.assertIn("does not establish that the handoff has no branch metadata", missing[0].suggestion)


class HistoricalAndCurrentExamples(_Base):
    """The synthetic behaviours the independent review reproduced. The grammar is unchanged; these pin it."""

    def test_correct_explicit_current_metadata_is_exit_0(self) -> None:
        self.assertEqual(self._run(f"Branch: main\nHEAD: {self.cur}\n").exit_code(), 0)

    def test_old_commit_under_historical_heading_is_still_a_current_assertion(self) -> None:
        # Headings are not inferred as historical context: the Commit line is a current-state assertion.
        report = self._run(f"## Historical milestone\n\nCommit: {self.old}\n")
        self.assertEqual(report.exit_code(), 1)

    def test_old_commit_with_historical_qualifier_is_still_a_current_assertion(self) -> None:
        # Trailing text after the value is not read, so the qualifier cannot change the convention.
        report = self._run(f"Commit: {self.old} (historical, superseded)\n")
        self.assertEqual(report.exit_code(), 1)

    def test_correct_current_metadata_plus_previous_head_is_exit_0(self) -> None:
        report = self._run(f"Branch: main\nHEAD: {self.cur}\nPrevious HEAD: {self.old}\n")
        self.assertEqual(report.exit_code(), 0)

    def test_historical_metadata_only_is_review_required(self) -> None:
        report = self._run(f"Previous HEAD: {self.old}\n")
        self.assertEqual(report.exit_code(), 3)

    def test_supported_decorated_current_assertions_are_exit_0(self) -> None:
        report = self._run(f"**HEAD:** `{self.cur}` (current)\n- __Branch__: `main`\n")
        self.assertEqual(report.exit_code(), 0)

    def test_narrative_branch_declaration_is_review_required(self) -> None:
        report = self._run("We were working on branch other earlier.\n")
        self.assertEqual(report.exit_code(), 3)

    def test_conflicting_explicit_current_revisions_are_contradiction(self) -> None:
        report = self._run(f"HEAD: {self.cur}\nHEAD: {self.old}\n")
        self.assertEqual(report.exit_code(), 1)


class MarkdownAssertionNotice(_Base):
    def test_markdown_states_the_convention_and_json_is_unchanged(self) -> None:
        report = self._run(f"HEAD: {self.old}\n")
        markdown = report_module.to_markdown(report)
        self.assertIn("Assertion notice:", markdown)
        for sentence in report_module._ASSERTION_NOTICE:
            self.assertIn(sentence, markdown)
        self.assertIn("Coverage notice:", markdown)
        data = json.loads(report_module.to_json(report))
        self.assertEqual(data["schema_version"], 3)
        self.assertNotIn("Assertion notice", report_module.to_json(report))

    def test_notice_is_static_and_deterministic(self) -> None:
        report = self._run(f"HEAD: {self.cur}\n")
        self.assertEqual(report_module.to_markdown(report), report_module.to_markdown(report))


if __name__ == "__main__":
    unittest.main()
