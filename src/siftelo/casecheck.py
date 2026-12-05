"""Portable exact-case verification of referenced paths (SIF-B18).

Problem. On a case-insensitive file system (Windows, default macOS) a reference spelled `Docs/Log.txt`
resolves to the file stored as `docs/log.txt`. The same handoff is stale on a case-sensitive checkout (Linux).
A reference that verifies only because the file system ignores letter case must not verify as though its
spelling were portable.

Method. The lexical components of the reference are compared with the real directory entries *before*
resolution loses their spelling. For every component, in order, inside the already-approved root, the
directory is listed (bounded and cached) and:

* an entry equals the spelled name: exact;
* no entry equals it, exactly one entry differs from it only by letter case (`str.casefold` equality), and the
  operating system confirms that both names are the same object: a positively established case mismatch
  (outcome `mismatch`);
* anything else (several candidates, a name that resolves without being any entry, such as a Unicode
  normalization alias, a Windows short name or a trailing-dot alias; no listing; a limit reached):
  `uncertain` or `unreadable`.

Exactness is proved only by a directory entry that equals the spelled component. It is never inferred from the
absence of anything. An earlier draft (SIF-DEV-002) skipped the listing when an ASCII-letter-toggled variant of
the name did not exist; SIF-DEV-002A removed that shortcut because the absence of one case variant does not prove
that the spelling is the directory entry: a file system that is case-sensitive but insensitive to Unicode
normalization resolves the decomposed spelling of a name to the entry stored in composed form, and a short name
resolves to a long one, although no toggled variant exists. The price is one directory listing per directory,
which the cache and the bounds below keep small; a directory that cannot be listed, or is too large to list, is
`uncertain` on every file system, including case-sensitive ones.

Outcomes never turn an uncertain result into a verified one. The caller maps `exact` to the unchanged
behaviour, `mismatch` to `stale`, and `uncertain` / `unreadable` to `unknown`.

Case folding and Unicode normalization are used for one purpose only: to name a candidate that the operating
system then has to confirm. Neither is used to decide that a spelling is correct, and names are never
normalized before comparison.

Work bounds (explicit, deterministic, shared by one preflight run through one `CaseVerifier`):

* `MAX_COMPONENTS`          path components per reference
* `MAX_DIRECTORY_ENTRIES`   entries read from one directory (larger directories are `uncertain`)
* `MAX_TOTAL_ENTRIES`       entries read across the whole run
* `MAX_DIRECTORY_SCANS`     directories listed across the whole run

Listings are cached, so many references into one directory cost one listing. When a bound is reached the
remaining checks that need that work are `uncertain` ("work limit reached"); the run never fails.

Read-only. No file is opened or written; only directory entries and `stat` identities are read, inside the
root that `paths.resolve_within` has already approved.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Protocol, Sequence

MAX_COMPONENTS = 64
MAX_DIRECTORY_ENTRIES = 50_000
MAX_TOTAL_ENTRIES = 250_000
MAX_DIRECTORY_SCANS = 1_000

EXACT = "exact"
MISMATCH = "mismatch"
UNCERTAIN = "uncertain"
UNREADABLE = "unreadable"


class FileSystemView(Protocol):
    """The only file-system operations this module performs (a listing and an identity check). Tests inject a fake."""

    def entries(self, directory: Path) -> Iterator[str]:
        """Yield the entry names of `directory`. May raise `OSError`."""

    def same_object(self, first: Path, second: Path) -> bool | None:
        """True or False when the two names are known to be the same or different objects; None when unknown."""


class OsFileSystem:
    """The real file system."""

    def entries(self, directory: Path) -> Iterator[str]:
        with os.scandir(directory) as scan:
            for entry in scan:
                yield entry.name

    def same_object(self, first: Path, second: Path) -> bool | None:
        try:
            a, b = os.stat(first), os.stat(second)
        except OSError:
            return None
        if not a.st_ino or not b.st_ino:  # a file system without stable identifiers cannot confirm anything
            return None
        return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


@dataclass(frozen=True)
class CaseResult:
    outcome: str  # EXACT | MISMATCH | UNCERTAIN | UNREADABLE
    actual: str | None = None  # MISMATCH: the on-disk spelling, joined with "/"
    reason: str | None = None  # UNCERTAIN and UNREADABLE: why the spelling could not be confirmed
    error: OSError | None = None  # UNREADABLE: the access failure


@dataclass
class _Listing:
    names: frozenset[str] | None  # None: could not be listed
    by_fold: dict[str, list[str]] = field(default_factory=dict)
    reason: str | None = None
    error: OSError | None = None


class CaseVerifier:
    """Verifies path spelling against real directory entries, within shared work bounds."""

    def __init__(self, root: Path, *, filesystem: FileSystemView | None = None,
                 max_components: int | None = None, max_directory_entries: int | None = None,
                 max_total_entries: int | None = None, max_directory_scans: int | None = None) -> None:
        self.root = Path(os.path.realpath(root))
        self.fs: FileSystemView = filesystem if filesystem is not None else OsFileSystem()
        # Module constants are read at call time, so tests and callers can tighten them.
        self.max_components = MAX_COMPONENTS if max_components is None else max_components
        self.max_directory_entries = MAX_DIRECTORY_ENTRIES if max_directory_entries is None else max_directory_entries
        self.entries_left = MAX_TOTAL_ENTRIES if max_total_entries is None else max_total_entries
        self.scans_left = MAX_DIRECTORY_SCANS if max_directory_scans is None else max_directory_scans
        self._cache: dict[Path, _Listing] = {}
        self.scans_done = 0

    # ------------------------------------------------------------------ public

    def verify(self, parts: Sequence[str], *, trusted_prefix: int = 0) -> CaseResult:
        """Compare each spelled component of an existing path with the entries on disk.

        `trusted_prefix` leading components are walked but not compared. It is used for the directory that
        holds the handoff itself, whose spelling comes from the command line, not from the handoff's content.
        """
        parts = [p for p in parts if p not in ("", ".")]
        if not parts:
            return CaseResult(EXACT)
        if len(parts) > self.max_components:
            return CaseResult(UNCERTAIN, reason=f"path has more than {self.max_components} components")
        current = self.root
        actual: list[str] = []
        mismatch = False
        blocked: CaseResult | None = None
        for position, part in enumerate(parts):
            if position < trusted_prefix:
                actual.append(part)
                current = current / part
                continue
            step = self._component(current, part)
            if step.outcome == EXACT:
                actual.append(part)
                current = current / part
            elif step.outcome == MISMATCH:
                mismatch = True
                actual.append(step.actual or part)
                current = current / (step.actual or part)
            else:
                blocked = step
                actual.extend(parts[len(actual):])
                break
        if mismatch:
            return CaseResult(MISMATCH, actual="/".join(actual))
        return blocked if blocked is not None else CaseResult(EXACT)

    # ----------------------------------------------------------------- private

    def _component(self, directory: Path, part: str) -> CaseResult:
        listing = self._listing(directory)
        if listing.names is None:
            if listing.error is not None:
                return CaseResult(UNREADABLE, error=listing.error)
            return CaseResult(UNCERTAIN, reason=listing.reason or "directory could not be listed")
        if part in listing.names:
            return CaseResult(EXACT)
        candidates = [name for name in listing.by_fold.get(part.casefold(), []) if name != part]
        if len(candidates) > 1:
            return CaseResult(UNCERTAIN, reason="several entries differ from the spelling only by letter case")
        if not candidates:
            return CaseResult(UNCERTAIN, reason="the name resolves but matches no directory entry exactly "
                                                "(for example a Unicode-normalization or short-name alias)")
        same = self.fs.same_object(directory / part, directory / candidates[0])
        if same is True:
            return CaseResult(MISMATCH, actual=candidates[0])
        return CaseResult(UNCERTAIN, reason="the file system did not confirm that the differently cased entry "
                                            "is the same file")

    def _listing(self, directory: Path) -> _Listing:
        cached = self._cache.get(directory)
        if cached is not None:
            return cached
        if self.scans_left <= 0:
            return _Listing(None, reason="work limit reached (directory listings)")
        self.scans_left -= 1
        self.scans_done += 1
        names: list[str] = []
        listing: _Listing
        try:
            for name in self.fs.entries(directory):
                if len(names) >= self.max_directory_entries:
                    listing = _Listing(None, reason=f"directory has more than {self.max_directory_entries} entries")
                    break
                if self.entries_left <= 0:
                    # Not cached: a later run with budget could succeed, but within this run it cannot.
                    return _Listing(None, reason="work limit reached (directory entries)")
                self.entries_left -= 1
                names.append(name)
            else:
                by_fold: dict[str, list[str]] = {}
                for name in names:
                    by_fold.setdefault(name.casefold(), []).append(name)
                listing = _Listing(frozenset(names), by_fold)
        except OSError as exc:
            listing = _Listing(None, error=exc)
        self._cache[directory] = listing
        return listing
