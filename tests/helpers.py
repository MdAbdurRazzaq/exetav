"""Shared test helpers. Creates only synthetic repositories inside temp directories."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# Fixtures must not depend on the machine's Git configuration (TRC-022D). On Git for Windows the system
# config sets `core.autocrlf=true`, which makes any checkout write CRLF. Every fixture Git call therefore
# runs with no system or global config and no inherited GIT_* variables, and with line-ending conversion
# off unless a test asks for it explicitly with its own `-c core.autocrlf=...` (later `-c` options win).
GIT_ID = ["-c", "user.name=Synthetic Test", "-c", "user.email=test@example.invalid",
          "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
          # SIF-DEV-005 R10: `git commit` starts `git maintenance run --auto --detach` as a background process.
          # That process may run `git worktree prune`, which deletes a `.git/worktrees/<id>` entry that has no
          # `gitdir` file (a synthetic fixture). A fixture must not race with a background Git process.
          "-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "gc.autoDetach=false"]


def hermetic_git_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for fixture Git calls: no GIT_* inheritance, no system or global config."""
    source = dict(os.environ if base is None else base)
    env = {k: v for k, v in source.items() if not k.upper().startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *GIT_ID, *args], cwd=str(repo), capture_output=True, text=True,
                          check=True, shell=False, env=hermetic_git_env())
    return proc.stdout.strip()


def write(repo: Path, rel: str, text: str) -> Path:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


def make_repo(root: Path, files: dict[str, str] | None = None, branch: str = "main") -> Path:
    """Create a synthetic repo under `root` with one commit on `branch`."""
    repo = root / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", branch)
    for rel, text in (files or {"README.md": "synthetic\n"}).items():
        write(repo, rel, text)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "synthetic base")
    return repo


def add_linked_worktree_metadata(repo: Path, checkout: Path, name: str = "w1") -> Path:
    """Create genuine linked-worktree metadata (`.git/worktrees/<name>/` with `gitdir`, `commondir`, `HEAD`).

    The entry is complete and its `gitdir` points at an existing checkout, so `git worktree prune` and Git's own
    maintenance treat it as live and leave it alone (SIF-DEV-005 R10). Returns the metadata directory.
    """
    git(repo, "worktree", "add", "-q", "--detach", str(checkout), "HEAD")
    entry = repo / ".git" / "worktrees" / name
    if not (entry / "gitdir").is_file():
        raise AssertionError(f"fixture: expected linked worktree metadata at {entry}")
    return entry


def head_of(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD")


def exclude_from_status(repo: Path, *names: str) -> None:
    """Keep test-authored handoff/manifest files out of `git status`, as a real workspace would."""
    with (repo / ".git" / "info" / "exclude").open("a", encoding="utf-8", newline="\n") as fh:
        for name in names:
            fh.write(name + "\n")


def temp_dir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="apn-test-")


def can_symlink(directory: Path) -> bool:
    probe = directory / "probe-target"
    link = directory / "probe-link"
    probe.write_text("x", encoding="utf-8")
    try:
        os.symlink(probe, link)
    except (OSError, NotImplementedError):
        return False
    finally:
        if link.is_symlink():
            link.unlink()
        probe.unlink()
    return True
