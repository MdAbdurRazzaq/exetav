"""EXE-DEV-006D: the handoff and the manifest are never read far past their size limits.

Synthetic repositories only.
"""

from __future__ import annotations

import tracemalloc
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import exclude_from_status, make_repo, temp_dir, write

from exetav import preflight
from exetav.manifest import MAX_MANIFEST_BYTES, ManifestError, load_manifest

LIMIT = 1024 * 1024  # stated here, not imported: a change of the limit must be a deliberate test change
HUGE = 64 * 1024 * 1024
PEAK_ALLOWED = 8 * 1024 * 1024
TOO_LARGE = "handoff exceeds 1 MiB"


def peak_of(action) -> tuple[object, int]:
    tracemalloc.start()
    try:
        result = action()
        return result, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


class HandoffReadTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.repo = make_repo(Path(self._tmp.__enter__()))
        self.handoff = self.repo / "handoff.md"
        exclude_from_status(self.repo, "handoff.md")

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def run_with(self, content: bytes) -> preflight.PreflightReport:
        self.handoff.write_bytes(content)
        return preflight.run_preflight(self.repo, Path("handoff.md"))

    @staticmethod
    def of_size(size: int, head: bytes = b"Branch: main\n") -> bytes:
        return head + b"\n" * (size - len(head))

    def test_oversized_handoff_is_not_loaded_into_memory(self) -> None:
        with self.handoff.open("wb") as fh:
            fh.truncate(HUGE)
        report, peak = peak_of(lambda: preflight.run_preflight(self.repo, Path("handoff.md")))
        self.assertEqual(report.errors, [TOO_LARGE])
        self.assertLess(peak, PEAK_ALLOWED)

    def test_handoff_at_the_limit_is_read(self) -> None:
        report = self.run_with(self.of_size(LIMIT))
        self.assertEqual(report.errors, [])

    def test_last_byte_of_a_handoff_at_the_limit_is_read(self) -> None:
        tail = b"\nSee [gone](missing.txt).\n"
        report = self.run_with(self.of_size(LIMIT - len(tail)) + tail)
        self.assertTrue(any("missing.txt" in f.subject or "missing.txt" in f.detail for f in report.findings))

    def test_one_byte_over_the_limit_is_refused(self) -> None:
        self.assertEqual(self.run_with(self.of_size(LIMIT + 1)).errors, [TOO_LARGE])

    def test_size_is_reported_before_the_encoding(self) -> None:
        # Unchanged order: an oversized file is "too large" whatever it holds.
        for name, head in (("UTF-16", b"\xff\xfe"), ("repeated BOM", b"\xef\xbb\xbf" * 2), ("bad UTF-8", b"\xff")):
            with self.subTest(name):
                self.assertEqual(self.run_with(self.of_size(LIMIT + 1, head)).errors, [TOO_LARGE])

    def test_malformed_input_within_the_limit_is_unchanged(self) -> None:
        for name, content, expected in (("UTF-16", "Branch: main\n".encode("utf-16"), "not UTF-8 text"),
                                        ("repeated BOM", b"\xef\xbb\xbf" * 2 + b"x\n", "byte-order mark")):
            with self.subTest(name):
                errors = self.run_with(content).errors
                self.assertEqual(len(errors), 1)
                self.assertIn(expected, errors[0])

    def test_unreadable_handoff_is_still_an_input_error(self) -> None:
        self.handoff.write_bytes(b"Branch: main\n")
        real = Path.open

        def fail(path: Path, *args, **kwargs):
            if path.name == "handoff.md":
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "open", fail):
            report = preflight.run_preflight(self.repo, Path("handoff.md"))
        self.assertEqual(report.errors, ["cannot read handoff: Permission denied"])


class ManifestReadTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(self._tmp.__enter__())

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def test_manifest_that_grew_after_the_size_check_is_not_loaded(self) -> None:
        path = self.tmp / "manifest.json"
        with path.open("wb") as fh:
            fh.truncate(HUGE)

        def load() -> str:
            with mock.patch.object(Path, "stat", return_value=SimpleNamespace(st_size=0)):
                with self.assertRaises(ManifestError) as caught:
                    load_manifest(path)
            return str(caught.exception)

        message, peak = peak_of(load)
        self.assertEqual(message, f"manifest exceeds {MAX_MANIFEST_BYTES} bytes")
        self.assertLess(peak, PEAK_ALLOWED)

    def test_manifest_at_and_over_the_limit(self) -> None:
        body = b'{"schema_version": 1}'
        path = write(self.tmp, "manifest.json", "")
        path.write_bytes(body + b" " * (MAX_MANIFEST_BYTES - len(body)))
        self.assertIsNotNone(load_manifest(path))
        path.write_bytes(body + b" " * (MAX_MANIFEST_BYTES + 1 - len(body)))
        with self.assertRaisesRegex(ManifestError, "manifest exceeds"):
            load_manifest(path)


if __name__ == "__main__":
    unittest.main()
