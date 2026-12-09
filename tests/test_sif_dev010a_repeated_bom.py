"""SIF-DEV-010A: repeated leading UTF-8 byte-order marks.

SIF-DEV-010 accepted one leading UTF-8 BOM and left a second one in place as text. For the handoff that left U+FEFF at
the start of line 1, which the blocker and approval recognisers do not skip, so `BOM BOM Blocked: ...` read as no blocker
and a matching manifest gave exit 0. Exactly one optional leading BOM is accepted; two or more are an input error, for the
handoff and the manifest alike. Synthetic repositories only; no status, category or JSON key changes.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import exclude_from_status, head_of, make_repo, temp_dir
from siftelo import preflight, report as report_module, textio
from siftelo.manifest import ManifestError, load_manifest

BOM8 = b"\xef\xbb\xbf"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.repo = make_repo(Path(self._tmp.name))
        self.head = head_of(self.repo)
        exclude_from_status(self.repo, "handoff.md", "manifest.json")
        self.manifest_bytes = json.dumps({"schema_version": 1, "repository": {
            "expected_head": self.head, "expected_branch": "main"}}).encode("utf-8")

    def _check(self, data: bytes, manifest: bytes | None = None):
        (self.repo / "handoff.md").write_bytes(data)
        if manifest is not None:
            (self.repo / "manifest.json").write_bytes(manifest)
        return preflight.run_preflight(self.repo, "handoff.md", "manifest.json" if manifest is not None else None)


class RepeatedBomInTheHandoff(_Base):
    def _assert_input_error(self, report) -> None:
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual(len(report.errors), 1)
        self.assertIn("byte-order mark", report.errors[0])
        self.assertIn("one", report.errors[0])
        self.assertEqual(report.findings, [])

    def test_double_bom_before_a_first_line_blocker_is_an_input_error(self) -> None:
        self._assert_input_error(self._check(BOM8 * 2 + b"Blocked: waiting for credentials\n", self.manifest_bytes))

    def test_double_bom_before_a_pending_approval_is_an_input_error(self) -> None:
        self._assert_input_error(self._check(BOM8 * 2 + b"Pending approval: deploy to production\n", self.manifest_bytes))

    def test_three_leading_boms_are_an_input_error(self) -> None:
        self._assert_input_error(self._check(BOM8 * 3 + b"Blocked: waiting for credentials\n", self.manifest_bytes))

    def test_double_bom_is_an_input_error_without_a_manifest(self) -> None:
        self._assert_input_error(self._check(BOM8 * 2 + b"Branch: main\n"))

    def test_the_error_is_reported_in_markdown_and_json(self) -> None:
        report = self._check(BOM8 * 2 + b"Blocked: x\n", self.manifest_bytes)
        self.assertIn("## Errors", report_module.to_markdown(report))
        data = json.loads(report_module.to_json(report))
        self.assertEqual((data["exit_code"], data["schema_version"], len(data["errors"])), (2, 3, 1))

    # Controls: what stays accepted.
    def test_single_bom_blocker_is_still_recognised(self) -> None:
        report = self._check(BOM8 + b"Blocked: waiting for credentials\n", self.manifest_bytes)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.exit_code(), 3)
        self.assertTrue(any(f.category == "blocker" and f.status == "agent_reported" for f in report.findings))

    def test_single_bom_pending_approval_is_still_recognised(self) -> None:
        report = self._check(BOM8 + b"Pending approval: deploy\n", self.manifest_bytes)
        self.assertTrue(any(f.category == "approval" for f in report.findings))

    def test_ordinary_utf8_blocker_is_unchanged(self) -> None:
        report = self._check(b"Blocked: waiting for credentials\n", self.manifest_bytes)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.exit_code(), 3)

    def test_a_bom_later_in_the_file_is_not_a_leading_mark(self) -> None:
        report = self._check(b"Branch: main\n" + BOM8 + b"Blocked: x\n", self.manifest_bytes)
        self.assertEqual(report.errors, [])

    def test_non_ascii_utf8_with_one_bom_is_accepted(self) -> None:
        report = self._check(BOM8 + "Note: café ✓\n".encode("utf-8"), self.manifest_bytes)
        self.assertEqual(report.errors, [])
        self.assertFalse(any(f.status == "unknown" for f in report.findings))


class RepeatedBomInTheManifest(_Base):
    def _write(self, data: bytes) -> Path:
        path = self.repo / "manifest.json"
        path.write_bytes(data)
        return path

    def test_double_bom_manifest_names_the_byte_order_mark(self) -> None:
        with self.assertRaises(ManifestError) as ctx:
            load_manifest(self._write(BOM8 * 2 + self.manifest_bytes))
        self.assertIn("byte-order mark", str(ctx.exception))

    def test_three_bom_manifest_is_rejected_the_same_way(self) -> None:
        with self.assertRaises(ManifestError) as ctx:
            load_manifest(self._write(BOM8 * 3 + self.manifest_bytes))
        self.assertIn("byte-order mark", str(ctx.exception))

    def test_handoff_and_manifest_use_one_message(self) -> None:
        with self.assertRaises(ManifestError) as ctx:
            load_manifest(self._write(BOM8 * 2 + self.manifest_bytes))
        report = self._check(BOM8 * 2 + b"Branch: main\n")
        self.assertEqual(str(ctx.exception), textio.repeated_bom_message("manifest"))
        self.assertEqual(report.errors[0], textio.repeated_bom_message("handoff"))

    def test_double_bom_manifest_through_preflight_is_exit_2(self) -> None:
        report = self._check(b"Branch: main\n", BOM8 * 2 + self.manifest_bytes)
        self.assertEqual(report.exit_code(), 2)
        self.assertTrue(any("byte-order mark" in e for e in report.errors))

    def test_single_bom_manifest_is_still_accepted(self) -> None:
        self.assertEqual(load_manifest(self._write(BOM8 + self.manifest_bytes)).expected_head, self.head)

    def test_plain_manifest_is_still_accepted(self) -> None:
        self.assertEqual(load_manifest(self._write(self.manifest_bytes)).expected_head, self.head)


class Helper(unittest.TestCase):
    def test_has_repeated_utf8_bom(self) -> None:
        self.assertFalse(textio.has_repeated_utf8_bom(b""))
        self.assertFalse(textio.has_repeated_utf8_bom(BOM8))
        self.assertFalse(textio.has_repeated_utf8_bom(BOM8 + b"x" + BOM8))
        self.assertTrue(textio.has_repeated_utf8_bom(BOM8 * 2))
        self.assertTrue(textio.has_repeated_utf8_bom(BOM8 * 3 + b"x"))


if __name__ == "__main__":
    unittest.main()
