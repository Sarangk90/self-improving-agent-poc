"""Shows each step of the loop in walkthrough.ipynb and in notebooks/."""

from __future__ import annotations

import json
import textwrap

import matplotlib.pyplot as plt
from IPython.display import Markdown, display

from outer_loop.evals.dataset import Question
from outer_loop.evals.grading import is_right
from outer_loop.git import git
from outer_loop.workspace import CONFIG, Workspace
from research_agent.agent import Trace
from research_agent.config import AgentConfig

LINE_WIDTH = 100
VERSION_COLORS = {
    "v1": "#2a78d6",
    "v2": "#1baf7a",
    "v3": "#eda100",
    "v4": "#4a3aa7",
    "v5": "#f47230",
    "v6": "#a3308f",
}


def show(text: str) -> None:
    display(Markdown(text))


def block(text: str, language: str = "text") -> str:
    lines = "\n".join(wrap(line) for line in text.splitlines())
    return f"```{language}\n{lines}\n```"


def wrap(line: str) -> str:
    """GitHub doesn't wrap long lines. An added line in a diff keeps its plus sign."""
    indent = "+    " if line.startswith("+") else ""
    return textwrap.fill(line, LINE_WIDTH, subsequent_indent=indent)


def table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def mark(passed: bool) -> str:
    return "✅" if passed else "❌"


# 1. Run


def show_prompt(config: AgentConfig) -> None:
    show(block(config.system_prompt()))


def show_tools(config: AgentConfig) -> None:
    rows = [[f"`{name}`", description] for name, description in config.tools.items()]
    show(table(["Tool", "What the model is told about it"], rows))


def show_trace(question: Question, trace: Trace) -> None:
    show(f"**Question:** {question.text}")
    show_calls(trace.calls)
    right = is_right(question, trace.answer)
    show(
        f"**The agent answers:** {trace.answer} {mark(right)}\n\n"
        f"**Right answer:** {question.right_answer}"
    )


def show_calls(calls: list[dict]) -> None:
    for number, call in enumerate(calls, 1):
        arguments = ", ".join(f"{name}={value!r}" for name, value in call["input"].items())
        request = f"{call['tool']}({arguments})"
        show(
            f"**Step {number}.** The model asks for a tool:\n\n{block(request, 'python')}\n\n"
            f"The tool returns:\n\n{block(call['output'])}"
        )


# 2. Evaluate


def show_scores(rows: list[dict]) -> None:
    lines = [
        [row["slice"], row["question"], " ".join(mark(t["right"]) for t in row["tries"])]
        for row in rows
    ]
    show(table(["Slice", "Question", "Three tries"], lines))


# 3. Optimize


def show_optimizer_input(analysis: dict) -> None:
    failed, succeeded = analysis["failed_runs"], analysis["successful_runs"]
    show(
        f"It reads {len(failed)} failed runs and {len(succeeded)} successful ones. "
        f"This is the first failed run:\n\n{block(json.dumps(failed[0], indent=2), 'json')}"
    )


def show_candidate(work: Workspace, name: str) -> None:
    experiment = work.experiments.get(name)
    diff = work.experiments.diff(experiment.parent, name)
    show(f"#### {name}\n\n{experiment.reason}\n\n{block(diff, 'diff')}")


# 4. Validate and test


def show_regression_eval(result: dict) -> None:
    """A chart of right answers, then a table with every rule of the gate."""
    plot_right_answers(result)
    names = list(result["results"])
    first = result["results"][names[0]]["rules"]
    rows = [
        [rule["rule"], rule["limit"], *(describe_rule(result, name, i) for name in names)]
        for i, rule in enumerate(first)
    ]
    verdicts = [
        f"**{'PASSED' if result['results'][name]['passed'] else 'REJECTED'}**" for name in names
    ]
    show(table(["Rule", "Limit", *names], [*rows, ["**Decision**", "", *verdicts]]))


def describe_rule(result: dict, name: str, index: int) -> str:
    rule = result["results"][name]["rules"][index]
    # The worst slice is named even when no slice lost anything.
    found = "no drop" if rule["found"].endswith(" -0%") else rule["found"]
    return f"{mark(rule['passed'])} {found}"


def plot_right_answers(result: dict) -> None:
    """One cluster of bars for each slice, one bar for each version."""
    baseline = result["baseline"]
    summaries = {baseline["version"]: baseline["summary"]}
    summaries |= {name: r["summary"] for name, r in result["results"].items()}
    slices = list(baseline["summary"]["slices"])
    width = 0.8 / len(summaries)

    _, axes = plt.subplots(figsize=(9, 3.6), dpi=144)
    for i, (name, summary) in enumerate(summaries.items()):
        shares = [100 * s["right"] / s["tries"] for s in summary["slices"].values()]
        places = [cluster + i * width for cluster in range(len(slices))]
        bars = axes.bar(places, shares, width * 0.92, label=name, color=VERSION_COLORS[name])
        axes.bar_label(bars, fmt="%.0f", padding=2, fontsize=8, color="#444444")
    middle = (len(summaries) - 1) * width / 2
    axes.set_xticks([cluster + middle for cluster in range(len(slices))], slices)
    axes.set_ylim(0, 112)
    axes.set_yticks([0, 50, 100])
    axes.set_ylabel("% right")
    axes.set_title(f"Right answers on {result['dataset']}", loc="left")
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.tick_params(length=0)
    axes.legend(ncols=len(summaries), frameon=False, loc="upper left", bbox_to_anchor=(0, -0.12))
    plt.show()


# 5. After the release


def show_live_history(work: Workspace) -> None:
    show(block(git("log", "--format=%an: %s", "--", str(CONFIG), cwd=work.root)))
