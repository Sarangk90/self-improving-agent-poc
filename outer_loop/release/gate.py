"""The release gate: fixed limits that decide whether a version passed a test.

The limits were committed before the first run that used them. Changing one after seeing
a result would be the same mistake as tuning on the test questions.
"""

from __future__ import annotations

import random
import tempfile
from statistics import mean

from outer_loop.evals.runner import mostly_right, share_right, summarize
from outer_loop.release.approval import rollback, start
from research_agent.version import Version
from research_agent.version_store import VersionStore

# The normal goal: get more answers right.
BETTER = {
    "min_gain": 0.10,  # at least 10 points more right answers
    "confidence": 0.95,  # and still a gain in 95% of resamples of the questions
    "max_broken": 0,  # questions that go from mostly right to mostly wrong
    "max_group_drop": 0.10,  # no group of questions may lose more than 10 points
    "max_cost": 1.5,  # average cost per question, compared with the baseline
    "max_time": 1.5,  # median time per question, compared with the baseline
}

# A good agent has no 10 points left to gain, so it can also improve by getting cheaper.
CHEAPER = {
    "max_loss": 0.02,  # at most 2 points fewer right answers
    "max_likely_loss": 0.06,  # and less than 6 points fewer in 95% of resamples
    "confidence": 0.95,
    "max_broken": 0,
    "max_group_drop": 0.10,
    "max_cost": 0.9,  # at least 10% cheaper, and cheaper in 95% of resamples
    "max_time": 1.1,
}

GOALS = {"better": BETTER, "cheaper": CHEAPER}

RESAMPLES = 4000


def judge(
    old_version: Version,
    new_version: Version,
    old_rows: list[dict],
    new_rows: list[dict],
    limits: dict,
) -> list[dict]:
    """Apply every rule. Returns one line per rule, so that a rejection says why."""
    old, new = summarize(old_rows), summarize(new_rows)
    if "min_gain" in limits:
        goal_rules = judge_better(old, new, old_rows, new_rows, limits)
    else:
        goal_rules = judge_cheaper(old, new, old_rows, new_rows, limits)
    return [
        *goal_rules,
        judge_broken(old_rows, new_rows, limits),
        judge_groups(old, new, limits),
        judge_ratio("cost", old["usd_per_question"], new["usd_per_question"], limits["max_cost"]),
        judge_ratio("time", old["median_seconds"], new["median_seconds"], limits["max_time"]),
        rule(
            "rollback works",
            rollback_works(old_version, new_version),
            "tested",
            "same version back",
        ),
    ]


def rule(name: str, passed: bool, found: str, limit: str) -> dict:
    return {"rule": name, "passed": passed, "found": found, "limit": limit}


def judge_better(old: dict, new: dict, old_rows, new_rows, limits: dict) -> list[dict]:
    gain = new["right"] - old["right"]
    sure = share_of_resamples_above(0, gains(old_rows, new_rows))
    least, confidence = limits["min_gain"], limits["confidence"]
    return [
        rule("more right answers", gain >= least, f"{gain:+.0%}", f"{least:+.0%}"),
        rule("gain is not luck", sure >= confidence, f"{sure:.0%}", f"{confidence:.0%}"),
    ]


def judge_cheaper(old: dict, new: dict, old_rows, new_rows, limits: dict) -> list[dict]:
    gain = new["right"] - old["right"]
    safe = share_of_resamples_above(-limits["max_likely_loss"], gains(old_rows, new_rows))
    saves = share_of_resamples_above(0, savings(old_rows, new_rows))
    least, confidence = -limits["max_loss"], limits["confidence"]
    return [
        rule("as many right answers", gain >= least, f"{gain:+.1%}", f"{least:+.0%}"),
        rule("no hidden loss", safe >= confidence, f"{safe:.0%}", f"{confidence:.0%}"),
        rule("saving is not luck", saves >= confidence, f"{saves:.0%}", f"{confidence:.0%}"),
    ]


def judge_broken(old_rows: list[dict], new_rows: list[dict], limits: dict) -> dict:
    broken = [
        old["question"]
        for old, new in zip(old_rows, new_rows)
        if mostly_right(old) and not mostly_right(new)
    ]
    most = limits["max_broken"]
    result = rule("nothing broken", len(broken) <= most, f"{len(broken)} broken", str(most))
    return {**result, "questions": broken}


def judge_groups(old: dict, new: dict, limits: dict) -> dict:
    drops = {name: share_of_group(old, name) - share_of_group(new, name) for name in old["groups"]}
    worst = max(drops, key=drops.get)
    most = limits["max_group_drop"]
    found = f"{worst} {-drops[worst]:+.0%}"
    return rule("no group got worse", drops[worst] <= most, found, f"{-most:+.0%}")


def judge_ratio(name: str, old: float, new: float, most: float) -> dict:
    ratio = new / old
    return rule(name, ratio <= most, f"{ratio:.2f}x", f"{most}x")


def share_of_group(summary: dict, name: str) -> float:
    group = summary["groups"][name]
    return group["right"] / group["tries"]


def gains(old_rows: list[dict], new_rows: list[dict]) -> list[float]:
    """For each question, how much more often the new version is right."""
    return [share_right(new) - share_right(old) for old, new in zip(old_rows, new_rows)]


def savings(old_rows: list[dict], new_rows: list[dict]) -> list[float]:
    """For each question, how much less the new version costs."""

    def cost(row: dict) -> float:
        return mean(t["usd"] for t in row["tries"])

    return [cost(old) - cost(new) for old, new in zip(old_rows, new_rows)]


def share_of_resamples_above(least: float, changes: list[float]) -> float:
    """Would the result hold with other questions?

    Draw the questions again at random, many times, and count how often the average change
    is above `least`.
    """
    generator = random.Random(0)
    above = [
        sum(change - least for change in generator.choices(changes, k=len(changes))) > 0
        for _ in range(RESAMPLES)
    ]
    return mean(above)


def rollback_works(old: Version, new: Version) -> bool:
    """Practise the rollback in a temporary folder: does it bring back exactly the old version?"""
    with tempfile.TemporaryDirectory() as folder:
        store = VersionStore(folder)
        old_name = store.add(old, None, "drill", "old")
        start(store, old_name)
        new_name = store.add(new, old_name, "drill", "new")
        store.add_to_log("approve", new_name, "drill", "new")
        restored = rollback(store, "drill", "drill")
        return restored == store.live() == old_name and store.get(restored).hash == old.hash
