# Recording a deployment observation: a synthetic example

This page shows how to record something you saw **outside the repository**, such as a production route, and what
Siftelo does and does not say about it. The example is built from made-up data. No network request is made, by the
example or by Siftelo.

## What Siftelo can and cannot say

Siftelo compares a file on disk with a SHA-256 hash that you recorded. That is all it does with an observation.

- A matching hash means: **the file is the same bytes as when its hash was recorded.**
- It does **not** mean the observation is true. The author could have written anything into the file.
- It does **not** mean the observation is fresh. A file can be accurate on Monday and out of date on Tuesday, and its
  hash stays the same.
- The existence of the file, or an intact hash, is not evidence that a deployment is healthy or ready, that tests
  passed, or that anything is secure. Siftelo does not verify deployment health, readiness, test success or
  security, and it does not contact any server.
- A claim recorded as `agent_reported` stays the author's claim. Siftelo never promotes it to verified. While a claim
  is still under review the exit code is **3** (review required), not 0.

Exit 0 only says that none of the supported checks found a contradiction. It is not verified readiness. A handoff
that merely says "the route is live and healthy" in prose produces no finding at all, because Siftelo does not parse
that sentence, so exit 0 there says nothing about the route (see "Boundary" below).

## The scenario

1. A feature branch is merged into `main`. Its merge commit is the revision under discussion.
2. The author looks at a production route and gets **HTTP 404** (made up: `https://app.example.invalid/pricing`; the
   `.invalid` top-level name is reserved and can never resolve).
3. The author writes the observation into `observations/production-route-observation.txt`: URL, UTC time, result,
   method and commit.
4. `manifest.json` records the file's SHA-256 and one claim whose status is `agent_reported`.
5. `handoff.md` links the file as evidence.

The observation file:

```text
SYNTHETIC OBSERVATION RECORD (no network request was made; the domain is reserved and cannot resolve)
url: https://app.example.invalid/pricing
observed_at_utc: 2026-01-15T10:30:00Z
result: HTTP 404
method: manual browser check by the author (synthetic)
commit: <the merged commit>
```

The manifest (abridged):

```json
{
  "schema_version": 1,
  "repository": {"expected_head": "<the merged commit>", "expected_branch": "main"},
  "evidence": [
    {"path": "observations/production-route-observation.txt", "sha256": "<recorded hash>",
     "label": "production route observation"}
  ],
  "claims": [
    {"id": "route-404", "text": "The production pricing route returned HTTP 404 at the recorded time (agent-reported; not re-checked)",
     "status": "agent_reported"}
  ]
}
```

## Reproduce it

The builder is `examples/deployment-evidence/build_example.py`. It creates a throwaway Git repository inside the
directory you name, which must not exist yet. Git dates and identity are fixed, so every build gives the same commit
hash and the same file hash.

```powershell
python examples/deployment-evidence/build_example.py .\demo-deploy
python -m siftelo --project-root .\demo-deploy\deployment-evidence --handoff handoff.md --manifest manifest.json
```

Result: **exit 3**. The evidence line reads `SHA-256 matches manifest` (`verified_metadata`), and the claim is
`agent_reported`. The hash matches, and the claim is still under review, so a person must review it.

Now edit the observation after its hash was recorded:

```powershell
python examples/deployment-evidence/build_example.py .\demo-deploy-altered --alter
python -m siftelo --project-root .\demo-deploy-altered\deployment-evidence --handoff handoff.md --manifest manifest.json
```

Result: **exit 1**. The evidence line is `stale` (`SHA-256 mismatch: recorded 1a2d3ecaaeab, actual ac37c0c3b890`),
because the file no longer has the recorded bytes. Siftelo says the file changed. It does not say which version was
right.

## What the two runs show, and what they do not

| | run 1 (unaltered) | run 2 (`--alter`) |
|---|---|---|
| exit code | 3 (`review_required`) | 1 (`contradiction_found`) |
| observation file | hash matches the recorded value | hash differs from the recorded value |
| claim `route-404` | `agent_reported` (not verified) | `agent_reported` (not verified) |
| established | the file is unchanged since the hash was recorded | the file changed since the hash was recorded |
| **not** established | that the route returned 404; when; that it still does; that the site is healthy | the same |

## Boundary: exit 0 with prose only

A handoff with matching `Branch:` and `HEAD:` lines and only the sentence "Deployed to production. The route is live
and healthy." has no manifest and no evidence. Siftelo finds nothing to contradict and exits **0**. That result says
the supported metadata matched. It says nothing about the route, and the coverage notice in the report says that
unrecognised narrative claims may remain undetected.

If you want a production observation to be checked at all, record it as a file with a hash, as above, and keep its
claim `agent_reported` until a person with access to the real system has looked.

## Practical guidance

- Put the URL, the UTC time, the result, the method and the commit in the file. A reader then sees when and how the
  observation was made.
- Record the hash only after the file is final. Edit the file later and the hash will (correctly) stop matching.
- Treat a matching hash as "unchanged", never as "true" or "current".
- Observe again, and record a new file and hash, when the question is whether the deployment is healthy now.
