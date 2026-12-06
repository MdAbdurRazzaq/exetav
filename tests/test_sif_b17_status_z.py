"""SIF-B17 regression tests: NUL-delimited `git status --porcelain=v1 -z` parsing.

Written before the production change and run against the unmodified v0.2.0 code to establish RED.
Synthetic repositories only, created in temporary directories.

Defect (confirmed in SIF-DEV-001, scenario S14): the porcelain parser split on lines, stripped the quotes
Git puts around unusual names, did not decode Git's octal escapes, replaced every backslash with `/`, and
split rename records on the text ` -> `. Names containing non-ASCII characters, a literal ` -> `, a literal
backslash, a tab or a newline were therefore reported wrongly. `status -z` is unquoted and unambiguous.

Facts these tests rely on (verified with Git 2.52 on Windows, and documented by Git):

* In `status --porcelain=v1 -z` a rename or copy record is `XY <destination> NUL <origin> NUL`.
  The destination comes FIRST. This is the opposite order of `git diff --name-status -z`.
* Names that Windows cannot hold (`>`, backslash, tab, newline) can still be tracked in the Git index.
  `git update-index --cacheinfo` creates such an entry on any platform, and `git status` then lists it
  (as added with the file missing from the working tree, so the second status letter is `D`). These
  entries make the real-Git tests reproducible on Windows. Real files with those names are exercised by
  the POSIX-only tests, which are skipped on Windows and retained for Linux validation.

Test groups
    RealGitNames          real Git output for names that were mangled before
    PosixRealFiles        real files with hostile names (POSIX only; skipped on Windows)
    RawOutputParsing      representative raw `-z` bytes injected at `run_bounded`
    MalformedOutput       truncated or malformed output must never read as a clean tree
    ContractGuards        behaviour that must not change (schema, keys, ordering, cap, argv shape)
"""
from __future__ import annotations

import errno
import json
import os
import subprocess
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import GIT_ID, exclude_from_status, git, head_of, hermetic_git_env, make_repo, temp_dir, write
from siftelo import gitinspect, preflight
from siftelo.report import to_json, to_markdown

NO_PROTECT = ("-c", "core.protectNTFS=false", "-c", "core.protectHFS=false")


def stage_index_only(repo: Path, path: str, blob: str, *, mode: str = "100644") -> None:
    """Record `path` in the Git index without creating a file (works for names the filesystem cannot hold)."""
    git(repo, *NO_PROTECT, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")


def stage_index_only_bytes(repo: Path, entries: list[tuple[str, str]], *, mode: str = "100644") -> None:
    """Record `(path, blob)` pairs in the index through `update-index --index-info -z`, i.e. through stdin.

    SIF-DEV-005 R09. On macOS Git precomposes UTF-8 command-line arguments (`core.precomposeunicode`), so a name
    given to `update-index --cacheinfo` as an argument may be changed to its composed form before it is stored.
    Bytes sent on stdin are not arguments and are stored as sent. This is the only way for a test to ask for two
    index entries that differ only in Unicode normalisation.
    """
    payload = b"".join(f"{mode} {blob}\t{path}".encode("utf-8") + b"\x00" for path, blob in entries)
    proc = subprocess.run(["git", *GIT_ID, *NO_PROTECT, "update-index", "--add", "-z", "--index-info"], cwd=str(repo),
                          input=payload, capture_output=True, check=True, env=hermetic_git_env())
    assert proc.returncode == 0


def raw_git(repo: Path, *args: str) -> bytes:
    """The exact bytes Git writes to stdout (no decoding, no stripping)."""
    return subprocess.run(["git", *GIT_ID, *args], cwd=str(repo), capture_output=True, check=True,
                          env=hermetic_git_env()).stdout


def classify_name_entries(entries: list[bytes], expected: list[bytes]) -> str:
    """Decide what the two-spelling test may do with the index entries Git actually holds (SIF-DEV-005A, R09).

    "run"   exactly the two expected spellings are present: the strict assertions apply.
    "skip"  exactly ONE entry, and it is one of the two expected spellings: this Git folded the two spellings into
            one name (what a Git that precomposes Unicode does), so the premise "two names" cannot hold here.
    "fail"  anything else (no entry, an entry that is neither spelling, more than two entries, two entries that are
            not the expected pair). Those are never a reason to skip or to pass.
    """
    if sorted(entries) == sorted(expected):
        return "run"
    if len(entries) == 1 and entries[0] in expected:
        return "skip"
    return "fail"


def staged_rename_to(repo: Path, old: str, new: str) -> None:
    """Stage `old` -> `new` in the index only. The content is unchanged, so Git reports an exact rename."""
    blob = git(repo, "rev-parse", f"HEAD:{old}")
    git(repo, "rm", "-q", "--cached", old)
    if (repo / old).exists():  # an index-only name has no file to remove
        (repo / old).unlink()
    stage_index_only(repo, new, blob)


def raw_status(payload: bytes):
    """Patch `run_bounded` so the Git `status` call returns `payload`; every other call runs for real."""
    real = gitinspect.run_bounded

    def fake(argv, **kwargs):
        if "status" in argv:
            return payload
        return real(argv, **kwargs)

    return mock.patch.object(gitinspect, "run_bounded", side_effect=fake)


def non_utf8_name_refusal(exc: OSError) -> "str | None":
    """The skip reason when `exc` is the expected refusal of a non-UTF-8 file name, else None (the error must propagate).

    macOS (APFS) answers EILSEQ ("Illegal byte sequence", errno 92). The reason is fixed text: the exception message
    names the per-run temporary directory, which made the repository and sdist skip lists differ (SIF-DEV-007).
    """
    if exc.errno == errno.EILSEQ:
        return "filesystem refuses non-UTF-8 names (EILSEQ, illegal byte sequence)"
    return None


class _Base(unittest.TestCase):
    BASE_FILES = {"docs/old.txt": "line1\nline2\nline3\nline4\nline5\n", "docs/keep.txt": "keep\n"}

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = make_repo(self.tmp, dict(self.BASE_FILES), branch="main")
        write(self.repo, "handoff.md", f"Branch: main\nHEAD: {head_of(self.repo)}\n")
        exclude_from_status(self.repo, "handoff.md")

    def inspect(self) -> gitinspect.RepoState:
        state = gitinspect.inspect_repository(self.repo)
        self.assertTrue(state.status_inspected, state.notes)
        return state

    def paths(self, state: gitinspect.RepoState) -> dict[str, str]:
        return {c.path: c.status for c in state.changed_files}


class RealGitNames(_Base):
    def test_non_ascii_staged_rename_keeps_the_exact_name(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/résumé.txt")
        state = self.inspect()
        self.assertEqual([(c.status, c.path) for c in state.changed_files], [("R ", "docs/résumé.txt")])
        self.assertNotIn("\\", state.changed_files[0].path)

    def test_rename_origin_is_retained_internally_with_destination_first_ordering(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/résumé.txt")
        change = self.inspect().changed_files[0]
        self.assertEqual(change.path, "docs/résumé.txt")
        self.assertEqual(change.origin, "docs/old.txt")

    def test_untracked_non_ascii_and_space_names(self) -> None:
        write(self.repo, "docs/résumé log.txt", "x\n")
        write(self.repo, "docs/日本語 ファイル.txt", "x\n")
        write(self.repo, "docs/with  two  spaces.txt", "x\n")
        got = self.paths(self.inspect())
        self.assertEqual(got, {"docs/résumé log.txt": "??", "docs/日本語 ファイル.txt": "??",
                               "docs/with  two  spaces.txt": "??"})

    COMPOSED = "docs/caf\u00e9.txt"      # U+00E9
    DECOMPOSED = "docs/cafe\u0301.txt"   # "e" + U+0301 COMBINING ACUTE ACCENT

    def _stage_both_spellings(self) -> list[bytes]:
        """Stage both spellings through stdin; return the index entries Git actually holds (raw bytes)."""
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        self.assertNotEqual(self.COMPOSED, self.DECOMPOSED)
        stage_index_only_bytes(self.repo, [(self.COMPOSED, blob), (self.DECOMPOSED, blob)])
        entries = raw_git(self.repo, "ls-files", "-z", "--", "docs").split(b"\x00")
        return sorted(e for e in entries if e.startswith(b"docs/caf"))

    def test_siftelo_reports_exactly_the_names_git_reports(self) -> None:
        # SIF-DEV-005 R09. Independent oracle: the NUL-separated records of the raw `git status -z` bytes. It holds on
        # every platform, whether or not Git (or the file system) treats the two spellings as one name.
        entries = self._stage_both_spellings()
        raw = raw_git(self.repo, "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all",
                      "--ignore-submodules=all")
        oracle = sorted(rec[3:].decode("utf-8") for rec in raw.split(b"\x00") if rec and rec[3:].startswith(b"docs/caf"))
        # SIF-DEV-005A: the oracle must not be vacuous. Git must report at least one of the staged names, and exactly
        # as many names as it holds index entries (staged but absent from the working tree: one `AD` record each).
        self.assertTrue(oracle, f"vacuous oracle: git status -z reported no staged name; raw bytes {raw!r}")
        self.assertEqual(len(oracle), len(entries), f"status -z names {oracle!r} do not match index entries {entries!r}")
        ours = sorted(p for p in self.paths(self.inspect()) if p.startswith("docs/caf"))
        self.assertEqual(ours, oracle)

    def test_composed_and_decomposed_unicode_are_different_names_and_not_normalised(self) -> None:
        entries = self._stage_both_spellings()
        expected = [self.COMPOSED.encode("utf-8"), self.DECOMPOSED.encode("utf-8")]
        verdict = classify_name_entries(entries, expected)
        if verdict == "skip":
            # Capability probe, not a platform name: this Git folded the two spellings into ONE index entry, so the
            # premise ("two names in the index") does not hold here. Nothing is claimed for this platform; the test
            # above still proves that the name Git reports is reported unchanged.
            self.skipTest(f"this Git holds exactly one index entry for the two spellings: {entries!r}")
        self.assertEqual(verdict, "run", f"unexpected index entries after staging two spellings: {entries!r}")
        self.assertEqual(sorted(e.decode("utf-8") for e in entries), sorted([self.COMPOSED, self.DECOMPOSED]))
        got = self.paths(self.inspect())
        self.assertIn(self.COMPOSED, got)
        self.assertIn(self.DECOMPOSED, got)
        self.assertEqual(len(got), 2)
        self.assertNotEqual(unicodedata.normalize("NFC", self.DECOMPOSED), self.DECOMPOSED)

    def test_names_staged_through_arguments_are_reported_as_git_stored_them(self) -> None:
        # What a command-line argument becomes is Git's decision (core.precomposeunicode on macOS); whatever Git
        # stored, Siftelo reports it unchanged. This test makes no claim about how many entries result.
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, self.COMPOSED, blob)
        stage_index_only(self.repo, self.DECOMPOSED, blob)
        stored = sorted(e.decode("utf-8") for e in raw_git(self.repo, "ls-files", "-z", "--", "docs").split(b"\x00")
                        if e.startswith(b"docs/caf"))
        self.assertEqual(sorted(self.paths(self.inspect())), stored)

    def test_name_containing_an_arrow_is_not_split_as_a_rename(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, "docs/a -> b.txt", blob)
        got = self.paths(self.inspect())
        self.assertEqual(list(got), ["docs/a -> b.txt"])

    def test_rename_to_a_name_containing_an_arrow_keeps_both_names(self) -> None:
        staged_rename_to(self.repo, "docs/old.txt", "docs/a -> b.txt")
        change = self.inspect().changed_files[0]
        self.assertEqual(change.path, "docs/a -> b.txt")
        self.assertEqual(change.origin, "docs/old.txt")
        self.assertTrue(change.status.startswith("R"), change.status)

    def test_rename_from_a_name_containing_an_arrow(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/old.txt")
        stage_index_only(self.repo, "docs/x -> y.txt", blob)
        git(self.repo, "commit", "-q", "-m", "add arrow name")
        staged_rename_to(self.repo, "docs/x -> y.txt", "docs/z.txt")
        change = [c for c in self.inspect().changed_files if c.path == "docs/z.txt"][0]
        self.assertEqual(change.origin, "docs/x -> y.txt")

    def test_literal_backslash_is_not_turned_into_a_slash(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, "docs/back\\slash.txt", blob)
        got = self.paths(self.inspect())
        self.assertEqual(list(got), ["docs/back\\slash.txt"])

    def test_tab_and_newline_in_names(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, "docs/tab\tname.txt", blob)
        stage_index_only(self.repo, "docs/line\nbreak.txt", blob)
        got = self.paths(self.inspect())
        self.assertEqual(sorted(got), sorted(["docs/tab\tname.txt", "docs/line\nbreak.txt"]))

    def test_unicode_line_and_paragraph_separators_do_not_split_a_name(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        names = ["docs/a b.txt", "docs/a b.txt", "docs/a\x85b.txt", "docs/a\x0bb.txt",
                 "docs/a\x1cb.txt"]
        for name in names:
            stage_index_only(self.repo, name, blob)
        self.assertEqual(sorted(self.paths(self.inspect())), sorted(names))

    def test_quote_characters_in_names_are_kept(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, 'docs/"quoted".txt', blob)
        stage_index_only(self.repo, "docs/'single'.txt", blob)
        self.assertEqual(sorted(self.paths(self.inspect())), sorted(['docs/"quoted".txt', "docs/'single'.txt"]))

    def test_markdown_and_json_show_the_exact_non_ascii_name(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/résumé.txt")
        report = preflight.run_preflight(self.repo, "handoff.md")
        data = json.loads(to_json(report))
        self.assertEqual(data["repository"]["changed_files"], [{"status": "R ", "path": "docs/résumé.txt"}])
        self.assertIn("docs/résumé.txt", to_markdown(report))


@unittest.skipUnless(os.name == "posix", "needs a POSIX filesystem that can hold these names (retained for Linux validation)")
class PosixRealFiles(_Base):
    """Real files, real Git, real hostile names. Skipped on Windows, which cannot create most of them."""

    def test_literal_arrow_file_names(self) -> None:
        write(self.repo, "docs/a -> b.txt", "x\n")
        got = self.paths(self.inspect())
        self.assertEqual(got, {"docs/a -> b.txt": "??"})

    def test_git_mv_to_a_literal_arrow_name(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/a -> b.txt")
        change = self.inspect().changed_files[0]
        self.assertEqual((change.status, change.path, change.origin), ("R ", "docs/a -> b.txt", "docs/old.txt"))

    def test_git_mv_from_a_literal_arrow_name(self) -> None:
        write(self.repo, "docs/p -> q.txt", "alpha\nbeta\ngamma\ndelta\nepsilon\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "arrow")
        git(self.repo, "mv", "docs/p -> q.txt", "docs/r.txt")
        change = self.inspect().changed_files[0]
        self.assertEqual((change.path, change.origin), ("docs/r.txt", "docs/p -> q.txt"))

    def test_literal_backslash_file_name(self) -> None:
        write(self.repo, "docs/back\\slash.txt", "x\n")
        self.assertEqual(self.paths(self.inspect()), {"docs/back\\slash.txt": "??"})

    def test_tab_and_newline_file_names(self) -> None:
        write(self.repo, "docs/tab\tname.txt", "x\n")
        write(self.repo, "docs/line\nbreak.txt", "x\n")
        self.assertEqual(sorted(self.paths(self.inspect())), sorted(["docs/tab\tname.txt", "docs/line\nbreak.txt"]))

    def test_invalid_utf8_file_name_is_not_replaced_by_a_valid_looking_name(self) -> None:
        raw = os.fsencode(str(self.repo / "docs")) + b"/bad-\xff-name.txt"
        try:
            with open(raw, "wb") as fh:
                fh.write(b"x\n")
        except OSError as exc:  # a filesystem that insists on valid UTF-8 (for example macOS); anything else is an error
            reason = non_utf8_name_refusal(exc)
            if reason is None:
                raise
            self.skipTest(reason)
        state = self.inspect()
        self.assertEqual(len(state.changed_files), 1)
        self.assertNotIn("�", state.changed_files[0].path)
        self.assertTrue(state.dirty)


class RawOutputParsing(_Base):
    """Representative raw `-z` output injected at the single Git chokepoint."""

    def inspect_raw(self, payload: bytes) -> gitinspect.RepoState:
        with raw_status(payload):
            return self.inspect()

    def test_rename_record_is_destination_then_origin(self) -> None:
        state = self.inspect_raw(b"R  new.txt\x00old.txt\x00")
        self.assertEqual([(c.status, c.path, c.origin) for c in state.changed_files], [("R ", "new.txt", "old.txt")])

    def test_copy_record_is_destination_then_origin(self) -> None:
        state = self.inspect_raw(b"C  copy.txt\x00source.txt\x00")
        self.assertEqual([(c.status, c.path, c.origin) for c in state.changed_files], [("C ", "copy.txt", "source.txt")])

    def test_worktree_side_rename_record_also_carries_an_origin(self) -> None:
        state = self.inspect_raw(b" R new.txt\x00old.txt\x00")
        self.assertEqual([(c.status, c.path, c.origin) for c in state.changed_files], [(" R", "new.txt", "old.txt")])

    def test_origin_that_looks_like_a_status_entry_is_not_a_second_entry(self) -> None:
        state = self.inspect_raw(b"R  new.txt\x00 M old.txt\x00?? other.txt\x00")
        self.assertEqual([(c.status, c.path, c.origin) for c in state.changed_files],
                         [("R ", "new.txt", " M old.txt"), ("??", "other.txt", None)])

    def test_non_rename_records_have_no_origin(self) -> None:
        state = self.inspect_raw(b" M a.txt\x00A  b.txt\x00D  c.txt\x00?? d.txt\x00UU e.txt\x00")
        self.assertEqual([c.origin for c in state.changed_files], [None] * 5)
        self.assertEqual([c.path for c in state.changed_files], ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt"])

    def test_literal_arrow_and_backslash_in_raw_output(self) -> None:
        state = self.inspect_raw("?? docs/a -> b.txt\x00?? docs/back\\slash.txt\x00R  n -> m.txt\x00o -> p.txt\x00".encode())
        got = {c.path: (c.status, c.origin) for c in state.changed_files}
        self.assertEqual(got, {"docs/a -> b.txt": ("??", None), "docs/back\\slash.txt": ("??", None),
                               "n -> m.txt": ("R ", "o -> p.txt")})

    def test_tab_newline_and_control_characters_in_raw_output(self) -> None:
        state = self.inspect_raw("?? a\tb\x00?? c\nd\x00?? e\x1bf\x00?? g\x7fh\x00".encode())
        self.assertEqual(sorted(c.path for c in state.changed_files), sorted(["a\tb", "c\nd", "e\x1bf", "g\x7fh"]))

    def test_the_index_entry_classifier_never_skips_or_passes_on_unexpected_entries(self) -> None:
        c, d = "docs/café.txt".encode(), "docs/café.txt".encode()
        other = b"docs/other.txt"
        self.assertEqual(classify_name_entries([c, d], [c, d]), "run")
        self.assertEqual(classify_name_entries([d, c], [c, d]), "run")
        self.assertEqual(classify_name_entries([c], [c, d]), "skip")
        self.assertEqual(classify_name_entries([d], [c, d]), "skip")
        for bad in ([], [other], [c, other], [c, c], [c, d, other], [c, d, c]):
            with self.subTest(entries=bad):
                self.assertEqual(classify_name_entries(bad, [c, d]), "fail")

    def test_composed_and_decomposed_names_in_raw_output_stay_two_exact_names(self) -> None:
        # SIF-DEV-005 R09, deterministic on every platform: the parser itself never normalises.
        composed, decomposed = "docs/caf\u00e9.txt", "docs/cafe\u0301.txt"
        payload = f"AD {composed}\x00AD {decomposed}\x00".encode("utf-8")
        self.assertNotEqual(payload.split(b"\x00")[0][3:], payload.split(b"\x00")[1][3:])
        state = self.inspect_raw(payload)
        self.assertEqual([c.path for c in state.changed_files], sorted([composed, decomposed]))
        self.assertEqual({c.path for c in state.changed_files}, {composed, decomposed})
        self.assertEqual(len({c.path.encode("utf-8") for c in state.changed_files}), 2)

    def test_non_ascii_in_raw_output_is_decoded_as_utf8(self) -> None:
        state = self.inspect_raw("?? résumé.txt\x00?? 日本.txt\x00".encode("utf-8"))
        self.assertEqual(sorted(c.path for c in state.changed_files), sorted(["résumé.txt", "日本.txt"]))

    def test_invalid_utf8_is_preserved_losslessly_and_never_replaced(self) -> None:
        state = self.inspect_raw(b"?? bad-\xff-name.txt\x00?? ok.txt\x00")
        self.assertIs(state.dirty, True)
        paths = [c.path for c in state.changed_files]
        self.assertEqual(len(paths), 2)
        for p in paths:
            self.assertNotIn("�", p)
        bad = [p for p in paths if p != "ok.txt"][0]
        # Lossless: the original bytes can be recovered, so no valid-looking name was invented.
        self.assertEqual(bad.encode("utf-8", "surrogateescape"), b"bad-\xff-name.txt")
        self.assertTrue(any("not valid UTF-8" in n for n in state.notes), state.notes)

    def test_invalid_utf8_renders_in_both_formats_without_raising(self) -> None:
        with raw_status(b"?? bad-\xff-name.txt\x00"):
            report = preflight.run_preflight(self.repo, "handoff.md")
        data = json.loads(to_json(report))
        self.assertIs(data["repository"]["dirty"], True)
        text = to_markdown(report)
        self.assertNotIn("�", text)
        text.encode("utf-8")  # must be encodable: no lone surrogate may reach stdout
        to_json(report).encode("ascii")

    def test_empty_output_is_a_clean_tree(self) -> None:
        state = self.inspect_raw(b"")
        self.assertIs(state.status_inspected, True)
        self.assertIs(state.dirty, False)
        self.assertEqual(state.changed_files, [])

    def test_ordering_is_deterministic_by_path_then_status(self) -> None:
        state = self.inspect_raw(b"?? b.txt\x00 M a.txt\x00A  a.txt\x00?? B.txt\x00")
        self.assertEqual([(c.path, c.status) for c in state.changed_files],
                         [("B.txt", "??"), ("a.txt", " M"), ("a.txt", "A "), ("b.txt", "??")])

    def test_output_limit_cap_and_truncation_flag_are_unchanged(self) -> None:
        payload = b"".join(f"?? f{n:04d}.txt".encode() + b"\x00" for n in range(250))
        state = self.inspect_raw(payload)
        self.assertEqual(len(state.changed_files), gitinspect.MAX_CHANGED_FILES_REPORTED)
        self.assertIs(state.changed_files_truncated, True)
        self.assertEqual(state.changed_files[0].path, "f0000.txt")
        self.assertIs(state.dirty, True)


class MalformedOutput(_Base):
    """Truncated or malformed output must be reported as unavailable, never as a clean or partial tree."""

    CASES = {
        "no final NUL": b"?? a.txt\x00?? b.tx",
        "single entry without NUL": b"?? a.txt",
        "rename without origin field": b"R  new.txt\x00",
        "rename with empty origin": b"R  new.txt\x00\x00",
        "rename truncated mid origin": b"R  new.txt\x00ol",
        "entry too short": b"??\x00",
        "empty entry": b"?? a.txt\x00\x00",
        "missing space after status": b"??a.txt\x00",
        "unknown status letter": b"ZZ a.txt\x00",
        "only a NUL": b"\x00",
        "empty path": b"?? \x00",
    }

    def test_malformed_output_is_never_clean_and_never_partial(self) -> None:
        for label, payload in self.CASES.items():
            with self.subTest(label=label):
                with raw_status(payload):
                    state = gitinspect.inspect_repository(self.repo)
                self.assertIs(state.status_inspected, False)
                self.assertIsNone(state.dirty_value())
                self.assertEqual(state.changed_files, [])
                self.assertTrue(any("working-tree status unavailable" in n for n in state.notes), state.notes)

    def test_malformed_output_gives_review_required_not_a_clean_report(self) -> None:
        with raw_status(b"R  new.txt\x00"):
            report = preflight.run_preflight(self.repo, "handoff.md")
        self.assertIs(report.repository["dirty"], None)
        self.assertIs(report.repository["status_inspected"], False)
        self.assertEqual(report.exit_code(), 3)
        self.assertTrue(any(f.subject == "working-tree" and f.status == "unknown" for f in report.findings))


class ContractGuards(_Base):
    def test_status_runs_with_nul_delimited_porcelain_v1_and_the_existing_options(self) -> None:
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv, **kwargs):
            argvs.append(list(argv))
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            gitinspect.inspect_repository(self.repo)
        status = [a for a in argvs if "status" in a]
        self.assertEqual(len(status), 1)
        argv = status[0]
        self.assertIn("--porcelain=v1", argv)
        self.assertIn("-z", argv)
        self.assertIn("--untracked-files=all", argv)
        self.assertIn("--ignore-submodules=all", argv)
        self.assertIn("--no-optional-locks", argv)
        self.assertNotIn("--porcelain", argv)

    def test_json_schema_and_keys_are_unchanged(self) -> None:
        git(self.repo, "mv", "docs/old.txt", "docs/résumé.txt")
        data = json.loads(to_json(preflight.run_preflight(self.repo, "handoff.md")))
        self.assertEqual(data["schema_version"], 3)
        self.assertEqual(set(data["repository"]), {
            "is_repo", "root", "head", "branch", "git_dir", "common_dir", "blocked_reason", "status_inspected",
            "status_skip_reason", "dirty", "changed_files", "changed_files_truncated", "notes"})
        for entry in data["repository"]["changed_files"]:
            self.assertEqual(set(entry), {"status", "path"})
        self.assertNotIn("origin", json.dumps(data))

    def test_hostile_name_is_escaped_in_markdown(self) -> None:
        blob = git(self.repo, "rev-parse", "HEAD:docs/keep.txt")
        stage_index_only(self.repo, "docs/evil\x1b[31m\nname`.txt", blob)
        text = to_markdown(preflight.run_preflight(self.repo, "handoff.md"))
        self.assertNotIn("\x1b", text)
        for line in text.splitlines():
            self.assertFalse(line.startswith("name"), "a newline in a name must not start a new report line")
        self.assertIn("\\x1b", text)
        self.assertIn("\\n", text)

    def test_clean_repository_is_still_clean(self) -> None:
        state = self.inspect()
        self.assertIs(state.dirty, False)
        self.assertEqual(state.changed_files, [])

    def test_ordinary_modification_and_untracked_entries_are_unchanged(self) -> None:
        write(self.repo, "docs/keep.txt", "changed\n")
        write(self.repo, "docs/new file.txt", "n\n")
        self.assertEqual(self.paths(self.inspect()), {"docs/keep.txt": " M", "docs/new file.txt": "??"})


if __name__ == "__main__":
    unittest.main()
