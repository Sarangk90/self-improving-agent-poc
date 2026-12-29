"""Saves every test run as a file, and reads them back.

Each file in evidence/ holds the questions, every tool call, every answer and the score.
The improver learns from these files, and the release rules are checked against them.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

# The first runs were saved before each question set had its own file.
OLD_QUESTION_SETS = {
    ("practice", 1): "practice",
    ("wide", 1): "practice-wide",
    ("check", 1): "check-1",
    ("check", 2): "check-2",
    ("check", 3): "check-3",
    ("final", 1): "final-1",
    ("final2", 1): "final-2",
    ("final2", 2): "final-3",
    ("changed", 1): "records-fixed",
}


class Results:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def paths(self) -> list[Path]:
        return sorted(self.folder.glob("*.json"))

    def all(self) -> list[dict]:
        return [read_result(path) for path in self.paths()]

    def save(self, result: dict) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        number = len(self.paths()) + 1
        path = self.folder / f"{number:02d}-{result['set']}.json"
        path.write_text(json.dumps({"at": now(), **result}, indent=1) + "\n")
        return path


def read_result(path: Path) -> dict:
    """Read one file, and bring the older ones into today's shape."""
    result = json.loads(path.read_text())
    if "question_set" not in result:
        old_name = (result.get("source", result["set"]), result.get("seed", 1))
        result["question_set"] = OLD_QUESTION_SETS[old_name]
    if isinstance(result["runs"], list):
        result["runs"] = {result["baseline"]["version"]: result["runs"]}
    result.setdefault("goal", "better")
    result.setdefault("results", {})
    result.setdefault("references", {})
    return result


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
