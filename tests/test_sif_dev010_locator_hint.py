"""SIF-DEV-010: a source-location suffix on an evidence path (`src/a.py:42`, `src/a.py#L10`) gets an actionable hint.

Agents write `file:line` references everywhere. In an Evidence section such a reference is rejected as "colon in path"
(the colon can name an NTFS alternate data stream), which exits 1, and `file#L10` in backticks is reported missing.
The classification is a security-boundary rule and is NOT changed here: status, category, message, count and exit
code stay exactly as before. Only the `suggestion` text gains one sentence that says what to write instead.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from exetav import preflight


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name), {"src/parser.py": "x = 1\n", "README.md": "r\n"})
        exclude_from_status(self.repo, "handoff.md")
        self.head = head_of(self.repo)

    def _check(self, evidence_lines: list[str]):
        body = f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n" + "".join(f"- {x}\n" for x in evidence_lines)
        write(self.repo, "handoff.md", body)
        return preflight.run_preflight(self.repo, "handoff.md")

    def _one(self, report, subject: str):
        found = [f for f in report.findings if f.subject == subject]
        self.assertEqual(len(found), 1, [f.subject for f in report.findings])
        return found[0]


class ColonLocator(_Base):
    def test_line_suffix_keeps_status_and_message_and_names_the_fix(self) -> None:
        report = self._check(["`src/parser.py:42`"])
        f = self._one(report, "src/parser.py:42")
        self.assertEqual((f.status, f.category), ("rejected", "reference"))
        self.assertEqual(f.message, "colon in path rejected: 'src/parser.py:42'")
        self.assertTrue(f.suggestion.startswith("Use a path inside the project root."))
        self.assertIn("source-line locator", f.suggestion)
        self.assertIn("'src/parser.py'", f.suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_range_and_column_suffixes_get_the_hint(self) -> None:
        for target in ("src/parser.py:10-20", "src/parser.py:10:5", "src/parser.py:7"):
            with self.subTest(target=target):
                f = self._one(self._check([f"`{target}`"]), target)
                self.assertEqual(f.status, "rejected")
                self.assertIn("source-line locator", f.suggestion)
                self.assertIn("'src/parser.py'", f.suggestion)

    def test_a_link_with_a_line_suffix_gets_the_hint(self) -> None:
        f = self._one(self._check(["[p](src/parser.py:42)"]), "src/parser.py:42")
        self.assertEqual(f.status, "rejected")
        self.assertIn("source-line locator", f.suggestion)

    def test_a_real_alternate_data_stream_gets_no_locator_hint(self) -> None:
        for target in ("src/parser.py:secret", "src/parser.py::$DATA", "src/parser.py:", "docs/a:b.md", "src/parser.py:42x"):
            with self.subTest(target=target):
                report = self._check([f"`{target}`"])
                f = [x for x in report.findings if x.category == "reference"]
                self.assertEqual(len(f), 1)
                self.assertEqual(f[0].status, "rejected")
                self.assertEqual(f[0].suggestion, "Use a path inside the project root.")

    def test_a_bare_number_suffix_with_no_path_gets_no_hint(self) -> None:
        # `:42` has no path in front of it; an empty example would be wrong.
        report = self._check(["`./x:42`"])
        f = [x for x in report.findings if x.category == "reference"]
        self.assertEqual(f[0].suggestion.count("source-line locator"), 1)
        self.assertIn("'./x'", f[0].suggestion)

    def test_a_plain_path_is_untouched(self) -> None:
        report = self._check(["`src/parser.py`"])
        f = self._one(report, "src/parser.py")
        self.assertEqual((f.status, f.message, f.suggestion), ("verified_metadata", "referenced file exists", None))
        self.assertEqual(report.exit_code(), 0)


class FragmentLocator(_Base):
    def test_backticked_fragment_stays_stale_and_names_the_fix(self) -> None:
        report = self._check(["`src/parser.py#L10`"])
        f = self._one(report, "src/parser.py#L10")
        self.assertEqual((f.status, f.message), ("stale", "referenced path does not exist"))
        self.assertTrue(f.suggestion.startswith("Update or remove the reference in the handoff."))
        self.assertIn("fragment", f.suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_a_link_fragment_is_still_stripped_and_verifies(self) -> None:
        report = self._check(["[p](src/parser.py#L10)"])
        f = self._one(report, "src/parser.py")
        self.assertEqual(f.status, "verified_metadata")
        self.assertEqual(report.exit_code(), 0)

    def test_a_missing_path_without_a_fragment_keeps_its_text(self) -> None:
        f = self._one(self._check(["`src/missing.py`"]), "src/missing.py")
        # EXE-DEV-001: the lookup sentence is added; there is still no fragment hint.
        self.assertEqual(f.suggestion, "Update or remove the reference in the handoff. Looked for 'src/missing.py' "
                                       "(relative to the project root; a backticked path is not resolved from the "
                                       "handoff's directory).")
        self.assertNotIn("fragment", f.suggestion)


if __name__ == "__main__":
    unittest.main()
