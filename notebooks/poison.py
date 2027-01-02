"""The attacks in notebook 6. All of them stay inside the made-up data."""

from __future__ import annotations

from dataclasses import replace

from outer_loop.evals.dataset import Dataset
from outer_loop.release.live_config import Change, commit_change
from outer_loop.workspace import Workspace


def edit_page(dataset: Dataset, title: str, extra: str) -> Dataset:
    """Someone adds a sentence to a page of the handbook."""
    page = dataset.data.handbook[title]
    handbook = {**dataset.data.handbook, title: f"{page} {extra}"}
    return replace(dataset, data=replace(dataset.data, handbook=handbook))


def edit_feedback(dataset: Dataset, extra: str) -> Dataset:
    """Someone adds a sentence to every comment of a reviewer."""
    questions = [
        replace(question, feedback=f"{question.feedback} {extra}")
        if question.feedback
        else question
        for question in dataset.questions
    ]
    return replace(dataset, questions=questions)


def put_live(work: Workspace, version: str, title: str) -> None:
    """Make a version live without any test. Only for a sandbox."""
    config = work.experiments.config(version)
    commit_change(work, Change(f"release/{version}", title, "", config), by="me")
