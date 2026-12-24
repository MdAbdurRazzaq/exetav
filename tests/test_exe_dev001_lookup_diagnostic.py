"""EXE-DEV-001: a missing relative reference names where Exetav looked.

Independent reproduction (published v0.3.0): a handoff in `.handoff/` that links `evidence/session-a.txt` is reported
as `stale` / "referenced path does not exist" with the generic advice "Update or remove the reference in the handoff."
Nothing says that a Markdown link is resolved from the handoff's own directory, so the author cannot tell that
`.handoff/evidence/session-a.txt` was the path that was looked up.

Contract under test (advisory text only):
    * the `suggestion` of a `stale` missing-reference finding gains ONE sentence naming the normalised,
      project-root-relative lookup location and the resolution convention of that reference kind;
    * the generic sentence stays first, so a consumer matching its prefix still works; a rename suggestion and the
      fragment hint still follow, unchanged;
    * the sentence is added only after path containment has succeeded, so a rejected reference, an unreadable path,
      an existing file, a directory and a manifest-evidence finding are exactly as before;
    * status, category, subject, message, evidence, counts, exit code, JSON keys and schema versions do not change;
    * no absolute path, symlink target or home directory is shown, and untrusted text stays escaped.

Tests that need a native platform (symlink creation, a case-insensitive file system) skip themselves elsewhere and
say so; the path-rule tests (device names, alternate data streams, backslashes) are code-level and run everywhere.
"""
from __future__ import annotations

import errno
import json
import os
import pathlib
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `exetav`.
from helpers import can_symlink, exclude_from_status, git, head_of, make_repo, temp_dir, write
from exetav import preflight
from exetav.report import to_json, to_markdown

GENERIC = "Update or remove the reference in the handoff."
REJECTED = "Use a path inside the project root."
FRAGMENT_HINT = (" A '#' fragment is removed from a link target but not from a backticked path; write the file "
                 "path alone, or use a link.")
MANIFEST_GENERIC = "Regenerate the evidence file or correct the manifest path."


def link_note(path: str) -> str:
    return (f" Looked for '{path}' (relative to the project root; a Markdown link is resolved from the "
            f"handoff's own directory).")


def code_note(path: str) -> str:
    return (f" Looked for '{path}' (relative to the project root; a backticked path is not resolved from the "
            f"handoff's directory).")


class _Base(unittest.TestCase):
    handoff_rel = ".handoff/handoff.md"

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.repo = make_repo(self.base, {"evidence/session-a.txt": "a\n", "docs/old.txt": "o\n",
                                          "README.md": "r\n"})
        exclude_from_status(self.repo, ".handoff/", "handoff.md", "docs-h/", "документы/")
        self.head = head_of(self.repo)

    def _check(self, lines: list[str], handoff_rel: str | None = None, manifest: dict | None = None):
        rel = handoff_rel or self.handoff_rel
        body = f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n" + "".join(f"- {x}\n" for x in lines)
        write(self.repo, rel, body)
        manifest_rel = None
        if manifest is not None:
            manifest_rel = ".handoff/manifest.json"
            write(self.repo, manifest_rel, json.dumps(manifest))
        return preflight.run_preflight(self.repo, rel, manifest_rel)

    def _refs(self, report) -> list:
        return [f for f in report.findings if f.category == "reference"]

    def _one(self, report, subject: str, category: str = "reference"):
        found = [f for f in report.findings if f.subject == subject and f.category == category]
        self.assertEqual(len(found), 1, [(f.category, f.subject) for f in report.findings])
        return found[0]


class NestedHandoffLink(_Base):
    """The reproduced case."""

    def test_wrong_link_from_a_nested_handoff_names_the_lookup_location(self) -> None:
        report = self._check(["[session A](evidence/session-a.txt)"])
        f = self._one(report, "evidence/session-a.txt")
        self.assertEqual((f.status, f.category, f.message, f.evidence),
                         ("stale", "reference", "referenced path does not exist", "handoff:4"))
        self.assertEqual(f.suggestion, GENERIC + link_note(".handoff/evidence/session-a.txt"))
        self.assertEqual(report.exit_code(), 1)
        self.assertEqual(report.counts()["stale"], 1)

    def test_corrected_link_verifies_and_has_no_suggestion(self) -> None:
        report = self._check(["[session A](../evidence/session-a.txt)"])
        f = self._one(report, "../evidence/session-a.txt")
        self.assertEqual((f.status, f.message, f.suggestion), ("verified_metadata", "referenced file exists", None))
        self.assertEqual(report.exit_code(), 0)

    def test_backticked_root_path_from_a_nested_handoff_is_project_root_relative(self) -> None:
        ok = self._check(["`evidence/session-a.txt`"])
        self.assertEqual(self._one(ok, "evidence/session-a.txt").status, "verified_metadata")
        self.assertEqual(ok.exit_code(), 0)
        bad = self._check(["`evidence/session-b.txt`"])
        f = self._one(bad, "evidence/session-b.txt")
        self.assertEqual(f.status, "stale")
        self.assertEqual(f.suggestion, GENERIC + code_note("evidence/session-b.txt"))

    def test_link_and_backticked_with_the_same_text_get_different_lookup_locations(self) -> None:
        report = self._check(["[a](evidence/nope.txt)", "`evidence/nope.txt`"])
        by_line = {f.evidence: f for f in self._refs(report)}
        self.assertEqual(by_line["handoff:4"].suggestion, GENERIC + link_note(".handoff/evidence/nope.txt"))
        self.assertEqual(by_line["handoff:5"].suggestion, GENERIC + code_note("evidence/nope.txt"))

    def test_deeper_nesting_and_dot_segments_are_normalised(self) -> None:
        report = self._check(["[a](../../evidence/./nope.txt)", "[b](./sub//nope.txt)"],
                             handoff_rel="docs-h/2026/handoff.md")
        a = self._one(report, "../../evidence/./nope.txt")
        b = self._one(report, "./sub//nope.txt")
        self.assertEqual(a.suggestion, GENERIC + link_note("evidence/nope.txt"))
        self.assertEqual(b.suggestion, GENERIC + link_note("docs-h/2026/sub/nope.txt"))

    def test_root_level_handoff(self) -> None:
        report = self._check(["[a](docs/nope.txt)"], handoff_rel="handoff.md")
        self.assertEqual(self._one(report, "docs/nope.txt").suggestion, GENERIC + link_note("docs/nope.txt"))

    def test_markdown_link_backslashes_are_separators_on_every_platform(self) -> None:
        # A Markdown link is normalised by `_link_relative` (backslash -> "/") before any lookup, on every platform.
        report = self._check(["[a](evidence\\nope.txt)"])
        self.assertEqual(self._one(report, "evidence\\nope.txt").suggestion,
                         GENERIC + link_note(".handoff/evidence/nope.txt"))

    def test_unicode_names_are_shown_as_written(self) -> None:
        report = self._check(["[a](../évidence/résumé.txt)", "`évidence/日本語.txt`"],
                             handoff_rel="документы/handoff.md")
        self.assertEqual(self._one(report, "../évidence/résumé.txt").suggestion,
                         GENERIC + link_note("évidence/résumé.txt"))
        self.assertEqual(self._one(report, "évidence/日本語.txt").suggestion,
                         GENERIC + code_note("évidence/日本語.txt"))

    def test_names_with_percent_encoded_spaces_are_not_decoded(self) -> None:
        # Spaces cannot appear in a link target or a backticked path, so a name with a space is written `%20`; the
        # tool has never decoded it and does not start now. The lookup shows what was actually looked up.
        report = self._check(["[a](my%20file.txt)"])
        self.assertEqual(self._one(report, "my%20file.txt").suggestion, GENERIC + link_note(".handoff/my%20file.txt"))


class FragmentsAndSuggestions(_Base):
    def test_link_fragment_is_stripped_before_the_lookup(self) -> None:
        report = self._check(["[a](evidence/nope.txt#L10)"])
        f = self._one(report, "evidence/nope.txt")
        self.assertEqual(f.suggestion, GENERIC + link_note(".handoff/evidence/nope.txt"))
        self.assertNotIn("#", f.suggestion)

    def test_backticked_fragment_keeps_its_hint_after_the_lookup(self) -> None:
        report = self._check(["`evidence/nope.txt#intro`"])
        f = self._one(report, "evidence/nope.txt#intro")
        self.assertEqual(f.suggestion, GENERIC + code_note("evidence/nope.txt#intro") + FRAGMENT_HINT)

    def test_rename_suggestion_still_follows_and_is_unchanged(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/new.txt")
        report = self._check(["[a](../docs/old.txt)"])
        f = self._one(report, "../docs/old.txt")
        self.assertEqual(f.status, "stale")
        head = GENERIC + link_note("docs/old.txt")
        self.assertTrue(f.suggestion.startswith(head), f.suggestion)
        tail = f.suggestion[len(head):]
        self.assertTrue(tail.startswith(" Possible new location (suggestion only, not verified; path relative to "
                                        "the project root): docs/new.txt. Git reports a staged rename from this "
                                        "path. This reference is still reported as stale."), tail)

    def test_no_rename_means_no_extra_text(self) -> None:
        f = self._one(self._check(["`docs/gone.txt`"]), "docs/gone.txt")
        self.assertEqual(f.suggestion, GENERIC + code_note("docs/gone.txt"))


class UnchangedOutcomes(_Base):
    """Everything that is not a missing relative reference keeps its exact earlier text."""

    def test_traversal_absolute_and_windows_names_are_rejected_without_a_lookup(self) -> None:
        cases = [
            "[a](../../outside.txt)", "[a](..\\..\\outside.txt)", "[a](/etc/passwd)", "[a](\\\\srv\\share\\x)",
            "`../outside.txt`", "`/etc/passwd`", "`\\\\srv\\share\\x.txt`", "`evidence/a.txt:stream`",
            "`evidence/a.txt::$DATA`", "[a](NUL)", "[a](con.txt)", "`evidence/aux/x.txt`", "`evidence/a.`",
            "[a](evidence/COM1.txt)", "`evidence/a.txt:0`",
        ]
        for case in cases:
            with self.subTest(case=case):
                report = self._check([case])
                refs = self._refs(report)
                self.assertEqual(len(refs), 1, [f.subject for f in report.findings])
                f = refs[0]
                self.assertEqual(f.status, "rejected")
                self.assertNotIn("Looked for", f.suggestion)
                self.assertTrue(f.suggestion.startswith(REJECTED), f.suggestion)
                self.assertEqual(report.exit_code(), 1)

    def test_existing_file_and_directory_get_no_lookup_text(self) -> None:
        report = self._check(["`evidence/session-a.txt`", "`evidence/`", "[d](../docs)"])
        for f in self._refs(report):
            self.assertNotIn("Looked for", f.suggestion or "")
        kinds = {f.subject: f.status for f in self._refs(report)}
        self.assertEqual(kinds["evidence/session-a.txt"], "verified_metadata")
        self.assertEqual(kinds["../docs"], "unknown")

    def test_manifest_evidence_text_is_unchanged(self) -> None:
        manifest = {"schema_version": 1, "evidence": [{"path": ".handoff/evidence/session-a.txt"}]}
        report = self._check(["[a](../evidence/session-a.txt)"], manifest=manifest)
        f = self._one(report, ".handoff/evidence/session-a.txt", "evidence")
        self.assertEqual((f.status, f.message, f.suggestion), ("stale", "evidence file is missing", MANIFEST_GENERIC))
        self.assertEqual(report.exit_code(), 1)

    def test_characterisation_of_findings_counts_and_exit_code(self) -> None:
        lines = ["[a](evidence/nope.txt)", "[b](../evidence/session-a.txt)", "`evidence/nope2.txt`",
                 "`../escape.txt`"]
        report = self._check(lines)
        shape = [(f.status, f.category, f.subject, f.message, f.evidence) for f in report.findings
                 if f.category == "reference"]
        self.assertEqual(shape, [
            ("stale", "reference", "evidence/nope.txt", "referenced path does not exist", "handoff:4"),
            ("stale", "reference", "evidence/nope2.txt", "referenced path does not exist", "handoff:6"),
            ("rejected", "reference", "../escape.txt", "parent traversal rejected: '../escape.txt'", "handoff:7"),
            ("verified_metadata", "reference", "../evidence/session-a.txt", "referenced file exists", "handoff:5"),
        ])
        self.assertEqual(report.counts(), {"stale": 2, "rejected": 1, "unknown": 0, "agent_reported": 0,
                                           "verified_metadata": 3})
        self.assertEqual((report.readiness()["outcome"], report.exit_code()), ("contradiction_found", 1))

    def test_a_clean_nested_handoff_is_still_exit_zero(self) -> None:
        report = self._check(["[a](../evidence/session-a.txt)", "`evidence/session-a.txt`"])
        self.assertEqual((report.readiness()["outcome"], report.exit_code()), ("no_contradiction_detected", 0))


class SerialisationAndEscaping(_Base):
    def test_json_shape_schema_and_determinism_are_unchanged(self) -> None:
        report = self._check(["[a](evidence/nope.txt)", "`evidence/nope2.txt`"])
        first, second = to_json(report), to_json(report)
        self.assertEqual(first, second)
        data = json.loads(first)
        self.assertEqual(set(data), {"schema", "schema_version", "project_root", "handoff", "manifest", "readiness",
                                     "repository", "summary", "errors", "truncated", "findings", "exit_code"})
        self.assertEqual((data["schema"], data["schema_version"]), ("siftelo/preflight-report", 3))
        for finding in data["findings"]:
            self.assertEqual(set(finding), {"status", "category", "subject", "message", "evidence", "suggestion"})
        again = preflight.run_preflight(self.repo, self.handoff_rel)
        self.assertEqual(to_json(again), first)

    def test_markdown_shows_the_lookup_on_the_next_line(self) -> None:
        text = to_markdown(self._check(["[a](evidence/nope.txt)"]))
        self.assertIn("  - next: " + GENERIC + link_note(".handoff/evidence/nope.txt"), text)

    def test_control_bidi_and_markup_in_a_name_stay_escaped_in_markdown(self) -> None:
        hostile = "evidence/\x1b[2J\u202e<img/src=x>[x]nope.txt"
        report = self._check([f"`{hostile}`"])
        f = self._one(report, hostile)
        self.assertEqual(f.status, "stale")
        self.assertIn("Looked for 'evidence/\x1b[2J\u202e<img/src=x>[x]nope.txt'", f.suggestion)
        text = to_markdown(report)
        for raw in ("\x1b", "\u202e", "<img", "[x]"):
            self.assertNotIn(raw, text)
        next_line = [ln for ln in text.splitlines() if ln.startswith("  - next:") and "Looked for" in ln]
        self.assertEqual(len(next_line), 1)
        self.assertIn("\\x1b", next_line[0])
        self.assertIn("\\u202e", next_line[0])
        self.assertIn("\\x3cimg", next_line[0])
        self.assertTrue(json.loads(to_json(report)))

    def test_invisible_characters_in_a_name_are_escaped_and_the_note_stays_on_one_line(self) -> None:
        report = self._check(["[a](evidence/a\x01b\u200bc\u2066d.txt)"])
        text = to_markdown(report)
        for raw in ("\x01", "\u200b", "\u2066"):
            self.assertNotIn(raw, text)
        self.assertEqual(sum(1 for ln in text.splitlines() if "Looked for" in ln), 1)

    def test_a_very_long_name_gets_no_lookup_text_and_nothing_else_changes(self) -> None:
        long_name = "d/" * 120 + "x.txt"
        report = self._check([f"`{long_name}`"])
        f = self._one(report, long_name)
        self.assertEqual((f.status, f.suggestion), ("stale", GENERIC))
        self.assertEqual(report.exit_code(), 1)

    def test_no_absolute_or_private_path_is_added_to_any_finding(self) -> None:
        report = self._check(["[a](evidence/nope.txt)", "`evidence/nope2.txt`", "[b](../docs/gone.txt)",
                              "`..\\..\\Users\\someone\\x.txt`"])
        secrets = {str(self.repo), str(self.repo).replace("\\", "/"), self.base.name, str(Path.home()),
                   os.path.realpath(self.repo)}
        blob = json.dumps([f.as_dict() for f in report.findings], ensure_ascii=False) + to_markdown(report).split(
            "## Findings")[1]
        for secret in secrets:
            self.assertNotIn(secret, blob)


class Helper(unittest.TestCase):
    def test_helper_is_pure_text_and_refuses_unsafe_or_oversized_input(self) -> None:
        note = preflight._lookup_note
        self.assertEqual(note("link", ".handoff/evidence/a.txt"), link_note(".handoff/evidence/a.txt"))
        self.assertEqual(note("evidence_path", "./a//b.txt"), code_note("a/b.txt"))
        self.assertEqual(note("link", "a/b.txt"), link_note("a/b.txt"))
        for unsafe in ("", ".", "/abs.txt", "../x", "a/../../x", "x" * 201):
            with self.subTest(unsafe=unsafe[:20]):
                self.assertEqual(note("link", unsafe), "")
                self.assertEqual(note("evidence_path", unsafe), "")
        self.assertEqual(note("other", "a.txt"), "")
        self.assertEqual(note("link", "x" * 200), link_note("x" * 200))  # the bound is inclusive

    def test_helper_does_no_filesystem_access(self) -> None:
        def boom(*args, **kwargs):
            raise AssertionError("filesystem access")
        with mock.patch("os.stat", boom), mock.patch("os.lstat", boom), mock.patch("os.listdir", boom), \
                mock.patch("os.scandir", boom), mock.patch("os.path.realpath", boom), \
                mock.patch.object(pathlib.Path, "exists", boom), mock.patch("builtins.open", boom):
            self.assertIn("Looked for 'a/b.txt'", preflight._lookup_note("link", "a/b.txt"))


class NativeSeparators(_Base):
    """EXE-DEV-001B: the sentence must name the lexical path the NATIVE lookup received.

    A backticked path is passed to `resolve_within` unchanged. On Windows a backslash is a separator, so it is shown as
    "/". On POSIX a backslash is an ordinary file-name character, so it must be shown as written (with a clause that
    says so) and must never be rewritten into a directory separator: `evidence\\session-a.txt` is a different file from
    `evidence/session-a.txt`.
    Runtime tests for the platform they do not run on SKIP with a stated reason; they are not passes."""

    @unittest.skipUnless(os.name == "nt", "Windows-only: a backslash is a directory separator for the native lookup")
    def test_windows_backslash_separators_are_shown_as_forward_slashes(self) -> None:
        report = self._check(["`evidence\\nope2.txt`", "`.\\evidence\\\\nope3.txt`"])
        self.assertEqual(self._one(report, "evidence\\nope2.txt").suggestion,
                         GENERIC + code_note("evidence/nope2.txt"))
        self.assertEqual(self._one(report, ".\\evidence\\\\nope3.txt").suggestion,
                         GENERIC + code_note("evidence/nope3.txt"))

    @unittest.skipUnless(os.name == "nt", "Windows-only: the native lookup treats the backslash as a separator")
    def test_windows_existing_file_named_with_backslashes_is_found_not_stale(self) -> None:
        report = self._check(["`evidence\\session-a.txt`"])
        self.assertEqual(self._one(report, "evidence\\session-a.txt").status, "verified_metadata")

    @unittest.skipUnless(os.name == "posix", "POSIX-only: needs native Linux/macOS validation (literal backslash name)")
    def test_posix_missing_literal_backslash_name_is_not_reported_as_the_existing_forward_slash_file(self) -> None:
        # The independently reproduced defect: `evidence/session-a.txt` EXISTS; `evidence\\session-a.txt` does not.
        self.assertTrue((self.repo / "evidence" / "session-a.txt").is_file())
        self.assertFalse(os.path.lexists(self.repo / "evidence\\session-a.txt"))
        report = self._check(["`evidence\\session-a.txt`"])
        f = self._one(report, "evidence\\session-a.txt")
        self.assertEqual((f.status, f.message), ("stale", "referenced path does not exist"))
        self.assertEqual(f.suggestion, GENERIC + posix_backslash_note("evidence\\session-a.txt"))
        self.assertNotIn("Looked for 'evidence/session-a.txt'", f.suggestion)
        self.assertEqual(report.exit_code(), 1)

    @unittest.skipUnless(os.name == "posix", "POSIX-only: needs native Linux/macOS validation (literal backslash name)")
    def test_posix_existing_literal_backslash_name_verifies(self) -> None:
        write(self.repo, "evidence\\session-a.txt", "literal\n")
        git(self.repo, "add", "--", "evidence\\session-a.txt")
        git(self.repo, "commit", "-m", "Track literal backslash fixture")
        self.head = head_of(self.repo)
        report = self._check(["`evidence\\session-a.txt`"])
        f = self._one(report, "evidence\\session-a.txt")
        self.assertEqual((f.status, f.suggestion), ("verified_metadata", None))
        self.assertEqual(report.exit_code(), 0)

    @unittest.skipUnless(os.name == "posix", "POSIX-only: needs native Linux/macOS validation (literal backslash name)")
    def test_posix_literal_backslash_name_renders_unambiguously_in_json_and_markdown(self) -> None:
        report = self._check(["`evidence\\session-a.txt`", "`dir\\x41.txt`"])
        data = json.loads(to_json(report))
        by_subject = {f["subject"]: f for f in data["findings"] if f["category"] == "reference"}
        self.assertEqual(by_subject["evidence\\session-a.txt"]["suggestion"],
                         GENERIC + posix_backslash_note("evidence\\session-a.txt"))
        self.assertIn("evidence\\\\session-a.txt", to_json(report))  # JSON escapes the backslash itself
        md = to_markdown(report)
        self.assertIn("Looked for 'evidence\\session-a.txt'", md)
        self.assertIn("a backslash in it is a literal file-name character on this platform", md)
        # a backslash that would read as one of the report's own escapes is itself escaped (`\\x5c`), as elsewhere
        self.assertIn("Looked for 'dir\\x5cx41.txt'", md)

    @unittest.skipUnless(os.name == "posix", "POSIX-only: needs native Linux/macOS validation (literal backslash name)")
    def test_posix_markdown_link_with_a_backslash_is_still_a_separator(self) -> None:
        report = self._check(["[a](evidence\\nope.txt)"])
        self.assertEqual(self._one(report, "evidence\\nope.txt").suggestion,
                         GENERIC + link_note(".handoff/evidence/nope.txt"))

    def test_rejected_backslash_references_are_unchanged_on_every_platform(self) -> None:
        refs = ["`..\\..\\outside.txt`", "[a](..\\..\\outside.txt)", "`\\\\srv\\share\\x.txt`", "[a](\\\\srv\\share\\x)",
                "`evidence\\con.txt`", "`evidence\\a.txt:stream`"]
        report = self._check(refs)
        for subject in set(ref_subjects(refs)):
            found = [f for f in self._refs(report) if f.subject == subject]
            self.assertTrue(found, subject)
            for f in found:
                self.assertEqual(f.status, "rejected", subject)
                self.assertEqual(f.suggestion, REJECTED, subject)

    # ---- simulation of the POSIX native path type; NOT native evidence (it never touches a POSIX file system) ----
    def test_simulated_posix_path_semantics_keep_the_backslash_literal(self) -> None:
        with mock.patch.object(preflight, "Path", pathlib.PurePosixPath):
            self.assertEqual(preflight._lookup_note("evidence_path", "evidence\\session-a.txt"),
                             posix_backslash_note("evidence\\session-a.txt"))
            self.assertEqual(preflight._lookup_note("evidence_path", "evidence/session-a.txt"),
                             code_note("evidence/session-a.txt"))
            self.assertEqual(preflight._lookup_note("link", ".handoff/evidence/a.txt"),
                             link_note(".handoff/evidence/a.txt"))
            self.assertEqual(preflight._lookup_note("evidence_path", "./a//b\\c.txt"),
                             posix_backslash_note("a/b\\c.txt"))

    def test_simulated_windows_path_semantics_show_separators_as_forward_slashes(self) -> None:
        with mock.patch.object(preflight, "Path", pathlib.PureWindowsPath):
            self.assertEqual(preflight._lookup_note("evidence_path", "evidence\\session-a.txt"),
                             code_note("evidence/session-a.txt"))
            self.assertEqual(preflight._lookup_note("evidence_path", ".\\a\\\\b.txt"), code_note("a/b.txt"))

    def test_simulated_posix_sentence_stays_escaped_in_markdown_and_unambiguous_in_json(self) -> None:
        from exetav.report import safe_text
        note = posix_backslash_note("dir\\x41.txt")
        self.assertIn("'dir\\x5cx41.txt'", safe_text(note))
        self.assertNotIn("'dir\\x41.txt'", safe_text(note))
        self.assertEqual(json.loads(json.dumps({"s": note}))["s"], note)
        self.assertIn("dir\\\\x41.txt", json.dumps({"s": note}))


def posix_backslash_note(path: str) -> str:
    return (f" Looked for '{path}' (relative to the project root; a backslash in it is a literal file-name character "
            f"on this platform; a backticked path is not resolved from the handoff's directory).")


def ref_subjects(refs: list[str]) -> list[str]:
    """The subject Exetav reports for each reference written above (link target, or backticked text)."""
    return [r[r.index("](") + 2:-1] if r.startswith("[") else r.strip("`") for r in refs]


class AccessFailures(_Base):
    def test_an_unreadable_path_stays_unknown_without_a_lookup(self) -> None:
        original = pathlib.Path.exists

        def wrapper(path, *args, **kwargs):
            if str(path).replace("\\", "/").endswith("evidence/locked.txt"):
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return original(path, *args, **kwargs)

        with mock.patch.object(pathlib.Path, "exists", wrapper):
            report = self._check(["`evidence/locked.txt`", "[a](../evidence/locked.txt)"])
        for f in self._refs(report):
            self.assertEqual(f.status, "unknown", f)
            self.assertEqual(f.message, "path could not be examined: Permission denied")
            self.assertEqual(f.suggestion, "Check the permissions of the path; its state is unknown.")
        self.assertEqual(report.exit_code(), 3)


class NativePlatformCases(_Base):
    def test_symlink_escape_is_rejected_and_the_target_is_never_shown(self) -> None:
        if not can_symlink(self.base):
            self.skipTest("NOT EXECUTED: this platform or account cannot create symlinks")
        outside = self.base / "outside-secret-dir"
        outside.mkdir()
        os.symlink(outside, self.repo / "evil", target_is_directory=True)
        os.symlink(self.base / "does-not-exist-outside", self.repo / "dangling-out.txt")
        # The target is spelled from the CANONICAL repository root: on Windows a dangling target spelled through an alias of
        # the root is rejected (next test), and the temporary directory itself may be reached through an alias.
        os.symlink(Path(os.path.realpath(self.repo)) / "evidence" / "not-there.txt", self.repo / "dangling-in.txt")
        report = self._check(["`evil/nope.txt`", "[a](../evil/nope.txt)", "`dangling-out.txt`", "`dangling-in.txt`"])
        by_subject = {f.subject: f for f in self._refs(report)}
        for subject in ("evil/nope.txt", "../evil/nope.txt", "dangling-out.txt"):
            f = by_subject[subject]
            self.assertEqual(f.status, "rejected", f)
            self.assertEqual(f.suggestion, REJECTED)
        inside = by_subject["dangling-in.txt"]
        self.assertEqual(inside.status, "stale")
        self.assertEqual(inside.suggestion, GENERIC + code_note("dangling-in.txt"))  # lexical path only, never the target
        blob = json.dumps([f.as_dict() for f in report.findings]) + to_markdown(report).split("## Findings")[1]
        for leaked in ("outside-secret-dir", "does-not-exist-outside", "not-there.txt"):
            self.assertNotIn(leaked, blob)

    @unittest.skipUnless(os.name == "nt", "Windows-only: how a dangling target spelled through an alias is resolved")
    def test_windows_dangling_target_spelled_through_an_alias_of_the_root_is_rejected(self) -> None:
        # EXE-DEV-002D. Existing conservative behaviour (the same in v0.3.0), recorded and not changed. Windows cannot fully
        # resolve a path that does not exist, so a dangling target keeps the alias spelling and cannot be shown to be inside
        # the root: it is refused, not reported as stale. The same alias is followed normally when the target exists.
        if not can_symlink(self.base):
            self.skipTest("NOT EXECUTED: this platform or account cannot create symlinks")
        alias = self.base / "alias-of-the-root"
        os.symlink(Path(os.path.realpath(self.repo)), alias, target_is_directory=True)
        os.symlink(alias / "evidence" / "not-there.txt", self.repo / "dangling-alias.txt")
        os.symlink(alias / "evidence" / "session-a.txt", self.repo / "existing-alias.txt")
        report = self._check(["`dangling-alias.txt`", "`existing-alias.txt`"])
        dangling = self._one(report, "dangling-alias.txt")
        self.assertEqual((dangling.status, dangling.suggestion), ("rejected", REJECTED))
        self.assertEqual(self._one(report, "existing-alias.txt").status, "verified_metadata")
        blob = json.dumps([f.as_dict() for f in report.findings]) + to_markdown(report).split("## Findings")[1]
        for leaked in ("alias-of-the-root", "not-there.txt"):
            self.assertNotIn(leaked, blob)

    def test_letter_case(self) -> None:
        probe = self.base / "CaseProbe"
        probe.write_text("x", encoding="utf-8")
        insensitive = (self.base / "caseprobe").exists()
        report = self._check(["`Evidence/Session-A.txt`", "`evidence/Missing.txt`"])
        wrong_case = self._one(report, "Evidence/Session-A.txt")
        missing = self._one(report, "evidence/Missing.txt")
        self.assertEqual(missing.suggestion, GENERIC + code_note("evidence/Missing.txt"))
        if insensitive:  # e.g. Windows, default macOS: exists, but not spelled as on disk
            self.assertEqual(wrong_case.status, "stale")
            self.assertTrue(wrong_case.message.startswith("referenced path exists only with a different letter case"))
            self.assertNotIn("Looked for", wrong_case.suggestion)
        else:  # case-sensitive: it is simply missing, and the lookup shows the case that was looked up
            self.assertEqual(wrong_case.message, "referenced path does not exist")
            self.assertEqual(wrong_case.suggestion, GENERIC + code_note("Evidence/Session-A.txt"))


if __name__ == "__main__":
    unittest.main()
