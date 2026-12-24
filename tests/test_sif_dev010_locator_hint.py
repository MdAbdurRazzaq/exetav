"""SIF-DEV-010: a source-location suffix that is rejected or reported missing gets an actionable hint.

Changed by EXE-DEV-010: well-formed `:line` and `#L` suffixes are now removed before the path is checked, so the
hint applies only to the malformed forms. A link's other fragments are removed as before.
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
    # EXE-DEV-010: a well-formed suffix is now removed and the path checked (test_exe_dev010_line_references.py).
    # The hint remains for a suffix that is not well formed and therefore stays rejected.
    def test_a_well_formed_suffix_is_checked_as_a_path(self) -> None:
        for line in ("`src/parser.py:42`", "`src/parser.py:10-20`", "`src/parser.py:10:5`", "[p](src/parser.py:42)"):
            with self.subTest(line=line):
                report = self._check([line])
                f = self._one(report, "src/parser.py")
                self.assertEqual(f.status, "verified_metadata")
                self.assertIn("was not checked", f.message)
                self.assertEqual(report.exit_code(), 0)

    def test_a_malformed_suffix_stays_rejected_and_names_the_fix(self) -> None:
        for target in ("src/parser.py:0", "src/parser.py:20-10"):
            with self.subTest(target=target):
                report = self._check([f"`{target}`"])
                f = self._one(report, target)
                self.assertEqual((f.status, f.category), ("rejected", "reference"))
                self.assertEqual(f.message, f"colon in path rejected: '{target}'")
                self.assertTrue(f.suggestion.startswith("Use a path inside the project root."))
                self.assertIn("source-line locator", f.suggestion)
                self.assertIn("'src/parser.py'", f.suggestion)
                self.assertEqual(report.exit_code(), 1)

    def test_a_real_alternate_data_stream_gets_no_locator_hint(self) -> None:
        for target in ("src/parser.py:secret", "src/parser.py::$DATA", "src/parser.py:", "docs/a:b.md", "src/parser.py:42x"):
            with self.subTest(target=target):
                report = self._check([f"`{target}`"])
                f = [x for x in report.findings if x.category == "reference"]
                self.assertEqual(len(f), 1)
                self.assertEqual(f[0].status, "rejected")
                self.assertEqual(f[0].suggestion, "Use a path inside the project root.")

    def test_a_plain_path_is_untouched(self) -> None:
        report = self._check(["`src/parser.py`"])
        f = self._one(report, "src/parser.py")
        self.assertEqual((f.status, f.message, f.suggestion), ("verified_metadata", "referenced file exists", None))
        self.assertEqual(report.exit_code(), 0)


class FragmentLocator(_Base):
    def test_a_malformed_backticked_fragment_stays_stale_and_names_the_fix(self) -> None:
        report = self._check(["`src/parser.py#intro`"])
        f = self._one(report, "src/parser.py#intro")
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
