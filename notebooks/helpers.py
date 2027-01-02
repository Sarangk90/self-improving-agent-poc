"""What every notebook in this folder needs. Import it first."""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# A notebook starts in its own folder. The code it uses is one folder up.
ROOT = Path(__file__).parent.parent
os.chdir(ROOT)
for folder in (ROOT, ROOT / "notebooks"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

TEXT = {"type": "string"}
TEXTS = {"type": "array", "items": TEXT}
NUMBER = {"type": "number"}

DECISION_MODEL = "gpt-6-luna"
DECISION_PRICE = 0.10  # dollars per million input tokens, January 2027. Output is free.


def record(**fields) -> dict:
    """The JSON schema of an object with exactly these fields."""
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def ask_json(model, instructions: str, data: dict, **fields) -> dict:
    """Give a model some data, and get back an answer with exactly these fields."""
    reply = model.call(
        instructions=instructions,
        input=json.dumps(data, indent=1),
        text={
            "format": {
                "type": "json_schema",
                "name": "answer",
                "strict": True,
                "schema": record(**fields),
            }
        },
    )
    return json.loads(reply.output_text)


def saved_dev_rows(work) -> list[dict]:
    """What version 1 did on the dev set, from a saved run. One row for each question."""
    saved_run = next(
        run
        for run in work.traces.all()
        if run["dataset"] == "dev-wide" and run["baseline"]["version"] == "v1"
    )
    return saved_run["runs"]["v1"]


def saved_dev_traces(work) -> dict[str, dict]:
    """The same, by question. First try only."""
    return {
        row["question"]: {"question": row["question"], **row["tries"][0]}
        for row in saved_dev_rows(work)
    }


def right_and_cost(run: dict) -> dict[str, tuple[float, float]]:
    """For each version in a saved test: its cost compared with the baseline, and % right."""
    summaries = {
        run["baseline"]["version"]: run["baseline"]["summary"],
        **{name: result["summary"] for name, result in run["results"].items()},
        **{name: result["summary"] for name, result in run["references"].items()},
    }
    baseline_cost = run["baseline"]["summary"]["usd_per_question"]
    return {
        name: (summary["usd_per_question"] / baseline_cost, 100 * summary["right"])
        for name, summary in summaries.items()
    }


def ask_yes_or_no(work, question: str, texts: list[str]) -> list[float]:
    """Ask a decision model the same question about each text. Returns the probability of yes."""
    return ask_each(work, [(question, text) for text in texts])


def ask_each(work, cases: list[tuple[str, str]]) -> list[float]:
    """The same, with a question of its own for each text."""

    def ask(case: tuple[str, str]) -> float:
        question, text = case
        work.budget.stop_if_spent()
        reply = work.client.decisions.create(
            model=DECISION_MODEL,
            input=text,
            questions=[{"type": "predicate", "name": "answer", "instructions": question}],
        )
        work.budget.add(reply.usage.input_tokens * DECISION_PRICE / 1e6)
        answer = reply.answers[0]
        if answer.type != "predicate":
            raise RuntimeError(f"The decision model gave no probability, but a {answer.type}.")
        return answer.probability

    with ThreadPoolExecutor(12) as pool:
        return list(pool.map(ask, cases))
