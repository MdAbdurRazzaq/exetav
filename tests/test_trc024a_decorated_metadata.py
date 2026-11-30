"""TRC-024A stage 1: decorated `Branch:`, `HEAD:`, `Commit:` and `SHA:` metadata.

Before this change a value in single backticks, or an empty value, made the whole metadata line vanish with no
finding at all, so contradictory assertions could be silently ignored. On a clean repository whose branch is
`main`, each of these exited 0:

    Branch: main   then   Branch: `other`
    Branch: main   then   Branch: other        (the second written with a bold key)
    <correct HEAD> then   HEAD: `deadbee`
    Branch: main   then   Branch:               (empty)

Contract under test (the exact grammar is in the `handoff` module docstring):
    * a metadata line is: container prefix (blockquote markers), an optional list marker, the key, a colon,
      then the value. The key may be bold (`**Branch:**`, `**Branch**:`, and the `__` equivalents). The value
      is a plain token, a token in single or double quotes, or one single-backtick inline-code span;
    * every recognised valid assertion is recorded and checked on its own, in every notation, for all four keys;
    * a recognised key with an empty value, an unterminated or double-backtick value, or (for revisions) a
      non-hex value is never dropped: it yields one unknown warning (exit 3 at best, never 0);
    * a line that opens with a key but uses emphasis this grammar does not read is named by a warning too,
      instead of vanishing;
    * narrative, fenced code and indented code are still never read; comparisons are still exact for branches
      and prefix-compatible for revisions; output stays deterministic.
"""
from __future__ import annotations

import itertools
import json
import time
import unittest
from pathlib import Path

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from siftelo import cli
from siftelo import handoff as handoff_module
from siftelo import preflight
from siftelo.report import to_json, to_markdown

BRANCH_KEYS = ("Branch",)
REVISION_KEYS = ("HEAD", "Commit", "SHA")
VALUE = "abc1234def5678"  # a valid hex revision, and (as text) a valid value for every key below


def forms(key: str, value: str) -> list[tuple[str, str]]:
    """Every supported spelling of one metadata line: (description, line)."""
    return [
        ("plain", f"{key}: {value}"),
        ("single quotes", f"{key}: '{value}'"),
        ("double quotes", f"{key}: \"{value}\""),
        ("inline code", f"{key}: `{value}`"),
        ("inline code, padded", f"{key}: ` {value} `"),
        ("inline code, no gap", f"{key}:`{value}`"),
        ("inline code then narrative", f"{key}: `{value}` (current)"),
        ("plain then narrative", f"{key}: {value} (current)"),
        ("space before colon", f"{key} : {value}"),
        ("bold, colon inside", f"**{key}:** {value}"),
        ("bold, colon outside", f"**{key}**: {value}"),
        ("underscore bold, colon inside", f"__{key}:__ {value}"),
        ("underscore bold, colon outside", f"__{key}__: {value}"),
        ("bold + inline code", f"**{key}:** `{value}`"),
        ("bold outside + inline code", f"**{key}**: `{value}`"),
        ("bold + quotes", f"**{key}:** '{value}'"),
        ("bold, lower case key", f"**{key.lower()}:** {value}"),
        ("bold, upper case key", f"**{key.upper()}:** `{value}`"),
        ("bullet, plain", f"- {key}: {value}"),
        ("bullet, bold + code", f"- **{key}:** `{value}`"),
        ("star bullet, bold + code", f"* **{key}**: `{value}`"),
        ("ordered, bold + code", f"1. **{key}:** `{value}`"),
        ("blockquote, code", f"> {key}: `{value}`"),
        ("blockquote, bold + code", f"> **{key}:** `{value}`"),
        ("blockquote bullet, bold + code", f"> - **{key}:** `{value}`"),
        ("nested blockquote", f">> {key}: `{value}`"),
    ]


class Grammar(unittest.TestCase):
    """Parser level: what each spelling is read as."""

    def test_every_supported_form_is_read_for_branch(self) -> None:
        for key in BRANCH_KEYS:
            for name, line in forms(key, "feature/x"):
                with self.subTest(form=name, line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual([(b.value, b.line) for b in doc.branches], [("feature/x", 1)])
                    self.assertEqual(doc.warnings, [])

    def test_every_supported_form_is_read_for_every_revision_key(self) -> None:
        for key in REVISION_KEYS:
            for name, line in forms(key, VALUE):
                with self.subTest(key=key, form=name, line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual([(r.key, r.value, r.line) for r in doc.revisions],
                                     [(key.lower(), VALUE, 1)])
                    self.assertEqual(doc.warnings, [])

    def test_revision_values_are_lower_cased_but_branches_keep_their_case(self) -> None:
        doc = handoff_module.parse_handoff("**HEAD:** `ABC1234`\n**Branch:** `Release/V1`\n", "h.md")
        self.assertEqual([r.value for r in doc.revisions], ["abc1234"])
        self.assertEqual([b.value for b in doc.branches], ["Release/V1"])

    def test_bullets_keep_their_earlier_leniency_but_a_star_needs_a_gap(self) -> None:
        for line in ("-Branch: x", "+Branch: x", "1.Branch: x", "2)Branch: x", "-**Branch:** x", "*  Branch: x"):
            doc = handoff_module.parse_handoff(line + "\n", "h.md")
            self.assertEqual([b.value for b in doc.branches], ["x"], line)
        # `*Branch:*` is emphasis, never the bullet `*` followed by the value `*`.
        doc = handoff_module.parse_handoff("*Branch: x\n*Branch:* x\n", "h.md")
        self.assertEqual((doc.branches, len(doc.warnings)), ([], 2))

    def test_first_values_stay_available_for_informational_use(self) -> None:
        doc = handoff_module.parse_handoff("**Branch:** `a`\nBranch: b\n**HEAD:** `abc1234`\nHEAD: def5678\n", "h.md")
        self.assertEqual((doc.branch, doc.branch_line), ("a", 1))
        self.assertEqual((doc.head, doc.head_line), ("abc1234", 3))

    def test_every_decorated_line_is_counted_as_a_metadata_line(self) -> None:
        doc = handoff_module.parse_handoff("**Branch:** `a`\n\n- **HEAD:** `abc1234`\nBranch:\n", "h.md")
        self.assertEqual(doc.metadata_lines, [1, 3, 4])


class EmptyAndMalformed(unittest.TestCase):
    """A recognised key whose value cannot be read is named, never dropped."""

    def test_empty_values_are_named_for_every_key_and_notation(self) -> None:
        for key in BRANCH_KEYS + REVISION_KEYS:
            for line in (f"{key}:", f"{key}:   ", f"{key}: ` `", f"{key}: ''", f"{key}: \"\"",
                         f"**{key}:**", f"**{key}**:", f"**{key}:** ` `", f"- {key}:", f"> **{key}:**",
                         f"__{key}:__"):
                with self.subTest(line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual(len(doc.warnings), 1, doc.warnings)
                    self.assertTrue(doc.warnings[0].startswith("line 1: "), doc.warnings)
                    self.assertEqual(doc.branches + doc.revisions, [])

    def test_the_branch_warning_text_for_an_empty_value_is_unchanged(self) -> None:
        for line in ("Branch: ''", "Branch:", "**Branch:** ` `"):
            doc = handoff_module.parse_handoff(line + "\n", "h.md")
            self.assertEqual(doc.warnings, ["line 1: branch value is empty"], line)

    def test_unterminated_and_double_backtick_values_are_malformed(self) -> None:
        for key in BRANCH_KEYS + REVISION_KEYS:
            for line in (f"{key}: `main", f"{key}: ``", f"{key}: ``main``", f"{key}: ```main```", f"**{key}:** `main",
                         f"{key}: `"):
                with self.subTest(line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual(len(doc.warnings), 1, doc.warnings)
                    self.assertIn("malformed", doc.warnings[0])
                    self.assertEqual(doc.branches + doc.revisions, [])

    def test_non_hex_revisions_are_named_in_every_notation(self) -> None:
        for key in REVISION_KEYS:
            for line in (f"{key}: `zzzzzzz`", f"**{key}:** `main`", f"**{key}**: not-a-sha", f"{key}: `abc12`",
                         f"> - **{key}:** `{'a' * 41}`"):
                with self.subTest(line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual(len(doc.warnings), 1, doc.warnings)
                    self.assertIn("not a hex revision", doc.warnings[0])
                    self.assertEqual(doc.revisions, [])

    def test_unsupported_emphasis_around_a_key_is_named_not_dropped(self) -> None:
        for key in BRANCH_KEYS + REVISION_KEYS:
            for line in (f"**{key}: other**", f"*{key}:* other", f"_{key}:_ other", f"***{key}:*** other",
                         f"`{key}`: other", f"- *{key}*: other", f"> **{key}: other**"):
                with self.subTest(line=line):
                    doc = handoff_module.parse_handoff(line + "\n", "h.md")
                    self.assertEqual(len(doc.warnings), 1, doc.warnings)
                    self.assertIn("not read", doc.warnings[0])
                    self.assertEqual(doc.branches + doc.revisions, [])

    def test_one_warning_per_unreadable_line_with_its_own_line_number(self) -> None:
        doc = handoff_module.parse_handoff("Branch:\n\nHEAD: `\n**Commit: x**\n", "h.md")
        self.assertEqual([w.split(":")[0] for w in doc.warnings], ["line 1", "line 3", "line 4"])

    def test_a_bad_line_does_not_hide_a_good_one(self) -> None:
        doc = handoff_module.parse_handoff("Branch:\n**Branch:** `main`\n", "h.md")
        self.assertEqual([(b.value, b.line) for b in doc.branches], [("main", 2)])
        self.assertEqual(len(doc.warnings), 1)


class NotMetadata(unittest.TestCase):
    """Narrative and code are still never read."""

    def test_narrative_is_not_interpreted(self) -> None:
        for line in ("The Branch: other was merged yesterday", "We left the HEAD: `deadbee` alone",
                     "Previous HEAD: `deadbee`", "Previous **Branch:** `other`", "Commit message: fix it",
                     "Branch name: `other`", "Shared: `x`", "Heading: `y`", "The **Branch:** `other` is old",
                     "Branches: other", "Branch other", "Branch - other", "HEADS: `x`", "SHAs: `abc1234`"):
            with self.subTest(line=line):
                doc = handoff_module.parse_handoff(line + "\n", "h.md")
                self.assertEqual((doc.branches, doc.revisions, doc.warnings), ([], [], []))

    def test_fenced_and_indented_code_are_not_read_in_any_notation(self) -> None:
        text = ("Branch: main\n```\n**Branch:** `other`\n**HEAD:** `deadbee`\nBranch:\n**Commit: x**\n```\n"
                "~~~\n> **SHA:** `deadbee`\n~~~\n\n    **Branch:** `other2`\n    HEAD:\n")
        doc = handoff_module.parse_handoff(text, "h.md")
        self.assertEqual([b.value for b in doc.branches], ["main"])
        self.assertEqual((doc.revisions, doc.warnings), ([], []))

    def test_a_fence_inside_a_blockquote_or_list_item_still_hides_decorated_lines(self) -> None:
        text = "> ```\n> **Branch:** `other`\n> ```\n\n- ```\n  **HEAD:** `deadbee`\n  ```\n"
        doc = handoff_module.parse_handoff(text, "h.md")
        self.assertEqual((doc.branches, doc.revisions, doc.warnings), ([], [], []))

    def test_an_unclosed_fence_still_warns_about_hidden_decorated_lines(self) -> None:
        doc = handoff_module.parse_handoff("```\n**Branch:** `other`\n", "h.md")
        self.assertEqual(len(doc.warnings), 1)
        self.assertIn("never closed", doc.warnings[0])


class Contradictions(unittest.TestCase):
    """Preflight level, on a real synthetic repository whose branch is `main`."""

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, {"a.txt": "a\n"}, branch="main")
        self.head = head_of(self.repo)
        exclude_from_status(self.repo, "handoff.md")

    def run_text(self, text: str) -> preflight.PreflightReport:
        write(self.repo, "handoff.md", text)
        report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertEqual(report.errors, [])
        json.loads(to_json(report))
        to_markdown(report)
        return report

    def assertExit(self, text: str, code: int) -> preflight.PreflightReport:
        report = self.run_text(text)
        self.assertEqual(report.exit_code(), code,
                         f"{text!r}: {[(f.status, f.message) for f in report.findings]}")
        return report

    def test_baseline_correct_assertions_are_exit_0_in_every_notation(self) -> None:
        for _, branch_line in forms("Branch", "main"):
            self.assertExit(f"{branch_line}\nHEAD: {self.head}\n", 0)
        for key in REVISION_KEYS:
            for name, line in forms(key, self.head):
                with self.subTest(key=key, form=name):
                    self.assertExit(f"Branch: main\n{line}\n", 0)

    def test_the_four_reported_contradictions_are_exit_1(self) -> None:
        self.assertExit(f"Branch: main\nBranch: `other`\nHEAD: {self.head}\n", 1)
        self.assertExit(f"Branch: main\n**Branch:** other\nHEAD: {self.head}\n", 1)
        self.assertExit(f"Branch: main\nHEAD: {self.head}\nHEAD: `deadbee`\n", 1)

    def test_a_valid_branch_followed_by_an_empty_one_is_not_exit_0(self) -> None:
        report = self.assertExit(f"Branch: main\nBranch:\nHEAD: {self.head}\n", 3)
        self.assertTrue(any(f.subject == "metadata" and "empty" in f.message for f in report.findings))

    def test_contradiction_in_every_notation_pair_and_both_orders(self) -> None:
        wrong = {"Branch": "other"}
        for key in BRANCH_KEYS:
            for (n1, good), (n2, bad) in itertools.product(forms(key, "main")[::6], forms(key, wrong[key])[::6]):
                for order in ((good, bad), (bad, good)):
                    text = "\n".join(order) + f"\nHEAD: {self.head}\n"
                    report = self.run_text(text)
                    with self.subTest(forms=(n1, n2), order=order):
                        self.assertEqual(report.exit_code(), 1)
                        stale = [f for f in report.findings if f.status == "stale" and f.subject == "branch"]
                        self.assertEqual(len(stale), 1)
                        self.assertIn("'other'", stale[0].message)

    def test_revision_contradiction_in_every_key_notation_and_order(self) -> None:
        for key in REVISION_KEYS:
            for other_key in (REVISION_KEYS[(REVISION_KEYS.index(key) + 1) % 3],):
                for (n1, good), (n2, bad) in itertools.product(forms(key, self.head)[::7],
                                                               forms(other_key, "deadbee")[::7]):
                    for order in ((good, bad), (bad, good)):
                        text = "Branch: main\n" + "\n".join(order) + "\n"
                        report = self.run_text(text)
                        with self.subTest(keys=(key, other_key), forms=(n1, n2), order=order):
                            self.assertEqual(report.exit_code(), 1)
                            stale = [f for f in report.findings if f.status == "stale" and f.subject == "head"]
                            self.assertEqual(len(stale), 1)
                            self.assertIn("deadbee", stale[0].message)

    def test_the_failing_assertion_is_cited_by_its_own_line(self) -> None:
        report = self.run_text(f"Branch: main\n\n- **Branch:** `other`\nHEAD: {self.head}\n")
        stale = [f for f in report.findings if f.status == "stale"]
        self.assertEqual([f.evidence for f in stale], ["handoff:3"])

    def test_branch_comparison_is_still_case_sensitive(self) -> None:
        self.assertExit(f"**Branch:** `Main`\nHEAD: {self.head}\n", 1)
        self.assertExit(f"Branch: `MAIN`\nHEAD: {self.head}\n", 1)

    def test_revision_abbreviation_compatibility_is_unchanged(self) -> None:
        short, longer = self.head[:7], self.head
        for line in (f"**HEAD:** `{short}`", f"- **Commit:** `{short.upper()}`", f"SHA: `{longer}`",
                     f"**HEAD**: {short}"):
            self.assertExit(f"Branch: main\n{line}\n", 0)
        # An abbreviation that is not a prefix of HEAD is a contradiction, decorated or not.
        wrong = ("0" if self.head[0] != "0" else "1") + self.head[1:7]
        self.assertExit(f"Branch: main\n**HEAD:** `{wrong}`\n", 1)

    def test_unreadable_metadata_is_unknown_not_clean_in_every_notation(self) -> None:
        for bad in ("Branch:", "**Branch:**", "Branch: `", "Branch: ``x``", "**Branch: other**", "*Branch:* other",
                    "HEAD:", "**HEAD:** ` `", "HEAD: `zzzzzzz`", "Commit: `", "**SHA:** `xyz`", "**SHA: x**"):
            with self.subTest(line=bad):
                report = self.assertExit(f"Branch: main\nHEAD: {self.head}\n{bad}\n", 3)
                self.assertEqual(len([f for f in report.findings if f.subject == "metadata"]), 1)

    def test_an_unreadable_line_alone_leaves_the_result_unknown(self) -> None:
        report = self.assertExit(f"Branch:\nHEAD: {self.head}\n", 3)
        self.assertTrue(any(f.message == "no supported current branch assertion (Branch:) was found" for f in report.findings))
        report = self.assertExit("Branch: main\nHEAD: `\n", 3)
        self.assertTrue(any(f.message == "no supported current revision assertion (HEAD, Commit or SHA) was found" for f in report.findings))

    def test_a_contradiction_wins_over_unreadable_metadata(self) -> None:
        self.assertExit(f"Branch:\nBranch: `other`\nHEAD: {self.head}\n", 1)

    def test_fenced_decorated_contradictions_are_ignored_as_before(self) -> None:
        self.assertExit(f"Branch: main\nHEAD: {self.head}\n```\n**Branch:** `other`\nHEAD: `deadbee`\nBranch:\n```\n", 0)
        self.assertExit(f"Branch: main\nHEAD: {self.head}\n\n    **Branch:** `other`\n", 0)

    def test_narrative_decorated_text_is_ignored_as_before(self) -> None:
        self.assertExit(f"Branch: main\nHEAD: {self.head}\nThe **Branch:** `other` was deleted.\n"
                        "Previous HEAD: `deadbee`\n", 0)

    def test_detached_head_decorated_branch_is_unknown_not_stale(self) -> None:
        from helpers import git
        git(self.repo, "checkout", "-q", "--detach")
        report = self.assertExit(f"**Branch:** `main`\n**HEAD:** `{self.head}`\n", 3)
        self.assertFalse([f for f in report.findings if f.status == "stale"])

    def test_output_is_deterministic_and_order_independent(self) -> None:
        lines = ["Branch: main", "**Branch:** `other`", "Branch:", f"**HEAD:** `{self.head}`"]
        signatures = set()
        for perm in itertools.permutations(lines):
            report = self.run_text("\n".join(perm) + "\n")
            signatures.add((tuple(sorted((f.status, f.category, f.subject, f.message) for f in report.findings
                                         if f.subject != "metadata")), report.exit_code()))
        self.assertEqual({code for _, code in signatures}, {1})
        self.assertEqual(len(signatures), 1)
        first = to_json(self.run_text("\n".join(lines) + "\n"))
        self.assertEqual(first, to_json(self.run_text("\n".join(lines) + "\n")))

    def test_schema_versions_are_unchanged(self) -> None:
        from siftelo import manifest as manifest_module, report as report_module
        self.assertEqual(report_module.SCHEMA_VERSION, 3)
        self.assertEqual(manifest_module.SUPPORTED_VERSION, 1)


class CommandLine(unittest.TestCase):
    """The same contradictions through `cli.main`, as the installed command runs them."""

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name), {"a.txt": "a\n"}, branch="main")
        self.head = head_of(self.repo)
        exclude_from_status(self.repo, "handoff.md")

    def code_for(self, text: str) -> int:
        import contextlib
        import io
        write(self.repo, "handoff.md", text)
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.main(["--project-root", str(self.repo), "--handoff", "handoff.md", "--format", "json"])

    def test_exit_codes(self) -> None:
        head = f"HEAD: {self.head}\n"
        self.assertEqual(self.code_for(f"Branch: main\nBranch: `other`\n{head}"), 1)
        self.assertEqual(self.code_for(f"Branch: main\nBranch: other\n{head}"), 1)
        self.assertEqual(self.code_for(f"Branch: main\n{head}HEAD: `deadbee`\n"), 1)
        self.assertEqual(self.code_for(f"Branch: main\nBranch:\n{head}"), 3)
        self.assertEqual(self.code_for(f"**Branch:** `main`\n**HEAD:** `{self.head}`\n"), 0)


class Robustness(unittest.TestCase):
    def test_pathological_lines_are_linear_time(self) -> None:
        cases = ["*" * 200_000, "_" * 200_000, "`" * 200_000, "**" + "Branch:" * 30_000,
                 "**Branch:" + "*" * 200_000, "Branch: `" + "a" * 200_000, "> " * 5_000 + "Branch:",
                 "- " + "**Branch**:" * 20_000, "Branch:" + " " * 200_000 + "x", "HEAD: `" + "`" * 200_000]
        start = time.monotonic()
        for text in cases:
            handoff_module.parse_handoff(text + "\n", "h.md")
        self.assertLess(time.monotonic() - start, 5.0)

    def test_many_decorated_lines_are_handled_and_all_kept(self) -> None:
        doc = handoff_module.parse_handoff("".join(f"- **Branch:** `b{i}`\n" for i in range(5000)), "h.md")
        self.assertEqual(len(doc.branches), 5000)
        self.assertEqual(len([w for w in doc.warnings if "conflicting branch" in w]), 1)

    def test_unusual_characters_in_values_do_not_crash(self) -> None:
        for value in ("`‮`", "`\x00`", "`é`", "`\U0001F600`", " ", "`a\tb`"):
            doc = handoff_module.parse_handoff(f"**Branch:** {value}\n**HEAD:** {value}\n", "h.md")
            self.assertIsInstance(doc.warnings, list)


if __name__ == "__main__":
    unittest.main()
