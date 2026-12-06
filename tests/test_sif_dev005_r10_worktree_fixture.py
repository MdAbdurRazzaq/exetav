"""SIF-DEV-005 R10: the per-worktree configuration boundary and the stability of its fixtures.

Hosted macOS runs failed `test_config_worktree_detected_when_path_contains_glob_characters` with `status_inspected` True
(three of four jobs). The cause was not established on the hosted runners. The leading hypothesis is a fixture race:
that fixture wrote a bare `.git/worktrees/w1/config.worktree` (no `gitdir` file) right after `git commit`, and Git
starts `git maintenance run --auto --detach` in the background on commit; `git worktree prune` treats an entry
without a `gitdir` file as stale and deletes it at once.

These tests do not depend on timing:

* `TheBoundaryItself` checks `blocking_local_config` on real directory trees whose names contain glob characters,
  with Git's own output replaced by an empty configuration, so only Siftelo's enumeration is under test. This is the
  security boundary, and it is unchanged by this milestone.
* `FixtureStability` shows deterministically why the old fixture was unsafe and that the new one is not.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import (GIT_ID, add_linked_worktree_metadata, git, hermetic_git_env, head_of, make_repo, temp_dir,
                     write)

from siftelo import gitinspect, preflight

GLOB_NAMES = ["dir[x]", "dir[a-z]", "dir[!x]", "dir{a,b}", "dir#1", "dir!x", "dir[", "dir]", "[dir]"]


class TheBoundaryItself(unittest.TestCase):
    """No Git process: the configuration listing is replaced, the directory enumeration is real."""

    def _audit(self, root: Path) -> list[str]:
        git_dir = root / ".git"
        with mock.patch.object(gitinspect, "_run_git", return_value=""):
            return gitinspect.blocking_local_config(root, git_dir, git_dir)

    def test_a_config_worktree_file_in_a_linked_entry_blocks_whatever_the_path_looks_like(self) -> None:
        for name in GLOB_NAMES:
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix="apn-test-") as tmp:
                root = Path(tmp) / name / "repo"
                (root / ".git" / "worktrees" / "w1").mkdir(parents=True)
                self.assertEqual(self._audit(root), [])  # the entry alone, without the file, blocks nothing
                (root / ".git" / "worktrees" / "w1" / "config.worktree").write_text("[core]\n", encoding="utf-8")
                self.assertEqual(self._audit(root), ["config.worktree present (per-worktree config is not audited)"])

    def test_every_location_is_checked(self) -> None:
        for relative in ("config.worktree", "worktrees/a/config.worktree", "worktrees/b/config.worktree"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory(prefix="apn-test-") as tmp:
                root = Path(tmp) / "dir[x]" / "repo"
                for entry in ("a", "b"):
                    (root / ".git" / "worktrees" / entry).mkdir(parents=True)
                (root / ".git" / relative).write_text("[core]\n", encoding="utf-8")
                self.assertEqual(self._audit(root), ["config.worktree present (per-worktree config is not audited)"])

    def test_a_file_that_is_not_there_blocks_nothing(self) -> None:
        # Control: the audit reports only what exists. This is why a fixture that loses its file looks like a pass.
        with tempfile.TemporaryDirectory(prefix="apn-test-") as tmp:
            root = Path(tmp) / "dir[x]" / "repo"
            (root / ".git" / "worktrees" / "w1").mkdir(parents=True)
            self.assertEqual(self._audit(root), [])


class FixtureStability(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _preflight(self, repo: Path):
        write(repo, "handoff.md", f"Branch: main\nHEAD: {head_of(repo)}\n")
        return preflight.run_preflight(repo, "handoff.md")

    def test_git_prunes_a_worktree_entry_that_has_no_gitdir_file(self) -> None:
        # Characterisation of Git itself (not of Siftelo): this is the old fixture's weakness.
        repo = make_repo(self.tmp, {"a.md": "a\n"})
        marker = write(repo, ".git/worktrees/w1/config.worktree", "[core]\n\tbare = false\n")
        self.assertTrue(marker.is_file())
        git(repo, "worktree", "prune")
        self.assertFalse(marker.exists(), "git worktree prune no longer removes an entry without a gitdir file")
        # After that the audit has nothing to see, so status is run: the hosted symptom.
        self.assertTrue(self._preflight(repo).repository.get("status_inspected"))

    def test_a_complete_linked_worktree_entry_survives_prune_and_stays_blocking(self) -> None:
        bracketed = self.tmp / "dir[x]"
        bracketed.mkdir()
        repo = make_repo(bracketed, {"a.md": "a\n"})
        entry = add_linked_worktree_metadata(repo, bracketed / "w1")
        marker = entry / "config.worktree"
        marker.write_text("[core]\n\tbare = false\n", encoding="utf-8", newline="\n")
        git(repo, "worktree", "prune")
        self.assertTrue(marker.is_file(), "a complete entry must not be pruned")
        report = self._preflight(repo)
        self.assertFalse(report.repository.get("status_inspected"))
        self.assertIn("config.worktree present", report.repository.get("status_skip_reason") or "")

    def test_a_complete_entry_survives_the_maintenance_prune_task(self) -> None:
        repo = make_repo(self.tmp, {"a.md": "a\n"})
        entry = add_linked_worktree_metadata(repo, self.tmp / "w1")
        marker = entry / "config.worktree"
        marker.write_text("[core]\n", encoding="utf-8", newline="\n")
        probe = subprocess.run(["git", *GIT_ID, "maintenance", "run", "--task=worktree-prune"], cwd=repo,
                               capture_output=True, text=True, env=hermetic_git_env())
        if probe.returncode != 0:
            self.skipTest(f"this Git has no worktree-prune maintenance task: {probe.stderr.strip()[:80]}")
        self.assertTrue(marker.is_file())

    def test_fixture_commits_start_no_background_git_process(self) -> None:
        trace = self.tmp / "trace2.json"
        repo = self.tmp / "repo"
        repo.mkdir()
        env = hermetic_git_env()
        env["GIT_TRACE2_EVENT"] = str(trace)
        subprocess.run(["git", *GIT_ID, "init", "-q", "-b", "main"], cwd=repo, env=env, check=True)
        write(repo, "a.md", "a\n")
        subprocess.run(["git", *GIT_ID, "add", "."], cwd=repo, env=env, check=True)
        subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", "base"], cwd=repo, env=env, check=True)
        if not trace.exists():
            self.skipTest("this Git did not write a trace2 event file")
        started = []  # the sub-command of every Git process that ran (a `start` event per process)
        for line in trace.read_text(encoding="utf-8", errors="replace").splitlines():
            event = json.loads(line)
            if event.get("event") == "start":
                argv, index = event["argv"], 1
                while argv[index] == "-c":  # skip `-c key=value` pairs
                    index += 2
                started.append(argv[index])
        self.assertEqual(started, ["init", "add", "commit"], "a background Git process ran next to the fixture")

    def test_the_default_fixture_helper_applies_the_hardening(self) -> None:
        for key in ("maintenance.auto=false", "gc.auto=0", "gc.autoDetach=false"):
            self.assertIn(key, GIT_ID)


if __name__ == "__main__":
    unittest.main()
