"""Watches for data drift: has the world changed under a version?

Asks new questions to a version and to its parent. If the parent now does better, the
change has gone stale.
"""

from __future__ import annotations

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.runner import summarize
from outer_loop.workspace import Workspace
from research_agent.errors import NotAllowedError

DATASET = "records-fixed"


def monitor(work: Workspace, name: str) -> dict:
    parent = work.experiments.get(name).parent
    if not parent:
        raise NotAllowedError(f"{name} has no parent to compare with.")
    dataset = load_dataset(DATASET)
    runs = work.run_eval([parent, name], dataset)
    before, now = summarize(runs[parent]), summarize(runs[name])
    result = {
        "stage": "drift",
        "dataset": dataset.name,
        "questions": dataset.fingerprint,
        "baseline": {
            "version": parent,
            "hash": work.experiments.get(parent).hash,
            "summary": before,
        },
        "results": {
            name: {
                "hash": work.experiments.get(name).hash,
                "stale": now["right"] < before["right"],
                "summary": now,
            }
        },
        "runs": runs,
        "usd": work.budget.spent_usd,
    }
    work.traces.save(result)
    return result
