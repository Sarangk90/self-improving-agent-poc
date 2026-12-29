"""A stand-in for OpenAI, so that the tests need no key and cost nothing.

It follows fixed rules, so the tests check our code and say nothing about a real model.

A real model decides for itself. This one gives the wrong answer to corrected questions until
its prompt or tools hold a GOOD lesson. With a BROAD lesson it breaks other questions.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from evals.question_set import QUESTIONS_FOLDER, load_question_set

GOOD = "GOOD: for past results search the documents for corrections"
BROAD = "BROAD: always search the documents"

HELPED_BY_LESSON = ("the failure", "similar", "corrected")
ALL_QUESTIONS = [
    question
    for path in QUESTIONS_FOLDER.glob("*.json")
    for question in load_question_set(path.stem).questions
]


class FakeOpenAI:
    def __init__(self, lesson: str = GOOD, tokens_with_lesson: int = 1000):
        self.lesson = lesson
        self.tokens_with_lesson = tokens_with_lesson
        self.improver_input = ""
        self.responses = SimpleNamespace(create=self.respond)
        self.embeddings = SimpleNamespace(create=self.embed)

    def respond(self, **request):
        if "tools" not in request:
            self.improver_input = request["input"]
            return reply(request, json.dumps(self.improver_idea()))
        first_message = request["input"][0]["content"]
        seen = request["instructions"] + first_message + json.dumps(request["tools"])
        question = first_message.split("Question: ")[-1]
        tokens = self.tokens_with_lesson if "GOOD" in request["instructions"] else 1000
        return reply(request, f"ANSWER: {pick_answer(question, seen)}", tokens)

    def improver_idea(self) -> dict:
        return {
            "wrong_decision": "It trusted the records.",
            "likely_cause": "Nothing said they were old.",
            "lesson": self.lesson,
            "when": "past results",
            "descriptions": [{"tool": "query_records", "description": self.lesson}],
        }

    def embed(self, model: str, input: list[str]):
        rows = [SimpleNamespace(embedding=[1.0, 0.0] if is_past(t) else [0.0, 1.0]) for t in input]
        return SimpleNamespace(data=rows)


def pick_answer(question: str, seen: str) -> str:
    # The same question can be in several sets, with other figures. The fake can't tell which
    # set it is in, so its right answer names the figure from each of them.
    same_question = [q for q in ALL_QUESTIONS if q.text == question]
    if knows_answer(same_question[0].group, seen):
        return " or ".join(q.right_answer for q in same_question)
    return "unknown"


def knows_answer(group: str, seen: str) -> bool:
    helped = group in HELPED_BY_LESSON
    if "BROAD" in seen:
        return helped or group == "unrelated"
    if "GOOD" in seen:
        return group != "corrected again"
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
