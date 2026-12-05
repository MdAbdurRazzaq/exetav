"""SIF-B18 unit tests for `siftelo.casecheck` with an injected, platform-independent file-system view.

No real file is touched: a fake file system implements the three operations `casecheck` is allowed to use
(`entries`, `same_object`; `exists` remains on the double only to model aliases) and can behave as a case-sensitive file system, a case-insensitive one,
or one that is also Unicode-normalization-insensitive (macOS style). These tests therefore run identically on
Windows, Linux and macOS.

Written before the production change; against the unmodified v0.2.0 tree they fail because the module does
not exist (RED). The integration tests in `test_sif_b18_exact_case.py` establish RED on real behaviour.

Outcome vocabulary under test (see the module docstring):
    exact       every component equals a directory entry
    mismatch    positively established: exactly one entry differs only by letter case and the file system
                confirms it is the same object
    uncertain   resolves, but the spelling could not be confirmed (ambiguity, normalization alias, a limit)
    unreadable  a directory could not be listed (an access failure)
"""
from __future__ import annotations

import os
import unicodedata
import unittest
from pathlib import Path

from helpers import temp_dir  # noqa: F401  (puts ../src on sys.path before siftelo is imported)
from siftelo import casecheck
from siftelo.casecheck import EXACT, MISMATCH, UNCERTAIN, UNREADABLE, CaseVerifier


class FakeFS:
    """A tree of directory-name -> entry names, with selectable name-equivalence rules."""

    def __init__(self, tree: dict[str, list[str]], *, insensitive: bool, normalize=None, fold=str.casefold,
                 unreadable: tuple[str, ...] = (), same: bool | None = True, exists_unknown: bool = False) -> None:
        self.tree = tree
        self.insensitive = insensitive
        self.normalize = normalize or (lambda s: s)
        self.fold = fold
        self.unreadable = unreadable
        self.same = same
        self.exists_unknown = exists_unknown
        self.root: Path | None = None
        self.entry_calls: list[str] = []
        self.exists_calls: list[str] = []

    def _key(self, name: str) -> str:
        n = self.normalize(name)
        return self.fold(n) if self.insensitive else n

    def _rel(self, path: Path) -> list[str]:
        assert self.root is not None
        return list(path.relative_to(self.root).parts)

    def _canonical(self, parts: list[str]) -> tuple[str, ...] | None:
        cur = ""
        out: list[str] = []
        for part in parts:
            names = self.tree.get(cur)
            if names is None:
                return None
            hits = [n for n in names if self._key(n) == self._key(part)]
            if not hits:
                return None
            out.append(hits[0])
            cur = "/".join(out)
        return tuple(out)

    # --- the FileSystemView protocol
    def entries(self, directory: Path):
        rel = "/".join(self._rel(directory))
        self.entry_calls.append(rel)
        if rel in self.unreadable:
            raise PermissionError(13, "Permission denied")
        yield from list(self.tree[rel])

    def exists(self, path: Path):
        self.exists_calls.append("/".join(self._rel(path)))
        if self.exists_unknown:
            return None
        return self._canonical(self._rel(path)) is not None

    def same_object(self, first: Path, second: Path):
        if self.same is not True:
            return self.same
        a, b = self._canonical(self._rel(first)), self._canonical(self._rel(second))
        if a is None or b is None:
            return None
        return a == b


def verifier(fs: FakeFS, **limits) -> CaseVerifier:
    v = CaseVerifier(Path(os.path.realpath(os.getcwd())) / "siftelo-fake-root", filesystem=fs, **limits)
    fs.root = v.root
    return v


TREE = {
    "": ["docs", "README.md", "Makefile"],
    "docs": ["log.txt", "Sub", "notes.md"],
    "docs/Sub": ["Deep.txt"],
}


class ExactSpelling(unittest.TestCase):
    def test_case_sensitive_directory_is_exact_because_an_entry_equals_the_name(self) -> None:
        # SIF-DEV-002A R01: the absence of a case variant proves nothing, so the listing is always read.
        fs = FakeFS(TREE, insensitive=False)
        result = verifier(fs).verify(["docs", "Sub", "Deep.txt"])
        self.assertEqual(result.outcome, EXACT)
        self.assertEqual(sorted(set(fs.entry_calls)), ["", "docs", "docs/Sub"])
        self.assertEqual(fs.exists_calls, [])

    def test_insensitive_directory_is_confirmed_by_listing(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        result = verifier(fs).verify(["docs", "Sub", "Deep.txt"])
        self.assertEqual(result.outcome, EXACT)
        self.assertEqual(sorted(set(fs.entry_calls)), ["", "docs", "docs/Sub"])

    def test_empty_and_dot_components_are_ignored(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        self.assertEqual(verifier(fs).verify(["", ".", "docs", ".", "log.txt"]).outcome, EXACT)
        self.assertEqual(verifier(fs).verify([]).outcome, EXACT)

    def test_name_without_ascii_letters_is_listed(self) -> None:
        fs = FakeFS({"": ["123", "日本語"]}, insensitive=True)
        self.assertEqual(verifier(fs).verify(["日本語"]).outcome, EXACT)
        self.assertEqual(fs.exists_calls, [])
        self.assertEqual(fs.entry_calls, [""])


class WrongCase(unittest.TestCase):
    def test_single_component_mismatch_names_the_real_spelling(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        result = verifier(fs).verify(["docs", "LOG.txt"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "docs/log.txt"))

    def test_nested_mismatch_in_every_component(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        result = verifier(fs).verify(["DOCS", "sub", "deep.TXT"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "docs/Sub/Deep.txt"))

    def test_mismatch_in_the_middle_only(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        result = verifier(fs).verify(["docs", "SUB", "Deep.txt"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "docs/Sub/Deep.txt"))

    def test_case_sensitive_directory_never_reports_a_mismatch_for_an_existing_path(self) -> None:
        # On a case-sensitive file system a wrongly cased path does not resolve, so the caller never asks.
        fs = FakeFS(TREE, insensitive=False)
        self.assertEqual(verifier(fs).verify(["docs", "log.txt"]).outcome, EXACT)

    def test_case_only_rename_old_and_new_listing(self) -> None:
        before = FakeFS({"": ["Report"], "Report": ["Log.txt"]}, insensitive=True)
        self.assertEqual(verifier(before).verify(["Report", "Log.txt"]).outcome, EXACT)
        after = FakeFS({"": ["report"], "report": ["log.txt"]}, insensitive=True)
        old = verifier(after).verify(["Report", "Log.txt"])
        self.assertEqual((old.outcome, old.actual), (MISMATCH, "report/log.txt"))
        self.assertEqual(verifier(after).verify(["report", "log.txt"]).outcome, EXACT)

    def test_mismatch_stays_a_mismatch_when_a_later_directory_cannot_be_listed(self) -> None:
        fs = FakeFS(TREE, insensitive=True, unreadable=("docs/Sub",))
        result = verifier(fs).verify(["DOCS", "Sub", "Deep.txt"])
        self.assertEqual(result.outcome, MISMATCH)
        self.assertEqual(result.actual, "docs/Sub/Deep.txt")


class UnicodeAndFolding(unittest.TestCase):
    def test_non_ascii_letter_case_difference_is_found_by_listing(self) -> None:
        fs = FakeFS({"": ["docs"], "docs": ["CAFÉ.txt"]}, insensitive=True)
        result = verifier(fs).verify(["docs", "café.txt"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "docs/CAFÉ.txt"))

    def test_sharp_s_alias_confirmed_by_the_file_system_is_a_mismatch(self) -> None:
        fs = FakeFS({"": ["STRASSE.TXT"]}, insensitive=True)
        result = verifier(fs).verify(["Straße.txt"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "STRASSE.TXT"))

    def test_turkish_dotless_i_is_not_assumed_to_fold_to_i(self) -> None:
        # A (hypothetical Turkish-locale) file system that treats `I` and dotless `ı` as one letter. Python's
        # `casefold` does not, so the module must not name a candidate by folding on its own authority.
        fs = FakeFS({"": ["ı.txt"]}, insensitive=True, fold=lambda s: s.lower().replace("ı", "i"))
        result = verifier(fs).verify(["I.txt"])
        self.assertEqual(result.outcome, UNCERTAIN, "no folding assumption may name a candidate here")

    def test_normalization_alias_is_uncertain_not_verified(self) -> None:
        nfc, nfd = "café.txt", unicodedata.normalize("NFD", "café.txt")
        self.assertNotEqual(nfc, nfd)
        fs = FakeFS({"": [nfd]}, insensitive=True, normalize=lambda s: unicodedata.normalize("NFC", s))
        result = verifier(fs).verify([nfc])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("normalization", result.reason or "")

    def test_names_are_never_normalised_before_comparison(self) -> None:
        nfc, nfd = "café.txt", unicodedata.normalize("NFD", "café.txt")
        fs = FakeFS({"": [nfc, nfd]}, insensitive=False)
        self.assertEqual(verifier(fs).verify([nfd]).outcome, EXACT)
        fs2 = FakeFS({"": [nfc, nfd]}, insensitive=True, normalize=lambda s: unicodedata.normalize("NFC", s))
        self.assertEqual(verifier(fs2).verify([nfd]).outcome, EXACT, "an exact entry exists, so no alias applies")

    def test_windows_short_name_alias_is_uncertain(self) -> None:
        fs = FakeFS({"": ["Program Files"]}, insensitive=True)
        fs.same_object = lambda a, b: None
        self.assertEqual(verifier(fs).verify(["PROGRA~1"]).outcome, UNCERTAIN)


class AmbiguityAndConfirmation(unittest.TestCase):
    def test_two_case_variants_and_no_exact_entry_is_ambiguous(self) -> None:
        fs = FakeFS({"": ["A.txt", "a.TXT"]}, insensitive=True)
        result = verifier(fs).verify(["a.txt"])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("several entries", result.reason or "")

    def test_unconfirmed_identity_is_uncertain(self) -> None:
        for same in (False, None):
            with self.subTest(same=same):
                fs = FakeFS({"": ["LOG.TXT"]}, insensitive=True, same=same)
                self.assertEqual(verifier(fs).verify(["log.txt"]).outcome, UNCERTAIN)

    def test_exact_entry_wins_over_a_differently_cased_sibling(self) -> None:
        fs = FakeFS({"": ["a.txt", "A.txt"]}, insensitive=True)
        self.assertEqual(verifier(fs).verify(["a.txt"]).outcome, EXACT)


class AccessFailures(unittest.TestCase):
    def test_unlistable_directory_is_unreadable_not_verified(self) -> None:
        fs = FakeFS(TREE, insensitive=True, unreadable=("docs",))
        result = verifier(fs).verify(["docs", "log.txt"])
        self.assertEqual(result.outcome, UNREADABLE)
        self.assertIsInstance(result.error, PermissionError)

    def test_failure_is_cached_and_not_retried(self) -> None:
        fs = FakeFS(TREE, insensitive=True, unreadable=("docs",))
        v = verifier(fs)
        v.verify(["docs", "log.txt"])
        v.verify(["docs", "notes.md"])
        self.assertEqual(fs.entry_calls.count("docs"), 1)


class WorkBounds(unittest.TestCase):
    def test_listings_are_cached_across_references(self) -> None:
        fs = FakeFS(TREE, insensitive=True)
        v = verifier(fs)
        for ref in (["docs", "log.txt"], ["docs", "notes.md"], ["docs", "Sub", "Deep.txt"], ["README.md"]):
            self.assertEqual(v.verify(ref).outcome, EXACT)
        self.assertEqual(sorted(fs.entry_calls), ["", "docs", "docs/Sub"])

    def test_directory_larger_than_the_per_directory_limit_is_uncertain(self) -> None:
        fs = FakeFS({"": [f"f{i}.txt" for i in range(6)]}, insensitive=True)
        v = verifier(fs, max_directory_entries=5)
        result = v.verify(["f0.txt"])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("more than 5 entries", result.reason or "")
        v.verify(["f1.txt"])
        self.assertEqual(fs.entry_calls, [""], "the oversized directory is remembered, not re-read")

    def test_directory_exactly_at_the_limit_is_accepted(self) -> None:
        fs = FakeFS({"": [f"f{i}.txt" for i in range(5)]}, insensitive=True)
        self.assertEqual(verifier(fs, max_directory_entries=5).verify(["f4.txt"]).outcome, EXACT)

    def test_total_entry_budget_is_shared_across_directories(self) -> None:
        fs = FakeFS({"": ["a", "b"], "a": ["x1", "x2", "x3"], "b": ["y1", "y2", "y3"]}, insensitive=True)
        v = verifier(fs, max_total_entries=6)
        self.assertEqual(v.verify(["a", "x1"]).outcome, EXACT)  # 2 + 3 entries
        second = v.verify(["b", "y1"])
        self.assertEqual(second.outcome, UNCERTAIN)
        self.assertIn("work limit", second.reason or "")

    def test_directory_scan_budget(self) -> None:
        fs = FakeFS({"": ["a", "b"], "a": ["x"], "b": ["y"]}, insensitive=True)
        v = verifier(fs, max_directory_scans=2)
        self.assertEqual(v.verify(["a", "x"]).outcome, EXACT)  # root + a
        third = v.verify(["b", "y"])  # b needs a third listing
        self.assertEqual(third.outcome, UNCERTAIN)
        self.assertIn("work limit", third.reason or "")
        self.assertEqual(v.verify(["a", "x"]).outcome, EXACT, "cached listings stay usable after the budget is spent")

    def test_component_limit(self) -> None:
        fs = FakeFS({"": ["a"], "a": ["b"], "a/b": ["c"]}, insensitive=True)
        result = verifier(fs, max_components=2).verify(["a", "b", "c"])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("components", result.reason or "")
        self.assertEqual(fs.entry_calls, [])
        self.assertEqual(fs.exists_calls, [])

    def test_module_defaults_are_explicit_positive_bounds(self) -> None:
        for name in ("MAX_COMPONENTS", "MAX_DIRECTORY_ENTRIES", "MAX_TOTAL_ENTRIES", "MAX_DIRECTORY_SCANS"):
            self.assertGreater(getattr(casecheck, name), 0, name)
        self.assertGreater(casecheck.MAX_TOTAL_ENTRIES, casecheck.MAX_DIRECTORY_ENTRIES)


class OsFileSystemGuards(unittest.TestCase):
    def test_same_object_refuses_to_confirm_without_stable_identifiers(self) -> None:
        from unittest import mock
        fake = os.stat_result((0o100644, 0, 5, 1, 0, 0, 0, 0, 0, 0))  # st_ino == 0
        with mock.patch.object(os, "stat", return_value=fake):
            self.assertIsNone(casecheck.OsFileSystem().same_object(Path("a"), Path("b")))

    def test_real_directory_listing_returns_names_only(self) -> None:
        with temp_dir() as tmp:
            base = Path(tmp)
            (base / "One.txt").write_text("x", encoding="utf-8")
            (base / "sub").mkdir()
            self.assertEqual(sorted(casecheck.OsFileSystem().entries(base)), ["One.txt", "sub"])


if __name__ == "__main__":
    unittest.main()
