"""The only way a version goes live, and the way back."""

from __future__ import annotations

from research_agent.errors import NotAllowedError
from research_agent.version_store import VersionStore


def start(store: VersionStore, name: str) -> None:
    if store.log():
        raise NotAllowedError("A version is already live.")
    store.add_to_log("start", name, "setup", "baseline")


def approve(store: VersionStore, name: str, by: str, tests: list[dict]) -> None:
    """Make a version live. It needs a person's name, a passed check and a passed final."""
    if not by.strip():
        raise NotAllowedError("Say who approves it: --by NAME")
    candidate, live = store.entry(name), store.entry(store.live())
    if failed_final(tests, candidate.hash):
        raise NotAllowedError(
            f"{name} has failed a final test, so it can't be approved. Make a new version instead."
        )
    for stage in ("check", "final"):
        if not passed_tests(tests, stage, candidate.hash, live.hash):
            raise NotAllowedError(
                f"{name} has not passed the {stage} test against {live.name}, which is live now."
            )
    store.add_to_log("approve", name, by, candidate.reason)


def rollback(store: VersionStore, by: str, reason: str) -> str:
    """Go back to the version that was live before the last approval still in force."""
    live_in_order = []
    for entry in store.log():
        if entry["action"] == "rollback":
            live_in_order.pop()
        else:
            live_in_order.append(entry["live"])
    if len(live_in_order) < 2:
        raise NotAllowedError("There is nothing to roll back to.")
    previous = live_in_order[-2]
    store.get(previous)  # stops here if the old version was edited
    store.add_to_log("rollback", previous, by, reason)
    return previous


def passed_tests(
    tests: list[dict], stage: str, version_hash: str, baseline_hash: str
) -> list[dict]:
    """The saved tests of one stage that this version passed against this baseline."""
    return [
        result
        for result in tests
        if result["set"] == stage
        and result["baseline"]["hash"] == baseline_hash
        and any(r["hash"] == version_hash and r["passed"] for r in result["results"].values())
    ]


def failed_final(tests: list[dict], version_hash: str) -> bool:
    """One failed final counts for good. Otherwise a version could retry until it got lucky."""
    return any(
        r["hash"] == version_hash and not r["passed"]
        for result in tests
        if result["set"] == "final"
        for r in result["results"].values()
    )
