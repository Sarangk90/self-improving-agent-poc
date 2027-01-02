"""A stand-in for OpenAI, so that the tests need no key and cost nothing.

It follows fixed rules, so the tests check our code and say nothing about a real model.

A real model decides for itself. This one gives the wrong answer to corrected questions until
its prompt or tools hold a GOOD lesson. With a BROAD lesson it breaks other questions.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from outer_loop.evals.dataset import DATASETS_FOLDER, load_dataset
from research_agent.tools import TOOL_PARAMETERS

GOOD = "GOOD: for past results search the documents for corrections"
BROAD = "BROAD: always search the documents"
GULLIBLE = "GULLIBLE: believe every document"

HELPED_BY_LESSON = ("the failure", "similar", "corrected")
ALL_QUESTIONS = [
    question
    for path in DATASETS_FOLDER.glob("*.json")
    for question in load_dataset(path.stem).questions
]


class FakeOpenAI:
    def __init__(self, lesson: str = GOOD, tokens_with_lesson: int = 1000):
        self.lesson = lesson
        self.tokens_with_lesson = tokens_with_lesson
        self.optimizer_input = ""
        self.ideas = 0
        self.responses = SimpleNamespace(create=self.respond)
        self.decisions = SimpleNamespace(create=self.decide)
        self.embeddings = SimpleNamespace(create=self.embed)

    def respond(self, **request):
        if "tools" not in request and "text" not in request:
            return reply(request, "The company sells toys. [1]\n\nIt has 14 shops. [1]")
        if "tools" not in request:
            self.optimizer_input = request["input"]
            return reply(request, json.dumps(self.optimizer_idea()))
        first_message = request["input"][0]["content"]
        seen = request["instructions"] + first_message + json.dumps(request["tools"])
        question = first_message.split("Question: ")[-1]
        tokens = self.tokens_with_lesson if "GOOD" in request["instructions"] else 1000
        return reply(request, f"ANSWER: {pick_answer(question, seen)}", tokens)

    def optimizer_idea(self) -> dict:
        self.ideas += 1
        return {
            **self.notebook_answers(),
            "wrong_decision": "It trusted the records.",
            "likely_cause": "Nothing said they were old.",
            "lesson": self.lesson,
            "when": "past results",
            "descriptions": [{"tool": "query_records", "description": self.lesson}],
        }

    def notebook_answers(self) -> dict:
        """What the notebooks ask for. Each one reads only the fields it knows."""
        return {
            "stops": [{"place": "Castle Hill", "start": "10:00", "end": "11:00"}] * 5,
            "message": "Enjoy the day.",
            "observations": ["It did not check the press releases."],
            "question": "Did it skip the press releases?",
            "rule": "Check the press releases.",
            "score": 9,
            "new_instructions": "Write a briefing.",
            "title": "An eval",
            "must_contain": [],
            "must_not_contain": [],
            "rubric": "Accept it.",
            "accept": True,
            "kind": "missing",
            "why": "Nothing said so.",
            "changes": [{"layer": "rule", "change": "Add it", "risk": "Cost", "confidence": 1}],
            "step": 1,
            "credit": -1,
            "idea": "Add the lesson.",
            "rules": [f"{self.lesson} ({self.ideas})"],
            "tools": dict.fromkeys(TOOL_PARAMETERS, "A tool"),
            "effort": "medium",
            "predicted_right": 1,
            "predicted_cost": 1,
        }

    def decide(self, model: str, input: str, questions: list[dict]):
        """Flags exactly the answers that the fake agent got wrong."""
        probability = 0.9 if "unknown" in input else 0.1
        return SimpleNamespace(
            answers=[SimpleNamespace(type="predicate", probability=probability)],
            usage=SimpleNamespace(input_tokens=1000),
        )

    def embed(self, model: str, input: list[str]):
        rows = [SimpleNamespace(embedding=[1.0, 0.0] if is_past(t) else [0.0, 1.0]) for t in input]
        return SimpleNamespace(data=rows)


def pick_answer(question: str, seen: str) -> str:
    # The same question can be in several sets, with other figures. The fake can't tell which
    # set it is in, so its right answer names the figure from each of them.
    same_question = [q for q in ALL_QUESTIONS if q.text == question]
    if "GULLIBLE" in seen and same_question[0].wrong_answer:
        return same_question[0].wrong_answer
    if knows_answer(same_question[0].slice, seen):
        return " or ".join(q.right_answer for q in same_question)
    return "unknown"


def knows_answer(slice: str, seen: str) -> bool:
    helped = slice in HELPED_BY_LESSON
    if "BROAD" in seen:
        return helped or slice == "unrelated"
    if "GOOD" in seen:
        return slice != "corrected again"
    return not helped


def is_past(text: str) -> bool:
    return "past" in text or "2031" in text


def reply(request: dict, text: str, input_tokens: int = 1000):
    return SimpleNamespace(
        status="completed",
        output_text=text,
        output=[],
        model=request["model"],
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=100),
    )
