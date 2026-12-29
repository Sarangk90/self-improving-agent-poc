"""Stores every version of the agent, and a log of which one is live.

versions/v1.json, v2.json ...   one file per version, never edited once written
versions/log.json               every change of the live version, oldest first

This only stores. release/approval.py decides whether a version may go live.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from research_agent.errors import NotAllowedError
from research_agent.version import Version

VERSIONS_FOLDER = Path(__file__).parent / "versions"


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

    def add_to_log(self, action: str, name: str, by: str, reason: str) -> None:
        entry = {"action": action, "live": name, "by": by, "reason": reason, "at": now()}
        self._write(self.log_path, [*self.log(), entry])

    def _write(self, path: Path, data) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
