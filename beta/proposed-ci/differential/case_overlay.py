"""A deterministic simulation of a case-insensitive file system for the differential harness (SIF-DEV-005 R08).

Why. The B18 rule ("a wrong-case reference is no longer verified") can change an outcome only where the operating
system resolves `Docs/Plan.md` to the file stored as `docs/plan.md`: Windows and default macOS volumes. On a
case-sensitive file system (Linux) that reference does not exist, v0.2.0 and the new source both report it stale (since
EXE-DEV-001 the new source adds its lookup sentence, declared as E01), and a defect that makes the exact-case check accept everything cannot be seen. The first
hosted run showed this: the harness self-test `test_wrong_case_directory_component_becoming_verified_is_caught`
failed on all three Ubuntu jobs.

What. `install()` replaces `os.stat`, `os.lstat` and (for reading only) `open` in the current process. A lookup that the real file system answers
is unchanged. A lookup that fails with "not found" is retried component by component: where exactly one entry of the
parent directory differs from the spelled component only by letter case (`str.casefold`), that entry is used. This is
what a case-insensitive but case-preserving file system does for the calls the product makes (`exists`, `is_file`,
`is_dir`, `realpath`, `stat`, opening a file to read it). Opening for writing is never redirected. A directory reached through a wrong-case spelling can be listed (`os.scandir`, `os.listdir`), but
the names inside a listing are never altered, so the product still sees the real, stored spellings and the exact-case
check has something to compare against. An ambiguous name (two candidates) stays
"not found".

Scope. The overlay is used only by the harness, only when asked (`differential.py --case-overlay`), and only in the
child processes that run the products. Both v0.2.0 and the new source run under the same overlay. It is a simulation:
it proves that the comparator and the B18 rules behave as designed when resolution is case-insensitive, not that any
real file system does so.
"""
from __future__ import annotations

import builtins
import io
import os
from typing import Callable, Iterable


def resolve_case_insensitively(path: str, *, exists: Callable[[str], bool],
                               listdir: Callable[[str], Iterable[str]]) -> str | None:
    """The stored spelling of `path` if it resolves under case-insensitive rules, else None.

    `exists` and `listdir` are injected so the logic is testable without a file system. `path` must be absolute.
    """
    if not os.path.isabs(path):
        return None
    drive, rest = os.path.splitdrive(path)
    parts = [p for p in rest.replace("\\", "/").split("/") if p]
    current = drive + os.sep
    for index, part in enumerate(parts):
        direct = os.path.join(current, part)
        if exists(direct):
            current = direct
            continue
        try:
            names = list(listdir(current))
        except OSError:
            return None
        matches = [n for n in names if n != part and n.casefold() == part.casefold()]
        if len(matches) != 1:
            return None  # none, or ambiguous: stays "not found"
        current = os.path.join(current, matches[0])
    return current


_installed = False
_originals: dict[str, Callable] = {}
_BOOL_FUNCTIONS = ("exists", "lexists", "isfile", "isdir", "islink")


def _read_only(mode: str) -> bool:
    return not any(flag in mode for flag in "wax+")


def install() -> None:
    """Patch `os.stat` and `os.lstat` for this process. Idempotent."""
    global _installed
    if _installed:
        return
    real_stat, real_lstat, real_scandir, real_open = os.stat, os.lstat, os.scandir, io.open
    _originals.update(stat=real_stat, lstat=real_lstat, open=real_open)

    def _exists(candidate: str) -> bool:
        try:
            real_lstat(candidate)
            return True
        except OSError:
            return False

    def _listdir(directory: str) -> list[str]:
        with real_scandir(directory) as scan:
            return [entry.name for entry in scan]

    def _wrap(real: Callable) -> Callable:
        def patched(path, *args, **kwargs):
            try:
                return real(path, *args, **kwargs)
            except FileNotFoundError:
                if isinstance(path, int):
                    raise
                text = os.fspath(path)
                if isinstance(text, bytes):
                    raise
                found = resolve_case_insensitively(text, exists=_exists, listdir=_listdir)
                if found is None:
                    raise
                return real(found, *args, **kwargs)
        return patched

    def patched_open(file, mode="r", *args, **kwargs):
        try:
            return real_open(file, mode, *args, **kwargs)
        except FileNotFoundError:
            if not isinstance(file, (str, os.PathLike)) or not _read_only(mode):
                raise
            text = os.fspath(file)
            found = resolve_case_insensitively(text, exists=_exists, listdir=_listdir) if isinstance(text, str) else None
            if found is None:
                raise
            return real_open(found, mode, *args, **kwargs)

    def _wrap_bool(real: Callable) -> Callable:
        # Python on Windows answers os.path.exists/isfile/isdir from C helpers that never call os.stat.
        def patched(path):
            if real(path):
                return True
            if not isinstance(path, (str, os.PathLike)):
                return False
            text = os.fspath(path)
            found = resolve_case_insensitively(text, exists=_exists, listdir=_listdir) if isinstance(text, str) else None
            return bool(found is not None and real(found))
        return patched

    for name in _BOOL_FUNCTIONS:
        _originals["path." + name] = getattr(os.path, name)
        setattr(os.path, name, _wrap_bool(getattr(os.path, name)))
    def _wrap_listing(real: Callable) -> Callable:
        # Listing a directory reached through a wrong-case spelling works on a case-insensitive file system. The names
        # INSIDE the listing are the stored spellings, which is what the exact-case check compares against.
        def patched(path="."):
            try:
                return real(path)
            except FileNotFoundError:
                if not isinstance(path, (str, os.PathLike)):
                    raise
                text = os.fspath(path)
                found = resolve_case_insensitively(text, exists=_exists, listdir=_listdir) if isinstance(text, str) else None
                if found is None:
                    raise
                return real(found)
        return patched

    _originals["scandir"], _originals["listdir"] = real_scandir, os.listdir
    os.scandir = _wrap_listing(real_scandir)  # type: ignore[assignment]
    os.listdir = _wrap_listing(os.listdir)  # type: ignore[assignment]
    os.stat = _wrap(real_stat)  # type: ignore[assignment]
    os.lstat = _wrap(real_lstat)  # type: ignore[assignment]
    io.open = patched_open  # type: ignore[assignment]
    builtins.open = patched_open  # type: ignore[assignment]
    _installed = True


def uninstall() -> None:
    """Restore the real functions (used by the tests of this module)."""
    global _installed
    if _installed:
        os.stat, os.lstat = _originals["stat"], _originals["lstat"]
        io.open = builtins.open = _originals["open"]  # type: ignore[assignment]
        os.scandir, os.listdir = _originals["scandir"], _originals["listdir"]
        for name in _BOOL_FUNCTIONS:
            setattr(os.path, name, _originals["path." + name])
        _installed = False
