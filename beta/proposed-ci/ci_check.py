"""CI driver for Exetav. Run by .github/workflows/ci-manual-validation.yml (manual trigger only).

It is run by that workflow, and can also be run locally. It is written to behave the same on Windows, Linux and
macOS:

- every external command is a list of arguments run without a shell;
- every path is built with pathlib and every Python call uses sys.executable;
- each Exetav command and demo builder has an expected exit code, and any other code fails the job;
- nothing is downloaded: the wheel is installed with --no-index, and the build uses the setuptools that is
  already installed (the workflow installs a pinned version first; see beta/CI-PLAN.md and
  beta/BUILD-PROCEDURE.md).

Usage, from the repository root:

    python beta/proposed-ci/ci_check.py --artifacts <new-or-empty-directory>

The artifacts directory receives the wheel, the source distribution, SHA256SUMS.txt (those two files only),
BUILD-REPORT.json, the demo reports, and one verbose test log plus one skip inventory per test run. Everything else
is written to a temporary directory that is removed at the end.

Build inputs (SIF-DEV-003, SIF-B14). The wheel bytes depend on the line endings of the build inputs, and Git for
Windows checks files out with CRLF when core.autocrlf is true. The committed content is LF. So that the same commit
gives the same wheel on any checkout, the clean copy that is built from is made with LF line endings (CRLF in text
files is converted to LF; `--line-endings preserve` disables that and is for diagnosis only). A wheel built from
this driver on a CRLF Windows checkout is byte-identical to one built from `git archive` of the same commit (with
core.autocrlf=false) on the same operating system. See beta/BUILD-PROCEDURE.md for the scope of that claim.
"""

from __future__ import annotations

import argparse
import base64
import email.parser
import gzip
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv
import zipfile
from pathlib import Path

NAME = "exetav"  # the distribution name, the importable package and the console command; nothing named `siftelo` is shipped
REPO = Path(__file__).resolve().parents[2]


def read_version(repo: Path) -> str:
    with (repo / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]["version"]


VERSION = read_version(REPO)
WHEEL_NAME = f"{NAME}-{VERSION}-py3-none-any.whl"
SDIST_NAME = f"{NAME}-{VERSION}.tar.gz"
TIMEOUT_SECONDS = 900          # any single command except a test run
TEST_TIMEOUT_SECONDS = 3600    # one full unittest run (about 15 minutes on a busy Windows 11 machine)
DIFFERENTIAL_TIMEOUT_SECONDS = 3600

# PEP 440 canonical form, restricted to what Exetav may publish (final, aN, bN, rcN, .postN, .devN).
CANONICAL_VERSION = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*))*((a|b|rc)(0|[1-9][0-9]*))?"
                               r"(\.post(0|[1-9][0-9]*))?(\.dev(0|[1-9][0-9]*))?$")

# Files the sdist includes (see MANIFEST.in). The clean copy used for the build must contain the same inputs.
INPUT_FILES = ["README.md", "LICENSE", "NOTICE", "SECURITY.md", "CONTRIBUTING.md", "pyproject.toml", "MANIFEST.in"]
INPUT_DIRS = ["src", "tests", "examples"]
TEXT_SUFFIXES = {".py", ".md", ".toml", ".txt", ".json", ".in", ".yml", ".yaml", ".cfg", ".invalid"}
TEXT_NAMES = {"LICENSE", "NOTICE", "MANIFEST.in"}

BUILD_SNIPPET = (
    "import os, sys\n"
    "from setuptools import build_meta\n"
    "out = sys.argv[1]\n"
    "os.makedirs(out, exist_ok=True)\n"
    "print(build_meta.build_sdist(out))\n"
    "print(build_meta.build_wheel(out))\n"
)
WHEEL_ONLY_SNIPPET = (
    "import os, sys\n"
    "from setuptools import build_meta\n"
    "out = sys.argv[1]\n"
    "os.makedirs(out, exist_ok=True)\n"
    "print(build_meta.build_wheel(out))\n"
)

# Content that must never be in a distribution. Credential patterns fail the run. Local-path patterns are
# reported (and fail the run unless the file is in LOCAL_PATH_ALLOWED, which holds test fixtures that need them).
CREDENTIAL_PATTERNS = {
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "PyPI token": re.compile(r"\bpypi-AgE[A-Za-z0-9_\-]{20,}"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
}
LOCAL_PATH_PATTERNS = {
    "Windows user path": re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9_.-]+", re.IGNORECASE),
    "Windows development path": re.compile(r"\b[A-Za-z]:[\\/](?:open-source|projects|dev)[\\/]", re.IGNORECASE),
    "POSIX home path": re.compile(r"(?<![\w.])/(?:home|Users)/[A-Za-z0-9_.-]+/"),
}
FORBIDDEN_COMPONENTS = {"__pycache__", ".git", ".github", ".env", "evidence", "evaluation", "proposed-ci", "build",
                        "dist", "node_modules", ".venv", "venv"}
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".pem", ".key", ".pfx", ".zip", ".whl", ".gif", ".mp4", ".png", ".log")


class CheckFailed(Exception):
    """A check did not produce the expected result. `proc` is the finished process, when there was one."""

    def __init__(self, message: str, proc: subprocess.CompletedProcess | None = None) -> None:
        super().__init__(message)
        self.proc = proc


REPORT: dict = {"checks": []}
PASSED_STEPS: list[str] = []   # every "ok" line printed so far (SIF-DEV-005 R12: kept for the failure evidence)


def log(message: str) -> None:
    print(message, flush=True)
    if message.startswith("ok "):
        PASSED_STEPS.append(message[3:].strip())


def record(name: str, ok: bool = True, **detail) -> None:
    REPORT["checks"].append({"name": name, "ok": ok, **detail})


def run(label: str, argv: list[str], *, expect: int = 0, cwd: Path | None = None,
        env: dict[str, str] | None = None, timeout: int = TIMEOUT_SECONDS,
        log_to: Path | None = None) -> subprocess.CompletedProcess:
    """Run one command without a shell and require exactly the expected exit code.

    `log_to` (SIF-DEV-005 R12): the complete stdout and stderr are written there BEFORE the exit code is judged, so a
    failing step leaves its whole output behind, not only the 30 lines the error message quotes. A timeout leaves
    nothing to write (the process is gone), and says so in the exception.
    """
    full_env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if env:
        full_env.update(env)
    proc = subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=full_env, timeout=timeout, shell=False)
    if log_to is not None:
        log_to.write_text(f"# {label}\n# argv: {argv}\n# exit code: {proc.returncode} (expected {expect})\n"
                          f"## stdout\n{proc.stdout}\n## stderr\n{proc.stderr}", encoding="utf-8", newline="\n")
    if proc.returncode != expect:
        tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-30:])
        raise CheckFailed(f"{label}: expected exit {expect}, got {proc.returncode}\n{tail}", proc)
    log(f"ok   {label}: exit {proc.returncode}")
    return proc


SKIP_LINE = re.compile(r"^(?P<head>.*?) \.\.\. skipped (?P<reason>.*)$")
TEST_ID = re.compile(r"\((?P<id>[\w.]+)\)\s*$")
RAN_LINE = re.compile(r"^Ran (?P<n>\d+) tests? in (?P<s>[\d.]+)s")
RESULT_LINE = re.compile(r"^(?P<verdict>OK|FAILED)(?: \((?P<detail>[^)]*)\))?$")


def summarise_unittest(output: str) -> dict:
    """Parse `python -m unittest -v` output into counts and the per-test skip list (id, reason)."""
    lines = output.splitlines()
    ran = seconds = verdict = None
    detail = {}
    skips: list[tuple[str, str]] = []
    for index, line in enumerate(lines):
        match = RAN_LINE.match(line)
        if match:
            ran, seconds = int(match["n"]), float(match["s"])
        match = RESULT_LINE.match(line)
        if match:
            verdict = match["verdict"]
            for part in (match["detail"] or "").split(","):
                if "=" in part:
                    key, _, value = part.strip().partition("=")
                    detail[key] = int(value)
        match = SKIP_LINE.match(line)
        if match:
            head = match["head"]
            ident = TEST_ID.search(head) or (TEST_ID.search(lines[index - 1]) if index else None)
            skips.append((ident["id"] if ident else head.strip(), match["reason"]))
    return {"ran": ran, "seconds": seconds, "verdict": verdict, "counts": detail, "skips": sorted(skips)}


# SIF-DEV-007 (R15). The only skip that the extracted sdist may add: it does not carry beta/proposed-ci. Both the test
# identity and the reason are compared exactly (the reason as `unittest -v` prints it, with its quotes).
SDIST_ONLY_SKIP = ("test_sif_003_version_consistency.VersionConsistency.test_ci_driver_reads_the_same_version",
                   "'beta/proposed-ci/ci_check.py is not part of the source distribution'")


def _skips_by_identity(entries: list[str], side: str, problems: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for entry in entries:
        ident, separator, reason = entry.partition(" | ")
        if not separator or not ident.strip() or ident != ident.strip():
            problems.append(f"{side}: malformed skip entry {entry!r}")
        elif ident in found:
            problems.append(f"{side}: test {ident} is listed as skipped more than once")
        else:
            found[ident] = reason
    return found


def compare_skip_inventories(repo_skips: list[str], sdist_skips: list[str]) -> list[str]:
    """Compare the skip lists of the repository run and the extracted-sdist run ("<test id> | <reason>" entries).

    Returns the problems found; an empty list means the two runs skipped the same tests for the same reasons, plus at
    most the one documented sdist-only skip (SDIST_ONLY_SKIP). Tests are matched by exact identity and reasons by exact
    text: nothing is normalized, so a reason that differs (for example one that embeds a changing path) is reported.
    """
    problems: list[str] = []
    repo = _skips_by_identity(repo_skips, "repository", problems)
    sdist = _skips_by_identity(sdist_skips, "sdist", problems)
    expected_ident, expected_reason = SDIST_ONLY_SKIP
    for ident in sorted(repo.keys() - sdist.keys()):
        problems.append(f"skipped only in the repository run: {ident} | {repo[ident]}")
    for ident in sorted(sdist.keys() - repo.keys()):
        if ident == expected_ident and sdist[ident] == expected_reason:
            continue
        problems.append(f"skipped only in the sdist run: {ident} | {sdist[ident]}")
    for ident in sorted(repo.keys() & sdist.keys()):
        if repo[ident] != sdist[ident]:
            problems.append(f"different skip reason for {ident}: repository {repo[ident]!r} / sdist {sdist[ident]!r}")
    return problems


def run_tests(label: str, cwd: Path, artifacts: Path) -> dict:
    """Run the unit tests verbosely, keep the log and the skip inventory, and fail on any failure or error."""
    stem = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    try:
        proc = run(label, [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=cwd,
                   timeout=TEST_TIMEOUT_SECONDS)
    except CheckFailed as exc:
        # SIF-DEV-005 R12: a failed run still leaves its verbose log, its counts and the skips it did record.
        if exc.proc is not None:
            (artifacts / f"test-log-{stem}.txt").write_text(exc.proc.stderr, encoding="utf-8", newline="\n")
            failed = summarise_unittest(exc.proc.stderr)
            (artifacts / f"skip-inventory-{stem}.txt").write_text(
                f"# {label}: FAILED RUN (partial evidence), ran {failed['ran']}, verdict {failed['verdict']}, "
                f"counts {failed['counts']}, python {platform.python_version()}, {platform.system()}\n# test | reason\n"
                + "".join(f"{i} | {r}\n" for i, r in failed["skips"]), encoding="utf-8", newline="\n")
            REPORT.setdefault("tests", []).append({"label": label, "ran": failed["ran"], "verdict": failed["verdict"],
                                                   "counts": failed["counts"], "seconds": failed["seconds"],
                                                   "skipped_tests": [f"{i} | {r}" for i, r in failed["skips"]]})
        raise
    summary = summarise_unittest(proc.stderr)
    (artifacts / f"test-log-{stem}.txt").write_text(proc.stderr, encoding="utf-8", newline="\n")
    skipped = summary["counts"].get("skipped", 0)
    if summary["verdict"] != "OK" or summary["ran"] is None or len(summary["skips"]) != skipped:
        raise CheckFailed(f"{label}: unexpected test summary {summary['verdict']!r}, ran {summary['ran']}, "
                          f"skipped {skipped}, skip lines {len(summary['skips'])}")
    inventory = [f"# {label}: ran {summary['ran']}, skipped {skipped}, python {platform.python_version()}, "
                 f"{platform.system()}", "# test | reason"]
    inventory += [f"{ident} | {reason}" for ident, reason in summary["skips"]]
    (artifacts / f"skip-inventory-{stem}.txt").write_text("\n".join(inventory) + "\n", encoding="utf-8", newline="\n")
    log(f"     Ran {summary['ran']} tests in {summary['seconds']}s, OK, skipped={skipped} "
        f"(log and per-test skip inventory written)")
    return {"label": label, **{k: summary[k] for k in ("ran", "seconds", "verdict", "counts")},
            "skipped_tests": [f"{i} | {r}" for i, r in summary["skips"]]}


def run_tool_tests(artifacts: Path) -> dict:
    """Tests of this driver, of the evidence step and of the Git download script (SIF-DEV-005 R11, R12).

    They live next to the driver (not in `tests/`) because the source distribution does not carry beta/proposed-ci.
    """
    tools = REPO / "beta" / "proposed-ci"
    proc = run("CI tool self-tests", [sys.executable, "-m", "unittest", "discover", "-s", str(tools), "-p",
                                      "test_ci_tools.py", "-v"], cwd=tools, timeout=TEST_TIMEOUT_SECONDS,
               log_to=artifacts / "ci-tool-tests-log.txt")
    summary = summarise_unittest(proc.stderr)
    if summary["verdict"] != "OK" or summary["ran"] is None:
        raise CheckFailed(f"CI tool self-tests: unexpected summary {summary['verdict']!r}, ran {summary['ran']}")
    (artifacts / "ci-tool-tests-skips.txt").write_text(
        f"# CI tool self-tests: ran {summary['ran']}, skipped {summary['counts'].get('skipped', 0)}\n# test | reason\n"
        + "".join(f"{i} | {r}\n" for i, r in summary["skips"]), encoding="utf-8", newline="\n")
    log(f"     Ran {summary['ran']} CI tool tests, OK, skipped={summary['counts'].get('skipped', 0)}")
    return {"ran": summary["ran"], "counts": summary["counts"], "skipped_tests": [f"{i} | {r}" for i, r in summary["skips"]]}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def is_text_input(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_NAMES


def copy_file(src: Path, dst: Path, line_endings: str, counters: dict) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if line_endings == "lf" and is_text_input(src):
        data = src.read_bytes()
        converted = data.replace(b"\r\n", b"\n")
        if converted != data:
            counters["converted"] += 1
        dst.write_bytes(converted)
        counters["text"] += 1
    else:
        shutil.copyfile(src, dst)
        counters["raw"] += 1


def copy_inputs(repo: Path, dest: Path, line_endings: str = "lf") -> dict:
    """Copy only the distribution inputs into a clean directory (as a clean checkout would).

    With line_endings="lf" (the default) CRLF in text files becomes LF, so a CRLF Windows checkout builds the
    same wheel as an LF checkout. The returned counters say how many files were copied and converted."""
    counters = {"text": 0, "raw": 0, "converted": 0}
    dest.mkdir(parents=True)
    for name in INPUT_FILES:
        copy_file(repo / name, dest / name, line_endings, counters)
    for name in INPUT_DIRS:
        for path in sorted((repo / name).rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            copy_file(path, dest / path.relative_to(repo), line_endings, counters)
    for md in sorted((repo / "beta").glob("*.md")):
        copy_file(md, dest / "beta" / md.name, line_endings, counters)
    return counters


def build_in(tree: Path, out: Path, epoch: str, snippet: str) -> list[str]:
    run_out = run(f"build in {tree.name}", [sys.executable, "-c", snippet, str(out)], cwd=tree,
                  env={"SOURCE_DATE_EPOCH": epoch})
    return run_out.stdout.split()


def record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")


def metadata_of(text: str):
    return email.parser.Parser().parsestr(text)


def scan_text(label: str, members: dict[str, bytes]) -> dict:
    """Scan decoded text members for credentials (fail) and local paths (fail unless allowed)."""
    findings = {"credentials": [], "local_paths": []}
    for member, data in members.items():
        text = data.decode("utf-8", errors="ignore")
        for kind, pattern in CREDENTIAL_PATTERNS.items():
            if pattern.search(text):
                findings["credentials"].append(f"{member}: {kind}")
        for kind, pattern in LOCAL_PATH_PATTERNS.items():
            if pattern.search(text):
                findings["local_paths"].append(f"{member}: {kind}")
    if findings["credentials"] or findings["local_paths"]:
        raise CheckFailed(f"{label}: sensitive content found: {findings}")
    log(f"ok   {label}: no credential patterns and no local development paths")
    return findings


def check_wheel_contents(wheel: Path, repo: Path) -> dict:
    """The wheel holds exactly the package, its metadata and the licence files, and RECORD matches the bytes."""
    dist_info = f"{NAME}-{VERSION}.dist-info"
    expected_modules = {f"{NAME}/{p.name}" for p in (repo / "src" / NAME).glob("*.py")}
    expected = expected_modules | {f"{dist_info}/{n}" for n in (
        "METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "licenses/LICENSE", "licenses/NOTICE")}
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise CheckFailed("wheel has duplicate member names")
        extra, missing = sorted(set(names) - expected), sorted(expected - set(names))
        if extra or missing:
            raise CheckFailed(f"wheel members differ from the expected set: unexpected {extra}, missing {missing}")
        members = {n: zf.read(n) for n in names}
        record_lines = members[f"{dist_info}/RECORD"].decode("utf-8").splitlines()
    recorded = {}
    for line in record_lines:
        path, digest, size = line.rsplit(",", 2)
        recorded[path] = (digest, size)
    for name, data in members.items():
        if name.endswith("/RECORD"):
            if recorded.get(name) != ("", ""):
                raise CheckFailed("RECORD must list itself with empty hash and size")
        elif recorded.get(name) != (record_hash(data), str(len(data))):
            raise CheckFailed(f"RECORD does not match the bytes of {name}")
    if set(recorded) != set(names):
        raise CheckFailed("RECORD does not list exactly the wheel members")
    meta = metadata_of(members[f"{dist_info}/METADATA"].decode("utf-8"))
    problems = []
    if meta["Name"] != NAME:
        problems.append(f"Name {meta['Name']!r}")
    if meta["Version"] != VERSION:
        problems.append(f"Version {meta['Version']!r}")
    if not CANONICAL_VERSION.match(meta["Version"] or ""):
        problems.append("Version is not canonical PEP 440")
    if meta["Requires-Python"] != ">=3.11":
        problems.append(f"Requires-Python {meta['Requires-Python']!r}")
    if meta["License-Expression"] != "Apache-2.0":
        problems.append(f"License-Expression {meta['License-Expression']!r}")
    if sorted(meta.get_all("License-File") or []) != ["LICENSE", "NOTICE"]:
        problems.append(f"License-File {meta.get_all('License-File')!r}")
    if meta.get_all("Requires-Dist"):
        problems.append(f"Requires-Dist (the runtime is dependency-free): {meta.get_all('Requires-Dist')!r}")
    if not (meta.get_all("Project-URL") or []):
        problems.append("no Project-URL")
    if meta["Description-Content-Type"] != "text/markdown":
        problems.append(f"Description-Content-Type {meta['Description-Content-Type']!r}")
    if problems:
        raise CheckFailed(f"wheel METADATA: {problems}")
    entry = members[f"{dist_info}/entry_points.txt"].decode("utf-8")
    if [l for l in entry.splitlines() if l.strip()] != ["[console_scripts]", "exetav = exetav.cli:main"]:
        raise CheckFailed(f"wheel entry points must be exactly exetav = exetav.cli:main, found {entry!r}")
    if members[f"{dist_info}/licenses/LICENSE"] != (repo / "LICENSE").read_bytes().replace(b"\r\n", b"\n"):
        raise CheckFailed("wheel LICENSE differs from the repository LICENSE")
    scan = scan_text("wheel", members)
    log(f"ok   wheel contents: {len(names)} members, exact expected set, RECORD matches, metadata valid "
        f"(Version {meta['Version']}, Requires-Python {meta['Requires-Python']}, no Requires-Dist)")
    return {"members": sorted(names), "metadata_version": meta["Metadata-Version"], "scan": scan,
            "project_urls": meta.get_all("Project-URL")}


def sdist_digest(sdist: Path) -> dict:
    """Digests of one source distribution: archive bytes, decompressed tar bytes, and a canonical member digest."""
    raw = sdist.read_bytes()
    tar_bytes = gzip.decompress(raw)
    rows = []
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tf:
        for member in tf.getmembers():
            body = tf.extractfile(member).read() if member.isfile() else b""
            rows.append((member.name, member.type.decode("ascii", "replace"), member.mode, member.size,
                         hashlib.sha256(body).hexdigest()))
    rows.sort()
    canonical = hashlib.sha256(json.dumps(rows).encode("utf-8")).hexdigest()
    return {"archive_sha256": hashlib.sha256(raw).hexdigest(), "tar_sha256": hashlib.sha256(tar_bytes).hexdigest(),
            "member_digest": canonical, "members": len(rows)}


def check_sdist_contents(sdist: Path, repo: Path) -> dict:
    """The source distribution carries the licence, notice and public documents, and nothing private."""
    root = f"{NAME}-{VERSION}"
    members: dict[str, bytes] = {}
    with tarfile.open(sdist, "r:gz") as tf:
        names = tf.getnames()
        for member in tf.getmembers():
            if member.isfile():
                members[member.name] = tf.extractfile(member).read()
    required = ["LICENSE", "NOTICE", "SECURITY.md", "CONTRIBUTING.md", "README.md", "pyproject.toml", "PKG-INFO",
                "examples/build_demo.py", "examples/deployment-evidence/build_example.py", "src/exetav/cli.py",
                "tests/helpers.py", "beta/START-HERE-EXETAV.md", "beta/START-HERE-SIFTELO.md", "beta/MIGRATING-FROM-SIFTELO.md"]
    missing = [n for n in required if f"{root}/{n}" not in names]
    if missing:
        raise CheckFailed(f"sdist lacks {missing}")
    allowed_top = {"LICENSE", "NOTICE", "SECURITY.md", "CONTRIBUTING.md", "README.md", "MANIFEST.in",
                   "PKG-INFO", "pyproject.toml", "setup.cfg", "beta", "examples", "src", "tests"}
    tops = {n.split("/", 2)[1] for n in names if "/" in n}
    unexpected_top = sorted(tops - allowed_top)
    forbidden = sorted(n for n in names if FORBIDDEN_COMPONENTS & set(n.split("/")) or n.endswith(FORBIDDEN_SUFFIXES))
    if unexpected_top or forbidden:
        raise CheckFailed(f"sdist has unexpected content: top-level {unexpected_top}, forbidden {forbidden[:10]}")
    scan = scan_text("sdist", members)
    log(f"ok   sdist contents: {len(names)} entries, required documents present, top level {sorted(tops)}")
    return {"members": len(names), "top_level": sorted(tops), "scan": scan}


def extract_sdist(sdist: Path, dest: Path) -> Path:
    dest.mkdir(parents=True)
    with tarfile.open(sdist, "r:gz") as tf:
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest, filter="data")
        else:  # Python 3.11.0 to 3.11.3 have no extraction filters; the archive is ours and is checked above.
            tf.extractall(dest)
    roots = [p for p in dest.iterdir() if p.is_dir()]
    if len(roots) != 1:
        raise CheckFailed(f"sdist should extract to one folder, found {len(roots)}")
    return roots[0]


def venv_paths(venv_dir: Path, command: str = NAME) -> tuple[Path, Path]:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe", venv_dir / "Scripts" / f"{command}.exe"
    return venv_dir / "bin" / "python", venv_dir / "bin" / command


def check_demos(sdist_root: Path, work: Path, artifacts: Path, exetav_cmd: Path) -> None:
    demo_builder = sdist_root / "examples" / "build_demo.py"
    ok_dir = work / "demo-ok"
    stale_dir = work / "demo-stale"
    run("demo builder, correct build", [sys.executable, str(demo_builder), str(ok_dir)], expect=0)
    run("demo builder, stale build", [sys.executable, str(demo_builder), str(stale_dir), "--stale"], expect=0)

    for example in ("interrupted-work", "axe-core-synthetic"):
        for variant, root, expect in (("correct", ok_dir, 3), ("stale", stale_dir, 1)):
            for fmt in ("markdown", "json"):
                example_dir = root / example
                proc = run(
                    f"exetav {example} {variant} {fmt}",
                    [str(exetav_cmd), "--project-root", str(example_dir), "--handoff", "handoff.md",
                     "--manifest", "manifest.json", "--format", fmt],
                    expect=expect,
                )
                ext = "md" if fmt == "markdown" else "json"
                (artifacts / f"demo-{example}-{variant}.{ext}").write_text(proc.stdout, encoding="utf-8",
                                                                             newline="\n")

    # Synthetic deployment-evidence example (SIF-B15/B05): matching hash -> 3 (review required); altered -> 1.
    builder = sdist_root / "examples" / "deployment-evidence" / "build_example.py"
    for variant, extra, expect in (("recorded", [], 3), ("altered", ["--alter"], 1)):
        target = work / f"deployment-{variant}"
        run(f"deployment-evidence builder, {variant}", [sys.executable, str(builder), str(target), *extra])
        for fmt in ("markdown", "json"):
            proc = run(
                f"exetav deployment-evidence {variant} {fmt}",
                [str(exetav_cmd), "--project-root", str(target / "deployment-evidence"), "--handoff", "handoff.md",
                 "--manifest", "manifest.json", "--format", fmt],
                expect=expect,
            )
            ext = "md" if fmt == "markdown" else "json"
            (artifacts / f"demo-deployment-evidence-{variant}.{ext}").write_text(proc.stdout, encoding="utf-8",
                                                                                   newline="\n")
    # The demonstrations must not be able to leave the example directories: `template` is also exercised.
    run("exetav template", [str(exetav_cmd), "template"], expect=0)
    run("exetav usage error", [str(exetav_cmd), "--no-such-option"], expect=2)


def run_differential(sdist_root: Path, baseline_src: Path, work: Path, artifacts: Path) -> dict:
    """Harness self-tests, then the strengthened 34-case differential of the baseline against this source."""
    tools = REPO / "beta" / "proposed-ci" / "differential"
    if not tools.is_dir():
        raise CheckFailed("beta/proposed-ci/differential is missing")
    harness = run("differential harness self-tests", [sys.executable, "-m", "unittest", "discover", "-s", str(tools),
                                                       "-p", "test_differential.py", "-v"], cwd=tools,
                  env={"SIFTELO_NEW_SRC": str(sdist_root / "src"), "SIFTELO_BASE_SRC": str(baseline_src)},
                  timeout=DIFFERENTIAL_TIMEOUT_SECONDS, log_to=artifacts / "differential-harness-selftests-log.txt")
    harness_summary = summarise_unittest(harness.stderr)
    out = artifacts / "differential"
    proc = run("differential, baseline versus candidate", [sys.executable, str(tools / "differential.py"),
                                                           str(baseline_src), str(sdist_root / "src"),
                                                           str(work / "differential-scratch"), str(out)],
               timeout=DIFFERENTIAL_TIMEOUT_SECONDS, log_to=artifacts / "differential-log.txt")
    tail = [line for line in proc.stdout.splitlines() if line.strip()][-3:]
    log("     " + " | ".join(tail))
    result = {"harness_ran": harness_summary["ran"], "harness_verdict": harness_summary["verdict"],
              "harness_skipped": harness_summary["counts"].get("skipped", 0), "console_tail": tail}
    # SIF-DEV-005 R08: on a case-sensitive file system a wrong-case reference does not resolve, so the B18 category
    # cannot change an outcome and the run above could not exercise it. The same 34 cases run again with case-
    # insensitive resolution SIMULATED (case_overlay.py), so B18 is exercised on every operating system.
    if not case_insensitive_directory(work):
        simulated = run("differential under simulated case-insensitive resolution",
                        [sys.executable, str(tools / "differential.py"), str(baseline_src), str(sdist_root / "src"),
                         str(work / "differential-scratch-simulated"), str(artifacts / "differential-simulated"),
                         "--case-overlay", "--prefix", "simulated"],
                        timeout=DIFFERENTIAL_TIMEOUT_SECONDS, log_to=artifacts / "differential-simulated-log.txt")
        result["simulated_console_tail"] = [line for line in simulated.stdout.splitlines() if line.strip()][-3:]
        log("     " + " | ".join(result["simulated_console_tail"]))
    result["real_file_system_case_insensitive"] = case_insensitive_directory(work)
    return result


def case_insensitive_directory(directory: Path) -> bool:
    """True when a file created as `CaseProbe` is found as `caseprobe` in `directory` (a real lookup, not a guess)."""
    probe = directory / "CaseProbe.tmp"
    probe.write_text("x", encoding="utf-8")
    try:
        return (directory / "caseprobe.TMP").exists()
    finally:
        probe.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Exetav CI driver.")
    parser.add_argument("--artifacts", required=True, type=Path,
                        help="new or empty directory that receives the distributions and reports")
    parser.add_argument("--source-date-epoch", default=None,
                        help="build time stamp (integer seconds). Default: the commit time from Git. "
                             "Needed only when the folder is not a Git checkout.")
    parser.add_argument("--line-endings", choices=["lf", "preserve"], default="lf",
                        help="lf (default): build from LF copies of the text inputs. preserve: diagnosis only; "
                             "the wheel then depends on the checkout's line endings.")
    parser.add_argument("--baseline-src", type=Path, default=None,
                        help="the src directory of the baseline release (an LF export of the v0.2.0 tag). "
                             "When given, the harness self-tests and the strengthened differential run too.")
    parser.add_argument("--skip-tests", action="store_true",
                        help="development only: skip the two full test runs. The run then ends with exit 4 and "
                             "the artifacts are not a valid candidate.")
    args = parser.parse_args()

    artifacts = args.artifacts.resolve()
    if artifacts.exists() and any(artifacts.iterdir()):
        raise SystemExit("FAIL: --artifacts must be a new or empty directory")
    artifacts.mkdir(parents=True, exist_ok=True)
    try:
        return run_all(args, artifacts)
    except BaseException as exc:
        # SIF-DEV-005 R12: whatever stopped the run (a failed check, a crash, an interrupt), what exists is described
        # and checksummed, and the original failure is re-raised unchanged. Nothing is turned into a success.
        write_failure_evidence(artifacts, f"{type(exc).__name__}: {exc}")
        raise


def write_failure_evidence(artifacts: Path, failure: str) -> None:
    """Describe a failed run: BUILD-REPORT.json with status "failed", and PARTIAL-SHA256SUMS.txt for what exists.

    `SHA256SUMS.txt` is never written here: it means "checksums of the wheel and the sdist of a passing run" and must
    not exist for a failed one. Failures while writing this evidence are reported and never replace `failure`.
    """
    try:
        REPORT.update({"status": "failed", "failure": failure, "completed_checks": list(PASSED_STEPS)})
        (artifacts / "BUILD-REPORT.json").write_text(json.dumps(REPORT, indent=1, sort_keys=True, default=str) + "\n",
                                                     encoding="utf-8", newline="\n")
        names = sorted(f.name for f in artifacts.iterdir()
                       if f.is_file() and f.name not in ("PARTIAL-SHA256SUMS.txt", "SHA256SUMS.txt"))
        lines = [f"{sha256_of(artifacts / name)}  {name}" for name in names]
        (artifacts / "PARTIAL-SHA256SUMS.txt").write_text("\n".join(lines) + ("\n" if lines else ""),
                                                          encoding="utf-8", newline="\n")
    except OSError as exc:  # pragma: no cover - disk problems only
        log(f"WARNING: failure evidence could not be written completely: {exc}")


def run_all(args: argparse.Namespace, artifacts: Path) -> int:
    if not CANONICAL_VERSION.match(VERSION):
        raise CheckFailed(f"pyproject version {VERSION!r} is not canonical PEP 440")
    log(f"python: {sys.version.splitlines()[0]} ({sys.executable})")
    git_version = run("git version", ["git", "--version"]).stdout.strip()
    import setuptools
    log(f"version under test: {VERSION}; setuptools {setuptools.__version__}; line endings: {args.line_endings}")
    REPORT.update({"version": VERSION, "python": platform.python_version(), "platform": platform.platform(),
                   "git": git_version, "setuptools": setuptools.__version__, "line_endings": args.line_endings})

    tests: list = []
    REPORT["tests"] = tests
    if not args.skip_tests:
        tests.append(run_tests("unit tests, repository", REPO, artifacts))
        REPORT["ci_tool_tests"] = run_tool_tests(artifacts)

    if args.source_date_epoch is not None:
        epoch = args.source_date_epoch
    else:
        try:
            epoch = run("commit time", ["git", "log", "-1", "--format=%ct"], cwd=REPO).stdout.strip()
        except CheckFailed as exc:
            raise CheckFailed("the repository has no Git history here; pass --source-date-epoch "
                              f"to set the build time ({exc})") from exc
    if not epoch.isdigit():
        raise CheckFailed(f"could not read the build time: {epoch!r}")
    log(f"ok   build time (SOURCE_DATE_EPOCH): {epoch}")
    REPORT["source_date_epoch"] = epoch

    with tempfile.TemporaryDirectory(prefix="exetav-ci-") as tmp_name:
        work = Path(tmp_name)

        # Two clean-copy builds: the wheel must reproduce, the sdist is compared at three levels.
        copy_a = work / "copy-a"
        copy_b = work / "copy-b"
        counters = copy_inputs(REPO, copy_a, args.line_endings)
        copy_inputs(REPO, copy_b, args.line_endings)
        log(f"ok   clean copies: {counters['text']} text files ({counters['converted']} converted CRLF to LF), "
            f"{counters['raw']} copied unchanged")
        REPORT["input_copy"] = counters
        build_a = work / "build-a"
        build_b = work / "build-b"
        names_a = build_in(copy_a, build_a, epoch, BUILD_SNIPPET)
        names_b = build_in(copy_b, build_b, epoch, BUILD_SNIPPET)
        wheel_a = build_a / WHEEL_NAME
        wheel_b = build_b / WHEEL_NAME
        sdist_a = build_a / SDIST_NAME
        sdist_b = build_b / SDIST_NAME
        if not (wheel_a.exists() and wheel_b.exists() and sdist_a.exists() and sdist_b.exists()):
            raise CheckFailed(f"unexpected build output: {names_a} / {names_b}")
        if sha256_of(wheel_a) != sha256_of(wheel_b):
            raise CheckFailed("wheel hash differs between two clean builds")
        log(f"ok   wheel reproduces across two clean builds: {sha256_of(wheel_a)}")
        digest_a, digest_b = sdist_digest(sdist_a), sdist_digest(sdist_b)
        if digest_a["member_digest"] != digest_b["member_digest"]:
            raise CheckFailed("sdist members differ between two clean builds")
        log("ok   sdist members identical across two clean builds; archive bytes equal: "
            f"{digest_a['archive_sha256'] == digest_b['archive_sha256']}, decompressed tar equal: "
            f"{digest_a['tar_sha256'] == digest_b['tar_sha256']}")
        REPORT["reproducibility"] = {
            "wheel_sha256": sha256_of(wheel_a), "wheel_equal_across_two_builds": True,
            "sdist_archive_equal": digest_a["archive_sha256"] == digest_b["archive_sha256"],
            "sdist_tar_equal": digest_a["tar_sha256"] == digest_b["tar_sha256"],
            "sdist_member_digest_equal": True, "sdist_member_digest": digest_a["member_digest"]}
        REPORT["wheel"] = check_wheel_contents(wheel_a, REPO)
        REPORT["sdist"] = check_sdist_contents(sdist_a, REPO)

        # Extracted sdist: tests, then a wheel rebuilt from it, which must match.
        sdist_root = extract_sdist(sdist_a, work / "sdist")
        if not args.skip_tests:
            tests.append(run_tests("unit tests, extracted sdist", sdist_root, artifacts))
            # The sdist does not carry beta/proposed-ci, so exactly the driver-version test may additionally skip there.
            problems = compare_skip_inventories(tests[0]["skipped_tests"], tests[1]["skipped_tests"])
            if tests[0]["ran"] != tests[1]["ran"] or problems:
                raise CheckFailed("the repository and the extracted sdist ran different tests or skipped different ones: "
                                  f"ran {tests[0]['ran']} / {tests[1]['ran']}; " + "; ".join(problems))
        rebuilt = work / "rebuilt"
        build_in(sdist_root, rebuilt, epoch, WHEEL_ONLY_SNIPPET)
        if sha256_of(rebuilt / WHEEL_NAME) != sha256_of(wheel_a):
            raise CheckFailed("wheel rebuilt from the extracted sdist differs from the clean-copy wheel")
        log("ok   wheel rebuilt from the extracted sdist matches")
        REPORT["wheel_rebuilt_from_sdist_matches"] = True

        # Offline install into a fresh virtual environment.
        venv_dir = work / "venv"
        venv.EnvBuilder(with_pip=True, clear=True).create(str(venv_dir))
        venv_py, exetav_cmd = venv_paths(venv_dir)
        run("offline install of the wheel", [str(venv_py), "-m", "pip", "install", "--no-index", "--no-deps",
                                              str(wheel_a)])
        listing = json.loads(run("pip list", [str(venv_py), "-m", "pip", "list", "--format=json"]).stdout)
        freeze = sorted(f"{p['name']}=={p['version']}" for p in listing if p["name"].lower() not in {"pip", "setuptools"})
        if freeze != [f"{NAME}=={VERSION}"]:
            raise CheckFailed(f"the clean environment should hold only {NAME}=={VERSION}, found {freeze}")
        version = run("exetav --version", [str(exetav_cmd), "--version"]).stdout.strip()
        if version != f"{NAME} {VERSION}":
            raise CheckFailed(f"unexpected version output: {version!r}")
        run("exetav --help", [str(exetav_cmd), "--help"])
        run("python -m exetav --version", [str(venv_py), "-m", "exetav", "--version"])
        run("python -m siftelo is intentionally absent", [str(venv_py), "-m", "siftelo", "--version"], expect=1)
        if (venv_py.parent / ("siftelo.exe" if os.name == "nt" else "siftelo")).exists():
            raise CheckFailed("the wheel must not install a siftelo console script")
        REPORT["install"] = {"installed_distributions": freeze, "version_output": version}

        # Demonstrations run from the extracted sdist, the same files a package user receives.
        check_demos(sdist_root, work, artifacts, exetav_cmd)

        if args.baseline_src is not None:
            REPORT["differential"] = run_differential(sdist_root, args.baseline_src.resolve(), work, artifacts)

        # Deliverables and checksums.
        shutil.copyfile(wheel_a, artifacts / WHEEL_NAME)
        shutil.copyfile(sdist_a, artifacts / SDIST_NAME)
        lines = [f"{sha256_of(artifacts / name)}  {name}" for name in (WHEEL_NAME, SDIST_NAME)]
        (artifacts / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        log("ok   checksums written: SHA256SUMS.txt")
        REPORT["artifacts"] = {WHEEL_NAME: sha256_of(artifacts / WHEEL_NAME),
                               SDIST_NAME: sha256_of(artifacts / SDIST_NAME), "sdist_digests": digest_a}

    REPORT["tests"] = tests
    REPORT["status"] = "skipped-tests" if args.skip_tests else "passed"
    (artifacts / "BUILD-REPORT.json").write_text(json.dumps(REPORT, indent=1, sort_keys=True) + "\n",
                                                 encoding="utf-8", newline="\n")
    if args.skip_tests:
        log("TESTS SKIPPED (--skip-tests): NOT A VALID CANDIDATE RUN")
        return 4
    log("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CheckFailed as exc:
        log(f"FAIL: {exc}")
        raise SystemExit(1)
