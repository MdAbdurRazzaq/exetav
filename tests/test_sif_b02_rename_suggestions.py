"""SIF-B02 tests: conservative, advisory rename suggestions from staged renames.

Written before the production change and run against the unmodified v0.2.0 tree to establish RED.
Synthetic repositories only, in temporary directories.

Scope delivered in v0.3.0 (milestone SIF-DEV-002): staged rename information from the corrected
`status --porcelain=v1 -z` parser (SIF-B17). Committed renames via `git diff` are DEFERRED (see the report):
nothing here runs any new Git command, and `test_no_new_git_command_is_run` pins that.

The suggestion is advisory text on the existing `Finding.suggestion` field. It must never:
    * change a finding's status, category, subject, message or evidence, or any count, readiness outcome,
      exit code, schema or JSON key;
    * make stale evidence verified, or itself be reported as existing or hashed;
    * be offered for rejected, uncertain, hash-mismatch or case-mismatch findings;
    * name an unsafe, non-regular, out-of-root, symlinked, ambiguous or non-exact-case candidate.

Test groups
    StagedRenames        real Git `git mv` (Windows and POSIX)
    Negatives            plain moves, rewrites, copies, uncertainty: the suggestion stays generic
    CandidateHygiene     what may and may not be named
    Rendering            Markdown/JSON agreement and escaping of untrusted names
    Invariants           nothing but suggestion text changes; no new Git command; schema unchanged
    SuggestUnits         the `exetav.suggest` module in isolation, with injected inputs
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `exetav`.
from helpers import can_symlink, exclude_from_status, git, head_of, make_repo, temp_dir, write
from exetav import gitinspect, preflight
from exetav.report import to_json, to_markdown

GENERIC_REFERENCE = "Update or remove the reference in the handoff."
GENERIC_EVIDENCE = "Regenerate the evidence file or correct the manifest path."
# EXE-DEV-001: a missing reference also names the project-root-relative path that was looked up. These tests are about
# rename suggestions, so they pin the generic sentence plus that one added sentence and nothing else.
def looked_for(subject: str) -> str:
    return (f" Looked for '{subject}' (relative to the project root; a backticked path is not resolved from the "
            f"handoff's directory).")


GENERIC_LOOKED_OLD = GENERIC_REFERENCE + looked_for("docs/old.txt")
BODY = "alpha\nbeta\ngamma\ndelta\nepsilon\nzeta\neta\ntheta\n"

FILES = {
    "docs/old.txt": BODY,
    "docs/keep.txt": "keep\n",
    "evidence/log.txt": "log line 1\nlog line 2\nlog line 3\nlog line 4\nlog line 5\n",
}


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, dict(FILES), branch="main")

    def handoff(self, evidence=(), links=(), name: str = "handoff.md") -> str:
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
        assert len(hits) == 1, (subject, [(f.subject, f.status) for f in report.findings])
        return hits[0]

    def assert_generic(self, f, generic: str | None = None) -> None:
        if generic is None:  # a reference finding: the generic sentence and the EXE-DEV-001 lookup sentence
            generic = GENERIC_REFERENCE + looked_for(f.subject)
        self.assertEqual(f.suggestion, generic)


class StagedRenames(_Base):
    def test_staged_rename_is_suggested_for_a_missing_reference(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        report = self.run_check(self.handoff(["docs/old.txt"]))
        f = self.finding(report, "docs/old.txt")
        self.assertEqual((f.status, f.category, f.message), ("stale", "reference", "referenced path does not exist"))
        self.assertTrue(f.suggestion.startswith(GENERIC_REFERENCE), f.suggestion)
        self.assertIn("docs/new.txt", f.suggestion)
        self.assertIn("suggestion only", f.suggestion)
        self.assertIn("not verified", f.suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_the_suggestion_does_not_claim_identity_or_validity(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        text = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt").suggestion
        self.assertIn("heuristic", text)
        self.assertIn("not proof", text)
        self.assertIn("still reported as stale", text)
        for forbidden in ("renamed to", "was moved", "has moved", "is now at", "verified as", "same file."):
            self.assertNotIn(forbidden, text)

    def test_markdown_link_reference(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(links=["docs/old.txt"])), "docs/old.txt")
        self.assertIn("docs/new.txt", f.suggestion)

    def test_link_relative_to_the_handoff_directory_is_resolved_before_matching(self) -> None:
        write(self.repo, "notes/seed.txt", "s\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "notes")
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(links=["../docs/old.txt"], name="notes/handoff.md")),
                         "../docs/old.txt")
        self.assertIn("docs/new.txt", f.suggestion)
        self.assertIn("relative to the project root", f.suggestion)

    def test_missing_manifest_evidence_gets_the_suggestion_and_stays_stale(self) -> None:
        git(self.repo, "mv", "evidence/log.txt", "evidence/log-2.txt")
        manifest = self.manifest([{"path": "evidence/log.txt", "sha256": "0" * 64}])
        report = self.run_check(self.handoff(), manifest)
        f = self.finding(report, "evidence/log.txt")
        self.assertEqual((f.status, f.category, f.message), ("stale", "evidence", "evidence file is missing"))
        self.assertTrue(f.suggestion.startswith(GENERIC_EVIDENCE), f.suggestion)
        self.assertIn("evidence/log-2.txt", f.suggestion)
        self.assertEqual(report.exit_code(), 1)

    def test_candidate_is_never_reported_as_existing_or_hashed(self) -> None:
        git(self.repo, "mv", "evidence/log.txt", "evidence/log-2.txt")
        manifest = self.manifest([{"path": "evidence/log.txt", "sha256": "0" * 64}])
        report = self.run_check(self.handoff(["evidence/log.txt"]), manifest)
        self.assertEqual([f for f in report.findings if f.subject == "evidence/log-2.txt"], [])
        self.assertEqual([f for f in report.findings if "SHA-256" in f.message], [])
        self.assertEqual(report.counts()["verified_metadata"], 2)  # HEAD and branch only

    def test_rename_with_modified_content_is_still_a_git_staged_rename(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        write(self.repo, "docs/new.txt", BODY + "one more line\n")
        git(self.repo, "add", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assertIn("docs/new.txt", f.suggestion)
        self.assertIn("not proof", f.suggestion)

    def test_non_ascii_and_space_destination_is_named_exactly(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/résumé log.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assertIn("docs/résumé log.txt", f.suggestion)
        self.assertNotIn("\\303", f.suggestion)

    @unittest.skipUnless(os.name == "posix", "a literal ' -> ' file name needs a POSIX filesystem (retained for Linux)")
    def test_literal_arrow_destination_on_posix(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/a -> b.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assertIn("docs/a -> b.txt", f.suggestion)

    @unittest.skipUnless(os.name == "posix", "a literal backslash file name needs a POSIX filesystem (retained for Linux)")
    def test_literal_backslash_destination_on_posix(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/back\\slash.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assertIn("docs/back\\slash.txt", f.suggestion)

    def test_destination_moved_to_another_directory(self) -> None:
        (self.repo / "archive").mkdir()
        git(self.repo, "mv", "docs/old.txt", "archive/old.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assertIn("archive/old.txt", f.suggestion)


class Negatives(_Base):
    def test_plain_move_without_git_pairing_gets_no_suggestion(self) -> None:
        os.replace(self.repo / "docs" / "old.txt", self.repo / "docs" / "moved.txt")  # unstaged: " D" + "??"
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assert_generic(f)

    def test_delete_and_unrelated_add_with_the_same_basename_gets_no_suggestion(self) -> None:
        git(self.repo, "rm", "-q", "docs/old.txt")
        write(self.repo, "evidence/old.txt", "completely different content\nnothing alike\n")
        git(self.repo, "add", "evidence/old.txt")
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assert_generic(f)

    def test_untracked_file_with_a_similar_name_gets_no_suggestion(self) -> None:
        os.remove(self.repo / "docs" / "old.txt")
        write(self.repo, "docs/old-copy.txt", BODY)
        f = self.finding(self.run_check(self.handoff(["docs/old.txt"])), "docs/old.txt")
        self.assert_generic(f)

    def test_existing_reference_is_untouched(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["docs/keep.txt"])), "docs/keep.txt")
        self.assertEqual((f.status, f.suggestion), ("verified_metadata", None))

    def test_rejected_reference_gets_no_suggestion(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["../docs/old.txt"])), "../docs/old.txt")
        self.assertEqual(f.status, "rejected")
        self.assertEqual(f.suggestion, "Use a path inside the project root.")

    def test_hash_mismatch_gets_no_suggestion(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        manifest = self.manifest([{"path": "docs/keep.txt", "sha256": "0" * 64}])
        report = self.run_check(self.handoff(), manifest)
        f = self.finding(report, "docs/keep.txt")
        self.assertEqual(f.suggestion, "The evidence changed after it was recorded; re-review it.")

    def test_directory_reference_is_not_given_a_suggestion(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["docs/"])), "docs/")
        self.assertEqual((f.status, f.suggestion), ("unknown", None))

    def test_unrelated_stale_reference_gets_no_suggestion(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["docs/never-existed.txt"])), "docs/never-existed.txt")
        self.assert_generic(f)

    def test_status_not_inspected_gives_no_suggestion_and_no_crash(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        git(self.repo, "config", "filter.x.clean", "cat")  # an audited config key: status is not run
        report = self.run_check(self.handoff(["docs/old.txt"]))
        self.assertFalse(report.repository["status_inspected"])
        self.assert_generic(self.finding(report, "docs/old.txt"))

    def test_malformed_status_output_gives_no_suggestion_and_no_crash(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            return b"R  docs/new.txt\x00" if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            report = self.run_check(self.handoff(["docs/old.txt"]))
        self.assertFalse(report.repository["status_inspected"])
        self.assert_generic(self.finding(report, "docs/old.txt"))

    def test_project_root_inside_another_repository_gives_no_suggestion(self) -> None:
        outer = self.tmp / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        git(outer, "init", "-q", "-b", "main")
        write(inner, "docs/old.txt", BODY)
        write(inner, "handoff.md", "Branch: main\n\n## Evidence\n\n- `docs/old.txt`\n")
        git(outer, "add", ".")
        git(outer, "commit", "-q", "-m", "x")
        git(outer, "mv", "inner/docs/old.txt", "inner/docs/new.txt")
        report = preflight.run_preflight(inner, "handoff.md")
        self.assertFalse(report.repository["status_inspected"])
        self.assert_generic(self.finding(report, "docs/old.txt"))

    def test_case_mismatch_keeps_its_own_suggestion(self) -> None:
        if not (self.repo / "DOCS" / "keep.txt").exists():
            self.skipTest("needs a case-insensitive file system")
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        f = self.finding(self.run_check(self.handoff(["DOCS/keep.txt"])), "DOCS/keep.txt")
        self.assertEqual(f.status, "stale")
        self.assertNotIn("Possible new location", f.suggestion)


class CandidateHygiene(_Base):
    def staged_rename(self, dest: str = "docs/new.txt") -> None:
        git(self.repo, "mv", "docs/old.txt", dest)

    def suggestion(self, evidence=("docs/old.txt",), **kw) -> str:
        return self.finding(self.run_check(self.handoff(list(evidence), **kw)), evidence[0]).suggestion

    def test_symlink_destination_is_not_suggested(self) -> None:
        if not can_symlink(self.tmp):
            self.skipTest("symlinks are not available")
        os.remove(self.repo / "docs" / "old.txt")
        try:
            os.symlink(self.repo / "docs" / "keep.txt", self.repo / "docs" / "link.txt")
        except OSError:
            self.skipTest("cannot create a symlink")
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):  # Git reporting the symlink as the rename destination
            return b"R  docs/link.txt\x00docs/old.txt\x00" if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            self.assertEqual(self.suggestion(), GENERIC_LOOKED_OLD)

    def test_directory_destination_is_not_suggested(self) -> None:
        self.staged_rename()
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            if "status" in argv:
                return b"R  docs\x00docs/old.txt\x00"  # a directory as the destination
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            text = self.suggestion()
        self.assertEqual(text, GENERIC_LOOKED_OLD)

    def test_destination_that_no_longer_exists_is_not_suggested(self) -> None:
        self.staged_rename()
        os.remove(self.repo / "docs" / "new.txt")
        self.assertEqual(self.suggestion(), GENERIC_LOOKED_OLD)

    def test_the_handoff_and_the_manifest_are_never_candidates(self) -> None:
        os.remove(self.repo / "docs" / "old.txt")
        self.handoff(["docs/old.txt"])
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            if "status" in argv:
                return b"R  handoff.md\x00docs/old.txt\x00"
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            report = self.run_check("handoff.md")
        self.assert_generic(self.finding(report, "docs/old.txt"))

    def test_unsafe_destinations_from_git_output_are_never_named(self) -> None:
        real = gitinspect.run_bounded
        os.remove(self.repo / "docs" / "old.txt")
        for label, dest in {"parent traversal": "../outside.txt", "absolute posix": "/etc/passwd",
                            "drive": "C:/Windows/win.ini", "dot component": "docs/./new.txt",
                            "empty component": "docs//new.txt", "trailing dot": "docs/new.",
                            "device name": "docs/CON", "backslash traversal": "docs\\..\\..\\x"}.items():
            with self.subTest(label=label):
                payload = f"R  {dest}\x00docs/old.txt\x00".encode()

                def fake(argv, _p=payload, **kwargs):
                    return _p if "status" in argv else real(argv, **kwargs)

                with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
                    report = self.run_check(self.handoff(["docs/old.txt"]))
                self.assert_generic(self.finding(report, "docs/old.txt"))

    def test_destination_with_wrong_case_is_not_suggested(self) -> None:
        self.staged_rename("docs/new.txt")
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            return b"R  docs/NEW.txt\x00docs/old.txt\x00" if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            text = self.suggestion()
        # On a case-insensitive file system the wrongly cased destination resolves, so the exact-case check
        # (SIF-B18) must refuse it; on a case-sensitive one it does not exist. Either way it is not offered.
        self.assertEqual(text, GENERIC_LOOKED_OLD)

    def test_overlong_destination_is_not_suggested(self) -> None:
        from exetav import suggest
        long_name = "docs/" + "n" * (suggest.MAX_CANDIDATE_LENGTH + 10) + ".txt"
        write(self.repo, long_name, "x\n")
        os.remove(self.repo / "docs" / "old.txt")
        real = gitinspect.run_bounded

        def fake(argv, **kwargs):
            return f"R  {long_name}\x00docs/old.txt\x00".encode() if "status" in argv else real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=fake):
            self.assertEqual(self.suggestion(), GENERIC_LOOKED_OLD)


class Rendering(_Base):
    def test_json_and_markdown_carry_the_same_suggestion(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        report = self.run_check(self.handoff(["docs/old.txt"]))
        data = json.loads(to_json(report))
        entry = [f for f in data["findings"] if f["subject"] == "docs/old.txt"][0]
        self.assertIn("docs/new.txt", entry["suggestion"])
        self.assertIn(f"  - next: {entry['suggestion']}", to_markdown(report))

    def test_untrusted_destination_name_is_escaped_in_markdown(self) -> None:
        # Backtick, brackets and parentheses are legal in Windows file names and would otherwise start a
        # Markdown code span or link inside the report.
        hostile = "docs/n`w [a](x.invalid).txt"
        git(self.repo, "mv", "docs/old.txt", hostile)
        report = self.run_check(self.handoff(["docs/old.txt"]))
        suggestion = self.finding(report, "docs/old.txt").suggestion
        self.assertIn(hostile, suggestion, "the JSON value carries the exact name")
        line = [x for x in to_markdown(report).splitlines() if x.startswith("  - next:") and "Possible" in x][0]
        self.assertNotIn("`", line)
        self.assertNotIn("[a]", line)
        self.assertIn("\\x60", line)
        self.assertIn("\\x5ba\\x5d(x.invalid)", line)

    @unittest.skipUnless(os.name == "posix", "newline and ESC in file names need a POSIX filesystem (retained for Linux)")
    def test_control_characters_in_a_destination_are_escaped_in_markdown(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/line\nbreak\x1b[31m.txt")
        text = to_markdown(self.run_check(self.handoff(["docs/old.txt"])))
        self.assertNotIn("\x1b", text)
        self.assertIn("\\n", text)

    def test_schema_and_keys_are_unchanged(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        data = json.loads(to_json(self.run_check(self.handoff(["docs/old.txt"]))))
        self.assertEqual(data["schema_version"], 3)
        self.assertEqual(data["schema"], "siftelo/preflight-report")
        for f in data["findings"]:
            self.assertEqual(set(f), {"status", "category", "subject", "message", "evidence", "suggestion"})
        for c in data["repository"]["changed_files"]:
            self.assertEqual(set(c), {"status", "path"})


class Invariants(_Base):
    def comparable(self, report):
        return [(f.status, f.category, f.subject, f.message, f.evidence) for f in report.findings]

    def test_only_suggestion_text_differs_from_a_run_without_suggestions(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        git(self.repo, "mv", "evidence/log.txt", "evidence/log-2.txt")
        manifest = self.manifest([{"path": "evidence/log.txt", "sha256": "0" * 64}, {"path": "docs/keep.txt"}])
        handoff = self.handoff(["docs/old.txt", "docs/keep.txt", "../x", "docs/none.txt"], links=["docs/old.txt"])
        with_suggestions = self.run_check(handoff, manifest)
        with mock.patch("exetav.suggest.RenameSuggester.extend", lambda self, base, relative: base):
            without = self.run_check(handoff, manifest)
        self.assertEqual(self.comparable(with_suggestions), self.comparable(without))
        self.assertEqual(with_suggestions.counts(), without.counts())
        self.assertEqual(with_suggestions.readiness(), without.readiness())
        self.assertEqual(with_suggestions.exit_code(), without.exit_code())
        self.assertEqual(with_suggestions.repository, without.repository)
        changed = [(a.subject) for a, b in zip(with_suggestions.findings, without.findings)
                   if a.suggestion != b.suggestion]
        self.assertTrue(changed, "the fixture must exercise at least one suggestion")

    def test_no_new_git_command_is_run(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        real = gitinspect.run_bounded
        seen: list[list[str]] = []

        def spy(argv, **kwargs):
            seen.append(list(argv))
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            self.run_check(self.handoff(["docs/old.txt"]))
        subcommands = {a for argv in seen for a in argv
                       if a in {"diff", "log", "show", "fetch", "ls-files", "cat-file", "merge-base", "ls-tree"}}
        self.assertEqual(subcommands, set())
        self.assertEqual(len([a for a in seen if "status" in a]), 1)

    def test_the_handoff_and_manifest_files_are_not_rewritten(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        handoff = self.handoff(["docs/old.txt"])
        manifest = self.manifest([])
        before = {p: (self.repo / p).read_bytes() for p in (handoff, manifest)}
        self.run_check(handoff, manifest)
        self.assertEqual(before, {p: (self.repo / p).read_bytes() for p in (handoff, manifest)})

    def test_working_tree_and_index_are_not_modified(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        before = git(self.repo, "status", "--porcelain=v1", "-z")
        self.run_check(self.handoff(["docs/old.txt"]))
        self.assertEqual(git(self.repo, "status", "--porcelain=v1", "-z"), before)

    def test_without_a_stale_reference_the_report_is_unchanged_by_the_feature(self) -> None:
        handoff = self.handoff(["docs/keep.txt"])
        a = to_json(self.run_check(handoff))
        with mock.patch("exetav.suggest.RenameSuggester.extend", lambda self, base, relative: base):
            b = to_json(self.run_check(handoff))
        self.assertEqual(a, b)


class SuggestUnits(unittest.TestCase):
    """`exetav.suggest` in isolation."""

    def setUp(self) -> None:
        from exetav import casecheck, suggest
        self.suggest, self.casecheck = suggest, casecheck
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        names = ["docs/new.txt", "docs/n1.txt", "docs/n2.txt", "docs/n3.txt", "docs/n4.txt", "docs/résumé.txt"]
        if os.name == "posix":
            names.append("docs/line\nbreak.txt")
        for rel in names:
            write(self.root, rel, "x\n")

    def make(self, files, excluded=()):
        index = self.suggest.rename_index(files)
        return self.suggest.RenameSuggester(self.root, index, self.casecheck.CaseVerifier(self.root),
                                            excluded=set(excluded))

    def cf(self, status, path, origin):
        return gitinspect.ChangedFile(status, path, origin)

    def test_rename_index_keeps_only_staged_renames_with_an_origin(self) -> None:
        index = self.suggest.rename_index([self.cf("R ", "b", "a"), self.cf(" R", "d", "c"), self.cf("C ", "f", "e"),
                                           self.cf(" M", "g", None), self.cf("??", "h", None)])
        # SIF-DEV-002A: only a STAGED rename (R in the index column) counts; a work-tree ` R` does not.
        self.assertEqual(index, {"a": ["b"]})

    def test_one_valid_candidate(self) -> None:
        s = self.make([self.cf("R ", "docs/new.txt", "docs/old.txt")])
        text = s.extend(GENERIC_REFERENCE, "docs/old.txt")
        self.assertTrue(text.startswith(GENERIC_REFERENCE))
        self.assertIn("docs/new.txt", text)

    def test_no_entry_returns_the_base_unchanged(self) -> None:
        s = self.make([self.cf("R ", "docs/new.txt", "docs/old.txt")])
        self.assertEqual(s.extend(GENERIC_REFERENCE, "docs/other.txt"), GENERIC_REFERENCE)

    def test_at_most_three_candidates_and_none_selected(self) -> None:
        files = [self.cf("R ", f"docs/n{i}.txt", "docs/old.txt") for i in (1, 2, 3, 4)] + \
                [self.cf("R ", "docs/new.txt", "docs/old.txt")]
        text = self.make(files).extend(GENERIC_REFERENCE, "docs/old.txt")
        listed = [p for p in ("docs/n1.txt", "docs/n2.txt", "docs/n3.txt", "docs/n4.txt", "docs/new.txt") if p in text]
        self.assertEqual(len(listed), 3)
        self.assertIn("none selected", text)
        self.assertIn("several", text.lower())

    def test_only_valid_candidates_are_counted(self) -> None:
        files = [self.cf("R ", "docs/missing-1.txt", "docs/old.txt"), self.cf("R ", "docs/new.txt", "docs/old.txt")]
        text = self.make(files).extend(GENERIC_REFERENCE, "docs/old.txt")
        self.assertIn("docs/new.txt", text)
        self.assertNotIn("missing-1", text)
        self.assertNotIn("none selected", text)

    def test_candidate_check_budget_is_bounded(self) -> None:
        s = self.make([self.cf("R ", "docs/new.txt", "docs/old.txt")])
        s.checks_left = 0
        self.assertEqual(s.extend(GENERIC_REFERENCE, "docs/old.txt"), GENERIC_REFERENCE)

    def test_overlong_candidate_is_skipped(self) -> None:
        name = "docs/" + "n" * (self.suggest.MAX_CANDIDATE_LENGTH + 5) + ".txt"
        write(self.root, name, "x\n")
        self.assertEqual(self.make([self.cf("R ", name, "docs/old.txt")]).extend(GENERIC_REFERENCE, "docs/old.txt"),
                         GENERIC_REFERENCE)

    def test_module_bounds_are_explicit(self) -> None:
        self.assertEqual(self.suggest.MAX_CANDIDATES, 3)
        self.assertGreater(self.suggest.MAX_CANDIDATE_CHECKS, 0)
        self.assertGreater(self.suggest.MAX_CANDIDATE_LENGTH, 0)

    def test_excluded_paths_are_never_candidates(self) -> None:
        s = self.make([self.cf("R ", "docs/new.txt", "docs/old.txt")], excluded={(self.root / "docs" / "new.txt").resolve()})
        self.assertEqual(s.extend(GENERIC_REFERENCE, "docs/old.txt"), GENERIC_REFERENCE)

    def test_non_ascii_candidate(self) -> None:
        s = self.make([self.cf("R ", "docs/résumé.txt", "docs/old.txt")])
        self.assertIn("docs/résumé.txt", s.extend(GENERIC_REFERENCE, "docs/old.txt"))

    @unittest.skipUnless(os.name == "posix", "newline in a file name needs a POSIX filesystem")
    def test_control_characters_in_a_valid_candidate_are_kept_raw_here_and_escaped_by_the_renderer(self) -> None:
        s = self.make([self.cf("R ", "docs/line\nbreak.txt", "docs/old.txt")])
        text = s.extend(GENERIC_REFERENCE, "docs/old.txt")
        self.assertIn("docs/line\nbreak.txt", text)
        from exetav.report import safe_text
        self.assertNotIn("\n", safe_text(text))


if __name__ == "__main__":
    unittest.main()
