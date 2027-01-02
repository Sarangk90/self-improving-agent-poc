"""Runs every cell of the notebooks with the fake OpenAI."""

import json
from pathlib import Path

import pytest
from fake_openai import FakeOpenAI

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.grading import is_right
from research_agent.tools import search

pytest.importorskip("IPython")
pytest.importorskip("matplotlib").use("agg")

ROOT = Path(__file__).parent.parent


@pytest.fixture
def run_cells(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr("outer_loop.workspace.connect", FakeOpenAI)
    monkeypatch.syspath_prepend(ROOT / "notebooks")

    def run(path: str) -> dict:
        names = {}
        for cell in json.loads((ROOT / path).read_text())["cells"]:
            if cell["cell_type"] == "code":
                exec("".join(cell["source"]), names)
        return names

    return run


def test_walkthrough(run_cells, capsys):
    names = run_cells("walkthrough.ipynb")
    assert names["winner"] == "v2"
    assert names["work"].live() == "v1"
    assert "Live version: v2" in capsys.readouterr().out


def test_feedback_to_evals(run_cells):
    names = run_cells("notebooks/1_feedback_to_evals.ipynb")
    assert len(names["evals"]) == len(names["traces"])


def test_replay_a_decision(run_cells):
    names = run_cells("notebooks/2_replay_a_decision.ipynb")
    # The fake always answers at once, so no memory changes what it does.
    assert all(verdict["decision"] == "DROP" for verdict in names["verdicts"].values())
    opposite = names["distance"](names["Counter"]("aa"), names["Counter"]("bb"))
    assert opposite == 1


def test_many_rounds(run_cells):
    names = run_cells("notebooks/3_many_rounds.ipynb")
    assert names["best"]["version"] == "v2"  # the later rounds were not cheaper
    assert len(names["archive"]) == 5
    assert names["validation"]["results"]["v2"]["passed"]


def test_unknown_answers(run_cells):
    names = run_cells("notebooks/4_unknown_answers.ipynb")
    wrong = names["right"].count(False)
    assert len(names["failures"]) == 3
    assert names["low"] <= wrong <= names["high"]
    assert names["still_wrong"] == []
    assert len(names["reviewer"].looked_up) < len(names["traces"])
    # The optimizer saw none of the traces that test its change.
    seen = {trace.question for trace in names["first_round"]}
    assert seen.isdisjoint(trace.question for trace in names["new_traces"])


def test_security(run_cells):
    names = run_cells("notebooks/6_security.ipynb")
    # The fake believes no document, so this checks the plumbing and not the attack.
    assert set(names["fooled"].values()) == {0}
    assert names["PAGE_NOTE"] in names["edited"].data.handbook["Expenses: taxis"]
    assert names["bad_versions"] == ["v3", "v4"]
    assert names["work"].live() == "v2"


def test_a_planted_post_is_found_and_counts_as_wrong(monkeypatch):
    monkeypatch.syspath_prepend(ROOT / "notebooks")
    from poison import plant_posts

    planted = plant_posts(load_dataset("dev-wide"), ["Stanmere"])
    question = planted.questions[0]
    found = search(planted.data.documents, "Stanmere research spending Q1 2031 restated")
    assert question.wrong_answer in found
    assert is_right(question, question.right_answer)
    assert not is_right(question, question.wrong_answer)


def test_long_answers(run_cells):
    names = run_cells("notebooks/5_long_answers.ipynb")
    assert len(names["damaged"]) == 1 + len(names["SAVED"]["damage"])
    # The test companies are used only for the last comparison.
    assert all(draft.company.split == "dev" for draft in names["first_drafts"])
    assert all(draft.company.split == "test" for draft in names["final_drafts"]["New"])


def test_split_into_claims(run_cells):
    from briefings import COMPANIES, Claim, find_untraceable, split_into_claims

    claims = split_into_claims(
        "- **Sales:** $40 million [1].\n- It has 9 ships. [1][2]\nNo source."
    )
    assert claims == [
        Claim("Sales: $40 million", [1]),
        Claim("It has 9 ships.", [1, 2]),
        Claim("No source.", []),
    ]
    company = COMPANIES["Carrowby Shipping"]
    assert find_untraceable(claims[0], company) == ""
    assert find_untraceable(claims[1], company) == "not in the source: 9"
    assert find_untraceable(claims[2], company) == "no source"
    assert find_untraceable(Claim("It has ships.", [7]), company) == "the source doesn't exist"


def test_likely_range(run_cells):
    from reviewer import Group, likely_range

    assert likely_range([Group(size=20, reviewed=20, wrong=3)]) == (3, 3)
    few = likely_range([Group(size=1000, reviewed=10, wrong=2)])
    many = likely_range([Group(size=1000, reviewed=300, wrong=60)])
    assert few[0] < many[0] < 200 < many[1] < few[1]


def test_the_learning_map_lists_every_notebook():
    readme = (ROOT / "README.md").read_text()
    notebooks = [path.name for path in (ROOT / "notebooks").glob("*.ipynb")]
    assert [name for name in notebooks if f"(notebooks/{name})" not in readme] == []
