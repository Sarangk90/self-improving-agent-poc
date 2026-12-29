"""What every command works with: the versions, the saved results and the OpenAI client."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from agent.memory import MemorySearch
from agent.model import Budget, Model, connect
from agent.version import Version
from evals.question_set import QuestionSet
from evals.results import Results
from evals.run_eval import run_eval
from improve.improver import IMPROVER_EFFORT, IMPROVER_MODEL
from release.version_store import VersionStore


class Workspace:
    def __init__(self, folder: Path | str = ".", max_usd: float = 3.0, client=None):
        self.store = VersionStore(Path(folder) / "versions")
        self.results = Results(Path(folder) / "evidence")
        self.budget = Budget(max_usd)
        if client:
            self.client = client
        if not self.store.log():
            first = self.store.add(Version(), None, "setup", "Baseline.")
            self.store.start(first)

    @cached_property
    def client(self):
        """Created on first use, so that commands without a model need no API key."""
        return connect()

    @cached_property
    def memory(self) -> MemorySearch:
        return MemorySearch(self.client)

    def improver(self) -> Model:
        return Model(self.client, IMPROVER_MODEL, IMPROVER_EFFORT, self.budget)

    def run_eval(self, names: list[str], question_set: QuestionSet) -> dict[str, list[dict]]:
        versions = {name: self.store.get(name) for name in names}
        return run_eval(versions, question_set, self.client, self.budget, self.memory)
