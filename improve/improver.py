"""The improver: a second model that reads failed runs and suggests one change.

It sees practice questions only. It can't run tests, approve anything or change files.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from agent.model import Model
from agent.tools import TOOL_DESCRIPTIONS
from agent.version import Version
from errors import NotAllowedError
from evals.question_set import Question, QuestionSet
from evals.run_eval import mostly_wrong

IMPROVER_MODEL = "gpt-6.3-astra"
IMPROVER_EFFORT = "medium"

WRITE_LESSON = """You improve another agent by writing one lesson for it.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Write one lesson of at most 50 words that says when it applies and what to do. It should help with other questions that fail for the same reason, and leave alone questions that already go right. It must hold as a general rule, so do not name companies or repeat figures from the runs.

Also describe, in one sentence, the kind of question the lesson is for. That sentence is used to find the lesson again."""

REWRITE_TOOLS = """You improve another agent by rewriting the descriptions of its tools. You can change nothing else.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Rewrite only the descriptions that need it, each in at most 50 words. A description says what the tool holds and when to use it. It must hold as general information, so do not name companies or repeat figures from the runs."""

DIAGNOSIS_FIELDS = {
    "wrong_decision": {"type": "string", "description": "The decision that went wrong"},
    "likely_cause": {"type": "string", "description": "Why the agent probably made it"},
}
LESSON_FIELDS = {
    "lesson": {"type": "string", "description": "The lesson"},
    "when": {"type": "string", "description": "The kind of question the lesson is for"},
}
TOOL_FIELDS = {
    "descriptions": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": list(TOOL_DESCRIPTIONS)},
                "description": {"type": "string"},
            },
            "required": ["tool", "description"],
            "additionalProperties": False,
        },
    }
}


@dataclass(frozen=True)
class Diagnosis:
    wrong_decision: str
    likely_cause: str

    def __str__(self) -> str:
        return f"{self.wrong_decision} {self.likely_cause}"


@dataclass(frozen=True)
class Lesson:
    diagnosis: Diagnosis
    text: str
    when: str


@dataclass(frozen=True)
class ToolRewrite:
    diagnosis: Diagnosis
    descriptions: dict[str, str]


def write_lesson(
    improver: Model, version: Version, rows: list[dict], practice: QuestionSet
) -> Lesson:
    idea = ask_improver(improver, WRITE_LESSON, LESSON_FIELDS, version, rows, practice)
    refuse_case_details(idea["lesson"] + idea["when"], practice)
    return Lesson(read_diagnosis(idea), idea["lesson"], idea["when"])


def rewrite_tools(
    improver: Model, version: Version, rows: list[dict], practice: QuestionSet
) -> ToolRewrite:
    idea = ask_improver(improver, REWRITE_TOOLS, TOOL_FIELDS, version, rows, practice)
    descriptions = {row["tool"]: row["description"] for row in idea["descriptions"]}
    refuse_case_details(" ".join(descriptions.values()), practice)
    return ToolRewrite(read_diagnosis(idea), descriptions)


def ask_improver(
    improver: Model,
    instructions: str,
    fields: dict,
    version: Version,
    rows: list[dict],
    practice: QuestionSet,
) -> dict:
    schema = {
        "type": "object",
        "properties": {**DIAGNOSIS_FIELDS, **fields},
        "required": [*DIAGNOSIS_FIELDS, *fields],
        "additionalProperties": False,
    }
    reply = improver.call(
        instructions=instructions,
        input=json.dumps(what_the_improver_sees(version, rows, practice), indent=1),
        text={"format": {"type": "json_schema", "name": "idea", "strict": True, "schema": schema}},
    )
    if reply.status != "completed" or not reply.output_text:
        raise NotAllowedError(f"The improver gave no idea (status: {reply.status}).")
    return json.loads(reply.output_text)


def what_the_improver_sees(version: Version, rows: list[dict], practice: QuestionSet) -> dict:
    """One wrong try for each failing question, and one right try for each solid question."""
    questions = {question.text: question for question in practice.questions}
    failed_runs = [
        {**show_try(row, right=False), "feedback": feedback_on(questions[row["question"]])}
        for row in failing_rows(rows)
    ]
    solid_rows = [row for row in rows if all(t["right"] for t in row["tries"])]
    return {
        "tools": version.tools,
        "current_rules": version.rules,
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


def refuse_case_details(text: str, practice: QuestionSet) -> None:
    """A lesson must be general. One that names a company or a figure only knows the answer."""
    companies = {record.company for record in practice.data.records}
    figures = {a for q in practice.questions for a in (q.right_answer, q.wrong_answer) if "." in a}
    leaks = sorted(detail for detail in companies | figures if detail.lower() in text.lower())
    if leaks:
        raise NotAllowedError(f"Refused: the idea repeats case details ({', '.join(leaks)}).")


def read_diagnosis(idea: dict) -> Diagnosis:
    return Diagnosis(idea["wrong_decision"], idea["likely_cause"])
