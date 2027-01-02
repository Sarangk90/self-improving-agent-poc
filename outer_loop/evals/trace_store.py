"""Saves every eval run with its traces, and reads them back.

A trace is what the agent did on one question: every tool call with its output, the answer,
the cost and the time. Each file in traces/ holds one eval run and its scores. The optimizer
learns from these files, and the release rules are checked against them.
"""

from __future__ import annotations

import json
from pathlib import Path

from outer_loop.clock import now
from outer_loop.evals.old_names import translate


class TraceStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def paths(self) -> list[Path]:
        return sorted(self.folder.glob("*.json"))

    def all(self) -> list[dict]:
        return [read_run(path) for path in self.paths()]

    def save(self, result: dict) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        number = len(self.paths()) + 1
        path = self.folder / f"{number:02d}-{result['stage']}.json"
        path.write_text(json.dumps({"at": now(), **result}, indent=1) + "\n")
        return path


def read_run(path: Path) -> dict:
    """Read one file, and bring the older ones into today's shape."""
    result = translate(json.loads(path.read_text()))
    if isinstance(result["runs"], list):
        result["runs"] = {result["baseline"]["version"]: result["runs"]}
    result.setdefault("goal", "better")
    result.setdefault("results", {})
    result.setdefault("references", {})
    return result
