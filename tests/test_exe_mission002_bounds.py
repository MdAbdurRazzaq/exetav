"""EXE-MISSION-002: no handoff line or reference makes preflight do quadratic work."""

from __future__ import annotations

import json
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

# The patterns of 0.3.2 and the earlier candidates. Used only on short inputs.
OLD = {
    "_HEADING_RE": re.compile(r"^(#{1,6})\s+(?P<title>.+?)\s*$"),
    "_APPROVAL_RE": re.compile(handoff._CONTAINER + handoff._APPROVAL_ITEM
                               + r"Pending approval\s*:\s*(?P<text>.+?)\s*$", re.I),
    "_BLOCKER_RE": re.compile(handoff._CONTAINER + handoff._BLOCKER_ITEM
                              + r"(?:Blocked|Blocker):\s*(?P<text>\S.*?)\s*$"),
}
SPACES = [" ", " ", "\t", "\x0b", "\x0c", "\x1c", "\x85", "\u00a0", "\u2003", "\u2028", "\u3000"]
PIECES = SPACES + ["#", "#", "a", "b", ":", ">", "-", "1.", "[ ]", "[x]", "Blocked:", "Blocker:",
                   "Pending approval", "Pending approval:", "Evidence", "\u200b", "\ufeff"]
HEADS = ["", "# ", "## ", "####### ", "Blocked:", "Blocker: ", "Pending approval:", "- [ ] Blocked:",
         "> - Pending approval:"]


class SameMatches(unittest.TestCase):
    def assert_same(self, text: str) -> None:
        for name, old in OLD.items():
            was, now = old.match(text), getattr(handoff, name).match(text)
            self.assertEqual(was and (was.groups(), was.span()), now and (now.groups(), now.span()), (name, text))

    def test_named_edge_cases(self) -> None:
        for head in HEADS:
            for rest in ("", " ", "  ", "\u00a0", " \u00a0 ", "x", "x ", " x  y  ", "x\u3000", "\u200b", "   :  "):
                self.assert_same(head + rest)

    def test_random_lines(self) -> None:
        rng = random.Random(20261225)
        for _ in range(60000):
            self.assert_same(rng.choice(HEADS) + "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 10))))


class LongLines(unittest.TestCase):
    def test_inner_space_runs_parse_within_a_time_limit(self) -> None:
        program = ("import sys; sys.path.insert(0, sys.argv[1]); from exetav import handoff\n"
                   "for head in ('# a', 'Pending approval: a', 'Blocked: a'):\n"
                   "    for gap in (' ', '\\t', '\\u3000'):\n"
                   "        handoff.parse_handoff(head + gap * 60000 + 'b\\n', 'h.md')\n")
        subprocess.run([sys.executable, "-I", "-c", program, SRC], check=True, timeout=20, capture_output=True)

    def test_values_are_kept_whole(self) -> None:
        gap = " " * 5000
        doc = handoff.parse_handoff(f"Blocked: a{gap}b  \nPending approval: c{gap}d\t\n", "h.md")
        self.assertEqual([b.text for b in doc.blockers], [f"a{gap}b"])
        self.assertEqual([p.text for p in doc.pending_approvals], [f"c{gap}d"])


class LongReferences(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(os.path.realpath(self._tmp.name)), {"src/a.py": "x\n"})
        exclude_from_status(self.repo, "handoff.md")
        exclude_from_status(self.repo, "manifest.json")
        self.head = head_of(self.repo)

    def run_refs(self, *lines: str, manifest: str | None = None):
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n"
                                       + "".join(f"- {x}\n" for x in lines))
        if manifest is not None:
            write(self.repo, "manifest.json", json.dumps({"schema_version": 1, "evidence": [{"path": manifest}]}))
        real, seen = preflight.resolve_within, []
        with mock.patch.object(preflight, "resolve_within", lambda r, p: (seen.append(p), real(r, p))[1]):
            report = preflight.run_preflight(self.repo, "handoff.md",
                                             "manifest.json" if manifest is not None else None)
        self.assertEqual(report.errors, [])
        found = [f for f in report.findings if f.category in ("reference", "evidence")]
        return found, report.exit_code(), seen

    def test_an_over_long_reference_is_unknown_and_not_looked_up(self) -> None:
        deep = "a/" * preflight.MAX_REFERENCE_COMPONENTS + "x"
        long = "d/" + "a" * preflight.MAX_REFERENCE_LENGTH
        for target in (deep, long, deep + ":3", "src/" + "./" * 3000 + "a.py"):
            for line in (f"`{target}`", f"[r]({target})"):
                with self.subTest(line=line[:30], size=len(line)):
                    found, code, seen = self.run_refs(line)
                    self.assertEqual([(f.status, code) for f in found], [("unknown", 3)])
                    self.assertIn("too long to check", found[0].message)
                    self.assertLessEqual(set(seen), {"handoff.md"})

    def test_unsafe_text_in_a_long_reference_is_still_rejected(self) -> None:
        deep = "a/" * preflight.MAX_REFERENCE_COMPONENTS
        for target in (deep + "../../x", "../" + deep + "x", "/" + deep + "x", deep + "x:stream"):
            for line in (f"`{target}`", f"[r]({target})"):
                with self.subTest(target=target[:12]):
                    found, code, _ = self.run_refs(line)
                    if line.startswith("[") and target.endswith("../../x"):
                        self.assertEqual(found[0].status, "unknown")  # a link's `..` stays inside the root here
                    else:
                        self.assertEqual((found[0].status, code), ("rejected", 1))

    def test_references_at_the_limits_are_checked_as_before(self) -> None:
        target = "a/" * (preflight.MAX_REFERENCE_COMPONENTS - 1) + "x"
        found, code, seen = self.run_refs(f"`{target}`")
        self.assertEqual((found[0].status, code), ("stale", 1))
        self.assertIn(target, seen)

    def test_a_long_manifest_path_is_bounded_too(self) -> None:
        deep = "a/" * preflight.MAX_REFERENCE_COMPONENTS + "x"
        found, code, seen = self.run_refs(manifest=deep)
        self.assertEqual([(f.category, f.status) for f in found], [("evidence", "unknown")])
        self.assertNotIn(deep, seen)


if __name__ == "__main__":
    unittest.main()
