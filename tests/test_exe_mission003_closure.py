"""EXE-MISSION-003: a file is hashed once per run, and references judged from their text keep the name rules."""

from __future__ import annotations

import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from exetav import preflight


class _Repo(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(os.path.realpath(self._tmp.name)), {"src/a.py": "x\n", "src/b.py": "y\n"})
        exclude_from_status(self.repo, "handoff.md")
        exclude_from_status(self.repo, "manifest.json")
        self.head = head_of(self.repo)

    def run_it(self, *lines: str, evidence: list | None = None):
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n"
                                       + "".join(f"- {x}\n" for x in lines))
        name = None
        if evidence is not None:
            name = "manifest.json"
            write(self.repo, name, json.dumps({"schema_version": 1, "evidence": evidence}))
        report = preflight.run_preflight(self.repo, "handoff.md", name)
        self.assertEqual(report.errors, [])
        return [f for f in report.findings if f.category in ("reference", "evidence")]

    def digest(self, name: str) -> str:
        return hashlib.sha256((self.repo / name).read_bytes()).hexdigest()


class HashedOnce(_Repo):
    def counted(self, evidence: list, *, after_first=None):
        real, calls = preflight._sha256_file, []

        def wrapper(path):
            result = real(path)
            calls.append(path.name)
            if after_first and len(calls) == 1:
                after_first()
            return result

        with mock.patch.object(preflight, "_sha256_file", wrapper):
            return self.run_it(evidence=evidence), calls

    def test_repeated_entries_read_a_file_once_and_each_is_judged(self) -> None:
        good, bad = self.digest("src/a.py"), "0" * 64
        entries = [{"path": "src/a.py", "sha256": good}, {"path": "src/a.py", "sha256": bad},
                   {"path": "src/./a.py", "sha256": good}, {"path": "src/b.py", "sha256": self.digest("src/b.py")}] * 5
        found, calls = self.counted(entries)
        self.assertEqual(sorted(calls), ["a.py", "b.py"])
        statuses = [f.status for f in found if f.category == "evidence"]  # the report orders findings by status
        self.assertEqual((statuses.count("verified_metadata"), statuses.count("stale")), (15, 5))

    def test_a_file_changed_during_the_run_is_hashed_again(self) -> None:
        good = self.digest("src/a.py")
        entry = {"path": "src/a.py", "sha256": good}
        found, calls = self.counted([entry, entry], after_first=lambda: write(self.repo, "src/a.py", "changed\n"))
        self.assertEqual(len(calls), 2)
        self.assertEqual(sorted(f.status for f in found), ["stale", "verified_metadata"])

    def test_nothing_is_remembered_between_runs(self) -> None:
        entry = [{"path": "src/a.py", "sha256": self.digest("src/a.py")}]
        self.assertEqual(self.counted(entry)[1], ["a.py"])
        self.assertEqual(self.counted(entry)[1], ["a.py"])


DEEP = "a/" * preflight.MAX_REFERENCE_COMPONENTS
PROHIBITED = ("NUL", "nul.txt", "COM1.log", "LPT9", "dir./x", "dir /x", "x.", "con .md", "a\\AUX\\b")


class NameRulesWithoutLookup(_Repo):
    def test_prohibited_names_in_over_long_references_are_rejected(self) -> None:
        for bad in PROHIBITED:
            target = bad + "/" + DEEP + "x" if not bad.endswith((".", " ")) else DEEP + bad
            for where in ("backtick", "link", "manifest"):
                if where != "manifest" and " " in target:
                    continue  # the handoff grammar reads no path with a space
                with self.subTest(bad=bad, where=where):
                    if where == "manifest":
                        found = self.run_it(evidence=[{"path": target}])
                    else:
                        found = self.run_it(f"`{target}`" if where == "backtick" else f"[r]({target})")
                    self.assertEqual([f.status for f in found], ["rejected"])

    def test_prohibited_names_with_a_malformed_position_are_rejected(self) -> None:
        for bad in ("src/NUL.txt", "src/x./a.py"):
            for line in (f"`{bad}#L3#L4`", f"[r]({bad}#L3#L4)"):
                with self.subTest(line=line):
                    self.assertEqual([f.status for f in self.run_it(line)], ["rejected"])

    def test_a_manifest_path_has_no_position(self) -> None:
        for path in (DEEP + "x.py:2", "src/a.py:2"):
            with self.subTest(path=path[-12:]):
                self.assertEqual([f.status for f in self.run_it(evidence=[{"path": path}])], ["rejected"])

    def test_ordinary_text_keeps_its_verdict(self) -> None:
        for line in (f"`{DEEP}null.txt`", f"`{DEEP}console.py`", f"`{DEEP}\u00e9\u2024/x`", "`src/a.py#L3#L4`",
                     f"[r]({DEEP}.hidden)"):
            with self.subTest(line=line[-20:]):
                self.assertEqual([f.status for f in self.run_it(line)], ["unknown"])


class ExactBoundaries(_Repo):
    def judged_as_too_long(self, target: str) -> bool:
        found = self.run_it(f"`{target}`")
        self.assertEqual(len(found), 1)
        return "too long to check" in found[0].message

    def test_character_limit(self) -> None:
        for filler in ("a", "\u00e9", "\U0001f600"):
            stem = "d/"
            at = stem + filler * (preflight.MAX_REFERENCE_LENGTH - len(stem))
            with self.subTest(filler=ascii(filler)):
                self.assertFalse(self.judged_as_too_long(at))
                self.assertTrue(self.judged_as_too_long(at + filler))

    def test_a_position_counts_towards_the_length(self) -> None:
        at = "d/" + "a" * (preflight.MAX_REFERENCE_LENGTH - 4)
        self.assertFalse(self.judged_as_too_long(at + ":1"))
        self.assertTrue(self.judged_as_too_long(at + ":12"))

    def test_part_limit_with_either_separator(self) -> None:
        for separator in ("/", "\\"):
            at = ("a" + separator) * (preflight.MAX_REFERENCE_COMPONENTS - 1) + "x.py"
            with self.subTest(separator=separator):
                self.assertFalse(self.judged_as_too_long(at))
                self.assertTrue(self.judged_as_too_long("a" + separator + at))


if __name__ == "__main__":
    unittest.main()
