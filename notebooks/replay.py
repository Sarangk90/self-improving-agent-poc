"""Takes the agent back to one step of a saved trace, and compares what it does there."""

from __future__ import annotations

import json
from collections import Counter
from math import log2

from research_agent.config import Memory
from research_agent.memory import add_memories


def messages_before(trace: dict, step: int, lesson: str = "") -> list[dict]:
    """The conversation as it was when the agent had to decide, with a lesson added if given."""
    lessons = [Memory(when="", lesson=lesson, min_similarity=0)] if lesson else []
    messages = [{"role": "user", "content": add_memories(trace["question"], lessons)}]
    for number, call in enumerate(trace["calls"][: step - 1]):
        call_id = f"call_{number}"
        request = {"name": call["tool"], "arguments": json.dumps(call["input"])}
        messages += [
            {"type": "function_call", "call_id": call_id, **request},
            {"type": "function_call_output", "call_id": call_id, "output": call["output"]},
        ]
    return messages


def share(counts: Counter, action: str) -> float:
    return counts[action] / counts.total()


def distance(before: Counter, after: Counter) -> float:
    """The Jensen-Shannon divergence: 0 is the same behaviour, 1 has nothing in common."""
    total = 0
    for action in before | after:
        shares = share(before, action), share(after, action)
        middle = sum(shares) / 2
        total += sum(s * log2(s / middle) for s in shares if s > 0) / 2
    return total
