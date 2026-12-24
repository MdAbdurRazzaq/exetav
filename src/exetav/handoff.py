"""Conservative parser for Markdown handoff documents.

The parser extracts only *explicit* markers. It never infers test outcomes
from prose. Recognised markers:

* Metadata lines (case-insensitive), e.g. ``Branch: main`` / ``HEAD: 3f2a...``
  or ``Commit: 3f2a...``. Only hex strings of 7-40 characters are accepted as revisions.
  ``HEAD:``, ``Commit:`` and ``SHA:`` are current-revision assertions. Every one is
  recorded in ``HandoffDocument.revisions`` and checked on its own; none is dropped
  because another came first (TRC-022E). Every ``Branch:`` line is likewise recorded in
  ``HandoffDocument.branches`` and each distinct value is checked on its own (TRC-023C).
  Other wording, such as ``Previous HEAD:`` or a SHA in narrative, is not an assertion
  and is never inferred to be one.

  The exact grammar of a metadata line (TRC-024A) is, from the start of the line::

      line     = { ">" [space] }  [ bullet ]  key-part  value  [ anything ]
      bullet   = ( "-" | "+" | digits ( "." | ")" ) ) { space | tab }  |  "*" ( space | tab )+
      key-part = key ":"  |  "**" key ":" "**"  |  "**" key "**" ":"      ("__" may replace "**")
      key      = Branch | HEAD | Commit | SHA                              (any letter case)
      value    = plain | "'" plain "'" | '"' plain '"' | "`" code "`"

  where ``plain`` is the first run of characters up to a space or backtick (surrounding quotes
  are removed) and ``code`` is the text of one single-backtick inline-code span (spaces around
  it are removed). A ``Branch`` value is compared exactly (EXE-DEV-006F): there ``plain`` ends
  only at a space or tab, and only a matching pair of surrounding quotes is removed. Anything after the value, such as ``(current)``, is not read. Nothing else
  is a metadata line: not a key in the middle of a sentence, not ``Previous HEAD:``, not a
  key in a fenced or indented code block. This is not a Markdown parser; italic, bold around
  the whole line, or double-backtick code are not understood.

  A line that this grammar recognises is never dropped silently. A recognised key whose value
  is empty, whose backtick span is unterminated or opened with two backticks, or (for a
  revision) is not hex, produces one warning, which preflight reports as ``unknown`` (exit 3
  unless something is contradicted). A line that begins with a key wrapped in emphasis the
  grammar does not read, such as ``**Branch: main**`` or ``*Branch:* main``, produces one
  warning that it was not read, instead of vanishing.
* Relative Markdown links ``[label](relative/path)`` and backticked paths in
  an ``## Evidence`` section. Absolute URLs and anchors are ignored. A trailing position
  (``:42``, ``:10-20``, ``:3:7``, ``#L5``) is removed before the path is checked, and the finding
  says it was not checked (EXE-DEV-010, ``classify_reference``).
* Lines starting with ``Pending approval:`` are recorded as pending approvals.
* Lines starting with ``Blocked:`` or ``Blocker:`` (optionally after a list
  bullet, an ordered marker or a blockquote marker, with a non-empty reason) are
  recorded as author-reported blockers. Matching is case-sensitive and anchored
  to the start of the line, so prose such as "the release was blocked by CI" is
  never a blocker. Headings are not markers. Blockers are never treated as
  resolved or verified.
* A task-list item (``- [ ]``, ``1. [ ]``) carrying one of those markers is
  read the same way: unchecked means unresolved.
* A checked task (``- [x]`` or ``- [X]``) carrying a marker is not an active
  blocker or pending approval. It is recorded as a checked item, so the report
  can surface it for review. A checked item is not treated as resolved.
* Lines that claim tests passed are recorded as *claims*. They are never
  treated as verified; the checker reports them as ``agent_reported``.

Code is not prose. Before any extraction, every line is classified (see
``_scan_blocks``) as blank, text, fence or indented code. Only text lines are
read, so a marker, a heading, a link or a recorded value inside a fenced block
or a four-space-indented code block is an example and is ignored. This holds
inside blockquotes too: a fence inside ``>`` is code for its own quote. A fence
that is never closed hides the lines after it, and the parser then records a
warning.

Line endings follow Markdown: a line ends at LF, CR or CRLF only. Other Unicode
separators are ordinary characters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_HANDOFF_BYTES = 1024 * 1024
MAX_REFERENCES = 500

# Optional container prefixes that a renderer shows as a list item or a blockquote.
_CONTAINER = r"^[ \t]*(?:>[ \t]*)*"
# An optional list marker and, for blockers, an optional task checkbox after it.
_BLOCKER_ITEM = r"(?:(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[(?P<box>[ xX])\][ \t]+)?)?"
_APPROVAL_ITEM = r"(?:(?:[-*+]|\d{1,9}[.)])\s*(?:\[(?P<box>[ xX])\]\s+)?)?"
# `*` needs a gap after it: `*Branch:* x` is emphasis, not a bullet. `-`, `+` and numbers keep the lenient reading
# of earlier releases, so `-Branch: x` is still read.
_LIST_MARK = r"(?:(?:[-+]|\d{1,9}[.)])[ \t]*|\*[ \t]+)?"
# A metadata line: key (optionally bold, with the colon inside or outside the emphasis), then the rest of the
# line, which `_metadata_value` reads. `(?![*_])` keeps `***Branch:*** x` (bold italic) from being read as the
# value `*`; it falls through to `_META_NEAR_RE` and is named in a warning instead.
_META_RE = re.compile(_CONTAINER + _LIST_MARK + r"(?P<bold>\*\*|__)?(?P<key>branch|head|commit|sha)"
                      r"(?(bold)(?:\s*:\s*(?P=bold)|(?P=bold)\s*:)|\s*:)(?![*_])(?P<rest>.*)", re.I)
# A line that opens with a key wrapped in some emphasis, whether or not `_META_RE` reads it. Used only to name
# a line that `_META_RE` does not read, so it never vanishes without a trace.
_META_NEAR_RE = re.compile(_CONTAINER + _LIST_MARK + r"[*_`~'\"]*(?:branch|head|commit|sha)[*_`~'\"]*\s*:", re.I)
_CODE_VALUE_RE = re.compile(r"`(?!`)(?P<code>[^`]*)`")
_PLAIN_VALUE_RE = re.compile(r"[^\s`]+")
_PLAIN_NAME_RE = re.compile(r"[^ \t\f\v]+")
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$", re.I)
# A Markdown link: `(destination)` or `(<destination>)`, then an optional title in quotes or parentheses. The plain
# destination form is unchanged; `<...>` may hold spaces. This is not a Markdown parser: no escapes, no line breaks.
_LINK_RE = re.compile(r"\[(?P<label>[^\]]*+)\]\((?:<(?P<angle>[^<>]*+)>|(?P<target>[^)\s]++))"
                      r"""(?:[ \t]++(?:"[^"]*+"|'[^']*+'|\([^()]*+\)))?+[ \t]*+\)""")
# EXE-DEV-010: a position at the end of a reference: `:N`, `:N-M`, `:N:C`, `#LN`, `#LNCn-LMCm`. ASCII digits only.
_COUNT = r"[1-9][0-9]{0,6}"
_POSITION_RE = re.compile(
    rf"(?::(?P<line>{_COUNT})(?:(?P<sep>[-:])(?P<second>{_COUNT}))?"
    rf"|#L(?P<start>{_COUNT})(?:C(?P<column>{_COUNT}))?(?:-L?(?P<end>{_COUNT})(?:C(?P<endcolumn>{_COUNT}))?)?)\Z")
_DRIVE_RE = re.compile(r"[A-Za-z]:")
# Without a slash or a dot, `name:3` also reads as a URI (`tel:5551234`) or a host and port (`localhost:8080`).
_NOT_FILE_NAMES = frozenset({"about", "data", "doi", "fax", "geo", "isbn", "localhost", "magnet", "mailto", "news",
                             "nntp", "sip", "sips", "skype", "sms", "tel", "urn", "xmpp"})
# Usual file names with no extension: reported even when no such file is found.
_CONVENTIONAL_NAMES = frozenset({"authors", "brewfile", "changelog", "codeowners", "containerfile", "contributing",
                                 "copying", "dockerfile", "gemfile", "gnumakefile", "jenkinsfile", "justfile",
                                 "licence", "license", "makefile", "notice", "procfile", "rakefile", "readme",
                                 "vagrantfile"})
_CODE_PATH_RE = re.compile(r"`(?P<path>[^`\s]+)`")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(?P<title>.+?)\s*$")
_APPROVAL_RE = re.compile(_CONTAINER + _APPROVAL_ITEM + r"Pending approval\s*:\s*"
                          r"(?P<text>.+?)\s*$", re.I)
# Deliberately narrow: exact, capitalised markers at the start of a line, with a non-empty reason.
_BLOCKER_RE = re.compile(_CONTAINER + _BLOCKER_ITEM + r"(?:Blocked|Blocker):\s*"
                         r"(?P<text>\S.*?)\s*$")
# A fence opens with three or more backticks or tildes and closes with the same character,
# at least as many of them, and nothing else on the line (CommonMark rules, simplified).
# Only spaces and tabs count as indentation; other Unicode spaces are text.
_FENCE_RE = re.compile(r"^[ \t]*(?P<run>`{3,}|~{3,})(?P<info>.*)$")
# A list item: optional leading spaces, a bullet or ordered marker, then a gap and the content.
_LIST_ITEM_RE = re.compile(r"^(?P<lead>[ \t]*)(?P<marker>[-*+]|\d{1,9}[.)])(?P<gap>[ \t]*)(?P<rest>.*)$")
_THEMATIC_BREAK_RE = re.compile(r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
# One level of blockquote marker: up to three spaces, ">", and one optional space.
_QUOTE_MARK_RE = re.compile(r"^[ \t]{0,3}>[ \t]?")
_TEST_CLAIM_RE = re.compile(
    r"\b(tests?|test suite|specs?|checks?|ci)\b[^.\n]{0,40}\b(pass(ed|ing)?|green|succeeded|all good)\b"
    r"|\ball tests (pass|passed)\b",
    re.I,
)
_PUBLICATION_RE = re.compile(r"\b(publish|publication|push|release|post)\w*\b", re.I)
# Markdown line endings: LF, CR or CRLF. Nothing else ends a line.
_LINE_END_RE = re.compile(r"\r\n|\r|\n")

# Line kinds produced by _scan_blocks. Only TEXT lines are read for content.
BLANK = "blank"
TEXT = "text"
FENCE = "fence"
CODE = "code"


@dataclass
class Reference:
    kind: str  # "link" | "evidence_path"
    target: str
    line: int

    position: str = ""  # EXE-DEV-010: the removed `:42` or `#L5` suffix; `target` never holds it
    form: str = "plain"  # see classify_reference


@dataclass
class TestClaim:
    line: int
    text: str


@dataclass
class PendingApproval:
    line: int
    text: str


@dataclass
class Blocker:
    line: int
    text: str  # the author's own words, never interpreted


@dataclass
class CheckedItem:
    """A checked task carrying a marker. Recorded for review; never active, never resolved."""

    line: int
    kind: str  # "blocker" | "approval"
    text: str


@dataclass
class RevisionAssertion:
    """One explicit current-revision assertion (`HEAD:`, `Commit:` or `SHA:`) with a valid hex value."""

    key: str  # "head" | "commit" | "sha"
    value: str  # lower-case hex, 7 to 40 characters
    line: int


@dataclass
class BranchAssertion:
    """One explicit `Branch:` assertion. The value is compared exactly: Git branch names are case-sensitive."""

    value: str
    line: int


@dataclass
class HandoffDocument:
    path_label: str
    branch: str | None = None  # first accepted Branch: value; informational, preflight uses `branches`
    branch_line: int | None = None  # line of that first value
    branches: list[BranchAssertion] = field(default_factory=list)  # every Branch: assertion, file order
    lossy: bool = False  # some bytes were not UTF-8 and were replaced with U+FFFD
    head: str | None = None  # first accepted revision value; informational, preflight uses `revisions`
    head_line: int | None = None  # line of that first value
    revisions: list[RevisionAssertion] = field(default_factory=list)  # every valid assertion, file order
    metadata_lines: list[int] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    test_claims: list[TestClaim] = field(default_factory=list)
    pending_approvals: list[PendingApproval] = field(default_factory=list)
    blockers: list[Blocker] = field(default_factory=list)
    checked_items: list[CheckedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def is_url(target: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)) or target.startswith("#")


def split_position(target: str) -> tuple[str, str]:
    """Split `path` from a trailing position. Returns (target, "") when there is none that can be removed.

    The path left over must not be empty or hold a colon, so no colon can reach the file system through this
    function, and a second suffix is never removed."""
    match = _POSITION_RE.search(target)
    if match is None:
        return target, ""
    path = target[:match.start()]
    if not path or ":" in path:
        return target, ""
    if match["sep"] == "-" and int(match["second"]) < int(match["line"]):
        return target, ""
    if match["end"] is not None:
        first = (int(match["start"]), int(match["column"] or 0))
        last = (int(match["end"]), int(match["endcolumn"] or first[1]))
        if last < first:
            return target, ""
    return path, match[0]


def classify_reference(target: str) -> tuple[str, str, str] | None:
    """(path, position, form) for a reference, or None for an anchor or URL. Text only; nothing is read.

    Forms: "plain" (no position), "path" (a position after an unambiguous path), "ambiguous" (dotted or
    conventional name with no slash: also a host and port), "bare" (other name with no slash or dot) and "drive".
    """
    if target.startswith("#"):
        return None
    if _DRIVE_RE.match(target):
        return target, "", "drive"
    path, position = split_position(target)
    if position:
        if position.startswith("#") or "/" in path or "\\" in path:
            return path, position, "path"
        if "." in path:
            return path, position, "ambiguous"
        if path.lower() in _NOT_FILE_NAMES:
            return None
        return path, position, "ambiguous" if path.lower() in _CONVENTIONAL_NAMES else "bare"
    return None if is_url(target) else (target, "", "plain")


def _indent(line: str) -> int:
    """Width of the leading spaces and tabs, with tabs expanded to four-column stops."""
    width = 0
    for ch in line:
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4 - width % 4
        else:
            break
    return width


def _quote_split(line: str, limit: int | None = None) -> tuple[int, str]:
    """Remove up to `limit` levels of blockquote marker. Return (levels removed, remaining text)."""
    depth = 0
    text = line
    while limit is None or depth < limit:
        match = _QUOTE_MARK_RE.match(text)
        if match is None:
            break
        text = text[match.end():]
        depth += 1
    return depth, text


def _list_item_content(raw: str) -> int | None:
    """Column where a list item's content starts, or None when the line is not a list item.

    ``-x`` is not an item (no gap after the marker). A marker with more than four
    spaces after it has content starting one column after the marker, as CommonMark does.
    """
    match = _LIST_ITEM_RE.match(raw)
    if not match:
        return None
    gap, rest = match.group("gap"), match.group("rest")
    if gap == "" and rest.strip(" \t"):
        return None
    width = len(gap) if 1 <= len(gap) <= 4 and rest.strip(" \t") else 1
    return _indent(raw) + len(match.group("marker")) + width


def _fence_info_ok(match: re.Match) -> bool:
    """A backtick fence's info string may not contain a backtick (CommonMark)."""
    return not ("`" in match.group("info") and match.group("run")[0] == "`")


def _scan_blocks(lines: list[str]) -> tuple[list[str], int | None]:
    """Classify each line as blank, text, fence (markers and body) or code (indented code).

    Rules, simplified from CommonMark for the constructs a handoff uses. Columns are
    measured from the left edge, or from the content column of the innermost list item.

    * Blockquote markers are removed before classification. A change of quote depth
      ends any open list item or indented code block. A fence opened inside a quote
      is held by that quote: a line with fewer markers ends it, and its body keeps
      the quote's own markers removed. A fence at top level keeps every character of
      the line, including any ``>``.
    * A list item opens a list context whose content column is the column after its
      marker and gap. A non-blank line indented less than that column ends the context,
      unless it continues a paragraph lazily. A thematic break, a heading or a fence
      never continues lazily, and a thematic break always ends the context.
    * Indented code starts with a line indented four or more columns, relative to the
      list context, that does not continue a paragraph. It continues while lines stay
      indented four or more, and blank lines do not end it.
    * A fence opens with three or more backticks or tildes at a relative indentation of
      up to three columns, or on a list-item line at the item's content. It closes with
      the same character, at least as long, with no info string other than spaces and
      tabs, and at a relative indentation of up to three. A fence inside a list item
      ends when the item ends, which is the first non-blank line less indented than the
      item's content column. An unclosed fence otherwise runs to the end of the file.

    Returns the kinds and, when a fence is still open at the end, the 1-based line that
    opened it. Otherwise the second value is None.
    """
    kinds: list[str] = []
    fence: tuple[str, int, int] | None = None  # (fence character, run length, base column)
    fence_quote = 0  # blockquote depth that holds the open fence (0 = top level)
    fence_line: int | None = None
    list_base: int | None = None  # content column of the innermost open list item
    code_base: int | None = None  # base column of an open indented code block
    paragraph_open = False  # the previous non-blank line was paragraph text
    prev_kind = BLANK
    prev_depth = 0

    for number, raw in enumerate(lines, start=1):
        if fence is not None:
            depth, body = _quote_split(raw, fence_quote)
            if depth == fence_quote:
                char, length, fence_base = fence
                blank = not body.strip(" \t")
                if not blank and _indent(body) < fence_base:
                    fence = None  # the list item that holds this fence has ended
                else:
                    kinds.append(FENCE)
                    prev_kind = FENCE
                    match = _FENCE_RE.match(body)
                    if (not blank and match and match.group("run")[0] == char
                            and len(match.group("run")) >= length and not match.group("info").strip(" \t")
                            and _indent(body) - fence_base <= 3):
                        fence = None
                    continue
            else:
                fence = None  # the blockquote that holds this fence has ended

        depth, text = _quote_split(raw)
        if depth != prev_depth:
            list_base = None
            code_base = None
            paragraph_open = False
        prev_depth = depth

        blank = not text.strip(" \t")
        indent = _indent(text)

        if blank:
            kinds.append(BLANK)
            prev_kind = BLANK
            paragraph_open = False
            continue

        if code_base is not None:
            if indent - code_base >= 4:
                kinds.append(CODE)
                prev_kind = CODE
                continue
            code_base = None

        item = _list_item_content(text)
        heading = bool(_HEADING_RE.match(text))
        is_break = bool(_THEMATIC_BREAK_RE.match(text))
        fence_match = _FENCE_RE.match(text)
        if list_base is not None and indent < list_base and (item is None or is_break):
            lazy = prev_kind == TEXT and paragraph_open and not (heading or is_break or fence_match)
            if not lazy:
                list_base = None

        base = list_base if list_base is not None else 0
        relative = indent - base

        if relative >= 4 and not paragraph_open:
            code_base = base
            kinds.append(CODE)
            prev_kind = CODE
            continue

        # A fence may open on a list-item line; its body is then the item's content.
        item_fence = None
        if item is not None and not is_break and relative <= 3:
            candidate = _FENCE_RE.match(_LIST_ITEM_RE.match(text).group("rest"))
            if candidate is not None and _fence_info_ok(candidate):
                item_fence = candidate
                list_base = item
        opener, fence_base = (item_fence, item) if item_fence is not None else (fence_match, base)
        if opener is not None and (item_fence is not None
                                   or (relative <= 3 and _fence_info_ok(opener))):
            fence = (opener.group("run")[0], len(opener.group("run")), fence_base)
            fence_quote = depth
            fence_line = number
            kinds.append(FENCE)
            prev_kind = FENCE
            paragraph_open = False
            continue

        kinds.append(TEXT)
        prev_kind = TEXT
        if heading or is_break:
            paragraph_open = False
        elif item is not None and relative <= 3:
            list_base = item
            paragraph_open = True
        else:
            paragraph_open = True

    return kinds, (fence_line if fence is not None else None)


def _would_extract(raw: str) -> bool:
    """True when a line would have produced a finding if it had been read as text."""
    return bool(_META_RE.match(raw) or _META_NEAR_RE.match(raw) or _APPROVAL_RE.match(raw) or _BLOCKER_RE.match(raw)
                or _TEST_CLAIM_RE.search(raw) or _LINK_RE.search(raw))


def _split_lines(text: str) -> list[str]:
    lines = _LINE_END_RE.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _metadata_value(rest: str, *, exact: bool = False) -> tuple[str, str | None]:
    """Read the value that follows a metadata key. Returns (value, problem).

    `problem` is None for a usable value, "empty" when there is nothing to compare (including quotes around
    nothing) and "malformed" for a backtick that does not open a closed single-backtick span.

    `exact` is for branch names (EXE-DEV-006F): only space and tab separate, and only a matching pair of
    quotes is removed, because other white space, a lone quote and a backtick can belong to a Git ref name.
    """
    rest = rest.lstrip(" \t") if exact else rest.lstrip()
    if rest.startswith("`"):
        code = _CODE_VALUE_RE.match(rest)
        if code is None:
            return "", "malformed"
        value = code.group("code").strip(" \t")
    else:
        plain = (_PLAIN_NAME_RE if exact else _PLAIN_VALUE_RE).match(rest)
        value = plain.group(0) if plain else ""
    if not exact:
        value = value.strip("'\"")
    elif len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    elif not value.strip("'\""):
        value = ""
    return value, (None if value else "empty")


def _box_checked(match: re.Match) -> bool:
    """True for a task checkbox that is ticked, ``[x]`` or ``[X]``."""
    return match.group("box") in ("x", "X")


def _revision_conflict(revisions: list[RevisionAssertion]) -> str | None:
    """One warning when the assertions cannot all name the same commit, or None.

    Two values can name the same commit only when one is a prefix of the other, so all of them are
    compatible only if they form a prefix chain. Sorted, that holds exactly when each value is a prefix of
    the next, so the check is linear after the sort. The text depends only on the set of values and lines,
    never on their order in the file.
    """
    values = sorted({r.value for r in revisions})
    if all(values[i + 1].startswith(values[i]) for i in range(len(values) - 1)):
        return None
    lines = sorted({r.line for r in revisions})
    shown = ", ".join(v[:12] for v in values[:5]) + (f" and {len(values) - 5} more" if len(values) > 5 else "")
    where = ", ".join(str(n) for n in lines[:8]) + (", ..." if len(lines) > 8 else "")
    return (f"lines {where}: conflicting revision assertions ({shown}); "
            "each is checked against the repository on its own")


def _branch_conflict(branches: list[BranchAssertion]) -> str | None:
    """One warning when the assertions name more than one branch, or None.

    A repository has one current branch, so two different values cannot both be true (an exact string
    comparison, as in the check against the repository). Like `_revision_conflict`, the text depends only on
    the set of values and lines, never on their order in the file.
    """
    values = sorted({b.value for b in branches})
    if len(values) < 2:
        return None
    lines = sorted({b.line for b in branches})
    shown = ", ".join(repr(v) for v in values[:5]) + (f" and {len(values) - 5} more" if len(values) > 5 else "")
    where = ", ".join(str(n) for n in lines[:8]) + (", ..." if len(lines) > 8 else "")
    return (f"lines {where}: conflicting branch assertions ({shown}); "
            "each is checked against the repository on its own")


def parse_handoff(text: str, path_label: str) -> HandoffDocument:
    doc = HandoffDocument(path_label=path_label)
    in_evidence = False
    seen_refs: set[tuple[str, str]] = set()
    lines = _split_lines(text)
    kinds, unclosed_line = _scan_blocks(lines)

    for lineno, raw in enumerate(lines, start=1):
        if kinds[lineno - 1] != TEXT:
            continue

        heading = _HEADING_RE.match(raw)
        if heading:
            in_evidence = heading.group("title").strip().lower() in {"evidence", "evidence references"}
            continue

        meta = _META_RE.match(raw)
        if meta:
            key = meta.group("key").lower()
            value, problem = _metadata_value(meta.group("rest"), exact=key == "branch")
            doc.metadata_lines.append(lineno)
            if problem == "malformed":
                doc.warnings.append(f"line {lineno}: {key} value is malformed: a backtick does not open a "
                                    "closed single-backtick span")
            elif problem == "empty":
                # Nothing to compare, so it is not an assertion; it is named rather than dropped.
                doc.warnings.append(f"line {lineno}: {key} value is empty")
            elif key == "branch":
                doc.branches.append(BranchAssertion(value=value, line=lineno))
                if doc.branch is None:
                    doc.branch = value
                    doc.branch_line = lineno
            elif not _SHA_RE.match(value):
                doc.warnings.append(f"line {lineno}: {key} value is not a hex revision: {value!r}")
            else:
                doc.revisions.append(RevisionAssertion(key=key, value=value.lower(), line=lineno))
                if doc.head is None:
                    doc.head = value.lower()
                    doc.head_line = lineno
        elif _META_NEAR_RE.match(raw):
            doc.warnings.append(f"line {lineno}: a Branch, HEAD, Commit or SHA key with emphasis that is not "
                                "read; write it as 'Key: value', '**Key:** value' or 'Key: `value`'")

        approval = _APPROVAL_RE.match(raw)
        if approval:
            if _box_checked(approval):
                doc.checked_items.append(CheckedItem(line=lineno, kind="approval",
                                                     text=approval.group("text")))
            else:
                doc.pending_approvals.append(PendingApproval(line=lineno, text=approval.group("text")))

        blocker = _BLOCKER_RE.match(raw)
        if blocker:
            if _box_checked(blocker):
                doc.checked_items.append(CheckedItem(line=lineno, kind="blocker",
                                                     text=blocker.group("text")))
            else:
                doc.blockers.append(Blocker(line=lineno, text=blocker.group("text")))

        if _TEST_CLAIM_RE.search(raw):
            doc.test_claims.append(TestClaim(line=lineno, text=raw.strip()[:200]))

        for m in _LINK_RE.finditer(raw):
            target = m.group("angle") if m.group("angle") is not None else m.group("target")
            if not target or target.startswith("#"):
                continue
            dropped = ""
            if not split_position(target)[1].startswith("#"):  # any other fragment is removed, as before
                target, mark, fragment = target.partition("#")
                dropped = split_position("x" + mark + fragment)[1]
            found = classify_reference(target) if target else None
            if found is None:
                continue
            path, position, form = found
            position += dropped if position else ""
            if ("link", path, position) not in seen_refs:
                seen_refs.add(("link", path, position))
                doc.references.append(Reference("link", path, lineno, position, form))

        if in_evidence:
            for m in _CODE_PATH_RE.finditer(raw):
                found = classify_reference(m.group("path"))
                if found is None:
                    continue
                path, position, form = found
                if form == "plain" and "/" not in path and "." not in path:
                    continue
                if ("evidence_path", path, position) not in seen_refs:
                    seen_refs.add(("evidence_path", path, position))
                    doc.references.append(Reference("evidence_path", path, lineno, position, form))

        if len(doc.references) > MAX_REFERENCES:
            doc.warnings.append(f"reference list truncated at {MAX_REFERENCES} entries")
            doc.references = doc.references[:MAX_REFERENCES]
            break

    for conflict in (_revision_conflict(doc.revisions), _branch_conflict(doc.branches)):
        if conflict:
            doc.warnings.append(conflict)

    if unclosed_line is not None:
        hidden = [n for n in range(unclosed_line + 1, len(lines) + 1) if _would_extract(lines[n - 1])]
        if hidden:
            doc.warnings.append(
                f"line {unclosed_line}: code fence is never closed, so {len(hidden)} line(s) after it "
                f"(first at line {hidden[0]}) were not read as Markdown. Close the fence."
            )
    return doc
