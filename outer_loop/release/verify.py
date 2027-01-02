"""Checks that the live config got there by the rules. Calls no model.

The saved verdicts are not trusted. Every answer is scored again and every rule is applied
again. What this can't see is whether the saved answers really came from the model.
"""

from __future__ import annotations

from pathlib import Path

from outer_loop.evals.dataset import Dataset, load_dataset
from outer_loop.evals.grading import is_right
from outer_loop.evals.old_names import DATASETS as OLD_DATASET_NAMES
from outer_loop.evals.runner import TRIES_PER_QUESTION, summarize
from outer_loop.evals.trace_store import read_run
from outer_loop.experiments.store import ExperimentStore
from outer_loop.git import commits_that_changed, file_at, git
from outer_loop.release.approval import REQUIRED_STAGES, refuse_untested
from outer_loop.release.gate import LIMITS, decide
from outer_loop.workspace import CONFIG, EXPERIMENTS, TRACES, Workspace
from research_agent.config import AgentConfig
from research_agent.errors import NotAllowedError

DATASETS = Path("outer_loop/evals/datasets")
RECORDS = tuple(f"{folder}/" for folder in (EXPERIMENTS, TRACES, DATASETS))


def find_problems(work: Workspace, since: str | None = None) -> list[str]:
    """Return every broken rule. `since` is a branch or commit to compare the files with."""
    problems = []
    try:
        for path in work.traces.paths():
            for problem in check_eval(read_run(path), work.experiments):
                problems.append(f"{path}: {problem}")
        check_live(work)
        if since:
            start = git("merge-base", since, "HEAD", cwd=work.root)
            changes = changed_files(work, start)
            problems += check_records(changes)
            problems += check_config_change(work, start, changes)
    except NotAllowedError as refusal:
        problems.append(str(refusal))
    return problems


# Part 1: does each saved eval run add up?


def check_eval(run: dict, experiments: ExperimentStore) -> list[str]:
    dataset = load_dataset(run["dataset"])
    if dataset.fingerprint != run["questions"]:
        return [f"the questions are not the ones in {dataset.name}.json"]

    baseline = run["baseline"]
    saved = {baseline["version"]: baseline, **run["results"], **run["references"]}
    if set(saved) != set(run["runs"]):
        return ["the versions tested and the versions saved differ"]

    problems = []
    for name, rows in run["runs"].items():
        problems += check_answers(name, rows, dataset)
        problems += check_saved_version(name, saved[name], rows, experiments)
    if not problems and run["stage"] in REQUIRED_STAGES:
        problems += check_verdicts(run, dataset, experiments)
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


def check_saved_version(
    name: str, saved: dict, rows: list[dict], experiments: ExperimentStore
) -> list[str]:
    problems = []
    if experiments.get(name).hash != saved["hash"]:
        problems.append(f"the hash of {name} is not the one in {experiments.folder}/")
    if "summary" in saved and saved["summary"] != summarize(rows):
        problems.append(f"the summary of {name} does not match its answers")
    return problems


def check_verdicts(run: dict, dataset: Dataset, experiments: ExperimentStore) -> list[str]:
    baseline = run["baseline"]["version"]
    problems = []
    for name, result in run["results"].items():
        rules = decide(
            dataset,
            experiments.config(baseline),
            experiments.config(name),
            run["runs"][baseline],
            run["runs"][name],
            run["limits"],
        )
        passed = all(rule["passed"] for rule in rules)
        if result["rules"] != rules or result["passed"] != passed:
            problems.append(f"the verdict on {name} does not follow from its answers")
    return problems


# Part 2: did the live config pass its evals?


def check_live(work: Workspace) -> None:
    live = work.experiments.get(work.live())
    if live.parent:
        refuse_untested(work.experiments, work.traces.all(), live.name, live.parent)


# Part 3: does a pull request follow the rules?


def changed_files(work: Workspace, start: str) -> list[tuple[str, str]]:
    """The status and path of each change. Leaves out records that only moved."""
    options = ("--find-renames=100%", "--name-status")
    lines = git("diff", *options, start, "HEAD", cwd=work.root).splitlines()
    return [
        (status[0], path)
        for status, *paths in (line.split("\t") for line in lines)
        if not only_moved(paths)
        for path in paths
    ]


def only_moved(paths: list[str]) -> bool:
    """The records may move as a whole, if every file keeps its content and its name.

    The only new names allowed are today's terms for the first datasets.
    """
    if len(paths) == 1:
        return False
    old, new = paths
    old_name = Path(old).stem
    allowed_name = OLD_DATASET_NAMES.get(old_name, old_name)
    return new.startswith(RECORDS) and Path(new).stem == allowed_name


def check_records(changes: list[tuple[str, str]]) -> list[str]:
    """Experiments, traces and datasets are only ever added."""
    return [
        f"{path} was changed or removed after it was saved"
        for status, path in changes
        if path.startswith(RECORDS) and status != "A"
    ]


def check_config_change(work: Workspace, start: str, changes: list[tuple[str, str]]) -> list[str]:
    old_text = file_at(start, CONFIG, cwd=work.root)
    if old_text is None or old_text == work.config_path.read_text():
        return []
    problems = []
    # It comes alone, so that it can't loosen the limits it needs.
    others = [path for _, path in changes if path != str(CONFIG) and not path.startswith(RECORDS)]
    if others:
        problems.append(f"a new live config must come alone, but {', '.join(others)} changed too")
    if not was_live_before(work, start):
        old_live = work.experiments.name_of(AgentConfig.from_toml(old_text))
        refuse_untested(work.experiments, work.traces.all(), work.live(), old_live)
        problems += check_limits(work)
    return problems


def was_live_before(work: Workspace, start: str) -> bool:
    """Then this is a rollback, which needs no new evals."""
    live = work.config_path.read_text()
    commits = commits_that_changed(CONFIG, until=start, cwd=work.root)
    return any(file_at(commit, CONFIG, cwd=work.root) == live for commit in commits)


def check_limits(work: Workspace) -> list[str]:
    live = work.live()
    return [
        f"{path} used other limits than outer_loop/release/gate.py has now"
        for path in work.traces.paths()
        for run in [read_run(path)]
        if run["results"].get(live, {}).get("passed") and run["limits"] != LIMITS[run["goal"]]
    ]
