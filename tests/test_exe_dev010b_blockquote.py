"""EXE-DEV-010B: blockquote markers are removed by position, without copying the rest of the line for each level."""

from __future__ import annotations

import random
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from exetav import handoff

SRC = str(Path(__file__).resolve().parent.parent / "src")
MARK = re.compile(r"^[ \t]{0,3}>[ \t]?")


def reference_split(line: str, limit: int | None = None) -> tuple[int, str]:
    """The rule of earlier releases, one copy per level. Used only on short inputs."""
    depth, text = 0, line
    while limit is None or depth < limit:
        match = MARK.match(text)
        if match is None:
            break
        text, depth = text[match.end():], depth + 1
    return depth, text


PIECES = [">", ">", " ", " ", "\t", "    ", "```", "~~~", "-", "1.", "x", "HEAD: abc1234", "Branch: main",
          "Blocked: y", "[a](b)", "`src/a.py`", "# ", "## Evidence", "***", "\u00a0", "\u2028"]


def random_line(rng: random.Random) -> str:
    return "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 9)))


class SameResults(unittest.TestCase):
    def test_split_matches_the_earlier_rule(self) -> None:
        rng = random.Random(20261224)
        for _ in range(40000):
            line = random_line(rng)
            limit = rng.choice((None, 0, 1, 2, 3, 7))
            self.assertEqual(handoff._quote_split(line, limit), reference_split(line, limit), (line, limit))

    def test_whole_documents_parse_as_with_the_earlier_rule(self) -> None:
        rng = random.Random(1010)
        for _ in range(3000):
            end = rng.choice(("\n", "\r\n", "\r"))
            text = end.join(random_line(rng) for _ in range(rng.randint(1, 12))) + end
            new = handoff.parse_handoff(text, "h.md")
            with mock.patch.object(handoff, "_quote_split", reference_split):
                old = handoff.parse_handoff(text, "h.md")
            self.assertEqual(new, old, repr(text))


class Containers(unittest.TestCase):
    def parse(self, *lines: str, end: str = "\n"):
        return handoff.parse_handoff(end.join(lines) + end, "h.md")

    def test_code_in_quotes_never_becomes_an_assertion(self) -> None:
        deep = "> " * 60
        cases = {
            "fence": (deep + "```", deep + "HEAD: abc1234", deep + "Blocked: y", deep + "```"),
            "tilde fence, no spaces": (">>>~~~", ">>>HEAD: abc1234", ">>>Blocked: y", ">>>~~~"),
            "unclosed fence": (deep + "```", deep + "HEAD: abc1234", deep + "Blocked: y"),
            "indented code": (deep + "    HEAD: abc1234", deep + "    Blocked: y"),
            "tab code": (">\t\tHEAD: abc1234", ">\t\tBlocked: y"),
            "fence in a quoted list item": ("> - ```", ">   HEAD: abc1234", ">   Blocked: y", ">   ```"),
        }
        for name, lines in cases.items():
            for end in ("\n", "\r\n", "\r"):
                with self.subTest(name=name, end=end):
                    doc = self.parse(*lines, end=end)
                    self.assertEqual((doc.head, doc.revisions, doc.blockers), (None, [], []))

    def test_text_in_quotes_is_still_read(self) -> None:
        for prefix in ("> ", ">> ", "> > > ", ">\t>", "   > ", "> " * 60):
            with self.subTest(prefix=prefix):
                doc = self.parse(prefix + "HEAD: abc1234", prefix + "Branch: main", prefix + "Blocked: y")
                self.assertEqual((doc.head, doc.branch, [b.text for b in doc.blockers]), ("abc1234", "main", ["y"]))

    def test_leaving_the_quote_ends_its_fence(self) -> None:
        doc = self.parse(">> ```", ">> HEAD: abc1234", "> HEAD: bcd2345")
        self.assertEqual(doc.head, "bcd2345")

    def test_malformed_containers(self) -> None:
        for line in ("    > HEAD: abc1234", ">    > ```", "> >x> HEAD: abc1234", "\u00a0> HEAD: abc1234"):
            with self.subTest(line=line):
                self.assertEqual(handoff._quote_split(line), reference_split(line))

    def test_references_after_quoted_lines(self) -> None:
        doc = self.parse("## Evidence", "> > [r](src/a.py)", "> > `src/b.py:3`")
        self.assertEqual([(r.kind, r.target, r.line) for r in doc.references],
                         [("link", "src/a.py", 2), ("evidence_path", "src/b.py", 3)])


class Bounded(unittest.TestCase):
    def test_the_line_is_never_copied_per_level(self) -> None:
        real = handoff._QUOTE_MARK_RE
        for unit in (">", "> ", "   >\t"):
            for levels in (10, 1000, 16000):
                with self.subTest(unit=unit, levels=levels):
                    line = unit * levels + "x"
                    calls: list[tuple[bool, int]] = []

                    class Counting:
                        def match(self, text, pos=0):
                            calls.append((text is line, pos))
                            return real.match(text, pos)

                    with mock.patch.object(handoff, "_QUOTE_MARK_RE", Counting()):
                        self.assertEqual(handoff._quote_split(line), (levels, "x"))
                    self.assertEqual(len(calls), levels + 1)
                    self.assertTrue(all(same for same, _ in calls), "a copy of the line was scanned")
                    self.assertEqual([pos for _, pos in calls], [i * len(unit) for i in range(levels + 1)])

    def test_a_line_of_markers_parses_within_a_time_limit(self) -> None:
        program = ("import sys; sys.path.insert(0, sys.argv[1]); from exetav import handoff\n"
                   "handoff.parse_handoff('>' * 900000 + 'x\\n', 'h.md')\n")
        subprocess.run([sys.executable, "-I", "-c", program, SRC], check=True, timeout=15, capture_output=True)


if __name__ == "__main__":
    unittest.main()
