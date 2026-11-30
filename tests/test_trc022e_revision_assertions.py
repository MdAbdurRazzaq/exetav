"""TRC-022E: every explicit current-revision assertion is checked on its own against the actual HEAD.

Before this change the parser kept the first valid `HEAD:` / `Commit:` / `SHA:` value and only warned about
later, different ones. The substantive result then depended on line order:

    HEAD: <stale>     then  Commit: <current>   ->  stale finding, exit 1
    Commit: <current> then  HEAD: <stale>       ->  verified finding plus a warning, exit 3

and an abbreviated and a full SHA of the same commit were reported as "conflicting".

Contract under test:
    * each distinct supported assertion (`HEAD`, `Commit`, `SHA`) is evaluated against HEAD, as the manifest's
      expected_head already is, so reordering equivalent assertions cannot change the substantive result;
    * a conflicting assertion is never discarded: it is stale (exit 1) when HEAD is known, and a handoff-level
      `unknown` warning names the conflict when HEAD is not compared;
    * an abbreviated SHA and a full SHA are compatible when one is a prefix of the other;
    * only the exact keys above, at the start of a line outside code, are current-state assertions.
      Historical wording is never inferred from narrative, and is not checked.
"""
from __future__ import annotations

import itertools
import json
import unittest
from pathlib import Path

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import handoff as handoff_module
from siftelo import manifest as manifest_module
from siftelo import preflight, report as report_module
from siftelo.report import to_json, to_markdown

KEYS = ("HEAD", "Commit", "SHA")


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
        self.old = head_of(self.repo)
        git(self.repo, "commit", "--allow-empty", "-q", "-m", "second")
        self.cur = head_of(self.repo)
        self.assertNotEqual(self.old, self.cur)
        exclude_from_status(self.repo, "handoff.md", "manifest.json")

    def _run(self, *assertions: tuple[str, str], extra: str = "", manifest: dict | None = None,
             root: Path | None = None, branch: str = "main") -> preflight.PreflightReport:
        root = root or self.repo
        lines = [f"Branch: {branch}"] + [f"{key}: {value}" for key, value in assertions]
        write(root, "handoff.md", "\n".join(lines) + "\n" + extra)
        manifest_path = None
        if manifest is not None:
            write(root, "manifest.json", json.dumps(manifest))
            manifest_path = "manifest.json"
        report = preflight.run_preflight(root, "handoff.md", manifest_path)
        self.assertEqual(report.errors, [])
        json.loads(to_json(report))
        to_markdown(report)
        return report

    @staticmethod
    def _heads(report: preflight.PreflightReport) -> list[tuple[str, str]]:
        return sorted((f.status, f.message) for f in report.findings if f.subject == "head")

    @staticmethod
    def _revision_warnings(report: preflight.PreflightReport) -> list[str]:
        return [f.message for f in report.findings
                if f.subject == "metadata" and "revision" in f.message]


class OrderIndependence(_Base):
    def test_current_and_stale_in_every_key_combination_and_order(self) -> None:
        results: set = set()
        for k1, k2 in itertools.product(KEYS, repeat=2):
            for first, second in ((self.cur, self.old), (self.old, self.cur)):
                with self.subTest(first_key=k1, second_key=k2, first="cur" if first == self.cur else "old"):
                    report = self._run((k1, first), (k2, second))
                    self.assertEqual(report.exit_code(), 1, [f.as_dict() for f in report.findings])
                    self.assertEqual(report.readiness()["outcome"], "contradiction_found")
                    stale = [f for f in report.findings if f.status == "stale" and f.subject == "head"]
                    self.assertEqual(len(stale), 1)
                    self.assertIn(self.old[:12], stale[0].message)
                    verified = [f for f in report.findings
                                if f.status == "verified_metadata" and f.subject == "head"]
                    self.assertEqual(len(verified), 1)
                    self.assertTrue(self._revision_warnings(report), "the conflict must also be named")
                    results.add(signature(report))
        self.assertEqual(len(results), 1, "reordering must not change the substantive result")

    def test_two_different_stale_assertions_are_both_reported_in_either_order(self) -> None:
        other = "0123456789abcdef0123456789abcdef01234567"
        sigs = set()
        for pair in (((("HEAD", self.old)), ("Commit", other)), (("Commit", other), ("HEAD", self.old))):
            report = self._run(*pair)
            self.assertEqual(report.exit_code(), 1)
            self.assertEqual(len([f for f in report.findings if f.status == "stale" and f.subject == "head"]), 2)
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_three_assertions_in_all_six_orders(self) -> None:
        items = [("HEAD", self.cur), ("Commit", self.cur[:9]), ("SHA", self.old)]
        sigs = set()
        for perm in itertools.permutations(items):
            report = self._run(*perm)
            self.assertEqual(report.exit_code(), 1)
            self.assertEqual(sorted(f.status for f in report.findings if f.subject == "head"),
                             ["stale", "verified_metadata", "verified_metadata"])
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_the_stale_one_is_never_the_one_dropped(self) -> None:
        for perm in itertools.permutations([("HEAD", self.cur), ("Commit", self.old)]):
            report = self._run(*perm)
            self.assertTrue(any(f.status == "stale" and self.old[:12] in f.message for f in report.findings))

    def test_manifest_and_handoff_are_independent_and_order_free(self) -> None:
        manifest = {"schema_version": 1, "repository": {"expected_head": self.old}}
        for perm in itertools.permutations([("HEAD", self.cur), ("Commit", self.cur)]):
            report = self._run(*perm, manifest=manifest)
            self.assertEqual(report.exit_code(), 1)
            self.assertTrue(any(f.status == "stale" and f.message.startswith("manifest current-state revision")
                                for f in report.findings))


class AbbreviationHandling(_Base):
    def test_abbreviated_and_full_sha_of_the_same_commit_are_not_a_conflict(self) -> None:
        for perm in itertools.permutations([("HEAD", self.cur), ("Commit", self.cur[:7])]):
            report = self._run(*perm)
            self.assertEqual(report.exit_code(), 0, [f.as_dict() for f in report.findings])
            self.assertEqual(self._revision_warnings(report), [])
            self.assertEqual([s for s, _ in self._heads(report)], ["verified_metadata", "verified_metadata"])

    def test_case_is_not_significant(self) -> None:
        report = self._run(("HEAD", self.cur.upper()), ("SHA", self.cur))
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(self._revision_warnings(report), [])

    def test_same_value_repeated_is_one_finding_and_no_warning(self) -> None:
        report = self._run(("HEAD", self.cur), ("Commit", self.cur), ("SHA", self.cur))
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(len(self._heads(report)), 1)
        self.assertEqual(self._revision_warnings(report), [])

    def test_abbreviation_of_the_other_commit_conflicts(self) -> None:
        report = self._run(("HEAD", self.cur), ("Commit", self.old[:8]))
        self.assertEqual(report.exit_code(), 1)
        self.assertTrue(self._revision_warnings(report))

    def test_full_sha_sharing_an_abbreviation_with_head_is_still_checked(self) -> None:
        # The abbreviation matches HEAD; the full value shares its prefix but is not HEAD.
        forged = self.cur[:7] + ("0" * 33 if self.cur[7:] != "0" * 33 else "1" * 33)
        report = self._run(("HEAD", self.cur[:7]), ("Commit", forged))
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(sorted(s for s, _ in self._heads(report)), ["stale", "verified_metadata"])

    def test_a_prefix_chain_is_compatible_but_two_branches_of_it_are_not(self) -> None:
        a, b = self.cur[:7], self.cur[:12]
        report = self._run(("HEAD", a), ("Commit", b), ("SHA", self.cur))
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(self._revision_warnings(report), [])
        alt = b[:11] + ("0" if b[11] != "0" else "1")
        report = self._run(("HEAD", b), ("Commit", alt))
        self.assertEqual(report.exit_code(), 1)


class WhenHeadIsNotCompared(_Base):
    """A conflict is still named when no HEAD comparison happens, in either order."""

    def _worktree(self) -> Path:
        wt = self.tmp / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "wtb", str(wt))
        exclude_from_status(self.repo, "handoff.md", "manifest.json")
        return wt

    def test_denied_external_metadata(self) -> None:
        wt = self._worktree()
        sigs = set()
        for perm in itertools.permutations([("HEAD", self.cur), ("Commit", self.old)]):
            report = self._run(*perm, root=wt, branch="wtb")
            self.assertEqual(report.exit_code(), 3)
            self.assertTrue(self._revision_warnings(report), "conflict must be reported without a HEAD")
            self.assertFalse([f for f in report.findings if f.subject == "head"])
            self.assertIs(report.repository["dirty"], None)
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_not_a_repository(self) -> None:
        plain = self.tmp / "plain"
        plain.mkdir()
        sigs = set()
        for perm in itertools.permutations([("HEAD", self.cur), ("SHA", self.old)]):
            report = self._run(*perm, root=plain)
            self.assertEqual(report.exit_code(), 3)
            self.assertTrue(self._revision_warnings(report))
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)

    def test_repository_without_commits(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        git(empty, "init", "-q", "-b", "main")
        sigs = set()
        for perm in itertools.permutations([("HEAD", self.cur), ("Commit", self.old)]):
            write(empty, "handoff.md", "")
            exclude_from_status(empty, "handoff.md")
            report = self._run(*perm, root=empty)
            self.assertEqual(report.exit_code(), 3)
            self.assertFalse([f for f in report.findings if f.status in ("stale", "verified_metadata")
                              and f.subject == "head"])
            self.assertTrue(self._revision_warnings(report))
            sigs.add(signature(report))
        self.assertEqual(len(sigs), 1)


class HistoricalContextIsNotInferred(_Base):
    def test_other_keys_and_narrative_are_not_assertions(self) -> None:
        extra = (f"\nPrevious HEAD: {self.old}\nBase: {self.old}\nEarlier commit: {self.old}\n"
                 f"Rolled back from {self.old} after a failed run, then recommitted.\n"
                 f"See commit {self.old[:10]} for the original attempt.\n")
        report = self._run(("HEAD", self.cur), extra=extra)
        self.assertEqual(report.exit_code(), 0, [f.as_dict() for f in report.findings])
        self.assertEqual(self._revision_warnings(report), [])
        self.assertEqual([s for s, _ in self._heads(report)], ["verified_metadata"])

    def test_code_blocks_are_examples_not_assertions(self) -> None:
        extra = f"\n```\nHEAD: {self.old}\n```\n\n    Commit: {self.old}\n"
        report = self._run(("HEAD", self.cur), extra=extra)
        self.assertEqual(report.exit_code(), 0)

    def test_a_commit_line_in_a_list_is_still_a_current_assertion(self) -> None:
        # Documented: only an explicit key is read, and it always means "current". A list of past
        # commits must not use these keys.
        report = self._run(("HEAD", self.cur), extra=f"\n- Commit: {self.old}\n")
        self.assertEqual(report.exit_code(), 1)

    def test_historical_text_does_not_mask_a_stale_current_assertion(self) -> None:
        report = self._run(("HEAD", self.old), extra=f"\nPrevious HEAD: {self.cur}\n")
        self.assertEqual(report.exit_code(), 1)


class ParserContract(unittest.TestCase):
    def test_every_valid_assertion_is_recorded_in_file_order(self) -> None:
        doc = handoff_module.parse_handoff(
            "HEAD: ABCDEF1\nCommit: abcdef1234567\n- SHA: 0123456\nBranch: x\nSHA: not-hex\n", "h.md")
        self.assertEqual([(r.key, r.value, r.line) for r in doc.revisions],
                         [("head", "abcdef1", 1), ("commit", "abcdef1234567", 2), ("sha", "0123456", 3)])
        self.assertTrue(any("not a hex revision" in w for w in doc.warnings))

    def test_compatible_assertions_produce_no_warning_and_incompatible_one_warning(self) -> None:
        ok = handoff_module.parse_handoff("HEAD: abcdef1\nCommit: abcdef1234567\n", "h.md")
        self.assertEqual(ok.warnings, [])
        bad = handoff_module.parse_handoff("HEAD: abcdef1\nCommit: abcdef2\nSHA: abcdef3\n", "h.md")
        self.assertEqual(len([w for w in bad.warnings if "conflicting revision" in w]), 1)

    def test_warning_text_is_independent_of_line_order(self) -> None:
        a = handoff_module.parse_handoff("HEAD: abcdef1\nCommit: 1234567\n", "h.md")
        b = handoff_module.parse_handoff("Commit: 1234567\nHEAD: abcdef1\n", "h.md")
        self.assertEqual(a.warnings, b.warnings)

    def test_many_distinct_values_are_handled_quickly_and_all_kept(self) -> None:
        text = "".join(f"HEAD: {i:040x}\n" for i in range(5000))
        doc = handoff_module.parse_handoff(text, "h.md")
        self.assertEqual(len(doc.revisions), 5000)
        self.assertEqual(len([w for w in doc.warnings if "conflicting revision" in w]), 1)


class CompatibilityGuards(_Base):
    def test_single_assertion_keeps_its_messages_and_evidence(self) -> None:
        ok = self._run(("HEAD", self.cur))
        self.assertEqual(self._heads(ok), [("verified_metadata",
                                            f"handoff revision {self.cur[:12]} matches HEAD {self.cur[:12]}")])
        self.assertEqual([f.evidence for f in ok.findings if f.subject == "head"], ["handoff:2"])
        stale = self._run(("HEAD", self.old))
        self.assertEqual(self._heads(stale), [("stale", f"handoff current-state revision {self.old[:12]} does not match repository HEAD "
                                                        f"{self.cur[:12]}")])

    def test_no_assertion_still_reports_the_missing_revision(self) -> None:
        report = self._run()
        self.assertTrue(any(f.subject == "head" and f.message == "no supported current revision assertion (HEAD, Commit or SHA) was found"
                            for f in report.findings))
        self.assertEqual(report.exit_code(), 3)

    def test_schema_versions_are_unchanged(self) -> None:
        self.assertEqual(report_module.SCHEMA_VERSION, 3)
        self.assertEqual(manifest_module.SUPPORTED_VERSION, 1)
        data = json.loads(to_json(self._run(("HEAD", self.cur))))
        self.assertEqual(data["schema_version"], 3)

    def test_branch_conflicts_are_now_checked_per_value(self) -> None:
        # TRC-022E left `Branch:` order-dependent (first value compared, later ones only warned, exit 3).
        # TRC-023C closed that: every distinct value is compared, so the conflict is a contradiction.
        # The full contract is in test_trc023c_branch_assertions.py.
        write(self.repo, "handoff.md", f"Branch: main\nBranch: other\nHEAD: {self.cur}\n")
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertTrue(any("conflicting branch" in f.message for f in report.findings))
        self.assertEqual(report.exit_code(), 1)


if __name__ == "__main__":
    unittest.main()
