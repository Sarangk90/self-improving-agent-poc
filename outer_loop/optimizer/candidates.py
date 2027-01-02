"""Turns failed runs on the dev set into candidates: new versions of the agent.

A candidate is only a file in outer_loop/experiments/versions/. It does nothing until it passes the
evals and a person approves it.
"""

from __future__ import annotations

from outer_loop.optimizer.agent import (
    OPTIMIZER_EFFORT,
    OPTIMIZER_MODEL,
    rewrite_tools,
    write_lesson,
)
from outer_loop.optimizer.analysis import failing_rows, latest_failures
from outer_loop.workspace import Workspace
from research_agent.config import LOOK_FOR_CORRECTIONS, Memory
from research_agent.model import Model

SIMILARITY_MARGIN = 0.05


def propose_lesson(work: Workspace, parent: str) -> list[str]:
    """One lesson, stored in two ways: as a rule and as a memory."""
    config = work.experiments.config(parent)
    rows, dev_set = latest_failures(work, parent)
    lesson = write_lesson(optimizer_model(work), config, rows, dev_set)
    memory = Memory(
        when=lesson.when,
        lesson=lesson.text,
        min_similarity=pick_min_similarity(work, parent, lesson.when, failing_rows(rows)),
    )
    candidates = {
        f"Lesson as a rule. {lesson.diagnosis}": config.with_rule(lesson.text),
        f"Lesson as a memory. {lesson.diagnosis}": config.with_memory(memory),
    }
    return [
        work.experiments.add(candidate, parent, OPTIMIZER_MODEL, reason)
        for reason, candidate in candidates.items()
    ]


def propose_tool_descriptions(work: Workspace, parent: str) -> list[str]:
    config = work.experiments.config(parent)
    rows, dev_set = latest_failures(work, parent)
    rewrite = rewrite_tools(optimizer_model(work), config, rows, dev_set)
    candidate = config.with_tool_descriptions(rewrite.descriptions)
    reason = f"New tool descriptions. {rewrite.diagnosis}"
    return [work.experiments.add(candidate, parent, OPTIMIZER_MODEL, reason)]


def propose_own_rule(work: Workspace, parent: str, rule: str, author: str) -> list[str]:
    candidate = work.experiments.config(parent).with_rule(rule)
    return [work.experiments.add(candidate, parent, author, "Hand-written lesson as a rule.")]


def propose_workflow(work: Workspace, parent: str, author: str) -> list[str]:
    candidate = work.experiments.config(parent).with_workflow_step(LOOK_FOR_CORRECTIONS)
    reason = "Hand-written workflow step: code always looks for corrections."
    return [work.experiments.add(candidate, parent, author, reason)]


def propose_effort(work: Workspace, parent: str, effort: str, author: str) -> list[str]:
    candidate = work.experiments.config(parent).with_effort(effort)
    reason = f"Same agent with {effort} reasoning effort."
    return [work.experiments.add(candidate, parent, author, reason)]


def optimizer_model(work: Workspace) -> Model:
    return work.model(OPTIMIZER_MODEL, OPTIMIZER_EFFORT)


def pick_min_similarity(work: Workspace, parent: str, when: str, failing: list[dict]) -> float:
    """Just loose enough that the memory is found for every dev question that failed."""
    embedding_model = work.experiments.config(parent).embedding_model
    questions = [row["question"] for row in failing]
    work.memory.load(embedding_model, [when, *questions])
    similarities = [work.memory.similarity(embedding_model, when, q) for q in questions]
    return round(min(similarities) - SIMILARITY_MARGIN, 3)
