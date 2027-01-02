"""Evaluates the agent on a dev set, to find out what the agent gets wrong."""

from __future__ import annotations

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.runner import summarize
from outer_loop.workspace import Workspace


def run_dev_eval(work: Workspace, name: str, dataset_name: str) -> dict:
    dataset = load_dataset(dataset_name)
    runs = work.run_eval([name], dataset)
    result = {
        "stage": "dev",
        "dataset": dataset.name,
        "questions": dataset.fingerprint,
        "baseline": {"version": name, "hash": work.experiments.get(name).hash},
        "summary": summarize(runs[name]),
        "runs": runs,
        "usd": work.budget.spent_usd,
    }
    work.traces.save(result)
    return result
