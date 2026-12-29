"""Writes the text of a release: what changes, and how the tests went."""

from __future__ import annotations

from outer_loop.release.approval import passed_tests
from outer_loop.workspace import Workspace


def describe_release(work: Workspace, name: str, live: str) -> str:
    experiment = work.experiments.get(name)
    sections = [
        f"Makes **{name}** (`{experiment.hash}`) the live config. The live one now is {live}.",
        f"Written by {experiment.author}, starting from {experiment.parent}. {experiment.reason}",
        f"## Test results, compared with {live}",
        *(describe_test(work, name, live, stage) for stage in ("check", "final")),
        f"## What changes\n\n```diff\n{work.experiments.diff(live, name)}\n```",
        "Merging this approves the change. Reverting it later is the rollback.",
    ]
    return "\n\n".join(sections)


def describe_test(work: Workspace, name: str, live: str, stage: str) -> str:
    candidate, baseline = work.experiments.get(name), work.experiments.get(live)
    test = passed_tests(work.traces.all(), stage, candidate.hash, baseline.hash)[-1]
    result = test["results"][name]
    new, old = result["summary"]["right"], test["baseline"]["summary"]["right"]
    rows = [
        f"| {r['rule']} | {r['found']} | {r['limit']} | {'passed' if r['passed'] else 'FAILED'} |"
        for r in result["rules"]
    ]
    return "\n".join(
        [
            f"**{stage.capitalize()}, goal: {test['goal']}.** "
            f"{new:.0%} right. {live} got {old:.0%}.",
            "",
            "| Rule | Found | Limit | |",
            "|---|---|---|---|",
            *rows,
        ]
    )
