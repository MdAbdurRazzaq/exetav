"""SIF-DEV-002A R02: advisory rename suggestions must not consume the primary verification budget.

Independent review finding. The SIF-DEV-002 implementation passed the SAME `CaseVerifier` to the primary
evidence checks and to `RenameSuggester`. A rename suggestion lists candidate directories, which spends the
shared directory-scan budget, so a later primary check could degrade from `verified_metadata` to `unknown`
merely because a suggestion had been requested. That breaks B02's invariant that a suggestion is text only.

Reproduction (real files, real Git, tightened work bounds):
    existing files `renamed/file.txt` (the staged-rename target) and `later/file.txt`
    scan budget 2 (root + one more directory)
    without a suggestion, `later/file.txt` verifies (root + later = 2 scans)
    a suggestion for `gone.txt` -> `renamed/file.txt` first spends root + renamed
    afterwards `later/file.txt` needs a third scan and became `unknown`

Contract under test: enabling or disabling suggestions changes nothing but the `suggestion` text of stale
findings: not a status, count, readiness outcome, exit code or JSON key, in either output format, including
when a work bound is exhausted. Suggestions use their own verifier with its own bounds, so exhausting either
side cannot influence the other.

Written before the production change; the preflight-level tests fail against the SIF-DEV-002 tree (RED).
"""
from __future__ import annotations

import contextlib
import json
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import casecheck, preflight, suggest
from siftelo.report import to_dict, to_json, to_markdown

BODY = "alpha\nbeta\ngamma\ndelta\nepsilon\nzeta\neta\ntheta\n"
FILES = {
    "README.md": "r\n",
    "gone.txt": BODY,
    "later/file.txt": "later\n",
    "other/file.txt": "other\n",
    "third/file.txt": "third\n",
    "evidence/old.log": "log 1\nlog 2\nlog 3\nlog 4\nlog 5\nlog 6\n",
}


def disabled_suggestions():
    """The same run with the suggestion feature switched off (the suggester is never built)."""
    return mock.patch.object(preflight, "_rename_suggester", return_value=None)


def strip_suggestions(value):
    """A report dictionary with the `suggestion` text of every finding removed, and nothing else."""
    data = json.loads(json.dumps(value))
    for finding in data["findings"]:
        finding.pop("suggestion", None)
    return data


def key_paths(value, prefix=""):
    """Every dictionary key path in a JSON value (list positions are ignored)."""
    paths = set()
    if isinstance(value, dict):
        for k, v in value.items():
            paths.add(f"{prefix}.{k}" if prefix else k)
            paths |= key_paths(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(value, list):
        for v in value:
            paths |= key_paths(v, prefix + "[]")
    return paths


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, dict(FILES), branch="main")
        (self.repo / "renamed").mkdir()
        git(self.repo, "mv", "gone.txt", "renamed/file.txt")
        git(self.repo, "mv", "evidence/old.log", "evidence/new.log")

    def write_handoff(self, refs, manifest=None):
        text = f"Branch: main\nHEAD: {head_of(self.repo)}\n\n## Evidence\n\n" + "".join(f"- `{r}`\n" for r in refs)
        write(self.repo, "handoff.md", text)
        names = ["handoff.md"]
        if manifest is not None:
            write(self.repo, "manifest.json", json.dumps({"schema_version": 1, "evidence": manifest}))
            names.append("manifest.json")
        exclude_from_status(self.repo, *names)
        return "handoff.md", ("manifest.json" if manifest is not None else None)

    def run_pair(self, refs, manifest=None, *, patches=()):
        """(report with suggestions, report with the feature off), both under the same patched bounds."""
        handoff, man = self.write_handoff(refs, manifest)
        out = []
        for off in (False, True):
            with contextlib.ExitStack() as stack:
                for patch in patches:
                    stack.enter_context(patch())
                if off:
                    stack.enter_context(disabled_suggestions())
                out.append(preflight.run_preflight(self.repo, handoff, man))
        return out[0], out[1]

    @staticmethod
    def status_of(report, subject):
        hits = [f.status for f in report.findings if f.subject == subject]
        assert len(hits) == 1, (subject, [(f.subject, f.status) for f in report.findings])
        return hits[0]


class ReviewerReproduction(_Base):
    REFS = ["gone.txt", "later/file.txt"]

    def scans(self, n):
        return lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", n)

    def test_the_precondition_holds_without_suggestions(self) -> None:
        _, off = self.run_pair(self.REFS, patches=[self.scans(2)])
        self.assertEqual(self.status_of(off, "later/file.txt"), "verified_metadata")
        self.assertEqual(self.status_of(off, "gone.txt"), "stale")

    def test_the_suggestion_is_really_offered_in_the_enabled_run(self) -> None:
        on, _ = self.run_pair(self.REFS, patches=[self.scans(2)])
        finding = next(f for f in on.findings if f.subject == "gone.txt")
        self.assertIn("renamed/file.txt", finding.suggestion or "")

    def test_requesting_a_suggestion_does_not_degrade_a_later_primary_check(self) -> None:
        on, off = self.run_pair(self.REFS, patches=[self.scans(2)])
        self.assertEqual(self.status_of(on, "later/file.txt"), "verified_metadata",
                         "the suggestion consumed the primary scan budget")
        self.assertEqual(self.status_of(on, "later/file.txt"), self.status_of(off, "later/file.txt"))

    def test_primary_verifier_scan_count_is_independent_of_suggestions(self) -> None:
        handoff, man = self.write_handoff(self.REFS)
        seen = []
        original = casecheck.CaseVerifier.__init__

        def spy(verifier_self, *a, **kw):
            original(verifier_self, *a, **kw)
            seen.append(verifier_self)

        for off in (False, True):
            seen.clear()
            with mock.patch.object(casecheck.CaseVerifier, "__init__", spy), contextlib.ExitStack() as stack:
                if off:
                    stack.enter_context(disabled_suggestions())
                preflight.run_preflight(self.repo, handoff, man)
            primary = seen[0]  # built first, for the primary checks
            if off:
                scans_off = primary.scans_done
            else:
                scans_on = primary.scans_done
                self.assertEqual(len(seen), 2, "the suggester has its own verifier")
                self.assertIsNot(seen[0], seen[1])
        self.assertEqual(scans_on, scans_off)


class FullReportInvariance(_Base):
    """Enabling or disabling suggestions changes only suggestion text, under every bound."""

    REFS = ["gone.txt", "later/file.txt", "other/file.txt", "evidence/old.log", "third/file.txt", "missing/none.txt"]
    MANIFEST = [{"path": "evidence/old.log"}, {"path": "later/file.txt"}]

    SCENARIOS = {
        "unlimited": [],
        "scans=0": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 0)],
        "scans=1": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 1)],
        "scans=2": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 2)],
        "scans=3": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 3)],
        "scans=4": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 4)],
        "total entries=3": [lambda: mock.patch.object(casecheck, "MAX_TOTAL_ENTRIES", 3)],
        "total entries=6": [lambda: mock.patch.object(casecheck, "MAX_TOTAL_ENTRIES", 6)],
        "directory entries=1": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_ENTRIES", 1)],
        "components=1": [lambda: mock.patch.object(casecheck, "MAX_COMPONENTS", 1)],
        "candidate checks=0": [lambda: mock.patch.object(suggest, "MAX_CANDIDATE_CHECKS", 0)],
        "candidate checks=1": [lambda: mock.patch.object(suggest, "MAX_CANDIDATE_CHECKS", 1)],
        "candidates=1": [lambda: mock.patch.object(suggest, "MAX_CANDIDATES", 1)],
        "everything tight": [lambda: mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 2),
                             lambda: mock.patch.object(casecheck, "MAX_TOTAL_ENTRIES", 8),
                             lambda: mock.patch.object(suggest, "MAX_CANDIDATE_CHECKS", 1)],
    }

    def test_json_and_markdown_differ_only_in_suggestion_text(self) -> None:
        any_suggestion = False
        for label, patches in self.SCENARIOS.items():
            with self.subTest(scenario=label):
                on, off = self.run_pair(self.REFS, self.MANIFEST, patches=patches)
                # statuses, counts, readiness, exit code: identical
                self.assertEqual([(f.status, f.category, f.subject, f.message, f.evidence) for f in on.findings],
                                 [(f.status, f.category, f.subject, f.message, f.evidence) for f in off.findings])
                self.assertEqual(on.counts(), off.counts())
                self.assertEqual(on.readiness(), off.readiness())
                self.assertEqual(on.exit_code(), off.exit_code())
                # JSON: identical once the suggestion text is removed; and the key set is identical
                self.assertEqual(strip_suggestions(to_dict(on)), strip_suggestions(to_dict(off)))
                self.assertEqual(key_paths(json.loads(to_json(on))), key_paths(json.loads(to_json(off))))
                # Markdown: the only differing lines are `next:` lines
                a, b = to_markdown(on).splitlines(), to_markdown(off).splitlines()
                self.assertEqual(len(a), len(b), "no finding or line appeared or disappeared")
                for line_on, line_off in zip(a, b):
                    if line_on != line_off:
                        self.assertTrue(line_on.lstrip().startswith("- next:") and line_off.lstrip().startswith("- next:"),
                                        (line_on, line_off))
                any_suggestion |= any(
                    "renamed/file.txt" in (f.suggestion or "") or "new.log" in (f.suggestion or "") for f in on.findings)
        self.assertTrue(any_suggestion, "the scenarios must actually exercise suggestions")

    def test_json_key_set_is_identical_in_every_scenario(self) -> None:
        for label, patches in self.SCENARIOS.items():
            with self.subTest(scenario=label):
                on, off = self.run_pair(self.REFS, self.MANIFEST, patches=patches)
                self.assertEqual(sorted(json.loads(to_json(on))), sorted(json.loads(to_json(off))))
                keys_on = sorted(sorted(f) for f in json.loads(to_json(on))["findings"])
                keys_off = sorted(sorted(f) for f in json.loads(to_json(off))["findings"])
                self.assertEqual(keys_on, keys_off)

    def test_primary_statuses_do_not_depend_on_the_suggestion_bounds(self) -> None:
        """Tightening only the suggestion's own bound must not move any primary status."""
        baseline, _ = self.run_pair(self.REFS, self.MANIFEST, patches=[lambda: mock.patch.object(
            suggest, "MAX_CANDIDATE_CHECKS", 300)])
        for n in (0, 1, 2):
            tight, _ = self.run_pair(self.REFS, self.MANIFEST, patches=[lambda n=n: mock.patch.object(
                suggest, "MAX_CANDIDATE_CHECKS", n)])
            self.assertEqual([f.status for f in tight.findings], [f.status for f in baseline.findings])

    def test_primary_statuses_do_not_depend_on_the_suggestion_scan_budget(self) -> None:
        """Even when the suggestion's own verifier is starved, primary results equal the suggestion-free run."""
        handoff, man = self.write_handoff(self.REFS, self.MANIFEST)
        for scans in (0, 1, 2, 3, 5):
            with self.subTest(scans=scans), mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", scans):
                on = preflight.run_preflight(self.repo, handoff, man)
                with disabled_suggestions():
                    off = preflight.run_preflight(self.repo, handoff, man)
                self.assertEqual([f.status for f in on.findings], [f.status for f in off.findings])
                self.assertEqual(on.exit_code(), off.exit_code())


class SuggesterUnits(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "renamed").mkdir()
        (self.root / "renamed" / "file.txt").write_text("x", encoding="utf-8")
        (self.root / "later").mkdir()
        (self.root / "later" / "file.txt").write_text("x", encoding="utf-8")

    def test_a_suggester_without_a_verifier_builds_its_own_and_leaves_the_primary_untouched(self) -> None:
        primary = casecheck.CaseVerifier(self.root, max_directory_scans=2)
        suggester = suggest.RenameSuggester(self.root, {"gone.txt": ["renamed/file.txt"]})
        self.assertIsNot(suggester.verifier, primary)
        text = suggester.extend("base.", "gone.txt")
        self.assertIn("renamed/file.txt", text or "")
        self.assertEqual(primary.scans_done, 0)
        self.assertEqual(primary.verify(["later", "file.txt"]).outcome, casecheck.EXACT)

    def test_the_suggester_can_use_its_own_injected_verifier(self) -> None:
        own = casecheck.CaseVerifier(self.root)
        suggester = suggest.RenameSuggester(self.root, {"gone.txt": ["renamed/file.txt"]}, own)
        self.assertIs(suggester.verifier, own)
        suggester.extend("base.", "gone.txt")
        self.assertGreater(own.scans_done, 0)

    def test_an_exhausted_suggestion_budget_returns_the_base_text_unchanged(self) -> None:
        starved = casecheck.CaseVerifier(self.root, max_directory_scans=0)
        suggester = suggest.RenameSuggester(self.root, {"gone.txt": ["renamed/file.txt"]}, starved)
        self.assertEqual(suggester.extend("base.", "gone.txt"), "base.")


if __name__ == "__main__":
    unittest.main()
