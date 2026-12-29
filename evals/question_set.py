"""Loads a question set from questions/.

Open any file there to see the questions, their labels, and the company data the tools
search. The labels are known because the data is made up: we wrote both.

group          what kind of question it is; each file explains its groups
right_answer   what the agent should say
wrong_answer   what it would say if it trusted the wrong source
feedback       what a reviewer would tell the improver; only in the practice files
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from agent.tools import CompanyData, Record
from errors import NotAllowedError

QUESTIONS_FOLDER = Path(__file__).parent.parent / "questions"


@dataclass(frozen=True)
class Question:
    group: str
    text: str
    right_answer: str
    wrong_answer: str = ""
    feedback: str = ""


@dataclass(frozen=True)
class QuestionSet:
    name: str
    questions: list[Question]
    data: CompanyData

    @property
    def fingerprint(self) -> str:
        """Saved with every test result, to show that the questions haven't changed since."""
        rows = [
            {
                "group": q.group,
                "question": q.text,
                "right": q.right_answer,
                "wrong": q.wrong_answer,
            }
            for q in self.questions
        ]
        return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:10]


def load_question_set(name: str) -> QuestionSet:
    path = QUESTIONS_FOLDER / f"{name}.json"
    if not path.exists():
        raise NotAllowedError(f"There is no question set called {name}. See {QUESTIONS_FOLDER}/.")
    file = json.loads(path.read_text())
    return QuestionSet(
        name=name,
        questions=[read_question(row) for row in file["questions"]],
        data=CompanyData(
            records=[Record(**row) for row in file["records"]],
            documents=read_texts(file["documents"]),
            handbook=read_texts(file["handbook"]),
            directory=read_texts(file["directory"]),
        ),
    )


def question_set_names(kind: str) -> list[str]:
    """The sets of one kind in order, such as check-1, check-2 and check-3."""
    names = [path.stem for path in QUESTIONS_FOLDER.glob(f"{kind}-*.json")]
    return sorted(names, key=lambda name: int(name.rsplit("-", 1)[1]))


def read_question(row: dict) -> Question:
    return Question(
        group=row["group"],
        text=row["question"],
        right_answer=row["right_answer"],
        wrong_answer=row.get("wrong_answer", ""),
        feedback=row.get("feedback", ""),
    )


def read_texts(rows: list[dict]) -> dict[str, str]:
    return {row["title"]: row["text"] for row in rows}
