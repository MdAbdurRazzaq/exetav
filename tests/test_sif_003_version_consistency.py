"""SIF-DEV-003: the release-candidate version is one value in every place that carries it.

The version lives in `pyproject.toml` (packaging) and `src/exetav/__init__.py` (runtime, `exetav --version`).
The CI driver reads it from `pyproject.toml`, so it cannot drift. These tests pin the two places together, require
a PEP 440 version, and confirm that the report schema version and the exit-code contract did not move with the
version number. No network, no build, no Git.
"""

from __future__ import annotations

import importlib.util
import io
import re
import subprocess
import sys
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import helpers  # noqa: F401  (puts src/ on sys.path)

ROOT = Path(__file__).resolve().parent.parent
# PEP 440, restricted to the canonical public forms Exetav may ship: N(.N)* with optional aN/bN/rcN, .postN, .devN.
CANONICAL = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*))*((a|b|rc)(0|[1-9][0-9]*))?(\.post(0|[1-9][0-9]*))?(\.dev(0|[1-9][0-9]*))?$")


def pyproject_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]["version"]


class VersionConsistency(unittest.TestCase):
    def test_runtime_version_equals_packaging_version(self):
        import exetav
        self.assertEqual(exetav.__version__, pyproject_version())

    def test_version_is_canonical_pep_440(self):
        self.assertRegex(pyproject_version(), CANONICAL)

    def test_version_is_the_final_zero_three_zero(self):
        # EXE-DEV-012: the local release candidate carries the final version string. A later version change is a visible, reviewed edit of this test.
        self.assertEqual(pyproject_version(), "0.3.0")

    def test_cli_reports_the_same_version(self):
        from exetav import cli
        buffer = io.StringIO()
        with redirect_stdout(buffer), self.assertRaises(SystemExit) as caught:
            cli.main(["--version"])
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(buffer.getvalue().strip(), f"exetav {pyproject_version()}")

    def test_dependencies_stay_empty(self):
        with (ROOT / "pyproject.toml").open("rb") as fh:
            project = tomllib.load(fh)["project"]
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["requires-python"], ">=3.11")
        self.assertEqual(project["license"], "Apache-2.0")
        self.assertEqual(project["license-files"], ["LICENSE", "NOTICE"])

    def test_report_schema_version_does_not_follow_the_package_version(self):
        from exetav import report
        self.assertEqual(report.SCHEMA_VERSION, 3)
        self.assertEqual(report.SCHEMA, "siftelo/preflight-report")

    def test_ci_driver_reads_the_same_version(self):
        driver = ROOT / "beta" / "proposed-ci" / "ci_check.py"
        if not driver.is_file():  # the source distribution does not carry beta/proposed-ci
            self.skipTest("beta/proposed-ci/ci_check.py is not part of the source distribution")
        spec = importlib.util.spec_from_file_location("ci_check_under_test", driver)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(spec.name, None)
        self.assertEqual(module.VERSION, pyproject_version())
        self.assertEqual(module.WHEEL_NAME, f"exetav-{pyproject_version()}-py3-none-any.whl")
        self.assertEqual(module.SDIST_NAME, f"exetav-{pyproject_version()}.tar.gz")


class ExitCodeContract(unittest.TestCase):
    """The documented exit codes (0 consistent, 1 contradiction, 2 usage, 3 review required) are unchanged."""

    def test_usage_error_is_exit_two(self):
        proc = subprocess.run([sys.executable, "-m", "exetav", "--no-such-option"], capture_output=True, text=True,
                              cwd=str(ROOT), env={**helpers.hermetic_git_env(), "PYTHONPATH": str(ROOT / "src")})
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
