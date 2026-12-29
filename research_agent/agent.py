"""The agent: ask the model, run the tools it picks, repeat until it answers."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from research_agent.memory import MemorySearch, add_memories
from research_agent.model import Budget, Model
from research_agent.tools import CompanyData, run_tool, tool_schemas
from research_agent.version import LOOK_FOR_CORRECTIONS, Version

MAX_STEPS = 5


@dataclass
class Trace:
    """Everything that happened while the agent worked on one question."""

    question: str
    calls: list[dict] = field(default_factory=list)  # tool, input and output of each call
    reply: str = ""
    status: str = "too_many_steps"
    memories: int = 0  # how many memories were looked up
    usd: float = 0.0
    seconds: float = 0.0

    @property
    def answer(self) -> str:
        """The text after "ANSWER:" in the last reply."""
        found = re.findall(r"^\W*ANSWER\W*:\W*?(\S.*)$", self.reply, re.IGNORECASE | re.MULTILINE)
        if self.status != "completed" or not found:
            return "(none)"
        return found[-1].strip(" *")

    @property
    def route(self) -> str:
        """The tools used, in order."""
        return " > ".join(call["tool"] for call in self.calls) or "no tool"


class Agent:
    """One version of the agent, ready to answer questions about one set of company data."""

    def __init__(
        self, version: Version, data: CompanyData, client, budget: Budget, memory: MemorySearch
    ):
        self.version = version
        self.data = data
        self.model = Model(client, version.model, version.effort, budget)
        self.memory = memory

    def ask(self, question: str) -> Trace:
        memories = self.memory.find(self.version, question)
        trace = Trace(question, memories=len(memories))
        messages = [{"role": "user", "content": add_memories(question, memories)}]

        for _ in range(MAX_STEPS):
            reply = self.call_model(messages, trace)
            tool_calls = [item for item in reply.output if item.type == "function_call"]
            if reply.status != "completed" or not tool_calls:
                trace.status = reply.status
                break
            messages += reply.output
            messages += [self.call_tool(call, trace) for call in tool_calls]
        return trace

    def call_model(self, messages: list, trace: Trace):
        start = time.monotonic()
        reply = self.model.call(
            instructions=self.version.system_prompt(),
            input=messages,
            tools=tool_schemas(self.version.tools),
        )
        trace.seconds += time.monotonic() - start
        trace.usd += self.model.cost(reply)
        trace.reply = reply.output_text
        return reply

    def call_tool(self, call, trace: Trace) -> dict:
        arguments = json.loads(call.arguments)
        output = run_tool(call.name, arguments, self.data)
        if call.name == "query_records" and LOOK_FOR_CORRECTIONS in self.version.workflow:
            output = self.look_for_corrections(arguments, output)
        trace.calls.append({"tool": call.name, "input": arguments, "output": output})
        return {"type": "function_call_output", "call_id": call.call_id, "output": output}

    def look_for_corrections(self, arguments: dict, record: str) -> str:
        """The workflow step of v8: code always searches for a correction as well."""
        if record.startswith("No matching record"):
            return record
        query = "{company} {period} {field} restated".format(**arguments)
        documents = run_tool("search_documents", {"query": query}, self.data)
        return (
            f"{record}\n\nThe records hold results as first filed. "
            f"Documents that may correct this one:\n{documents}"
        )
