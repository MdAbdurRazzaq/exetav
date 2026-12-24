"""EXE-MISSION-002: every command in one installation section names one release."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"
FILE_VERSION = re.compile(r"(?:exetav|siftelo)-(\d+)\\?\.(\d+)\\?\.(\d+)")


class InstallationCommands(unittest.TestCase):
    def test_each_section_checks_and_installs_the_same_release(self) -> None:
        if not README.is_file():
            self.skipTest("README.md is not part of this tree")
        sections = re.split(r"(?m)^(?=#{2,3} )", README.read_text(encoding="utf-8"))
        checked = 0
        for section in sections:
            code = "".join(re.findall(r"(?ms)^```(?:powershell|bash)\n(.*?)^```", section))
            versions = set(FILE_VERSION.findall(code))
            if versions:
                checked += 1
                self.assertEqual(len(versions), 1, (section.splitlines()[0], sorted(versions)))
        self.assertGreaterEqual(checked, 2)


if __name__ == "__main__":
    unittest.main()
