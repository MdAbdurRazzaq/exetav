"""Evidence step of the manual validation workflow (SIF-DEV-005 R12).

It runs after the CI driver step, whatever that step did (`if: ${{ !cancelled() }}`), and is told the driver step's
outcome by the workflow (`--driver-outcome ${{ steps.driver.outcome }}`). It never decides whether the job passed: the
driver step does, and a failed driver step keeps the job red. This script only reports, and fails in exactly one case.

    driver outcome "success"   the run claims to have passed. Every required evidence file must exist and the report
                               must say "passed". A missing file or a contradicting report FAILS this step (exit 1):
                               a validation that passed but left no evidence did not validate anything.
    any other outcome          the original failure stays the failure. The partial evidence that exists is printed
                               (failing-test excerpts, skip inventories, partial checksums) and every expected file
                               that is absent is listed as absent BECAUSE the driver step did not succeed. Exit 0,
                               so that no second, misleading failure hides or replaces the first one.

No file is created or changed. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

OUTCOMES = ("success", "failure", "cancelled", "skipped")
REQUIRED_ON_SUCCESS = ("SHA256SUMS.txt", "BUILD-REPORT.json")
REQUIRED_PATTERNS_ON_SUCCESS = (("skip-inventory-*.txt", 2), ("test-log-*.txt", 2))
MAX_EXCERPT_LINES = 150


def failure_excerpt(text: str, limit: int = MAX_EXCERPT_LINES) -> str:
    """The FAIL/ERROR blocks and the closing summary of a `unittest -v` log, bounded."""
    lines = text.splitlines()
    keep: list[str] = []
    inside = False
    for line in lines:
        if line.startswith(("FAIL: ", "ERROR: ")):
            inside = True
        elif line.startswith(("Ran ", "OK", "FAILED")):
            inside = True
        elif re.match(r"^\S.* \.\.\. (ok|skipped.*)$", line):
            inside = False
        if inside:
            keep.append(line)
    if not keep:
        keep = lines[-30:]
    if len(keep) > limit:
        keep = keep[:limit] + [f"... ({len(keep) - limit} more lines in the full log)"]
    return "\n".join(keep)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _report(artifacts: Path) -> tuple[dict | None, str | None]:
    path = artifacts / "BUILD-REPORT.json"
    if not path.is_file():
        return None, "BUILD-REPORT.json is absent"
    try:
        data = json.loads(_read(path))
    except ValueError as exc:
        return None, f"BUILD-REPORT.json is not valid JSON: {exc}"
    return (data, None) if isinstance(data, dict) else (None, "BUILD-REPORT.json is not a JSON object")


def missing_required(artifacts: Path) -> list[str]:
    missing = [name for name in REQUIRED_ON_SUCCESS if not (artifacts / name).is_file()]
    for pattern, minimum in REQUIRED_PATTERNS_ON_SUCCESS:
        found = sorted(p.name for p in artifacts.glob(pattern))
        if len(found) < minimum:
            missing.append(f"{pattern} (need at least {minimum}, found {len(found)})")
    return missing


def _print_partial(artifacts: Path, out) -> None:
    """Print whatever evidence exists. Absent files are named as absent; nothing is invented."""
    for name in ("PARTIAL-SHA256SUMS.txt", "SHA256SUMS.txt"):
        path = artifacts / name
        print(f"-- {name}: {'present' if path.is_file() else 'ABSENT'}", file=out)
        if path.is_file():
            print(_read(path).rstrip(), file=out)
    report, problem = _report(artifacts)
    if report is None:
        print(f"-- BUILD-REPORT.json: unusable ({problem})", file=out)
    else:
        print(f"-- BUILD-REPORT.json: status={report.get('status')!r}", file=out)
        if report.get("failure"):
            print("   recorded failure: " + str(report["failure"]).splitlines()[0], file=out)
        for step in report.get("completed_checks", [])[-8:]:
            print(f"   completed: {step}", file=out)
        for test in report.get("tests", []) or []:
            print(f"   tests: {test.get('label')}: ran {test.get('ran')}, verdict {test.get('verdict')}, "
                  f"counts {test.get('counts')}", file=out)
    for path in sorted(artifacts.glob("skip-inventory-*.txt")):
        print(f"-- {path.name}", file=out)
        print(_read(path).rstrip(), file=out)
    for path in sorted(artifacts.glob("test-log-*.txt")):
        print(f"-- {path.name} (failure excerpt; the complete log is {path.stat().st_size} bytes)", file=out)
        print(failure_excerpt(_read(path)), file=out)
    for path in sorted(artifacts.glob("*-log.txt")) + sorted(artifacts.glob("differential*/*-report.md")):
        print(f"-- {path.name}: present ({path.stat().st_size} bytes)", file=out)


def main(argv: list[str] | None = None, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description="Report the evidence of a validation job.")
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--driver-outcome", required=True, choices=OUTCOMES)
    parser.add_argument("--driver-step", default="the CI driver step")
    args = parser.parse_args(argv)
    artifacts: Path = args.artifacts

    if args.driver_outcome == "success":
        if not artifacts.is_dir():
            print(f"::error::{args.driver_step} succeeded but the artifacts directory does not exist", file=out)
            return 1
        problems = [f"missing: {item}" for item in missing_required(artifacts)]
        report, problem = _report(artifacts)
        if report is not None and report.get("status") != "passed":
            problems.append(f"BUILD-REPORT.json says status {report.get('status')!r}, not 'passed'")
        elif report is None and (artifacts / "BUILD-REPORT.json").is_file():
            problems.append(str(problem))
        if problems:
            print(f"::error::{args.driver_step} succeeded but the required evidence is incomplete: "
                  + "; ".join(problems), file=out)
            _print_partial(artifacts, out)
            return 1
        print("evidence complete: SHA-256 checksums of the distributions:", file=out)
        print(_read(artifacts / "SHA256SUMS.txt").rstrip(), file=out)
        for path in sorted(artifacts.glob("skip-inventory-*.txt")):
            print(f"== {path.name}", file=out)
            print(_read(path).rstrip(), file=out)
        report, _ = _report(artifacts)
        assert report is not None
        print("tests:", [(t["label"], t["ran"], t["counts"], t["seconds"]) for t in report.get("tests", [])], file=out)
        print("reproducibility:", report.get("reproducibility"), file=out)
        print("differential:", report.get("differential"), file=out)
        return 0

    # The driver step did not succeed: the failure is the driver step's. Report what exists, accurately.
    print(f"::warning::ORIGINAL FAILURE: {args.driver_step} ended with outcome '{args.driver_outcome}'. "
          "Everything below is PARTIAL evidence; this step does not change the job's result.", file=out)
    if not artifacts.is_dir():
        print(f"The artifacts directory does not exist: the CI driver never started or never created it, because "
              f"{args.driver_step} did not run to that point (outcome '{args.driver_outcome}').", file=out)
        return 0
    absent = missing_required(artifacts)
    if absent:
        print(f"Expected evidence that is absent because {args.driver_step} ended with outcome "
              f"'{args.driver_outcome}': " + "; ".join(f"missing: {item}" for item in absent), file=out)
    _print_partial(artifacts, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
