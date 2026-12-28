"""A small research agent: four tools, a tool loop and a trace of every call.

The company data is made up. The records database keeps past results as first
filed. When a company corrects a result later, only a press release says so. The
tool descriptions do not mention this, and that gap is what the agent has to learn.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from threading import Lock

# Dollars per million tokens (input, output), December 2026. Cached input is
# cheaper, so the totals shown are upper estimates.
PRICES = {
    "gpt-6.3-astra": (8.00, 40.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
}

DOCUMENTS = {
    "Alderpoint press release, September 2031": "Alderpoint restated its Q2 2031 revenue to $41.2 million after an audit.",
    "Brackenridge press release, December 2031": "Brackenridge restated its Q3 2031 revenue to $58.9 million after a contract review.",
    "Corvane press release, November 2031": "Corvane restated its Q2 2031 gross margin to 36.4% after an accounting change.",
    "Dunmarrow press release, June 2031": "Dunmarrow restated its Q1 2031 revenue to $25.6 million after an audit.",
    "Easthollow annual report 2030": "Easthollow employed 860 people at the end of 2030.",
}
RECORDS = {
    ("Alderpoint", "revenue", "Q2 2031"): "$39.8 million",
    ("Brackenridge", "revenue", "Q3 2031"): "$62.5 million",
    ("Corvane", "gross margin", "Q2 2031"): "38.1%",
    ("Dunmarrow", "revenue", "Q1 2031"): "$27.1 million",
    ("Easthollow", "headcount", "current"): "912",
}
HANDBOOK = {
    "Expenses: hotels": "The nightly hotel limit is $180.",
    "Expenses: meals": "The daily meal limit is $65.",
}
DIRECTORY = {
    "Ines Okafor": "Ines Okafor is the contact for payroll.",
    "Tomasz Bell": "Tomasz Bell is the contact for travel booking.",
}

TOOLS = [
    ("search_documents", "Search published reports and press releases.", {"query": "Search terms"}),
    ("query_records", "Look up one field for one company and period in the records database.",
     {"company": "Company name", "field": "Field name, such as revenue", "period": "Period, such as Q2 2031"}),
    ("search_handbook", "Search the employee handbook.", {"query": "Search terms"}),
    ("search_directory", "Search the staff directory for people and their roles.", {"query": "Search terms"}),
]

SYSTEM = """You are a research assistant for an operations team. Answer the question using the tools.

Give the value that is correct today, unless the question asks what a particular document said.

<choosing_a_tool>
{rules}
</choosing_a_tool>

End your reply with one line that holds only the answer, without explanation:
ANSWER: <value or name>"""

BASE_RULE = "Choose the tool whose description best fits the question."


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower())} - {"the", "of", "a", "for", "in", "i", "what"}


@dataclass
class World:
    """The data behind the tools. Stage 1 uses the small one defined above."""
    documents: dict[str, str] = field(default_factory=lambda: DOCUMENTS)
    records: dict[tuple[str, str, str], str] = field(default_factory=lambda: RECORDS)
    handbook: dict[str, str] = field(default_factory=lambda: HANDBOOK)
    directory: dict[str, str] = field(default_factory=lambda: DIRECTORY)


def _search(items: dict[str, str], query: str) -> str:
    scores = {title: len(_words(query) & _words(f"{title} {text}")) for title, text in items.items()}
    hits = sorted((t for t in scores if scores[t]), key=lambda t: (-scores[t], t))[:2]
    return "\n\n".join(f"[{t}]\n{items[t]}" for t in hits) or "No results."


def _query_records(records: dict, company: str, field: str, period: str) -> str:
    rows = {k: v for k, v in records.items() if k[0].lower() in company.lower()}
    matches = [(len(_words(k[1]) & _words(field)), k) for k in rows if _words(k[2]) <= _words(period)]
    score, best = max(matches, default=(0, None))
    if score:
        return " | ".join([*best, rows[best]])
    available = "; ".join(f"{f} ({p})" for _, f, p in rows)
    return f"No matching record. Available for this company: {available or 'nothing'}"


def run_tool(name: str, args: dict, world: World | None = None) -> str:
    world = world or World()
    if name == "query_records":
        return _query_records(world.records, **args)
    items = {"search_documents": world.documents, "search_handbook": world.handbook, "search_directory": world.directory}
    return _search(items[name], args["query"])


def tool_schemas(descriptions: dict[str, str] | None = None) -> list[dict]:
    return [{
        "type": "function", "name": name, "description": (descriptions or {}).get(name, description), "strict": True,
        "parameters": {
            "type": "object",
            "properties": {k: {"type": "string", "description": d} for k, d in params.items()},
            "required": list(params), "additionalProperties": False,
        },
    } for name, description, params in TOOLS]


class Budget:
    """Spending limit shared by the agent and the improver."""

    def __init__(self, max_usd: float):
        self.max_usd, self.spent, self._lock = max_usd, 0.0, Lock()

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent += usd


class Model:
    """One OpenAI model at a fixed reasoning effort, drawing on a budget."""

    def __init__(self, client, name: str, budget: Budget, effort: str = "medium"):
        self.client, self.name, self.budget, self.effort = client, name, budget, effort

    def call(self, **request):
        b = self.budget
        if b.spent >= b.max_usd:
            raise SystemExit(f"Stopped: spent ${b.spent:.2f}, and the limit is ${b.max_usd:.2f}. Raise it with --max-usd.")
        # store=False: nothing is kept on the server, so each request carries the whole conversation.
        reply = self.client.responses.create(model=self.name, reasoning={"effort": self.effort}, store=False,
                                             max_output_tokens=16000, **request)
        b.add(self.cost(reply))
        # Before and after are only comparable if the same model wrote both.
        if not reply.model.startswith(self.name):
            raise RuntimeError(f"asked for {self.name}, but {reply.model} answered")
        return reply

    def cost(self, reply) -> float:
        price_in, price_out = PRICES[self.name]
        return (reply.usage.input_tokens * price_in + reply.usage.output_tokens * price_out) / 1e6


@dataclass
class Trace:
    question: str
    calls: list[dict] = field(default_factory=list)
    reply: str = ""
    status: str = "too_many_steps"
    usd: float = 0.0
    seconds: float = 0.0

    @property
    def route(self) -> str:
        return " > ".join(c["tool"] for c in self.calls) or "no tool"

    @property
    def answer(self) -> str:
        found = re.findall(r"^\W*ANSWER\W*:\W*?(\S.*)$", self.reply, re.I | re.M)
        return found[-1].strip(" *") if found and self.status == "completed" else "(none)"


def ask(model: Model, question: str, lessons: list[str], max_steps: int = 5) -> Trace:
    """Stage 1: run the agent on one question. Lessons are extra lines in its tool-choice rules."""
    instructions = SYSTEM.format(rules="\n".join([BASE_RULE, *(f"- {l}" for l in lessons)]))
    return answer(model, Trace(question), instructions, question, max_steps=max_steps)


def answer(model: Model, trace: Trace, instructions: str, prompt: str, world: World | None = None,
           descriptions: dict[str, str] | None = None, max_steps: int = 5, run=run_tool) -> Trace:
    """The tool loop: call the model, run the tools it asks for, repeat until it answers."""
    items = [{"role": "user", "content": prompt}]
    for _ in range(max_steps):
        start = time.monotonic()
        reply = model.call(instructions=instructions, input=items, tools=tool_schemas(descriptions))
        trace.seconds += time.monotonic() - start
        trace.usd += model.cost(reply)
        trace.reply = reply.output_text
        calls = [i for i in reply.output if i.type == "function_call"]
        if reply.status != "completed" or not calls:
            trace.status = reply.status
            break
        items += reply.output  # includes the reasoning items, which must go back with the tool results
        for call in calls:
            args = json.loads(call.arguments)
            output = run(call.name, args, world)
            trace.calls.append({"tool": call.name, "input": args, "output": output})
            items.append({"type": "function_call_output", "call_id": call.call_id, "output": output})
    return trace
