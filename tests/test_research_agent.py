import json
from types import SimpleNamespace

import pytest

from outer_loop.evals.dataset import load_dataset
from research_agent.agent import MAX_STEPS, Agent, Trace
from research_agent.errors import NotAllowedError
from research_agent.memory import MemorySearch
from research_agent.model import Budget
from research_agent.tools import run_tool, tool_schemas
from research_agent.version import LOOK_FOR_CORRECTIONS, Memory, Version

DATA = load_dataset("first-mistake").data
LOOK_UP = {"company": "Alderpoint", "field": "revenue", "period": "Q2 2031"}


class ToolCallingOpenAI:
    """Calls query_records a number of times, then answers with the last tool output."""

    def __init__(self, tool_calls: int, model: str = "gpt-6.1-terra"):
        self.remaining = tool_calls
        self.model = model
        self.requests = []
        self.responses = self

    def create(self, **request):
        self.requests.append(request)
        text, output = "ANSWER: done", []
        if self.remaining:
            self.remaining -= 1
            arguments = json.dumps(LOOK_UP)
            call = {"call_id": "1", "name": "query_records", "arguments": arguments}
            text, output = "", [SimpleNamespace(type="function_call", **call)]
        usage = SimpleNamespace(input_tokens=1000, output_tokens=100)
        return SimpleNamespace(
            status="completed", output_text=text, output=output, model=self.model, usage=usage
        )


def ask(client, version: Version | None = None, limit_usd: float = 1.0) -> Trace:
    version = version or Version()
    agent = Agent(version, DATA, client, Budget(limit_usd), MemorySearch(client))
    return agent.ask("What was the revenue?")


def test_agent_runs_tools_until_it_answers():
    client = ToolCallingOpenAI(tool_calls=2)
    trace = ask(client)
    assert trace.answer == "done"
    assert trace.route == "query_records > query_records"
    assert trace.calls[0]["output"] == "Alderpoint | revenue | Q2 2031 | $39.8 million"
    assert client.requests[-1]["input"][-1]["output"] == trace.calls[-1]["output"]


def test_agent_stops_after_the_last_step():
    trace = ask(ToolCallingOpenAI(tool_calls=99))
    assert len(trace.calls) == MAX_STEPS
    assert trace.status == "too_many_steps"
    assert trace.answer == "(none)"


def test_agent_stops_at_the_spending_limit():
    with pytest.raises(NotAllowedError, match="the limit is"):
        ask(ToolCallingOpenAI(tool_calls=2), limit_usd=0.001)


def test_agent_refuses_an_answer_from_another_model():
    with pytest.raises(RuntimeError, match="another-model"):
        ask(ToolCallingOpenAI(tool_calls=0, model="another-model"))


def test_workflow_step_adds_the_correction_to_the_record():
    version = Version().with_workflow_step(LOOK_FOR_CORRECTIONS)
    output = ask(ToolCallingOpenAI(tool_calls=1), version).calls[0]["output"]
    assert "$39.8 million" in output
    assert "$41.2 million" in output


@pytest.mark.parametrize(
    ("tool", "arguments", "expected"),
    [
        ("search_handbook", {"query": "hotel limit"}, "$180"),
        ("search_directory", {"query": "payroll"}, "Ines Okafor"),
        ("search_documents", {"query": "Alderpoint revenue"}, "$41.2 million"),
        ("search_documents", {"query": "zebra"}, "No results."),
        ("query_records", {**LOOK_UP, "field": "colour"}, "Available for this company: revenue"),
        ("query_records", {**LOOK_UP, "company": "Nobody"}, "nothing"),
    ],
)
def test_tools(tool, arguments, expected):
    assert expected in run_tool(tool, arguments, DATA)


def test_a_version_decides_what_the_model_sees():
    version = Version().with_rule("Check twice.").with_tool_descriptions({"query_records": "Old."})
    assert "- Check twice." in version.system_prompt()
    descriptions = {tool["name"]: tool["description"] for tool in tool_schemas(version.tools)}
    assert descriptions["query_records"] == "Old."
    assert descriptions["search_handbook"] == Version().tools["search_handbook"]


def test_every_part_of_a_version_changes_its_hash():
    first = Version()
    versions = [
        first,
        Version(model="other"),
        Version(instructions="other"),
        first.with_effort("low"),
        first.with_tool_descriptions({"query_records": "other"}),
        first.with_workflow_step("other"),
        first.with_rule("other"),
        first.with_memory(Memory("when", "lesson", 0.3)),
        first.with_memory(Memory("when", "lesson", 0.4)),
    ]
    assert len({version.hash for version in versions}) == len(versions)
