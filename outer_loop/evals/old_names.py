"""The names used before this project took over the usual terms for evals.

Saved traces are never edited, so the old names are translated when a file is read.
"""

from __future__ import annotations

DATASETS = {
    "practice": "dev",
    "practice-wide": "dev-wide",
    **{f"check-{number}": f"validation-{number}" for number in range(1, 6)},
    **{f"final-{number}": f"test-{number}" for number in range(1, 6)},
}
STAGES = {"practice": "dev", "check": "validation", "final": "test", "changed": "drift"}
KEYS = {
    "set": "stage",
    "group": "slice",
    "groups": "slices",
    "max_group_drop": "max_slice_drop",
}
RULES = {"no group got worse": "no slice got worse"}

# The first runs were saved before each dataset had its own file.
FIRST_DATASETS = {
    ("practice", 1): "dev",
    ("wide", 1): "dev-wide",
    ("check", 1): "validation-1",
    ("check", 2): "validation-2",
    ("check", 3): "validation-3",
    ("final", 1): "test-1",
    ("final2", 1): "test-2",
    ("final2", 2): "test-3",
    ("changed", 1): "records-fixed",
}


def translate(saved: dict) -> dict:
    """Bring a saved eval run into today's names. Newer files pass through unchanged."""
    if "stage" in saved:
        return saved
    if "dataset" in saved:
        dataset = DATASETS.get(saved["dataset"], saved["dataset"])
    else:
        dataset = FIRST_DATASETS[saved.get("source", saved["set"]), saved.get("seed", 1)]
    run = rename_keys(saved)
    for result in run.get("results", {}).values():
        for rule in result.get("rules", []):
            rule["rule"] = RULES.get(rule["rule"], rule["rule"])
    return {**run, "stage": STAGES[saved["set"]], "dataset": dataset}


def rename_keys(value):
    if isinstance(value, dict):
        return {KEYS.get(key, key): rename_keys(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rename_keys(item) for item in value]
    return value
