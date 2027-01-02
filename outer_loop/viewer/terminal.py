"""Prints results in the terminal."""

from __future__ import annotations

from outer_loop.evals.runner import TRIES_PER_QUESTION
from outer_loop.git import git
from outer_loop.workspace import CONFIG, Workspace
from research_agent.agent import Trace
from research_agent.config import AgentConfig

COLUMN = 18


def heading(text: str) -> None:
    print(f"\n{text}\n{'-' * len(text)}")


def show_config(config: AgentConfig) -> None:
    """What the model gets before the question."""
    heading("Prompt")
    print(config.system_prompt())
    heading("Tools")
    for name, description in config.tools.items():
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
        print(f"  {right}/{len(row['tries'])}  {row['slice']:<{COLUMN}} {row['question']}")


def show_regression_eval(result: dict) -> None:
    """A table with one column per version, then the verdicts."""
    baseline = result["baseline"]
    columns = {f"{baseline['version']} (base)": baseline["summary"]}
    columns |= {name: r["summary"] for name, r in result["results"].items()}
    columns |= {f"{name} (ref)": r["summary"] for name, r in result["references"].items()}

    heading(f"{result['dataset']}, {TRIES_PER_QUESTION} tries each")
    show_row("", columns)
    for name in baseline["summary"]["slices"]:
        counts = [summary["slices"][name] for summary in columns.values()]
        show_row(name, [f"{count['right']}/{count['tries']}" for count in counts])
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


def show_history(work: Workspace) -> None:
    heading("Experiments")
    live = work.live()
    for name in work.experiments.names():
        experiment = work.experiments.get(name)
        mark, parent = "*" if name == live else " ", experiment.parent or "-"
        print(f"{mark} {name}  from {parent:<3} by {experiment.author}: {experiment.reason}")
    print("\n* is live")
    heading(f"Changes of {CONFIG}, from Git")
    print(git("log", "--format=%h  %as  %an: %s", "--", str(CONFIG), cwd=work.root))
