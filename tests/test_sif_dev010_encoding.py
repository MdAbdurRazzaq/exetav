"""SIF-DEV-010: text encodings of the handoff and the manifest, and unescaped guidance text.

Windows tools write handoffs and manifests that are not plain UTF-8: Windows PowerShell 5.1 writes a UTF-8 byte-order mark
for `-Encoding UTF8` (measured), and documents UTF-16 LE with a byte-order mark as the default of `>` and `Out-File` (not
reproduced in the development shell, which defaulted to UTF-8; `Out-File -Encoding Unicode` was measured as UTF-16 LE); Notepad
offers both. Before SIF-DEV-010 a UTF-8 byte-order mark hid the first line of the handoff, a UTF-16 handoff was not read at all
(and exited 0 when a manifest supplied the branch and HEAD), and undecodable bytes were replaced without a word.

Synthetic repositories only. No JSON key, status, category or exit-code meaning changes.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import exclude_from_status, head_of, make_repo, temp_dir
from siftelo import preflight, report as report_module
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

    def _meta(self) -> str:
        return f"Branch: main\nHEAD: {self.head[:7]}\n"


class Utf8ByteOrderMark(_Base):
    def test_bom_does_not_hide_a_branch_on_the_first_line(self) -> None:
        plain = self._check(self._meta().encode())
        marked = self._check(BOM8 + self._meta().encode())
        self.assertEqual([f.as_dict() for f in marked.findings], [f.as_dict() for f in plain.findings])
        self.assertEqual(marked.exit_code(), plain.exit_code())
        self.assertTrue(any(f.subject == "branch" and f.status == "verified_metadata" for f in marked.findings))

    def test_bom_does_not_hide_a_blocker_on_the_first_line(self) -> None:
        report = self._check(BOM8 + b"Blocked: waiting for credentials\n", self.manifest_bytes)
        self.assertEqual([f for f in report.findings if f.category == "blocker"][0].status, "agent_reported")
        self.assertEqual(report.exit_code(), 3)

    def test_bom_does_not_hide_a_pending_approval_on_the_first_line(self) -> None:
        report = self._check(BOM8 + b"Pending approval: deploy to production\n", self.manifest_bytes)
        self.assertTrue(any(f.category == "approval" for f in report.findings))
        self.assertEqual(report.exit_code(), 3)

    def test_bom_with_crlf_keeps_line_numbers(self) -> None:
        text = f"Branch: main\r\nHEAD: {self.head[:7]}\r\n## Evidence\r\n- `README.md`\r\n"
        report = self._check(BOM8 + text.encode())
        evidence = {f.subject: f.evidence for f in report.findings if f.category == "reference"}
        self.assertEqual(evidence, {"README.md": "handoff:4"})
        self.assertEqual(report.exit_code(), 0)

    def test_bom_is_not_reported_as_a_problem(self) -> None:
        report = self._check(BOM8 + self._meta().encode())
        self.assertEqual([f for f in report.findings if f.category == "handoff"], [])


class Utf16AndUtf32Handoffs(_Base):
    TEXT = ("Branch: main\nHEAD: HEADSHA\n## Evidence\n- `docs/missing.md`\nBlocked: waiting\n"
            "Pending approval: ship\nTests passed.\n")

    def _text(self) -> str:
        return self.TEXT.replace("HEADSHA", self.head[:7])

    def _assert_not_read(self, report) -> None:
        self.assertEqual(report.exit_code(), 2)
        self.assertEqual(report.readiness()["outcome"], "error")
        self.assertEqual(len(report.errors), 1)
        self.assertIn("UTF-8", report.errors[0])
        self.assertIn("nothing was checked", report.errors[0])
        self.assertEqual(report.findings, [])

    def test_utf16_le_with_bom_is_an_input_error(self) -> None:
        self._assert_not_read(self._check(b"\xff\xfe" + self._text().encode("utf-16-le")))

    def test_utf16_le_with_bom_is_never_exit_zero_with_a_manifest(self) -> None:
        self._assert_not_read(self._check(b"\xff\xfe" + self._text().encode("utf-16-le"), self.manifest_bytes))

    def test_utf16_be_with_bom_is_an_input_error(self) -> None:
        self._assert_not_read(self._check(b"\xfe\xff" + self._text().encode("utf-16-be"), self.manifest_bytes))

    def test_utf16_without_bom_is_an_input_error(self) -> None:
        self._assert_not_read(self._check(self._text().encode("utf-16-le"), self.manifest_bytes))

    def test_utf32_with_bom_is_an_input_error(self) -> None:
        self._assert_not_read(self._check(b"\xff\xfe\x00\x00" + self._text().encode("utf-32-le"), self.manifest_bytes))

    def test_the_message_names_utf16_and_the_remedy(self) -> None:
        report = self._check(b"\xff\xfe" + self._text().encode("utf-16-le"))
        self.assertIn("UTF-16", report.errors[0])
        self.assertIn("Save", report.errors[0])
        text = report_module.to_markdown(report)
        self.assertIn("## Errors", text)

    def test_json_report_carries_the_error(self) -> None:
        report = self._check(b"\xff\xfe" + self._text().encode("utf-16-le"))
        data = json.loads(report_module.to_json(report))
        self.assertEqual(data["exit_code"], 2)
        self.assertEqual(data["schema_version"], 3)
        self.assertEqual(len(data["errors"]), 1)


class UndecodableBytes(_Base):
    def test_invalid_utf8_is_named_and_never_clean(self) -> None:
        report = self._check(self._meta().encode() + "Note: café\n".encode("cp1252"))
        found = [f for f in report.findings if f.category == "handoff" and f.status == "unknown"]
        self.assertEqual(len(found), 1)
        self.assertIn("not valid UTF-8", found[0].message)
        self.assertIn("line 3", found[0].message)
        self.assertEqual(report.exit_code(), 3)

    def test_invalid_utf8_still_reports_a_contradiction(self) -> None:
        data = self._meta().encode() + b"## Evidence\n- `docs/missing.md`\n" + b"caf\xe9\n"
        report = self._check(data)
        self.assertEqual(report.exit_code(), 1)
        self.assertTrue(any(f.status == "stale" and f.subject == "docs/missing.md" for f in report.findings))

    def test_the_first_bad_line_is_the_one_named(self) -> None:
        report = self._check(self._meta().encode() + b"fine\r\nbad \xff\r\nbad \xfe\r\n")
        message = [f.message for f in report.findings if f.category == "handoff"][0]
        self.assertIn("line 4", message)

    def test_valid_non_ascii_utf8_is_not_flagged(self) -> None:
        text = self._meta() + "Note: café — 日本語 \U0001f600\n"
        report = self._check(text.encode("utf-8"))
        self.assertEqual([f for f in report.findings if f.category == "handoff"], [])
        self.assertEqual(report.exit_code(), 0)

    def test_plain_utf8_control_is_unchanged(self) -> None:
        report = self._check(self._meta().encode())
        self.assertEqual(report.exit_code(), 0)
        self.assertEqual(report.errors, [])


class ManifestEncodings(_Base):
    def _write(self, data: bytes) -> Path:
        path = self.repo / "manifest.json"
        path.write_bytes(data)
        return path

    def test_manifest_with_utf8_bom_is_accepted(self) -> None:
        marked = load_manifest(self._write(BOM8 + self.manifest_bytes))
        plain = load_manifest(self._write(self.manifest_bytes))
        self.assertEqual(marked.expected_head, plain.expected_head)
        self.assertEqual(marked.expected_branch, plain.expected_branch)

    def test_manifest_with_utf8_bom_gives_the_same_report(self) -> None:
        plain = self._check(self._meta().encode(), self.manifest_bytes)
        marked = self._check(self._meta().encode(), BOM8 + self.manifest_bytes)
        self.assertEqual([f.as_dict() for f in marked.findings], [f.as_dict() for f in plain.findings])
        self.assertEqual(marked.exit_code(), plain.exit_code())

    def test_manifest_in_utf16_is_rejected_with_a_clear_message(self) -> None:
        text = self.manifest_bytes.decode()
        for data in (b"\xff\xfe" + text.encode("utf-16-le"), b"\xfe\xff" + text.encode("utf-16-be"),
                     text.encode("utf-16-le")):
            with self.assertRaises(ManifestError) as ctx:
                load_manifest(self._write(data))
            self.assertIn("UTF-16", str(ctx.exception))
            self.assertIn("UTF-8", str(ctx.exception))

    def test_manifest_with_invalid_utf8_keeps_its_message(self) -> None:
        with self.assertRaises(ManifestError) as ctx:
            load_manifest(self._write(b'{"schema_version": 1, "x": "caf\xe9"}'))
        self.assertEqual(str(ctx.exception), "manifest is not valid UTF-8")

    def test_a_double_bom_is_still_rejected(self) -> None:
        with self.assertRaises(ManifestError):
            load_manifest(self._write(BOM8 + BOM8 + self.manifest_bytes))


class GuidanceIsReadable(_Base):
    def test_missing_assertion_guidance_has_no_escaped_brackets(self) -> None:
        report = self._check(b"No metadata here.\n")
        text = report_module.to_markdown(report)
        self.assertNotIn("\\x3c", text)
        self.assertNotIn("\\x3e", text)
        suggestions = [f.suggestion for f in report.findings if f.subject in ("branch", "head")]
        self.assertEqual(len(suggestions), 2)
        for suggestion in suggestions:
            self.assertNotIn("<", suggestion)
            self.assertNotIn(">", suggestion)

    def test_guidance_shows_a_concrete_example_line(self) -> None:
        report = self._check(b"No metadata here.\n")
        by_subject = {f.subject: f.suggestion for f in report.findings if f.subject in ("branch", "head")}
        self.assertIn("Branch: main", by_subject["branch"])
        self.assertIn("HEAD: 3f2a9c1", by_subject["head"])


if __name__ == "__main__":
    unittest.main()
