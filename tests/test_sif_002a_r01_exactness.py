"""SIF-DEV-002A R01: the absence of one ASCII case variant does not prove exact filename identity.

Independent review finding. With the actual `CaseVerifier` and the `FakeFS` test double of
`test_sif_b18_casecheck_units.py`, configured as a file system that is case-sensitive but insensitive to
Unicode normalization, a file stored as `café.txt` (composed) that is referenced as `cafe\\u0301.txt`
(decomposed) resolves, yet its spelling is not the directory entry. The v0.3.0 first draft returned `exact`
without reading the directory, because the ASCII-toggled variant (`CAFe\\u0301.TXT`) does not exist.

These are simulated-file-system tests (`FakeFS`). They run on every platform and are NOT a reproduction on a
real macOS volume. Written before the production change: they fail against the SIF-DEV-002 tree (RED).

Contract under test: a component is `exact` only when the directory listing contains an entry that equals the
spelled name. Normalization aliases, short-name aliases and any other resolving-but-unlisted spelling are
`uncertain`; an unlistable directory is `unreadable`; an exhausted work bound is `uncertain`. Nothing is
accepted from the mere absence of a probe variant.
"""
from __future__ import annotations

import unicodedata
import unittest
from pathlib import Path

from helpers import temp_dir  # noqa: F401  (puts ../src on sys.path before siftelo is imported)
from siftelo import casecheck
from siftelo.casecheck import EXACT, MISMATCH, UNCERTAIN, UNREADABLE
from test_sif_b18_casecheck_units import FakeFS, verifier

COMPOSED = "café.txt"
DECOMPOSED = unicodedata.normalize("NFD", COMPOSED)


def nfc(name: str) -> str:
    return unicodedata.normalize("NFC", name)


class NormalizationAliasOnCaseSensitiveFileSystem(unittest.TestCase):
    """The reviewer's reproduction: case-sensitive, normalization-insensitive."""

    def test_the_two_spellings_really_differ(self) -> None:
        self.assertNotEqual(COMPOSED, DECOMPOSED)
        self.assertEqual(nfc(COMPOSED), nfc(DECOMPOSED))

    def test_decomposed_reference_to_a_composed_entry_is_not_exact(self) -> None:
        fs = FakeFS({"": [COMPOSED]}, insensitive=False, normalize=nfc)
        v = verifier(fs)
        self.assertTrue(fs.exists(v.root / DECOMPOSED), "precondition: the alias resolves")
        fs.exists_calls.clear()
        result = v.verify([DECOMPOSED])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("normalization", result.reason or "")

    def test_composed_reference_to_a_decomposed_entry_is_not_exact(self) -> None:
        fs = FakeFS({"": [DECOMPOSED]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify([COMPOSED]).outcome, UNCERTAIN)

    def test_exact_composed_spelling_is_still_exact(self) -> None:
        fs = FakeFS({"": [COMPOSED]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify([COMPOSED]).outcome, EXACT)

    def test_exact_decomposed_spelling_is_still_exact(self) -> None:
        fs = FakeFS({"": [DECOMPOSED]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify([DECOMPOSED]).outcome, EXACT)

    def test_alias_in_a_middle_directory_component_is_not_exact(self) -> None:
        tree = {"": ["docs", "café"], "café": ["inner.txt"], "docs": ["x.txt"]}
        fs = FakeFS(tree, insensitive=False, normalize=nfc)
        result = verifier(fs).verify(["café", "inner.txt"])
        self.assertEqual(result.outcome, UNCERTAIN)

    def test_alias_in_the_last_component_after_exact_directories_is_not_exact(self) -> None:
        fs = FakeFS({"": ["docs"], "docs": ["Sub"], "docs/Sub": [COMPOSED]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify(["docs", "Sub", DECOMPOSED]).outcome, UNCERTAIN)

    def test_alias_that_is_also_a_case_variant_stays_uncertain(self) -> None:
        # Composed `CAFÉ.TXT` entry, decomposed lower-case reference: neither exact nor a confirmed case difference.
        fs = FakeFS({"": [nfc("CAFÉ.TXT")]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify([DECOMPOSED]).outcome, UNCERTAIN)

    def test_names_without_ascii_letters_are_checked_too(self) -> None:
        alias_pair = (nfc("é"), unicodedata.normalize("NFD", "é"))
        fs = FakeFS({"": [alias_pair[0]]}, insensitive=False, normalize=nfc)
        self.assertEqual(verifier(fs).verify([alias_pair[1]]).outcome, UNCERTAIN)


class ShortNameAndOtherUnlistedAliases(unittest.TestCase):
    def _fs_with_alias(self, tree, alias: str, real: str, **kw) -> FakeFS:
        """A case-sensitive file system on which `alias` also resolves (a Windows 8.3 short name, say)."""
        fs = FakeFS(tree, insensitive=False, **kw)
        original = fs.exists

        def exists(path):
            if path.name == alias:
                return True
            return original(path)

        fs.exists = exists
        return fs

    def test_short_name_alias_is_uncertain_even_when_no_case_variant_exists(self) -> None:
        fs = self._fs_with_alias({"": ["Program Files"]}, "PROGRA~1", "Program Files")
        result = verifier(fs).verify(["PROGRA~1"])
        self.assertEqual(result.outcome, UNCERTAIN)

    def test_short_name_alias_in_a_middle_component(self) -> None:
        fs = self._fs_with_alias({"": ["Program Files"], "Program Files": ["app.exe"]}, "PROGRA~1", "Program Files")
        self.assertEqual(verifier(fs).verify(["PROGRA~1", "app.exe"]).outcome, UNCERTAIN)

    def test_trailing_dot_alias_is_uncertain(self) -> None:
        fs = self._fs_with_alias({"": ["report.txt"]}, "report.txt.", "report.txt")
        self.assertEqual(verifier(fs).verify(["report.txt."]).outcome, UNCERTAIN)


class CaseSensitiveFileSystemStillListsBeforeAcceptingSpelling(unittest.TestCase):
    TREE = {"": ["docs", "README.md"], "docs": ["log.txt", "Sub"], "docs/Sub": ["Deep.txt"]}

    def test_exact_spelling_is_proved_by_the_listing_not_by_a_probe(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False)
        result = verifier(fs).verify(["docs", "Sub", "Deep.txt"])
        self.assertEqual(result.outcome, EXACT)
        self.assertEqual(sorted(fs.entry_calls), ["", "docs", "docs/Sub"])
        self.assertEqual(fs.exists_calls, [], "no speculative lstat probe is made")

    def test_listings_remain_cached_on_a_case_sensitive_file_system(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False)
        v = verifier(fs)
        for ref in (["docs", "log.txt"], ["docs", "Sub", "Deep.txt"], ["README.md"], ["docs", "log.txt"]):
            self.assertEqual(v.verify(ref).outcome, EXACT)
        self.assertEqual(sorted(fs.entry_calls), ["", "docs", "docs/Sub"])
        self.assertEqual(v.scans_done, 3)

    def test_case_insensitive_file_system_behaviour_is_unchanged(self) -> None:
        fs = FakeFS(self.TREE, insensitive=True)
        wrong = verifier(fs).verify(["DOCS", "sub", "deep.TXT"])
        self.assertEqual((wrong.outcome, wrong.actual), (MISMATCH, "docs/Sub/Deep.txt"))
        self.assertEqual(verifier(fs).verify(["docs", "Sub", "Deep.txt"]).outcome, EXACT)

    def test_unlistable_directory_is_unreadable_not_exact_on_a_case_sensitive_file_system(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False, unreadable=("docs",))
        result = verifier(fs).verify(["docs", "log.txt"])
        self.assertEqual(result.outcome, UNREADABLE)
        self.assertIsInstance(result.error, PermissionError)

    def test_unlistable_directory_after_exact_components_does_not_leak_an_exact_result(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False, unreadable=("docs/Sub",))
        self.assertEqual(verifier(fs).verify(["docs", "Sub", "Deep.txt"]).outcome, UNREADABLE)

    def test_a_mismatch_found_earlier_survives_a_later_unreadable_directory(self) -> None:
        fs = FakeFS(self.TREE, insensitive=True, unreadable=("docs/Sub",))
        result = verifier(fs).verify(["DOCS", "Sub", "Deep.txt"])
        self.assertEqual((result.outcome, result.actual), (MISMATCH, "docs/Sub/Deep.txt"))


class ResourceLimitsAreNotBypassed(unittest.TestCase):
    TREE = {"": ["a", "b"], "a": ["x"], "b": ["y"]}

    def test_scan_budget_exhaustion_is_uncertain_on_a_case_sensitive_file_system(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False)
        v = verifier(fs, max_directory_scans=0)
        result = v.verify(["a", "x"])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("work limit", result.reason or "")

    def test_scan_budget_is_shared_and_cached_listings_stay_usable(self) -> None:
        fs = FakeFS(self.TREE, insensitive=False)
        v = verifier(fs, max_directory_scans=2)
        self.assertEqual(v.verify(["a", "x"]).outcome, EXACT)
        self.assertEqual(v.verify(["b", "y"]).outcome, UNCERTAIN)
        self.assertEqual(v.verify(["a", "x"]).outcome, EXACT)

    def test_oversized_directory_is_uncertain_on_a_case_sensitive_file_system(self) -> None:
        fs = FakeFS({"": [f"f{i}.txt" for i in range(6)]}, insensitive=False)
        result = verifier(fs, max_directory_entries=5).verify(["f0.txt"])
        self.assertEqual(result.outcome, UNCERTAIN)
        self.assertIn("more than 5 entries", result.reason or "")

    def test_total_entry_budget_is_uncertain_on_a_case_sensitive_file_system(self) -> None:
        fs = FakeFS({"": ["a", "b"], "a": ["x1", "x2", "x3"], "b": ["y1", "y2", "y3"]}, insensitive=False)
        v = verifier(fs, max_total_entries=6)
        self.assertEqual(v.verify(["a", "x1"]).outcome, EXACT)
        self.assertEqual(v.verify(["b", "y1"]).outcome, UNCERTAIN)

    def test_component_limit_is_unchanged(self) -> None:
        fs = FakeFS({"": ["a"], "a": ["b"], "a/b": ["c"]}, insensitive=False)
        self.assertEqual(verifier(fs, max_components=2).verify(["a", "b", "c"]).outcome, UNCERTAIN)
        self.assertEqual(fs.entry_calls, [])

    def test_there_is_no_probe_budget_any_more(self) -> None:
        self.assertFalse(hasattr(casecheck, "MAX_PROBES"))
        with self.assertRaises(TypeError):
            casecheck.CaseVerifier(Path("."), max_probes=0)  # type: ignore[call-arg]


class RealFileSystemStillAgrees(unittest.TestCase):
    """The real `OsFileSystem` on the platform running the tests (an exact name is exact, wherever it runs)."""

    def test_real_exact_names_are_exact_and_listings_are_cached(self) -> None:
        with temp_dir() as tmp:
            base = Path(tmp)
            (base / "docs" / "Sub").mkdir(parents=True)
            (base / "docs" / "Sub" / "Deep.txt").write_text("x", encoding="utf-8")
            (base / COMPOSED).write_text("x", encoding="utf-8")
            v = casecheck.CaseVerifier(base)
            self.assertEqual(v.verify(["docs", "Sub", "Deep.txt"]).outcome, EXACT)
            self.assertEqual(v.verify([COMPOSED]).outcome, EXACT)
            self.assertEqual(v.verify(["docs", "Sub", "Deep.txt"]).outcome, EXACT)
            self.assertEqual(v.scans_done, 3)  # root, docs, docs/Sub; the repeat is cached


if __name__ == "__main__":
    unittest.main()
