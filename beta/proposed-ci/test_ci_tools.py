"""Tests of the CI tooling itself (SIF-DEV-005 R11 and R12). Run by the CI driver, not part of the package tests.

    python -m unittest discover -s beta/proposed-ci -p test_ci_tools.py -v

Groups
    EvidenceStep      record_evidence.py: what is reported and what fails, after a success and after a failure
    DriverEvidence    ci_check.py: a failed run leaves its logs, a failed-status report and partial checksums
    FetchScript       fetch_git_source.sh against a scripted local HTTP server (skipped without bash and curl)
    WorkflowText      the workflow file keeps its guarantees (no blanket suppression, ordering, pinned checksum, macOS diagnostic first)
    MacosDiagnostic   macos_diagnostic.py: conclusive, finding and inconclusive outcomes, bounded, never writes into the checkout
"""
from __future__ import annotations

import hashlib
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import ci_check  # noqa: E402
import record_evidence  # noqa: E402

WORKFLOW = REPO / ".github" / "workflows" / "ci-manual-validation.yml"
PINNED_SHA256 = "68a841da3c4389847ecd3301c25eb7e4a51d07edf5f0168615ad6179e3a83623"


def evidence(directory: Path, *, passed: bool = True, with_sums: bool = True, inventories: int = 2) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if with_sums:
        (directory / "SHA256SUMS.txt").write_text("aa  exetav-0.3.0-py3-none-any.whl\n", encoding="utf-8")
    report = {"status": "passed" if passed else "failed", "tests": [
        {"label": "unit tests, repository", "ran": 5, "counts": {"skipped": 1}, "seconds": 1.0}], "reproducibility": {},
        "failure": None if passed else "unit tests, repository: expected exit 0, got 1"}
    (directory / "BUILD-REPORT.json").write_text(json.dumps(report), encoding="utf-8")
    for index in range(inventories):
        (directory / f"skip-inventory-{index}.txt").write_text(f"# run {index}\n", encoding="utf-8")
        (directory / f"test-log-{index}.txt").write_text("ok\nRan 5 tests in 1s\n\nOK\n", encoding="utf-8")
    return directory


def step(directory: Path, outcome: str) -> tuple[int, str]:
    out = io.StringIO()
    code = record_evidence.main(["--artifacts", str(directory), "--driver-outcome", outcome], out)
    return code, out.getvalue()


class EvidenceStep(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ci-tools-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "artifacts"

    def test_success_with_complete_evidence_passes(self) -> None:
        evidence(self.dir)
        code, text = step(self.dir, "success")
        self.assertEqual(code, 0, text)
        self.assertIn("evidence complete", text)

    def test_success_without_checksums_fails(self) -> None:
        evidence(self.dir, with_sums=False)
        code, text = step(self.dir, "success")
        self.assertEqual(code, 1)
        self.assertIn("::error::", text)
        self.assertIn("missing: SHA256SUMS.txt", text)

    def test_success_without_the_report_fails(self) -> None:
        evidence(self.dir)
        (self.dir / "BUILD-REPORT.json").unlink()
        self.assertEqual(step(self.dir, "success")[0], 1)

    def test_success_without_enough_inventories_fails(self) -> None:
        evidence(self.dir, inventories=1)
        code, text = step(self.dir, "success")
        self.assertEqual(code, 1)
        self.assertIn("skip-inventory-*.txt", text)

    def test_success_with_a_missing_directory_fails(self) -> None:
        code, text = step(self.dir, "success")
        self.assertEqual(code, 1)
        self.assertIn("does not exist", text)

    def test_success_with_a_report_that_says_failed_fails(self) -> None:
        evidence(self.dir, passed=False)
        code, text = step(self.dir, "success")
        self.assertEqual(code, 1)
        self.assertIn("not 'passed'", text)

    def test_success_with_an_unreadable_report_fails(self) -> None:
        evidence(self.dir)
        (self.dir / "BUILD-REPORT.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(step(self.dir, "success")[0], 1)

    def test_a_driver_failure_is_reported_as_the_original_failure_and_does_not_add_one(self) -> None:
        evidence(self.dir, passed=False, with_sums=False)
        (self.dir / "PARTIAL-SHA256SUMS.txt").write_text("bb  test-log-0.txt\n", encoding="utf-8")
        (self.dir / "test-log-0.txt").write_text(
            "test_a (m.C.test_a) ... ok\n======\nFAIL: test_b (m.C.test_b)\n------\nAssertionError: 1 != 2\n\n"
            "Ran 2 tests in 0.1s\n\nFAILED (failures=1)\n", encoding="utf-8")
        code, text = step(self.dir, "failure")
        self.assertEqual(code, 0, text)
        self.assertIn("ORIGINAL FAILURE", text)
        self.assertIn("outcome 'failure'", text)
        self.assertIn("missing: SHA256SUMS.txt", text)          # named as absent
        self.assertIn("because the CI driver step ended with outcome 'failure'", text)
        self.assertIn("FAIL: test_b", text)                      # the partial test log is shown
        self.assertIn("AssertionError: 1 != 2", text)
        self.assertIn("PARTIAL-SHA256SUMS.txt: present", text)
        self.assertNotIn("evidence complete", text)

    def test_a_driver_failure_with_no_directory_says_the_driver_never_started(self) -> None:
        for outcome in ("failure", "skipped"):
            code, text = step(self.dir, outcome)
            self.assertEqual(code, 0)
            self.assertIn("does not exist", text)
            self.assertIn(f"outcome '{outcome}'", text)
            self.assertNotIn("evidence complete", text)

    def test_failure_never_reports_complete_even_if_files_look_complete(self) -> None:
        evidence(self.dir)  # every file present, but the driver step says it failed
        code, text = step(self.dir, "failure")
        self.assertEqual(code, 0)
        self.assertIn("ORIGINAL FAILURE", text)
        self.assertNotIn("evidence complete", text)

    def test_the_excerpt_keeps_failures_and_the_summary(self) -> None:
        log = "a (m.C.a) ... ok\nb (m.C.b) ... skipped 'x'\nFAIL: c (m.C.c)\ntrace\nmore\nRan 3 tests in 1s\n\nFAILED (failures=1)\n"
        excerpt = record_evidence.failure_excerpt(log)
        self.assertIn("FAIL: c", excerpt)
        self.assertIn("FAILED (failures=1)", excerpt)
        self.assertNotIn("a (m.C.a) ... ok", excerpt)


class DriverEvidence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ci-tools-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        saved = json.loads(json.dumps(ci_check.REPORT, default=str))
        steps = list(ci_check.PASSED_STEPS)

        def restore() -> None:
            ci_check.REPORT.clear()
            ci_check.REPORT.update(saved)
            ci_check.PASSED_STEPS[:] = steps
        self.addCleanup(restore)

    def test_a_failing_command_leaves_its_complete_output(self) -> None:
        log = self.dir / "step.log"
        code = "import sys; print('to stdout'); sys.stderr.write('to stderr\\n'); sys.exit(3)"
        with self.assertRaises(ci_check.CheckFailed) as caught:
            ci_check.run("a failing step", [sys.executable, "-c", code], log_to=log)
        text = log.read_text(encoding="utf-8")
        self.assertIn("to stdout", text)
        self.assertIn("to stderr", text)
        self.assertIn("exit code: 3 (expected 0)", text)
        self.assertEqual(caught.exception.proc.returncode, 3)

    def test_a_failing_test_run_leaves_its_log_inventory_and_counts(self) -> None:
        tests = self.dir / "proj" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_demo.py").write_text(
            "import unittest\n\nclass T(unittest.TestCase):\n"
            "    def test_passes(self):\n        pass\n"
            "    @unittest.skip('needs something')\n    def test_skipped(self):\n        pass\n"
            "    def test_fails(self):\n        self.assertEqual(1, 2)\n", encoding="utf-8")
        artifacts = self.dir / "artifacts"
        artifacts.mkdir()
        with self.assertRaises(ci_check.CheckFailed):
            ci_check.run_tests("unit tests, demo", self.dir / "proj", artifacts)
        log = (artifacts / "test-log-unit-tests-demo.txt").read_text(encoding="utf-8")
        self.assertIn("FAIL: test_fails", log)
        inventory = (artifacts / "skip-inventory-unit-tests-demo.txt").read_text(encoding="utf-8")
        self.assertIn("FAILED RUN", inventory)
        self.assertIn("needs something", inventory)
        recorded = ci_check.REPORT["tests"][-1]
        self.assertEqual((recorded["label"], recorded["ran"], recorded["verdict"]), ("unit tests, demo", 3, "FAILED"))

    def test_write_failure_evidence_never_writes_the_success_checksums(self) -> None:
        (self.dir / "test-log-x.txt").write_bytes(b"log\n")
        ci_check.write_failure_evidence(self.dir, "CheckFailed: boom")
        report = json.loads((self.dir / "BUILD-REPORT.json").read_text(encoding="utf-8"))
        self.assertEqual((report["status"], report["failure"]), ("failed", "CheckFailed: boom"))
        partial = (self.dir / "PARTIAL-SHA256SUMS.txt").read_text(encoding="utf-8")
        self.assertIn("test-log-x.txt", partial)
        self.assertIn(hashlib.sha256(b"log\n").hexdigest(), partial)
        self.assertNotIn("PARTIAL-SHA256SUMS.txt", partial)
        self.assertFalse((self.dir / "SHA256SUMS.txt").exists())

    def test_the_driver_end_to_end_keeps_its_failure_and_describes_it(self) -> None:
        # Fails fast on purpose: --skip-tests, and a build time that is not a number.
        artifacts = self.dir / "e2e"
        proc = subprocess.run([sys.executable, str(HERE / "ci_check.py"), "--artifacts", str(artifacts), "--skip-tests",
                               "--source-date-epoch", "not-a-number"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", cwd=str(REPO), timeout=300)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        report = json.loads((artifacts / "BUILD-REPORT.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["failure"])
        # The original failure stays visible in the driver's own output (a machine without setuptools fails earlier,
        # with an ImportError; the build-time check is the failure everywhere else). Either way the report names it.
        self.assertIn(report["failure"].splitlines()[0].split(": ", 1)[-1][:40], proc.stdout + proc.stderr)
        self.assertTrue((artifacts / "PARTIAL-SHA256SUMS.txt").is_file())
        self.assertFalse((artifacts / "SHA256SUMS.txt").exists())
        # What the workflow's evidence step then does with it:
        code, text = step(artifacts, "failure")
        self.assertEqual(code, 0)
        self.assertIn("ORIGINAL FAILURE", text)
        self.assertIn("missing: SHA256SUMS.txt", text)
        code, text = step(artifacts, "success")  # the same directory claimed to be a pass must fail
        self.assertEqual(code, 1)

    def test_a_passing_report_is_marked_passed(self) -> None:
        source = (HERE / "ci_check.py").read_text(encoding="utf-8")
        self.assertIn('REPORT["status"] = "skipped-tests" if args.skip_tests else "passed"', source)


def bash_with_curl() -> str | None:
    """A bash that can read this script and has curl, or None. Never a platform guess: it is probed."""
    bash = shutil.which("bash")
    if bash is None or shutil.which("curl") is None:
        return None
    script = (HERE / "fetch_git_source.sh").as_posix()
    probe = subprocess.run([bash, "-c", f"test -f '{script}' && command -v curl >/dev/null && echo yes"],
                           capture_output=True, text=True)
    return bash if probe.returncode == 0 and probe.stdout.strip() == "yes" else None


class _Server:
    """A local HTTP server whose answers are scripted per path: a list of behaviours, one per request."""

    def __init__(self, scripts: dict[str, list]) -> None:
        self.scripts, self.hits = scripts, {path: 0 for path in scripts}
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:  # silence
                pass

            def do_GET(self) -> None:
                script = owner.scripts.get(self.path)
                if script is None:
                    self.send_error(404)
                    return
                index = owner.hits[self.path]
                owner.hits[self.path] += 1
                behaviour = script[min(index, len(script) - 1)]
                if behaviour == "reset":          # close without any answer
                    self.close_connection = True
                    self.connection.close()
                elif behaviour == "503":
                    self.send_error(503)
                elif isinstance(behaviour, tuple) and behaviour[0] == "truncate":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(behaviour[1]) + 100))
                    self.end_headers()
                    self.wfile.write(behaviour[1])
                    self.close_connection = True
                else:                             # bytes: a normal answer
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(behaviour)))
                    self.end_headers()
                    self.wfile.write(behaviour)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_Server":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@unittest.skipUnless(bash_with_curl(), "needs bash and curl (probed, not assumed from the platform name)")
class FetchScript(unittest.TestCase):
    PAYLOAD = b"pretend release archive\n" * 100
    SHA = hashlib.sha256(PAYLOAD).hexdigest()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ci-tools-")
        self.addCleanup(self._tmp.cleanup)
        self.dest = Path(self._tmp.name) / "git.tar.xz"

    def fetch(self, urls: list[str], *, sha: str | None = None, proto: str = "=http", attempts: int = 3):
        env = dict(os.environ, FETCH_PROTO=proto, FETCH_ATTEMPTS=str(attempts), FETCH_SLEEP="0", FETCH_MAX_TIME="10")
        if proto == "=https":
            env.pop("FETCH_PROTO")
        return subprocess.run([bash_with_curl(), (HERE / "fetch_git_source.sh").as_posix(), self.dest.as_posix(),
                               sha or self.SHA, *urls], capture_output=True, text=True, env=env, timeout=120)

    def test_a_good_download_is_installed_atomically(self) -> None:
        with _Server({"/a": [self.PAYLOAD]}) as server:
            proc = self.fetch([server.url + "/a"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(self.dest.read_bytes(), self.PAYLOAD)
            self.assertFalse(Path(str(self.dest) + ".part").exists())
            self.assertEqual(server.hits["/a"], 1)

    def test_transient_failures_are_retried_with_the_same_url(self) -> None:
        with _Server({"/a": ["reset", ("truncate", b"half"), self.PAYLOAD]}) as server:
            proc = self.fetch([server.url + "/a"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(server.hits["/a"], 3)
            self.assertEqual(self.dest.read_bytes(), self.PAYLOAD)

    def test_a_failing_url_falls_back_to_the_next_one(self) -> None:
        with _Server({"/a": ["503"], "/b": [self.PAYLOAD]}) as server:
            proc = self.fetch([server.url + "/a", server.url + "/b"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual((server.hits["/a"], server.hits["/b"]), (3, 1))

    def test_when_everything_fails_the_attempts_are_bounded_and_nothing_is_left(self) -> None:
        with _Server({"/a": ["503"], "/b": ["reset"]}) as server:
            proc = self.fetch([server.url + "/a", server.url + "/b"], attempts=2)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual((server.hits["/a"], server.hits["/b"]), (2, 2))
            self.assertFalse(self.dest.exists())
            self.assertFalse(Path(str(self.dest) + ".part").exists())

    def test_wrong_bytes_are_rejected_without_retry_or_fallback(self) -> None:
        with _Server({"/a": [b"tampered archive"], "/b": [self.PAYLOAD]}) as server:
            proc = self.fetch([server.url + "/a", server.url + "/b"])
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn("CHECKSUM MISMATCH", proc.stderr)
            self.assertEqual((server.hits["/a"], server.hits["/b"]), (1, 0))   # no retry, no fallback
            self.assertFalse(self.dest.exists())
            self.assertFalse(Path(str(self.dest) + ".part").exists())

    def test_a_plain_http_url_is_refused_by_default(self) -> None:
        with _Server({"/a": [self.PAYLOAD]}) as server:
            proc = self.fetch([server.url + "/a"], proto="=https", attempts=1)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(server.hits["/a"], 0)
            self.assertFalse(self.dest.exists())

    def test_the_checksum_argument_is_validated(self) -> None:
        for bad in ("", "abc", "G" * 64, self.SHA.upper()):
            proc = subprocess.run([bash_with_curl(), (HERE / "fetch_git_source.sh").as_posix(), self.dest.as_posix(), bad,
                                   "http://127.0.0.1:9/x"], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2, (bad, proc.stderr))

    def test_the_script_uses_http1_1_and_never_disables_checks(self) -> None:
        text = (HERE / "fetch_git_source.sh").read_text(encoding="utf-8")
        self.assertIn("--http1.1", text)
        self.assertIn("--tlsv1.2", text)
        for forbidden in ("--insecure", " -k ", "--no-check-certificate", "curl -k"):
            self.assertNotIn(forbidden, text)


# The strings below are the real macOS lines of hosted run 47639155514 (SIF-DEV-006), shortened only in the temporary
# directory name. The driver-version test is the one documented sdist-only skip.
DRIVER_ID = "test_sif_003_version_consistency.VersionConsistency.test_ci_driver_reads_the_same_version"
DRIVER_REASON = "'beta/proposed-ci/ci_check.py is not part of the source distribution'"
UTF8_ID = "test_sif_b17_status_z.PosixRealFiles.test_invalid_utf8_file_name_is_not_replaced_by_a_valid_looking_name"
UTF8_OLD_A = ('"filesystem refuses non-UTF-8 names: [Errno 92] Illegal byte sequence: '
              "b'/var/folders/9d/l02zfgrs7c16twd3wbpdmhkc0000gn/T/apn-test-mcut85ac/repo/docs/bad-\\\\xff-name.txt'\"")
UTF8_OLD_B = UTF8_OLD_A.replace("mcut85ac", "lhyxbhjk")
UTF8_STABLE = "'filesystem refuses non-UTF-8 names (EILSEQ, illegal byte sequence)'"


def entry(ident: str, reason: str) -> str:
    return f"{ident} | {reason}"


class SkipComparison(unittest.TestCase):
    """SIF-DEV-007 R15: the repository and the extracted-sdist skip lists are compared by exact test identity."""

    def problems(self, repo: list[str], sdist: list[str]) -> list[str]:
        return ci_check.compare_skip_inventories(repo, sdist)

    def test_the_real_macos_pair_with_random_temp_paths_is_still_rejected_not_normalized(self) -> None:
        # What run 47639155514 produced. The comparison must not hide a reason that differs; the test now emits a stable reason.
        repo = [entry(UTF8_ID, UTF8_OLD_A)]
        sdist = [entry(DRIVER_ID, DRIVER_REASON), entry(UTF8_ID, UTF8_OLD_B)]
        self.assertTrue(self.problems(repo, sdist))

    def test_the_stable_macos_reason_with_the_documented_driver_exception_is_accepted(self) -> None:
        repo = [entry(UTF8_ID, UTF8_STABLE)]
        sdist = [entry(DRIVER_ID, DRIVER_REASON), entry(UTF8_ID, UTF8_STABLE)]
        self.assertEqual(self.problems(repo, sdist), [])

    def test_identical_lists_and_empty_lists_are_accepted(self) -> None:
        both = [entry(UTF8_ID, UTF8_STABLE)]
        self.assertEqual(self.problems(both, list(both)), [])
        self.assertEqual(self.problems([], []), [])

    def test_the_order_of_the_lists_does_not_matter(self) -> None:
        a, b = entry("m.C.a", "'x'"), entry("m.C.b", "'y'")
        self.assertEqual(self.problems([a, b], [b, a]), [])

    def test_the_driver_exception_is_optional_on_the_sdist_side(self) -> None:
        self.assertEqual(self.problems([], []), [])

    def test_a_changed_reason_for_the_same_test_is_rejected(self) -> None:
        self.assertTrue(self.problems([entry("m.C.a", "'x'")], [entry("m.C.a", "'y'")]))

    def test_an_additional_unexpected_skip_in_the_sdist_is_rejected(self) -> None:
        sdist = [entry(DRIVER_ID, DRIVER_REASON), entry("m.C.extra", "'x'")]
        self.assertTrue(self.problems([], sdist))

    def test_a_skip_only_in_the_repository_run_is_rejected(self) -> None:
        self.assertTrue(self.problems([entry("m.C.a", "'x'")], []))

    def test_the_driver_test_skipped_only_in_the_repository_run_is_rejected(self) -> None:
        self.assertTrue(self.problems([entry(DRIVER_ID, DRIVER_REASON)], []))

    def test_the_driver_exception_needs_the_exact_identity_not_a_substring(self) -> None:
        for ident in (DRIVER_ID + "_extra", "x." + DRIVER_ID, "m.C.test_ci_driver_reads_the_same_version"):
            self.assertTrue(self.problems([], [entry(ident, DRIVER_REASON)]), ident)

    def test_the_driver_exception_needs_the_exact_reason(self) -> None:
        for reason in ("'another reason'", DRIVER_REASON[:-1] + " at all'", "''"):
            self.assertTrue(self.problems([], [entry(DRIVER_ID, reason)]), reason)

    def test_a_driver_test_text_inside_another_entry_is_not_an_exception(self) -> None:
        sneaky = entry("m.C.other", "'mentions test_ci_driver_reads_the_same_version'")
        self.assertTrue(self.problems([], [sneaky]))

    def test_a_driver_skip_with_a_different_reason_on_both_sides_is_a_reason_difference(self) -> None:
        self.assertTrue(self.problems([entry(DRIVER_ID, "'a'")], [entry(DRIVER_ID, DRIVER_REASON)]))

    def test_duplicate_identities_and_malformed_entries_are_rejected(self) -> None:
        self.assertTrue(self.problems([entry("m.C.a", "'x'"), entry("m.C.a", "'x'")], [entry("m.C.a", "'x'")]))
        self.assertTrue(self.problems(["no separator here"], ["no separator here"]))
        self.assertTrue(self.problems([" | 'x'"], [" | 'x'"]))

    def test_every_problem_names_the_test(self) -> None:
        text = "\n".join(self.problems([entry("m.C.a", "'x'")], [entry("m.C.b", "'y'")]))
        self.assertIn("m.C.a", text)
        self.assertIn("m.C.b", text)

    def test_the_driver_calls_the_comparison_and_no_longer_matches_by_substring(self) -> None:
        source = (HERE / "ci_check.py").read_text(encoding="utf-8")
        self.assertIn("compare_skip_inventories(tests[0][\"skipped_tests\"], tests[1][\"skipped_tests\"])", source)
        self.assertNotIn('"test_ci_driver_reads_the_same_version" in item', source)


class StableSkipReason(unittest.TestCase):
    """The invalid-UTF-8 file-name test skips for the expected macOS refusal only, with a reason free of paths."""

    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(REPO / "tests"))
        import test_sif_b17_status_z as module  # noqa: E402
        cls.module = module

    def test_the_expected_refusal_gives_one_stable_reason_without_a_path(self) -> None:
        import errno
        exc = OSError(errno.EILSEQ, "Illegal byte sequence", "/var/folders/xx/T/apn-test-abc/repo/docs/bad-\xff.txt")
        other = OSError(errno.EILSEQ, "Illegal byte sequence", "/var/folders/yy/T/apn-test-def/repo/docs/bad-\xff.txt")
        reason = self.module.non_utf8_name_refusal(exc)
        self.assertEqual(reason, self.module.non_utf8_name_refusal(other))
        self.assertIn("EILSEQ", reason)
        self.assertNotIn("/", reason)
        self.assertNotIn("apn-test", reason)

    def test_other_filesystem_errors_are_not_converted_into_skips(self) -> None:
        import errno
        for code in (errno.ENOSPC, errno.EACCES, errno.ENOENT, errno.EINVAL, errno.EIO, errno.EROFS, errno.ENAMETOOLONG):
            self.assertIsNone(self.module.non_utf8_name_refusal(OSError(code, "x")), code)
        self.assertIsNone(self.module.non_utf8_name_refusal(OSError("no errno")))


class WorkflowText(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        parts = re.split(r"^  (validate(?:-macos|-git-floor)?):$", cls.text, flags=re.M)
        cls.jobs = {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}

    def test_three_jobs(self) -> None:
        self.assertEqual(sorted(self.jobs), ["validate", "validate-git-floor", "validate-macos"])

    def test_no_failure_is_suppressed(self) -> None:
        code = "\n".join(line for line in self.text.splitlines() if not line.lstrip().startswith("#"))
        self.assertNotIn("continue-on-error", code)
        # Two pre-existing, purely informational commands (recording `sw_vers`, listing helper names) may end in
        # `|| true`; no step that checks anything may.
        allowed = ("sw_vers || true", "grep -E '^git-remote' || true")
        remaining = [line for line in code.splitlines() if "|| true" in line and not any(a in line for a in allowed)]
        self.assertEqual(remaining, [])
        self.assertNotIn("set +e", code)

    def test_every_job_names_its_driver_step_and_reports_through_the_evidence_script(self) -> None:
        for name, body in self.jobs.items():
            with self.subTest(job=name):
                self.assertEqual(body.count("id: driver"), 1)
                self.assertIn("DRIVER_OUTCOME: ${{ steps.driver.outcome }}", body)
                self.assertIn("record_evidence.py", body)
                self.assertIn("if: ${{ !cancelled() }}", body)
                self.assertLess(body.index("id: driver"), body.index("record_evidence.py"))
                self.assertNotIn("cat SHA256SUMS.txt", body)

    def test_floor_job_downloads_through_the_script_with_the_pinned_checksum(self) -> None:
        body = self.jobs["validate-git-floor"]
        self.assertIn("fetch_git_source.sh", body)
        self.assertEqual(body.count(PINNED_SHA256), 2)  # given to the script, and checked again afterwards
        self.assertIn(f'echo "{PINNED_SHA256}  $RUNNER_TEMP/git-2.32.0.tar.xz" | sha256sum -c -', body)
        urls = re.findall(r'"(https?://[^"]+)"', body[body.index("fetch_git_source.sh"):])
        self.assertEqual([u.split("/")[2] for u in urls[:3]], ["mirrors.edge.kernel.org", "cdn.kernel.org", "www.kernel.org"])
        for url in urls[:3]:
            self.assertTrue(url.startswith("https://") and url.endswith("/pub/software/scm/git/git-2.32.0.tar.xz"), url)
        self.assertNotIn("curl --proto", body)

    def test_floor_job_keeps_the_r07_order(self) -> None:
        body = self.jobs["validate-git-floor"]
        order = ["Fetch, verify and export the v0.2.0 baseline", "Build Git 2.32.0 from the checksum-verified",
                 "Activate Git 2.32.0, assert it", "Run the CI driver with Git 2.32.0", "Record the evidence"]
        positions = [body.index(item) for item in order]
        self.assertEqual(positions, sorted(positions))
        baseline = body[body.index(order[0]):body.index(order[1])]
        self.assertIn("git fetch --no-tags --depth 1 origin", baseline)
        self.assertNotIn("git fetch", body[body.index(order[1]):])   # no Git network operation after the build

    def test_macos_job_runs_the_diagnostic_before_the_driver_with_the_existing_inputs_only(self) -> None:
        body = self.jobs["validate-macos"]
        order = ["id: baseline", "id: diagnostic\n", "id: diagnostic-tests", "id: driver"]
        positions = [body.index(item) for item in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("macos_diagnostic.py --candidate-src src --baseline-src \"$RUNNER_TEMP/baseline/src\"", body)
        self.assertIn("steps.backend.outcome == 'success' && steps.baseline.outcome == 'success'", body)
        self.assertEqual(body.count("timeout-minutes: 10"), 2)
        # R13: top-level module names, never the `tests.` package form (the tests import `helpers` as a module)
        self.assertIn('discover -s tests -p "test_sif_b17_status_z.py"', body)
        self.assertIn('discover -s tests -p "test_trc003.py" -k WorktreeConfigBoundary', body)
        self.assertNotIn("unittest -v tests.", body)
        header = self.text[:self.text.index("\njobs:\n")]
        self.assertEqual(sorted(re.findall(r"^      (include_[a-z_]+):", header, flags=re.M)), ["include_git_floor", "include_macos"])
        code = [line for line in header.splitlines() if not line.lstrip().startswith("#")]
        self.assertEqual([line for line in code if re.match(r"^  [a-z_]+:", line) and "include_" not in line and "description" not in line][:1], ["  workflow_dispatch:"])
        self.assertFalse([line for line in code if re.match(r"^  (push|pull_request|schedule):", line)])
        self.assertFalse((REPO / ".github" / "workflows" / "ci-macos-diagnostic.yml").exists())

    def test_macos_matrix_is_five_standard_jobs_with_python_312_on_apple_silicon_only(self) -> None:
        # EXE-DEV-002A: macos-15 x 3.11/3.13 and macos-15-intel x 3.11/3.13 as before, plus ONE include: macos-15 x 3.12
        body = self.jobs["validate-macos"]
        self.assertIn("os: [macos-15, macos-15-intel]", body)
        self.assertIn('python-version: ["3.11", "3.13"]', body)
        self.assertEqual(re.findall(r"^        include:\n(?:          #.*\n)?          - os: (\S+)\n            python-version: \"(\S+)\"\n",
                                    body, flags=re.M), [("macos-15", "3.12")])
        self.assertEqual(body.count("- os:"), 1)
        # the descriptions say five, and no description still says four
        header = self.text[:self.text.index("\njobs:\n")]
        self.assertEqual(header.count("five macOS jobs"), 3)
        self.assertNotIn("four macOS jobs", header.replace("four until EXE-DEV-002A", ""))

    def test_macos_only_mode_is_opt_in_and_leaves_the_default_unchanged(self) -> None:
        header = self.text[:self.text.index("\njobs:\n")]
        self.assertEqual(re.findall(r"^      (macos_only):", header, flags=re.M), ["macos_only"])
        block = header[header.index("      macos_only:"):]
        block = block.split("\n\n")[0]
        self.assertIn("type: boolean", block)
        self.assertIn("default: false", block)
        self.assertIn("if: ${{ !inputs.macos_only }}", self.jobs["validate"])
        self.assertIn("if: ${{ inputs.include_macos || inputs.macos_only }}", self.jobs["validate-macos"])
        self.assertIn("if: ${{ inputs.include_git_floor && !inputs.macos_only }}", self.jobs["validate-git-floor"])
        # with every input false (a plain dispatch) exactly the six core jobs run, as before
        self.assertNotIn("macos_only", self.jobs["validate"].replace("if: ${{ !inputs.macos_only }}", ""))

    def test_macos_only_mode_adds_no_trigger_permission_runner_or_action_change(self) -> None:
        code = "\n".join(line for line in self.text.splitlines() if not line.lstrip().startswith("#"))
        self.assertEqual(re.findall(r"^  (workflow_dispatch|push|pull_request|schedule):", code, flags=re.M), ["workflow_dispatch"])
        self.assertEqual(code.count("permissions:\n  contents: read"), 1)
        self.assertEqual(re.findall(r"runs-on: (.+)", code), ["${{ matrix.os }}", "${{ matrix.os }}", "ubuntu-22.04"])
        self.assertEqual(sorted(set(re.findall(r"uses: (\S+)", code))), [
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
            "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"])
        self.assertNotIn("-large", code)
        self.assertNotIn("-xlarge", code)
        self.assertEqual(code.count("setuptools==84.2.1"), 3)
        self.assertEqual(sorted(WORKFLOW.parent.iterdir()), [WORKFLOW])

    def test_the_diagnostic_is_not_part_of_the_package(self) -> None:
        manifest = (REPO / "MANIFEST.in").read_text(encoding="utf-8")
        self.assertIn("beta/proposed-ci", manifest)


class MacosDiagnostic(unittest.TestCase):
    SCRIPT = HERE / "macos_diagnostic.py"

    def run_script(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.SCRIPT), *args], capture_output=True, text=True, timeout=300,
                              env=env or dict(os.environ))

    def test_conclusive_on_this_platform_and_the_checkout_is_untouched(self) -> None:
        before = subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
        done = self.run_script("--candidate-src", str(REPO / "src"), "--race-runs", "1")
        self.assertEqual(done.returncode, 0, done.stdout[-1500:] + done.stderr[-500:])
        self.assertIn("DIAGNOSTIC RESULT: CONCLUSIVE", done.stdout)
        self.assertIn("argv-cacheinfo / precomposeunicode=true", done.stdout)   # the original staging method is measured
        self.assertIn("stdin-index-info", done.stdout)
        self.assertIn("genuine-fixture/candidate", done.stdout)
        after = subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
        self.assertEqual(before, after)

    def test_a_weakened_boundary_is_reported_as_a_finding(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "src"
            shutil.copytree(REPO / "src", src, ignore=shutil.ignore_patterns("__pycache__"))
            target = src / "exetav" / "gitinspect.py"
            text = target.read_text(encoding="utf-8")
            needle = 'worktree_files += [entry / "config.worktree" for entry in linked.iterdir() if entry.is_dir()]'
            self.assertIn(needle, text)
            target.write_text(text.replace(needle, "pass"), encoding="utf-8")
            done = self.run_script("--candidate-src", str(src), "--race-runs", "1")
        self.assertEqual(done.returncode, 1, done.stdout[-1500:])
        self.assertIn("DIAGNOSTIC RESULT: FINDING", done.stdout)
        self.assertIn("status_inspected=True", done.stdout)

    def test_an_unusable_baseline_is_inconclusive_not_a_success(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            done = self.run_script("--candidate-src", str(REPO / "src"), "--baseline-src", str(Path(t) / "missing"),
                                   "--race-runs", "1")
        self.assertEqual(done.returncode, 2, done.stdout[-1500:])
        self.assertIn("DIAGNOSTIC RESULT: INCONCLUSIVE", done.stdout)
        self.assertNotIn("DIAGNOSTIC RESULT: CONCLUSIVE", done.stdout)

    def test_candidate_and_legacy_baseline_are_both_measured(self) -> None:
        # A synthetic legacy namespace, not the released v0.2.0 source. The hosted
        # diagnostic supplies the actual historical baseline separately.
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "src"
            package = src / "siftelo"
            shutil.copytree(REPO / "src" / "exetav", package, ignore=shutil.ignore_patterns("__pycache__"))
            entry = package / "__main__.py"
            entry.write_text(entry.read_text(encoding="utf-8").replace("from exetav.cli", "from siftelo.cli"),
                             encoding="utf-8")
            done = self.run_script("--candidate-src", str(REPO / "src"), "--baseline-src", str(src),
                                   "--race-runs", "1")
        self.assertEqual(done.returncode, 0, done.stdout[-2500:] + done.stderr[-500:])
        facts = json.loads(next(line.removeprefix("DIAGNOSTIC-FACTS ") for line in done.stdout.splitlines()
                                if line.startswith("DIAGNOSTIC-FACTS ")))
        self.assertNotIn("baseline_differs", facts)
        self.assertEqual(set(facts["r10_genuine"]), {"candidate", "baseline-v0.2.0"})
        for result in facts["r10_genuine"].values():
            self.assertTrue(result["before"]["marker_present"])
            self.assertTrue(result["after"]["marker_present"])
            self.assertIs(result["status_inspected"], False)
            self.assertEqual(result["exit"], 3)
            self.assertIn("config.worktree", result["status_skip_reason"])
            if os.name == "posix":
                self.assertEqual(result["git_status_commands"], 0)

    def test_ambiguous_source_namespace_is_inconclusive(self) -> None:
        import macos_diagnostic as md
        with tempfile.TemporaryDirectory() as t:
            src = Path(t)
            for name in ("siftelo", "exetav"):
                (src / name).mkdir()
                (src / name / "__main__.py").write_text("raise AssertionError('must not run')\n", encoding="utf-8")
            with self.assertRaisesRegex(md.Inconclusive, "exactly one"):
                md.package_of(src)

    def test_a_missing_git_is_inconclusive(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            env = dict(os.environ, PATH=t)
            env.pop("Path", None)
            done = self.run_script("--candidate-src", str(REPO / "src"), env=env)
        self.assertEqual(done.returncode, 2, done.stdout[-800:] + done.stderr[-800:])

    def test_repetitions_and_time_are_bounded(self) -> None:
        text = self.SCRIPT.read_text(encoding="utf-8")
        self.assertIn("MAX_RACE_RUNS = 20", text)
        self.assertIn("SUBPROCESS_TIMEOUT = 30", text)
        self.assertIn("min(args.deadline, 900.0)", text)

    @unittest.skipUnless(os.name == "posix", "the git shim is POSIX only")
    def test_the_shim_sees_a_status_call_when_the_product_runs_one(self) -> None:
        sys.path.insert(0, str(HERE))
        import macos_diagnostic as md
        md.RUN = md.Run(120)
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            repo = md.new_repo(base, "ordinary")
            (repo / "handoff.md").write_text("Branch: main\nHEAD: " + md.git(repo, "rev-parse", "HEAD").decode().strip() + "\n")
            result = md.run_product(REPO / "src", repo, base / "work")
        self.assertTrue(result["status_inspected"])
        self.assertGreaterEqual(result["git_status_commands"], 1)


if __name__ == "__main__":
    unittest.main()
