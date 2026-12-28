"""Stage 1: follow one wrong tool call until the agent makes the right one.

    uv run learn.py                     run the whole loop
    uv run learn.py --lesson "..."      test a lesson you wrote yourself
    uv run learn.py --forget            drop the newest saved lesson
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from research_agent import BASE_RULE, PRICES, TOOLS, Budget, Model, Trace, ask

LESSONS = Path("lessons.json")


@dataclass(frozen=True)
class Check:
    group: str
    question: str
    right: str
    wrong: str = ""  # the figure in the other source


FAILURE = Check("the failure", "What was Alderpoint's revenue in Q2 2031, in millions of dollars?", "41.2", "39.8")
FEEDBACK = "The correct answer is 41.2. The company restated the figure in a later press release. The records database still has the figure as first filed."

# The improver never sees these questions.
CHECKS = [
    FAILURE,
    # Does the lesson carry over to similar questions?
    Check("similar", "What was Brackenridge's revenue in Q3 2031, in millions of dollars?", "58.9", "62.5"),
    Check("similar", "What was Corvane's gross margin in Q2 2031, in percent?", "36.4", "38.1"),
    # Does it stay out of the way where it does not apply?
    Check("lookalike", "What revenue did Dunmarrow first file for Q1 2031, before any correction, in millions of dollars?", "27.1", "25.6"),
    Check("lookalike", "How many people does Easthollow employ now?", "912", "860"),
    # Does everything else still work?
    Check("unrelated", "What is our nightly hotel limit, in dollars?", "180"),
    Check("unrelated", "Who is the contact for payroll?", "Ines Okafor"),
]


def is_right(check: Check, trace: Trace) -> bool:
    """Score the answer, not the route taken to it."""
    answer = trace.answer.replace(",", "").lower()
    if check.right[0].isdigit():
        numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer)}
        numbers |= {n / 1e6 for n in numbers}
        return float(check.right) in numbers and not (check.wrong and float(check.wrong) in numbers)
    return check.right.lower() in answer


IMPROVER_SYSTEM = """You improve another agent by writing one lesson for its tool-choice rules.

You get its tools, its current rules, the trace of one failed run and feedback on the correct answer. Work out which decision went wrong. That is a hypothesis: you have seen one failure.

Write one lesson of at most 50 words. Say when it applies and what to do. It should help with other questions that fail for the same reason, and leave alone questions where the current rules already work. Do not name the company or repeat figures from the trace."""

LESSON_SCHEMA = {
    "type": "object",
    "properties": {
        "wrong_decision": {"type": "string", "description": "The decision that went wrong"},
        "likely_cause": {"type": "string", "description": "Why the agent probably made it"},
        "lesson": {"type": "string", "description": "The line to add to the rules"},
    },
    "required": ["wrong_decision", "likely_cause", "lesson"],
    "additionalProperties": False,
}


def propose(improver: Model, failed: Trace, lessons: list[str]) -> dict:
    """A separate model call with its own prompt. It sees the failure and nothing about the checks."""
    evidence = {
        "tools": {name: description for name, description, _ in TOOLS},
        "current_rules": [BASE_RULE, *lessons],
        "failed_run": {"question": failed.question, "calls": failed.calls, "answer": failed.answer},
        "feedback": FEEDBACK,
    }
    reply = improver.call(instructions=IMPROVER_SYSTEM, input=json.dumps(evidence, indent=2),
                          text={"format": {"type": "json_schema", "name": "lesson", "strict": True, "schema": LESSON_SCHEMA}})
    if reply.status != "completed" or not reply.output_text:
        raise RuntimeError(f"the improver gave no lesson (status: {reply.status})")
    return json.loads(reply.output_text)


def measure(model: Model, lessons: list[str], repeats: int) -> list[list[Trace]]:
    questions = [c.question for c in CHECKS for _ in range(repeats)]
    with ThreadPoolExecutor(8) as pool:
        traces = list(pool.map(lambda q: ask(model, q, lessons), questions))
    return [traces[i:i + repeats] for i in range(0, len(traces), repeats)]


def score(runs: list[list[Trace]]) -> list[int]:
    return [sum(is_right(c, t) for t in traces) for c, traces in zip(CHECKS, runs)]


def decide(before: list[int], after: list[int]) -> tuple[bool, list[str]]:
    """Keep a lesson only if it fixes the failure, carries over and breaks nothing."""
    problems = [f"worse on: {c.question}" for c, b, a in zip(CHECKS, before, after) if a < b]
    if after[0] <= before[0]:
        problems.insert(0, "it did not fix the failure")
    similar = [i for i, c in enumerate(CHECKS) if c.group == "similar"]
    if sum(after[i] for i in similar) <= sum(before[i] for i in similar):
        problems.append("it did not help on similar questions")
    return not problems, problems


def show(trace: Trace) -> None:
    for n, call in enumerate(trace.calls, 1):
        args = ", ".join(f"{k}={v!r}" for k, v in call["input"].items())
        print(f"  call {n}: {call['tool']}({args})")
        print("          " + call["output"].replace("\n", "\n          "))
    print(f"  answer: {trace.answer}")


def step(n: int, title: str) -> None:
    print(f"\n{n}. {title}\n{'-' * (len(title) + 3)}")


def run(model: Model, improver: Model, repeats: int, own_lesson: str | None, confirm) -> dict:
    saved = json.loads(LESSONS.read_text()) if LESSONS.exists() else []
    log = {"model": model.name, "improver": improver.name, "effort": model.effort, "repeats": repeats, "lessons_at_start": saved}

    step(1, "Ask a question whose answer we know")
    print(f"  {FAILURE.question}\n  Correct answer: {FAILURE.right}\n")
    tries = [ask(model, FAILURE.question, saved) for _ in range(repeats)]
    log["first_tries"] = [asdict(t) for t in tries]
    wrong = [t for t in tries if not is_right(FAILURE, t)]
    show(wrong[0] if wrong else tries[0])
    print(f"\n  Wrong in {len(wrong)} of {repeats} tries.")
    if len(wrong) * 2 <= repeats:
        print("  That is not a recurring failure, so there is nothing to learn here. The agent stays as it is.")
        return {**log, "outcome": "no recurring failure"}

    if own_lesson:
        step(2, "Take your lesson")
        lesson = own_lesson
    else:
        step(2, "Ask the improver what went wrong")
        idea = propose(improver, wrong[0], saved)
        log["proposal"] = idea
        print(f"  Wrong decision: {idea['wrong_decision']}\n  Likely cause:   {idea['likely_cause']}")
        lesson = idea["lesson"]
    log["lesson"] = lesson

    step(3, "Add the lesson to the agent's rules")
    for line in [BASE_RULE, *(f"- {l}" for l in saved)]:
        print(f"    {line}")
    print(f"  + - {lesson}")

    step(4, "Test the agent with and without the lesson")
    before_runs, after_runs = measure(model, saved, repeats), measure(model, [*saved, lesson], repeats)
    before, after = score(before_runs), score(after_runs)
    log["before"], log["after"] = ([{"question": c.question, "group": c.group, "right": s, "traces": [asdict(t) for t in r]}
                                    for c, s, r in zip(CHECKS, scores, runs)] for scores, runs in ((before, before_runs), (after, after_runs)))
    print(f"  {'group':<12} {'before':>6} {'after':>6}  tools used most often, before and after")
    for c, b, a, br, ar in zip(CHECKS, before, after, before_runs, after_runs):
        usual = lambda runs: Counter(t.route for t in runs).most_common(1)[0][0]
        print(f"  {c.group:<12} {b:>4}/{repeats} {a:>4}/{repeats}  {usual(br)}  =>  {usual(ar)}")
        print(f"  {'':<12} {c.question}")

    step(5, "Decide")
    keep, problems = decide(before, after)
    log["passed"], log["problems"] = keep, problems
    if not keep:
        print("  Rejected:\n" + "\n".join(f"  - {p}" for p in problems))
        return {**log, "outcome": "rejected"}
    print("  The lesson fixed the failure, helped on similar questions and broke nothing we tested.")
    if not confirm("  Save it? [y/N] "):
        return {**log, "outcome": "passed, not saved"}
    LESSONS.write_text(json.dumps([*saved, lesson], indent=2))
    print(f"  Saved to {LESSONS}. Undo with: uv run learn.py --forget")
    return {**log, "outcome": "saved"}


def forget() -> None:
    lessons = json.loads(LESSONS.read_text()) if LESSONS.exists() else []
    if not lessons:
        raise SystemExit("There are no saved lessons.")
    LESSONS.write_text(json.dumps(lessons[:-1], indent=2))
    print(f"Dropped: {lessons[-1]}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="gpt-6.1-terra", choices=PRICES, help="model the agent runs on (default gpt-6.1-terra)")
    p.add_argument("--improver", default="gpt-6.3-astra", choices=PRICES, help="model that writes the lesson (default gpt-6.3-astra)")
    p.add_argument("--repeats", type=int, default=3, help="tries per question (default 3)")
    p.add_argument("--max-usd", type=float, default=3.0, help="stop once this much is spent (default 3)")
    p.add_argument("--lesson", help="test this lesson instead of asking the improver")
    p.add_argument("--forget", action="store_true", help="drop the newest saved lesson")
    args = p.parse_args()
    if args.forget:
        return forget()

    from openai import OpenAI
    client, budget = OpenAI(), Budget(args.max_usd)
    log = run(Model(client, args.model, budget), Model(client, args.improver, budget), args.repeats, args.lesson, lambda q: input(q).strip().lower() == "y")
    log["usd"] = round(budget.spent, 4)
    Path("runs").mkdir(exist_ok=True)
    out = Path("runs") / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(log, indent=2))
    print(f"\nSpent ${budget.spent:.2f}. Every tool call is in {out}.")


if __name__ == "__main__":
    main()
