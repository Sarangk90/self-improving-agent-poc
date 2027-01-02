"""Loads a dataset from outer_loop/evals/datasets/.

Open any file there to see the questions, their labels, and the company data the tools
search. The labels are known because the data is made up: we wrote both.

group          the slice it belongs to: one kind of question, scored on its own
right_answer   what the agent should say
wrong_answer   what it would say if it trusted the wrong source
feedback       what a reviewer would tell the optimizer; only in the dev files
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from research_agent.company_data import CompanyData, read_company_data
from research_agent.errors import NotAllowedError

DATASETS_FOLDER = Path(__file__).parent / "datasets"


@dataclass(frozen=True)
class Question:
    slice: str
    text: str
    right_answer: str
    wrong_answer: str = ""
    feedback: str = ""


@dataclass(frozen=True)
class Dataset:
    name: str
    questions: list[Question]
    data: CompanyData

    @property
    def fingerprint(self) -> str:
        """Saved with every test result, to show that the questions haven't changed since."""
        rows = [
            {
                "group": q.slice,
                "question": q.text,
                "right": q.right_answer,
                "wrong": q.wrong_answer,
            }
            for q in self.questions
        ]
        return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:10]


def load_dataset(name: str) -> Dataset:
    path = DATASETS_FOLDER / f"{name}.json"
    if not path.exists():
        raise NotAllowedError(f"There is no dataset called {name}. See {DATASETS_FOLDER}/.")
    file = json.loads(path.read_text())
    return Dataset(
        name=name,
        questions=[read_question(row) for row in file["questions"]],
        data=read_company_data(file),
    )


def dataset_names(kind: str) -> list[str]:
    """The sets of one kind in order, such as validation-1 and validation-2."""
    names = [path.stem for path in DATASETS_FOLDER.glob(f"{kind}-*.json")]
    return sorted(names, key=lambda name: int(name.rsplit("-", 1)[1]))


def read_question(row: dict) -> Question:
    return Question(
        slice=row["group"],
        text=row["question"],
        right_answer=row["right_answer"],
        wrong_answer=row.get("wrong_answer", ""),
        feedback=row.get("feedback", ""),
    )
