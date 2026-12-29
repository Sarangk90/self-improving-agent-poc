"""Asks several versions the same questions, scores the answers and adds them up."""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, median

from agent.agent import Agent, Trace
from agent.memory import MemorySearch
from agent.model import Budget
from agent.version import Version
from evals.grading import is_right
from evals.question_set import Question, QuestionSet

TRIES_PER_QUESTION = 3  # the model doesn't always answer the same way
PARALLEL_QUESTIONS = 12


def run_eval(
    versions: dict[str, Version],
    question_set: QuestionSet,
    client,
    budget: Budget,
    memory: MemorySearch,
) -> dict[str, list[dict]]:
    """Return, for each version, one row per question with every try."""
    load_embeddings(versions, question_set, memory)
    agents = {
        name: Agent(version, question_set.data, client, budget, memory)
        for name, version in versions.items()
    }
    rows = {
        name: [{"group": q.group, "question": q.text, "tries": []} for q in question_set.questions]
        for name in versions
    }
    jobs = [
        (name, index)
        for name in versions
        for index in range(len(question_set.questions))
        for _ in range(TRIES_PER_QUESTION)
    ]
    # Mixed up, so that a slow minute at OpenAI hits every version equally.
    random.Random(0).shuffle(jobs)

    def ask(job: tuple[str, int]) -> Trace:
        name, index = job
        return agents[name].ask(question_set.questions[index].text)

    with ThreadPoolExecutor(PARALLEL_QUESTIONS) as pool:
        traces = list(pool.map(ask, jobs))
    for (name, index), trace in zip(jobs, traces):
        result = score(question_set.questions[index], trace)
        rows[name][index]["tries"].append(result)
    return rows


def load_embeddings(versions, question_set: QuestionSet, memory: MemorySearch) -> None:
    """Fetch them up front, so that parallel questions don't each ask for the same ones."""
    for version in versions.values():
        if version.memories:
            texts = [m.when for m in version.memories] + [q.text for q in question_set.questions]
            memory.load(version.embedding_model, texts)


def score(question: Question, trace: Trace) -> dict:
    """One try, as it is saved."""
    return {
        "right": is_right(question, trace.answer),
        "answer": trace.answer,
        "status": trace.status,
        "route": trace.route,
        "memories": trace.memories,
        "usd": trace.usd,
        "seconds": trace.seconds,
        "calls": trace.calls,
    }


def summarize(rows: list[dict]) -> dict:
    """Add up one version's rows."""
    tries = [t for row in rows for t in row["tries"]]
    group_names = dict.fromkeys(row["group"] for row in rows)
    return {
        "right": round(mean(share_right(row) for row in rows), 4),
        "groups": {name: summarize_group(rows, name) for name in group_names},
        "usd_per_question": round(mean(t["usd"] for t in tries), 6),
        "median_seconds": max(round(median(t["seconds"] for t in tries), 2), 0.01),
        "calls_per_question": round(mean(len(t["calls"]) for t in tries), 2),
    }


def summarize_group(rows: list[dict], group: str) -> dict:
    tries = [t for row in rows if row["group"] == group for t in row["tries"]]
    return {
        "right": sum(t["right"] for t in tries),
        "tries": len(tries),
        "memory_used": sum(t["memories"] > 0 for t in tries),
    }


def share_right(row: dict) -> float:
    return mean(t["right"] for t in row["tries"])


def mostly_wrong(row: dict) -> bool:
    return share_right(row) < 0.5


def mostly_right(row: dict) -> bool:
    return share_right(row) > 0.5
