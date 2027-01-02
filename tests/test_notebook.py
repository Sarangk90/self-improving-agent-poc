"""Runs every cell of walkthrough.ipynb with the fake OpenAI."""

import json
from pathlib import Path

import pytest
from fake_openai import FakeOpenAI

pytest.importorskip("IPython")
pytest.importorskip("matplotlib").use("agg")

NOTEBOOK = Path(__file__).parent.parent / "walkthrough.ipynb"


def test_every_cell_runs(monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr("outer_loop.workspace.connect", FakeOpenAI)
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    names = {}
    for cell in cells:
        if cell["cell_type"] == "code":
            exec("".join(cell["source"]), names)
    assert names["winner"] == "v2"
    assert names["work"].live() == "v1"
    assert "Live version: v2" in capsys.readouterr().out
