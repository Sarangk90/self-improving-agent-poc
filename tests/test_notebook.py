"""Runs every cell of the notebooks with the fake OpenAI."""

import json
from pathlib import Path

import pytest
from fake_openai import FakeOpenAI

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
    assert all(verdict["decision"] == "**DROP**" for verdict in names["verdicts"].values())
    opposite = names["distance"](names["Counter"]("aa"), names["Counter"]("bb"))
    assert opposite == 1


def test_many_rounds(run_cells):
    names = run_cells("notebooks/3_many_rounds.ipynb")
    assert names["best"]["version"] == "v2"  # the later rounds were not cheaper
    assert len(names["archive"]) == 5
    assert names["validation"]["results"]["v2"]["passed"]
