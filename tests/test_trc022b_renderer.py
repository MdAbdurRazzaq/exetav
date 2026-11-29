"""TRC-022B renderer contract for the tri-state working-tree field.

These tests build `PreflightReport` objects directly from synthetic dictionaries. They run no Git
command and read no ambient configuration, so the result does not depend on the machine.
"""
from __future__ import annotations

import json
import unittest

# `helpers` puts ../src on sys.path, so it must be imported before `siftelo`.
import helpers  # noqa: F401
from siftelo.preflight import PreflightReport
from siftelo.report import SCHEMA_VERSION, to_json, to_markdown

ROOT = "/synthetic/project"

INSPECTED_CLEAN = {
    "is_repo": True, "root": ROOT, "head": "a" * 40, "branch": "main", "git_dir": None,
    "common_dir": None, "blocked_reason": None, "status_inspected": True, "status_skip_reason": None,
    "dirty": False, "changed_files": [], "changed_files_truncated": False, "notes": [],
}


def _report(repository: dict, project_root: str = ROOT) -> PreflightReport:
    return PreflightReport(project_root=project_root, handoff="handoff.md", manifest=None,
                           repository=repository)


def _with(**changes) -> dict:
    repo = dict(INSPECTED_CLEAN)
    repo.update(changes)
    return repo


def _dirty_line(markdown: str) -> str:
    lines = [ln for ln in markdown.splitlines() if ln.startswith("- Working tree dirty: ")]
    if len(lines) != 1:
        raise AssertionError(f"expected exactly one dirty line, found {lines}")
    return lines[0]


def _repository_section(markdown: str) -> str:
    start = markdown.index("## Repository")
    return markdown[start:markdown.index("## Summary", start)]


class DirtyLineContract(unittest.TestCase):
    def test_inspected_clean_reads_no(self) -> None:
        self.assertEqual(_dirty_line(to_markdown(_report(INSPECTED_CLEAN))), "- Working tree dirty: no")

    def test_inspected_dirty_reads_yes(self) -> None:
        repo = _with(dirty=True, changed_files=[{"status": " M", "path": "a.md"}])
        self.assertEqual(_dirty_line(to_markdown(_report(repo))), "- Working tree dirty: yes")

    def test_malformed_or_inconsistent_records_never_read_clean(self) -> None:
        without_dirty = dict(INSPECTED_CLEAN)
        del without_dirty["dirty"]
        cases = {
            "dirty key missing": without_dirty,
            "dirty null while inspected": _with(dirty=None),
            "dirty string false": _with(dirty="false"),
            "dirty integer zero": _with(dirty=0),
            "clean but changed files listed": _with(changed_files=[{"status": "??", "path": "x"}]),
            "clean but changed files missing": _with(changed_files=None),
            "inspected missing": _with(status_inspected=None),
            "inspected as string": _with(status_inspected="true"),
            "not inspected but dirty false": _with(status_inspected=False, dirty=False),
            "not inspected but dirty true": _with(status_inspected=False, dirty=True),
            "empty repository record": {},
        }
        for name, repo in cases.items():
            with self.subTest(case=name):
                markdown = to_markdown(_report(repo))
                line = _dirty_line(markdown)
                self.assertTrue(line.startswith("- Working tree dirty: unknown"), line)
                self.assertNotRegex(markdown, r"(?m)^- Working tree dirty: no\b")

    def test_inspected_flag_renders_unknown_for_missing_value(self) -> None:
        markdown = to_markdown(_report(_with(status_inspected=None, dirty=None)))
        self.assertIn("- Working tree status inspected: unknown", markdown)


class ExplanationRendering(unittest.TestCase):
    def test_blocked_reason_is_shown_once(self) -> None:
        reason = "Git metadata lies outside the project root (/elsewhere/.git); approve it"
        repo = _with(status_inspected=False, dirty=None, blocked_reason=reason, changed_files=[])
        section = _repository_section(to_markdown(_report(repo)))
        self.assertEqual(section.count("outside the project root"), 1, section)
        self.assertIn("- Working tree dirty: unknown (not inspected)", section)

    def test_status_skip_reason_is_not_repeated_in_notes(self) -> None:
        skip = "repository config defines extensions.worktreeConfig enabled"
        repo = _with(status_inspected=False, dirty=None, status_skip_reason=skip,
                     notes=[f"working-tree status not inspected: {skip}"])
        section = _repository_section(to_markdown(_report(repo)))
        self.assertEqual(section.count("extensions.worktreeConfig"), 1, section)
        self.assertNotIn("- Note:", section)

    def test_status_failure_keeps_its_note(self) -> None:
        repo = _with(status_inspected=False, dirty=None,
                     notes=["working-tree status unavailable: git status: command timed out after 10s"])
        section = _repository_section(to_markdown(_report(repo)))
        self.assertIn("see the note below", section)
        self.assertIn("- Note: working-tree status unavailable: git status: command timed out after 10s", section)

    def test_root_mismatch_is_explained(self) -> None:
        repo = _with(root="/parent/enclosing", status_inspected=False, dirty=None)
        section = _repository_section(to_markdown(_report(repo)))
        self.assertIn("enclosing repository", section)
        self.assertIn("- Working tree dirty: unknown (not inspected)", section)

    def test_not_a_repository_is_explained(self) -> None:
        repo = _with(is_repo=False, root=None, status_inspected=False, dirty=None, notes=[])
        section = _repository_section(to_markdown(_report(repo)))
        self.assertIn("not an inspectable Git repository", section)

    def test_forged_line_in_reason_cannot_start_a_dirty_line(self) -> None:
        skip = "config\n- Working tree dirty: no"
        repo = _with(status_inspected=False, dirty=None, status_skip_reason=skip)
        markdown = to_markdown(_report(repo))
        self.assertEqual(_dirty_line(markdown), "- Working tree dirty: unknown (not inspected)")
        self.assertNotRegex(markdown, r"(?m)^- Working tree dirty: no\b")

    def test_no_explanation_when_inspected(self) -> None:
        section = _repository_section(to_markdown(_report(INSPECTED_CLEAN)))
        self.assertNotIn("Why not inspected", section)
        self.assertNotIn("unknown", section)


class CoverageNoticeAndSchema(unittest.TestCase):
    def test_coverage_notice_in_every_markdown_report(self) -> None:
        normal = to_markdown(_report(INSPECTED_CLEAN))
        error = to_markdown(PreflightReport(project_root=ROOT, handoff="missing.md", manifest=None,
                                            errors=["handoff not found: missing.md"]))
        for markdown in (normal, error):
            self.assertIn("Coverage notice:", markdown)
            self.assertIn("Unrecognized narrative claims may remain undetected.", markdown)
            self.assertIn("Zero detected claims does not establish that no claims exist.", markdown)
            self.assertIn("Test results and readiness are not certified.", markdown)

    def test_json_has_no_coverage_field(self) -> None:
        data = json.loads(to_json(_report(INSPECTED_CLEAN)))
        self.assertEqual(set(data), {"schema", "schema_version", "project_root", "handoff", "manifest",
                                     "readiness", "repository", "summary", "errors", "truncated",
                                     "findings", "exit_code"})

    def test_schema_version_is_3(self) -> None:
        self.assertEqual(SCHEMA_VERSION, 3)
        self.assertEqual(json.loads(to_json(_report(INSPECTED_CLEAN)))["schema_version"], 3)

    def test_json_uninspected_dirty_is_null_not_false(self) -> None:
        repo = _with(status_inspected=False, dirty=None, changed_files=[])
        data = json.loads(to_json(_report(repo)))
        self.assertIsNone(data["repository"]["dirty"])
        self.assertIs(data["repository"]["status_inspected"], False)

    def test_rendering_is_deterministic(self) -> None:
        repo = _with(status_inspected=False, dirty=None, status_skip_reason="x")
        self.assertEqual(to_markdown(_report(repo)), to_markdown(_report(repo)))
        self.assertEqual(to_json(_report(repo)), to_json(_report(repo)))


if __name__ == "__main__":
    unittest.main()
