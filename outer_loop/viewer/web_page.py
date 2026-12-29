"""Builds a web page for looking through every saved run, call by call. Calls no model."""

from __future__ import annotations

import json
from pathlib import Path

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.trace_store import TraceStore, read_run
from research_agent.version_store import VersionStore

TEMPLATE = Path(__file__).with_name("web_page.html")
OUTPUT = Path("traces.html")
TITLES = {
    "practice": "Practice",
    "check": "Check",
    "final": "Final test",
    "changed": "After the data changed",
}


def write_page(store: VersionStore, traces: TraceStore) -> Path:
    OUTPUT.write_text(build_page(collect(store, traces)))
    return OUTPUT


def build_page(data: dict) -> str:
    # "<" is escaped so that no text in the data can end the script.
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text().replace("/*DATA*/ null", text)


def collect(store: VersionStore, traces: TraceStore) -> dict:
    return {
        "live": store.live(),
        "versions": {name: describe_version(store, name) for name in store.names()},
        "runs": [describe_run(path) for path in traces.paths()],
    }


def describe_version(store: VersionStore, name: str) -> dict:
    entry = store.entry(name)
    return {
        "parent": entry.parent,
        "reason": entry.reason,
        "diff": store.diff(entry.parent, name) if entry.parent else "",
    }


def describe_run(path: Path) -> dict:
    result = read_run(path)
    questions = load_dataset(result["dataset"]).questions
    return {
        "id": path.stem,
        "title": f"{path.stem[:2]} {TITLES[result['set']]}",
        "baseline": result["baseline"]["version"],
        "rightAnswers": {q.text: q.right_answer for q in questions},
        "results": result["results"],
        "runs": result["runs"],
    }
