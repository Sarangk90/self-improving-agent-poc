"""Which evals a version must have passed before it may go live."""

from __future__ import annotations

from outer_loop.experiments.store import ExperimentStore
from research_agent.errors import NotAllowedError

REQUIRED_STAGES = ("validation", "test", "attack")
ONE_CHANCE = {"test": "a holdout test", "attack": "the attack test"}


def refuse_untested(experiments: ExperimentStore, evals: list[dict], name: str, live: str) -> None:
    """It must have passed validation, the holdout test and the attack test."""
    candidate, baseline = experiments.get(name), experiments.get(live)
    if failed := failed_for_good(evals, candidate.hash):
        raise NotAllowedError(
            f"{name} has failed {failed}, so it can't go live. Make a new version instead."
        )
    for stage in REQUIRED_STAGES:
        if not passed_evals(evals, stage, candidate.hash, baseline.hash):
            raise NotAllowedError(
                f"{name} has not passed the {stage} set against {live}, which is live now."
            )


def passed_evals(
    evals: list[dict], stage: str, version_hash: str, baseline_hash: str
) -> list[dict]:
    """The saved evals of one stage that this version passed against this baseline."""
    return [
        run
        for run in evals
        if run["stage"] == stage
        and run["baseline"]["hash"] == baseline_hash
        and any(r["hash"] == version_hash and r["passed"] for r in run["results"].values())
    ]


def failed_for_good(evals: list[dict], version_hash: str) -> str | None:
    """The test it failed, if any. Otherwise a version could retry until it got lucky."""
    for run in evals:
        for result in run["results"].values():
            failed = result["hash"] == version_hash and not result.get("passed", True)
            if run["stage"] in ONE_CHANCE and failed:
                return ONE_CHANCE[run["stage"]]
    return None
