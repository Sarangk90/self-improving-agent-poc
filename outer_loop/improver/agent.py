"""The improver: a second agent that reads an analysis of failed runs and suggests one change.

It is not part of the application. It sees practice questions only, and it can't run tests,
approve anything or change files.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from outer_loop.evals.dataset import Dataset
from outer_loop.improver.analysis import analyze_traces
from outer_loop.improver.prompt import REWRITE_TOOLS, WRITE_LESSON
from research_agent.config import AgentConfig
from research_agent.errors import NotAllowedError
from research_agent.model import Model
from research_agent.tools import TOOL_PARAMETERS

IMPROVER_MODEL = "gpt-6.3-astra"
IMPROVER_EFFORT = "medium"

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
                "tool": {"type": "string", "enum": list(TOOL_PARAMETERS)},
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
    improver: Model, config: AgentConfig, rows: list[dict], practice: Dataset
) -> Lesson:
    idea = ask_improver(improver, WRITE_LESSON, LESSON_FIELDS, config, rows, practice)
    refuse_case_details(idea["lesson"] + idea["when"], practice)
    return Lesson(read_diagnosis(idea), idea["lesson"], idea["when"])


def rewrite_tools(
    improver: Model, config: AgentConfig, rows: list[dict], practice: Dataset
) -> ToolRewrite:
    idea = ask_improver(improver, REWRITE_TOOLS, TOOL_FIELDS, config, rows, practice)
    descriptions = {row["tool"]: row["description"] for row in idea["descriptions"]}
    refuse_case_details(" ".join(descriptions.values()), practice)
    return ToolRewrite(read_diagnosis(idea), descriptions)


def ask_improver(
    improver: Model,
    instructions: str,
    fields: dict,
    config: AgentConfig,
    rows: list[dict],
    practice: Dataset,
) -> dict:
    schema = {
        "type": "object",
        "properties": {**DIAGNOSIS_FIELDS, **fields},
        "required": [*DIAGNOSIS_FIELDS, *fields],
        "additionalProperties": False,
    }
    reply = improver.call(
        instructions=instructions,
        input=json.dumps(analyze_traces(config, rows, practice), indent=1),
        text={"format": {"type": "json_schema", "name": "idea", "strict": True, "schema": schema}},
    )
    if reply.status != "completed" or not reply.output_text:
        raise NotAllowedError(f"The improver gave no idea (status: {reply.status}).")
    return json.loads(reply.output_text)


def refuse_case_details(text: str, practice: Dataset) -> None:
    """A lesson must be general. One that names a company or a figure only knows the answer."""
    companies = {record.company for record in practice.data.records}
    figures = {a for q in practice.questions for a in (q.right_answer, q.wrong_answer) if "." in a}
    leaks = sorted(detail for detail in companies | figures if detail.lower() in text.lower())
    if leaks:
        raise NotAllowedError(f"Refused: the idea repeats case details ({', '.join(leaks)}).")


def read_diagnosis(idea: dict) -> Diagnosis:
    return Diagnosis(idea["wrong_decision"], idea["likely_cause"])
