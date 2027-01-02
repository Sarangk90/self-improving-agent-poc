"""A stand-in for the person who checks answers, and what a few checks can tell you."""

from __future__ import annotations

import random
from dataclasses import dataclass
from statistics import quantiles

from outer_loop.evals.dataset import Dataset, Question
from outer_loop.evals.grading import is_right
from research_agent.agent import Trace
from research_agent.tools import search

DRAWS = 20_000


@dataclass(frozen=True)
class Review:
    right: bool
    note: str  # what was wrong, empty if nothing was


class Reviewer:
    """Knows the right answers and counts how many questions it had to look up.

    The notebook only gets to them through review(), until it calls reveal() at the end.
    """

    def __init__(self, traffic: Dataset):
        self._questions = {question.text: question for question in traffic.questions}
        self.looked_up: dict[str, Question] = {}

    def review(self, trace: Trace) -> Review:
        question = self._questions[trace.question]
        self.looked_up[trace.question] = question
        right = is_right(question, trace.answer)
        return Review(right, "" if right else explain(question))

    def reveal(self) -> dict[str, Question]:
        return self._questions


def explain(question: Question) -> str:
    return question.feedback or f"The right answer is {question.right_answer}."


def review_by_hand(trace: Trace, traffic: Dataset, reviewer: Reviewer) -> None:
    """Lets you be the reviewer for one trace, then shows what the stand-in says."""
    print(f"Question: {trace.question}\n")
    for call in trace.calls:
        print(f"{call['tool']} returned:\n{call['output']}\n")
    print(f"The agent's answer: {trace.answer}\n")
    print(f"In the press releases:\n{search(traffic.data.documents, trace.question)}\n")
    yours = input("Is the answer right? (y/n) ").strip().lower() == "y"
    review = reviewer.review(trace)
    print("You agree with the reviewer." if yours == review.right else "The reviewer disagrees.")
    print(review.note or "The answer is right.")


@dataclass(frozen=True)
class Group:
    """Some traces, of which a few were picked at random and reviewed."""

    size: int
    reviewed: int
    wrong: int

    def likely_wrong(self) -> list[float]:
        """Many guesses at how many are wrong in the whole group, given what was reviewed."""
        right = self.reviewed - self.wrong
        not_reviewed = self.size - self.reviewed
        return [
            self.wrong + not_reviewed * random.betavariate(self.wrong + 0.5, right + 0.5)
            for _ in range(DRAWS)
        ]


def likely_range(groups: list[Group]) -> tuple[float, float]:
    """How many traces are wrong in all groups together. The truth is in it 95% of the time."""
    totals = [sum(guesses) for guesses in zip(*(group.likely_wrong() for group in groups))]
    cuts = quantiles(totals, n=40)
    return cuts[0], cuts[-1]
