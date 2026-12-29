"""Turns failed practice runs into new versions of the agent.

A candidate is only a file in versions/. It does nothing until it passes the tests and a
person approves it.
"""

from __future__ import annotations

from agent.version import LOOK_FOR_CORRECTIONS, Memory
from errors import NotAllowedError
from evals.question_set import QuestionSet, load_question_set
from improve.improver import IMPROVER_MODEL, failing_rows, rewrite_tools, write_lesson
from workspace import Workspace

MIN_FAILING_QUESTIONS = 2
SIMILARITY_MARGIN = 0.05


def propose_lesson(work: Workspace, parent: str) -> list[str]:
    """One lesson, stored in two ways: as a rule and as a memory."""
    version = work.store.get(parent)
    rows, practice = latest_failures(work, parent)
    lesson = write_lesson(work.improver(), version, rows, practice)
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
    rewrite = rewrite_tools(work.improver(), version, rows, practice)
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


def latest_failures(work: Workspace, parent: str) -> tuple[list[dict], QuestionSet]:
    """The newest practice run of this version. Refuses if there is no pattern to learn from."""
    parent_hash = work.store.entry(parent).hash
    practice_runs = [
        result
        for result in work.results.all()
        if result["set"] == "practice" and result["baseline"]["hash"] == parent_hash
    ]
    if not practice_runs:
        raise NotAllowedError(f"Run `practice` with {parent} first.")
    newest = practice_runs[-1]
    rows = newest["runs"][newest["baseline"]["version"]]
    if len(failing_rows(rows)) < MIN_FAILING_QUESTIONS:
        raise NotAllowedError(
            "Fewer than two questions fail most of the time. "
            "One failure is not a pattern, so nothing is proposed."
        )
    return rows, load_question_set(newest["question_set"])


def pick_min_similarity(work: Workspace, parent: str, when: str, failing: list[dict]) -> float:
    """Just loose enough that the memory is found for every practice question that failed."""
    embedding_model = work.store.get(parent).embedding_model
    questions = [row["question"] for row in failing]
    work.memory.load(embedding_model, [when, *questions])
    similarities = [work.memory.similarity(embedding_model, when, q) for q in questions]
    return round(min(similarities) - SIMILARITY_MARGIN, 3)
