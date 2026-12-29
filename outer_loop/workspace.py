"""What the outer loop works on: the live config, the experiments, the traces and OpenAI."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from outer_loop.evals.dataset import Dataset
from outer_loop.evals.runner import run_eval
from outer_loop.evals.trace_store import TraceStore
from outer_loop.experiments.store import ExperimentStore
from outer_loop.git import git
from research_agent.config import load_config
from research_agent.errors import NotAllowedError
from research_agent.memory import MemorySearch
from research_agent.model import Budget, Model, connect

CONFIG = Path("research_agent/config.toml")
EXPERIMENTS = Path("outer_loop/experiments/versions")
TRACES = Path("outer_loop/evals/traces")
FIRST_VERSION = "v1"


class Workspace:
    """A Git repository with the files above in it.

    That is either this repository, or a playground: a small one of your own that starts
    with version 1.
    """

    def __init__(self, root: Path = Path("."), max_usd: float = 3.0, client=None):
        self.root = root
        self.experiments = ExperimentStore(root / EXPERIMENTS)
        self.traces = TraceStore(root / TRACES)
        self.budget = Budget(max_usd)
        if client:
            self.client = client

    @property
    def config_path(self) -> Path:
        return self.root / CONFIG

    def live(self) -> str:
        """The name of the experiment that is live."""
        name = self.experiments.name_of(load_config(self.config_path))
        if not name:
            raise NotAllowedError(f"{CONFIG} is not one of the versions in {EXPERIMENTS}/.")
        return name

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
        configs = {name: self.experiments.config(name) for name in names}
        return run_eval(configs, dataset, self.client, self.budget, self.memory)


def open_playground(root: Path, max_usd: float, client=None) -> Workspace:
    work = Workspace(root, max_usd, client)
    if not work.config_path.exists():
        first = Workspace().experiments.config(FIRST_VERSION)
        work.experiments.add(first, None, "setup", "Baseline.")
        work.config_path.parent.mkdir(parents=True)
        work.config_path.write_text(first.to_toml())
        git("init", "-q", "-b", "main", cwd=root)
        commit_everything(root, "Start with v1", "setup")
    return work


def commit_everything(root: Path, message: str, author: str) -> None:
    identity = ("-c", f"user.name={author}", "-c", "user.email=playground@example.com")
    git("add", "--all", cwd=root)
    git(*identity, "-c", "commit.gpgsign=false", "commit", "-q", "-m", message, cwd=root)
