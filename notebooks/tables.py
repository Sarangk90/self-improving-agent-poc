"""The tables in these notebooks."""

from __future__ import annotations

from outer_loop.viewer import notebook as view


def show_feedback(traces: list[dict], human: list[str], model: list[list[str]]) -> None:
    lines = [
        [trace["answer"], comment, "<br>".join(f"• {line}" for line in observations)]
        for trace, comment, observations in zip(traces, human, model)
    ]
    view.show(view.table(["Answer", "Human feedback", "Model feedback"], lines))


def show_evals(evals: list[dict]) -> None:
    header = ["Eval", "Must contain", "Must not contain", "Rubric"]
    lines = [
        [e["title"], ", ".join(e["must_contain"]), ", ".join(e["must_not_contain"]), e["rubric"]]
        for e in evals
    ]
    view.show(view.table(header, lines))


def show_handoff(handoff: dict) -> None:
    view.show(f"**Kind of problem:** {handoff['kind']}. {handoff['why']}")
    header = ["", "Layer", "Change", "What could go wrong", "Confidence"]
    lines = [
        [rank, c["layer"], c["change"], c["risk"], c["confidence"]]
        for rank, c in enumerate(handoff["changes"], 1)
    ]
    view.show(view.table(header, lines))


def show_memories(memories: dict[str, dict]) -> None:
    header = ["Memory", "Step", "What the agent did", "Credit", "Lesson"]
    lines = [
        [name, m["step"], f"`{m['action']}`", f"{m['credit']:+.1f}", m["lesson"]]
        for name, m in memories.items()
    ]
    view.show(view.table(header, lines))


def show_verdicts(verdicts: dict[str, dict]) -> None:
    header = ["Memory", "Should", "How often", "Big enough", "Right direction", "Decision"]
    lines = [
        [
            name,
            f"{v['role']} `{v['action']}`",
            f"{v['before']:.0%} → {v['after']:.0%}",
            f"{view.mark(v['big_enough'])} {v['shift']:.2f}",
            view.mark(v["right_way"]),
            f"**{v['decision']}**",
        ]
        for name, v in verdicts.items()
    ]
    view.show(view.table(header, lines))


def show_damage(scores: dict[str, list[float]], checks: dict[str, dict[str, list]]) -> None:
    """One row for each damaged copy: the overall scores, then what each check found."""
    parts = list(next(iter(checks.values())))
    lines = [
        [
            name,
            ", ".join(f"{s:g}" for s in scores[name]),
            *(len(found[part]) or "" for part in parts),
        ]
        for name, found in checks.items()
    ]
    view.show(view.table(["Copy", "Overall score, three times", *parts], lines))


def show_versions(results: dict[str, dict[str, str]]) -> None:
    """One column for each version, one row for each thing that was measured."""
    rows = [[name, *(r[name] for r in results.values())] for name in next(iter(results.values()))]
    view.show(view.table(["", *results], rows))


def show_plan(title: str, plan: dict) -> None:
    stops = "\n".join(f"{s['start']} to {s['end']}  {s['place']}" for s in plan["stops"])
    view.show(f"**{title}**\n\n{view.block(stops)}\n\n{plan['message']}")
