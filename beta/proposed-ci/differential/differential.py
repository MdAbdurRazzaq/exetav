"""Differential test, strengthened in SIF-DEV-002A (R03): Siftelo v0.2.0 (LF export of 3bb444d) vs a work tree.

usage: python differential.py <baseline_src_dir> <new_src_dir> <scratch_dir (must not exist)> <out_dir>
                              [--only case1,case2] [--prefix NAME] [--case-overlay]

For every case a synthetic repository is built once, then BOTH versions are run on that same directory with
`python -m <package>` (`siftelo` for the baseline, `exetav` for the candidate), in JSON and in Markdown (four processes per case). Nothing is mocked. The comparison rules
live in `differential_lib.py` (see its docstring); this file builds the corpus and reports.

A case is IDENTICAL (all four stdout, stderr and exit codes are byte-identical), or it declares which of the
documented semantic changes it expects:

  B17  changed file names are the exact names Git reports (v0.2.0 showed Git's quoted, backslash-rewritten form)
  B18  an exact-spelling check on files: stale or unknown instead of verified (wrong letter case, unverifiable)
  B02  advisory rename text appended to the suggestion of an already stale finding, nothing else
  E01  EXE-DEV-001: one lookup sentence appended to the generic advice of a stale missing reference, nothing else

The wrong-case cases depend on how names resolve. Where resolution is case-sensitive (probed, and not simulated by
--case-overlay) a wrong-case reference is a missing one, so four of them declare E01 there instead
(differential_lib.effective_declaration).

and every difference must be explained by the narrow rule of a declared category. Anything else is UNEXPECTED
and the process exits 1. The pre-correction harness is kept as differential_v1_original_SIF-DEV-002.py.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from differential_lib import Run, compare_case, effective_declaration  # noqa: E402


def parse_args(argv):
    positional, only, prefix, overlay = [], None, "differential", False
    it = iter(argv)
    for arg in it:
        if arg == "--only":
            only = set(next(it).split(","))
        elif arg == "--prefix":
            prefix = next(it)
        elif arg == "--case-overlay":
            overlay = True
        else:
            positional.append(arg)
    if len(positional) != 4:
        sys.exit(__doc__)
    return [Path(p).resolve() for p in positional], only, prefix, overlay


(base_src, new_src, scratch, out), ONLY, PREFIX, OVERLAY = parse_args(sys.argv[1:])
HERE = Path(__file__).resolve().parent
if scratch.exists():
    sys.exit(f"scratch {scratch} exists")
scratch.mkdir(parents=True)
out.mkdir(parents=True, exist_ok=True)
GIT_ENV = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_DATE="2026-01-15T10:00:00+0000", GIT_COMMITTER_DATE="2026-01-15T10:00:00+0000")
ID = ["-c", "user.name=Diff Test", "-c", "user.email=diff@example.invalid", "-c", "core.autocrlf=false",
      "-c", "commit.gpgsign=false", "-c", "core.quotepath=true"]


def git(repo, *a, check=True):
    p = subprocess.run(["git", *ID, *a], cwd=repo, capture_output=True, text=True, env=GIT_ENV, encoding="utf-8")
    if check and p.returncode:
        raise RuntimeError(f"git {a}: {p.stderr}")
    return p.stdout.strip()


def put(repo, rel, text="x\n"):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def make(name, files=None, branch="main", commit=True):
    repo = scratch / name
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", branch)
    for rel, text in (files or {"README.md": "synthetic\n"}).items():
        put(repo, rel, text)
    if commit:
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "base")
    return repo


def head(repo):
    return git(repo, "rev-parse", "HEAD")


def hide(repo, *names):
    with (repo / ".git" / "info" / "exclude").open("a", newline="\n") as fh:
        for n in names:
            fh.write(n + "\n")


def _case_insensitive(directory):
    probe = directory / "CaseProbe.tmp"
    probe.write_text("x", encoding="utf-8")
    try:
        return (directory / "caseprobe.TMP").exists()
    finally:
        probe.unlink()


REAL_INSENSITIVE = _case_insensitive(scratch)
# SIF-DEV-005 R08: `--case-overlay` runs both products under a simulation of case-insensitive resolution
# (case_overlay.py), so the B18 category can be exercised on a case-sensitive file system. Real behaviour is unchanged
# without the flag. The simulation is stated in the report; it is never reported as a real file system.
INSENSITIVE = REAL_INSENSITIVE or OVERLAY

CASES = []  # (name, categories, builder); builder(case-name) -> (repo, handoff text or None, manifest text or None)

# E01 (EXE-DEV-001): the KNOWN lookup location and reference convention of every finding an E01 case may change, keyed by
# case and finding subject. Written from each fixture below, not computed: both handoffs sit in the project root, so a
# Markdown link to docs/<name> is looked up at docs/<name> ("link"). The harness checks the product's sentence against
# these values (differential_lib.rule_e01) and never resolves a path itself. These two cases are the same on every file
# system; the values that apply only under case-sensitive resolution are differential_lib.CASE_SENSITIVE_E01_EXPECTED.
E01_EXPECTED = {
    "missing-and-outside-references": {"docs/gone.md": ("docs/gone.md", "link")},
    "stale-reference-unstaged-move-no-suggestion": {"docs/plan.md": ("docs/plan.md", "link")},
}


def case(name, *categories):
    def deco(fn):
        CASES.append((name, categories, fn))
        return fn
    return deco


def std_files():
    return {"README.md": "r\n", "docs/plan.md": "plan\n", "docs/Notes.md": "notes\n", "docs/Sub/Deep.txt": "deep\n",
            "src/app.py": "print(1)\n", "reports/run.txt": "ok\n"}


def pre(r, evidence_lines):
    return f"Branch: main\nHEAD: {head(r)}\n\n## Evidence\n\n" + "".join(f"{line}\n" for line in evidence_lines)


# ---------------------------------------------------------------------------- cases expected to be identical

@case("clean-refs-exact-case")
def _(n):
    r = make(n, std_files())
    return r, f"Branch: main\nHEAD: {head(r)}\n\n## Evidence\n\n- [plan](docs/plan.md)\n- `reports/run.txt`\n- `docs/Notes.md`\n- `docs/`\n", None


@case("missing-and-outside-references", "E01")
def _(n):
    r = make(n, std_files())
    return r, f"Branch: main\nHEAD: {head(r)}\n\n## Evidence\n\n- [gone](docs/gone.md)\n- `../outside.txt`\n- [abs](/etc/passwd)\n", None


@case("repeated-blocker-and-approval-lines")
def _(n):
    # Findings with one category and subject but different evidence references (lines 4 and 5): the SIF-DEV-002
    # harness keyed them together and could overwrite one with the other. They must be paired individually.
    r = make(n, std_files())
    return r, (f"Branch: main\nHEAD: {head(r)}\n\n- Blocked: waiting for review\n- Blocked: waiting for review\n"
               "- Pending approval: publish\n- Pending approval: publish\n"), None


@case("dirty-plain-names")
def _(n):
    r = make(n, std_files())
    put(r, "docs/plan.md", "changed\n")
    put(r, "new_file.txt")
    (r / "src" / "app.py").unlink()
    return r, f"Branch: main\nHEAD: {head(r)}\n\n- `docs/plan.md`\n", None


@case("branch-and-head-mismatch")
def _(n):
    r = make(n, std_files())
    return r, "Branch: other\nHEAD: 0123456789abcdef0123456789abcdef01234567\n", None


@case("detached-head")
def _(n):
    r = make(n, std_files())
    git(r, "checkout", "-q", "--detach")
    return r, f"Branch: main\nHEAD: {head(r)}\n", None


@case("unborn-repository")
def _(n):
    r = make(n, std_files(), commit=False)
    return r, "Branch: main\nHEAD: 0123456789abcdef0123456789abcdef01234567\n", None


@case("not-a-git-repository")
def _(n):
    r = scratch / n
    r.mkdir()
    put(r, "README.md")
    return r, "Branch: main\n- `README.md`\n", None


@case("handoff-file-missing-input-error")
def _(n):
    r = make(n, std_files())
    return r, None, None  # the handoff is never written: exit 2 and the error report, in both versions


@case("blockers-approvals-claims")
def _(n):
    r = make(n, std_files())
    h = (f"Branch: main\nHEAD: {head(r)}\n\n- Blocked: waiting\n- Pending approval: publish\n\nThe unit tests passed.\n"
         "\n- [x] Blocked: done\n")
    m = json.dumps({"schema_version": 1, "approvals": [{"id": "p", "description": "d", "status": "pending"}],
                    "claims": [{"id": "c", "text": "t", "status": "agent_reported"}]})
    return r, h, m


@case("manifest-evidence-hash-match-and-mismatch")
def _(n):
    import hashlib
    r = make(n, std_files())
    good = hashlib.sha256((r / "reports/run.txt").read_bytes()).hexdigest()
    m = json.dumps({"schema_version": 1, "repository": {"expected_head": head(r), "expected_branch": "main"},
                    "evidence": [{"path": "reports/run.txt", "sha256": good},
                                 {"path": "docs/plan.md", "sha256": "0" * 64}, {"path": "docs/gone.md"}]})
    return r, f"Branch: main\nHEAD: {head(r)}\n", m


@case("manifest-evidence-is-a-directory")
def _(n):
    r = make(n, std_files())
    m = json.dumps({"schema_version": 1, "evidence": [{"path": "docs"}, {"path": "DOCS"}]})
    return r, f"Branch: main\nHEAD: {head(r)}\n", m


@case("deployment-evidence-ok")
def _(n):
    r = scratch / n
    r.mkdir()
    sys.path.insert(0, str(new_src.parent / "examples" / "deployment-evidence"))
    import build_example
    repo = build_example.build(r, False)
    return repo, (repo / "handoff.md").read_text(encoding="utf-8"), (repo / "manifest.json").read_text(encoding="utf-8")


@case("deployment-evidence-altered")
def _(n):
    r = scratch / n
    r.mkdir()
    import build_example
    repo = build_example.build(r, True)
    return repo, (repo / "handoff.md").read_text(encoding="utf-8"), (repo / "manifest.json").read_text(encoding="utf-8")


def _demo(n, example, stale):
    dest = scratch / n
    cmd = [sys.executable, str(new_src.parent / "examples" / "build_demo.py"), str(dest)] + (["--stale"] if stale else [])
    subprocess.run(cmd, check=True, capture_output=True, env=GIT_ENV)
    repo = dest / example
    return repo, (repo / "handoff.md").read_text(encoding="utf-8"), (repo / "manifest.json").read_text(encoding="utf-8")


@case("existing-demo-interrupted-work")
def _(n):
    return _demo(n, "interrupted-work", False)


@case("existing-demo-interrupted-work-stale")
def _(n):
    return _demo(n, "interrupted-work", True)


@case("existing-demo-axe-core")
def _(n):
    return _demo(n, "axe-core-synthetic", False)


@case("existing-demo-axe-core-stale")
def _(n):
    return _demo(n, "axe-core-synthetic", True)


@case("staged-rename-no-reference-to-old-name")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "docs/plan.md", "docs/plan-v2.md")
    return r, f"Branch: main\nHEAD: {head(r)}\n\n- `reports/run.txt`\n", None


@case("stale-reference-unstaged-move-no-suggestion", "E01")
def _(n):
    r = make(n, std_files())
    os.replace(r / "docs" / "plan.md", r / "docs" / "plan-v2.md")
    return r, f"Branch: main\nHEAD: {head(r)}\n\n- [plan](docs/plan.md)\n", None


@case("path-with-space-modified")
def _(n):
    r = make(n, {"README.md": "r\n", "my notes.txt": "a\n"})
    put(r, "my notes.txt", "b\n")
    return r, f"Branch: main\nHEAD: {head(r)}\n", None


@case("wrong-case-directory-only-references-stay-unknown")
def _(n):
    # SIF-DEV-002A R05: references to DIRECTORIES keep the v0.2.0 outcome (unknown, "a directory; not inspected")
    # whatever their letter case, where the name resolves. No category there: every byte must be identical to v0.2.0.
    # Under case-sensitive resolution the three wrong-case directories are missing (stale in both versions) and only the
    # E01 lookup sentence differs; `docs/Sub/` stays unknown and identical (EXE-DEV-002D).
    r = make(n, std_files())
    return r, pre(r, ["- `Docs/`", "- `DOCS/Sub/`", "- [d](Docs/Sub/)", "- `docs/Sub/`"]), None


# -------------------------------------------------------------------------------------------- declared changes

@case("non-ascii-and-quote-free-names", "B17")
def _(n):
    r = make(n, {"README.md": "r\n"})
    put(r, "café.txt")
    put(r, "日本語/テスト.md")
    return r, f"Branch: main\nHEAD: {head(r)}\n", None


@case("staged-rename-of-non-ascii-name")
def _(n):
    r = make(n, {"README.md": "r\n", "café.txt": "content line 1\ncontent line 2\ncontent line 3\n"})
    git(r, "mv", "café.txt", "cafe-renamed.txt")
    return r, f"Branch: main\nHEAD: {head(r)}\n", None


@case("staged-rename-to-non-ascii-destination", "B17")
def _(n):
    r = make(n, {"README.md": "r\n", "plain.txt": "content line 1\ncontent line 2\ncontent line 3\n"})
    git(r, "mv", "plain.txt", "café-renamed.txt")
    return r, f"Branch: main\nHEAD: {head(r)}\n", None


@case("wrong-case-reference", "B18")
def _(n):
    r = make(n, std_files())
    return r, pre(r, ["- [plan](Docs/Plan.md)", "- `README.md`"]), None


@case("wrong-case-file-beneath-wrong-case-directories", "B18")
def _(n):
    r = make(n, std_files())
    return r, pre(r, ["- `DOCS/Notes.md`", "- `docs/Notes.md`", "- `Docs/sub/DEEP.txt`", "- `docs/Sub/Deep.txt`"]), None


@case("wrong-case-manifest-evidence", "B18")
def _(n):
    r = make(n, std_files())
    m = json.dumps({"schema_version": 1, "evidence": [{"path": "REPORTS/run.txt"}, {"path": "reports/run.txt"}]})
    return r, f"Branch: main\nHEAD: {head(r)}\n", m


@case("wrong-case-manifest-evidence-with-wrong-hash", "B18")
def _(n):
    r = make(n, std_files())
    m = json.dumps({"schema_version": 1, "evidence": [{"path": "REPORTS/run.txt", "sha256": "0" * 64}]})
    return r, f"Branch: main\nHEAD: {head(r)}\n", m


@case("stale-reference-to-staged-rename-origin", "B02")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "docs/plan.md", "docs/plan-v2.md")
    return r, pre(r, ["- [plan](docs/plan.md)", "- `reports/run.txt`"]), None


@case("stale-reference-and-evidence-and-repeated-blockers-with-staged-rename", "B02")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "docs/plan.md", "docs/plan-v2.md")
    m = json.dumps({"schema_version": 1, "evidence": [{"path": "docs/plan.md"}]})
    return r, pre(r, ["- [plan](docs/plan.md)", "- Blocked: waiting for review", "- Blocked: waiting for review"]), m


@case("stale-manifest-evidence-to-staged-rename-origin", "B02")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "reports/run.txt", "reports/run-2.txt")
    m = json.dumps({"schema_version": 1, "evidence": [{"path": "reports/run.txt"}]})
    return r, f"Branch: main\nHEAD: {head(r)}\n", m


@case("staged-rename-to-non-ascii-with-stale-reference", "B17", "B02")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "docs/plan.md", "docs/plán.md")
    return r, pre(r, ["- [plan](docs/plan.md)"]), None


@case("wrong-case-and-staged-rename-together", "B18", "B02")
def _(n):
    r = make(n, std_files())
    git(r, "mv", "docs/plan.md", "docs/plan-v2.md")
    return r, pre(r, ["- [plan](docs/plan.md)", "- `DOCS/Notes.md`"]), None


# ----------------------------------------------------------------------------------------------------- runner

def package_of(src):
    """The importable package of a source tree: the baseline (v0.2.0 and a4b71ec) uses `siftelo`, the Exetav candidate `exetav`."""
    return "exetav" if (Path(src) / "exetav").is_dir() else "siftelo"


def run(src, repo, handoff, manifest, fmt):
    pkg = package_of(src)
    args = ["--project-root", str(repo), "--handoff", handoff, "--format", fmt]
    if manifest:
        args += ["--manifest", manifest]
    if OVERLAY and not REAL_INSENSITIVE:
        # Same as `python -m <package>`, after installing the overlay (runpy does what -m does).
        launcher = ("import runpy, sys; sys.path.insert(0, %r); import case_overlay; case_overlay.install(); "
                    "runpy.run_module(%r, run_name='__main__', alter_sys=True)" % (str(HERE), pkg))
        cmd = [sys.executable, "-c", launcher, *args]
    else:
        cmd = [sys.executable, "-m", pkg, *args]
    env = dict(os.environ, PYTHONPATH=str(src), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding="utf-8", errors="surrogateescape")
    return Run(p.returncode, p.stdout, p.stderr)


def load_next_steps():
    sys.path.insert(0, str(new_src))
    try:
        from exetav.report import _NEXT_STEPS_BY_STATUS
        return dict(_NEXT_STEPS_BY_STATUS)
    finally:
        sys.path.remove(str(new_src))


def main():
    next_steps = load_next_steps()
    verdicts, started = [], time.time()
    for name, categories, builder in CASES:
        if ONLY is not None and name not in ONLY:
            continue
        repo, handoff_text, manifest_text = builder(name)
        if handoff_text is not None:
            (repo / "handoff.md").write_text(handoff_text, encoding="utf-8", newline="\n")
        if manifest_text:
            (repo / "manifest.json").write_text(manifest_text, encoding="utf-8", newline="\n")
        if (repo / ".git").exists():
            hide(repo, "handoff.md", "manifest.json")
        man = "manifest.json" if manifest_text else None
        runs = {(label, fmt): run(src, repo, "handoff.md", man, fmt)
                for label, src in (("base", base_src), ("new", new_src)) for fmt in ("json", "markdown")}
        categories, e01_expected = effective_declaration(name, categories, E01_EXPECTED.get(name),
                                                         case_insensitive=INSENSITIVE)
        needs_insensitive = "B18" in categories  # a wrong-case reference resolves only on a case-insensitive file system
        verdicts.append(compare_case(name, categories, runs, next_steps=next_steps,
                                     require_change=INSENSITIVE or not needs_insensitive,
                                     e01_expected=e01_expected))
    if ONLY is not None and not verdicts:
        sys.exit(f"no case matches --only {sorted(ONLY)}")

    n_ident = sum(1 for v in verdicts if v.identical)
    n_exp = sum(1 for v in verdicts if not v.identical and not v.violations)
    n_bad = sum(1 for v in verdicts if v.violations)
    lines = ["# Siftelo differential test (strengthened harness, SIF-DEV-002A R03)", "",
             f"baseline source: `{base_src}`  \nnew source: `{new_src}`  \nPython {sys.version.split()[0]}, "
             f"{subprocess.run(['git', '--version'], capture_output=True, text=True).stdout.strip()}; "
             f"scratch file system is {'case-insensitive' if REAL_INSENSITIVE else 'case-sensitive'}"
             + ("; case-insensitive resolution is SIMULATED by case_overlay.py (--case-overlay)"
                if OVERLAY and not REAL_INSENSITIVE else ""), "",
             f"cases: {len(verdicts)}; identical: {n_ident}; expected differences: {n_exp}; "
             f"**UNEXPECTED: {n_bad}**; wall time {time.time() - started:.0f} s", "",
             "Every case runs 4 processes (v0.2.0 and new, JSON and Markdown). Identical means stdout, stderr and the "
             "exit code of all four are byte-identical.", "",
             "| case | declared | result | detail |", "|---|---|---|---|"]
    for v in verdicts:
        decl = "/".join(sorted(v.categories)) or "-"
        detail = "; ".join(v.violations)[:200] if v.violations else ("; ".join(v.notes) or "")
        lines.append(f"| {v.name} | {decl} | {v.label} | {detail} |")
    lines += ["", "## Differences of every non-identical case", ""]
    for v in verdicts:
        if v.identical:
            continue
        lines.append(f"### {v.name} [{'/'.join(sorted(v.categories)) or 'undeclared'}] -> {v.label}")
        for item in v.violations:
            lines.append(f"- VIOLATION: {item}")
        for item in v.differences:
            lines.append(f"- {item}")
        lines.append("")
    (out / f"{PREFIX}-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / f"{PREFIX}-results.json").write_text(json.dumps(
        [{"case": v.name, "declared": sorted(v.categories), "result": v.label, "violations": v.violations,
          "notes": v.notes, "differences": v.differences} for v in verdicts], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print("\n".join(lines[:9 + len(verdicts) + 1]))
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
