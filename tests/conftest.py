import pytest
from fake_openai import FakeOpenAI

from outer_loop.release.gate import BETTER
from outer_loop.workspace import Workspace


@pytest.fixture
def make_workspace(tmp_path, monkeypatch):
    """An empty workspace with version 1 live and a fake OpenAI."""
    monkeypatch.setitem(BETTER, "max_time", float("inf"))  # the timing of a fake is noise

    def make(**fake_options) -> Workspace:
        return Workspace.playground(tmp_path, max_usd=100, client=FakeOpenAI(**fake_options))

    return make
