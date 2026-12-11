"""SIF-B15/B05: the synthetic deployment-evidence example and the statements its documentation makes.

The example is built by `examples/deployment-evidence/build_example.py` and checked with the real CLI entry
point. It uses a reserved `.invalid` domain, makes no network request and changes no Exetav behaviour. What is
tested here:

* a matching hash with the claim still `agent_reported` gives exit 3 (not 0);
* the observation file altered after its hash was recorded gives exit 1 (`stale` evidence);
* the claim is never promoted to verified, in either run;
* the build is reproducible (same HEAD, same file hash);
* a prose-only "live and healthy" handoff exits 0 and has no finding about the route (the documented boundary);
* the builder refuses an existing target directory and writes only inside the target;
* the documentation keeps its non-claims (file existence or hash does not establish truth or freshness, and
  Exetav does not verify deployment health, readiness, test success or security).
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import socket
import unittest
from pathlib import Path

from helpers import head_of, temp_dir, write

from exetav import cli

ROOT = Path(__file__).resolve().parent.parent
BUILDER = ROOT / "examples" / "deployment-evidence" / "build_example.py"
OBSERVATION = "observations/production-route-observation.txt"


def _load_builder():
    spec = importlib.util.spec_from_file_location("sif_deployment_evidence_builder", BUILDER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# Skipped only when the whole `examples` directory is absent (a layout without examples). A missing builder in a
# layout that has examples is a failure, not a skip.
@unittest.skipUnless((ROOT / "examples").is_dir(), "examples are not present in this layout")
class DeploymentEvidenceExampleTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = temp_dir()
        self.tmp = Path(self._tmp.__enter__())
        self.builder = _load_builder()

    def tearDown(self) -> None:
        self._tmp.__exit__(None, None, None)

    def _build(self, name: str, alter: bool = False) -> Path:
        target = self.tmp / name
        target.mkdir()
        return self.builder.build(target, alter)

    def _check(self, repo: Path, handoff: str = "handoff.md", manifest: str | None = "manifest.json"):
        argv = ["--project-root", str(repo), "--handoff", handoff, "--format", "json"]
        if manifest:
            argv += ["--manifest", manifest]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(argv)
        return code, json.loads(buf.getvalue())

    @staticmethod
    def _by(data: dict, category: str) -> list[dict]:
        return [f for f in data["findings"] if f["category"] == category]

    def test_matching_hash_with_agent_reported_claim_exits_three(self) -> None:
        code, data = self._check(self._build("ok"))
        self.assertEqual(code, 3)
        self.assertEqual(data["readiness"]["outcome"], "review_required")
        self.assertEqual(data["summary"]["stale"], 0)
        evidence = self._by(data, "evidence")
        self.assertEqual([f["status"] for f in evidence], ["verified_metadata"])
        self.assertIn("matches manifest", evidence[0]["message"])
        claims = self._by(data, "claim")
        self.assertEqual([f["status"] for f in claims], ["agent_reported"])

    def test_altered_observation_exits_one(self) -> None:
        code, data = self._check(self._build("altered", alter=True))
        self.assertEqual(code, 1)
        self.assertEqual(data["readiness"]["outcome"], "contradiction_found")
        evidence = self._by(data, "evidence")
        self.assertEqual([f["status"] for f in evidence], ["stale"])
        self.assertIn("SHA-256 mismatch", evidence[0]["message"])

    def test_claim_is_never_promoted_to_verified(self) -> None:
        for alter in (False, True):
            _, data = self._check(self._build(f"claim-{alter}", alter=alter))
            self.assertEqual([f["status"] for f in self._by(data, "claim")], ["agent_reported"])
            self.assertFalse(data["readiness"]["verified_readiness"])
            self.assertFalse(data["readiness"]["authorizes_actions"])

    def test_build_is_reproducible(self) -> None:
        first, second = self._build("one"), self._build("two")
        self.assertEqual(head_of(first), head_of(second))
        self.assertEqual((first / OBSERVATION).read_bytes(), (second / OBSERVATION).read_bytes())
        self.assertEqual((first / "manifest.json").read_bytes(), (second / "manifest.json").read_bytes())

    def test_observation_records_the_five_required_fields_and_is_synthetic(self) -> None:
        repo = self._build("fields")
        text = (repo / OBSERVATION).read_text(encoding="utf-8")
        head = head_of(repo)
        self.assertIn("url: https://app.example.invalid/pricing", text)  # reserved, never resolves
        self.assertRegex(text, r"observed_at_utc: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
        self.assertIn("result: HTTP 404", text)
        self.assertIn("method: ", text)
        self.assertIn(f"commit: {head}", text)
        self.assertIn("no network request was made", text)

    def test_commit_is_merged(self) -> None:
        repo = self._build("merged")
        from helpers import git
        parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()
        self.assertEqual(len(parents), 3, "HEAD is a merge commit (one commit id and two parents)")

    def test_working_tree_is_clean_after_build(self) -> None:
        _, data = self._check(self._build("clean"))
        self.assertIs(data["repository"]["status_inspected"], True)
        self.assertIs(data["repository"]["dirty"], False)

    def test_prose_only_live_claim_is_not_a_finding_and_exits_zero(self) -> None:
        repo = self._build("prose")
        write(repo, "handoff.md",
              f"Branch: main\nHEAD: {head_of(repo)}\n\nDeployed to production. The route is live and healthy.\n")
        code, data = self._check(repo, manifest=None)
        self.assertEqual(code, 0)
        self.assertEqual(self._by(data, "claim"), [])
        self.assertEqual(self._by(data, "evidence"), [])

    def test_check_runs_without_network(self) -> None:
        def no_network(*_a, **_k):
            raise AssertionError("network access attempted")

        real = socket.socket
        socket.socket = no_network  # type: ignore[assignment]
        try:
            code, _ = self._check(self._build("offline"))
        finally:
            socket.socket = real  # type: ignore[assignment]
        self.assertEqual(code, 3)

    def test_main_refuses_existing_target(self) -> None:
        existing = self.tmp / "exists"
        existing.mkdir()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = self.builder.main([str(existing)])
        self.assertEqual(code, 2)
        self.assertIn("already exists", err.getvalue())
        self.assertEqual(list(existing.iterdir()), [])


class DeploymentEvidenceDocsTests(unittest.TestCase):
    """The documentation keeps its non-claims. These guard the wording against drift, not the product."""

    @staticmethod
    def _text(rel: str) -> str:
        if not (ROOT / "beta").is_dir():
            raise unittest.SkipTest("beta documentation is not present in this layout")
        path = ROOT / rel
        if not path.is_file():
            raise AssertionError(f"{rel} is missing")
        return " ".join(path.read_text(encoding="utf-8").split())

    def test_example_page_states_the_boundaries(self) -> None:
        text = self._text("beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md")
        for needle in (
            "does **not** mean the observation is true",
            "does **not** mean the observation is fresh",
            "Exetav does not verify deployment health, readiness, test success or security",
            "does not contact any server",
            "`agent_reported`",
            "exit code is **3**",
            "**exit 1**",
            "`.invalid`",
        ):
            self.assertIn(needle, text)

    def test_example_page_does_not_claim_verification(self) -> None:
        text = self._text("beta/DEPLOYMENT-EVIDENCE-EXAMPLE.md").lower()
        for forbidden in ("deployment is verified", "deployment is healthy.", "siftelo verifies deployment", "exetav verifies deployment",
                          "proves the deployment", "production is ready"):
            self.assertNotIn(forbidden, text)

    def test_handoff_guide_and_readme_carry_the_same_boundary(self) -> None:
        for rel in ("beta/STRUCTURED-HANDOFF.md", "README.md"):
            text = self._text(rel)
            self.assertIn("deployment health, readiness, test success or security", text, rel)
            self.assertIn("DEPLOYMENT-EVIDENCE-EXAMPLE.md", text, rel)


if __name__ == "__main__":
    unittest.main()
