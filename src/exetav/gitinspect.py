"""Read-only Git inspection with a fail-closed trust boundary.

Threat model: the repository under inspection is untrusted. Its configuration,
including per-worktree configuration, must not be able to execute programs,
and its metadata must not silently pull the tool outside the project root.

Trust boundary (TRC-003):

* Project content and evidence paths: must resolve inside the project root.
* The working tree: Git for Windows walks into a junction as into a directory, so `status` is not run when one
  leads outside the root (EXE-DEV-006G). Approving external metadata does not approve this: it is content.
* Links inside the Git metadata (symbolic links and junctions) are followed by Git, so without approval each
  one must end inside the root (EXE-DEV-006E).
* Git metadata: the directory that holds the repository's config, HEAD and
  objects. It may legitimately live outside the root (linked worktrees,
  `--separate-git-dir`). Such metadata is blocked unless the caller passes
  `allow_external_git_metadata=True`, which the CLI exposes as
  `--allow-external-git-metadata`.

Order of operations for one inspection:

1. Pure Python, no Git executed: the project root must contain its own `.git`
   (directory or pointer file). Upward discovery is disabled. Without approval a `.git` that resolves outside
   the root is not opened. If `.git` leads
   outside the root and the caller has not approved it, stop here (blocked). Without approval the common
   directory named by `commondir`, and every link inside both directories, must also stay inside the root,
   and that must be established before Git runs (`_confine_metadata`).
2. `rev-parse --show-toplevel` with `GIT_CEILING_DIRECTORIES` set to the root's
   parent, so Git cannot discover an enclosing repository.
3. `rev-parse --absolute-git-dir` and `--git-common-dir`: both must lie inside
   the root unless approved. Object `alternates` are external metadata too. If
   either command fails, times out or returns nothing, or if the `alternates`
   location cannot be examined (an access failure), the boundary cannot be
   confirmed: inspection stops with `blocked_reason` set (TRC-022C, TRC-023C).
4. HEAD and branch (read-only, no config-driven execution).
5. Audit of the local config and of per-worktree config. Blocked if the config
   defines filter drivers, a worktree redirection, an include directive, an
   attribute or exclude file, or enables `extensions.worktreeConfig` (per-worktree
   config is not audited, so it is not trusted). If the audit itself cannot be completed,
   for example because a metadata directory cannot be listed, the configuration is
   unaudited and `status` is not run (TRC-023C).
6. On Windows, the working tree is walked for junctions that leave the root (`_check_worktree_links`).
   `status --porcelain=v1 -z`, with `core.fsmonitor=false`, `--no-optional-locks` and
   `--ignore-submodules=all`. Only reached if steps 1-5 pass. Its NUL-delimited output is parsed
   exactly by `_parse_status_z` and fails closed when it is truncated or malformed (SIF-B17).

Every Git call uses `shell=False`, a fixed argument vector, a timeout, a capped
output size, and a sanitised environment (see `safe_environment`).
"""

from __future__ import annotations

import os
import signal
import stat
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

GIT_TIMEOUT_SECONDS = 10
MAX_OUTPUT_BYTES = 256 * 1024
MAX_CHANGED_FILES_REPORTED = 200
# A `.git` pointer is one line naming a directory (EXE-DEV-006B). The bound is far above any usable path.
MAX_GITFILE_BYTES = 64 * 1024
_GITFILE_PREFIX = b"gitdir: "
# Bound on the metadata entries examined for links (EXE-DEV-006E). Above it, containment is not established.
MAX_METADATA_ENTRIES = 200_000
# Bound on the working-tree entries examined for junctions (EXE-DEV-006G). Above it, `status` is not run.
MAX_WORKTREE_ENTRIES = 500_000
# Only Git for Windows walks into a redirected directory; elsewhere it lists a symbolic link as a link.
_CHECK_WORKTREE = os.name == "nt"
# Directly inside a Git or common directory, and never read by the commands below, so they may be shared.
_UNREAD_METADATA = frozenset({"hooks", "lfs"})
_NAME_SURROGATE = 0x20000000  # Windows reparse tags that stand for another path (symbolic link, junction)

_NEUTRALISING_OPTIONS = ("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false")

# name -> argument vector (after the neutralising options). Nothing else is runnable.
_ALLOWED: dict[str, tuple[str, ...]] = {
    "toplevel": ("rev-parse", "--show-toplevel"),
    "absolute_git_dir": ("rev-parse", "--absolute-git-dir"),
    "git_common_dir": ("rev-parse", "--git-common-dir"),
    "head": ("rev-parse", "--verify", "HEAD"),
    # The full ref name (EXE-DEV-006F): a short name is shortened differently when a tag shares it.
    "branch": ("symbolic-ref", "--quiet", "HEAD"),
    "local_config": ("config", "--local", "--null", "--list"),
    # `-z` (SIF-B17): NUL-delimited, never quoted. See `_parse_status_z`.
    "status": ("--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all",
               "--ignore-submodules=all"),
}

# Commands whose output carries file names, decoded without loss (see `_run_git`).
_EXACT_BYTES_KEYS = frozenset({"status", "branch"})

# Commands that report one path. The boundary is judged on it, so it is decoded as a file system name and
# only Git's own line end is removed (`_git_path`, EXE-DEV-006C).
_PATH_KEYS = frozenset({"toplevel", "absolute_git_dir", "git_common_dir"})

# Local-config keys that would let status run programs, redirect the worktree,
# or read files outside the root.
_BLOCKING_PREFIXES = ("filter.", "include.", "includeif.")
_BLOCKING_KEYS = ("core.worktree", "core.attributesfile", "core.excludesfile")
_WORKTREE_CONFIG_KEY = "extensions.worktreeconfig"
_FALSEY = {"", "false", "no", "off", "0"}

# Variables that only narrow repository discovery are safe to keep. The ceiling is
# always overwritten by `safe_environment(ceiling=...)`.
_KEPT_GIT_VARIABLES = {"GIT_CEILING_DIRECTORIES"}


class GitError(RuntimeError):
    """A Git inspection command failed, timed out, or is not allowed, or a metadata location could not be read."""


@dataclass
class ChangedFile:
    status: str  # two-character porcelain code, e.g. " M", "??"
    path: str
    # SIF-B17: the source path of a rename or copy record, kept for internal use only. It is never
    # serialised into the report (no new JSON key). None for every other record.
    origin: str | None = None


@dataclass
class RepoState:
    is_repo: bool
    root: str | None = None
    head: str | None = None
    branch: str | None = None  # None when detached or not a repo
    git_dir: str | None = None
    common_dir: str | None = None
    blocked_reason: str | None = None  # boundary violation: nothing beyond discovery was run
    # Tri-state working-tree status (TRC-022B). `status_inspected` is authoritative. `dirty` is set
    # only after a successful status run and stays None otherwise. An empty `changed_files` list is
    # never evidence of a clean tree: it has meaning only after successful inspection.
    status_inspected: bool = False
    status_skip_reason: str | None = None
    dirty: bool | None = None
    changed_files: list[ChangedFile] = field(default_factory=list)
    changed_files_truncated: bool = False
    notes: list[str] = field(default_factory=list)

    def dirty_value(self) -> bool | None:
        """The value reported for `dirty`: True or False after inspection, None when not inspected."""
        return bool(self.dirty) if self.status_inspected else None


def safe_environment(ceiling: str | None = None, base: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment with every GIT_* variable removed and config neutralised."""
    source = dict(os.environ if base is None else base)
    env = {k: v for k, v in source.items()
           if not k.upper().startswith("GIT_") or k.upper() in _KEPT_GIT_VARIABLES}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    if ceiling is not None:
        env["GIT_CEILING_DIRECTORIES"] = ceiling
    return env


def _run_git(cwd: Path, key: str) -> str:
    if key not in _ALLOWED:
        raise GitError(f"git subcommand not allowed: {key}")
    argv = ["git", *_NEUTRALISING_OPTIONS, *_ALLOWED[key]]
    try:
        stdout = run_bounded(argv, cwd=cwd, env=safe_environment(ceiling=os.path.realpath(cwd.parent)),
                             timeout=GIT_TIMEOUT_SECONDS, max_bytes=MAX_OUTPUT_BYTES)
    except GitError as exc:
        raise GitError(f"git {key}: {exc}") from exc
    if key in _PATH_KEYS:
        try:
            return os.fsdecode(stdout)
        except UnicodeDecodeError as exc:
            raise GitError(f"git {key}: reported a path that cannot be decoded") from exc
    # Output whose exact bytes matter (file names) is decoded losslessly: an undecodable byte becomes a lone
    # surrogate (`surrogateescape`) instead of U+FFFD, so no valid-looking name is ever invented.
    errors = "surrogateescape" if key in _EXACT_BYTES_KEYS else "replace"
    return stdout.decode("utf-8", errors=errors)


_READ_CHUNK_BYTES = 64 * 1024
_KILL_WAIT_SECONDS = 5


def _kill_process(proc: subprocess.Popen) -> None:
    """Stop the child and anything in its process group, then reap it.

    On POSIX the child starts a new session, so its group can be signalled as one.
    On Windows only the direct child is terminated: Exetav disables Git's own
    helpers (fsmonitor, untracked cache), so the direct child is the only process
    it starts for these commands.
    """
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=_KILL_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        pass  # the child could not be reaped in time; nothing more can be done safely


def run_bounded(argv: list[str], *, cwd: Path, env: dict[str, str], timeout: float,
                max_bytes: int) -> bytes:
    """Run one fixed command and return its stdout, never holding more than `max_bytes` of it.

    A reader thread copies output in small chunks. As soon as the total passes `max_bytes`,
    or the timeout passes, the child is killed and reaped and a `GitError` is raised.
    stderr is discarded (never captured). `shell=False` and a fixed argument vector are
    always used. The caller supplies the argument vector and the environment.
    """
    options = {"start_new_session": True} if os.name == "posix" else {}
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), env=env, shell=False,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, **options)
    except FileNotFoundError as exc:
        raise GitError("git executable not found on PATH") from exc
    except OSError as exc:
        raise GitError(f"git could not be started: {exc}") from exc

    collected = bytearray()
    outcome: dict[str, object] = {"overflow": False, "error": None}

    def reader() -> None:
        try:
            assert proc.stdout is not None
            while True:
                chunk = proc.stdout.read1(_READ_CHUNK_BYTES)
                if not chunk:
                    return
                if len(collected) + len(chunk) > max_bytes:
                    outcome["overflow"] = True
                    return
                collected.extend(chunk)
        except BaseException as exc:  # recorded and raised by the caller; never silently lost
            outcome["error"] = exc

    deadline = time.monotonic() + timeout
    thread = threading.Thread(target=reader, name="exetav-git-reader", daemon=True)
    finished = False
    try:
        thread.start()
        thread.join(timeout)
        if outcome["error"] is not None:
            raise GitError(f"could not read command output: {outcome['error']}") from outcome["error"]  # type: ignore[arg-type]
        if outcome["overflow"]:
            raise GitError(f"output exceeded {max_bytes} bytes")
        if thread.is_alive():
            raise GitError(f"command timed out after {timeout}s")
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"command timed out after {timeout}s") from exc
        if proc.returncode != 0:
            raise GitError(f"exited with {proc.returncode}")
        finished = True
        return bytes(collected)
    finally:
        # Any early exit (a limit, a read error, an interrupt) must stop the child.
        # A child that has already exited needs no signal.
        if not finished and proc.poll() is None:
            _kill_process(proc)
        if thread.ident is not None:
            thread.join(_KILL_WAIT_SECONDS)
        if proc.stdout is not None and not thread.is_alive():
            proc.stdout.close()


def _git_path(output: str) -> str:
    """The one path in the output of a path command, exactly as Git reported it (EXE-DEV-006C).

    Git writes the path and one line end. Only that line end is removed: white space, including a space
    or a line end that belongs to the name, is kept. Output without the line end may have been cut short,
    and an empty path or a NUL byte is not a path. Each of these raises `GitError`.
    """
    ends = ("\r\n", "\n") if os.name == "nt" else ("\n",)  # Windows names cannot hold a CR
    for end in ends:
        if output.endswith(end):
            path = output[:-len(end)]
            break
    else:
        raise GitError("git reported an unterminated metadata path")
    if not path:
        raise GitError("git reported an empty metadata path")
    if "\0" in path:
        raise GitError("git reported a metadata path that holds a NUL byte")
    return path


def _real(path: str | Path) -> Path:
    return Path(os.path.realpath(path))


def _inside(path: Path, root: Path) -> bool:
    try:
        _real(path).relative_to(root)
        return True
    except ValueError:
        return False


def _read_gitfile_target(dotgit: Path) -> str:
    """The target named by a `.git` pointer file, exactly as Git reads it, using bounded memory.

    Git takes everything after `gitdir: ` and removes only trailing CR and LF. The same is done here, so
    that the target judged against the root is the target Git would follow: nothing is trimmed, cut or
    re-encoded. A file over `MAX_GITFILE_BYTES` is refused rather than read in part, and a target that
    still holds a line end or a NUL byte is refused.
    """
    with dotgit.open("rb") as handle:
        data = handle.read(MAX_GITFILE_BYTES + 1)
    if len(data) > MAX_GITFILE_BYTES:
        raise GitError(f".git pointer file is larger than {MAX_GITFILE_BYTES} bytes")
    if not data.startswith(_GITFILE_PREFIX):
        raise GitError("unrecognised .git pointer file")
    target = data[len(_GITFILE_PREFIX):].rstrip(b"\r\n")
    if not target or any(byte in target for byte in (b"\r", b"\n", b"\0")):
        raise GitError("unrecognised .git pointer file")
    try:
        return os.fsdecode(target)
    except UnicodeDecodeError as exc:
        raise GitError(".git pointer file names a path that cannot be decoded") from exc


def _metadata_location(dotgit: Path) -> Path:
    """Where the repository metadata lives, read without running Git.

    A `.git` directory is its own location. A `.git` file is a pointer
    (`gitdir: <path>`), used by linked worktrees and `--separate-git-dir`.
    """
    if dotgit.is_dir():
        return _real(dotgit)
    if dotgit.is_file():
        target = Path(_read_gitfile_target(dotgit))
        if not target.is_absolute():
            target = dotgit.parent / target
        return _real(target)
    raise GitError(".git is neither a directory nor a pointer file")


def _is_redirect(entry: os.DirEntry) -> bool:
    """True when the entry stands for another path: a symbolic link, or on Windows also a junction."""
    if os.name != "nt":
        return entry.is_symlink()
    info = entry.stat(follow_symlinks=False)
    # Other reparse points (cloud placeholders, deduplicated files) hold their own content.
    return bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and info.st_reparse_tag & _NAME_SURROGATE)


def _link_target(link: str) -> Path:
    """Where a link ends. A missing target is judged by where it points; anything else unresolved raises."""
    try:
        os.readlink(link)  # a redirection that cannot be read cannot be followed here either
        try:
            target = os.path.realpath(link, strict=True)
        except FileNotFoundError:
            target = os.path.realpath(link)
    except (OSError, ValueError) as exc:
        raise GitError("a link cannot be resolved") from exc
    if os.path.normcase(target) == os.path.normcase(link):
        raise GitError("a link cannot be resolved")
    return Path(target)


def _check_metadata_links(top: Path, root: Path) -> None:
    """Raise `GitError` unless every link under the metadata directory `top` ends inside `root`.

    Directories reached through an inside link are examined too. The walk is bounded and fails closed: an
    entry or directory that cannot be examined, or more than `MAX_METADATA_ENTRIES` entries, raises.
    """
    worktrees = top / "worktrees"
    pending = [top]
    seen: set[str] = set()
    examined = 0
    while pending:
        directory = pending.pop()
        key = os.path.normcase(str(directory))
        if key in seen:
            continue
        seen.add(key)
        try:
            with os.scandir(directory) as scan:
                for entry in scan:
                    examined += 1
                    if examined > MAX_METADATA_ENTRIES:
                        raise GitError(f"the Git metadata holds more than {MAX_METADATA_ENTRIES} entries")
                    if directory == top and entry.name in _UNREAD_METADATA:
                        continue
                    if _is_redirect(entry):
                        target = _link_target(entry.path)
                        if not _inside(target, root):
                            shown = os.path.relpath(entry.path, top).replace(os.sep, "/")
                            raise GitError(f"the link {shown!r} leads outside the project root")
                        if target.is_dir():
                            pending.append(target)
                    elif entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
        except OSError as exc:
            # No command here reads another worktree's entries, and the configuration audit lists them and
            # fails closed itself (TRC-023C). HEAD and branch stay readable; `status` is not run.
            if directory != worktrees and worktrees not in directory.parents:
                raise _access_failure("Git metadata", exc) from exc


def _is_traversed(entry: os.DirEntry) -> bool:
    """True when Git would read through the entry: a redirection other than a symbolic link (a junction)."""
    return _is_redirect(entry) and entry.stat(follow_symlinks=False).st_reparse_tag != stat.IO_REPARSE_TAG_SYMLINK


def _check_worktree_links(root: Path) -> None:
    """Raise `GitError` if `status` could be led outside `root` by a junction in the working tree.

    Every directory is examined, ignored ones included, except the root's own `.git`, which the metadata
    rules cover. The walk is bounded and fails closed: an entry or directory that cannot be examined, or more
    than `MAX_WORKTREE_ENTRIES` entries, raises.
    """
    pending = [root]
    seen: set[str] = set()
    examined = 0
    while pending:
        directory = pending.pop()
        key = os.path.normcase(str(directory))
        if key in seen:
            continue
        seen.add(key)
        try:
            with os.scandir(directory) as scan:
                for entry in scan:
                    examined += 1
                    if examined > MAX_WORKTREE_ENTRIES:
                        raise GitError(f"the working tree holds more than {MAX_WORKTREE_ENTRIES} entries")
                    if directory == root and os.path.normcase(entry.name) == ".git":
                        continue
                    if entry.is_dir(follow_symlinks=False) and not _is_redirect(entry):
                        pending.append(Path(entry.path))
                    elif _is_redirect(entry) and _is_traversed(entry):
                        target = _link_target(entry.path)
                        if not _inside(target, root):
                            shown = os.path.relpath(entry.path, root).replace(os.sep, "/")
                            raise GitError(f"the link {shown!r} leads outside the project root")
                        if target.is_dir():
                            pending.append(target)
        except OSError as exc:
            raise _access_failure("the working tree", exc) from exc


def _common_directory(git_dir: Path) -> Path:
    """The common directory named by `commondir`, read as Git reads it; `git_dir` itself without one."""
    pointer = git_dir / "commondir"
    if not _present(pointer, "the commondir file", follow_symlinks=True):
        return git_dir
    try:
        with pointer.open("rb") as handle:
            data = handle.read(MAX_GITFILE_BYTES + 1)
        target = data.rstrip(b"\r\n")
        if len(data) > MAX_GITFILE_BYTES or not target or any(b in target for b in (b"\r", b"\n", b"\0")):
            raise GitError("unrecognised commondir file")
        return _real(git_dir / os.fsdecode(target))
    except OSError as exc:
        raise _access_failure("the commondir file", exc) from exc
    except ValueError as exc:
        raise GitError("unrecognised commondir file") from exc


def _access_failure(what: str, exc: OSError) -> GitError:
    """A `GitError` for a filesystem access failure. Names what was being examined, not the path."""
    return GitError(f"cannot examine {what}: {exc.strerror or type(exc).__name__}")


def _present(path: Path, what: str, *, follow_symlinks: bool = False) -> bool:
    """True when `path` exists. False only when it is absent; any other failure raises `GitError`.

    `os.path.exists` and `os.path.lexists` return False for every OSError, so an unreadable location would be
    read as "not there". For an audit that is the wrong answer: a check that could not be made is not a pass.
    Only a missing path or a missing parent directory means absent.
    """
    probe = os.stat if follow_symlinks else os.lstat
    try:
        probe(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        raise _access_failure(what, exc) from exc
    return True


def blocking_local_config(root: Path, git_dir: Path, common_dir: Path) -> list[str]:
    """Return reasons the repository's configuration makes `status` unsafe to run.

    Reads config only. `--local` does not follow include directives, so an
    include is itself reported rather than followed. Per-worktree config is
    blocked two ways: an enabled `extensions.worktreeConfig`, and the presence of
    any `config.worktree` file. Either alone is enough to skip `status`.

    Raises `GitError` when the audit cannot be completed, including when a metadata location cannot be
    listed or examined (permission denied and other `OSError`). Only `OSError` is converted, and only
    around the filesystem calls below, so a programming error still propagates (TRC-023C).
    """
    text = _run_git(root, "local_config")
    reasons: set[str] = set()
    for entry in text.split("\0"):
        if not entry:
            continue
        head, _, value = entry.partition("\n")
        key = head.lower()
        if key == _WORKTREE_CONFIG_KEY:
            if value.strip().lower() not in _FALSEY:
                reasons.add("extensions.worktreeConfig enabled (per-worktree config is not audited)")
        elif key.startswith(_BLOCKING_PREFIXES) or key in _BLOCKING_KEYS:
            reasons.add(key)

    # Plain directory listing, not glob: brackets or stars in a real path must not hide a file.
    worktree_files = [git_dir / "config.worktree", common_dir / "config.worktree"]
    linked = common_dir / "worktrees"
    try:
        if linked.is_dir():
            worktree_files += [entry / "config.worktree" for entry in linked.iterdir() if entry.is_dir()]
    except OSError as exc:
        raise _access_failure("linked worktree metadata", exc) from exc
    if any(_present(p, "per-worktree config location") for p in worktree_files):
        reasons.add("config.worktree present (per-worktree config is not audited)")
    return sorted(reasons)


def _documented_status_pairs() -> frozenset[str]:
    """The two-character `XY` pairs that `git status --porcelain=v1` documents (git-status(1), SIF-DEV-002A R04).

        X          Y     Meaning
                  [AMD]  not updated
        M        [ MTD]  updated in index          T, A, R, C likewise
        D                deleted from index
        [ MTARC]    M T D  changed or deleted in the work tree; R and C: renamed or copied in the work tree
        DD AU UD UA DU AA UU   unmerged
        ??  untracked          !!  ignored (only with --ignored, which Exetav does not pass)

    Letters that are individually legitimate are not enough: `?M` is not a Git status, and a pair that Git
    cannot emit means the output is not what this parser understands, so it is rejected (fail closed).
    """
    pairs = {x + y for x in "MTARC" for y in " MTD"}          # change in the index, optionally also in the work tree
    pairs.add("D ")                                            # deleted from the index
    pairs |= {" M", " T", " D", " A"}                          # work tree only (` A` is intent-to-add)
    pairs |= {x + y for x in " MTARC" for y in "RC"}           # renamed or copied in the work tree
    pairs |= {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}        # unmerged
    pairs |= {"??", "!!"}                                      # untracked, ignored
    return frozenset(pairs)


_STATUS_PAIRS = _documented_status_pairs()


def _parse_status_z(data: bytes | str) -> list[ChangedFile]:
    """Parse `git status --porcelain=v1 -z` output exactly (SIF-B17).

    Record format: `XY <path> NUL`. When X or Y is `R` (rename) or `C` (copy) the record is
    `XY <destination> NUL <origin> NUL`: the DESTINATION comes first. This is the opposite order of
    `git diff --name-status -z`, and the origin is a separate NUL-terminated field, not text after ` -> `.
    Names are never quoted, never unescaped and never altered: a literal ` -> `, a backslash, a tab, a
    newline, a quote or any non-ASCII character is part of the name. Backslashes are NOT turned into `/`
    (Git itself writes `/`, and a backslash on POSIX is an ordinary name character).

    `data` is the raw bytes, or text decoded with `surrogateescape` (what `_run_git` returns for `status`).
    A byte that is not valid UTF-8 stays a lone surrogate, so the original bytes can always be recovered and
    no valid-looking replacement name is invented.

    Fails closed: output that is not a whole number of well-formed records (no final NUL, a record that is
    too short or carries a status pair Git does not document, such as `?M`; a rename without its origin field) raises `GitError`. A
    truncated or corrupt listing must never read as a clean tree or as a shorter list. Empty output is a
    clean tree. The result is sorted by (path, status) for deterministic reports.
    """
    text = data.decode("utf-8", errors="surrogateescape") if isinstance(data, (bytes, bytearray)) else data
    if not text:
        return []
    if not text.endswith("\0"):
        raise GitError("status output is truncated (no final NUL terminator)")
    fields = text[:-1].split("\0")
    files: list[ChangedFile] = []
    index = 0
    while index < len(fields):
        record = fields[index]
        index += 1
        if len(record) < 4 or record[2] != " " or record[:2] not in _STATUS_PAIRS:
            raise GitError("status output is malformed (unrecognised record)")
        code, path = record[:2], record[3:]
        origin: str | None = None
        if "R" in code or "C" in code:
            if index >= len(fields) or not fields[index]:
                raise GitError("status output is malformed (rename or copy record without an origin path)")
            origin = fields[index]
            index += 1
        files.append(ChangedFile(status=code, path=path, origin=origin))
    files.sort(key=lambda f: (f.path, f.status))
    return files


def _is_lossless_escape(text: str) -> bool:
    """True when `text` contains a byte that was not valid UTF-8 (kept as a lone surrogate by `surrogateescape`)."""
    return any("\udc80" <= ch <= "\udcff" for ch in text)


def inspect_repository(project_root: Path, *, allow_external_git_metadata: bool = False) -> RepoState:
    """Inspect the Git repository at `project_root` inside the trust boundary.

    Never raises for a non-repository. Returns `RepoState` with `is_repo`,
    `blocked_reason` and `status_skip_reason` set where the boundary applies.
    """
    root = _real(project_root)
    state = RepoState(is_repo=False)

    # 1. The root must hold its own .git. No Git is executed for this check.
    dotgit = root / ".git"
    if not os.path.lexists(dotgit):
        state.notes.append("project root has no .git of its own; enclosing repositories are not used")
        return state
    try:
        # Judged before it is opened or followed: `.git` may itself be a link (EXE-DEV-006G).
        entry = _real(dotgit)
        if not allow_external_git_metadata and not _inside(entry, root):
            state.is_repo = True
            state.root = str(root)
            state.blocked_reason = (f"Git metadata lies outside the project root ({entry}); "
                                    "approve it with --allow-external-git-metadata")
            return state
        metadata = _metadata_location(dotgit)
    except (GitError, OSError, ValueError) as exc:
        state.is_repo = True
        state.root = str(root)
        state.blocked_reason = f"Git metadata could not be located safely: {exc}"
        return state
    state.is_repo = True
    state.root = str(root)
    if not _inside(metadata, root) and not allow_external_git_metadata:
        state.blocked_reason = (f"Git metadata lies outside the project root ({metadata}); "
                                "approve it with --allow-external-git-metadata")
        return state

    # Links inside the metadata are followed by Git, so they are judged before it runs (EXE-DEV-006E).
    if not allow_external_git_metadata:
        try:
            if _present(metadata, "Git metadata", follow_symlinks=True) and metadata.is_dir():
                # The git directory first: that also covers a `commondir` that is itself a link.
                _check_metadata_links(metadata, root)
                common = _common_directory(metadata)
                if not _inside(common, root):
                    state.git_dir, state.common_dir = str(metadata), str(common)
                    state.blocked_reason = (f"common directory lies outside the project root ({common}); "
                                            "approve it with --allow-external-git-metadata")
                    return state
                if common != metadata and common.is_dir():
                    _check_metadata_links(common, root)
        except GitError as exc:
            state.blocked_reason = (f"Git metadata could not be confirmed inside the project root: {exc}; "
                                    "approve external metadata with --allow-external-git-metadata")
            return state

    # 2. Discovery is confined to this root by GIT_CEILING_DIRECTORIES.
    try:
        toplevel_output = _run_git(root, "toplevel")
    except GitError as exc:
        state.is_repo = False
        state.root = None
        state.notes.append(f"not inspectable as a Git repository: {exc}")
        return state
    try:
        toplevel = _git_path(toplevel_output)
    except GitError as exc:
        state.blocked_reason = (f"Git metadata locations could not be confirmed ({exc}); "
                                "no further repository inspection was run")
        return state
    state.root = str(Path(toplevel))
    if _real(toplevel) != root:
        return state  # preflight reports the root mismatch and skips revision checks

    # 3. Confirm the metadata locations Git itself reports. If Git cannot report them the boundary
    #    cannot be confirmed, so inspection stops here exactly as for a boundary violation (TRC-022C).
    #    Only `GitError` (an expected command failure) is caught; anything else is a bug and propagates.
    try:
        git_dir_raw = _git_path(_run_git(root, "absolute_git_dir"))
        common_raw = _git_path(_run_git(root, "git_common_dir"))
    except GitError as exc:
        state.blocked_reason = (f"Git metadata locations could not be confirmed ({exc}); "
                                "no further repository inspection was run")
        return state
    git_dir = _real(git_dir_raw)
    common_dir = _real(root / common_raw if not Path(common_raw).is_absolute() else common_raw)
    state.git_dir, state.common_dir = str(git_dir), str(common_dir)
    for label, path in (("git directory", git_dir), ("common directory", common_dir)):
        if not _inside(path, root) and not allow_external_git_metadata:
            state.blocked_reason = (f"{label} lies outside the project root ({path}); "
                                    "approve it with --allow-external-git-metadata")
            return state
    alternates = common_dir / "objects" / "info" / "alternates"
    try:
        has_alternates = _present(alternates, "object alternates", follow_symlinks=True)
    except GitError as exc:
        # The location could not be examined, so the boundary cannot be confirmed (TRC-023C).
        state.blocked_reason = (f"object alternates could not be examined ({exc}); "
                                "no further repository inspection was run")
        return state
    if has_alternates and not allow_external_git_metadata:
        state.blocked_reason = ("object alternates may read objects from outside the project root; "
                                "approve it with --allow-external-git-metadata")
        return state

    # 4. Revision metadata: read-only.
    try:
        state.head = _run_git(root, "head").strip()
    except GitError as exc:
        state.notes.append(f"HEAD could not be resolved (no commits?): {exc}")
    try:
        ref = _git_path(_run_git(root, "branch"))
    except GitError:
        ref = ""
    if ref.startswith("refs/heads/") and len(ref) > len("refs/heads/"):
        state.branch = ref[len("refs/heads/"):]
    else:
        state.notes.append("HEAD is detached or branch could not be read")

    # 5. Configuration audit, before any command that could run a filter.
    try:
        blocked = blocking_local_config(root, git_dir, common_dir)
    except GitError as exc:
        state.status_skip_reason = f"local config could not be audited: {exc}"
        state.notes.append(f"working-tree status not inspected: {state.status_skip_reason}")
        return state
    if blocked:
        state.status_skip_reason = "repository config defines " + ", ".join(blocked)
        state.notes.append(f"working-tree status not inspected: {state.status_skip_reason}")
        return state

    # 6. Working-tree status, only after every check above has passed, and only if Git cannot be led outside.
    if _CHECK_WORKTREE:
        try:
            _check_worktree_links(root)
        except GitError as exc:
            state.status_skip_reason = f"the working tree could not be confirmed inside the project root: {exc}"
            state.notes.append(f"working-tree status not inspected: {state.status_skip_reason}")
            return state
    try:
        files = _parse_status_z(_run_git(root, "status"))
    except GitError as exc:
        state.notes.append(f"working-tree status unavailable: {exc}")
        return state
    state.status_inspected = True
    state.dirty = bool(files)
    undecodable = sum(1 for f in files if _is_lossless_escape(f.path) or (f.origin and _is_lossless_escape(f.origin)))
    if undecodable:
        state.notes.append(f"{undecodable} changed path(s) are not valid UTF-8; the undecodable bytes are shown "
                           "as escapes such as \\udcff, not replaced")
    if len(files) > MAX_CHANGED_FILES_REPORTED:
        state.changed_files_truncated = True
        files = files[:MAX_CHANGED_FILES_REPORTED]
    state.changed_files = files
    return state
