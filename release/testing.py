"""Tests candidates next to a baseline, and saves the verdict.

check   may be used by a few candidates
final   opens once, for candidates that passed the check
"""

from __future__ import annotations

from errors import NotAllowedError
from evals.question_set import load_question_set, question_set_names
from evals.run_eval import TRIES_PER_QUESTION, summarize
from release.gate import GOALS, judge
from release.version_store import failed_final, passed_tests
from workspace import Workspace

# After enough candidates, one passes by luck.
MAX_CANDIDATES_PER_CHECK_SET = 6


def run_test_stage(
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
    question_set = load_question_set(pick_question_set(work, stage, names))

    runs = work.run_eval([baseline, *names, *references], question_set)
    result = {
        "set": stage,
        "question_set": question_set.name,
        "questions": question_set.fingerprint,
        "repeats": TRIES_PER_QUESTION,
        "goal": goal,
        "limits": GOALS[goal],
        "baseline": {"version": baseline, **describe(work, baseline, runs)},
        "results": {
            name: {**describe(work, name, runs), **verdict(work, baseline, name, runs, goal)}
            for name in names
        },
        "references": {name: describe(work, name, runs) for name in references},
        "runs": runs,
        "usd": work.budget.spent_usd,
    }
    work.results.save(result)
    return result


def describe(work: Workspace, name: str, runs: dict) -> dict:
    return {"hash": work.store.entry(name).hash, "summary": summarize(runs[name])}


def verdict(work: Workspace, baseline: str, name: str, runs: dict, goal: str) -> dict:
    old, new = work.store.get(baseline), work.store.get(name)
    rules = judge(old, new, runs[baseline], runs[name], GOALS[goal])
    return {"passed": all(rule["passed"] for rule in rules), "rules": rules}


def refuse_second_chance(work: Workspace, stage: str, name: str, baseline: str, goal: str) -> None:
    results, candidate_hash = work.results.all(), work.store.entry(name).hash
    for result in results:
        tested = {r["hash"] for r in result["results"].values()}
        is_test = result["set"] in ("check", "final")
        if is_test and candidate_hash in tested and result["goal"] != goal:
            raise NotAllowedError(
                f"{name} was already tested with the goal '{result['goal']}'. "
                "Trying another goal would be a second chance to pass."
            )
    if stage != "final":
        return
    if failed_final(results, candidate_hash):
        raise NotAllowedError(
            f"{name} has failed a final test. New questions don't give it a second try. "
            "Make a new version instead."
        )
    if not passed_tests(results, "check", candidate_hash, work.store.entry(baseline).hash):
        raise NotAllowedError(f"{name} has not passed the check against {baseline}.")


def pick_question_set(work: Workspace, stage: str, names: list[str]) -> str:
    """The first set of this kind that is still fresh enough."""
    candidates = {work.store.entry(name).hash for name in names}
    for set_name in question_set_names(stage):
        past = [r for r in work.results.all() if r["question_set"] == set_name]
        tested = {r["hash"] for result in past for r in result["results"].values()}
        if stage == "final" and not past:
            return set_name
        if stage == "check" and len(tested | candidates) <= MAX_CANDIDATES_PER_CHECK_SET:
            return set_name
    raise NotAllowedError(f"Every {stage} set is used up. Write a new questions/{stage}-N.json.")
