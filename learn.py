"""The whole idea in one short script. Read it from top to bottom, then run it.

    uv run learn.py
    uv run learn.py --lesson "Always use search_documents for company figures."

It saves nothing. For the same loop with versions, evals and releases, see loop.py.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.runner import mostly_wrong, run_eval
from outer_loop.optimizer.agent import OPTIMIZER_EFFORT, OPTIMIZER_MODEL, write_lesson
from outer_loop.optimizer.analysis import feedback_on
from outer_loop.viewer.terminal import heading, show_calls, show_config, show_scores
from outer_loop.workspace import FIRST_VERSION, Workspace
from research_agent.errors import NotAllowedError
from research_agent.memory import MemorySearch
from research_agent.model import Budget, Model, connect

MAX_USD = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--lesson", help="try your own lesson instead of the optimizer's")
    own_lesson = parser.parse_args().lesson

    client, budget = connect(), Budget(MAX_USD)
    memory = MemorySearch(client)
    questions = load_dataset("first-mistake")

    heading("1. The agent")
    agent = Workspace().experiments.config(FIRST_VERSION)
    show_config(agent)

    heading("2. Ask it seven questions, three times each")
    before = run_eval({"before": agent}, questions, client, budget, memory)["before"]
    show_scores(before)

    heading("3. Look at the mistake")
    mistake = before[0]
    if not mostly_wrong(mistake):
        print("The agent got it right this time, so there is nothing to learn.")
        return
    wrong_try = next(t for t in mistake["tries"] if not t["right"])
    print(mistake["question"])
    show_calls(wrong_try["calls"])
    print(f"Answer: {wrong_try['answer']}\nFeedback: {feedback_on(questions.questions[0])}")

    heading("4. Turn it into a lesson")
    if own_lesson:
        lesson = own_lesson
    else:
        optimizer = Model(client, OPTIMIZER_MODEL, OPTIMIZER_EFFORT, budget)
        # The optimizer sees the mistake only. The other six questions stay hidden from it.
        only_the_mistake = replace(questions, questions=questions.questions[:1])
        lesson = write_lesson(optimizer, agent, [mistake], only_the_mistake).text
    print(lesson)

    heading("5. Add the lesson to the prompt, and ask the same questions again")
    improved = agent.with_rule(lesson)
    after = run_eval({"after": improved}, questions, client, budget, memory)["after"]
    show_scores(after)

    heading("6. Decide")
    problems = reasons_to_reject(before, after)
    if problems:
        print("\n".join(problems))
    else:
        print("Keep it. It fixed the mistake, helped elsewhere and broke nothing.")
    print(f"\nSpent ${budget.spent_usd:.2f}.")


def reasons_to_reject(before: list[dict], after: list[dict]) -> list[str]:
    """A lesson must fix the mistake, help on similar questions and make nothing worse."""
    problems = []
    if count_right(after, "the failure") <= count_right(before, "the failure"):
        problems.append("Reject it. It did not fix the mistake.")
    if count_right(after, "similar") <= count_right(before, "similar"):
        problems.append("Reject it. It did not help on similar questions.")
    for old, new in zip(before, after):
        if count_right([new]) < count_right([old]):
            problems.append(f"Reject it. It made this worse: {new['question']}")
    return problems


def count_right(rows: list[dict], slice: str | None = None) -> int:
    return sum(t["right"] for r in rows if slice in (None, r["slice"]) for t in r["tries"])


if __name__ == "__main__":
    try:
        main()
    except NotAllowedError as error:
        sys.exit(f"Stopped: {error}")
