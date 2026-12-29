"""Has the world changed under a version?

Asks new questions to a version and to its parent. If the parent now does better, the
change has gone stale.
"""

from __future__ import annotations

from errors import NotAllowedError
from evals.question_set import load_question_set
from evals.run_eval import summarize
from workspace import Workspace

QUESTION_SET = "records-fixed"


def monitor(work: Workspace, name: str) -> dict:
    parent = work.store.entry(name).parent
    if not parent:
        raise NotAllowedError(f"{name} has no parent to compare with.")
    question_set = load_question_set(QUESTION_SET)
    runs = work.run_eval([parent, name], question_set)
    before, now = summarize(runs[parent]), summarize(runs[name])
    result = {
        "set": "changed",
        "question_set": question_set.name,
        "questions": question_set.fingerprint,
        "baseline": {
            "version": parent,
            "hash": work.store.entry(parent).hash,
            "summary": before,
        },
        "results": {
            name: {
                "hash": work.store.entry(name).hash,
                "stale": now["right"] < before["right"],
                "summary": now,
            }
        },
        "runs": runs,
        "usd": work.budget.spent_usd,
    }
    work.results.save(result)
    return result
