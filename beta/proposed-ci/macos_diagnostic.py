"""Bounded macOS diagnostic for findings R09 and R10 (SIF-DEV-005A). Standard library only; not part of the product.

It runs in the optional macOS jobs of `.github/workflows/ci-manual-validation.yml`, BEFORE the validation driver, and
PRINTS MEASUREMENTS. It works only in temporary directories it creates, with harmless synthetic repositories and names;
it never writes into the checkout, never uses the network, installs nothing, and runs every Git call with the system and
global configuration switched off.

    python beta/proposed-ci/macos_diagnostic.py --candidate-src src [--baseline-src <v0.2.0 src>]
                                                 [--race-runs 10] [--deadline 420]

Result (last line, and exit status):
    DIAGNOSTIC RESULT: CONCLUSIVE   exit 0  every required measurement was made and no finding about Exetav was observed
    DIAGNOSTIC RESULT: FINDING      exit 1  a measurement shows Exetav (candidate) doing something it must not do
    DIAGNOSTIC RESULT: INCONCLUSIVE exit 2  a required measurement could not be made (error, time limit, unexpected output)
INCONCLUSIVE and FINDING win over CONCLUSIVE; a measurement error is never reported as success.

Bounds: every subprocess has a time limit (30 s), the repetition count is capped (20), and the whole run has a deadline.

R09  Does Git store ONE or TWO index entries for a composed (U+00E9) and a decomposed (U+0065 U+0301) spelling when the
     name reaches Git (a) as an `update-index --cacheinfo` ARGUMENT (the method of the original test that failed on
     macOS), (b) on stdin through `update-index -z --index-info`, (c) from real working-tree files through `git add`,
     each with core.precomposeunicode true, false and as Git defaults it? What bytes do `ls-files -z` and
     `status --porcelain=v1 -z` print, and does Exetav's `_parse_status_z` return exactly them?
R10  With a genuine linked-worktree fixture holding a `config.worktree`, does the candidate (and the supported v0.2.0
     baseline) refuse to run `git status`? Recorded: fixture presence and metadata paths before and after, the Git
     commands each product ran (trace2), and `status_inspected`. A hand-made, gitdir-less entry (the old fixture) is
     measured as a control. NO CAUSE IS ASSERTED for the original macOS failure; the numbers are observations.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

NFC = "docs/café.txt"
NFD = "docs/café.txt"
assert NFC != NFD and unicodedata.normalize("NFC", NFD) == NFC
SUBPROCESS_TIMEOUT = 30
MAX_RACE_RUNS = 20

BASE_ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
BASE_ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
IDENT = ["-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
         "-c", "core.autocrlf=false"]
NO_MAINTENANCE = ["-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "gc.autoDetach=false"]


class Inconclusive(Exception):
    """A required measurement could not be made."""


class Run:
    def __init__(self, deadline_seconds: float) -> None:
        self.deadline = time.monotonic() + deadline_seconds
        self.inconclusive: list[str] = []
        self.findings: list[str] = []
        self.facts: dict[str, object] = {}

    def say(self, label: str, value: object = "") -> None:
        print(f"{label}: {value}" if value != "" else label, flush=True)

    def need_time(self) -> None:
        if time.monotonic() > self.deadline:
            raise Inconclusive("the overall deadline was reached")


RUN: Run


def proc(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None, stdin: bytes | None = None,
         check: bool = True) -> subprocess.CompletedProcess:
    RUN.need_time()
    try:
        done = subprocess.run(cmd, cwd=cwd, env=env or BASE_ENV, input=stdin, capture_output=True,
                              timeout=SUBPROCESS_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise Inconclusive(f"timed out after {SUBPROCESS_TIMEOUT}s: {' '.join(cmd[:6])}") from exc
    except OSError as exc:
        raise Inconclusive(f"could not start {cmd[0]}: {exc}") from exc
    if check and done.returncode:
        raise Inconclusive(f"exit {done.returncode}: {' '.join(cmd[:8])}: {done.stderr.decode('utf-8', 'replace')[:300]}")
    return done


def git(repo: Path, *args: str, stdin: bytes | None = None, ident: bool = True, check: bool = True) -> bytes:
    return proc(["git", *(IDENT if ident else []), *args], cwd=repo, stdin=stdin, check=check).stdout


def hexs(data: bytes) -> str:
    return data.hex()


def section(name: str) -> None:
    print(f"\n===== {name} =====", flush=True)


def environment() -> None:
    section("environment")
    for label, value in (("platform", platform.platform()), ("machine", platform.machine()),
                         ("python", platform.python_version()), ("filesystem encoding", sys.getfilesystemencoding()),
                         ("TMPDIR", os.environ.get("TMPDIR"))):
        RUN.say(label, value)
    RUN.say("git", proc(["git", "--version"]).stdout.decode().strip())
    if platform.system() == "Darwin":
        done = proc(["sw_vers"], check=False)
        RUN.say("sw_vers", done.stdout.decode().replace("\n", " | "))


# ----------------------------------------------------------------------------------------------------------------- R09
def new_repo(base: Path, name: str) -> Path:
    repo = base / name
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main", ident=False)
    (repo / "docs").mkdir()
    (repo / "docs" / "keep.txt").write_text("keep\n")
    git(repo, *NO_MAINTENANCE, "add", "-A")
    git(repo, *NO_MAINTENANCE, "commit", "-q", "-m", "base")
    return repo


def index_names(repo: Path, pre: str | None) -> list[bytes]:
    cfg = [] if pre is None else ["-c", f"core.precomposeunicode={pre}"]
    raw = git(repo, *cfg, "ls-files", "-z", "--", "docs", ident=False)
    return sorted(e for e in raw.split(b"\x00") if e.startswith(b"docs/caf"))


def status_z(repo: Path, pre: str | None) -> bytes:
    cfg = [] if pre is None else ["-c", f"core.precomposeunicode={pre}"]
    return git(repo, *cfg, "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all", ident=False)


def stage(repo: Path, method: str, pre: str | None) -> None:
    cfg = [] if pre is None else ["-c", f"core.precomposeunicode={pre}"]
    blob = git(repo, "rev-parse", "HEAD:docs/keep.txt", ident=False).decode().strip()
    if method == "argv-cacheinfo":
        for name in (NFC, NFD):   # the method of the original test: the name is a command-line ARGUMENT
            git(repo, *cfg, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", ident=False)
    elif method == "stdin-index-info":
        payload = b"".join(f"100644 {blob}\t".encode() + n.encode("utf-8") + b"\x00" for n in (NFC, NFD))
        git(repo, *cfg, "update-index", "--add", "-z", "--index-info", stdin=payload, ident=False)
    elif method == "working-tree-files":
        for name in (NFC, NFD):
            (repo / name).write_bytes(b"x")
        git(repo, *cfg, "add", "-A", ident=False)
    else:
        raise Inconclusive(f"unknown staging method {method}")


def classify(entries: list[bytes]) -> str:
    expected = sorted([NFC.encode(), NFD.encode()])
    if sorted(entries) == expected:
        return "two-exact-entries"
    if len(entries) == 1 and entries[0] in expected:
        return "one-entry:" + ("composed" if entries[0] == NFC.encode() else "decomposed")
    return f"UNEXPECTED({len(entries)} entries)"


def parse_ours(candidate_src: Path, data: bytes) -> list[str]:
    sys.path.insert(0, str(candidate_src))
    from exetav import gitinspect  # type: ignore
    return sorted(f.path for f in gitinspect._parse_status_z(data))


def r09(base: Path, candidate_src: Path) -> None:
    section("R09 composed and decomposed names: how many index entries does Git hold?")
    probe = base / "fsprobe"
    probe.mkdir()
    for name in (NFC, NFD):
        (probe / Path(name).name).write_bytes(b"x")
    listed = sorted(os.listdir(probe))
    RUN.say("file system: created names (hex)", [hexs(Path(n).name.encode()) for n in (NFC, NFD)])
    RUN.say("file system: os.listdir returned (hex)", [hexs(n.encode("utf-8", "surrogateescape")) for n in listed])
    RUN.say("file system: distinct entries", len(listed))
    table = []
    for method in ("argv-cacheinfo", "stdin-index-info", "working-tree-files"):
        for pre in (None, "true", "false"):
            label = f"{method} / precomposeunicode={pre or 'default'}"
            try:
                repo = new_repo(base, f"r09-{method}-{pre or 'default'}")
                local = git(repo, "config", "--local", "--get", "core.precomposeunicode", ident=False, check=False)
                stage(repo, method, pre)
                entries, raw = index_names(repo, pre), status_z(repo, pre)
                ours = parse_ours(candidate_src, raw)
                git_names = sorted(rec[3:].decode("utf-8", "surrogateescape") for rec in raw.split(b"\x00")
                                   if rec and rec[3:].startswith(b"docs/caf"))
                same = [o for o in ours if o.startswith("docs/caf")] == git_names
                verdict = classify(entries)
                table.append((label, verdict, same))
                RUN.say(f"[{label}] repo core.precomposeunicode after init", local.decode().strip() or "(unset)")
                RUN.say(f"[{label}] ls-files -z hex", [hexs(e) for e in entries])
                RUN.say(f"[{label}] status -z hex", hexs(raw))
                RUN.say(f"[{label}] index", verdict)
                RUN.say(f"[{label}] Exetav parser returns exactly Git's names", same)
                if not same:
                    RUN.findings.append(f"R09 [{label}]: _parse_status_z returned {ours!r}, Git's raw bytes name {git_names!r}")
                if not git_names:
                    raise Inconclusive(f"[{label}] status -z reported no staged name: the oracle would be vacuous")
            except Inconclusive as exc:
                RUN.inconclusive.append(f"R09 [{label}]: {exc}")
                RUN.say(f"[{label}] NOT MEASURED", exc)
    RUN.facts["r09"] = [{"scenario": a, "index": b, "parser_exact": c} for a, b, c in table]
    unexpected = [t for t in table if t[1].startswith("UNEXPECTED")]
    if unexpected:
        RUN.say("R09 note: scenarios with an unexpected number of entries (reported, not hidden)", unexpected)


# ----------------------------------------------------------------------------------------------------------------- R10
SHIM_SUPPORTED = os.name == "posix"


def make_shim(directory: Path, log: Path) -> Path:
    """A `git` wrapper that appends one tab-separated line per call, then runs the real Git. POSIX only: it is how this
    script learns whether the product ran `git status` (the product starts Git as `git`, through PATH, with an
    environment that removes GIT_* variables, so GIT_TRACE2 cannot be used)."""
    real = proc(["sh", "-c", "command -v git"]).stdout.decode().strip()
    if not real:
        raise Inconclusive("cannot locate the real git for the shim")
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "git"
    lines = ["#!/bin/sh",
             "{ for a in \"$@\"; do printf '%s\\t' \"$a\"; done; printf '\\n'; } >> " + shell_quote(str(log)),
             "exec " + shell_quote(real) + " \"$@\""]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    script.chmod(0o755)
    return directory


def shell_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def status_count(log: Path) -> int:
    if not log.is_file():
        return 0
    return sum(1 for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if "status" in line.split("\t"))


def metadata_listing(repo: Path) -> list[str]:
    root = repo / ".git" / "worktrees"
    if not root.is_dir():
        return []
    return sorted(p.relative_to(root).as_posix() + ("/" if p.is_dir() else "") for p in root.rglob("*"))


def package_of(src: Path) -> str:
    """Select the entry point of this source tree, not of the other product."""
    packages = [name for name in ("exetav", "siftelo") if (src / name).is_dir()]
    if len(packages) != 1 or not (src / packages[0] / "__main__.py").is_file():
        raise Inconclusive("source must contain exactly one of exetav or siftelo with __main__.py")
    return packages[0]


def run_product(src: Path, repo: Path, work: Path) -> dict:
    package = package_of(src)
    env = dict(BASE_ENV, PYTHONPATH=str(src), PYTHONDONTWRITEBYTECODE="1")
    log = work / "git-calls.log"
    if SHIM_SUPPORTED:
        shim = make_shim(work / "shim", log)
        env["PATH"] = str(shim) + os.pathsep + env.get("PATH", "")
    done = proc([sys.executable, "-m", package, "--project-root", str(repo), "--handoff", "handoff.md",
                 "--format", "json"], env=env, check=False)
    if done.returncode not in (0, 1, 3):
        raise Inconclusive(f"{package} exit {done.returncode}: {done.stderr.decode('utf-8', 'replace')[:300]}")
    try:
        repo_part = json.loads(done.stdout.decode("utf-8"))["repository"]
    except (ValueError, KeyError) as exc:
        raise Inconclusive(f"{package} output is not the expected JSON: {exc}") from exc
    calls = None
    if SHIM_SUPPORTED:
        if not log.is_file():
            raise Inconclusive("the git shim was never called: the product did not use it, so whether status ran is unknown")
        calls = status_count(log)
    return {"exit": done.returncode, "status_inspected": repo_part.get("status_inspected"),
            "status_skip_reason": repo_part.get("status_skip_reason"), "blocked_reason": repo_part.get("blocked_reason"),
            "git_status_commands": calls, "git_status_trace": "shim" if SHIM_SUPPORTED else "not available on this platform"}


def genuine_fixture(base: Path, name: str) -> tuple[Path, Path]:
    outer = base / name / "dir[x]"
    outer.mkdir(parents=True)
    repo = outer / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main", ident=False)
    (repo / "a.md").write_text("a\n")
    git(repo, *NO_MAINTENANCE, "add", "-A")
    git(repo, *NO_MAINTENANCE, "commit", "-q", "-m", "base")
    git(repo, *NO_MAINTENANCE, "worktree", "add", "-q", "--detach", str(outer / "w1"), "HEAD")
    marker = repo / ".git" / "worktrees" / "w1" / "config.worktree"
    if not marker.parent.is_dir():
        raise Inconclusive("git worktree add did not create .git/worktrees/w1")
    marker.write_text("[core]\n\tbare = false\n", encoding="utf-8", newline="\n")
    head = git(repo, "rev-parse", "HEAD", ident=False).decode().strip()
    (repo / "handoff.md").write_text(f"Branch: main\nHEAD: {head}\n")
    return repo, marker


def fragile_fixture(base: Path, name: str, maintenance_off: bool) -> tuple[Path, Path]:
    outer = base / name / "dir[x]"
    outer.mkdir(parents=True)
    repo = outer / "repo"
    repo.mkdir()
    extra = NO_MAINTENANCE if maintenance_off else []
    git(repo, "init", "-q", "-b", "main", ident=False)
    (repo / "a.md").write_text("a\n")
    git(repo, *extra, "add", "-A")
    git(repo, *extra, "commit", "-q", "-m", "base")
    marker = repo / ".git" / "worktrees" / "w1" / "config.worktree"
    marker.parent.mkdir(parents=True)
    marker.write_text("[core]\n\tbare = false\n", encoding="utf-8", newline="\n")
    head = git(repo, "rev-parse", "HEAD", ident=False).decode().strip()
    (repo / "handoff.md").write_text(f"Branch: main\nHEAD: {head}\n")
    return repo, marker


def r10_genuine(base: Path, products: dict[str, Path]) -> None:
    section("R10.a genuine linked-worktree fixture: does each product refuse to run `git status`?")
    for name, src in products.items():
        label = f"genuine-fixture/{name}"
        try:
            repo, marker = genuine_fixture(base, f"r10a-{name}")
            before = {"marker_present": marker.is_file(), "metadata": metadata_listing(repo)}
            result = run_product(src, repo, base / f"work-{name}")
            after = {"marker_present": marker.is_file(), "metadata": metadata_listing(repo)}
            RUN.say(f"[{label}] fixture before", json.dumps(before))
            RUN.say(f"[{label}] fixture after", json.dumps(after))
            RUN.say(f"[{label}] product result", json.dumps(result))
            RUN.facts.setdefault("r10_genuine", {})[name] = {"before": before, "after": after, **result}
            if not (before["marker_present"] and after["marker_present"]):
                raise Inconclusive(f"[{label}] the fixture file was not present throughout (before {before['marker_present']}, "
                                   f"after {after['marker_present']}): the boundary was not tested")
            ignored = result["status_inspected"] or bool(result["git_status_commands"])
            if ignored:
                message = (f"R10 [{label}]: a config.worktree file was present throughout, yet status_inspected="
                           f"{result['status_inspected']} and `git status` ran {result['git_status_commands']} time(s)")
                (RUN.findings if name == "candidate" else RUN.facts.setdefault("baseline_differs", [])).append(message)
                RUN.say(f"[{label}] FINDING" if name == "candidate" else f"[{label}] baseline behaves differently", message)
        except Inconclusive as exc:
            RUN.inconclusive.append(f"R10 {label}: {exc}")
            RUN.say(f"[{label}] NOT MEASURED", exc)


def r10_control(base: Path, candidate: Path, runs: int) -> None:
    section(f"R10.b control: the old hand-made `.git/worktrees/w1` (no gitdir file), {runs} runs per setting")
    try:
        repo, marker = fragile_fixture(base, "r10b-prune-probe", True)
        dry = proc(["git", "worktree", "prune", "-n", "-v"], cwd=repo, check=False)
        RUN.say("`git worktree prune -n -v` on the hand-made entry", (dry.returncode, dry.stdout.decode().strip(),
                                                                   dry.stderr.decode().strip()))
        RUN.say("marker still present after the dry run", marker.exists())
        for maintenance_off in (False, True):
            lost_before_audit = status_true = 0
            for i in range(runs):
                repo, marker = fragile_fixture(base, f"r10b-{maintenance_off}-{i}", maintenance_off)
                time.sleep(0.2)
                present = marker.exists()
                lost_before_audit += 0 if present else 1
                result = run_product(candidate, repo, base / f"work-ctl-{maintenance_off}-{i}")
                status_true += 1 if result["status_inspected"] else 0
            RUN.say(f"control, maintenance {'disabled' if maintenance_off else 'default'}",
                    f"marker already gone before the audit in {lost_before_audit} of {runs} runs; "
                    f"status_inspected True in {status_true} of {runs} runs")
            RUN.facts.setdefault("r10_control", {})["maintenance_disabled" if maintenance_off else "default"] = {
                "runs": runs, "marker_gone_before_audit": lost_before_audit, "status_inspected_true": status_true}
        time.sleep(1.0)   # let any detached background Git finish before the temporary directory is removed
    except Inconclusive as exc:
        RUN.inconclusive.append(f"R10 control: {exc}")
        RUN.say("[control] NOT MEASURED", exc)


def main() -> int:
    global RUN
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--candidate-src", type=Path, required=True)
    parser.add_argument("--baseline-src", type=Path, default=None)
    parser.add_argument("--race-runs", type=int, default=10)
    parser.add_argument("--deadline", type=float, default=420.0)
    args = parser.parse_args()
    RUN = Run(min(args.deadline, 900.0))
    runs = max(1, min(args.race_runs, MAX_RACE_RUNS))
    candidate = args.candidate_src.resolve()
    products = {"candidate": candidate}
    if args.baseline_src is not None:
        products["baseline-v0.2.0"] = args.baseline_src.resolve()
    try:
        environment()
        with tempfile.TemporaryDirectory(prefix="exetav-diag-") as t:
            base = Path(t)
            for step in (lambda: r09(base, candidate), lambda: r10_genuine(base, products),
                         lambda: r10_control(base, candidate, runs)):
                try:
                    step()
                except Inconclusive as exc:
                    RUN.inconclusive.append(str(exc))
                    RUN.say("STEP ABORTED", exc)
    except Inconclusive as exc:
        RUN.inconclusive.append(str(exc))
    section("summary")
    print("DIAGNOSTIC-FACTS " + json.dumps(RUN.facts, sort_keys=True, default=str), flush=True)
    for item in RUN.findings:
        print(f"FINDING: {item}")
    for item in RUN.inconclusive:
        print(f"INCONCLUSIVE: {item}")
    if RUN.inconclusive:
        print("DIAGNOSTIC RESULT: INCONCLUSIVE")
        return 2
    if RUN.findings:
        print("DIAGNOSTIC RESULT: FINDING")
        return 1
    print("DIAGNOSTIC RESULT: CONCLUSIVE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
