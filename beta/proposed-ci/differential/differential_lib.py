"""Strict comparison logic for the Siftelo differential harness (SIF-DEV-002A, R03).

No file or process access here: `compare_case` takes the captured results of running two versions on one
synthetic repository (each version in JSON and in Markdown) and returns a `Verdict`. The runner
(`differential.py`) produces the results; `test_differential.py` proves, with deliberately broken inputs, that
every disallowed difference is a violation.

Differences from the SIF-DEV-002 harness (kept unchanged in `differential_v1_original_SIF-DEV-002.py`):

* All four process results are checked, not only the JSON exit code: exit codes of both formats, in both
  versions, must agree with each other; stderr must be byte-identical for every format; nothing declares
  otherwise.
* A difference is explained only by an explicit rule per declared category (B17, B18, B02) applied to a
  PAIRED finding, never by a broad path expression. A rule names the fields that may change, the exact
  before/after statuses and message shapes, and nothing else. Findings are paired by (category, subject,
  evidence reference, occurrence), so findings that share a subject but differ in evidence are never merged.
  A finding present on one side only is a violation.
* The derived parts (summary counts, readiness outcome, exit code, finding order) are recomputed by the
  harness independently of Siftelo and must be consistent on each side, so a derived change is allowed only
  as the consequence of the declared transitions.
* JSON is parsed strictly (duplicate keys, NaN and Infinity are errors) and flattened with typed leaves and
  tuple paths: an empty container, a type change (`1` vs `true` vs `"1"`), a missing key and a key whose value is
  the text "<absent>" are all distinct. The "absent" marker is a private object, not a string.
* Markdown is parsed into finding blocks that must agree with the JSON of the same run (so the two formats
  cannot drift apart), and the rest of the document must be line-for-line identical between versions once the
  declared findings and the derived lines are set aside.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Mapping

STATUS_ORDER = {"stale": 0, "rejected": 1, "unknown": 2, "agent_reported": 3, "verified_metadata": 4}
EXIT_FOR_OUTCOME = {"no_contradiction_detected": 0, "contradiction_found": 1, "error": 2, "review_required": 3}
FINDING_KEYS = frozenset({"status", "category", "subject", "message", "evidence", "suggestion"})
CHANGED_FILE_KEYS = frozenset({"status", "path"})
CATEGORIES = frozenset({"B17", "B18", "B02", "E01"})
VERSIONS = ("base", "new")
FORMATS = ("json", "markdown")
MAX_TEXT = 300
NO_FINDINGS_NEXT = "All checked metadata matches. Nothing was executed or verified beyond metadata."

GENERIC_SUGGESTIONS = frozenset({"Update or remove the reference in the handoff.",
                                 "Regenerate the evidence file or correct the manifest path."})


class _Absent:
    """The value of a path that does not exist. A private object, so no JSON value can equal it."""
    __slots__ = ()

    def __repr__(self) -> str:
        return "<ABSENT>"


ABSENT = _Absent()


@dataclass(frozen=True)
class Run:
    code: int
    stdout: str
    stderr: str


@dataclass
class Verdict:
    name: str
    categories: frozenset
    identical: bool = False
    violations: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    differences: list = field(default_factory=list)  # human-readable, for the report

    @property
    def label(self) -> str:
        if self.violations:
            return "UNEXPECTED"
        return "identical" if self.identical else "expected"


# --------------------------------------------------------------------------------------------- strict JSON

def parse_json(text: str) -> Any:
    def pairs(items):
        seen = {}
        for key, value in items:
            if key in seen:
                raise ValueError(f"duplicate key {key!r}")
            seen[key] = value
        return seen

    def reject(constant):
        raise ValueError(f"non-standard constant {constant}")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=reject)


def _leaf(value: Any) -> tuple:
    if value is None:
        return ("null", None)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, int):
        return ("int", value)
    if isinstance(value, float):
        return ("float", value)
    if isinstance(value, str):
        return ("str", value)
    raise TypeError(f"not a JSON value: {type(value).__name__}")


def flatten(value: Any, path: tuple = ()) -> dict:
    """Every node of a JSON value, by tuple path. Containers are nodes too (with their size), so an empty
    object or array, a changed length and a changed type are all visible."""
    out: dict = {}
    if isinstance(value, dict):
        out[path] = ("object", len(value))
        for key, item in value.items():
            out.update(flatten(item, path + (("k", key),)))
    elif isinstance(value, list):
        out[path] = ("array", len(value))
        for index, item in enumerate(value):
            out.update(flatten(item, path + (("i", index),)))
    else:
        out[path] = _leaf(value)
    return out


def diff_flat(a: Mapping, b: Mapping) -> list:
    """(path, a-node, b-node) for every path whose node differs; a missing path is ABSENT."""
    return [(p, a.get(p, ABSENT), b.get(p, ABSENT)) for p in sorted(set(a) | set(b), key=repr)
            if a.get(p, ABSENT) != b.get(p, ABSENT)]


def show_path(path: tuple) -> str:
    out = ""
    for kind, segment in path:
        out += f"[{segment}]" if kind == "i" else (("." if out else "") + str(segment))
    return out or "<root>"


def key_paths(value: Any, prefix: tuple = ()) -> set:
    """Every key path, with list positions collapsed, so structure is compared independently of data."""
    out: set = set()
    if isinstance(value, dict):
        for key, item in value.items():
            out.add(prefix + (key,))
            out |= key_paths(item, prefix + (key,))
    elif isinstance(value, list):
        for item in value:
            out |= key_paths(item, prefix + ("[]",))
    return out


# ------------------------------------------------------------------------------------------ git legacy name

def legacy_path(path: str) -> str:
    """How v0.2.0 displayed a changed path: Git's core.quotepath quoting, quotes removed, backslashes as `/`."""
    raw = path.encode("utf-8", "surrogateescape")
    out = []
    escaped = False
    for byte in raw:
        if byte == 0x22:
            out.append('\\"'); escaped = True
        elif byte == 0x5C:
            out.append("\\\\"); escaped = True
        elif byte == 0x09:
            out.append("\\t"); escaped = True
        elif byte == 0x0A:
            out.append("\\n"); escaped = True
        elif byte < 0x20 or byte == 0x7F or byte >= 0x80:
            out.append("\\%03o" % byte); escaped = True
        else:
            out.append(chr(byte))
    text = "".join(out)
    if escaped:
        text = '"' + text + '"'
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        text = text[1:-1]
    return text.replace("\\", "/")


# --------------------------------------------------------------------------------------- derived consistency

def expected_outcome(summary: Mapping, errors: list) -> str:
    """Independent restatement of the documented readiness outcome (not imported from Siftelo)."""
    if errors:
        return "error"
    if summary["stale"] or summary["rejected"]:
        return "contradiction_found"
    if summary["unknown"] or summary["agent_reported"]:
        return "review_required"
    return "no_contradiction_detected"


def sort_key(finding: Mapping) -> tuple:
    return (STATUS_ORDER[finding["status"]], finding["category"], finding["subject"], finding["message"],
            finding["evidence"])


def pair_findings(base: list, new: list) -> tuple[list, list]:
    """Pair findings by (category, subject, evidence, occurrence). Returns (pairs, problems); a pair is
    (key, base finding or ABSENT, new finding or ABSENT). Nothing is merged or overwritten."""
    def keyed(findings):
        seen: Counter = Counter()
        out = {}
        for f in findings:
            ident = (f["category"], f["subject"], f["evidence"])
            seen[ident] += 1
            out[ident + (seen[ident],)] = f
        return out

    kb, kn = keyed(base), keyed(new)
    problems = []
    if len(kb) != len(base) or len(kn) != len(new):  # cannot happen with the occurrence counter
        problems.append("findings could not be keyed uniquely")
    pairs = [(k, kb.get(k, ABSENT), kn.get(k, ABSENT)) for k in list(kb) + [k for k in kn if k not in kb]]
    return pairs, problems


def check_side(doc: Any, run_code: int, label: str) -> list:
    """Structural and derived-field checks of one parsed JSON report. Returns violations."""
    bad: list = []
    if not isinstance(doc, dict):
        return [f"{label}: JSON root is not an object"]
    for key in ("schema", "schema_version", "summary", "readiness", "findings", "exit_code", "errors", "repository"):
        if key not in doc:
            return bad + [f"{label}: required key {key!r} is missing"]
    findings = doc["findings"]
    if not isinstance(findings, list):
        return bad + [f"{label}: findings is not a list"]
    for index, f in enumerate(findings):
        if not isinstance(f, dict) or set(f) != FINDING_KEYS:
            bad.append(f"{label}: finding[{index}] keys are {sorted(f) if isinstance(f, dict) else type(f).__name__}, "
                       f"expected {sorted(FINDING_KEYS)}")
            return bad
    recount = {s: 0 for s in STATUS_ORDER}
    for f in findings:
        if f["status"] not in recount:
            return bad + [f"{label}: unknown finding status {f['status']!r}"]
        recount[f["status"]] += 1
    if doc["summary"] != recount:
        bad.append(f"{label}: summary {doc['summary']} does not match the findings {recount}")
    outcome = expected_outcome(recount, doc["errors"])
    if doc["readiness"].get("outcome") != outcome:
        bad.append(f"{label}: readiness outcome {doc['readiness'].get('outcome')!r} is not {outcome!r} for these counts")
    if doc["exit_code"] != EXIT_FOR_OUTCOME.get(outcome) or run_code != doc["exit_code"]:
        bad.append(f"{label}: exit_code field {doc['exit_code']!r}, process exit {run_code}, "
                   f"expected {EXIT_FOR_OUTCOME.get(outcome)}")
    keys = [sort_key(f) for f in findings]
    if keys != sorted(keys):
        bad.append(f"{label}: findings are not in the documented order")
    changed = doc["repository"].get("changed_files") if isinstance(doc["repository"], dict) else None
    for index, c in enumerate(changed or []):
        if not isinstance(c, dict) or set(c) != CHANGED_FILE_KEYS:
            bad.append(f"{label}: changed_files[{index}] keys differ from {sorted(CHANGED_FILE_KEYS)}")
    return bad


# ------------------------------------------------------------------------------------ declared-change rules

_B18_REF_NEW = {
    "stale": (re.compile(r"^referenced path exists only with a different letter case; on disk: .+$"),
              "Spell the path exactly as it is on disk, or rename the file."),
    "unknown": (re.compile(r"^(referenced path resolves, but its exact letter case on disk could not be confirmed: .+"
                           r"|path could not be examined: .+)$"),
                None),
}
_B18_EVID_NEW = {
    "stale": (re.compile(r"^evidence file exists only with a different letter case; on disk: .+$"),
              "Spell the path exactly as it is on disk, or rename the file."),
    "unknown": (re.compile(r"^(evidence file resolves, but its exact letter case on disk could not be confirmed: .+"
                           r"|path could not be examined: .+)$"),
                None),
}
_B18_REF_BASE = ("verified_metadata", re.compile(r"^referenced file exists$"))
_B18_EVID_BASE = {
    ("verified_metadata", re.compile(r"^(evidence file exists; no hash recorded|SHA-256 matches manifest)$")),
    ("stale", re.compile(r"^SHA-256 mismatch: recorded [0-9a-f]{12}, actual [0-9a-f]{12}$")),
}


def _fields_changed(b: Mapping, n: Mapping) -> set:
    return {k for k in FINDING_KEYS if b[k] != n[k]}


def rule_b18(b: Mapping, n: Mapping) -> str | None:
    """None when this paired change is an allowed B18 transition, else the reason it is not."""
    category = b["category"]
    if category not in ("reference", "evidence"):
        return f"B18 never changes a {category} finding"
    changed = _fields_changed(b, n)
    if not changed <= {"status", "message", "suggestion"} or "status" not in changed and "message" not in changed:
        return f"B18 may change only status, message and suggestion (changed: {sorted(changed)})"
    if category == "reference":
        ok_base = b["status"] == _B18_REF_BASE[0] and _B18_REF_BASE[1].match(b["message"]) is not None
        table = _B18_REF_NEW
    else:
        ok_base = any(b["status"] == s and rx.match(b["message"]) for s, rx in _B18_EVID_BASE)
        table = _B18_EVID_NEW
    if not ok_base:
        return f"B18 base state {b['status']!r}/{b['message']!r} is not one it may change"
    if n["status"] not in table:
        return f"B18 may only produce stale or unknown, not {n['status']!r}"
    message_rx, suggestion_prefix = table[n["status"]]
    if not message_rx.match(n["message"]):
        return f"B18 message {n['message']!r} does not have the documented shape"
    if suggestion_prefix is not None:
        if not (n["suggestion"] or "").startswith(suggestion_prefix):
            return "B18 stale suggestion does not start with the documented sentence"
    elif not any((n["suggestion"] or "").startswith(p) for p in
                 ("Compare the spelling with the real file name yourself.", "Check the permissions of the path;")):
        return "B18 unknown suggestion does not start with a documented sentence"
    return None


_B02_TEXT = re.compile(r"(Possible new location \(suggestion only, not verified; path relative to the project root\): "
                       r"|Several possible new locations were reported \(suggestion only, none selected, not verified; "
                       r"paths relative to the project root\): )")


# EXE-DEV-001: a missing reference's generic advice is followed by ONE lookup sentence naming the path that was looked
# up. It is part of the "generic stale suggestion" that B02 extends; any other extra text is still not generic.
_LOOKUP_SENTENCE = re.compile(r" Looked for '(?P<path>(?:(?!' \(relative to the project root).)*)' \(relative to the project root; (?P<backslash>a backslash in it is a literal file-name character on this platform; )?"
                              r"a (?P<convention>Markdown link is resolved from the handoff's own directory|backticked path is not resolved "
                              r"from the handoff's directory)\)\.")


def is_generic_stale_suggestion(suggestion: str | None) -> bool:
    if suggestion in GENERIC_SUGGESTIONS:
        return True
    generic = "Update or remove the reference in the handoff."
    return (suggestion or "").startswith(generic) and _LOOKUP_SENTENCE.fullmatch(suggestion[len(generic):]) is not None


_GENERIC_REFERENCE_ADVICE = "Update or remove the reference in the handoff."


# The two reference conventions an E01 sentence may state, as the exact words the product prints. A KNOWN fixture value
# is one of these keys; the harness never works out a convention (or a path) itself.
E01_CONVENTIONS = {"link": "Markdown link is resolved from the handoff's own directory",
                   "code": "backticked path is not resolved from the handoff's directory"}


def _is_absolute_form(shown: str) -> bool:
    return shown.startswith(("/", "\\")) or (len(shown) >= 2 and shown[1] == ":" and shown[0].isalpha())


def rule_e01(b: Mapping, n: Mapping, expected: tuple[str, str] | None = None) -> str | None:
    """EXE-DEV-001 (E01): v0.2.0 gives a missing reference the bare generic advice; the candidate appends exactly ONE
    lookup sentence. Only the suggestion of a `reference` finding that is stale before and after may change, and only
    from the generic advice to the generic advice plus that one sentence. A rename suggestion is judged by B02, not here.

    `expected` is the KNOWN (lookup location, convention) of this finding, written down by the corpus case from its own
    fixture (for example `("docs/gone.md", "link")`); it is never computed here. The sentence must state exactly that
    location and that convention, so a wrong relative location, an absolute location and a swapped convention are all
    violations. Without expected values the rule fails closed."""
    if b["category"] != "reference":
        return f"E01 never changes a {b['category']} finding"
    if _fields_changed(b, n) != {"suggestion"}:
        return f"E01 may change only the suggestion text (changed: {sorted(_fields_changed(b, n))})"
    if not (b["status"] == n["status"] == "stale"):
        return "E01 applies only to findings that are stale before and after"
    if b["suggestion"] != _GENERIC_REFERENCE_ADVICE:
        return f"E01 base suggestion {b['suggestion']!r} is not the generic reference advice"
    new = n["suggestion"] or ""
    match = (_LOOKUP_SENTENCE.fullmatch(new[len(_GENERIC_REFERENCE_ADVICE):])
             if new.startswith(_GENERIC_REFERENCE_ADVICE) else None)
    if match is None:
        return "E01 suggestion is not the generic advice plus exactly one lookup sentence"
    if expected is None:
        return "E01 declared without the expected lookup location and convention for this finding"
    want_path, want_convention = expected
    if want_convention not in E01_CONVENTIONS or not want_path or _is_absolute_form(want_path):
        return f"E01 expected values {expected!r} are not a relative location and a known convention"
    shown = match["path"]
    if _is_absolute_form(shown):
        return f"E01 lookup location {shown!r} is absolute"
    if shown != want_path:
        return f"E01 lookup location {shown!r} is not the expected {want_path!r}"
    if (match["backslash"] is not None) != ("\\" in want_path):
        return "E01 backslash clause does not match the expected location"
    if match["convention"] != E01_CONVENTIONS[want_convention]:
        return f"E01 lookup convention {match['convention']!r} is not the expected {E01_CONVENTIONS[want_convention]!r}"
    return None


# EXE-DEV-002D. On a file system that resolves names case-SENSITIVELY, the wrong-case references of these four corpus
# cases simply do not exist: v0.2.0 and the candidate both report them stale, B18 cannot occur, and the only difference
# is the E01 lookup sentence. The KNOWN (lookup location, convention) per finding subject, written from the fixtures in
# differential.py (every handoff sits in the project root, so links and backticked paths are looked up as spelled; the
# trailing "/" of a directory reference is not part of the location shown). Data only: nothing is resolved here.
CASE_SENSITIVE_E01_EXPECTED = {
    "wrong-case-directory-only-references-stay-unknown": {
        "Docs/": ("Docs", "code"), "DOCS/Sub/": ("DOCS/Sub", "code"), "Docs/Sub/": ("Docs/Sub", "link")},
    "wrong-case-reference": {"Docs/Plan.md": ("Docs/Plan.md", "link")},
    "wrong-case-file-beneath-wrong-case-directories": {
        "DOCS/Notes.md": ("DOCS/Notes.md", "code"), "Docs/sub/DEEP.txt": ("Docs/sub/DEEP.txt", "code")},
    "wrong-case-and-staged-rename-together": {"DOCS/Notes.md": ("DOCS/Notes.md", "code")},
}


def effective_declaration(name: str, categories, e01_expected, *, case_insensitive: bool) -> tuple[tuple, Any]:
    """The (categories, E01 expected values) a corpus case declares under the resolution the products really see.

    `case_insensitive` is the EFFECTIVE resolution: probed on the scratch file system, or True under the case overlay.
    It is never the operating system's name. Where it is True, or for any case not listed above, the declaration is
    returned unchanged. Otherwise B18 (impossible there) is replaced by E01 with exact values; no rule is relaxed."""
    if case_insensitive or name not in CASE_SENSITIVE_E01_EXPECTED:
        return tuple(categories), e01_expected
    return (tuple(c for c in categories if c != "B18") + ("E01",), CASE_SENSITIVE_E01_EXPECTED[name])


def rule_b02(b: Mapping, n: Mapping) -> str | None:
    if b["category"] not in ("reference", "evidence"):
        return f"B02 never changes a {b['category']} finding"
    if _fields_changed(b, n) != {"suggestion"}:
        return f"B02 may change only the suggestion text (changed: {sorted(_fields_changed(b, n))})"
    if not (b["status"] == n["status"] == "stale"):
        return "B02 applies only to findings that are stale before and after"
    if not is_generic_stale_suggestion(b["suggestion"]):
        return f"B02 base suggestion {b['suggestion']!r} is not a generic stale suggestion"
    new = n["suggestion"] or ""
    if not (new.startswith(b["suggestion"] + " ") and _B02_TEXT.search(new) and new.endswith("is not proof that the "
            "file is the same file or that its content is still valid.")):
        return "B02 suggestion does not extend the generic text with the documented advisory sentences"
    return None


def b17_expected_message(doc: Mapping) -> str:
    changed = doc["repository"]["changed_files"]
    shown = ", ".join(f"{c['status'].strip() or c['status']}:{c['path']}" for c in changed[:10])
    more = " (truncated)" if doc["repository"].get("changed_files_truncated") or len(changed) > 10 else ""
    text = f"{len(changed)} changed or untracked path(s){more}: {shown}"
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."


# ----------------------------------------------------------------------------------------------- markdown

LEGACY_TITLE = "# Siftelo Handoff Preflight"
NEW_TITLE = "# Exetav Handoff Preflight"
_HEADER = re.compile(r"^- \*\*\[([a-z_]+)\]\*\* \(([a-z_]+)\) (.*)$")
_PLAIN = re.compile(r"^[ -~]*$")


def _plain(text: str) -> bool:
    return bool(_PLAIN.match(text)) and not any(c in text for c in "\\`[]<>")


def parse_blocks(markdown: str) -> tuple[list, dict]:
    """(finding blocks, other lines by role). A block is [header, evidence line, next line or None]."""
    lines = markdown.split("\n")
    blocks: list = []
    in_findings = False
    other: list = []
    for line in lines:
        if line == "## Findings":
            in_findings = True
            other.append(line)
            continue
        if in_findings and line.startswith("## "):
            in_findings = False
        if in_findings and _HEADER.match(line):
            blocks.append([line, None, None])
            continue
        if in_findings and blocks and line.startswith("  - evidence: ") and blocks[-1][1] is None:
            blocks[-1][1] = line
            continue
        if in_findings and blocks and line.startswith("  - next: ") and blocks[-1][2] is None:
            blocks[-1][2] = line
            continue
        other.append(line)
    return blocks, {"lines": other}


def check_markdown_matches_json(markdown: str, doc: Mapping, label: str, next_steps: Mapping | None) -> list:
    """A report's Markdown must say what its own JSON says: findings, summary rows, outcome, reasons."""
    bad: list = []
    blocks, rest = parse_blocks(markdown)
    findings = doc["findings"]
    if len(blocks) != len(findings):
        return [f"{label}: Markdown has {len(blocks)} finding blocks, JSON has {len(findings)} findings"]
    for index, (block, f) in enumerate(zip(blocks, findings)):
        match = _HEADER.match(block[0])
        if match.group(1) != f["status"] or match.group(2) != f["category"]:
            bad.append(f"{label}: block {index} header {block[0]!r} disagrees with the JSON status/category")
            continue
        tail = match.group(3)
        if _plain(f["subject"]) and _plain(f["message"]):
            if tail != f"{f['subject']}: {f['message']}":
                bad.append(f"{label}: block {index} text {tail!r} disagrees with the JSON")
        elif not tail.startswith(f["subject"][:1]):
            pass  # escaped text: the status and category above are what can be compared safely
        if block[1] is None or (_plain(f["evidence"]) and block[1] != f"  - evidence: `{f['evidence']}`"):
            bad.append(f"{label}: block {index} evidence line disagrees with the JSON")
        if bool(f["suggestion"]) != (block[2] is not None):
            bad.append(f"{label}: block {index} next line presence disagrees with the JSON suggestion")
        elif f["suggestion"] and _plain(f["suggestion"]) and block[2] != f"  - next: {f['suggestion']}":
            bad.append(f"{label}: block {index} next line disagrees with the JSON suggestion")
    lines = rest["lines"]
    summary = doc["summary"]
    outcome = f"- Outcome: `{doc['readiness']['outcome']}`"
    if outcome not in lines:
        bad.append(f"{label}: {outcome!r} is missing")
    for reason in doc["readiness"].get("reasons", []):
        if _plain(reason) and f"- Reason: {reason}" not in lines:
            bad.append(f"{label}: reason {reason!r} is missing")
    if doc["errors"]:  # an input-error report has no repository, summary or findings sections
        return bad
    for status in ("stale", "rejected", "unknown", "agent_reported", "verified_metadata"):
        row = f"| {status} | {summary[status]} |"
        if row not in lines:
            bad.append(f"{label}: summary row {row!r} is missing or disagrees with the JSON")
    if next_steps is not None and "## Suggested next verification" in lines:
        tail = lines[lines.index("## Suggested next verification") + 2:]
        present = [s for s in ("stale", "rejected", "unknown", "agent_reported") if summary[s]]
        expected = [f"- {next_steps[s]}" for s in present] or [NO_FINDINGS_NEXT]
        if [l for l in tail if l] != expected:
            bad.append(f"{label}: 'Suggested next verification' does not follow from the summary counts")
    return bad


def markdown_remainder(markdown: str, skip_keys: set, doc: Mapping) -> list:
    """The Markdown with the declared findings' blocks and the derived lines removed."""
    blocks, rest = parse_blocks(markdown)
    kept: list = []
    seen: Counter = Counter()
    for block, f in zip(blocks, doc["findings"]):
        ident = (f["category"], f["subject"], f["evidence"])
        seen[ident] += 1
        if ident + (seen[ident],) not in skip_keys:
            kept.append(block)
    lines = rest["lines"]
    out: list = []
    skipping_tail = False
    for line in lines:
        if line == "## Suggested next verification":
            skipping_tail = True
        if skipping_tail:
            continue
        if line.startswith(("- Outcome: ", "- Reason: ")) or re.match(r"^\| (stale|rejected|unknown|agent_reported|"
                                                                      r"verified_metadata) \| \d+ \|$", line):
            continue
        out.append(line)
    return out + [part for block in kept for part in block if part is not None]


# ------------------------------------------------------------------------------------------------ compare

def _identity_normalised(run: Run) -> Run:
    """The v0.2.0 Markdown title line carries the old product name; rewrite exactly that line to the Exetav name."""
    if run.stdout.startswith(LEGACY_TITLE + chr(10)):
        return Run(run.code, NEW_TITLE + run.stdout[len(LEGACY_TITLE):], run.stderr)
    return run


def compare_case(name: str, categories, runs: Mapping, *, next_steps: Mapping | None = None,
                 require_change: bool = True, e01_expected: Mapping[str, tuple[str, str]] | None = None) -> Verdict:
    """Compare base and new for one case. `runs[(version, format)]` is a `Run`.

    `e01_expected` (E01 only): finding subject -> the known (lookup location, convention) of that finding."""
    cats = frozenset(categories or ())
    v = Verdict(name, cats)
    bad = v.violations
    unknown = cats - CATEGORIES
    if unknown:
        bad.append(f"unknown category {sorted(unknown)}")
    for version in VERSIONS:
        for fmt in FORMATS:
            if (version, fmt) not in runs:
                return _fail(v, f"missing result for {version}/{fmt}")
        codes = {fmt: runs[(version, fmt)].code for fmt in FORMATS}
        if codes["json"] != codes["markdown"]:
            bad.append(f"{version}: process exit code differs between formats (json {codes['json']}, "
                       f"markdown {codes['markdown']})")
        if codes["json"] not in EXIT_FOR_OUTCOME.values():
            bad.append(f"{version}: exit code {codes['json']} is not a documented code")
    for fmt in FORMATS:
        if runs[("base", fmt)].stderr != runs[("new", fmt)].stderr:
            bad.append(f"stderr differs for the {fmt} format: {runs[('base', fmt)].stderr!r} -> "
                       f"{runs[('new', fmt)].stderr!r}")
    # EXE-DEV-011: the declared title rename (see below) is not a difference for this equality test.
    same = {fmt: _identity_normalised(runs[("base", fmt)]) == runs[("new", fmt)] for fmt in FORMATS}
    if all(same.values()):
        v.identical = True
        if cats:
            text = "declared " + "/".join(sorted(cats)) + " but all outputs are byte-identical (the change was not exercised)"
            if require_change:
                bad.append(text)
            else:
                v.notes.append(text + "; not required on this platform")
        return v
    if not cats:
        bad.append("outputs differ but the case declares no category")
        for fmt in FORMATS:
            if not same[fmt]:
                v.differences.append(f"{fmt} output or exit code differs")
        return v

    try:
        bj = parse_json(runs[("base", "json")].stdout)
        nj = parse_json(runs[("new", "json")].stdout)
    except ValueError as exc:
        bad.append(f"JSON is not strictly parseable: {exc}")
        return v
    bad += check_side(bj, runs[("base", "json")].code, "base")
    bad += check_side(nj, runs[("new", "json")].code, "new")
    if bad and any(("required key" in b or "not an object" in b or "keys are" in b) for b in bad):
        return v
    if bj["schema"] != nj["schema"] or bj["schema_version"] != nj["schema_version"]:
        bad.append(f"schema changed: {bj['schema']} v{bj['schema_version']} -> {nj['schema']} v{nj['schema_version']}")
    if key_paths(bj) != key_paths(nj):
        added = sorted(map(str, key_paths(nj) - key_paths(bj)))
        removed = sorted(map(str, key_paths(bj) - key_paths(nj)))
        bad.append(f"JSON key structure changed: added {added}, removed {removed}")

    pairs, problems = pair_findings(bj["findings"], nj["findings"])
    bad += problems
    changed_keys: set = set()
    transitions = 0
    for key, bf, nf in pairs:
        ident = f"{key[0]}|{key[1]}|{key[2]}|#{key[3]}"
        if bf is ABSENT or nf is ABSENT:
            bad.append(f"finding {ident} exists in {'new' if bf is ABSENT else 'base'} only")
            continue
        if bf == nf:
            continue
        diffs = _fields_changed(bf, nf)
        v.differences.append(f"finding {ident}: " + "; ".join(f"{k}: {bf[k]!r} -> {nf[k]!r}" for k in sorted(diffs)))
        reasons = []
        accepted = False
        if "B02" in cats:
            why = rule_b02(bf, nf)
            if why is None:
                accepted = True
            else:
                reasons.append(why)
        if not accepted and "E01" in cats:
            why = rule_e01(bf, nf, (e01_expected or {}).get(bf["subject"]))
            if why is None:
                accepted = True
            else:
                reasons.append(why)
        if not accepted and "B18" in cats:
            why = rule_b18(bf, nf)
            if why is None:
                accepted = True
                transitions += 1
            else:
                reasons.append(why)
        if not accepted and "B17" in cats and key[:2] == ("repository", "working-tree"):
            ok = (diffs == {"message"} and bf["message"] == b17_expected_message(bj)
                  and nf["message"] == b17_expected_message(nj))
            if ok:
                accepted = True
            else:
                reasons.append("B17 working-tree message does not follow from the changed_files of its own run")
        if accepted:
            changed_keys.add(key)
        else:
            bad.append(f"finding {ident} changed outside every declared rule ({'/'.join(sorted(cats))}): "
                       + " | ".join(reasons))

    # Everything outside the findings list.
    rest_b = {k: v2 for k, v2 in bj.items() if k != "findings"}
    rest_n = {k: v2 for k, v2 in nj.items() if k != "findings"}
    b17_files = "B17" in cats
    for path, a, b in diff_flat(flatten(rest_b), flatten(rest_n)):
        top = path[0][1] if path else None
        if top in ("summary", "readiness", "exit_code") and transitions:
            continue  # consequences of the B18 transitions, proved consistent by check_side on both sides
        if b17_files and len(path) >= 2 and path[:2] == (("k", "repository"), ("k", "changed_files")):
            continue  # judged as a whole below
        bad.append(f"JSON differs outside the findings at {show_path(path)}: {a!r} -> {b!r}")
    if bj["exit_code"] != nj["exit_code"] and not transitions:
        bad.append(f"exit code changed {bj['exit_code']} -> {nj['exit_code']} without a B18 transition")
    if b17_files:
        cb = bj["repository"].get("changed_files", [])
        cn = nj["repository"].get("changed_files", [])
        old = Counter((c["status"], c["path"]) for c in cb)
        new = Counter((c["status"], legacy_path(c["path"])) for c in cn)
        if old != new:
            bad.append("B17: changed_files differ by more than the display of the names "
                       f"(base {sorted(old.elements())} vs legacy rendering of new {sorted(new.elements())})")
        for c in cn:
            v.differences.append(f"changed file {c['path']!r} (v0.2.0 showed {legacy_path(c['path'])!r})")

    # Markdown: agrees with its own JSON, and is otherwise identical.
    md_b, md_n = runs[("base", "markdown")].stdout, runs[("new", "markdown")].stdout
    # EXE-DEV-011 declared identity change: the Markdown title line carries the product name. v0.2.0 prints
    # "# Siftelo Handoff Preflight", the Exetav source prints "# Exetav Handoff Preflight". Only that first line,
    # and only that exact rename, is normalised; every other difference is still reported.
    if md_b.startswith(LEGACY_TITLE + "\n"):
        md_b = NEW_TITLE + md_b[len(LEGACY_TITLE):]
    bad += check_markdown_matches_json(md_b, bj, "base markdown", next_steps)
    bad += check_markdown_matches_json(md_n, nj, "new markdown", next_steps)
    if md_b != md_n:
        rem_b = markdown_remainder(md_b, changed_keys, bj)
        rem_n = markdown_remainder(md_n, changed_keys, nj)
        if rem_b != rem_n:
            extra = [l for l in rem_n if l not in rem_b][:3] + [l for l in rem_b if l not in rem_n][:3]
            bad.append(f"Markdown differs outside the declared findings and the derived lines: {extra}")
    if not v.differences and not any("Markdown" in b for b in bad):
        bad.append("the outputs differ but the parsed JSON documents are identical (a Markdown-only or "
                   "process-level change that no rule explains)")
    return v


def _fail(v: Verdict, message: str) -> Verdict:
    v.violations.append(message)
    return v
