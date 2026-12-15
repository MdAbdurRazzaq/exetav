"""SIF-B18 integration tests: portable exact-case verification of references and manifest evidence.

Written before the production change and run against the unmodified v0.2.0 tree to establish RED.
Synthetic repositories only, in temporary directories.

Intentional outcome change under test (documented in beta/LIMITATIONS.md and beta/JSON-REPORT-V3.md):
on a case-insensitive file system (Windows, default macOS) a reference or manifest evidence path whose
spelling differs from the real directory entry only by letter case was reported `verified_metadata`
("referenced file exists"). It is now `stale`, because the same handoff is stale on a case-sensitive
checkout. A spelling that cannot be confirmed (unreadable directory, ambiguity, a normalization or
short-name alias, a work limit) is `unknown`, never `verified_metadata`.

Real-file-system tests run on the platform they can run on:
    InsensitiveFileSystem   skipped on case-sensitive file systems (the real Windows reproduction)
    SensitiveFileSystem     skipped on case-insensitive file systems (retained for Linux validation)
Platform-independent tests inject the file-system view (`casecheck.OsFileSystem`) through a wrapper that
serves its listing through an injected view:
    InjectedListing, ResourceLimits, SafetyUnchanged
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `exetav`.
from helpers import can_symlink, exclude_from_status, git, head_of, make_repo, temp_dir, write
from exetav import preflight
from exetav.report import to_json, to_markdown

FILES = {
    "docs/log.txt": "log\n",
    "docs/Sub/Deep.txt": "deep\n",
    "docs/notes.md": "notes\n",
    "Report/Log.txt": "report\n",
}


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

    def handoff(self, evidence: list[str] = (), links: list[str] = (), name: str = "handoff.md") -> str:
        text = f"Branch: main\nHEAD: {head_of(self.repo)}\n\n"
        for target in links:
            text += f"See [the file]({target}).\n"
        text += "\n## Evidence\n\n" + "".join(f"- `{p}`\n" for p in evidence)
        write(self.repo, name, text)
        exclude_from_status(self.repo, name, "manifest.json")
        return name

    def manifest(self, evidence: list[dict]) -> str:
        write(self.repo, "manifest.json", json.dumps({"schema_version": 1, "evidence": evidence}))
        return "manifest.json"

    def run_check(self, handoff: str, manifest: str | None = None):
        return preflight.run_preflight(self.repo, handoff, manifest)

    @staticmethod
    def finding(report, subject: str):
        hits = [f for f in report.findings if f.subject == subject]
        assert len(hits) == 1, (subject, [f.subject for f in report.findings])
        return hits[0]

    def sha(self, rel: str) -> str:
        return hashlib.sha256((self.repo / rel).read_bytes()).hexdigest()


class InsensitiveFileSystem(_Base):
    """Real reproduction. Runs on Windows and default macOS; skipped where the file system is case-sensitive."""

    def setUp(self) -> None:
        super().setUp()
        if not self.insensitive:
            self.skipTest("case-sensitive file system: covered by SensitiveFileSystem")

    def test_exact_spelling_is_unchanged_and_verified(self) -> None:
        report = self.run_check(self.handoff(["docs/log.txt", "docs/Sub/Deep.txt", "Report/Log.txt"]))
        for subject in ("docs/log.txt", "docs/Sub/Deep.txt", "Report/Log.txt"):
            f = self.finding(report, subject)
            self.assertEqual((f.status, f.message), ("verified_metadata", "referenced file exists"))
        self.assertEqual(report.exit_code(), 0)

    def test_wrong_case_file_is_stale_not_verified(self) -> None:
        report = self.run_check(self.handoff(["Docs/Log.txt"]))
        f = self.finding(report, "Docs/Log.txt")
        self.assertEqual((f.status, f.category), ("stale", "reference"))
        self.assertIn("different letter case", f.message)
        self.assertIn("docs/log.txt", f.message)
        self.assertTrue(f.suggestion)
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(report.readiness()["outcome"], "contradiction_found")

    def test_each_component_is_compared(self) -> None:
        for spelled, actual in (("DOCS/Sub/Deep.txt", "docs/Sub/Deep.txt"), ("docs/sub/Deep.txt", "docs/Sub/Deep.txt"),
                                ("docs/Sub/deep.txt", "docs/Sub/Deep.txt"), ("docs/LOG.TXT", "docs/log.txt")):
            with self.subTest(spelled=spelled):
                f = self.finding(self.run_check(self.handoff([spelled])), spelled)
                self.assertEqual(f.status, "stale")
                self.assertIn(actual, f.message)

    def test_markdown_link_reference(self) -> None:
        f = self.finding(self.run_check(self.handoff(links=["Docs/log.txt"])), "Docs/log.txt")
        self.assertEqual(f.status, "stale")
        self.assertIn("different letter case", f.message)

    def test_link_is_relative_to_the_handoff_directory(self) -> None:
        write(self.repo, "notes/x.txt", "x\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "notes")
        wrong = self.run_check(self.handoff(links=["../docs/Log.txt"], name="notes/handoff.md"))
        self.assertEqual(self.finding(wrong, "../docs/Log.txt").status, "stale")
        right = self.run_check(self.handoff(links=["../docs/log.txt"], name="notes/handoff.md"))
        self.assertEqual(self.finding(right, "../docs/log.txt").status, "verified_metadata")

    def test_the_handoff_path_given_on_the_command_line_is_not_a_reference(self) -> None:
        write(self.repo, "notes/x.txt", "x\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "notes")
        self.handoff(links=["x.txt"], name="notes/handoff.md")
        report = self.run_check("Notes/handoff.md")  # command-line spelling is the user's own, not handoff content
        self.assertEqual(self.finding(report, "x.txt").status, "verified_metadata")

    def test_manifest_evidence_with_wrong_case_is_stale_even_when_the_hash_matches(self) -> None:
        manifest = self.manifest([{"path": "Docs/Log.txt", "sha256": self.sha("docs/log.txt")}])
        report = self.run_check(self.handoff(), manifest)
        f = self.finding(report, "Docs/Log.txt")
        self.assertEqual((f.status, f.category), ("stale", "evidence"))
        self.assertIn("different letter case", f.message)
        self.assertNotIn("SHA-256 matches", f.message)
        self.assertEqual(report.exit_code(), 1)

    def test_manifest_evidence_exact_spelling_is_unchanged(self) -> None:
        manifest = self.manifest([{"path": "docs/log.txt", "sha256": self.sha("docs/log.txt")},
                                  {"path": "docs/notes.md"}])
        report = self.run_check(self.handoff(), manifest)
        self.assertEqual(self.finding(report, "docs/log.txt").message, "SHA-256 matches manifest")
        self.assertEqual(self.finding(report, "docs/notes.md").message, "evidence file exists; no hash recorded")

    def test_directory_reference_with_wrong_case_stays_unknown(self) -> None:
        # SIF-DEV-002A R05: a directory is not inspected, so its spelling is not checked (as in v0.2.0).
        f = self.finding(self.run_check(self.handoff(["docs/SUB"])), "docs/SUB")
        self.assertEqual((f.status, f.message), ("unknown", "referenced path is a directory; not inspected"))

    def test_case_only_rename(self) -> None:
        os.rename(self.repo / "Report", self.repo / "report-tmp")
        os.rename(self.repo / "report-tmp", self.repo / "report")
        os.rename(self.repo / "report" / "Log.txt", self.repo / "report" / "log-tmp.txt")
        os.rename(self.repo / "report" / "log-tmp.txt", self.repo / "report" / "log.txt")
        old = self.finding(self.run_check(self.handoff(["Report/Log.txt"])), "Report/Log.txt")
        self.assertEqual(old.status, "stale")
        self.assertIn("report/log.txt", old.message)
        new = self.finding(self.run_check(self.handoff(["report/log.txt"])), "report/log.txt")
        self.assertEqual(new.status, "verified_metadata")

    def test_unicode_letter_case(self) -> None:
        write(self.repo, "docs/Résumé.txt", "r\n")
        exact = self.finding(self.run_check(self.handoff(["docs/Résumé.txt"])), "docs/Résumé.txt")
        self.assertEqual(exact.status, "verified_metadata")
        wrong = self.finding(self.run_check(self.handoff(["docs/résumé.txt"])), "docs/résumé.txt")
        self.assertEqual(wrong.status, "stale")
        self.assertIn("Résumé.txt", wrong.message)

    def test_json_and_markdown_carry_the_same_finding_and_the_schema_is_unchanged(self) -> None:
        report = self.run_check(self.handoff(["Docs/Log.txt"]))
        data = json.loads(to_json(report))
        self.assertEqual(data["schema_version"], 3)
        entry = [f for f in data["findings"] if f["subject"] == "Docs/Log.txt"][0]
        self.assertEqual(set(entry), {"status", "category", "subject", "message", "evidence", "suggestion"})
        self.assertEqual(entry["status"], "stale")
        self.assertIn(entry["message"], to_markdown(report).replace("\\x5c", "\\"))

    def test_symlink_inside_the_root_is_followed_and_each_component_checked(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("symlinks are not available")
        try:
            os.symlink(self.repo / "docs", self.repo / "link", target_is_directory=True)
        except OSError:
            self.skipTest("cannot create a directory symlink")
        exclude_from_status(self.repo, "link")
        report = self.run_check(self.handoff(["link/log.txt", "link/LOG.txt", "LINK/log.txt"]))
        self.assertEqual(self.finding(report, "link/log.txt").status, "verified_metadata")
        self.assertEqual(self.finding(report, "link/LOG.txt").status, "stale")
        self.assertEqual(self.finding(report, "LINK/log.txt").status, "stale")

    @unittest.skipUnless(os.name == "nt", "directory junctions exist on Windows only")
    def test_junction_inside_the_root_is_followed_and_each_component_checked(self) -> None:
        proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.repo / "jct"), str(self.repo / "docs")],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            self.skipTest(f"cannot create a junction: {proc.stderr or proc.stdout}")
        exclude_from_status(self.repo, "jct")
        report = self.run_check(self.handoff(["jct/log.txt", "jct/LOG.txt", "JCT/log.txt"]))
        self.assertEqual(self.finding(report, "jct/log.txt").status, "verified_metadata")
        stale = self.finding(report, "jct/LOG.txt")
        self.assertEqual(stale.status, "stale")
        self.assertIn("jct/log.txt", stale.message)
        self.assertEqual(self.finding(report, "JCT/log.txt").status, "stale")

    @unittest.skipUnless(os.name == "nt", "directory junctions exist on Windows only")
    def test_junction_leaving_the_root_is_still_rejected_and_never_listed(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("s", encoding="utf-8")
        proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.repo / "out"), str(outside)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            self.skipTest(f"cannot create a junction: {proc.stderr or proc.stdout}")
        exclude_from_status(self.repo, "out")
        with mock.patch("exetav.casecheck.CaseVerifier.verify", side_effect=AssertionError("must not be called")):
            f = self.finding(self.run_check(self.handoff(["out/secret.txt"])), "out/secret.txt")
        self.assertEqual(f.status, "rejected")


@unittest.skipUnless(os.name == "nt", "uses icacls; the injected permission tests cover other platforms")
class WindowsPermissionDenied(_Base):
    """Real access failure: the directory can be traversed (stat works) but not listed (scandir fails)."""

    def test_unlistable_directory_gives_unknown_not_verified(self) -> None:
        if not self.insensitive:
            self.skipTest("case-sensitive file system: no listing is needed")
        handoff = self.handoff(["docs/log.txt"])
        user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}"
        target = str(self.repo / "docs")
        proc = subprocess.run(["icacls", target, "/deny", f"{user}:(RD)"], capture_output=True, text=True)
        if proc.returncode != 0:
            self.skipTest(f"cannot change the directory ACL: {proc.stdout or proc.stderr}")
        self.addCleanup(lambda: subprocess.run(["icacls", target, "/remove:d", user], capture_output=True))
        try:
            os.scandir(target).close()
        except PermissionError:
            pass
        else:
            self.skipTest("the ACL did not block listing")
        report = self.run_check(handoff)
        f = self.finding(report, "docs/log.txt")
        self.assertEqual((f.status, f.category), ("unknown", "reference"))
        self.assertIn("could not be examined", f.message)
        self.assertEqual(report.exit_code(), 3)


class SensitiveFileSystem(_Base):
    """Retained for Linux validation; skipped where the file system ignores case (for example Windows)."""

    def setUp(self) -> None:
        super().setUp()
        if self.insensitive:
            self.skipTest("case-insensitive file system: covered by InsensitiveFileSystem")

    def test_wrong_case_is_still_reported_as_missing(self) -> None:
        f = self.finding(self.run_check(self.handoff(["Docs/Log.txt"])), "Docs/Log.txt")
        self.assertEqual((f.status, f.message), ("stale", "referenced path does not exist"))

    def test_exact_spelling_is_verified_with_bounded_cached_listings(self) -> None:
        from exetav.casecheck import OsFileSystem
        original = OsFileSystem.entries
        with mock.patch.object(OsFileSystem, "entries", autospec=True, side_effect=original) as listing:
            report = self.run_check(self.handoff(["docs/log.txt", "docs/Sub/Deep.txt"]))
        paths = [call.args[1] for call in listing.call_args_list]
        self.assertEqual(set(paths), {self.repo, self.repo / "docs", self.repo / "docs" / "Sub"})
        self.assertEqual(len(paths), 3)
        self.assertEqual(self.finding(report, "docs/log.txt").status, "verified_metadata")
        self.assertEqual(self.finding(report, "docs/Sub/Deep.txt").status, "verified_metadata")
        self.assertEqual(report.exit_code(), 0)


def listing(names_by_directory: dict[str, list[str]]):
    """An `entries` replacement: the named directories (by final name) show the given entries, others are real."""
    def entries(directory):
        if directory.name in names_by_directory:
            return iter(names_by_directory[directory.name])
        return iter(os.listdir(directory))
    return entries


def denying(directory_name: str):
    def entries(directory):
        if directory.name == directory_name:
            raise PermissionError(13, "Permission denied")
        return iter(os.listdir(directory))
    return entries


def forced_listing_filesystem(entries=None, same=True):
    """A file-system view whose listing and identity check can be replaced (the verifier lists every component).

    `entries(directory)` may be supplied to replace the real listing (to raise or to lie).
    """
    from exetav import casecheck

    class _Forced(casecheck.OsFileSystem):
        listed: list[str] = []

        def entries(self, directory):
            _Forced.listed.append(directory.name)
            if entries is not None:
                return entries(directory)
            return super().entries(directory)

        def same_object(self, first, second):
            return same

    _Forced.listed = []
    return _Forced


class InjectedListing(_Base):
    """Platform-independent: the listing is forced and, where needed, falsified."""

    def check(self, fs_class, refs, manifest=None):
        with mock.patch("exetav.casecheck.OsFileSystem", fs_class):
            return self.run_check(self.handoff(refs), manifest)

    def test_listing_that_shows_another_spelling_is_a_mismatch(self) -> None:
        fs = forced_listing_filesystem(entries=listing({"docs": ["LOG.TXT", "notes.md"]}))
        f = self.finding(self.check(fs, ["docs/log.txt"]), "docs/log.txt")
        self.assertEqual(f.status, "stale")
        self.assertIn("docs/LOG.TXT", f.message)
        self.assertIn("different letter case", f.message)

    def test_exact_listing_verifies(self) -> None:
        f = self.finding(self.check(forced_listing_filesystem(), ["docs/Sub/Deep.txt"]), "docs/Sub/Deep.txt")
        self.assertEqual(f.status, "verified_metadata")

    def test_permission_failure_is_unknown_never_verified(self) -> None:
        report = self.check(forced_listing_filesystem(entries=denying("docs")), ["docs/log.txt"])
        f = self.finding(report, "docs/log.txt")
        self.assertEqual((f.status, f.category), ("unknown", "reference"))
        self.assertIn("could not be examined", f.message)
        self.assertIn("Permission denied", f.message)
        self.assertEqual(report.exit_code(), 3)

    def test_permission_failure_on_manifest_evidence_is_unknown(self) -> None:
        manifest = self.manifest([{"path": "docs/log.txt", "sha256": self.sha("docs/log.txt")}])
        report = self.check(forced_listing_filesystem(entries=denying("docs")), [], manifest)
        f = self.finding(report, "docs/log.txt")
        self.assertEqual((f.status, f.category), ("unknown", "evidence"))
        self.assertNotEqual(report.exit_code(), 0)

    def test_unconfirmed_identity_is_unknown(self) -> None:
        fs = forced_listing_filesystem(entries=listing({"docs": ["LOG.TXT"]}), same=False)
        f = self.finding(self.check(fs, ["docs/log.txt"]), "docs/log.txt")
        self.assertEqual(f.status, "unknown")
        self.assertIn("exact letter case", f.message)

    def test_ambiguous_listing_is_unknown(self) -> None:
        fs = forced_listing_filesystem(entries=listing({"docs": ["Log.txt", "LOG.txt"]}))
        f = self.finding(self.check(fs, ["docs/log.txt"]), "docs/log.txt")
        self.assertEqual(f.status, "unknown")
        self.assertIn("several entries", f.message)

    def test_uncertain_never_changes_a_clean_report_into_exit_zero(self) -> None:
        fs = forced_listing_filesystem(entries=listing({"docs": ["x"]}))
        report = self.check(fs, ["docs/log.txt"])
        self.assertNotEqual(report.exit_code(), 0)
        self.assertEqual(report.counts()["verified_metadata"], 2)  # only the HEAD and branch checks


class ResourceLimits(_Base):
    def check(self, refs, **limits):
        fs = forced_listing_filesystem()
        patches = [mock.patch("exetav.casecheck.OsFileSystem", fs)]
        patches += [mock.patch(f"exetav.casecheck.{name}", value) for name, value in limits.items()]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return self.run_check(self.handoff(refs)), fs

    def test_directory_entry_limit(self) -> None:
        for i in range(12):
            write(self.repo, f"big/f{i}.txt", "x\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "big")
        report, _ = self.check(["big/f0.txt", "docs/log.txt"], MAX_DIRECTORY_ENTRIES=8)
        big = self.finding(report, "big/f0.txt")
        self.assertEqual(big.status, "unknown")
        self.assertIn("more than 8 entries", big.message)
        self.assertEqual(self.finding(report, "docs/log.txt").status, "verified_metadata")

    def test_total_work_limit_is_deterministic_and_never_verifies(self) -> None:
        refs = ["docs/log.txt", "docs/Sub/Deep.txt", "Report/Log.txt"]
        report, fs = self.check(refs, MAX_DIRECTORY_SCANS=2)
        statuses = {f.subject: f.status for f in report.findings if f.subject in refs}
        self.assertEqual(statuses["docs/log.txt"], "verified_metadata")  # root + docs
        self.assertEqual(statuses["docs/Sub/Deep.txt"], "unknown")  # needs docs/Sub: a third listing
        self.assertEqual(statuses["Report/Log.txt"], "unknown")  # needs Report: a third listing
        self.assertIn("work limit", self.finding(report, "docs/Sub/Deep.txt").message)
        again, _ = self.check(refs, MAX_DIRECTORY_SCANS=2)
        self.assertEqual([f.as_dict() for f in report.findings], [f.as_dict() for f in again.findings])

    def test_total_entry_limit(self) -> None:
        report, _ = self.check(["docs/log.txt", "Report/Log.txt"], MAX_TOTAL_ENTRIES=5)
        statuses = {f.subject: f.status for f in report.findings if f.category == "reference"}
        self.assertIn("unknown", statuses.values())
        self.assertNotIn("stale", statuses.values())

    def test_component_limit(self) -> None:
        report, fs = self.check(["docs/Sub/Deep.txt"], MAX_COMPONENTS=2)
        f = self.finding(report, "docs/Sub/Deep.txt")
        self.assertEqual(f.status, "unknown")
        self.assertIn("components", f.message)

    def test_many_references_to_one_directory_cost_one_listing(self) -> None:
        for i in range(40):
            write(self.repo, f"many/n{i}.txt", "x\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "many")
        report, fs = self.check([f"many/n{i}.txt" for i in range(40)])
        self.assertEqual(sum(1 for f in report.findings if f.status == "verified_metadata"), 40 + 2)
        self.assertEqual(fs.listed.count("many"), 1)


class SafetyUnchanged(_Base):
    """Rejected and missing references never reach the case check, and nothing is listed for them."""

    def test_rejected_references_are_not_listed_or_checked(self) -> None:
        bad = ["../outside.txt", "/etc/passwd", "C:/Windows/win.ini", "docs/CON", "docs/a.txt:stream", "docs/x.",
               "docs/../../up.txt"]
        with mock.patch("exetav.casecheck.CaseVerifier.verify", side_effect=AssertionError("must not be called")):
            report = self.run_check(self.handoff(bad))
        rejected = [f for f in report.findings if f.status == "rejected"]
        self.assertGreaterEqual(len(rejected), 5)
        self.assertEqual(report.exit_code(), 1)

    def test_missing_reference_keeps_its_message_and_is_not_checked(self) -> None:
        with mock.patch("exetav.casecheck.CaseVerifier.verify", side_effect=AssertionError("must not be called")):
            f = self.finding(self.run_check(self.handoff(["docs/absent.txt"])), "docs/absent.txt")
        self.assertEqual((f.status, f.message), ("stale", "referenced path does not exist"))
        # EXE-DEV-001: the generic sentence is still first; one sentence now names the path that was looked up.
        self.assertEqual(f.suggestion, "Update or remove the reference in the handoff. Looked for 'docs/absent.txt' "
                                       "(relative to the project root; a backticked path is not resolved from the "
                                       "handoff's directory).")

    def test_case_check_never_writes_or_opens_files(self) -> None:
        opened: list = []
        real_open = open

        def spy(file, *args, **kwargs):
            opened.append(str(file))
            return real_open(file, *args, **kwargs)

        with mock.patch("builtins.open", spy):
            from exetav import casecheck
            casecheck.CaseVerifier(self.repo).verify(["docs", "log.txt"])
        self.assertEqual(opened, [])


if __name__ == "__main__":
    unittest.main()
