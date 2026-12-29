"""Checks that every version that was ever live got there by the rules. Calls no model.

The saved verdicts are not trusted. Every answer is scored again and every rule is applied
again. What this can't see is whether the saved answers really came from the model.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from outer_loop.evals.dataset import Dataset, load_dataset
from outer_loop.evals.grading import is_right
from outer_loop.evals.runner import TRIES_PER_QUESTION, summarize
from outer_loop.evals.trace_store import TraceStore, read_run
from outer_loop.release.approval import approve, rollback, start
from outer_loop.release.gate import GOALS, judge
from research_agent.errors import NotAllowedError
from research_agent.version_store import VersionStore

DATASETS_FOLDER = Path("outer_loop/evals/datasets")


def find_problems(store: VersionStore, traces: TraceStore, since: str | None = None) -> list[str]:
    """Return every broken rule. `since` is a branch or commit to compare the files with."""
    problems = []
    try:
        for path in traces.paths():
            for problem in check_test(read_run(path), store):
                problems.append(f"{path}: {problem}")
        problems += replay_log(store, traces.all())
    except NotAllowedError as refusal:  # for example, a version file that was edited
        problems.append(str(refusal))
    if since:
        problems += check_changes(since, store, traces)
    return problems


# Part 1: does each saved test add up?


def check_test(test: dict, store: VersionStore) -> list[str]:
    dataset = load_dataset(test["dataset"])
    if dataset.fingerprint != test["questions"]:
        return [f"the questions are not the ones in {dataset.name}.json"]

    baseline = test["baseline"]
    saved = {baseline["version"]: baseline, **test["results"], **test["references"]}
    if set(saved) != set(test["runs"]):
        return ["the versions tested and the versions saved differ"]

    problems = []
    for name, rows in test["runs"].items():
        problems += check_answers(name, rows, dataset)
        problems += check_saved_version(name, saved[name], rows, store)
    if not problems and test["set"] in ("check", "final"):
        problems += check_verdicts(test, store)
    return problems


def check_answers(name: str, rows: list[dict], dataset: Dataset) -> list[str]:
    if [row["question"] for row in rows] != [q.text for q in dataset.questions]:
        return [f"{name} was not asked every question"]
    problems = []
    if any(len(row["tries"]) != TRIES_PER_QUESTION for row in rows):
        problems.append(f"{name} has missing tries")
    wrong_scores = sum(
        t["right"] != is_right(question, t["answer"])
        for question, row in zip(dataset.questions, rows)
        for t in row["tries"]
    )
    if wrong_scores:
        problems.append(f"{name} has {wrong_scores} answer(s) scored wrongly")
    return problems


def check_saved_version(name: str, saved: dict, rows: list[dict], store: VersionStore) -> list[str]:
    problems = []
    if store.entry(name).hash != saved["hash"]:
        problems.append(f"the hash of {name} is not the one in {store.folder}/")
    if "summary" in saved and saved["summary"] != summarize(rows):
        problems.append(f"the summary of {name} does not match its answers")
    return problems


def check_verdicts(test: dict, store: VersionStore) -> list[str]:
    baseline = test["baseline"]["version"]
    problems = []
    for name, result in test["results"].items():
        rules = judge(
            store.get(baseline),
            store.get(name),
            test["runs"][baseline],
            test["runs"][name],
            test["limits"],
        )
        passed = all(rule["passed"] for rule in rules)
        if result["rules"] != rules or result["passed"] != passed:
            problems.append(f"the verdict on {name} does not follow from its answers")
    return problems


# Part 2: was every change of the live version allowed?


def replay_log(store: VersionStore, tests: list[dict]) -> list[str]:
    """Make every change again. `approve` and `rollback` refuse what the rules don't allow."""
    with tempfile.TemporaryDirectory() as folder:
        replayed = VersionStore(folder)
        for name in store.names():
            shutil.copy(store.folder / f"{name}.json", folder)
        for number, entry in enumerate(store.log(), 1):
            try:
                replay_entry(replayed, entry, tests)
            except NotAllowedError as refusal:
                return [f"log entry {number} is not allowed: {refusal}"]
            if replayed.live() != entry["live"]:
                return [
                    f"log entry {number} says {entry['live']} is live, "
                    f"but the rules give {replayed.live()}"
                ]
    return []


def replay_entry(store: VersionStore, entry: dict, tests: list[dict]) -> None:
    action = entry["action"]
    if action == "start":
        start(store, entry["live"])
    elif action == "approve":
        known_then = [test for test in tests if test["at"] <= entry["at"]]
        approve(store, entry["live"], entry["by"], known_then)
    elif action == "rollback":
        rollback(store, entry["by"], entry["reason"])
    else:
        raise NotAllowedError(f"{action} is not a known action")


# Part 3: does a pull request only add to the history?


def check_changes(since: str, store: VersionStore, traces: TraceStore) -> list[str]:
    start = git("merge-base", since, "HEAD").strip()
    log = str(store.log_path)
    folders = tuple(f"{f}/" for f in (store.folder, traces.folder, DATASETS_FOLDER))
    options = ("--find-renames=100%", "--name-status")
    lines = [line.split("\t") for line in git("diff", *options, start, "HEAD").splitlines()]
    changes = [
        (status[0], path)
        for status, *paths in lines
        if not only_moved(paths, folders)
        for path in paths
    ]
    problems = [
        f"{path} was changed or removed after it was saved"
        for status, path in changes
        if path.startswith(folders) and path != log and status != "A"
    ]
    changed_paths = [path for _, path in changes]
    if log in changed_paths:
        other_paths = [path for path in changed_paths if not path.startswith(folders)]
        old_log = json.loads(git("show", f"{start}:{log}"))
        problems += check_release(old_log, other_paths, store, traces)
    return problems


def only_moved(paths: list[str], folders: tuple[str, ...]) -> bool:
    """The history may move as a whole, if every file keeps its name and content."""
    if len(paths) == 1:
        return False
    old, new = paths
    return new.startswith(folders) and Path(old).name == Path(new).name


def check_release(
    old_log: list[dict], other_paths: list[str], store: VersionStore, traces: TraceStore
) -> list[str]:
    """A change of the live version comes alone, so it can't loosen the limits it needs."""
    problems = []
    if store.log()[: len(old_log)] != old_log:
        problems.append("old entries in the log were changed")
    if other_paths:
        problems.append(
            "a change of the live version must come alone, "
            f"but this also changes {', '.join(other_paths)}"
        )
    new_entries = store.log()[len(old_log) :]
    approved = {entry["live"] for entry in new_entries if entry["action"] == "approve"}
    for path in traces.paths():
        test = read_run(path)
        passed = {name for name, r in test["results"].items() if r.get("passed")}
        if passed & approved and test["limits"] != GOALS[test["goal"]]:
            problems.append(f"{path} used other limits than outer_loop/release/gate.py has now")
    return problems


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True).stdout
