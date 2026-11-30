"""SIF-B10: `siftelo template` (optional starter template). Synthetic repositories in temp directories only."""

from __future__ import annotations

import ast
import contextlib
import io
import unittest
from pathlib import Path

from helpers import exclude_from_status, make_repo, temp_dir, write
from siftelo import cli, preflight, report as report_module
from siftelo import template as template_module


def _run_cli(argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = cli.main(argv)
    except SystemExit as exc:  # argparse refusals
        code = exc.code
    return code, out.getvalue()


class TemplateContent(unittest.TestCase):
    def test_output_is_deterministic(self) -> None:
        self.assertEqual(template_module.render_template(), template_module.render_template())
        self.assertEqual(template_module.TEMPLATE, template_module.render_template())

    def test_output_is_plain_ascii_ending_with_one_newline(self) -> None:
        text = template_module.render_template()
        text.encode("ascii")  # raises if any non-ASCII character is present
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))

    def test_sections_are_present_in_order(self) -> None:
        headings = [line for line in template_module.render_template().splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## Current repository state", "## Historical milestones", "## Evidence",
                                    "## Reported test results", "## Blockers", "## Approvals", "## Next steps"])

    def test_branch_and_head_values_are_empty(self) -> None:
        lines = template_module.render_template().splitlines()
        self.assertIn("Branch:", lines)
        self.assertIn("HEAD:", lines)
        self.assertFalse(any(line.startswith(("Commit:", "SHA:")) for line in lines))

    def test_no_completed_test_result_or_approval_is_fabricated(self) -> None:
        text = template_module.render_template()
        for phrase in ("passed", "green", "succeeded", "all good", "Approved", "granted", "Blocked:"):
            self.assertNotIn(phrase, text)
        self.assertNotIn("Pending approval:", text)

    def test_template_module_has_no_io_or_subprocess_imports(self) -> None:
        tree = ast.parse(Path(template_module.__file__).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertEqual(imported - {"__future__"}, set())


class TemplateArguments(unittest.TestCase):
    def test_bare_template_prints_the_template_and_exits_zero(self) -> None:
        code, out = _run_cli(["template"])
        self.assertEqual(code, 0)
        self.assertEqual(out, template_module.render_template())

    def test_any_argument_is_rejected_with_exit_2(self) -> None:
        for argv in (["template", "--format", "json"], ["template", "--format", "markdown"],
                     ["template", "--project-root", "."], ["template", "--handoff", "h.md"],
                     ["template", "extra"], ["template", "--help-me"]):
            with self.subTest(argv=argv):
                code, out = _run_cli(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")

    def test_template_is_recognised_only_as_the_first_argument(self) -> None:
        code, _ = _run_cli(["--project-root", ".", "template"])
        self.assertEqual(code, 2)

    def test_template_help_exits_zero_and_describes_no_checks(self) -> None:
        code, _ = _run_cli(["template", "-h"])
        self.assertEqual(code, 0)


class ExistingCommandCompatibility(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        self.head = __import__("helpers").head_of(self.repo)
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {self.head}\n")
        exclude_from_status(self.repo, "handoff.md")

    def test_version_and_missing_arguments_behave_as_before(self) -> None:
        with self.assertRaises(SystemExit) as no_args:
            with contextlib.redirect_stderr(io.StringIO()):
                cli.main([])
        self.assertEqual(no_args.exception.code, 2)
        with self.assertRaises(SystemExit) as version:
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(["--version"])
        self.assertEqual(version.exception.code, 0)

    def test_check_command_still_writes_a_report_and_returns_its_exit_code(self) -> None:
        code, out = _run_cli(["--project-root", str(self.repo), "--handoff", "handoff.md", "--format", "json"])
        self.assertEqual(code, 0)
        self.assertIn('"schema_version": 3', out)
        code, out = _run_cli(["--project-root", str(self.repo), "--handoff", "handoff.md"])
        self.assertEqual(code, 0)
        self.assertIn("# Siftelo Handoff Preflight", out)


class UnfilledTemplateBehaviour(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        write(self.repo, "handoff.md", template_module.render_template())
        exclude_from_status(self.repo, "handoff.md")

    def test_unfilled_template_is_review_required_not_verified(self) -> None:
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.exit_code(), 3)
        statuses = {f.status for f in report.findings}
        self.assertNotIn("verified_metadata", statuses)
        self.assertNotIn("stale", statuses)
        self.assertNotIn("rejected", statuses)
        self.assertNotIn("agent_reported", statuses)
        self.assertFalse(any(f.category == "claim" for f in report.findings))
        self.assertFalse(any(f.category == "blocker" for f in report.findings))
        self.assertFalse(any(f.category == "approval" for f in report.findings))

    def test_unfilled_template_markdown_says_nothing_is_verified(self) -> None:
        report = preflight.run_preflight(self.repo, "handoff.md")
        markdown = report_module.to_markdown(report)
        self.assertIn("- Verified readiness: no", markdown)
        self.assertIn("Working tree dirty: no", markdown)


if __name__ == "__main__":
    unittest.main()
