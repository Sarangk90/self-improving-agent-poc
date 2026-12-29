"""Prints results in the terminal."""

from __future__ import annotations

from outer_loop.evals.runner import TRIES_PER_QUESTION
from research_agent.agent import Trace
from research_agent.version import Version
from research_agent.version_store import VersionStore

COLUMN = 18


def heading(text: str) -> None:
    print(f"\n{text}\n{'-' * len(text)}")


def show_version(version: Version) -> None:
    """What the model gets before the question."""
    heading("Prompt")
    print(version.system_prompt())
    heading("Tools")
    for name, description in version.tools.items():
        print(f"{name}\n    {description}")


def show_trace(trace: Trace) -> None:
    heading("What the agent did")
    show_calls(trace.calls)
    print(f"Answer: {trace.answer}")
    print(f"Cost: ${trace.usd:.4f}, time: {trace.seconds:.1f} seconds")


def show_calls(calls: list[dict]) -> None:
    for number, call in enumerate(calls, 1):
        arguments = ", ".join(f"{name}={value!r}" for name, value in call["input"].items())
        print(f"{number}. {call['tool']}({arguments})")
        print("     " + call["output"].replace("\n", "\n     "))


def show_scores(rows: list[dict]) -> None:
    """One line per question."""
    for row in rows:
        right = sum(t["right"] for t in row["tries"])
        print(f"  {right}/{len(row['tries'])}  {row['group']:<{COLUMN}} {row['question']}")


def show_test(result: dict) -> None:
    """A table with one column per version, then the verdicts."""
    baseline = result["baseline"]
    columns = {f"{baseline['version']} (base)": baseline["summary"]}
    columns |= {name: r["summary"] for name, r in result["results"].items()}
    columns |= {f"{name} (ref)": r["summary"] for name, r in result["references"].items()}

    heading(f"{result['dataset']}, {TRIES_PER_QUESTION} tries each")
    show_row("", columns)
    for group in baseline["summary"]["groups"]:
        counts = [summary["groups"][group] for summary in columns.values()]
        show_row(group, [f"{count['right']}/{count['tries']}" for count in counts])
    summaries = columns.values()
    show_row("all, right", [f"{s['right']:.0%}" for s in summaries])
    show_row("cost per question", [f"${s['usd_per_question']:.5f}" for s in summaries])
    show_row("median seconds", [s["median_seconds"] for s in summaries])

    for name, r in result["results"].items():
        show_verdict(name, r)


def show_row(label: str, cells) -> None:
    print(f"  {label:<{COLUMN}}" + "".join(f"{cell:>12}" for cell in cells))


def show_verdict(name: str, result: dict) -> None:
    print(f"\n{name}: {'PASSED' if result['passed'] else 'REJECTED'}")
    for rule in result["rules"]:
        mark = "ok  " if rule["passed"] else "FAIL"
        print(f"  {mark} {rule['rule']:<22} {rule['found']:<24} limit {rule['limit']}")
        for question in rule.get("questions", []):
            print(f"         {question}")


def show_history(store: VersionStore) -> None:
    heading("Versions")
    for name in store.names():
        entry = store.entry(name)
        mark = "*" if name == store.live() else " "
        print(f"{mark} {name}  from {entry.parent or '-':<3} by {entry.author}: {entry.reason}")
    print("\n* is live")
    heading("Changes of the live version")
    for change in store.log():
        print(f"{change['at']}  {change['action']:<8} {change['live']}  by {change['by']}")
