"""SIF-DEV-002A R04: `_parse_status_z` must accept exactly the status pairs Git documents.

Independent review finding: the extracted parser accepted the malformed combination `?M`, because it only
checked that each of the two status characters belonged to a set of letters.

Git's documented `--porcelain=v1` status pairs (git-status(1), "Short Format" and "Porcelain Format Version 1"):

    X          Y     Meaning
    -------------------------------------------------
              [AMD]  not updated
    M        [ MTD]  updated in index
    T        [ MTD]  type changed in index
    A        [ MTD]  added to index
    D                deleted from index
    R        [ MTD]  renamed in index
    C        [ MTD]  copied in index
    [MTARC]          index and work tree matches
    [ MTARC]    M    work tree changed since index
    [ MTARC]    T    type changed in work tree since index
    [ MTARC]    D    deleted in work tree
                R    renamed in work tree
                C    copied in work tree
    -------------------------------------------------
    D           D    unmerged, both deleted
    A           U    unmerged, added by us
    U           D    unmerged, deleted by them
    U           A    unmerged, added by them
    D           U    unmerged, deleted by us
    A           A    unmerged, both added
    U           U    unmerged, both modified
    -------------------------------------------------
    ?           ?    untracked
    !           !    ignored (only with --ignored, which Siftelo does not pass; the pair is still a documented one)

The table is transcribed independently below and compared with the parser over EVERY two-character
combination of the status alphabet, so a pair that is merely made of legitimate letters cannot slip through.

Written before the production change; against the SIF-DEV-002 parser the malformed-pair tests fail (RED).
"""
from __future__ import annotations

import itertools
import json
import unittest
from pathlib import Path
from unittest import mock

from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from siftelo import gitinspect, preflight, suggest
from siftelo.gitinspect import ChangedFile, GitError, _parse_status_z
from siftelo.report import to_json, to_markdown

ALPHABET = " MTADRCU?!"

# The documented table, written out without reference to the parser's own implementation.
VALID_PAIRS = set()
VALID_PAIRS |= {x + y for x in "MTARC" for y in " MTD"}          # index changes, with the work tree side
VALID_PAIRS |= {"D "}                                              # deleted from index
VALID_PAIRS |= {" M", " T", " D", " A"}                            # work tree only (` A` is intent-to-add)
VALID_PAIRS |= {x + y for x in " MTARC" for y in "RC"}             # renamed / copied in the work tree
VALID_PAIRS |= {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}          # unmerged
VALID_PAIRS |= {"??", "!!"}                                        # untracked, ignored
RENAME_OR_COPY = {pair for pair in VALID_PAIRS if "R" in pair or "C" in pair}


def record(pair: str, path: str = "a.txt", origin: str | None = None) -> bytes:
    body = f"{pair} {path}\x00" + (f"{origin}\x00" if origin is not None else "")
    return body.encode("utf-8", "surrogateescape")


class DocumentedPairs(unittest.TestCase):
    def test_the_table_is_what_was_transcribed(self) -> None:
        self.assertNotIn("  ", VALID_PAIRS, "a clean entry is never printed")
        self.assertEqual(len(VALID_PAIRS), 20 + 1 + 4 + 12 + 7 + 2)  # index/worktree, D-, worktree-only, R/C worktree, unmerged, ?? !!
        for pair in ("?M", "M?", "!M", "M!", "?!", "!?", "UM", "MU", "DM", "DA", "MA", "TA", "UR", "RU"):
            self.assertNotIn(pair, VALID_PAIRS, pair)

    def test_every_documented_pair_is_accepted(self) -> None:
        for pair in sorted(VALID_PAIRS):
            with self.subTest(pair=pair):
                origin = "old.txt" if pair in RENAME_OR_COPY else None
                files = _parse_status_z(record(pair, "new.txt", origin))
                self.assertEqual([(f.status, f.path, f.origin) for f in files], [(pair, "new.txt", origin)])

    def test_every_other_pair_is_rejected(self) -> None:
        rejected = 0
        for x, y in itertools.product(ALPHABET, repeat=2):
            pair = x + y
            if pair in VALID_PAIRS:
                continue
            rejected += 1
            with self.subTest(pair=pair):
                for payload in (record(pair), record(pair, "n.txt", "o.txt")):
                    with self.assertRaises(GitError):
                        _parse_status_z(payload)
        self.assertGreater(rejected, 40)

    def test_the_reviewers_malformed_combination(self) -> None:
        with self.assertRaises(GitError):
            _parse_status_z(b"?M a.txt\x00")

    def test_characters_outside_the_alphabet_are_rejected_in_either_column(self) -> None:
        for pair in ("ZZ", "Z ", " Z", "mm", "XM", "M1", "\tM", "M\t", "\x00M"):
            with self.subTest(pair=pair), self.assertRaises(GitError):
                _parse_status_z(record(pair))

    def test_malformed_pair_among_valid_records_rejects_the_whole_listing(self) -> None:
        with self.assertRaises(GitError):
            _parse_status_z(b" M a.txt\x00?M b.txt\x00?? c.txt\x00")

    def test_a_valid_listing_with_many_legitimate_combinations_is_accepted(self) -> None:
        payload = b"".join([
            record("M "), record(" M", "b.txt"), record("MM", "c.txt"), record("A ", "d.txt"), record("AM", "e.txt"),
            record("D ", "f.txt"), record(" D", "g.txt"), record("T ", "h.txt"), record("UU", "i.txt"),
            record("AA", "j.txt"), record("DU", "k.txt"), record("??", "l.txt"), record("R ", "m.txt", "m0.txt"),
            record("RM", "n.txt", "n0.txt"), record("C ", "o.txt", "o0.txt"), record(" A", "p.txt"),
        ])
        self.assertEqual(len(_parse_status_z(payload)), 16)


class RenameAndCopyOrdering(unittest.TestCase):
    def test_destination_precedes_origin_and_origin_is_not_a_record(self) -> None:
        files = _parse_status_z(record("R ", "new name.txt", "old name.txt") + record("??", "x.txt"))
        self.assertEqual([(f.status, f.path, f.origin) for f in files],
                         [("R ", "new name.txt", "old name.txt"), ("??", "x.txt", None)])

    def test_rename_in_either_column_takes_an_origin_and_no_other_pair_does(self) -> None:
        for pair in sorted(VALID_PAIRS - RENAME_OR_COPY):
            with self.subTest(pair=pair):
                # a following second field would be read as a (malformed) record, not as an origin
                with self.assertRaises(GitError):
                    _parse_status_z(record(pair, "a.txt", "o.txt"))

    def test_rename_without_or_with_empty_origin_is_rejected(self) -> None:
        for payload in (b"R  n.txt\x00", b"R  n.txt\x00\x00", b"RM n.txt\x00", b" R n.txt\x00", b"C  n.txt\x00"):
            with self.subTest(payload=payload), self.assertRaises(GitError):
                _parse_status_z(payload)

    def test_literal_arrow_backslash_tab_and_newline_stay_part_of_the_names(self) -> None:
        names = ["a -> b.txt", "back\\slash.txt", "tab\there.txt", "new\nline.txt", "quote\"s.txt", "trailing space "]
        for name in names:
            with self.subTest(name=name):
                files = _parse_status_z(record("R ", name, "old -> " + name))
                self.assertEqual((files[0].path, files[0].origin), (name, "old -> " + name))
                files = _parse_status_z(record("??", name))
                self.assertEqual(files[0].path, name)

    def test_rename_ordering_survives_sorting(self) -> None:
        files = _parse_status_z(record("R ", "z-new.txt", "a-old.txt") + record("R ", "a-new.txt", "z-old.txt"))
        self.assertEqual([(f.path, f.origin) for f in files], [("a-new.txt", "z-old.txt"), ("z-new.txt", "a-old.txt")])


class TruncatedAndHostileOutput(unittest.TestCase):
    CASES = {
        "no final NUL": b"?? a.txt",
        "cut inside a record": b"?? a.txt\x00?? b.t",
        "cut inside the status": b"?? a.txt\x00 M",
        "cut right after the pair": b"?? a.txt\x00 M ",
        "cut after the space": b"?? a.txt\x00 M \x00",
        "rename cut before the origin": b"R  new.txt\x00",
        "rename cut inside the origin": b"R  new.txt\x00ol",
        "only a pair": b"??\x00",
        "only separators": b"\x00\x00",
        "leading NUL": b"\x00?? a.txt\x00",
        "doubled NUL between records": b"?? a.txt\x00\x00?? b.txt\x00",
        "no space after the pair": b"??a.txt\x00",
        "tab instead of the space": b"??\ta.txt\x00",
        "empty path": b"?? \x00",
        "bare newline-terminated record": b"?? a.txt\n",
        "v2 style record": b"1 .M N... 100644 100644 100644 abc def a.txt\x00",
    }

    def test_every_case_is_rejected_and_none_is_clean_or_partial(self) -> None:
        for label, payload in self.CASES.items():
            with self.subTest(label=label), self.assertRaises(GitError):
                _parse_status_z(payload)

    def test_a_path_that_is_a_single_space_is_a_legitimate_name(self) -> None:
        self.assertEqual([f.path for f in _parse_status_z(b"??  \x00")], [" "])

    def test_empty_output_is_still_a_clean_tree(self) -> None:
        self.assertEqual(_parse_status_z(b""), [])
        self.assertEqual(_parse_status_z(""), [])

    def test_invalid_utf8_is_kept_losslessly_in_paths_and_origins(self) -> None:
        raw = b"R  new-\xff.txt\x00old-\xfe.txt\x00?? ok-\xc3\xa9.txt\x00"
        files = _parse_status_z(raw)
        by_path = {f.path.encode("utf-8", "surrogateescape"): f for f in files}
        renamed = by_path[b"new-\xff.txt"]
        self.assertEqual(renamed.origin.encode("utf-8", "surrogateescape"), b"old-\xfe.txt")
        self.assertIn("ok-é.txt", [f.path for f in files])
        for f in files:
            self.assertNotIn("�", f.path + (f.origin or ""))

    def test_a_malformed_pair_after_invalid_utf8_is_still_rejected(self) -> None:
        with self.assertRaises(GitError):
            _parse_status_z(b"?? bad-\xff.txt\x00?M c.txt\x00")


class GitInspectionFailsClosed(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name), {"a.txt": "a\n"}, branch="main")
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {head_of(self.repo)}\n")
        exclude_from_status(self.repo, "handoff.md")

    def run_with(self, payload: bytes):
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            return payload if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            return preflight.run_preflight(self.repo, "handoff.md")

    def test_a_malformed_pair_makes_the_status_unavailable_never_clean(self) -> None:
        report = self.run_with(b"?M a.txt\x00")
        self.assertIs(report.repository["dirty"], None)
        self.assertIs(report.repository["status_inspected"], False)
        self.assertEqual(report.repository["changed_files"], [])
        self.assertEqual(report.exit_code(), 3)

    def test_a_documented_pair_is_reported_as_dirty(self) -> None:
        report = self.run_with(b"UU a.txt\x00")
        self.assertIs(report.repository["dirty"], True)
        self.assertEqual([c["status"] for c in report.repository["changed_files"]], ["UU"])


class SuggestionsUseStagedRenamesOnly(unittest.TestCase):
    """`suggest.rename_index` documents that only STAGED renames are used; an unstaged ` R` is not one."""

    def test_only_a_rename_in_the_index_column_is_a_staged_rename(self) -> None:
        files = [ChangedFile("R ", "n1", "o1"), ChangedFile("RM", "n2", "o2"), ChangedFile(" R", "n3", "o3"),
                 ChangedFile("C ", "n4", "o4"), ChangedFile("AR", "n5", "o5"), ChangedFile("??", "n6", None)]
        self.assertEqual(suggest.rename_index(files), {"o1": ["n1"], "o2": ["n2"]})


class SurrogateEscapeInterop(unittest.TestCase):
    """A name that is not valid UTF-8 is NOT replaced; JSON carries it as a lone-surrogate escape (documented)."""

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name), {"a.txt": "a\n"}, branch="main")
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {head_of(self.repo)}\n")
        exclude_from_status(self.repo, "handoff.md")
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            return b"?? bad-\xff-name.txt\x00" if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            self.report = preflight.run_preflight(self.repo, "handoff.md")

    def test_json_is_ascii_and_carries_the_escape_not_a_lookalike(self) -> None:
        text = to_json(self.report)
        text.encode("ascii")
        self.assertIn("bad-\\udcff-name.txt", text)
        self.assertNotIn("�", text)
        self.assertNotIn("\\ufffd", text.lower())

    def test_python_json_round_trips_the_original_bytes(self) -> None:
        parsed = json.loads(to_json(self.report))
        path = parsed["repository"]["changed_files"][0]["path"]
        self.assertEqual(path.encode("utf-8", "surrogateescape"), b"bad-\xff-name.txt")

    def test_the_escape_appears_only_in_changed_file_paths_and_the_note(self) -> None:
        parsed = json.loads(to_json(self.report))

        def lone(value) -> bool:
            if isinstance(value, str):
                return any("\ud800" <= ch <= "\udfff" for ch in value)
            if isinstance(value, dict):
                return any(lone(v) for v in value.values())
            if isinstance(value, list):
                return any(lone(v) for v in value)
            return False

        carriers = {k for k, v in parsed.items() if lone(v)}
        self.assertTrue(carriers <= {"repository", "findings"}, carriers)
        self.assertTrue(any("not valid UTF-8" in n for n in parsed["repository"]["notes"]))

    def test_markdown_is_encodable_and_shows_an_escape(self) -> None:
        text = to_markdown(self.report)
        text.encode("utf-8")
        self.assertNotIn("�", text)

    def test_schema_keys_are_unchanged(self) -> None:
        parsed = json.loads(to_json(self.report))
        self.assertEqual(parsed["schema_version"], 3)
        self.assertEqual(sorted(parsed["repository"]["changed_files"][0]), ["path", "status"])

    def test_documentation_states_the_interoperability_caveat(self) -> None:
        beta = Path(__file__).resolve().parent.parent / "beta"
        for name in ("JSON-REPORT-V3.md", "LIMITATIONS.md"):
            text = (beta / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertIn("lone surrogate", text)
                flat = " ".join(text.split())
                self.assertIn("strict", flat)
                self.assertIn("RFC 8259", flat)


if __name__ == "__main__":
    unittest.main()
