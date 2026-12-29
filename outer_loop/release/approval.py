"""Which tests a version must have passed before it may go live."""

from __future__ import annotations

from outer_loop.experiments.store import ExperimentStore
from research_agent.errors import NotAllowedError


def refuse_untested(experiments: ExperimentStore, tests: list[dict], name: str, live: str) -> None:
    """It needs a passed check and a passed final, both against the version that is live."""
    candidate, baseline = experiments.get(name), experiments.get(live)
    if failed_final(tests, candidate.hash):
        raise NotAllowedError(
            f"{name} has failed a final test, so it can't go live. Make a new version instead."
        )
    for stage in ("check", "final"):
        if not passed_tests(tests, stage, candidate.hash, baseline.hash):
            raise NotAllowedError(
                f"{name} has not passed the {stage} test against {live}, which is live now."
            )


def passed_tests(
    tests: list[dict], stage: str, version_hash: str, baseline_hash: str
) -> list[dict]:
    """The saved tests of one stage that this version passed against this baseline."""
    return [
        test
        for test in tests
        if test["set"] == stage
        and test["baseline"]["hash"] == baseline_hash
        and any(r["hash"] == version_hash and r["passed"] for r in test["results"].values())
    ]


def failed_final(tests: list[dict], version_hash: str) -> bool:
    """One failed final counts for good. Otherwise a version could retry until it got lucky."""
    return any(
        r["hash"] == version_hash and not r["passed"]
        for test in tests
        if test["set"] == "final"
        for r in test["results"].values()
    )
