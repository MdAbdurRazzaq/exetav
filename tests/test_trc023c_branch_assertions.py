"""TRC-023C stage 1: every explicit `Branch:` assertion is checked on its own against the actual branch.

Before this change the parser kept the first `Branch:` value and only warned about later, different ones. On a
clean repository whose branch is `main`:

    Branch: main   then  Branch: other   ->  verified finding plus a warning, exit 3
    Branch: other  then  Branch: main    ->  stale finding, exit 1

Contract under test (it mirrors TRC-022E for revisions):
    * each distinct `Branch:` value is evaluated against the actual branch, as the manifest's expected_branch
      already is, so reordering assertions cannot change the substantive result;
    * a conflicting assertion is never discarded: it is stale (exit 1) when the branch is known, unknown when
      the branch is detached or metadata is blocked, and a handoff-level warning names the conflict;
    * equivalent duplicates (same exact value) are one finding and no conflict;
    * branch names are compared exactly (Git branch names are case-sensitive);
    * manifest checks, detached-HEAD behaviour and the blocked-metadata boundary are unchanged.
"""
from __future__ import annotations

import itertools
import json
import unittest
from pathlib import Path

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import handoff as handoff_module
from siftelo import preflight
from siftelo.report import to_json, to_markdown


def signature(report: preflight.PreflightReport) -> tuple:
    """The substantive result: statuses, categories, subjects, outcome and exit code. No line numbers."""
    return (tuple(sorted((f.status, f.category, f.subject) for f in report.findings)),
            report.readiness()["outcome"], report.exit_code())


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, {"a.txt": "a\n"}, branch="main")
        self.head = head_of(self.repo)
        exclude_from_status(self.repo, "handoff.md", "manifest.json")

    def _run(self, *branches: str, head: bool = True, extra: str = "", manifest: dict | None = None,
             root: Path | None = None) -> preflight.PreflightReport:
        root = root or self.repo
        lines = [f"Branch: {b}" for b in branches] + ([f"HEAD: {self.head}"] if head else [])
        write(root, "handoff.md", "\n".join(lines) + "\n" + extra)
        manifest_path = None
        if manifest is not None:
            write(root, "manifest.json", json.dumps(manifest))
            manifest_path = "manifest.json"
        report = preflight.run_preflight(root, "handoff.md", manifest_path)
        self.assertEqual(report.errors, [])
        json.loads(to_json(report))  # valid JSON
        to_markdown(report)
        return report

    @staticmethod
    def _branch(report: preflight.PreflightReport) -> list[tuple[str, str]]:
        return sorted((f.status, f.message) for f in report.findings if f.subject == "branch")

    @staticmethod
    def _branch_warnings(report: preflight.PreflightReport) -> list[str]:
        return [f.message for f in report.findings if f.subject == "metadata" and "branch" in f.message]


class ReportedDefect(_Base):
    """The exact reproduction from the independent review."""

    def test_main_then_other_is_exit_1_not_3(self) -> None:
        report = self._run("main", "other")
        self.assertEqual(report.exit_code(), 1, [f.as_dict() for f in report.findings])
        self.assertEqual(report.readiness()["outcome"], "contradiction_found")

    def test_other_then_main_is_exit_1(self) -> None:
        report = self._run("other", "main")
        self.assertEqual(report.exit_code(), 1)

    def test_both_orders_have_the_same_substantive_result(self) -> None:
        a, b = self._run("main", "other"), self._run("other", "main")
        self.assertEqual(signature(a), signature(b))
        self.assertEqual(self._branch(a), self._branch(b))
        self.assertEqual(self._branch_warnings(a), self._branch_warnings(b))

    def test_the_stale_value_is_reported_and_the_matching_one_is_verified(self) -> None:
        report = self._run("main", "other")
        self.assertEqual(sorted(s for s, _ in self._branch(report)), ["stale", "verified_metadata"])
        stale = [f for f in report.findings if f.status == "stale" and f.subject == "branch"]
        self.assertEqual(len(stale), 1)
        self.assertIn("'other'", stale[0].message)
        self.assertEqual(stale[0].evidence, "handoff:2", "evidence names the line of the failing assertion")
        self.assertTrue(self._branch_warnings(report), "the conflict is also named")


class OrderIndependence(_Base):
    def test_three_distinct_values_in_all_six_orders(self) -> None:
        sigs, messages = set(), set()
        for perm in itertools.permutations(["main", "other", "third"]):
            report = self._run(*perm)
            self.assertEqual(report.exit_code(), 1)
            self.assertEqual(sorted(f.status for f in report.findings if f.subject == "branch"),
                             ["stale", "stale", "verified_metadata"])
            sigs.add(signature(report))
            messages.add(tuple(self._branch_warnings(report)))
        self.assertEqual(len(sigs), 1)
        self.assertEqual(len(messages), 1, "warning text depends only on the set of values")

    def test_no_stale_value_is_ever_dropped(self) -> None:
        for perm in itertools.permutations(["main", "feature/x", "release"]):
            report = self._run(*perm)
            stale = sorted(f.message for f in report.findings if f.status == "stale" and f.subject == "branch")
            self.assertEqual(len(stale), 2, perm)

    def test_two_wrong_values_are_both_reported_in_either_order(self) -> None:
        sigs = set()
        for perm in itertools.permutations(["one", "two"]):
            report = self._run(*perm)
            self.assertEqual(report.exit_code(), 1)
            self.assertEqual(len([f for f in report.findings if f.status == "stale" and f.subject == "branch"]), 2)
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_blank_lines_and_prose_between_assertions_change_nothing(self) -> None:
        write(self.repo, "handoff.md", f"Branch: other\n\ntext\n\n- Branch: main\nHEAD: {self.head}\n")
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(len([f for f in report.findings if f.status == "stale" and f.subject == "branch"]), 1)


class EquivalentDuplicates(_Base):
    def test_same_value_repeated_is_one_finding_and_no_warning(self) -> None:
        report = self._run("main", "main", "main")
        self.assertEqual(report.exit_code(), 0, [f.as_dict() for f in report.findings])
        self.assertEqual(len(self._branch(report)), 1)
        self.assertEqual(self._branch_warnings(report), [])

    def test_repeated_wrong_value_is_one_stale_finding(self) -> None:
        report = self._run("other", "other")
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(len([f for f in report.findings if f.subject == "branch"]), 1)
        self.assertEqual(self._branch_warnings(report), [])

    def test_decorated_duplicates_are_equivalent(self) -> None:
        # Quotes around the value are stripped by the parser, as before (a leading backtick never matched).
        write(self.repo, "handoff.md", f"Branch: main\nBranch: \"main\"\n- Branch: 'main'\nHEAD: {self.head}\n")
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.exit_code(), 0, [f.as_dict() for f in report.findings])
        self.assertEqual(len([f for f in report.findings if f.subject == "branch"]), 1)

    def test_case_differences_are_distinct_branches(self) -> None:
        # Git branch names are case-sensitive, and the existing single-value check compares exactly.
        report = self._run("main", "Main")
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(sorted(s for s, _ in self._branch(report)), ["stale", "verified_metadata"])
        self.assertTrue(self._branch_warnings(report))

    def test_one_assertion_keeps_its_messages_and_evidence(self) -> None:
        ok = self._run("main")
        self.assertEqual(self._branch(ok), [("verified_metadata",
                                             "handoff branch 'main' matches current branch 'main'")])
        self.assertEqual([f.evidence for f in ok.findings if f.subject == "branch"], ["handoff:1"])
        self.assertEqual(self._branch_warnings(ok), [])
        stale = self._run("other")
        self.assertEqual(self._branch(stale), [("stale", "handoff current-state branch 'other' does not match current branch 'main'")])


class ManifestIsStillChecked(_Base):
    def test_manifest_and_both_handoff_values_are_independent(self) -> None:
        manifest = {"schema_version": 1, "repository": {"expected_branch": "main"}}
        sigs = set()
        for perm in itertools.permutations(["main", "other"]):
            report = self._run(*perm, manifest=manifest)
            self.assertEqual(report.exit_code(), 1)
            self.assertEqual(sorted(f.status for f in report.findings if f.subject == "branch"),
                             ["stale", "verified_metadata", "verified_metadata"])
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_a_wrong_manifest_branch_still_fails_with_agreeing_handoff_values(self) -> None:
        manifest = {"schema_version": 1, "repository": {"expected_branch": "other"}}
        report = self._run("main", "main", manifest=manifest)
        self.assertEqual(report.exit_code(), 1)
        self.assertTrue(any(f.status == "stale" and f.message.startswith("manifest current-state branch")
                            for f in report.findings))

    def test_manifest_and_handoff_agree(self) -> None:
        manifest = {"schema_version": 1, "repository": {"expected_branch": "main"}}
        report = self._run("main", manifest=manifest)
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(len([f for f in report.findings if f.subject == "branch"]), 2)


class ConservativeBoundaries(_Base):
    def test_detached_head_is_unknown_for_every_distinct_value(self) -> None:
        git(self.repo, "checkout", "-q", "--detach")
        sigs = set()
        for perm in itertools.permutations(["main", "other"]):
            report = self._run(*perm)
            self.assertEqual(report.exit_code(), 3, [f.as_dict() for f in report.findings])
            branch = [f for f in report.findings if f.subject == "branch"]
            self.assertEqual([f.status for f in branch], ["unknown", "unknown"])
            self.assertFalse([f for f in report.findings if f.status == "stale"])
            self.assertTrue(self._branch_warnings(report))
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_detached_head_with_one_value_is_unchanged(self) -> None:
        git(self.repo, "checkout", "-q", "--detach")
        report = self._run("main")
        self.assertEqual(report.exit_code(), 3)
        self.assertEqual([f.status for f in report.findings if f.subject == "branch"], ["unknown"])

    def test_denied_external_metadata_still_names_the_conflict(self) -> None:
        wt = self.tmp / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "wtb", str(wt))
        exclude_from_status(self.repo, "handoff.md", "manifest.json")
        sigs = set()
        for perm in itertools.permutations(["wtb", "other"]):
            report = self._run(*perm, root=wt)
            self.assertEqual(report.exit_code(), 3)
            self.assertFalse([f for f in report.findings if f.subject == "branch"],
                             "no branch comparison runs behind a blocked metadata boundary")
            self.assertTrue(self._branch_warnings(report))
            self.assertIs(report.repository["dirty"], None)
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_not_a_repository_still_names_the_conflict(self) -> None:
        plain = self.tmp / "plain"
        plain.mkdir()
        sigs = set()
        for perm in itertools.permutations(["main", "other"]):
            report = self._run(*perm, root=plain)
            self.assertEqual(report.exit_code(), 3)
            self.assertTrue(self._branch_warnings(report))
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_an_empty_branch_value_does_not_hide_a_later_stale_one(self) -> None:
        for text in (f"Branch: ''\nBranch: other\nHEAD: {self.head}\n",
                     f"Branch: other\nBranch: ''\nHEAD: {self.head}\n"):
            write(self.repo, "handoff.md", text)
            report = preflight.run_preflight(self.repo, "handoff.md")
            self.assertEqual(report.exit_code(), 1, text)
        write(self.repo, "handoff.md", f"Branch: ''\nHEAD: {self.head}\n")
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertTrue(any(f.message == "no supported current branch assertion (Branch:) was found" for f in report.findings))
        self.assertEqual(report.exit_code(), 3)

    def test_no_branch_assertion_still_reports_unknown(self) -> None:
        report = self._run()
        self.assertTrue(any(f.subject == "branch" and f.message == "no supported current branch assertion (Branch:) was found"
                            for f in report.findings))
        self.assertEqual(report.exit_code(), 3)

    def test_a_dirty_tree_still_wins_over_nothing_but_is_not_hidden(self) -> None:
        write(self.repo, "a.txt", "changed\n")
        report = self._run("main", "main")
        self.assertIs(report.repository["dirty"], True)
        self.assertEqual(report.exit_code(), 3)

    def test_contradiction_precedence_is_independent_of_dirtiness(self) -> None:
        write(self.repo, "a.txt", "changed\n")
        report = self._run("main", "other")
        self.assertEqual(report.exit_code(), 1)


class ParserContract(unittest.TestCase):
    def test_every_assertion_is_recorded_in_file_order(self) -> None:
        doc = handoff_module.parse_handoff("Branch: a\n- branch: b\nBranch: 'a'\n", "h.md")
        self.assertEqual([(r.value, r.line) for r in doc.branches], [("a", 1), ("b", 2), ("a", 3)])
        self.assertEqual((doc.branch, doc.branch_line), ("a", 1), "first value stays available")

    def test_compatible_duplicates_warn_nothing_and_distinct_values_warn_once(self) -> None:
        self.assertEqual(handoff_module.parse_handoff("Branch: a\nBranch: a\n", "h.md").warnings, [])
        bad = handoff_module.parse_handoff("Branch: a\nBranch: b\nBranch: c\n", "h.md")
        self.assertEqual(len([w for w in bad.warnings if "conflicting branch" in w]), 1)

    def test_warning_text_is_independent_of_line_order(self) -> None:
        a = handoff_module.parse_handoff("Branch: a\nBranch: b\n", "h.md")
        b = handoff_module.parse_handoff("Branch: b\nBranch: a\n", "h.md")
        self.assertEqual(a.warnings, b.warnings)

    def test_an_empty_value_is_not_an_assertion_and_is_named(self) -> None:
        # `Branch: ''` used to be read as the first value and then hid every later Branch: line.
        doc = handoff_module.parse_handoff("Branch: ''\nBranch: main\n", "h.md")
        self.assertEqual([(b.value, b.line) for b in doc.branches], [("main", 2)])
        self.assertEqual((doc.branch, doc.branch_line), ("main", 2))
        self.assertEqual(doc.warnings, ["line 1: branch value is empty"])
        alone = handoff_module.parse_handoff("Branch: ''\n", "h.md")
        self.assertEqual(alone.branches, [])

    def test_code_blocks_are_not_assertions(self) -> None:
        doc = handoff_module.parse_handoff("Branch: a\n```\nBranch: b\n```\n    Branch: c\n", "h.md")
        self.assertEqual([r.value for r in doc.branches], ["a"])
        self.assertEqual(doc.warnings, [])

    def test_many_distinct_values_are_handled_quickly_and_all_kept(self) -> None:
        doc = handoff_module.parse_handoff("".join(f"Branch: b{i}\n" for i in range(5000)), "h.md")
        self.assertEqual(len(doc.branches), 5000)
        self.assertEqual(len([w for w in doc.warnings if "conflicting branch" in w]), 1)


class SchemaStability(_Base):
    def test_schema_versions_are_unchanged(self) -> None:
        from siftelo import manifest as manifest_module, report as report_module
        self.assertEqual(report_module.SCHEMA_VERSION, 3)
        self.assertEqual(manifest_module.SUPPORTED_VERSION, 1)
        data = json.loads(to_json(self._run("main", "other")))
        self.assertEqual(data["schema_version"], 3)


if __name__ == "__main__":
    unittest.main()
