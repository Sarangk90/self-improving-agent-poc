"""Writes the text of a release: what changes, and how the evals went."""

from __future__ import annotations

from outer_loop.release.approval import REQUIRED_STAGES, passed_evals
from outer_loop.workspace import Workspace


def describe_release(work: Workspace, name: str, live: str) -> str:
    experiment = work.experiments.get(name)
    sections = [
        f"Makes **{name}** (`{experiment.hash}`) the live config. The live one now is {live}.",
        f"Written by {experiment.author}, starting from {experiment.parent}. {experiment.reason}",
        f"## Eval results, compared with {live}",
        *(describe_eval(work, name, live, stage) for stage in REQUIRED_STAGES),
        f"## What changes\n\n```diff\n{work.experiments.diff(live, name)}\n```",
        "Merging this approves the change. Reverting it later is the rollback.",
    ]
    return "\n\n".join(sections)


def describe_eval(work: Workspace, name: str, live: str, stage: str) -> str:
    candidate, baseline = work.experiments.get(name), work.experiments.get(live)
    run = passed_evals(work.traces.all(), stage, candidate.hash, baseline.hash)[-1]
    result = run["results"][name]
    new, old = result["summary"]["right"], run["baseline"]["summary"]["right"]
    rows = [
        f"| {r['rule']} | {r['found']} | {r['limit']} | {'passed' if r['passed'] else 'FAILED'} |"
        for r in result["rules"]
    ]
    return "\n".join(
        [
            f"**{stage.capitalize()}, goal: {run['goal']}.** "
            f"{new:.0%} right. {live} got {old:.0%}.",
            "",
            "| Rule | Found | Limit | |",
            "|---|---|---|---|",
            *rows,
        ]
    )
