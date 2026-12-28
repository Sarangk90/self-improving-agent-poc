"""A question with a known answer, and the check that scores a reply."""
from __future__ import annotations

import re
from dataclasses import dataclass

from research_agent import Trace


@dataclass(frozen=True)
class Check:
    group: str
    question: str
    right: str
    wrong: str = ""  # the answer the other source would give


def is_right(check: Check, trace: Trace) -> bool:
    """Score the answer, not the route taken to it."""
    answer = trace.answer.replace(",", "").lower()
    if check.right[0].isdigit():
        numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer)}
        numbers |= {n / 1e6 for n in numbers}
        return float(check.right) in numbers and not (check.wrong and float(check.wrong) in numbers)
    says = lambda value: bool(value) and re.search(rf"\b{re.escape(value.lower())}\b", answer) is not None
    return says(check.right) and not says(check.wrong)
