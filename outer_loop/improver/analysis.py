"""Analyses the traces of a practice run. Plain code, no model.

It finds the questions that keep failing, and picks the traces the improver should read.
"""

from __future__ import annotations

from outer_loop.evals.dataset import Dataset, Question, load_dataset
from outer_loop.evals.runner import mostly_wrong
from outer_loop.workspace import Workspace
from research_agent.config import AgentConfig
from research_agent.errors import NotAllowedError

MIN_FAILING_QUESTIONS = 2


def latest_failures(work: Workspace, parent: str) -> tuple[list[dict], Dataset]:
    """The newest practice run of this version. Refuses if there is no pattern to learn from."""
    parent_hash = work.experiments.get(parent).hash
    practice_runs = [
        result
        for result in work.traces.all()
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
    return rows, load_dataset(newest["dataset"])


def analyze_traces(config: AgentConfig, rows: list[dict], practice: Dataset) -> dict:
    """What the improver reads: one wrong try for each failing question, with feedback, and one
    right try for each solid question."""
    questions = {question.text: question for question in practice.questions}
    failed_runs = [
        {**show_try(row, right=False), "feedback": feedback_on(questions[row["question"]])}
        for row in failing_rows(rows)
    ]
    solid_rows = [row for row in rows if all(t["right"] for t in row["tries"])]
    return {
        "tools": config.tools,
        "current_rules": config.rules,
        "failed_runs": failed_runs,
        "successful_runs": [show_try(row, right=True) for row in solid_rows],
    }


def failing_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if mostly_wrong(row)]


def show_try(row: dict, right: bool) -> dict:
    example = next(t for t in row["tries"] if t["right"] == right)
    return {
        "question": row["question"],
        "calls": example["calls"],
        "answer": example["answer"],
    }


def feedback_on(question: Question) -> str:
    return question.feedback or f"The correct answer is {question.right_answer}."
