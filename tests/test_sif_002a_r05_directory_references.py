"""SIF-DEV-002A R05: references to directories keep their v0.2.0 outcome, `unknown`.

SIF-DEV-002 changed a wrong-case directory reference (`Docs/` for the directory `docs`) from `unknown`
("a directory; not inspected") to `stale`. That was not requested, and Siftelo does not inspect directories, so
the spelling of a directory-only reference is not a claim it checks. The reviewer asked to restore `unknown`.

Contract under test
    reference to a directory (any spelling that resolves to a directory) -> `unknown`, "a directory; not
        inspected", exit 3 on its own, exactly as in v0.2.0, with no spelling check and no work-bound use;
    reference to a FILE with a wrong-case file name -> `stale` (positively established);
    reference to a file beneath a wrongly cased directory component -> `stale`;
    file whose spelling cannot be verified -> `unknown`, never `verified_metadata`;
    manifest evidence pointing at a directory -> `stale` ("evidence file is missing"), as in v0.2.0.

The wrong-case tests need a case-insensitive file system to resolve the wrong spelling at all, and are skipped
where the file system is case-sensitive. The remaining tests run everywhere.

Written before the production change; against the SIF-DEV-002 tree the wrong-case directory tests fail (RED).
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from helpers import exclude_from_status, head_of, make_repo, temp_dir, write
from siftelo import casecheck, preflight

FILES = {
    "docs/log.txt": "log\n",
    "docs/Sub/Deep.txt": "deep\n",
    "Report/Log.txt": "report\n",
}
DIRECTORY_MESSAGE = "referenced path is a directory; not inspected"


def case_insensitive(directory: Path) -> bool:
    probe = directory / "CaseProbe.tmp"
    probe.write_text("x", encoding="utf-8")
    try:
        return (directory / "caseprobe.TMP").exists()
    finally:
        probe.unlink()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, dict(FILES), branch="main")
        self.insensitive = case_insensitive(self.tmp)

    def check(self, refs=(), links=(), manifest=None):
        text = f"Branch: main\nHEAD: {head_of(self.repo)}\n\n"
        for target in links:
            text += f"See [the place]({target}).\n"
        text += "\n## Evidence\n\n" + "".join(f"- `{p}`\n" for p in refs)
        write(self.repo, "handoff.md", text)
        names = ["handoff.md"]
        man = None
        if manifest is not None:
            write(self.repo, "manifest.json", json.dumps({"schema_version": 1, "evidence": manifest}))
            names.append("manifest.json")
            man = "manifest.json"
        exclude_from_status(self.repo, *names)
        return preflight.run_preflight(self.repo, "handoff.md", man)

    @staticmethod
    def finding(report, subject):
        hits = [f for f in report.findings if f.subject == subject]
        assert len(hits) == 1, (subject, [(f.subject, f.status) for f in report.findings])
        return hits[0]


class DirectoryReferencesStayUnknown(_Base):
    def test_exact_directory_reference_is_unknown(self) -> None:
        f = self.finding(self.check(["docs/", "docs/Sub"]), "docs/")
        self.assertEqual((f.status, f.message), ("unknown", DIRECTORY_MESSAGE))
        g = self.finding(self.check(["docs/Sub"]), "docs/Sub")
        self.assertEqual((g.status, g.message), ("unknown", DIRECTORY_MESSAGE))

    def test_wrong_case_directory_reference_is_unknown_not_stale(self) -> None:
        if not self.insensitive:
            self.skipTest("a wrong-case directory resolves only on a case-insensitive file system")
        for ref in ("Docs/", "DOCS/", "Docs/sub", "docs/SUB/", "REPORT/"):
            with self.subTest(reference=ref):
                report = self.check([ref])
                f = self.finding(report, ref)
                self.assertEqual((f.status, f.message), ("unknown", DIRECTORY_MESSAGE))
                self.assertEqual(report.exit_code(), 3)

    def test_wrong_case_directory_link_is_unknown_not_stale(self) -> None:
        if not self.insensitive:
            self.skipTest("a wrong-case directory resolves only on a case-insensitive file system")
        report = self.check(links=["Docs/Sub/"])
        f = self.finding(report, "Docs/Sub/")
        self.assertEqual((f.status, f.message), ("unknown", DIRECTORY_MESSAGE))

    def test_directory_reference_does_not_consult_the_spelling_verifier(self) -> None:
        with mock.patch.object(casecheck.CaseVerifier, "verify", side_effect=AssertionError("must not be called")):
            report = self.check(["docs/", "docs/Sub"])
        self.assertEqual({f.status for f in report.findings if f.subject in ("docs/", "docs/Sub")}, {"unknown"})

    def test_directory_reference_uses_no_work_budget(self) -> None:
        with mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 0):
            report = self.check(["docs/", "docs/Sub"])
        for subject in ("docs/", "docs/Sub"):
            self.assertEqual(self.finding(report, subject).message, DIRECTORY_MESSAGE)

    def test_a_missing_directory_is_still_stale(self) -> None:
        f = self.finding(self.check(["nowhere/"]), "nowhere/")
        self.assertEqual((f.status, f.message), ("stale", "referenced path does not exist"))


class FileReferencesKeepTheCaseCheck(_Base):
    def setUp(self) -> None:
        super().setUp()
        if not self.insensitive:
            self.skipTest("a wrong-case file resolves only on a case-insensitive file system")

    def test_wrong_case_file_name_is_stale(self) -> None:
        f = self.finding(self.check(["docs/LOG.txt"]), "docs/LOG.txt")
        self.assertEqual(f.status, "stale")
        self.assertIn("different letter case", f.message)

    def test_file_beneath_a_wrongly_cased_directory_is_stale(self) -> None:
        for ref in ("Docs/log.txt", "DOCS/sub/Deep.txt", "docs/SUB/Deep.txt", "report/Log.txt"):
            with self.subTest(reference=ref):
                f = self.finding(self.check([ref]), ref)
                self.assertEqual(f.status, "stale")
                self.assertIn("different letter case", f.message)

    def test_file_beneath_a_wrongly_cased_directory_via_a_link_is_stale(self) -> None:
        f = self.finding(self.check(links=["Docs/Sub/Deep.txt"]), "Docs/Sub/Deep.txt")
        self.assertEqual(f.status, "stale")

    def test_exact_file_references_are_unchanged(self) -> None:
        report = self.check(["docs/log.txt", "docs/Sub/Deep.txt", "Report/Log.txt"])
        for subject in ("docs/log.txt", "docs/Sub/Deep.txt", "Report/Log.txt"):
            self.assertEqual(self.finding(report, subject).status, "verified_metadata")
        self.assertEqual(report.exit_code(), 0)


class UnverifiableFileSpellingStaysUnknown(_Base):
    def test_unlistable_directory_makes_a_file_reference_unknown(self) -> None:
        def denying(self_fs, directory):
            if directory.name == "docs":
                raise PermissionError(13, "Permission denied")
            return iter(sorted(p.name for p in directory.iterdir()))

        with mock.patch.object(casecheck.OsFileSystem, "entries", denying):
            report = self.check(["docs/log.txt"])
        f = self.finding(report, "docs/log.txt")
        self.assertEqual(f.status, "unknown")
        self.assertEqual(report.exit_code(), 3)

    def test_work_limit_makes_a_file_reference_unknown_and_a_directory_reference_still_unknown_for_its_own_reason(self) -> None:
        with mock.patch.object(casecheck, "MAX_DIRECTORY_SCANS", 0):
            report = self.check(["docs/log.txt", "docs/"])
        self.assertEqual(self.finding(report, "docs/log.txt").status, "unknown")
        self.assertIn("work limit", self.finding(report, "docs/log.txt").message)
        self.assertEqual(self.finding(report, "docs/").message, DIRECTORY_MESSAGE)


class ManifestEvidenceDirectory(_Base):
    def test_evidence_that_is_a_directory_is_stale_as_in_v020(self) -> None:
        report = self.check(manifest=[{"path": "docs"}])
        f = self.finding(report, "docs")
        self.assertEqual((f.status, f.message), ("stale", "evidence file is missing"))


class DocumentationMatches(unittest.TestCase):
    def test_limitations_no_longer_claims_a_wrong_case_directory_is_stale(self) -> None:
        root = Path(__file__).resolve().parent.parent
        text = " ".join((root / "beta" / "LIMITATIONS.md").read_text(encoding="utf-8").split())
        self.assertNotIn("and is now `stale`, because the spelling mismatch is positively established", text)
        self.assertIn("A reference to a directory is not inspected", text)
        self.assertIn("`unknown`", text)


if __name__ == "__main__":
    unittest.main()
