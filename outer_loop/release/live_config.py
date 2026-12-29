"""Changes the live config, one commit for each change.

In this repository a change is a pull request, and merging it is the approval. A playground
has no GitHub, so there the change is committed directly.
"""

from __future__ import annotations

from dataclasses import dataclass

from outer_loop.git import commits_that_changed, file_at
from outer_loop.release.approval import refuse_untested
from outer_loop.release.release_notes import describe_release
from outer_loop.workspace import CONFIG, Workspace, commit_everything
from research_agent.config import AgentConfig
from research_agent.errors import NotAllowedError


@dataclass(frozen=True)
class Change:
    """A new live config, with the text a person reads before approving it."""

    branch: str
    title: str
    body: str
    config: AgentConfig


def plan_release(work: Workspace, name: str) -> Change:
    live = work.live()
    refuse_untested(work.experiments, work.traces.all(), name, live)
    experiment = work.experiments.get(name)
    return Change(
        branch=f"release/{name}",
        title=f"Release {name}: {experiment.reason.split('. ')[0]}",
        body=describe_release(work, name, live),
        config=experiment.config,
    )


def plan_rollback(work: Workspace, reason: str) -> Change:
    """Back to the config that was live before. It needs no new test, so it is quick."""
    live = work.live()
    previous = previous_config(work)
    name = work.experiments.name_of(previous)
    return Change(
        branch=f"rollback/{live}-to-{name}",
        title=f"Roll back from {live} to {name}",
        body=f"{reason}\n\n{name} was live before {live}.",
        config=previous,
    )


def previous_config(work: Workspace) -> AgentConfig:
    commits = commits_that_changed(CONFIG, cwd=work.root)
    if len(commits) < 2:
        raise NotAllowedError("There is nothing to roll back to.")
    return AgentConfig.from_toml(file_at(commits[1], CONFIG, cwd=work.root))


def commit_change(work: Workspace, change: Change, by: str) -> None:
    """For a playground."""
    if not by.strip():
        raise NotAllowedError("Say who approves it: --by NAME")
    work.config_path.write_text(change.config.to_toml())
    commit_everything(work.root, f"{change.title}\n\n{change.body}", by)
