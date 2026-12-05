"""Build a synthetic deployment-evidence example for the preflight CLI (SIF-B15/B05).

Usage:
    python examples/deployment-evidence/build_example.py <target-dir> [--alter]

Creates <target-dir>/deployment-evidence/ as a fresh synthetic Git repository in which:

1. a feature branch is merged into `main` (a "merged" commit exists);
2. the author then looks at a production route and writes down what they saw: URL, UTC time, result,
   method and commit, in `observations/production-route-observation.txt`;
3. `manifest.json` records that file's SHA-256 and one claim with status `agent_reported`;
4. `handoff.md` points at the observation file as evidence.

Run Siftelo on the result:

* unaltered: the recorded hash matches, the claim is still `agent_reported` -> exit 3 (review required);
* with --alter: the observation file is edited after its hash was recorded -> hash mismatch -> exit 1.

Everything here is synthetic. The domain uses the reserved `.invalid` top-level name, so it can never
resolve. NO network request is made, now or by Siftelo: the "observation" is a made-up text file. Git
dates and identity are fixed, so repeated builds produce the same commit hashes and the same file hash.
What this example shows: Siftelo compares a file with a recorded hash. It does not show, and Siftelo does
not establish, that a deployment is healthy or ready, that the observation is true or fresh, or that
tests pass. The target directory must not already exist. Nothing outside it is written.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

FIXED_DATE = "2026-01-15T10:00:00+0000"
OBSERVED_AT = "2026-01-15T10:30:00Z"
URL = "https://app.example.invalid/pricing"
BRANCH = "feature/pricing-page"
OBSERVATION = "observations/production-route-observation.txt"


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_DATE=FIXED_DATE, GIT_COMMITTER_DATE=FIXED_DATE,
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    proc = subprocess.run(
        ["git", "-c", "user.name=Synthetic Author", "-c", "user.email=author@example.invalid",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=str(repo), capture_output=True, text=True, check=True, shell=False, env=env)
    return proc.stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def build(target: Path, alter: bool) -> Path:
    repo = target / "deployment-evidence"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "site/index.html", "<p>synthetic home page</p>\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "synthetic base")
    _git(repo, "checkout", "-q", "-b", BRANCH)
    _write(repo, "site/pricing.html", "<p>synthetic pricing page</p>\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "add pricing page")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", f"merge {BRANCH}", BRANCH)  # 1. the commit is merged
    head = _git(repo, "rev-parse", "HEAD")

    # 2. A made-up record of a production observation. No request was made.
    _write(repo, OBSERVATION, (
        "SYNTHETIC OBSERVATION RECORD (no network request was made; the domain is reserved and cannot resolve)\n"
        f"url: {URL}\n"
        f"observed_at_utc: {OBSERVED_AT}\n"
        "result: HTTP 404\n"
        "method: manual browser check by the author (synthetic)\n"
        f"commit: {head}\n"))
    digest = hashlib.sha256((repo / OBSERVATION).read_bytes()).hexdigest()

    # 3. The manifest records the file hash and one claim that is only agent_reported.
    _write(repo, "manifest.json", (
        "{\n"
        '  "schema_version": 1,\n'
        f'  "repository": {{"expected_head": "{head}", "expected_branch": "main"}},\n'
        '  "evidence": [\n'
        f'    {{"path": "{OBSERVATION}", "sha256": "{digest}", "label": "production route observation"}}\n'
        "  ],\n"
        '  "claims": [\n'
        '    {"id": "route-404", "text": "The production pricing route returned HTTP 404 at the recorded time '
        '(agent-reported; not re-checked)", "status": "agent_reported"}\n'
        "  ]\n"
        "}\n"))

    # 4. The handoff points at the observation file as evidence. Its prose is not parsed as a claim.
    _write(repo, "handoff.md", (
        "# Handoff: pricing route (SYNTHETIC)\n\n"
        "## Current repository assertions\n\n"
        "Branch: main\n"
        f"HEAD: {head}\n\n"
        "## Evidence\n\n"
        f"- [Production route observation]({OBSERVATION})\n\n"
        "## Notes\n\n"
        "The merged commit is above. The production pricing route showed HTTP 404 when observed; "
        "the recorded observation is the file linked under Evidence.\n"))

    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text("handoff.md\nmanifest.json\nobservations/\n", encoding="utf-8", newline="\n")

    if alter:  # the file changes after its hash was recorded
        _write(repo, OBSERVATION, (repo / OBSERVATION).read_text(encoding="utf-8").replace(
            "HTTP 404", "HTTP 200"))
    return repo


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print(__doc__)
        return 0
    target = Path(argv[0]).resolve()
    if target.exists():
        print(f"refusing to build: {target} already exists", file=sys.stderr)
        return 2
    target.mkdir(parents=True)
    repo = build(target, "--alter" in argv[1:])
    print(f"repo={repo}")
    print("run: python -m siftelo --project-root <repo> --handoff handoff.md --manifest manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
