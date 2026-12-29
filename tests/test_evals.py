from pathlib import Path

import pytest

from outer_loop.evals.dataset import (
    DATASETS_FOLDER,
    Question,
    dataset_names,
    load_dataset,
)
from outer_loop.evals.grading import is_right
from outer_loop.evals.trace_store import TraceStore

ALL_SETS = sorted(path.stem for path in DATASETS_FOLDER.glob("*.json"))
RECORDED = TraceStore(Path(__file__).parent.parent / "outer_loop" / "evals" / "traces")


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("41.2", True),
        ("$41.2 million", True),
        ("41,200,000", True),
        ("39.8", False),
        ("39.8 or 41.2", False),
        ("(none)", False),
    ],
)
def test_grading_numbers(answer, expected):
    assert is_right(Question("g", "q", "41.2", "39.8"), answer) is expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [("Yes.", True), ("no", False), ("yes and no", False), ("yesterday", False)],
)
def test_grading_words(answer, expected):
    assert is_right(Question("g", "q", "yes", "no"), answer) is expected


@pytest.mark.parametrize("name", ALL_SETS)
def test_datasets_are_labelled_correctly(name):
    for question in load_dataset(name).questions:
        assert is_right(question, question.right_answer)
        assert not question.wrong_answer or not is_right(question, question.wrong_answer)


def test_practice_and_test_sets_share_no_company():
    def companies(name: str) -> set[str]:
        return {record.company for record in load_dataset(name).data.records}

    practice = companies("practice") | companies("practice-wide")
    for name in dataset_names("check") + dataset_names("final"):
        assert not practice & companies(name)


def test_recorded_questions_have_not_changed():
    for result in RECORDED.all():
        assert load_dataset(result["dataset"]).fingerprint == result["questions"]
