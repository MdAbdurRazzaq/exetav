"""TRC-022D: Windows CRLF checkout conversion, and fixtures that must not depend on ambient Git config.

Finding (reproduced with synthetic repositories, Git for Windows 2.52.0, whose system config sets
`core.autocrlf=true`): after a checkout that converted LF to CRLF, plain `git status` reports a clean tree
while Siftelo's isolated Git, which ignores system and global config, can report the same files as modified.
Git compares content, after conversion, only when an index entry has no usable cached stat data (a fresh
checkout, a touched file). Siftelo cannot see the conversion policy that produced the checkout, so it cannot
tell checkout conversion from a real edit.

Decision (TRC-022D): no code change to the working-tree result. The conservative result (changed files are
reported, `dirty` true, exit 3) stays. The alternatives are documented. These tests pin that behaviour and the
boundaries around it:

    * conversion is never silently ignored, and a genuine edit is never hidden;
    * repository-local policy (`core.autocrlf` in `.git/config`, `.gitattributes`) is still honoured,
      because it is part of the repository under inspection and cannot execute programs;
    * system and global config are never restored, and `core.autocrlf` is not a way around the
      config audit.

The ordinary-Git view is built with an explicit `-c core.autocrlf=true` and `--no-optional-locks`, never
with the machine's own config, and never with an index refresh, so the tests are deterministic on any host.
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

# `helpers` also puts ../src on sys.path, so it must be imported before `siftelo`.
from helpers import exclude_from_status, git, head_of, make_repo, temp_dir, write
from siftelo import gitinspect, preflight
from siftelo.report import to_json, to_markdown

HOSTILE_GLOBAL = "[core]\n\tautocrlf = true\n\tsafecrlf = false\n[user]\n\tname = Ambient\n\temail = ambient@example.invalid\n"


def _eol(repo: Path) -> dict[str, tuple[str, str]]:
    """{path: (index eol, working-tree eol)} from `git ls-files --eol`."""
    out: dict[str, tuple[str, str]] = {}
    for line in git(repo, "ls-files", "--eol").splitlines():
        info, _, path = line.partition("\t")
        fields = info.split()
        out[path] = (fields[0].removeprefix("i/"), fields[1].removeprefix("w/"))
    return out


class FixtureIsolation(unittest.TestCase):
    """Fixtures must not depend on the user's or the system's Git configuration."""

    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _hostile_env(self):
        cfg = self.tmp / "hostile-gitconfig"
        cfg.write_text(HOSTILE_GLOBAL, encoding="utf-8", newline="\n")
        return mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg)})

    def test_helper_git_ignores_ambient_global_config(self) -> None:
        with self._hostile_env():
            repo = make_repo(self.tmp / "r", {"a.txt": "a\nb\n"})
            origins = git(repo, "config", "--list", "--show-origin")
        for line in origins.splitlines():
            self.assertRegex(line, r"^(file:\.git/config|file:.*[\\/]\.git[\\/]config|command line:)", line)
        self.assertNotIn("Ambient", origins)

    def test_helper_git_ignores_ambient_git_variables(self) -> None:
        stray = {"GIT_DIR": str(self.tmp / "nonexistent-git-dir"),
                 "GIT_WORK_TREE": str(self.tmp / "nonexistent-work-tree"),
                 "GIT_INDEX_FILE": str(self.tmp / "nonexistent-index")}
        with mock.patch.dict(os.environ, stray):
            repo = make_repo(self.tmp / "r", {"a.txt": "a\n"})
            self.assertEqual(git(repo, "rev-parse", "--is-inside-work-tree"), "true")
            self.assertTrue((repo / ".git" / "index").exists())

    def test_checkout_in_a_fixture_never_converts_line_endings(self) -> None:
        with self._hostile_env():
            repo = make_repo(self.tmp / "r", {"a.txt": "a\nb\n", "d/b.txt": "x\n"})
            wt = self.tmp / "wt"
            git(repo, "worktree", "add", "-q", "-b", "other", str(wt))
            self.assertEqual({v for v in _eol(wt).values()}, {("lf", "lf")})
            self.assertEqual((wt / "a.txt").read_bytes(), b"a\nb\n")

    def test_explicit_policy_in_a_test_still_wins(self) -> None:
        # A test that wants CRLF must ask for it explicitly; the helper default must not block that.
        repo = make_repo(self.tmp / "r", {"a.txt": "a\nb\n"})
        wt = self.tmp / "wt"
        git(repo, "-c", "core.autocrlf=true", "worktree", "add", "-q", "-b", "crlf", str(wt))
        self.assertEqual(_eol(wt)["a.txt"], ("lf", "crlf"))


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.origin = make_repo(self.tmp / "o", {"a.txt": "one\ntwo\n", "b.txt": "x\ny\n"})

    def _clone(self, name: str, autocrlf: str, origin: Path | None = None) -> Path:
        """Clone with an explicit conversion policy. The index is rebuilt from the tree so no entry
        has cached stat data: Git must compare content, as it does on a fresh checkout."""
        src = origin or self.origin
        dest = self.tmp / name
        git(src, "-c", f"core.autocrlf={autocrlf}", "clone", "-q", str(src), str(dest))
        git(dest, "-c", f"core.autocrlf={autocrlf}", "read-tree", "HEAD")
        write(dest, "handoff.md", f"Branch: main\nHEAD: {head_of(dest)}\n")
        exclude_from_status(dest, "handoff.md")
        return dest

    @staticmethod
    def _ordinary(repo: Path, autocrlf: str = "true") -> str:
        """`git status` as a user with the given conversion policy sees it. Does not refresh the index."""
        return git(repo, "-c", f"core.autocrlf={autocrlf}", "--no-optional-locks", "status",
                   "--porcelain=v1", "--untracked-files=all")

    def _siftelo(self, repo: Path) -> preflight.PreflightReport:
        report = preflight.run_preflight(repo, "handoff.md")
        self.assertEqual(report.errors, [])
        json.loads(to_json(report))  # valid JSON
        to_markdown(report)
        return report

    @staticmethod
    def _paths(report: preflight.PreflightReport) -> list[str]:
        return [c["path"] for c in report.repository["changed_files"]]


class CheckoutConversion(_Base):
    def test_conversion_is_reported_conservatively_not_hidden(self) -> None:
        clone = self._clone("crlf", "true")
        self.assertEqual(_eol(clone)["a.txt"], ("lf", "crlf"))
        self.assertEqual(self._ordinary(clone, "true"), "", "ordinary Git, with its policy, sees a clean tree")
        report = self._siftelo(clone)
        self.assertIs(report.repository["status_inspected"], True)
        self.assertIs(report.repository["dirty"], True)
        self.assertEqual(self._paths(report), ["a.txt", "b.txt"])
        self.assertEqual(report.exit_code(), 3)
        self.assertIn("- Working tree dirty: yes", to_markdown(report))

    def test_lf_checkout_is_clean_in_both_views(self) -> None:
        clone = self._clone("lf", "false")
        self.assertEqual(_eol(clone)["a.txt"], ("lf", "lf"))
        self.assertEqual(self._ordinary(clone, "false"), "")
        report = self._siftelo(clone)
        self.assertIs(report.repository["dirty"], False)
        self.assertEqual(report.exit_code(), 0)

    def test_genuine_edit_in_a_converted_checkout_is_never_hidden(self) -> None:
        clone = self._clone("crlf", "true")
        write(clone, "a.txt", "one\nCHANGED\n")  # LF content, different text
        ordinary = self._ordinary(clone, "true")
        self.assertIn("a.txt", ordinary)
        self.assertNotIn("b.txt", ordinary)
        report = self._siftelo(clone)
        self.assertIn("a.txt", self._paths(report))
        self.assertIs(report.repository["dirty"], True)

    def test_line_ending_only_edit_is_never_hidden(self) -> None:
        clone = self._clone("lf", "false")
        (clone / "a.txt").write_bytes(b"one\r\ntwo\r\n")
        self.assertIn("a.txt", self._ordinary(clone, "false"))
        report = self._siftelo(clone)
        self.assertEqual(self._paths(report), ["a.txt"])
        self.assertIs(report.repository["dirty"], True)

    def test_mixed_line_endings_with_a_content_change_is_dirty(self) -> None:
        clone = self._clone("crlf", "true")
        (clone / "b.txt").write_bytes(b"x\r\nchanged\n")
        report = self._siftelo(clone)
        self.assertIn("b.txt", self._paths(report))

    def test_result_does_not_depend_on_the_index_refresh_state_for_a_genuine_edit(self) -> None:
        clone = self._clone("lf", "false")
        write(clone, "a.txt", "different\n")
        before = self._paths(self._siftelo(clone))
        git(clone, "-c", "core.autocrlf=false", "status", "--porcelain")  # ordinary Git refreshes the index
        after = self._paths(self._siftelo(clone))
        self.assertEqual(before, ["a.txt"])
        self.assertEqual(after, ["a.txt"])


class RepositoryLocalPolicyIsHonoured(_Base):
    """Policy that lives in the repository under inspection is read, and is inert."""

    def test_local_autocrlf_true_makes_a_converted_checkout_clean(self) -> None:
        clone = self._clone("crlf", "true")
        git(clone, "config", "--local", "core.autocrlf", "true")
        report = self._siftelo(clone)
        self.assertIs(report.repository["status_inspected"], True)
        self.assertIs(report.repository["dirty"], False)
        self.assertEqual(report.exit_code(), 0)

    def test_local_autocrlf_does_not_hide_a_genuine_edit(self) -> None:
        clone = self._clone("crlf", "true")
        git(clone, "config", "--local", "core.autocrlf", "true")
        write(clone, "a.txt", "one\nCHANGED\n")
        report = self._siftelo(clone)
        self.assertEqual(self._paths(report), ["a.txt"])

    def test_gitattributes_eol_gives_the_same_answer_on_every_machine(self) -> None:
        origin = make_repo(self.tmp / "attr-origin", {".gitattributes": "* text=auto eol=crlf\n",
                                                      "a.txt": "one\ntwo\n"})
        clone = self._clone("attr", "false", origin)  # no conversion policy of any kind from config
        self.assertEqual(_eol(clone)["a.txt"], ("lf", "crlf"))
        self.assertEqual(self._ordinary(clone, "false"), "")
        report = self._siftelo(clone)
        self.assertIs(report.repository["dirty"], False)
        # And a genuine edit still shows.
        write(clone, "a.txt", "one\nCHANGED\n")
        self.assertEqual(self._paths(self._siftelo(clone)), ["a.txt"])


class AmbientConfigIsNotRestored(_Base):
    def test_hostile_global_autocrlf_does_not_change_the_result(self) -> None:
        clone = self._clone("crlf", "true")
        cfg = self.tmp / "hostile-gitconfig"
        cfg.write_text(HOSTILE_GLOBAL, encoding="utf-8", newline="\n")
        baseline = self._paths(self._siftelo(clone))
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "0"}):
            hostile = self._paths(self._siftelo(clone))
        self.assertEqual(baseline, ["a.txt", "b.txt"])
        self.assertEqual(hostile, baseline, "ambient global config must never be consulted")

    def test_isolation_variables_are_always_forced(self) -> None:
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": "ambient", "GIT_CONFIG_NOSYSTEM": "0"}):
            env = gitinspect.safe_environment()
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)

    def test_no_conversion_option_is_added_to_any_git_call(self) -> None:
        clone = self._clone("crlf", "true")
        real = gitinspect.run_bounded
        argvs: list[list[str]] = []

        def spy(argv, **kwargs):
            argvs.append(list(argv))
            return real(argv, **kwargs)

        with mock.patch.object(gitinspect, "run_bounded", side_effect=spy):
            self._siftelo(clone)
        self.assertTrue(argvs)
        for argv in argvs:
            self.assertFalse([a for a in argv if "crlf" in a.lower() or a == "--renormalize"], argv)

    def test_autocrlf_is_not_a_way_around_the_config_audit(self) -> None:
        clone = self._clone("crlf", "true")
        git(clone, "config", "--local", "core.autocrlf", "true")
        git(clone, "config", "--local", "filter.synthetic.clean", "synthetic-never-run")
        report = self._siftelo(clone)
        self.assertIs(report.repository["status_inspected"], False)
        self.assertIs(report.repository["dirty"], None)
        self.assertIn("filter.synthetic.clean", report.repository["status_skip_reason"])
        self.assertEqual(report.exit_code(), 3)


if __name__ == "__main__":
    unittest.main()
