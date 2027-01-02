"""Keeps every config that was ever tried, in versions/v1.json, v2.json and so on.

This is a lab notebook. Nothing here is live: the application only reads its own config.toml.
A version is never edited once it is written, so a test result always belongs to one config.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from pathlib import Path

from outer_loop.clock import now
from research_agent.config import AgentConfig
from research_agent.errors import NotAllowedError


@dataclass(frozen=True)
class Experiment:
    """A config, with where it came from."""

    name: str
    parent: str | None
    author: str
    reason: str
    config: AgentConfig

    @property
    def hash(self) -> str:
        return self.config.hash


class ExperimentStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def names(self) -> list[str]:
        names = [path.stem for path in self.folder.glob("v*.json")]
        return sorted(names, key=lambda name: int(name[1:]))

    def get(self, name: str) -> Experiment:
        path = self.folder / f"{name}.json"
        if not path.exists():
            raise NotAllowedError(f"There is no version {name}.")
        saved = json.loads(path.read_text())
        config = AgentConfig.from_dict(saved["config"])
        if config.hash != saved["hash"]:
            raise NotAllowedError(
                f"{name} was edited after it was written. Make a new version instead."
            )
        return Experiment(name, saved["parent"], saved["author"], saved["reason"], config)

    def config(self, name: str) -> AgentConfig:
        return self.get(name).config

    def name_of(self, config: AgentConfig) -> str | None:
        return next((name for name in self.names() if self.get(name).hash == config.hash), None)

    def add(self, config: AgentConfig, parent: str | None, author: str, reason: str) -> str:
        if same := self.name_of(config):
            raise NotAllowedError(f"This is the same as {same}.")
        name = f"v{len(self.names()) + 1}"
        saved = {
            "version": name,
            "hash": config.hash,
            "parent": parent,
            "author": author,
            "reason": reason,
            "created": now(),
            "config": config.to_dict(),
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{name}.json").write_text(json.dumps(saved, indent=2) + "\n")
        return name

    def diff(self, old: str, new: str) -> str:
        old_lines, new_lines = (self.config(name).to_toml().splitlines() for name in (old, new))
        return "\n".join(difflib.unified_diff(old_lines, new_lines, old, new, lineterm="", n=1))
