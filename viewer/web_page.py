"""Builds a web page for looking through every saved run, call by call. Calls no model."""

from __future__ import annotations

import json
from pathlib import Path

from evals.question_set import load_question_set
from evals.results import Results, read_result
from release.version_store import VersionStore

TEMPLATE = Path(__file__).with_name("web_page.html")
OUTPUT = Path("traces.html")
TITLES = {
    "practice": "Practice",
    "check": "Check",
    "final": "Final test",
    "changed": "After the data changed",
}


def write_page(store: VersionStore, results: Results) -> Path:
    OUTPUT.write_text(build_page(collect(store, results)))
    return OUTPUT


def build_page(data: dict) -> str:
    # "<" is escaped so that no text in the data can end the script.
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text().replace("/*DATA*/ null", text)


def collect(store: VersionStore, results: Results) -> dict:
    return {
        "live": store.live(),
        "versions": {name: describe_version(store, name) for name in store.names()},
        "runs": [describe_run(path) for path in results.paths()],
    }


def describe_version(store: VersionStore, name: str) -> dict:
    entry = store.entry(name)
    return {
        "parent": entry.parent,
        "reason": entry.reason,
        "diff": store.diff(entry.parent, name) if entry.parent else "",
    }


def describe_run(path: Path) -> dict:
    result = read_result(path)
    questions = load_question_set(result["question_set"]).questions
    return {
        "id": path.stem,
        "title": f"{path.stem[:2]} {TITLES[result['set']]}",
        "baseline": result["baseline"]["version"],
        "rightAnswers": {q.text: q.right_answer for q in questions},
        "results": result["results"],
        "runs": result["runs"],
    }
