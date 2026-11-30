"""Unfilled Markdown handoff template for `siftelo template` (SIF-B10).

The template is a constant. It reads nothing, runs no subprocess and makes no network call. It records no
repository state, test result or approval: the author completes every value. Its Branch and HEAD lines are empty
on purpose, so an unfilled copy is checked as review required (exit 3), never as verified.

Every sentence is written so that the handoff grammar (see beta/STRUCTURED-HANDOFF.md and the module docstring of
siftelo.handoff) reads nothing from it: no supported key at the start of a line, no backticked path in the Evidence
section, no test-success wording and no Blocked or Pending approval line. Only the two empty metadata lines are read,
and they produce warnings.
"""

from __future__ import annotations

TEMPLATE = """\
# Handoff: (short title)

Unfilled template. It states no repository state, no test result and no approval.
Complete every value, delete each instruction, then run siftelo on this file.
An unfilled copy is reported as review required (exit 3), not as verified.

## Current repository state

Add the values read from the repository you are handing off. Each one is checked as a current-state assertion.

Branch:
HEAD:

## Historical milestones

Record earlier milestones as prose only, with the date and what changed. Prose is not checked.

- (Describe a historical milestone, or delete this line.)

## Evidence

Add each evidence file as a relative Markdown link after checking that it exists.
Evidence files are checked when the handoff is read.

- (Add an evidence file, or delete this line.)

## Reported test results

Add each test run you performed. Give the exact command and what it reported, in your own words.
Siftelo records these as agent-reported and does not re-run them.

Test command: (fill in the exact command)
Reported result: (fill in what the run reported, or write not run)

## Blockers

Add one line for each open blocker. Start the line with the word Blocked, a colon, and the reason.
Delete this instruction when there are no blockers.

## Approvals

Add one line for each approval still needed. Start the line with the words Pending approval, a colon, and the
approval text. Delete this instruction when there are no pending approvals.

## Next steps

1. (Describe the next step.)
2. (Describe the next step.)
"""


def render_template() -> str:
    """Return the unfilled template exactly as printed. Deterministic: same text on every call."""
    return TEMPLATE
