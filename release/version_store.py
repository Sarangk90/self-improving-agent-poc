"""Keeps every version, and a log of which one is live.

versions/v1.json, v2.json ...   one file per version, never edited once written
versions/log.json               every change of the live version, oldest first
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from pathlib import Path

from agent.version import Version
from errors import NotAllowedError
from evals.results import now


@dataclass(frozen=True)
class Entry:
    """A version, with where it came from."""

    name: str
    hash: str
    parent: str | None
    author: str
    reason: str
    version: Version


class VersionStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)
        self.log_path = self.folder / "log.json"

    # Versions

    def names(self) -> list[str]:
        names = [path.stem for path in self.folder.glob("v*.json")]
        return sorted(names, key=lambda name: int(name[1:]))

    def entry(self, name: str) -> Entry:
        path = self.folder / f"{name}.json"
        if not path.exists():
            raise NotAllowedError(f"There is no version {name}.")
        saved = json.loads(path.read_text())
        version = Version.from_dict(saved["config"])
        if version.hash != saved["hash"]:
            raise NotAllowedError(
                f"{name} was edited after it was written. Make a new version instead."
            )
        return Entry(name, version.hash, saved["parent"], saved["author"], saved["reason"], version)

    def get(self, name: str) -> Version:
        return self.entry(name).version

    def add(self, version: Version, parent: str | None, author: str, reason: str) -> str:
        for name in self.names():
            if self.entry(name).hash == version.hash:
                raise NotAllowedError(f"This is the same as {name}.")
        name = f"v{len(self.names()) + 1}"
        self._write(
            self.folder / f"{name}.json",
            {
                "version": name,
                "hash": version.hash,
                "parent": parent,
                "author": author,
                "reason": reason,
                "created": now(),
                "config": version.to_dict(),
            },
        )
        return name

    def diff(self, old: str, new: str) -> str:
        old_lines, new_lines = (
            json.dumps(self.get(name).to_dict(), indent=2).splitlines() for name in (old, new)
        )
        return "\n".join(difflib.unified_diff(old_lines, new_lines, old, new, lineterm="", n=1))

    # What is live

    def log(self) -> list[dict]:
        return json.loads(self.log_path.read_text()) if self.log_path.exists() else []

    def live(self) -> str | None:
        log = self.log()
        return log[-1]["live"] if log else None

    def start(self, name: str) -> None:
        if self.log():
            raise NotAllowedError("A version is already live.")
        self.add_to_log("start", name, "setup", "baseline")

    def approve(self, name: str, by: str, results: list[dict]) -> None:
        """Make a version live. It needs a person's name, a passed check and a passed final."""
        if not by.strip():
            raise NotAllowedError("Say who approves it: --by NAME")
        candidate, live = self.entry(name), self.entry(self.live())
        if failed_final(results, candidate.hash):
            raise NotAllowedError(
                f"{name} has failed a final test, so it can't be approved. "
                "Make a new version instead."
            )
        for stage in ("check", "final"):
            if not passed_tests(results, stage, candidate.hash, live.hash):
                raise NotAllowedError(
                    f"{name} has not passed the {stage} test against {live.name}, "
                    "which is live now."
                )
        self.add_to_log("approve", name, by, candidate.reason)

    def rollback(self, by: str, reason: str) -> str:
        """Go back to the version that was live before the last approval still in force."""
        live_in_order = []
        for entry in self.log():
            if entry["action"] == "rollback":
                live_in_order.pop()
            else:
                live_in_order.append(entry["live"])
        if len(live_in_order) < 2:
            raise NotAllowedError("There is nothing to roll back to.")
        previous = live_in_order[-2]
        self.get(previous)  # stops here if the old version was edited
        self.add_to_log("rollback", previous, by, reason)
        return previous

    def add_to_log(self, action: str, name: str, by: str, reason: str) -> None:
        entry = {"action": action, "live": name, "by": by, "reason": reason, "at": now()}
        self._write(self.log_path, [*self.log(), entry])

    def _write(self, path: Path, data) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")


def passed_tests(
    results: list[dict], stage: str, version_hash: str, baseline_hash: str
) -> list[dict]:
    """The saved tests of one stage that this version passed against this baseline."""
    return [
        result
        for result in results
        if result["set"] == stage
        and result["baseline"]["hash"] == baseline_hash
        and any(r["hash"] == version_hash and r["passed"] for r in result["results"].values())
    ]


def failed_final(results: list[dict], version_hash: str) -> bool:
    """One failed final counts for good. Otherwise a version could retry until it got lucky."""
    return any(
        r["hash"] == version_hash and not r["passed"]
        for result in results
        if result["set"] == "final"
        for r in result["results"].values()
    )
