"""What the improvement loop works on: the agent's versions, the traces and the OpenAI client."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from outer_loop.evals.dataset import Dataset
from outer_loop.evals.runner import run_eval
from outer_loop.evals.trace_store import TraceStore
from research_agent.memory import MemorySearch
from research_agent.model import Budget, Model, connect
from research_agent.version import Version
from research_agent.version_store import VersionStore

RECORDED_VERSIONS = Path("research_agent/versions")
RECORDED_TRACES = Path("outer_loop/evals/traces")


class Workspace:
    def __init__(self, versions: Path, traces: Path, max_usd: float, client=None):
        self.store = VersionStore(versions)
        self.traces = TraceStore(traces)
        self.budget = Budget(max_usd)
        if client:
            self.client = client

    @classmethod
    def recorded(cls, max_usd: float) -> Workspace:
        """The real history, kept in git."""
        return cls(RECORDED_VERSIONS, RECORDED_TRACES, max_usd)

    @classmethod
    def playground(cls, folder: Path, max_usd: float, client=None) -> Workspace:
        """A separate history that starts with version 1."""
        work = cls(folder / "versions", folder / "traces", max_usd, client)
        if not work.store.log():
            first = work.store.add(Version(), None, "setup", "Baseline.")
            work.store.add_to_log("start", first, "setup", "baseline")
        return work

    @cached_property
    def client(self):
        """Created on first use, so that commands without a model need no API key."""
        return connect()

    @cached_property
    def memory(self) -> MemorySearch:
        return MemorySearch(self.client)

    def model(self, name: str, effort: str) -> Model:
        return Model(self.client, name, effort, self.budget)

    def run_eval(self, names: list[str], dataset: Dataset) -> dict[str, list[dict]]:
        versions = {name: self.store.get(name) for name in names}
        return run_eval(versions, dataset, self.client, self.budget, self.memory)
