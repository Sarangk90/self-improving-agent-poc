"""Turns failed practice runs into new versions of the agent.

A candidate is only a file in research_agent/versions/. It does nothing until it passes the
tests and a person approves it.
"""

from __future__ import annotations

from outer_loop.improver.agent import IMPROVER_EFFORT, IMPROVER_MODEL, rewrite_tools, write_lesson
from outer_loop.improver.analysis import failing_rows, latest_failures
from outer_loop.workspace import Workspace
from research_agent.model import Model
from research_agent.version import LOOK_FOR_CORRECTIONS, Memory

SIMILARITY_MARGIN = 0.05


def propose_lesson(work: Workspace, parent: str) -> list[str]:
    """One lesson, stored in two ways: as a rule and as a memory."""
    version = work.store.get(parent)
    rows, practice = latest_failures(work, parent)
    lesson = write_lesson(improver_model(work), version, rows, practice)
    memory = Memory(
        when=lesson.when,
        lesson=lesson.text,
        min_similarity=pick_min_similarity(work, parent, lesson.when, failing_rows(rows)),
    )
    candidates = {
        f"Lesson as a rule. {lesson.diagnosis}": version.with_rule(lesson.text),
        f"Lesson as a memory. {lesson.diagnosis}": version.with_memory(memory),
    }
    return [
        work.store.add(candidate, parent, IMPROVER_MODEL, reason)
        for reason, candidate in candidates.items()
    ]


def propose_tool_descriptions(work: Workspace, parent: str) -> list[str]:
    version = work.store.get(parent)
    rows, practice = latest_failures(work, parent)
    rewrite = rewrite_tools(improver_model(work), version, rows, practice)
    candidate = version.with_tool_descriptions(rewrite.descriptions)
    reason = f"New tool descriptions. {rewrite.diagnosis}"
    return [work.store.add(candidate, parent, IMPROVER_MODEL, reason)]


def propose_own_rule(work: Workspace, parent: str, rule: str, author: str) -> list[str]:
    candidate = work.store.get(parent).with_rule(rule)
    return [work.store.add(candidate, parent, author, "Hand-written lesson as a rule.")]


def propose_workflow(work: Workspace, parent: str, author: str) -> list[str]:
    candidate = work.store.get(parent).with_workflow_step(LOOK_FOR_CORRECTIONS)
    reason = "Hand-written workflow step: code always looks for corrections."
    return [work.store.add(candidate, parent, author, reason)]


def propose_effort(work: Workspace, parent: str, effort: str, author: str) -> list[str]:
    candidate = work.store.get(parent).with_effort(effort)
    reason = f"Same agent with {effort} reasoning effort."
    return [work.store.add(candidate, parent, author, reason)]


def improver_model(work: Workspace) -> Model:
    return work.model(IMPROVER_MODEL, IMPROVER_EFFORT)


def pick_min_similarity(work: Workspace, parent: str, when: str, failing: list[dict]) -> float:
    """Just loose enough that the memory is found for every practice question that failed."""
    embedding_model = work.store.get(parent).embedding_model
    questions = [row["question"] for row in failing]
    work.memory.load(embedding_model, [when, *questions])
    similarities = [work.memory.similarity(embedding_model, when, q) for q in questions]
    return round(min(similarities) - SIMILARITY_MARGIN, 3)
