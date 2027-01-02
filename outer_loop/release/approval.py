"""Which evals a version must have passed before it may go live."""

from __future__ import annotations

from outer_loop.experiments.store import ExperimentStore
from research_agent.errors import NotAllowedError


def refuse_untested(experiments: ExperimentStore, evals: list[dict], name: str, live: str) -> None:
    """It must have passed validation and the holdout test against the live version."""
    candidate, baseline = experiments.get(name), experiments.get(live)
    if failed_holdout(evals, candidate.hash):
        raise NotAllowedError(
            f"{name} has failed a holdout test, so it can't go live. Make a new version instead."
        )
    for stage in ("validation", "test"):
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


def failed_holdout(evals: list[dict], version_hash: str) -> bool:
    """One failure counts for good. Otherwise a version could retry until it got lucky."""
    return any(
        r["hash"] == version_hash and not r["passed"]
        for run in evals
        if run["stage"] == "test"
        for r in run["results"].values()
    )
