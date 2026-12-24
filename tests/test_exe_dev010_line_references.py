"""EXE-DEV-010: line and column references (L-35, L-36) and two Markdown link forms.

A position suffix (`:42`, `:10-20`, `:3:7`, `#L5`, `#L5C2-L9C1`) is removed from a handoff reference before any
file-system call. Only the remaining path is checked, with the unchanged path rules, and the finding says that the
suffix was not checked. Manifest evidence is not affected.
"""

from __future__ import annotations

import builtins
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import can_symlink, exclude_from_status, head_of, make_repo, temp_dir, write
from exetav import handoff, preflight
from exetav.report import to_json, to_markdown

NOT_CHECKED = "was not checked"
WINDOWS = os.name == "nt"


class _Base(unittest.TestCase):
    FILES = {"src/a.py": "one\ntwo\nthree\n", "a.py": "x\n", "Makefile": "all:\n", "Dockerfile": "FROM x\n",
             "LICENSE": "l\n", "runme": "r\n", "tel": "t\n", "docs/my file.md": "m\n", "README.md": "r\n"}

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(os.path.realpath(self._tmp.name))
        self.repo = make_repo(self.base, self.FILES)
        exclude_from_status(self.repo, "handoff.md", "manifest.json")
        self.head = head_of(self.repo)

    def run_lines(self, *lines: str, manifest: str | None = None):
        body = f"Branch: main\nHEAD: {self.head[:7]}\n## Evidence\n" + "".join(f"- {x}\n" for x in lines)
        write(self.repo, "handoff.md", body)
        if manifest is None:
            return preflight.run_preflight(self.repo, "handoff.md")
        write(self.repo, "manifest.json", manifest)
        return preflight.run_preflight(self.repo, "handoff.md", "manifest.json")

    def refs(self, *lines: str):
        report = self.run_lines(*lines)
        return [f for f in report.findings if f.category == "reference"], report.exit_code()

    def both(self, target: str):
        """The same target written as a backticked path and as a link."""
        return (("backticked", f"`{target}`"), ("link", f"[r]({target})"))

    def assert_one(self, line: str, status: str, subject: str, code: int, *contains: str):
        found, exit_code = self.refs(line)
        self.assertEqual([(f.status, f.subject) for f in found], [(status, subject)], line)
        for text in contains:
            self.assertIn(text, found[0].message, line)
        self.assertEqual(exit_code, code, line)
        return found[0]


class LineReferences(_Base):
    SUFFIXES = (":42", ":10-20", ":3:7", ":999999", "#L2", "#L2-L3", "#L2-3", "#L2C1", "#L2C1-L3C4")

    def test_an_existing_file_verifies_the_path_only_and_discloses_the_suffix(self) -> None:
        for suffix in self.SUFFIXES:
            for form, line in self.both("src/a.py" + suffix):
                with self.subTest(suffix=suffix, form=form):
                    self.assert_one(line, "verified_metadata", "src/a.py", 0, "referenced file exists",
                                    f"'{suffix}'", NOT_CHECKED)

    def test_a_missing_file_is_stale_with_the_path_as_subject(self) -> None:
        for suffix in (":42", "#L2"):
            for form, line in self.both("src/missing.py" + suffix):
                with self.subTest(suffix=suffix, form=form):
                    f = self.assert_one(line, "stale", "src/missing.py", 1, "does not exist", NOT_CHECKED)
                    self.assertIn("Looked for 'src/missing.py'", f.suggestion)

    def test_wrong_letter_case_is_still_stale(self) -> None:
        for form, line in self.both("src/A.py:2"):
            with self.subTest(form=form):
                self.assert_one(line, "stale", "src/A.py", 1, NOT_CHECKED)

    def test_a_directory_is_not_inspected(self) -> None:
        self.assert_one("`./src:3`", "unknown", "./src", 3, "directory", NOT_CHECKED)

    def test_the_line_is_not_looked_for(self) -> None:
        real_open = builtins.open

        def guard(file, *args, **kwargs):
            self.assertFalse(str(file).endswith("a.py"), "a referenced file was opened")
            return real_open(file, *args, **kwargs)

        with mock.patch("builtins.open", guard), mock.patch("io.open", guard):
            self.assert_one("`src/a.py:42`", "verified_metadata", "src/a.py", 0)

    def test_two_positions_in_one_file_are_each_disclosed(self) -> None:
        found, _ = self.refs("`src/a.py`", "`src/a.py:2`", "[r](src/a.py#L3)")
        self.assertEqual([f.subject for f in found], ["src/a.py"] * 3)
        self.assertEqual(sorted("':2'" in f.message or "'#L3'" in f.message for f in found), [False, True, True])

    def test_a_literal_name_ending_like_a_fragment_is_checked_as_written(self) -> None:
        write(self.repo, "src/n#L2", "x\n")
        exclude_from_status(self.repo, "src/n#L2")
        self.assert_one("`src/n#L2`", "verified_metadata", "src/n#L2", 0)

    def test_both_outputs_and_the_schema(self) -> None:
        report = self.run_lines("`src/a.py:42`")
        data = json.loads(to_json(report))
        self.assertEqual(data["schema_version"], 3)
        entry = [f for f in data["findings"] if f["category"] == "reference"][0]
        self.assertEqual(set(entry), {"status", "category", "subject", "message", "evidence", "suggestion"})
        self.assertIn("src/a.py: referenced file exists; the suffix", to_markdown(report).replace("\\", ""))


class MalformedSuffixes(_Base):
    def test_they_stay_rejected(self) -> None:
        for suffix in (":0", ":20-10", ":", ":42-", ":\uff14\uff12", ":12345678", ":1:2:3", ":2:$DATA", ":2x"):
            for form, line in self.both("src/a.py" + suffix):
                with self.subTest(suffix=suffix, form=form):
                    found, code = self.refs(line)
                    self.assertEqual([f.status for f in found], ["rejected"])
                    self.assertEqual(code, 1)

    def test_malformed_fragments_behave_as_before(self) -> None:
        for suffix in ("#L0", "#L5-L2", "#L2C0", "#Lx", "#L2-"):
            with self.subTest(suffix=suffix):
                self.assert_one(f"`src/a.py{suffix}`", "stale", "src/a.py" + suffix, 1)
                self.assert_one(f"[r](src/a.py{suffix})", "verified_metadata", "src/a.py", 0)

    def test_a_nested_suffix_is_not_verified_as_a_backticked_path(self) -> None:
        self.assert_one("`src/a.py:2#L3`", "rejected", "src/a.py:2#L3", 1)


class SlashLess(_Base):
    def test_dotted_and_conventional_and_other_existing_names(self) -> None:
        for name in ("a.py", "Makefile", "Dockerfile", "LICENSE", "runme"):
            for form, line in self.both(name + ":3"):
                with self.subTest(name=name, form=form):
                    self.assert_one(line, "verified_metadata", name, 0, "':3'", NOT_CHECKED, "host and port")

    def test_missing_dotted_or_conventional_names_are_unknown(self) -> None:
        for target in ("missing.py:2", "example.com:80", "10.0.0.1:80", "Rakefile:3", "CHANGELOG:2"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form):
                    self.assert_one(line, "unknown", target, 3, "nothing was verified")

    def test_wrong_case_is_never_verified(self) -> None:
        self.assert_one("`makefile:3`", "unknown", "makefile:3", 3)

    def test_uri_schemes_and_hosts_are_not_references(self) -> None:
        for target in ("tel:5551234", "sms:12", "geo:1", "urn:isbn:1", "localhost:8080", "redis:6379", "python:3",
                       "https://example.com:8080/a.py", "mailto:a@example.com", "file:///C:/x",
                       "vscode://file/a.py:3", "vscode://file/a.py#L3", "#L3"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form):
                    self.assertEqual(self.refs(line), ([], 0))

    def test_a_number_pair_keeps_its_old_behaviour(self) -> None:
        self.assertEqual(self.refs("`12:30`"), ([], 0))
        self.assert_one("[r](12:30)", "rejected", "12:30", 1)


class DriveLetters(_Base):
    def test_unknown_without_touching_the_file_system(self) -> None:
        for target in ("C:/x", "C:\\x.py:3", "c:5", "C:x.txt", "D:\\Windows\\win.ini", "C:/x#L2"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form), \
                        mock.patch.object(preflight, "resolve_within", only_the_handoff(preflight.resolve_within)):
                    found, code = self.refs(line)
                    self.assertEqual([f.status for f in found], ["unknown"])
                    self.assertIn("drive-letter", found[0].message)
                    self.assertIn("not checked", found[0].message)
                    self.assertEqual(code, 3)


class Containment(_Base):
    def test_unsafe_paths_with_a_suffix_are_rejected(self) -> None:
        for target in ("../a.py:1", "src/../../a.py#L1", "/etc/passwd:3", "\\\\server\\share\\f.py:1",
                       "src/NUL:1", "src/CON.txt:3", "src/a.py.:3", "CON.txt:3", "src/a.py:stream:3", "con.example.com:80"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form):
                    found, code = self.refs(line)
                    self.assertEqual([f.status for f in found], ["rejected"])
                    self.assertEqual(code, 1)

    def test_a_link_out_of_the_root_is_rejected_and_names_nothing_outside(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "secret-name.py").write_text("x", encoding="utf-8")
        if WINDOWS:
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.repo / "out"))
        elif can_symlink(self.base):
            os.symlink(outside, self.repo / "out", target_is_directory=True)
        else:
            self.skipTest("symbolic links cannot be created here")
        exclude_from_status(self.repo, "out")
        for target in ("out/secret-name.py:1", "out/secret-name.py#L1", "out/absent.py:1"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form):
                    report = self.run_lines(line)
                    found = [f for f in report.findings if f.category == "reference"]
                    self.assertEqual([f.status for f in found], ["rejected"])
                    self.assertNotIn(str(outside), to_json(report))

    def _paths_touched(self, line: str) -> list[str]:
        touched: list[str] = []

        def record(real):
            def wrapper(path, *args, **kwargs):
                if isinstance(path, (str, os.PathLike)):
                    touched.append(os.fspath(path))
                return real(path, *args, **kwargs)
            return wrapper

        with mock.patch("os.stat", record(os.stat)), mock.patch("os.lstat", record(os.lstat)), \
                mock.patch("os.scandir", record(os.scandir)), mock.patch("builtins.open", record(builtins.open)), \
                mock.patch.object(preflight, "resolve_within", record_second(preflight.resolve_within, touched)):
            self.refs(line)
        return [p for p in touched if ":" in os.path.splitdrive(str(p))[1]]

    def test_no_colon_path_reaches_the_file_system(self) -> None:
        for target in ("src/a.py:2", "a.py:2", "src/a.py:3:7", "example.com:80", "C:/x"):
            for form, line in self.both(target):
                with self.subTest(target=target, form=form):
                    self.assertEqual(self._paths_touched(line), [])

    @unittest.skipUnless(WINDOWS, "NTFS alternate data streams")
    def test_a_numeric_alternate_data_stream_is_never_opened(self) -> None:
        (self.repo / "src" / "a.py:2").write_text("hidden stream", encoding="utf-8")
        self.assertEqual(self._paths_touched("`src/a.py:2`"), [])
        f = self.assert_one("`src/a.py:2`", "verified_metadata", "src/a.py", 0, NOT_CHECKED)
        self.assertNotIn("hidden", f.message)

    @unittest.skipIf(WINDOWS, "a colon cannot be part of a Windows file name")
    def test_a_literal_posix_colon_name_is_never_reported_as_checked(self) -> None:
        write(self.repo, "src/only.py:2", "x\n")
        write(self.repo, "only.py:2", "x\n")
        exclude_from_status(self.repo, "only.py:2", "src/only.py:2")
        self.assert_one("`src/only.py:2`", "stale", "src/only.py", 1, NOT_CHECKED)
        self.assert_one("`only.py:2`", "unknown", "only.py:2", 3, "nothing was verified")


def only_the_handoff(real):
    def wrapper(root, relative):
        if relative != "handoff.md":
            raise AssertionError(f"looked up: {relative}")
        return real(root, relative)
    return wrapper


def record_second(real, touched):
    def wrapper(root, relative):
        touched.append(relative)
        return real(root, relative)
    return wrapper


class MarkdownLinks(_Base):
    def test_angle_brackets_and_titles(self) -> None:
        for line in ("[r](<src/a.py>)", '[r](src/a.py "title")', "[r](src/a.py 'title')", "[r](src/a.py (title))",
                     '[r](<src/a.py> "a title")', '[r](src/a.py "see other.py")'):
            with self.subTest(line=line):
                self.assert_one(line, "verified_metadata", "src/a.py", 0)

    def test_angle_brackets_allow_spaces_and_positions(self) -> None:
        self.assert_one("[r](<docs/my file.md>)", "verified_metadata", "docs/my file.md", 0)
        self.assert_one('[r](<src/a.py:2> "t")', "verified_metadata", "src/a.py", 0, "':2'", NOT_CHECKED)
        self.assert_one("[r](<src/missing.py#L2>)", "stale", "src/missing.py", 1)

    def test_angle_brackets_keep_every_path_rule(self) -> None:
        for target in ("../x.md", "/etc/passwd", "src/a.py:stream", "src/a.py "):
            with self.subTest(target=target):
                found, _ = self.refs(f"[r](<{target}>)")
                self.assertEqual([f.status for f in found], ["rejected"])
        for target in ("https://example.com/a b", "#section", "mailto:a@example.com"):
            with self.subTest(target=target):
                self.assertEqual(self.refs(f"[r](<{target}>)"), ([], 0))

    def test_forms_that_are_not_links_stay_unread(self) -> None:
        for line in ('[r](src/missing.py "unclosed)', "[r](src/missing.py trailing words)", "[r](<src/missing.py)x"):
            with self.subTest(line=line):
                found, _ = self.refs(line)
                self.assertNotIn("src/missing.py", [f.subject for f in found])

    def test_a_backslash_is_a_separator_not_a_markdown_escape(self) -> None:
        if WINDOWS:
            self.assert_one("[r](src\\a.py:2)", "verified_metadata", "src\\a.py", 0, NOT_CHECKED)
        else:
            self.assert_one("`src\\a.py`", "stale", "src\\a.py", 1)

    def test_a_hostile_destination_is_escaped_in_markdown_output(self) -> None:
        text = to_markdown(self.run_lines("[r](<src/![i]`z`.py>)"))
        self.assertNotIn("![i]", text)
        self.assertNotIn("`z`", text)

    def test_the_new_forms_parse_quickly(self) -> None:
        # Unfinished titles, angle brackets and suffix-like runs. A separate, older quadratic case (many `[` or
        # `[a](` on one line) is not part of this change and is not tested here.
        start = time.perf_counter()
        for text in ('[a](x "' * 20000, "[a](x (" * 20000, "[a](x '" * 20000, "[a](x" + " " * 200000,
                     "[a](<" + "x" * 200000, "`" + "a:1" * 60000 + "`"):
            handoff.parse_handoff("## Evidence\n" + text + "\n", "h.md")
        self.assertLess(time.perf_counter() - start, 20)


class UnchangedBoundaries(_Base):
    def test_manifest_evidence_keeps_the_colon_rule(self) -> None:
        report = self.run_lines(manifest=json.dumps({"schema_version": 1, "evidence": [{"path": "src/a.py:2"}]}))
        found = [f for f in report.findings if f.category == "evidence"]
        self.assertEqual([(f.status, f.subject) for f in found], [("rejected", "src/a.py:2")])

    def test_the_reference_limit_still_applies(self) -> None:
        doc = handoff.parse_handoff(
            "## Evidence\n" + "".join(f"- `src/a.py:{n}`\n" for n in range(1, handoff.MAX_REFERENCES + 50)), "h.md")
        self.assertEqual(len(doc.references), handoff.MAX_REFERENCES)


if __name__ == "__main__":
    unittest.main()
