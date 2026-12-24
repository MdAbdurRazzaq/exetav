"""Tests of the strengthened differential harness (SIF-DEV-002A R03).

Two layers.

1. Library tests (`CompareCase`, `Primitives`): real outputs of the new Siftelo source are captured once for a few
   synthetic repositories, the OLD behaviour of each documented change is emulated hermetically (suggestions
   switched off, exact-case check switched off, v0.2.0 name rendering), and then deliberately wrong outputs are
   built from them. Every disallowed difference must make `compare_case` report a violation, and every allowed
   one must pass. No v0.2.0 source is needed.

2. End-to-end mutation tests (`MutatedSources`): a copy of the new source tree is changed in a way a real defect
   could change it, and the whole `differential.py` runner is executed against the real v0.2.0 baseline. The
   runner must exit 1 and say UNEXPECTED; the untouched copy must exit 0. Skipped when the baseline export
   is not available (set SIFTELO_BASE_SRC).

usage: python -m unittest test_differential -v   (from the tools directory; SIFTELO_NEW_SRC / SIFTELO_BASE_SRC)
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import case_overlay  # noqa: E402
import differential_lib as dl  # noqa: E402
from differential_lib import ABSENT, Run, compare_case  # noqa: E402

# SIF-DEV-003: no machine-specific defaults. The new source defaults to this repository's src directory
# (beta/proposed-ci/differential/ -> repository root). The v0.2.0 baseline must be named with SIFTELO_BASE_SRC
# (an LF export of the v0.2.0 tag's src directory); without it the end-to-end tests are skipped.
NEW_SRC = Path(os.environ.get("SIFTELO_NEW_SRC", str(TOOLS.parents[2] / "src")))
BASE_SRC = Path(os.environ.get("SIFTELO_BASE_SRC", str(TOOLS / "no-baseline-given")))

ENV = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
           GIT_AUTHOR_DATE="2026-01-15T10:00:00+0000", GIT_COMMITTER_DATE="2026-01-15T10:00:00+0000")
ID = ["-c", "user.name=Diff Test", "-c", "user.email=diff@example.invalid", "-c", "core.autocrlf=false",
      "-c", "commit.gpgsign=false", "-c", "core.quotepath=true"]

PRELUDES = {
    "none": "",
    # v0.2.0 had no suggestions
    "no-suggestions": "from siftelo import preflight\npreflight._rename_suggester = lambda *a, **k: None\n",
    # v0.2.0 gave a missing reference the bare generic advice (EXE-DEV-001 lookup sentence switched off)
    "no-lookup": "from siftelo import preflight\npreflight._lookup_note = lambda kind, relative: ''\n",
    # v0.2.0 accepted any resolvable spelling
    "no-case-check": ("from siftelo import casecheck\n"
                      "casecheck.CaseVerifier.verify = lambda self, parts, trusted_prefix=0: "
                      "casecheck.CaseResult(casecheck.EXACT)\n"),
    # v0.2.0 showed Git's quoted names with backslashes rewritten
    "legacy-names": ("import sys\nsys.path.insert(0, %r)\nimport differential_lib\nfrom siftelo import gitinspect\n"
                     "_orig = gitinspect._parse_status_z\n"
                     "def _legacy(data):\n"
                     "    out = [gitinspect.ChangedFile(status=f.status, path=differential_lib.legacy_path(f.path))"
                     " for f in _orig(data)]\n"
                     "    out.sort(key=lambda f: (f.path, f.status))\n"
                     "    return out\n"
                     "gitinspect._parse_status_z = _legacy\n") % str(TOOLS),
}


# SIF-DEV-005 R08: simulated case-insensitive resolution (see case_overlay.py), for case-sensitive file systems.
OVERLAY_PRELUDE = ("import sys\n" f"sys.path.insert(0, {str(TOOLS)!r})\n" "import case_overlay\n" "case_overlay.install()\n")


def git(repo, *args):
    p = subprocess.run(["git", *ID, *args], cwd=repo, capture_output=True, text=True, env=ENV, encoding="utf-8")
    if p.returncode:
        raise RuntimeError(p.stderr)
    return p.stdout.strip()


def put(repo, rel, text="x\n"):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def make_repo(root: Path, files: dict) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    for rel, text in files.items():
        put(repo, rel, text)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    return repo


FILES = {"README.md": "r\n", "docs/plan.md": "plan line 1\nplan line 2\nplan line 3\n", "docs/Notes.md": "n\n",
         "docs/Sub/Deep.txt": "d\n", "reports/run.txt": "ok\n"}


def package_of(src: Path) -> str:
    return "exetav" if (Path(src) / "exetav").is_dir() else "siftelo"


def run_source(src: Path, prelude: str, repo: Path, handoff: str, fmt: str, manifest: str | None = None) -> Run:
    pkg = package_of(src)
    prelude = prelude.replace("from siftelo", f"from {pkg}")
    code = (f"import sys\nsys.path.insert(0, {str(src)!r})\n{prelude}\n"
            f"from {pkg}.cli import main\nsys.exit(main(sys.argv[1:]))\n")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    argv = ["--project-root", str(repo), "--handoff", handoff, "--format", fmt] + (["--manifest", manifest] if manifest else [])
    p = subprocess.run([sys.executable, "-c", code, *argv], capture_output=True, text=True, env=env, encoding="utf-8")
    return Run(p.returncode, p.stdout, p.stderr)


def capture(src, prelude, repo, handoff="handoff.md", manifest=None) -> dict:
    return {fmt: run_source(src, prelude, repo, handoff, fmt, manifest) for fmt in ("json", "markdown")}


def pair(base_runs: dict, new_runs: dict) -> dict:
    return {("base", f): base_runs[f] for f in ("json", "markdown")} | {("new", f): new_runs[f] for f in ("json", "markdown")}


def doc_of(run: Run) -> dict:
    return json.loads(run.stdout)


def dump(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def with_json(runs: dict, version: str, edit) -> dict:
    """A copy of `runs` whose JSON for `version` has been edited (and re-serialised the way Siftelo does)."""
    out = dict(runs)
    doc = doc_of(runs[(version, "json")])
    edit(doc)
    out[(version, "json")] = Run(runs[(version, "json")].code, dump(doc), runs[(version, "json")].stderr)
    return out


def with_run(runs: dict, key: tuple, **changes) -> dict:
    out = dict(runs)
    old = runs[key]
    out[key] = Run(changes.get("code", old.code), changes.get("stdout", old.stdout), changes.get("stderr", old.stderr))
    return out


def find(doc: dict, subject: str, nth: int = 0) -> dict:
    return [f for f in doc["findings"] if f["subject"] == subject][nth]


class _Fixtures(unittest.TestCase):
    """Synthetic repositories and captured outputs, built once for the whole module."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="diff-test-")
        root = Path(cls.tmp.name)
        cls.next_steps = cls._next_steps()

        # B02: a stale reference AND stale manifest evidence for a staged rename's origin (same subject, two
        # categories), another stale reference, a verified one, and repeated blocker lines (same category and
        # subject, different evidence lines)
        r = make_repo(root / "b02", dict(FILES))
        git(r, "mv", "docs/plan.md", "docs/plan-v2.md")
        head = git(r, "rev-parse", "HEAD")
        put(r, "handoff.md", f"Branch: main\nHEAD: {head}\n\n## Evidence\n\n- `docs/plan.md`\n"
                             "- `docs/gone.md`\n- `reports/run.txt`\n\n- Blocked: waiting for review\n- Blocked: waiting for review\n")
        put(r, "manifest.json", json.dumps({"schema_version": 1, "evidence": [{"path": "docs/plan.md"}]}))
        (r / ".git" / "info" / "exclude").write_text("handoff.md\nmanifest.json\n", encoding="utf-8")
        cls.b02 = pair(capture(NEW_SRC, PRELUDES["no-suggestions"], r, manifest="manifest.json"),
                       capture(NEW_SRC, PRELUDES["none"], r, manifest="manifest.json"))

        # B18: wrong-case file, wrong-case directory-only reference, exact references
        r = make_repo(root / "b18", dict(FILES))
        head = git(r, "rev-parse", "HEAD")
        put(r, "handoff.md", f"Branch: main\nHEAD: {head}\n\n## Evidence\n\n- `Docs/Plan.md`\n- `docs/Notes.md`\n"
                             "- `Docs/`\n- `reports/run.txt`\n")
        (r / ".git" / "info" / "exclude").write_text("handoff.md\n", encoding="utf-8")
        # SIF-DEV-005 R08: where the file system is case-sensitive, a wrong-case reference does not resolve and B18 cannot
        # change an outcome. The same synthetic repository is then captured under the deterministic overlay
        # (case_overlay.py), so every B18 library test runs on Linux too. `b18_simulated` says so.
        cls.b18_simulated = not (r / "DOCS" / "plan.md").exists()
        cls.b18_case_insensitive = True  # name kept: "B18 outcomes can be exercised" (really or by simulation)
        overlay = OVERLAY_PRELUDE if cls.b18_simulated else ""
        cls.b18 = pair(capture(NEW_SRC, overlay + PRELUDES["no-case-check"], r),
                       capture(NEW_SRC, overlay + PRELUDES["none"], r))

        # B17: non-ASCII names
        r = make_repo(root / "b17", {"README.md": "r\n"})
        head = git(r, "rev-parse", "HEAD")
        put(r, "caf" + chr(0xE9) + ".txt")
        put(r, "docs/" + chr(0x65E5) + chr(0x672C) + ".md")
        put(r, "handoff.md", f"Branch: main\nHEAD: {head}\n")
        (r / ".git" / "info" / "exclude").write_text("handoff.md\n", encoding="utf-8")
        cls.b17 = pair(capture(NEW_SRC, PRELUDES["legacy-names"], r), capture(NEW_SRC, PRELUDES["none"], r))

        # E01 (EXE-DEV-001): a stale reference with no rename candidate; v0.2.0 had no lookup sentence
        r = make_repo(root / "e01", dict(FILES))
        head = git(r, "rev-parse", "HEAD")
        put(r, "handoff.md", f"Branch: main\nHEAD: {head}\n\n## Evidence\n\n- [gone](docs/gone.md)\n- `docs/missing.md`\n")
        (r / ".git" / "info" / "exclude").write_text("handoff.md\n", encoding="utf-8")
        cls.e01 = pair(capture(NEW_SRC, PRELUDES["no-lookup"], r), capture(NEW_SRC, PRELUDES["none"], r))

        # an unchanged pair, for controls
        new_runs = {"json": cls.b02[("new", "json")], "markdown": cls.b02[("new", "markdown")]}
        cls.same = pair(new_runs, new_runs)

    @staticmethod
    def _next_steps() -> dict:
        sys.path.insert(0, str(NEW_SRC))
        try:
            from exetav.report import _NEXT_STEPS_BY_STATUS
            return dict(_NEXT_STEPS_BY_STATUS)
        finally:
            sys.path.remove(str(NEW_SRC))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    # E01: the known lookup location and convention of the two findings in the `e01` fixture (a link and a backticked path)
    E01_EXPECTED = {"docs/gone.md": ("docs/gone.md", "link"), "docs/missing.md": ("docs/missing.md", "code")}

    def verdict(self, runs, *categories, name="t", e01=E01_EXPECTED):
        return compare_case(name, categories, runs, next_steps=self.next_steps, e01_expected=e01)

    def assertViolation(self, verdict, fragment: str | None = None) -> None:
        self.assertTrue(verdict.violations, f"expected a violation; differences: {verdict.differences}")
        if fragment is not None:
            self.assertTrue(any(fragment in v for v in verdict.violations), (fragment, verdict.violations))

    def assertClean(self, verdict) -> None:
        self.assertEqual(verdict.violations, [], verdict.violations)


class Controls(_Fixtures):
    def test_identical_outputs_are_identical(self) -> None:
        v = self.verdict(self.same)
        self.assertClean(v)
        self.assertTrue(v.identical)

    def test_b02_pair_is_expected_and_suggestion_text_is_the_only_difference(self) -> None:
        v = self.verdict(self.b02, "B02")
        self.assertClean(v)
        self.assertEqual(v.label, "expected")
        self.assertEqual(len(v.differences), 2, v.differences)  # the reference and the manifest evidence, kept apart
        self.assertTrue(all("suggestion:" in d and "message:" not in d and "status:" not in d for d in v.differences))

    def test_generic_stale_suggestion_accepts_only_the_one_lookup_sentence(self) -> None:
        # EXE-DEV-001: the lookup sentence belongs to the generic text; any other extra text does not.
        generic = "Update or remove the reference in the handoff."
        link = " Looked for '.handoff/a.txt' (relative to the project root; a Markdown link is resolved from the handoff's own directory)."
        code = " Looked for 'a.txt' (relative to the project root; a backticked path is not resolved from the handoff's directory)."
        self.assertTrue(dl.is_generic_stale_suggestion(generic))
        self.assertTrue(dl.is_generic_stale_suggestion(generic + link))
        self.assertTrue(dl.is_generic_stale_suggestion(generic + code))
        self.assertTrue(dl.is_generic_stale_suggestion("Regenerate the evidence file or correct the manifest path."))
        # EXE-DEV-001B: on POSIX a backslash is a name character; the sentence says so (and only then)
        posix = (" Looked for 'a\\b.txt' (relative to the project root; a backslash in it is a literal file-name character "
                 "on this platform; a backticked path is not resolved from the handoff's directory).")
        self.assertTrue(dl.is_generic_stale_suggestion(generic + posix))
        self.assertFalse(dl.is_generic_stale_suggestion(generic + posix + " Extra."))
        self.assertFalse(dl.is_generic_stale_suggestion(generic + posix.replace("a backslash in it is", "something else is")))
        for bad in (None, "", generic + " Extra.", generic + link + " Extra.", generic + link + link,
                    generic + " Looked for 'a' (somewhere else).", "Other." + link, generic + code + " Possible new location"):
            with self.subTest(bad=bad):
                self.assertFalse(dl.is_generic_stale_suggestion(bad))

    def test_e01_pair_is_expected_and_the_lookup_sentence_is_the_only_difference(self) -> None:
        v = self.verdict(self.e01, "E01")
        self.assertClean(v)
        self.assertEqual(v.label, "expected")
        self.assertEqual(len(v.differences), 2, v.differences)  # one link and one backticked path
        self.assertTrue(all("suggestion:" in d and "Looked for" in d and "message:" not in d for d in v.differences))

    def test_e01_is_not_accepted_without_its_declaration(self) -> None:
        self.assertViolation(self.verdict(self.e01), "declares no category")

    def test_e01_declared_on_identical_outputs_is_reported(self) -> None:
        self.assertViolation(self.verdict(self.same, "E01"), "not exercised")

    def test_e01_accepts_only_one_exact_lookup_sentence(self) -> None:
        def append(text):
            def edit(doc):
                find(doc, "docs/gone.md")["suggestion"] += text
            return edit
        def replace(text):
            def edit(doc):
                find(doc, "docs/gone.md")["suggestion"] = text
            return edit
        link = find(doc_of(self.e01[("new", "json")]), "docs/gone.md")["suggestion"]
        for label, edit in (("extra text", append(" Extra.")), ("second sentence", append(link[len("Update or remove the reference in the handoff."):])),
                            ("other advice", replace("Do something else." + link[len("Update or remove the reference in the handoff."):])),
                            ("no sentence at all", replace("Update or remove the reference in the handoff. Looked for.")),
                            ("empty", replace(""))):
            with self.subTest(label):
                self.assertViolation(self.verdict(with_json(self.e01, "new", edit), "E01"))

    def test_e01_cannot_change_anything_but_the_suggestion(self) -> None:
        for field, value in (("status", "unknown"), ("message", "changed"), ("subject", "docs/other.md"), ("evidence", "x")):
            def edit(doc, field=field, value=value):
                find(doc, "docs/gone.md")[field] = value
            with self.subTest(field):
                self.assertViolation(self.verdict(with_json(self.e01, "new", edit), "E01"))

    def _e01_with(self, subject: str, old: str, new: str, *, expected=None):
        """The e01 pair with `old` replaced by `new` in the suggestion of `subject` (new side only)."""
        def edit(doc):
            f = find(doc, subject)
            self.assertIn(old, f["suggestion"])
            f["suggestion"] = f["suggestion"].replace(old, new)
        return self.verdict(with_json(self.e01, "new", edit), "E01", **({} if expected is None else {"e01": expected}))

    def test_e01_checks_the_expected_lookup_location(self) -> None:
        # the corpus fixture says docs/gone.md was looked up; any other relative location is a violation
        for wrong in ("docs/other.md", "gone.md", ".handoff/docs/gone.md", "docs/Gone.md", "docs/gone.md/", "../docs/gone.md"):
            with self.subTest(wrong=wrong):
                self.assertViolation(self._e01_with("docs/gone.md", "Looked for 'docs/gone.md'", f"Looked for '{wrong}'"),
                                     "E01 lookup location")

    def test_e01_refuses_an_absolute_lookup_location(self) -> None:
        for absolute in ("/etc/passwd", "/docs/gone.md", "C:/synthetic/docs/gone.md", "c:\\docs\\gone.md", "\\\\server\\share\\gone.md"):
            with self.subTest(absolute=absolute):
                self.assertViolation(self._e01_with("docs/gone.md", "Looked for 'docs/gone.md'", f"Looked for '{absolute}'"),
                                     "is absolute")

    def test_e01_checks_the_expected_reference_convention(self) -> None:
        link = "Markdown link is resolved from the handoff's own directory"
        code = "backticked path is not resolved from the handoff's directory"
        # the link finding stating the backticked convention, and the backticked finding stating the link convention
        self.assertViolation(self._e01_with("docs/gone.md", link, code), "E01 lookup convention")
        self.assertViolation(self._e01_with("docs/missing.md", code, link), "E01 lookup convention")
        # and the unswapped sentences are accepted (control)
        self.assertClean(self.verdict(self.e01, "E01"))

    def test_e01_backslash_clause_must_match_the_expected_location(self) -> None:
        clause = "a backslash in it is a literal file-name character on this platform; "
        self.assertViolation(self._e01_with("docs/gone.md", "(relative to the project root; ", "(relative to the project root; " + clause),
                             "backslash clause")

    def test_e01_fails_closed_without_or_with_unusable_expected_values(self) -> None:
        self.assertViolation(self.verdict(self.e01, "E01", e01={}), "without the expected lookup")
        self.assertViolation(self.verdict(self.e01, "E01", e01=None), "without the expected lookup")
        only_one = {"docs/gone.md": ("docs/gone.md", "link")}   # the second finding has no expected values
        self.assertViolation(self.verdict(self.e01, "E01", e01=only_one), "without the expected lookup")
        for bad in (("docs/gone.md", "nonsense"), ("", "link"), ("/docs/gone.md", "link")):
            with self.subTest(bad=bad):
                self.assertViolation(self.verdict(self.e01, "E01", e01=dict(self.E01_EXPECTED, **{"docs/gone.md": bad})),
                                     "expected values")

    def test_rule_e01_directly_on_fabricated_findings(self) -> None:
        # independent of the Markdown cross-check: the rule alone refuses each wrong sentence
        generic = dl._GENERIC_REFERENCE_ADVICE
        def sentence(path, convention, clause=""):
            return f" Looked for '{path}' (relative to the project root; {clause}a {dl.E01_CONVENTIONS[convention]})."
        base = {"category": "reference", "status": "stale", "subject": "docs/gone.md", "message": "referenced path does not exist",
                "evidence": "handoff:6", "suggestion": generic}
        def new(text):
            return dict(base, suggestion=text)
        want = ("docs/gone.md", "link")
        self.assertIsNone(dl.rule_e01(base, new(generic + sentence("docs/gone.md", "link")), want))
        self.assertIn("is not the expected", dl.rule_e01(base, new(generic + sentence("docs/x.md", "link")), want))
        self.assertIn("is absolute", dl.rule_e01(base, new(generic + sentence("/docs/gone.md", "link")), want))
        self.assertIn("convention", dl.rule_e01(base, new(generic + sentence("docs/gone.md", "code")), want))
        self.assertIn("without the expected", dl.rule_e01(base, new(generic + sentence("docs/gone.md", "link")), None))
        self.assertIn("exactly one lookup sentence", dl.rule_e01(base, new(generic + sentence("docs/gone.md", "link") * 2), want))
        # a literal-backslash name is expected to carry the clause, and only then
        clause = "a backslash in it is a literal file-name character on this platform; "
        self.assertIsNone(dl.rule_e01(base, new(generic + sentence("a\\b.txt", "code", clause)), ("a\\b.txt", "code")))
        self.assertIn("backslash clause", dl.rule_e01(base, new(generic + sentence("a\\b.txt", "code")), ("a\\b.txt", "code")))

    def test_e01_does_not_cover_a_manifest_evidence_finding(self) -> None:
        # the same appended sentence on an `evidence` finding is outside E01 (the product leaves those unchanged)
        self.assertTrue(dl.rule_e01({"category": "evidence", "status": "stale", "suggestion": dl._GENERIC_REFERENCE_ADVICE},
                                    {"category": "evidence", "status": "stale", "suggestion": "x"}))

    def test_b02_pair_removing_suggestion_text_yields_identical_json_and_markdown_structure(self) -> None:
        on, off = doc_of(self.b02[("new", "json")]), doc_of(self.b02[("base", "json")])
        for doc in (on, off):
            for f in doc["findings"]:
                f["suggestion"] = None
        self.assertEqual(on, off)

    def test_b18_pair_is_expected(self) -> None:
        if not self.b18_case_insensitive:
            self.skipTest("a wrong-case reference resolves only on a case-insensitive file system")
        v = self.verdict(self.b18, "B18")
        self.assertClean(v)
        self.assertEqual(v.label, "expected")
        self.assertEqual(len(v.differences), 1, v.differences)

    def test_b18_directory_only_reference_is_not_part_of_the_difference(self) -> None:
        if not self.b18_case_insensitive:
            self.skipTest("case-insensitive file system required")
        base, new = doc_of(self.b18[("base", "json")]), doc_of(self.b18[("new", "json")])
        self.assertEqual(find(base, "Docs/"), find(new, "Docs/"))
        self.assertEqual(find(new, "Docs/")["status"], "unknown")

    def test_b17_pair_is_expected(self) -> None:
        v = self.verdict(self.b17, "B17")
        self.assertClean(v)
        self.assertEqual(v.label, "expected")


class CaseSensitiveExpectations(_Fixtures):
    """EXE-DEV-002D: the extra E01 values used under case-sensitive resolution accept nothing but the exact sentence.

    Runs on every file system. The wrong-case references of the four corpus cases are written into a repository that has
    no docs directory at all, so they are missing everywhere, exactly as they are on a case-sensitive file system."""

    TABLE = dl.CASE_SENSITIVE_E01_EXPECTED
    ALL = {subject: want for case in TABLE.values() for subject, want in case.items()}
    OTHER = {"link": "code", "code": "link"}

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="diff-test-cs-")
        cls.next_steps = cls._next_steps()
        r = make_repo(Path(cls.tmp.name), {"README.md": "r\n"})
        head = git(r, "rev-parse", "HEAD")
        put(r, "handoff.md", f"Branch: main\nHEAD: {head}\n\n## Evidence\n\n- [plan](Docs/Plan.md)\n- `DOCS/Notes.md`\n"
                             "- `Docs/sub/DEEP.txt`\n- `Docs/`\n- `DOCS/Sub/`\n- [d](Docs/Sub/)\n")
        (r / ".git" / "info" / "exclude").write_text("handoff.md\n", encoding="utf-8")
        cls.runs = pair(capture(NEW_SRC, PRELUDES["no-lookup"], r), capture(NEW_SRC, PRELUDES["none"], r))

    def edited(self, subject: str, **fields):
        """The verdict after changing fields of one finding on the new side (a callable gets the old value)."""
        def edit(doc):
            f = find(doc, subject)
            for name, value in fields.items():
                new = value(f[name]) if callable(value) else value
                self.assertNotEqual(new, f[name])
                f[name] = new
        return self.verdict(with_json(self.runs, "new", edit), "E01", e01=self.ALL)

    def test_the_product_output_matches_every_expected_value(self) -> None:
        self.assertEqual(len(self.ALL), 6)
        v = self.verdict(self.runs, "E01", e01=self.ALL)
        self.assertClean(v)
        self.assertEqual(len(v.differences), len(self.ALL), v.differences)

    def test_only_the_four_cases_change_declaration_and_only_under_case_sensitive_resolution(self) -> None:
        declared = {"wrong-case-directory-only-references-stay-unknown": (), "wrong-case-reference": ("B18",),
                    "wrong-case-file-beneath-wrong-case-directories": ("B18",),
                    "wrong-case-and-staged-rename-together": ("B18", "B02")}
        self.assertEqual(set(self.TABLE), set(declared))
        for name, cats in declared.items():
            with self.subTest(name):
                self.assertEqual(dl.effective_declaration(name, cats, None, case_insensitive=True), (cats, None))
                got, expected = dl.effective_declaration(name, cats, None, case_insensitive=False)
                self.assertEqual((set(got), expected), ((set(cats) - {"B18"}) | {"E01"}, self.TABLE[name]))
        for name in ("wrong-case-manifest-evidence", "clean-refs-exact-case"):
            for insensitive in (True, False):
                self.assertEqual(dl.effective_declaration(name, ("B18",), None, case_insensitive=insensitive), (("B18",), None))

    def test_the_lookup_sentence_is_refused_by_the_case_insensitive_declarations(self) -> None:
        self.assertViolation(self.verdict(self.runs), "declares no category")
        self.assertViolation(self.verdict(self.runs, "B18"), "B18 may change only")
        self.assertViolation(self.verdict(self.runs, "B18", "B02"), "B02 suggestion does not extend")

    def test_an_incorrect_or_absolute_location_is_refused(self) -> None:
        for subject, (path, _) in self.ALL.items():
            for wrong in (path.lower(), path + "/", "handoffs/" + path, "../" + path, "README.md"):
                with self.subTest(subject=subject, wrong=wrong):
                    self.assertViolation(self.edited(subject, suggestion=lambda s: s.replace(f"'{path}'", f"'{wrong}'")),
                                         "is not the expected")
            for absolute in ("/" + path, "C:/synthetic/" + path, "\\\\server\\share\\" + path):
                with self.subTest(subject=subject, absolute=absolute):
                    self.assertViolation(self.edited(subject, suggestion=lambda s: s.replace(f"'{path}'", f"'{absolute}'")),
                                         "is absolute")

    def test_the_other_convention_is_refused(self) -> None:
        for subject, (_, convention) in self.ALL.items():
            with self.subTest(subject):
                self.assertViolation(self.edited(subject, suggestion=lambda s: s.replace(
                    dl.E01_CONVENTIONS[convention], dl.E01_CONVENTIONS[self.OTHER[convention]])), "E01 lookup convention")

    def test_any_other_change_is_refused(self) -> None:
        for subject in self.ALL:
            for field, value in (("status", "unknown"), ("status", "verified_metadata"), ("message", "referenced file exists")):
                with self.subTest(subject=subject, field=field, value=value):
                    self.assertViolation(self.edited(subject, **{field: value}), "E01 may change only the suggestion text")
            for label, change in (("extra text", lambda s: s + " Extra."), ("other advice", lambda s: "Ignore this." + s),
                                  ("free text", lambda s: "Something else.")):
                with self.subTest(subject=subject, label=label):
                    self.assertViolation(self.edited(subject, suggestion=change), "exactly one lookup sentence")

    def test_expected_values_of_one_case_do_not_cover_another(self) -> None:
        self.assertViolation(self.verdict(self.runs, "E01", e01=self.TABLE["wrong-case-reference"]), "without the expected lookup")


class CompareCase(_Fixtures):
    """Every disallowed difference is a violation."""

    def test_declared_category_but_identical_outputs_is_a_violation(self) -> None:
        self.assertViolation(self.verdict(self.same, "B02"), "not exercised")

    def test_declared_category_but_identical_is_only_a_note_where_the_change_cannot_occur(self) -> None:
        v = compare_case("t", ["B18"], self.same, next_steps=self.next_steps, require_change=False)
        self.assertClean(v)
        self.assertTrue(v.notes)

    # ---- process level
    def test_stderr_difference_in_json_run(self) -> None:
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "json"), stderr="warning\n"), "B02"), "stderr differs")

    def test_stderr_difference_in_markdown_run_only(self) -> None:
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "markdown"), stderr="warning\n"), "B02"),
                             "stderr differs for the markdown")

    def test_stderr_difference_in_a_case_that_is_otherwise_identical(self) -> None:
        self.assertViolation(self.verdict(with_run(self.same, ("new", "json"), stderr="x"), ), "stderr differs")

    def test_markdown_exit_code_differs_from_json_exit_code(self) -> None:
        runs = with_run(self.b02, ("new", "markdown"), code=0)
        self.assertViolation(self.verdict(runs, "B02"), "differs between formats")

    def test_markdown_exit_code_differs_between_versions_while_json_agrees(self) -> None:
        runs = with_run(self.b02, ("base", "markdown"), code=0)
        self.assertViolation(self.verdict(runs, "B02"), "differs between formats")

    def test_json_process_exit_code_differs_from_its_document(self) -> None:
        runs = with_run(with_run(self.b02, ("new", "json"), code=0), ("new", "markdown"), code=0)
        self.assertViolation(self.verdict(runs, "B02"), "process exit")

    def test_undocumented_exit_code(self) -> None:
        runs = with_run(with_run(self.b02, ("new", "json"), code=7), ("new", "markdown"), code=7)
        self.assertViolation(self.verdict(runs, "B02"), "not a documented code")

    def test_undeclared_difference(self) -> None:
        self.assertViolation(self.verdict(self.b02), "declares no category")

    def test_unknown_category(self) -> None:
        self.assertViolation(self.verdict(self.b02, "B99"), "unknown category")

    def test_missing_result(self) -> None:
        runs = dict(self.b02)
        del runs[("new", "markdown")]
        self.assertViolation(self.verdict(runs, "B02"), "missing result")

    # ---- B02: suggestion text is the only difference
    def test_b02_status_change(self) -> None:
        def edit(d):
            find(d, "docs/plan.md")["status"] = "unknown"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_message_change(self) -> None:
        def edit(d):
            find(d, "docs/plan.md")["message"] = "referenced path does not exist (renamed)"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "changed outside every declared rule")

    def test_b02_evidence_change_is_a_removed_and_an_added_finding(self) -> None:
        def edit(d):
            find(d, "docs/plan.md")["evidence"] = "handoff:99"
        v = self.verdict(with_json(self.b02, "new", edit), "B02")
        self.assertViolation(v, "exists in")

    def test_b02_category_and_subject_change(self) -> None:
        for field in ("category", "subject"):
            with self.subTest(field=field):
                def edit(d, field=field):
                    find(d, "docs/gone.md")[field] = "evidence" if field == "category" else "docs/other.md"
                self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_removed_finding(self) -> None:
        def edit(d):
            d["findings"].remove(find(d, "docs/gone.md"))
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_added_finding(self) -> None:
        def edit(d):
            extra = copy.deepcopy(find(d, "docs/gone.md"))
            extra["subject"] = "docs/extra.md"
            d["findings"].append(extra)
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_extra_key_in_a_finding(self) -> None:
        def edit(d):
            find(d, "docs/gone.md")["extra"] = 1
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "keys are")

    def test_b02_extra_top_level_key(self) -> None:
        def edit(d):
            d["extra"] = 1
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "key structure changed")

    def test_b02_removed_top_level_key(self) -> None:
        def edit(d):
            del d["truncated"]
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "key structure changed")

    def test_b02_schema_version_changed(self) -> None:
        def edit(d):
            d["schema_version"] = 4
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "schema changed")

    def test_b02_suggestion_on_a_verified_finding(self) -> None:
        def edit(d):
            find(d, "reports/run.txt")["suggestion"] = "Possible new location (suggestion only)"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "changed outside every declared rule")

    def test_b02_suggestion_that_does_not_extend_the_generic_text(self) -> None:
        def edit(d):
            find(d, "docs/plan.md")["suggestion"] = "Delete the reference."
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "does not extend")

    def test_b02_suggestion_changed_on_a_finding_that_had_none_in_base(self) -> None:
        def edit(d):
            find(d, "reports/run.txt")["suggestion"] = "anything"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_summary_not_matching_findings(self) -> None:
        def edit(d):
            d["summary"]["stale"] += 1
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "does not match the findings")

    def test_b02_readiness_changed(self) -> None:
        def edit(d):
            d["readiness"]["reasons"] = ["something else"]
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "outside the findings")

    def test_b02_repository_field_changed(self) -> None:
        def edit(d):
            d["repository"]["branch"] = "other"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "outside the findings")

    def test_b02_findings_out_of_order(self) -> None:
        def edit(d):
            d["findings"].reverse()
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "documented order")

    def test_b02_exit_code_field_changed(self) -> None:
        def edit(d):
            d["exit_code"] = 0
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_b02_markdown_extra_line(self) -> None:
        runs = with_run(self.b02, ("new", "markdown"), stdout=self.b02[("new", "markdown")].stdout.replace(
            "## Findings\n", "## Findings\n\nAn unrelated sentence.\n", 1))
        self.assertViolation(self.verdict(runs, "B02"), "Markdown differs outside")

    def test_b02_markdown_changes_the_next_line_of_an_unchanged_finding(self) -> None:
        lines = self.b02[("new", "markdown")].stdout.split("\n")
        index = next(i for i, l in enumerate(lines) if l.startswith("- **[stale]** (reference) docs/gone.md"))
        self.assertTrue(lines[index + 2].startswith("  - next: "))
        lines[index + 2] = "  - next: tampered"
        runs = with_run(self.b02, ("new", "markdown"), stdout="\n".join(lines))
        self.assertViolation(self.verdict(runs, "B02"), "disagrees")

    def test_b02_markdown_disagrees_with_its_json(self) -> None:
        md = self.b02[("new", "markdown")].stdout.replace("**[stale]** (reference) docs/gone.md",
                                                           "**[unknown]** (reference) docs/gone.md")
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "markdown"), stdout=md), "B02"), "disagrees")

    def test_b02_markdown_summary_row_changed(self) -> None:
        stale = doc_of(self.b02[("new", "json")])["summary"]["stale"]
        md = self.b02[("new", "markdown")].stdout.replace(f"| stale | {stale} |", f"| stale | {stale + 1} |")
        self.assertNotEqual(md, self.b02[("new", "markdown")].stdout)
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "markdown"), stdout=md), "B02"), "summary row")

    def test_b02_markdown_only_change_with_identical_json(self) -> None:
        md = self.b02[("new", "markdown")].stdout.replace("# Exetav Handoff Preflight", "# Exetav Preflight")
        runs = dict(self.b02)
        runs[("new", "json")] = self.b02[("base", "json")]
        runs[("new", "markdown")] = Run(self.b02[("base", "markdown")].code, md, "")
        self.assertViolation(self.verdict(runs, "B02"))

    # ---- identity pairing: findings that share a subject are never merged
    def test_same_subject_different_evidence_are_kept_apart(self) -> None:
        d = doc_of(self.b02[("new", "json")])
        lines = sorted(f["evidence"] for f in d["findings"] if f["subject"] == "unresolved")
        self.assertEqual(len(lines), 2, "the fixture must contain two findings with one category and subject")

        def edit(doc):
            find(doc, "unresolved", 1)["message"] = "tampered"
        v = self.verdict(with_json(self.b02, "new", edit), "B02")
        self.assertViolation(v, "changed outside every declared rule")
        self.assertTrue(any(lines[0] in item or lines[1] in item for item in v.violations), v.violations)

    def test_both_findings_that_share_a_subject_are_paired_and_unchanged(self) -> None:
        pairs, problems = dl.pair_findings(doc_of(self.b02[("base", "json")])["findings"],
                                           doc_of(self.b02[("new", "json")])["findings"])
        self.assertEqual(problems, [])
        keys = [k for k, b, n in pairs if k[1] == "unresolved"]
        self.assertEqual(len(keys), 2)
        self.assertEqual(len({k[2] for k in keys}), 2)
        self.assertTrue(all(b == n for k, b, n in pairs if k[1] == "unresolved"))

    def test_the_old_keying_would_have_overwritten_one_of_them(self) -> None:
        """Documents the SIF-DEV-002 defect: its emitted key omitted the evidence reference."""
        findings = doc_of(self.b02[("new", "json")])["findings"]
        old_keys = {f"findings[{f['category']}|{f['subject']}|1]" for f in findings}
        self.assertLess(len(old_keys), len(findings))

    def test_pairing_is_by_occurrence_for_identical_identities(self) -> None:
        f = {"status": "stale", "category": "reference", "subject": "s", "message": "m", "evidence": "e",
             "suggestion": None}
        pairs, _ = dl.pair_findings([dict(f), dict(f, message="m2")], [dict(f), dict(f, message="m3")])
        self.assertEqual([k[3] for k, _, _ in pairs], [1, 2])
        self.assertEqual(pairs[1][1]["message"], "m2")
        self.assertEqual(pairs[1][2]["message"], "m3")

    # ---- B18 is narrow
    def _b18(self):
        if not self.b18_case_insensitive:
            self.skipTest("a wrong-case reference resolves only on a case-insensitive file system")
        return self.b18

    def test_b18_subject_change_is_not_a_transition(self) -> None:
        def edit(d):
            find(d, "Docs/Plan.md")["subject"] = "Docs/Other.md"
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_evidence_reference_change_is_not_a_transition(self) -> None:
        def edit(d):
            find(d, "Docs/Plan.md")["evidence"] = "handoff:77"
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_may_not_produce_verified_or_agent_reported(self) -> None:
        for status in ("verified_metadata", "agent_reported", "rejected"):
            with self.subTest(status=status):
                def edit(d, status=status):
                    find(d, "Docs/Plan.md")["status"] = status
                self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_message_with_the_wrong_shape(self) -> None:
        def edit(d):
            find(d, "Docs/Plan.md")["message"] = "referenced path is gone"
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"), "documented shape")

    def test_b18_unknown_status_with_a_stale_message(self) -> None:
        def edit(d):
            find(d, "Docs/Plan.md")["status"] = "unknown"
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_directory_reference_turning_stale_is_rejected(self) -> None:
        """R05 guard: the wrong-case directory reference must not change."""
        def edit(d):
            f = find(d, "Docs/")
            f["status"] = "stale"
            f["message"] = "referenced path exists only with a different letter case; on disk: docs"
            f["suggestion"] = "Spell the path exactly as it is on disk, or rename the file."
            d["summary"]["unknown"] -= 1
            d["summary"]["stale"] += 1
            d["findings"].sort(key=dl.sort_key)
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_derived_fields_must_follow(self) -> None:
        def edit(d):
            d["exit_code"] = 3
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_summary_inconsistent_with_findings(self) -> None:
        def edit(d):
            d["summary"]["verified_metadata"] += 1
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"), "does not match the findings")

    def test_b18_does_not_license_a_b02_style_suggestion_change(self) -> None:
        def edit(d):
            find(d, "docs/Notes.md")["suggestion"] = "Possible new location"
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"))

    def test_b18_cannot_explain_a_repository_change(self) -> None:
        def edit(d):
            d["repository"]["dirty"] = True
        self.assertViolation(self.verdict(with_json(self._b18(), "new", edit), "B18"), "outside the findings")

    def test_b18_pair_without_the_declaration_is_undeclared(self) -> None:
        self._b18()
        self.assertViolation(self.verdict(self.b18), "declares no category")

    def test_b18_declared_but_checked_with_b02_only_is_rejected(self) -> None:
        self.assertViolation(self.verdict(self._b18(), "B02"), "changed outside every declared rule")

    # ---- B17 is narrow
    def test_b17_exit_code_change(self) -> None:
        def edit(d):
            d["exit_code"] = 1
            d["readiness"]["outcome"] = "contradiction_found"
        runs = with_run(with_run(with_json(self.b17, "new", edit), ("new", "json"), code=1), ("new", "markdown"), code=1)
        self.assertViolation(self.verdict(runs, "B17"))

    def test_b17_changed_file_status_letter_changed(self) -> None:
        def edit(d):
            d["repository"]["changed_files"][0]["status"] = "M"
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"))

    def test_b17_changed_file_more_than_the_rendering_changed(self) -> None:
        def edit(d):
            d["repository"]["changed_files"][0]["path"] = "something-else.txt"
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"))

    def test_b17_changed_file_dropped(self) -> None:
        def edit(d):
            d["repository"]["changed_files"].pop()
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"))

    def test_b17_working_tree_message_not_following_changed_files(self) -> None:
        def edit(d):
            find(d, "working-tree")["message"] += " and more"
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"), "working-tree message")

    def test_b17_reference_finding_change(self) -> None:
        def edit(d):
            d["findings"].append({"status": "unknown", "category": "reference", "subject": "x", "message": "m",
                                  "evidence": "handoff:1", "suggestion": None})
            d["summary"]["unknown"] += 1
            d["findings"].sort(key=dl.sort_key)
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"))

    def test_b17_notes_change(self) -> None:
        def edit(d):
            d["repository"]["notes"] = d["repository"]["notes"] + ["a new note"]
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"), "outside the findings")

    def test_b17_status_inspected_flag_change(self) -> None:
        def edit(d):
            d["repository"]["status_inspected"] = False
        self.assertViolation(self.verdict(with_json(self.b17, "new", edit), "B17"))

    # ---- strict JSON, empty containers, type tags, sentinels
    def test_duplicate_json_key(self) -> None:
        text = self.b02[("new", "json")].stdout.replace('"exit_code"', '"exit_code": 3,\n  "exit_code"', 1)
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "json"), stdout=text), "B02"), "strictly parseable")

    def test_nan_constant(self) -> None:
        text = self.b02[("new", "json")].stdout.replace('"truncated": false', '"truncated": NaN', 1)
        self.assertViolation(self.verdict(with_run(self.b02, ("new", "json"), stdout=text), "B02"), "strictly parseable")

    def test_empty_list_becomes_empty_object(self) -> None:
        def edit(d):
            d["repository"]["notes"] = {}
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_empty_list_becomes_absent_key(self) -> None:
        def edit(d):
            del d["errors"]
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))

    def test_value_type_changes_are_not_equal(self) -> None:
        def edit(d):
            d["truncated"] = 0
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "outside the findings")

    def test_a_key_holding_the_text_absent_is_not_a_missing_key(self) -> None:
        def edit(d):
            d["extra_key"] = "<absent>"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"), "key structure changed")

    def test_a_suggestion_equal_to_the_text_absent(self) -> None:
        def edit(d):
            find(d, "docs/gone.md")["suggestion"] = "<absent>"
        self.assertViolation(self.verdict(with_json(self.b02, "new", edit), "B02"))


class Primitives(unittest.TestCase):
    def test_empty_containers_are_visible(self) -> None:
        self.assertTrue(dl.diff_flat(dl.flatten({"a": []}), dl.flatten({"a": {}})))
        self.assertTrue(dl.diff_flat(dl.flatten({"a": []}), dl.flatten({})))
        self.assertTrue(dl.diff_flat(dl.flatten({"a": {}}), dl.flatten({"a": None})))
        self.assertEqual(dl.diff_flat(dl.flatten({"a": [], "b": {}}), dl.flatten({"a": [], "b": {}})), [])

    def test_the_absent_marker_cannot_collide_with_data(self) -> None:
        path = (("k", "k"),)
        for text in ("<absent>", "<ABSENT>", "ABSENT", repr(ABSENT), ""):
            present, missing = dl.flatten({"k": text}), dl.flatten({})
            self.assertNotEqual(present.get(path, ABSENT), missing.get(path, ABSENT), text)
            self.assertIs(missing.get(path, ABSENT), ABSENT)
            self.assertEqual(present[path], ("str", text))
            self.assertIn(path, {p for p, _, _ in dl.diff_flat(present, missing)})

    def test_typed_leaves(self) -> None:
        values = [1, True, "1", 1.0, None, "", 0, False, "null"]
        flats = [dl.flatten({"v": v})[(("k", "v"),)] for v in values]
        self.assertEqual(len(set(map(repr, flats))), len(values))
        self.assertTrue(dl.diff_flat(dl.flatten({"v": 1}), dl.flatten({"v": True})))
        self.assertTrue(dl.diff_flat(dl.flatten({"v": 1}), dl.flatten({"v": 1.0})))

    def test_paths_cannot_collide(self) -> None:
        self.assertTrue(dl.diff_flat(dl.flatten({"a.b": 1}), dl.flatten({"a": {"b": 1}})))
        self.assertTrue(dl.diff_flat(dl.flatten({"a[0]": 1}), dl.flatten({"a": [1]})))
        self.assertTrue(dl.diff_flat(dl.flatten({"1": "x"}), dl.flatten(["x"])))

    def test_list_length_change_is_visible(self) -> None:
        self.assertTrue(dl.diff_flat(dl.flatten({"a": [1]}), dl.flatten({"a": [1, 1]})))

    def test_parse_json_is_strict(self) -> None:
        for bad in ('{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}', "{'a': 1}", ""):
            with self.assertRaises(ValueError, msg=bad):
                dl.parse_json(bad)
        self.assertEqual(dl.parse_json('{"a": [1, {"b": null}]}'), {"a": [1, {"b": None}]})

    def test_legacy_path_rendering_matches_what_v020_printed(self) -> None:
        cafe = "caf" + chr(0xE9) + ".txt"
        self.assertEqual(dl.legacy_path(cafe), "caf/303/251.txt")
        self.assertEqual(dl.legacy_path("plain/a b.txt"), "plain/a b.txt")
        self.assertEqual(dl.legacy_path("back" + chr(92) + "slash"), "back//slash")
        self.assertEqual(dl.legacy_path("tab" + chr(9) + "x"), "tab/tx")

    def test_expected_outcome_is_independent_and_complete(self) -> None:
        z = {"stale": 0, "rejected": 0, "unknown": 0, "agent_reported": 0, "verified_metadata": 3}
        self.assertEqual(dl.expected_outcome(z, []), "no_contradiction_detected")
        self.assertEqual(dl.expected_outcome(dict(z, unknown=1), []), "review_required")
        self.assertEqual(dl.expected_outcome(dict(z, agent_reported=1), []), "review_required")
        self.assertEqual(dl.expected_outcome(dict(z, stale=1, unknown=2), []), "contradiction_found")
        self.assertEqual(dl.expected_outcome(dict(z, rejected=1), []), "contradiction_found")
        self.assertEqual(dl.expected_outcome(z, ["bad input"]), "error")


@unittest.skipUnless(BASE_SRC.is_dir(), "the v0.2.0 baseline export is not available (set SIFTELO_BASE_SRC)")
class MutatedSources(unittest.TestCase):
    """The whole runner, against the real v0.2.0 baseline, on a copy of the new tree with a defect injected."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="diff-mut-")
        cls.root = Path(cls.tmp.name)
        cls.counter = 0

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def tree(self, replacements: list[tuple[str, str, str]]) -> Path:
        MutatedSources.counter += 1
        dest = self.root / f"tree{self.counter}"
        shutil.copytree(NEW_SRC.parent / "src", dest / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(NEW_SRC.parent / "examples", dest / "examples", ignore=shutil.ignore_patterns("__pycache__"))
        for rel, old, new in replacements:
            path = dest / "src" / "exetav" / rel
            text = path.read_bytes().decode("utf-8")
            crlf = "\r\n" in text
            text = text.replace("\r\n", "\n")
            self.assertEqual(text.count(old), 1, f"{rel}: expected exactly one occurrence of {old!r}")
            text = text.replace(old, new)
            path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
        return dest / "src"

    def harness(self, src: Path, only: str, overlay: bool = False):
        MutatedSources.counter += 1
        out = self.root / f"out{self.counter}"
        extra = ["--case-overlay"] if overlay else []
        p = subprocess.run([sys.executable, str(TOOLS / "differential.py"), str(BASE_SRC), str(src),
                            str(self.root / f"scratch{self.counter}"), str(out), "--only", only, "--prefix", "m", *extra],
                           capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        report = (out / "m-report.md").read_text(encoding="utf-8") if (out / "m-report.md").exists() else ""
        return p, report

    def assertCaught(self, replacements, only, fragment=None, overlay=False):
        p, report = self.harness(self.tree(replacements), only, overlay)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("UNEXPECTED", report)
        if fragment:
            self.assertIn(fragment, report)

    CASES = "stale-reference-to-staged-rename-origin,clean-refs-exact-case"

    def test_the_unmutated_copy_passes(self) -> None:
        p, report = self.harness(self.tree([]), self.CASES + ",wrong-case-reference,non-ascii-and-quote-free-names")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr + report)
        self.assertIn("**UNEXPECTED: 0**", report)

    E01_CASE = "missing-and-outside-references"

    def test_e01_unmutated_case_passes_with_its_expected_values(self) -> None:
        p, report = self.harness(self.tree([]), self.E01_CASE)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr + report)
        self.assertIn("| missing-and-outside-references | E01 | expected |", report)

    def test_e01_wrong_lookup_location_in_the_product_is_caught(self) -> None:
        self.assertCaught([("preflight.py", "return f\" Looked for '{shown}' (relative", "return f\" Looked for '/{shown}' (relative")],
                          self.E01_CASE, "E01 lookup location")
        self.assertCaught([("preflight.py", "return f\" Looked for '{shown}' (relative", "return f\" Looked for 'elsewhere/{shown}' (relative")],
                          self.E01_CASE, "E01 lookup location")

    def test_e01_swapped_convention_in_the_product_is_caught(self) -> None:
        self.assertCaught([("preflight.py", "\"link\": \"a Markdown link is resolved from the handoff's own directory\",",
                            "\"link\": \"a backticked path is not resolved from the handoff's directory\",")],
                          self.E01_CASE, "E01 lookup convention")

    def test_stderr_noise_is_caught(self) -> None:
        self.assertCaught([("cli.py", "    sys.stdout.write(text)\n", "    sys.stdout.write(text)\n    sys.stderr.write('diag')\n")],
                          self.CASES, "stderr differs")

    def test_markdown_exit_code_diverging_from_json_is_caught(self) -> None:
        self.assertCaught([("cli.py", "    return report.exit_code()\n\n\nif __name__",
                            "    return report.exit_code() if args.format == 'json' else 0\n\n\nif __name__")],
                          "stale-reference-to-staged-rename-origin", "differs between formats")

    def test_suggestion_that_also_changes_the_message_is_caught(self) -> None:
        self.assertCaught([("preflight.py", '"referenced path does not exist" + note, evidence, advice))',
                            '"referenced path does not exist" + note + (" (renamed)" if "Possible new location" in advice else ""),'
                            ' evidence, advice))')],
                          "stale-reference-to-staged-rename-origin", "changed outside every declared rule")

    def test_suggestion_that_changes_a_status_is_caught(self) -> None:
        self.assertCaught([("preflight.py", 'findings.append(Finding("stale", "reference", target,\n'
                                            '                                "referenced path does not exist" + note, evidence, advice))',
                            'findings.append(Finding("stale" if advice == "Update or remove the reference in the handoff." '
                            'else "unknown", "reference", target,\n'
                            '                                "referenced path does not exist" + note, evidence, advice))')],
                          "stale-reference-to-staged-rename-origin")

    def test_a_directory_reference_turning_stale_is_caught(self) -> None:
        self.assertCaught([("preflight.py", 'findings.append(Finding("unknown", "reference", target,\n'
                                            '                                "referenced path is a directory; not inspected" + note, evidence))',
                            'findings.append(Finding("stale", "reference", target,\n'
                            '                                "referenced path is a directory; not inspected" + note, evidence))')],
                          "wrong-case-directory-only-references-stay-unknown,clean-refs-exact-case")

    def test_an_extra_json_key_is_caught(self) -> None:
        self.assertCaught([("report.py", '        "exit_code": report.exit_code(),\n', '        "exit_code": report.exit_code(),\n        "extra": 1,\n')],
                          self.CASES, "key structure changed")

    def test_a_wrong_summary_is_caught(self) -> None:
        self.assertCaught([("preflight.py", "            out[f.status] += 1\n", "            out[f.status] += 2 if f.status == 'verified_metadata' else 1\n")],
                          "wrong-case-reference", "does not match the findings")

    def test_dropping_a_changed_file_is_caught(self) -> None:
        self.assertCaught([("gitinspect.py", "    files.sort(key=lambda f: (f.path, f.status))\n    return files\n",
                            "    files.sort(key=lambda f: (f.path, f.status))\n    return files[:-1] if len(files) > 1 else files\n")],
                          "non-ascii-and-quote-free-names")

    # SIF-DEV-005 R08. Whether a wrong-case reference resolves is a property of the scratch file system, so it is
    # probed (real files, real lookups) and never inferred from the operating system's name.
    CASE_MUTATION = [("casecheck.py", "        if part in listing.names:\n            return CaseResult(EXACT)\n",
                      "        return CaseResult(EXACT)\n")]
    B18_CASES = ("wrong-case-reference,wrong-case-file-beneath-wrong-case-directories,wrong-case-manifest-evidence,"
                 "wrong-case-manifest-evidence-with-wrong-hash,wrong-case-and-staged-rename-together")

    def test_wrong_case_directory_component_becoming_verified_is_caught(self) -> None:
        # B18 regression: the exact-case check silently accepting everything. Real case-insensitive resolution where
        # the file system has it; the deterministic overlay (case_overlay.py) where it does not.
        self.assertCaught(self.CASE_MUTATION, "wrong-case-reference", overlay=not scratch_is_case_insensitive())

    def test_the_overlay_catches_the_mutation_on_every_b18_case_it_can_change(self) -> None:
        self.assertCaught(self.CASE_MUTATION, self.B18_CASES, "declared B18 but all outputs are byte-identical",
                          overlay=not scratch_is_case_insensitive())

    def test_the_unmutated_copy_passes_all_b18_cases_under_the_overlay(self) -> None:
        p, report = self.harness(self.tree([]), self.B18_CASES, overlay=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr + report)
        self.assertIn("**UNEXPECTED: 0**", report)
        self.assertNotIn("not required on this platform", report)  # every B18 case really changed
        if not scratch_is_case_insensitive():
            self.assertIn("SIMULATED", report)  # a simulation is always named as one

    def test_without_the_overlay_a_case_sensitive_file_system_cannot_see_the_mutation(self) -> None:
        # The root cause of the first hosted failure, kept as a test: on a case-sensitive file system the wrong-case
        # reference does not exist, both products say "stale", and the mutated check is never reached. The reference
        # still differs by its lookup sentence (E01, EXE-DEV-002D); the manifest evidence does not differ at all.
        if scratch_is_case_insensitive():
            self.skipTest("case-insensitive scratch file system: the mutation is visible without the overlay")
        p, report = self.harness(self.tree(self.CASE_MUTATION), "wrong-case-reference,wrong-case-manifest-evidence")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("| wrong-case-reference | E01 | expected |", report)
        self.assertIn("not required on this platform", report)
        self.assertNotIn("SIMULATED", report)

    # EXE-DEV-002D: the four cases whose declaration depends on the effective resolution, on a REAL case-sensitive scratch.
    CASE_SENSITIVE_CASES = ",".join(sorted(dl.CASE_SENSITIVE_E01_EXPECTED))

    def _needs_case_sensitive_scratch(self) -> None:
        if scratch_is_case_insensitive():
            self.skipTest("case-insensitive scratch file system: these references resolve, so E01 does not apply to them")

    def test_case_sensitive_cases_differ_by_exactly_the_expected_lookup_sentences(self) -> None:
        self._needs_case_sensitive_scratch()
        p, report = self.harness(self.tree([]), self.CASE_SENSITIVE_CASES)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr + report)
        results = json.loads((self.root / f"out{self.counter}" / "m-results.json").read_text(encoding="utf-8"))
        self.assertEqual({r["case"] for r in results}, set(dl.CASE_SENSITIVE_E01_EXPECTED))
        for r in results:
            with self.subTest(r["case"]):
                self.assertNotIn("B18", r["declared"])
                want = {f"|{subject}|": f"Looked for '{path}' (relative to the project root; a {dl.E01_CONVENTIONS[convention]})."
                        for subject, (path, convention) in dl.CASE_SENSITIVE_E01_EXPECTED[r["case"]].items()}
                # every expected finding changed (none silently lost its sentence); the one other change is the B02 rename
                lookups = [d for d in r["differences"] if "Possible new location" not in d]
                self.assertEqual(len(lookups), len(want), r["differences"])
                self.assertEqual(len(r["differences"]) - len(lookups), 1 if "B02" in r["declared"] else 0)
                for subject, sentence in want.items():
                    self.assertEqual(sum(subject in d and sentence in d for d in lookups), 1, (subject, lookups))

    def test_case_sensitive_expectations_catch_a_wrong_location_convention_or_missing_sentence(self) -> None:
        self._needs_case_sensitive_scratch()
        returned = "return f\" Looked for '{shown}' (relative"
        code = "\"evidence_path\": \"a backticked path is not resolved from the handoff's directory\",\n"
        link = "\"link\": \"a Markdown link is resolved from the handoff's own directory\",\n"
        for label, old, new, fragment in (
                ("stored spelling", returned, "return f\" Looked for '{shown.lower()}' (relative", "E01 lookup location"),
                ("absolute", returned, "return f\" Looked for '/{shown}' (relative", "is absolute"),
                ("link convention", link, "\"link\": \"a backticked path is not resolved from the handoff's directory\",\n",
                 "E01 lookup convention"),
                ("backticked convention", code, "\"evidence_path\": \"a Markdown link is resolved from the handoff's own directory\",\n",
                 "E01 lookup convention"),
                ("no sentence for backticked paths", code, "", "not exercised")):
            with self.subTest(label):
                self.assertCaught([("preflight.py", old, new)], self.CASE_SENSITIVE_CASES, fragment)


def scratch_is_case_insensitive() -> bool:
    """True when a file created as `CaseProbe` is found as `caseprobe` in a fresh temporary directory."""
    with tempfile.TemporaryDirectory(prefix="diff-case-") as name:
        probe = Path(name) / "CaseProbe.tmp"
        probe.write_text("x", encoding="utf-8")
        return (Path(name) / "caseprobe.TMP").exists()


class CaseOverlay(unittest.TestCase):
    """The simulation itself (SIF-DEV-005 R08). Pure logic first, then the real calls it patches."""

    ROOT = os.path.abspath(os.sep)  # absolute on every platform (a drive root on Windows)

    @classmethod
    def at(cls, *names: str) -> str:
        return os.path.join(cls.ROOT, *names)

    def resolve(self, path, tree):
        """`tree` maps an absolute directory to the names inside it; every listed name is treated as existing."""
        files = {os.path.join(d, n) for d, names in tree.items() for n in names}
        exists = lambda candidate: candidate in files or candidate in tree  # noqa: E731
        return case_overlay.resolve_case_insensitively(path, exists=exists, listdir=lambda d: tree[d])

    def tree(self, *names: str) -> dict:
        return {self.ROOT: ["docs"], self.at("docs"): list(names)}

    def test_a_wrong_case_component_resolves_to_the_stored_spelling(self) -> None:
        tree = self.tree("plan.md")
        self.assertEqual(self.resolve(self.at("DOCS", "Plan.md"), tree), self.at("docs", "plan.md"))
        self.assertEqual(self.resolve(self.at("docs", "PLAN.MD"), tree), self.at("docs", "plan.md"))

    def test_an_exact_spelling_is_returned_unchanged(self) -> None:
        self.assertEqual(self.resolve(self.at("docs", "plan.md"), self.tree("plan.md")), self.at("docs", "plan.md"))

    def test_a_missing_name_stays_missing(self) -> None:
        tree = self.tree("plan.md")
        self.assertIsNone(self.resolve(self.at("docs", "other.md"), tree))
        self.assertIsNone(self.resolve(self.at("nope", "plan.md"), tree))

    def test_an_ambiguous_name_stays_missing(self) -> None:
        self.assertIsNone(self.resolve(self.at("docs", "plan.md"), self.tree("Plan.md", "PLAN.md")))

    def test_a_relative_path_is_never_resolved(self) -> None:
        self.assertIsNone(self.resolve("docs/plan.md", self.tree("plan.md")))

    def test_the_patched_calls_on_real_files(self) -> None:
        if scratch_is_case_insensitive():
            self.skipTest("case-insensitive scratch file system: nothing to simulate")
        with tempfile.TemporaryDirectory(prefix="diff-overlay-") as name:
            root = Path(name)
            (root / "docs").mkdir()
            (root / "docs" / "plan.md").write_text("plan\n", encoding="utf-8")
            wrong = root / "DOCS" / "Plan.md"
            self.assertFalse(wrong.exists())  # real behaviour before the overlay
            case_overlay.install()
            try:
                self.assertTrue(wrong.exists())
                self.assertTrue(wrong.is_file())
                self.assertEqual(os.stat(wrong).st_ino, os.stat(root / "docs" / "plan.md").st_ino)
                with open(wrong, encoding="utf-8") as fh:  # reading is redirected
                    self.assertEqual(fh.read(), "plan\n")
                self.assertEqual(sorted(os.listdir(root)), ["docs"])  # listings keep the stored spelling
                self.assertEqual(sorted(os.listdir(root / "DOCS")), ["plan.md"])  # a wrong-case directory can be listed
                with os.scandir(root / "DOCS") as scan:
                    self.assertEqual([e.name for e in scan], ["plan.md"])
                with self.assertRaises(FileNotFoundError):  # writing is never redirected
                    open(root / "DOCS" / "new.txt", "w", encoding="utf-8")
                self.assertFalse((root / "docs" / "new.txt").exists())
                self.assertFalse((root / "DOCS" / "other.md").exists())
            finally:
                case_overlay.uninstall()
            self.assertFalse(wrong.exists())  # restored


if __name__ == "__main__":
    unittest.main()
