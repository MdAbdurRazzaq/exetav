"""EXE-DEV-010A: link matching in one pass, one policy for irregular positions, reserved URI schemes, and no colon
path handed to the path layer."""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from exetav import handoff, preflight

SRC = str(Path(__file__).resolve().parent.parent / "src")

# The grammar the scanner must reproduce, as the regular expression it replaces. Used only on short inputs.
GRAMMAR = re.compile(r"\[(?P<label>[^\]]*+)\]\((?:<(?P<angle>[^<>]*+)>|(?P<target>[^)\s]++))"
                     r"""(?:[ \t]++(?:"[^"]*+"|'[^']*+'|\([^()]*+\)))?+[ \t]*+\)""")


def expected_links(text: str) -> list[tuple[str | None, str | None]]:
    return [(m.group("angle"), m.group("target")) for m in GRAMMAR.finditer(text)]


class Scanner(unittest.TestCase):
    CASES = (
        "[a](b)", "[a](b)[c](d)", "[a](b) [c](<d e>) [f](g \"t\")", "[[a](b)", "[a[b](c)", "a](b) [c](d)",
        "[a]](b) [c](d)", "[a](b[c](d)", "[a](<b) c>)", "[a](<b> x)", "[a](<b>x)", "[a](<>)", "[a](<b>", "[a]()",
        "[a](b 't' )", "[a](b (t))", "[a](b (t(u)))", "[a](b \"t)", "[a](b\"t\")", "[a](b  \t\"t\"  )",
        "[a](b\u00a0c)", "[](x)", "[a] (b)", "[a](b)](c)", "[a](<x> \"t\"", "[a](<x>) [b](<y z>)",
    )

    def test_the_named_cases(self) -> None:
        for text in self.CASES:
            with self.subTest(text=text):
                self.assertEqual(list(handoff.iter_links(text)), expected_links(text))

    def test_random_inputs_match_the_grammar(self) -> None:
        rng = random.Random(20261224)
        pieces = ["[", "]", "(", ")", "<", ">", '"', "'", " ", "\t", "a", ".", ":", "#", "](", "[a](", "\u00a0"]
        for _ in range(40000):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 24)))
            self.assertEqual(list(handoff.iter_links(text)), expected_links(text), repr(text))

    UNITS = ("[", "[a](", "[a](<", '[a](x "', "[a](x '", "[a](x (", "](", "[a](<x> \"", "[a](x", "[a]( ",
             "[a](x) ", "#L1", "[a](x[a](x ")

    def test_work_grows_in_proportion_to_the_input(self) -> None:
        for unit in self.UNITS:
            for suffix in ("", " " * 400 + ")", '"'):
                with self.subTest(unit=unit, suffix=suffix[-1:]):
                    for count in (1000, 4000, 16000):
                        text = unit * count + suffix
                        scanned = [0]
                        for _ in handoff.iter_links(text, scanned):
                            pass
                        self.assertLessEqual(scanned[0], 8 * len(text) + 8, (unit, count))

    def test_a_long_line_parses_within_a_time_limit(self) -> None:
        program = ("import sys; sys.path.insert(0, sys.argv[1]); from exetav import handoff\n"
                   "for unit in ('[', '[a](', '[a](<', '#L1', '`a#L1'):\n"
                   "    handoff.parse_handoff('## Evidence\\n' + unit * 32000 + '\\n', 'h.md')\n")
        subprocess.run([sys.executable, "-I", "-c", program, SRC], check=True, timeout=20, capture_output=True)


class _Base(unittest.TestCase):
    FILES = {"src/a.py": "x\n", "a.py": "x\n", "http": "x\n", "https": "x\n", "file": "x\n", "ssh": "x\n",
             "data": "x\n", "runme": "x\n", "README.md": "r\n"}

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(os.path.realpath(self._tmp.name)), self.FILES)
        exclude_from_status(self.repo, "handoff.md")
        self.head = head_of(self.repo)

    def refs(self, *lines: str):
        body = f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n" + "".join(f"- {x}\n" for x in lines)
        write(self.repo, "handoff.md", body)
        report = preflight.run_preflight(self.repo, "handoff.md")
        return [f for f in report.findings if f.category == "reference"], report.exit_code()

    def one(self, line: str):
        found, code = self.refs(line)
        self.assertEqual(len(found), 1, (line, [(f.status, f.subject) for f in found]))
        return found[0], code

    def both(self, target: str):
        return f"`{target}`", f"[r]({target})"


class IrregularPositions(_Base):
    TARGETS = ("src/a.py:2#L3", "src/a.py#L2:3", "src/a.py#L0", "src/a.py#L5-L2", "src/a.py#L2C0", "src/a.py#L2-",
               "src/a.py#L2#L3", "src/a.py:2#intro", "a.py:2#L3", "example.com:80#L2", "src/missing.py#L0")

    def test_nothing_is_verified_and_both_forms_agree(self) -> None:
        for target in self.TARGETS:
            for line in self.both(target):
                with self.subTest(line=line):
                    f, code = self.one(line)
                    self.assertEqual((f.status, f.subject, code), ("unknown", target, 3))
                    self.assertIn("nothing was verified", f.message)

    def test_nothing_is_looked_up(self) -> None:
        real = preflight.resolve_within
        seen: list[str] = []
        with mock.patch.object(preflight, "resolve_within", lambda r, p: (seen.append(p), real(r, p))[1]):
            self.refs("[r](src/a.py:2#L3)", "`src/a.py#L2:3`")
        self.assertEqual(set(seen), {"handoff.md"})

    def test_an_unsafe_path_is_still_rejected(self) -> None:
        for target in ("../a.py:2#L3", "/etc/passwd#L0"):
            for line in self.both(target):
                with self.subTest(line=line):
                    f, code = self.one(line)
                    self.assertEqual((f.status, code), ("rejected", 1))

    def test_a_colon_that_is_not_a_position_is_still_rejected(self) -> None:
        for target in ("src/a.py:stream#L2", "src/a.py:stream#L0", "src/a.py::$DATA#L2"):
            for line in self.both(target):
                with self.subTest(line=line):
                    f, code = self.one(line)
                    self.assertEqual((f.status, f.subject, code), ("rejected", target, 1))
                    self.assertIn("colon in path rejected", f.message)

    def test_a_real_file_with_such_a_name_is_still_checked(self) -> None:
        write(self.repo, "src/n#L0", "x\n")
        exclude_from_status(self.repo, "src/n#L0")
        f, _ = self.one("`src/n#L0`")
        self.assertEqual((f.status, f.subject, f.message), ("verified_metadata", "src/n#L0", "referenced file exists"))


class LinkFragments(_Base):
    def test_a_removed_fragment_is_disclosed(self) -> None:
        for fragment in ("#intro", "#l5", "#Lx"):
            with self.subTest(fragment=fragment):
                f, code = self.one(f"[r](src/a.py{fragment})")
                self.assertEqual((f.status, f.subject, code), ("verified_metadata", "src/a.py", 0))
                self.assertEqual(f.message, f"referenced file exists; the fragment '{fragment}' was not checked")

    def test_a_long_fragment_is_clipped(self) -> None:
        f, _ = self.one("[r](src/a.py#" + "x" * 5000 + ")")
        self.assertLess(len(f.message), 1000)

    def test_merged_references_keep_the_disclosure_and_the_count(self) -> None:
        for lines in (("[r](src/a.py)", "[s](src/a.py#intro)"), ("[s](src/a.py#intro)", "[r](src/a.py)")):
            with self.subTest(lines=lines):
                f, _ = self.one(" ".join(lines))
                self.assertIn("'#intro' was not checked", f.message)


class ReservedSchemes(_Base):
    def test_a_reserved_scheme_is_never_a_file(self) -> None:
        for target in ("http:80", "HTTPS:443", "file:3", "ssh:22", "data:3", "http:80#L2", "http:80#x",
                       "file:src/a.py", "file:///etc/passwd#L2", "custom://src/a.py:3#L2", "mailto:a@b.example#x"):
            for line in self.both(target):
                with self.subTest(line=line):
                    self.assertEqual(self.refs(line), ([], 0))

    def test_the_file_is_reachable_with_a_slash(self) -> None:
        f, _ = self.one("`./http:80`")
        self.assertEqual((f.status, f.subject), ("verified_metadata", "./http"))

    def test_other_names_are_still_files(self) -> None:
        f, _ = self.one("`runme:3`")
        self.assertEqual(f.status, "verified_metadata")


class NoColonReachesThePathLayer(_Base):
    def test_every_recognised_or_slash_less_form(self) -> None:
        real = preflight.resolve_within
        seen: list[str] = []
        targets = ("src/a.py:2", "a.py:2", "absent:3", "12:30", "runme:3", "makefile:3", "my_file:3", "absent.py:2",
                   "src/a.py#L2", "src/a.py:2#L3", "example.com:80")
        with mock.patch.object(preflight, "resolve_within", lambda r, p: (seen.append(p), real(r, p))[1]):
            self.refs(*[line for t in targets for line in self.both(t)])
        self.assertEqual([p for p in seen if ":" in p], [])

    def test_the_old_rejection_is_unchanged(self) -> None:
        for target in ("12:30", "my_file:3"):
            with self.subTest(target=target):
                f, code = self.one(f"[r]({target})")
                self.assertEqual((f.status, f.subject, f.message, code),
                                 ("rejected", target, f"colon in path rejected: '{target}'", 1))
                self.assertTrue(f.suggestion.startswith("Use a path inside the project root."))


if __name__ == "__main__":
    unittest.main()
