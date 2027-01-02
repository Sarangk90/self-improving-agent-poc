"""Builds a web page for looking through every saved run, call by call. Calls no model."""

from __future__ import annotations

import json
from pathlib import Path

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.trace_store import read_run
from outer_loop.workspace import Workspace

TEMPLATE = Path(__file__).with_name("web_page.html")
OUTPUT = Path("traces.html")
TITLES = {
    "dev": "Dev",
    "validation": "Validation",
    "test": "Holdout test",
    "attack": "Attack test",
    "drift": "Data drift",
}


def write_page(work: Workspace) -> Path:
    OUTPUT.write_text(build_page(collect(work)))
    return OUTPUT


def build_page(data: dict) -> str:
    # "<" is escaped so that no text in the data can end the script.
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text().replace("/*DATA*/ null", text)


def collect(work: Workspace) -> dict:
    return {
        "live": work.live(),
        "versions": {name: describe_version(work, name) for name in work.experiments.names()},
        "runs": [describe_run(path) for path in work.traces.paths()],
    }


def describe_version(work: Workspace, name: str) -> dict:
    experiment = work.experiments.get(name)
    return {
        "parent": experiment.parent,
        "reason": experiment.reason,
        "diff": work.experiments.diff(experiment.parent, name) if experiment.parent else "",
    }


def describe_run(path: Path) -> dict:
    result = read_run(path)
    questions = load_dataset(result["dataset"]).questions
    return {
        "id": path.stem,
        "title": f"{path.stem[:2]} {TITLES[result['stage']]}",
        "baseline": result["baseline"]["version"],
        "rightAnswers": {q.text: q.right_answer for q in questions},
        "results": result["results"],
        "runs": result["runs"],
    }
