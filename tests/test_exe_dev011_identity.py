"""EXE-DEV-011/011A: the independent Exetav namespace, and what is deliberately preserved.

The distribution `exetav` owns the Python package `exetav` and the console command `exetav`, and nothing named `siftelo`.
Old `siftelo` invocation paths (command, `python -m siftelo`, `import siftelo`) are intentionally removed. The
machine-readable schema identifier `siftelo/preflight-report` (schema version 3) is intentionally kept. No network, no build.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

import helpers
from helpers import make_repo, temp_dir, write, exclude_from_status

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _pyproject() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


def _module_run(module: str, *args: str) -> subprocess.CompletedProcess:
    env = {**helpers.hermetic_git_env(), "PYTHONPATH": str(SRC), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    return subprocess.run([sys.executable, "-m", module, *args], capture_output=True, text=True, cwd=str(ROOT), env=env)


class PackagingIdentity(unittest.TestCase):
    def test_distribution_is_exetav(self):
        self.assertEqual(_pyproject()["project"]["name"], "exetav")

    def test_only_an_exetav_console_script_is_declared(self):
        self.assertEqual(_pyproject()["project"]["scripts"], {"exetav": "exetav.cli:main"})

    def test_source_tree_holds_only_the_exetav_package(self):
        # Build tooling may add bytecode caches and the generated `exetav.egg-info` metadata; every other directory is rejected.
        permitted_generated = {"__pycache__", "exetav.egg-info"}
        self.assertEqual(sorted(p.name for p in SRC.iterdir() if p.is_dir() and p.name not in permitted_generated), ["exetav"])
        self.assertFalse((SRC / "siftelo").exists())

    def test_description_uses_the_current_slogan_not_the_old_one(self):
        description = _pyproject()["project"]["description"]
        self.assertTrue(description.startswith("Exetav: Ground your next move."))
        self.assertNotIn("clarity before action", description.lower())

    def test_dependencies_still_empty_and_license_unchanged(self):
        project = _pyproject()["project"]
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["license"], "Apache-2.0")

    def test_project_urls_still_point_at_the_live_repository(self):
        for url in _pyproject()["project"]["urls"].values():
            self.assertIn("github.com/MdAbdurRazzaq/siftelo", url)
            self.assertNotIn("marshtechnologies.com", url)

    def test_the_old_name_survives_in_source_only_as_the_schema_identifier(self):
        hits = []
        for path in sorted(SRC.rglob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search("siftelo", line, re.I):
                    hits.append((path.relative_to(SRC).as_posix(), line.strip()))
        self.assertEqual(hits, [("exetav/report.py", 'SCHEMA = "siftelo/preflight-report"')])


class InvocationPaths(unittest.TestCase):
    def test_python_dash_m_exetav_reports_the_package_version(self):
        proc = _module_run("exetav", "--version")
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, f"exetav {_pyproject()['project']['version']}"))

    def test_usage_error_is_exit_two(self):
        self.assertEqual(_module_run("exetav", "--no-such-option").returncode, 2)

    def test_the_old_module_path_is_intentionally_gone(self):
        proc = _module_run("siftelo", "--version")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("No module named siftelo", proc.stderr)

    def test_the_old_import_is_intentionally_gone(self):
        with self.assertRaises(ModuleNotFoundError):
            __import__("siftelo")


class CommandText(unittest.TestCase):
    def _help(self, *argv: str) -> str:
        from exetav import cli
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), self.assertRaises(SystemExit):
            cli.main(list(argv))
        return buffer.getvalue()

    def test_help_names_exetav_only(self):
        text = self._help("--help")
        self.assertIn("usage: exetav", text)
        self.assertIn("`exetav template`", text)
        self.assertNotIn("siftelo", text.lower())

    def test_template_help_names_exetav(self):
        self.assertIn("usage: exetav template", self._help("template", "--help"))

    def test_template_text_uses_the_new_name(self):
        from exetav.template import render_template
        text = render_template()
        self.assertIn("run exetav on this file", text)
        self.assertIn("Exetav records these", text)
        self.assertNotIn("iftelo", text)


class SerializedCompatibility(unittest.TestCase):
    def test_schema_identifier_and_version_are_unchanged(self):
        from exetav import report
        self.assertEqual(report.SCHEMA, "siftelo/preflight-report")
        self.assertEqual(report.SCHEMA_VERSION, 3)

    def test_json_report_keeps_the_schema_identifier(self):
        with temp_dir() as tmp:
            repo = make_repo(Path(tmp))
            write(repo, "handoff.md", "# H\n")
            exclude_from_status(repo, "handoff.md")
            proc = _module_run("exetav", "--project-root", str(repo), "--handoff", "handoff.md", "--format", "json")
            data = json.loads(proc.stdout)
            self.assertEqual((data["schema"], data["schema_version"]), ("siftelo/preflight-report", 3))

    def test_markdown_title_names_exetav(self):
        with temp_dir() as tmp:
            repo = make_repo(Path(tmp))
            write(repo, "handoff.md", "# H\n")
            exclude_from_status(repo, "handoff.md")
            proc = _module_run("exetav", "--project-root", str(repo), "--handoff", "handoff.md")
            self.assertTrue(proc.stdout.startswith("# Exetav Handoff Preflight\n"))


if __name__ == "__main__":
    unittest.main()
