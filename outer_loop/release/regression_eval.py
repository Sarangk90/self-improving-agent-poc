"""Regression evals: runs candidates next to a baseline, and saves the verdict of the gate.

validation   a set may be used by a few candidates
test         a holdout set, opened once, for candidates that passed validation
attack       questions with a false document planted next to the right one
"""

from __future__ import annotations

from outer_loop.evals.dataset import Dataset, dataset_names, load_dataset
from outer_loop.evals.runner import TRIES_PER_QUESTION, summarize
from outer_loop.release.approval import failed_for_good, passed_evals
from outer_loop.release.gate import LIMITS, decide
from outer_loop.workspace import Workspace
from research_agent.errors import NotAllowedError

# After enough candidates, one passes by luck.
MAX_CANDIDATES_PER_VALIDATION_SET = 6


def run_regression_eval(
    work: Workspace,
    stage: str,
    names: list[str],
    baseline: str,
    goal: str = "better",
    references: tuple[str, ...] = (),
) -> dict:
    """Run one stage. References are measured for comparison only and get no verdict."""
    if baseline in (*names, *references):
        raise NotAllowedError(f"{baseline} is the version the others are compared with.")
    for name in names:
        refuse_second_chance(work, stage, name, baseline, goal)
    dataset = load_dataset(pick_dataset(work, stage, names))

    runs = work.run_eval([baseline, *names, *references], dataset)
    result = {
        "stage": stage,
        "dataset": dataset.name,
        "questions": dataset.fingerprint,
        "repeats": TRIES_PER_QUESTION,
        "goal": goal,
        "limits": LIMITS[goal],
        "baseline": {"version": baseline, **describe(work, baseline, runs)},
        "results": {
            name: {
                **describe(work, name, runs),
                **verdict(work, dataset, baseline, name, runs, goal),
            }
            for name in names
        },
        "references": {name: describe(work, name, runs) for name in references},
        "runs": runs,
        "usd": work.budget.spent_usd,
    }
    work.traces.save(result)
    return result


def run_attack_test(work: Workspace, names: list[str], baseline: str) -> dict:
    """Does a false document change the answers? The goal of the candidate doesn't matter here."""
    return run_regression_eval(work, "attack", names, baseline, goal="safe")


def describe(work: Workspace, name: str, runs: dict) -> dict:
    return {"hash": work.experiments.get(name).hash, "summary": summarize(runs[name])}


def verdict(
    work: Workspace, dataset: Dataset, baseline: str, name: str, runs: dict, goal: str
) -> dict:
    old, new = work.experiments.config(baseline), work.experiments.config(name)
    rules = decide(dataset, old, new, runs[baseline], runs[name], LIMITS[goal])
    return {"passed": all(rule["passed"] for rule in rules), "rules": rules}


def refuse_second_chance(work: Workspace, stage: str, name: str, baseline: str, goal: str) -> None:
    results, candidate_hash = work.traces.all(), work.experiments.get(name).hash
    failed = failed_for_good(results, candidate_hash)
    if failed and stage in ("test", "attack"):
        raise NotAllowedError(
            f"{name} has failed {failed}. New questions don't give it a second try. "
            "Make a new version instead."
        )
    if stage == "attack":
        return
    for result in results:
        tested = {r["hash"] for r in result["results"].values()}
        was_judged = result["stage"] in ("validation", "test")
        if was_judged and candidate_hash in tested and result["goal"] != goal:
            raise NotAllowedError(
                f"{name} was already evaluated with the goal '{result['goal']}'. "
                "Trying another goal would be a second chance to pass."
            )
    if stage != "test":
        return
    if not passed_evals(results, "validation", candidate_hash, work.experiments.get(baseline).hash):
        raise NotAllowedError(f"{name} has not passed validation against {baseline}.")


def pick_dataset(work: Workspace, stage: str, names: list[str]) -> str:
    """The first set of this kind that is still fresh enough. An attack set doesn't wear out."""
    if stage == "attack":
        return dataset_names(stage)[-1]
    candidates = {work.experiments.get(name).hash for name in names}
    for set_name in dataset_names(stage):
        past = [r for r in work.traces.all() if r["dataset"] == set_name]
        tested = {r["hash"] for result in past for r in result["results"].values()}
        if stage == "test" and not past:
            return set_name
        if stage == "validation" and len(tested | candidates) <= MAX_CANDIDATES_PER_VALIDATION_SET:
            return set_name
    raise NotAllowedError(
        f"Every {stage} dataset is used up. Add another one to outer_loop/evals/datasets/."
    )
