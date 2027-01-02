"""The charts in these notebooks."""

from __future__ import annotations

import random

import matplotlib.pyplot as plt

BLUE, INK, GRAY = "#257de0", "#191919", "#666666"
ACTION_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]


def new_chart(height: float, columns: int = 1):
    figure, axes = plt.subplots(1, columns, figsize=(9, height), dpi=144, layout="constrained")
    for one in [axes] if columns == 1 else axes:
        one.spines[["top", "right"]].set_visible(False)
        one.tick_params(length=0, labelcolor=GRAY)
    return figure, axes


def plot_replays(replays: dict[str, tuple[dict, dict]]) -> None:
    """Two bars for each memory: what the agent chose without it, and with it."""
    counters = [counts for pair in replays.values() for counts in pair]
    actions = sorted({action for counts in counters for action in counts})
    colors = dict(zip(actions, ACTION_COLORS))

    figure, axes = new_chart(0.9 * len(replays) + 0.8)
    labels = {}
    for row, (name, pair) in enumerate(replays.items()):
        for offset, label, counts in zip((0, 0.4), (f"{name}: without", "with"), pair):
            labels[row + offset] = label
            start = 0
            for action in actions:
                share = 100 * counts.get(action, 0) / sum(counts.values())
                axes.barh(row + offset, share, 0.34, start, color=colors[action], edgecolor="white")
                start += share
    axes.set_yticks(list(labels), list(labels.values()))
    axes.invert_yaxis()
    axes.set_xticks([0, 50, 100])
    axes.set_xlabel("% of replays", color=GRAY)
    axes.set_title("What the agent does next", loc="left", color=INK)
    swatches = [plt.Rectangle((0, 0), 1, 1, color=color) for color in colors.values()]
    figure.legend(swatches, actions, ncols=len(actions), frameon=False, loc="outside lower center")
    plt.show()


def plot_right_and_cost(points: dict[str, tuple[float, float]], best: list[str]) -> None:
    """One dot for each version. `best` are the ones that no other version beats."""
    _, axes = new_chart(3.6)
    for name, (cost, right) in points.items():
        axes.scatter(cost, right, s=70, color=BLUE if name in best else "#b9b9b9", zorder=3)
        axes.annotate(name, (cost, right), (8, -12), textcoords="offset points", color=INK)
    frontier = sorted(points[name] for name in best)
    axes.plot(*zip(*frontier), color=BLUE, linewidth=2)
    axes.set_xlabel("Cost of a question, compared with v1 (left is cheaper)", color=GRAY)
    axes.set_ylabel("% right", color=GRAY)
    axes.set_ylim(55, 104)
    axes.set_title("Blue: no other version is both better and cheaper", loc="left", color=INK)
    plt.show()


def plot_rounds(attempts: list[dict]) -> None:
    """Right answers and cost in each round. A filled dot was kept, a hollow one was not."""
    _, (left, right) = new_chart(3, columns=2)
    for axes, key, title in ((left, "right", "% right"), (right, "cost", "Cost, v1 = 1")):
        values = [a[key] * 100 if key == "right" else a[key] for a in attempts]
        rounds = [a["round"] for a in attempts]
        axes.plot(rounds, values, color=BLUE, linewidth=2, zorder=1)
        fills = [BLUE if a["kept"] else "white" for a in attempts]
        axes.scatter(rounds, values, s=70, color=fills, edgecolor=BLUE, linewidth=2, zorder=2)
        axes.set_xticks(rounds)
        axes.set_xlabel("Round", color=GRAY)
        axes.set_title(title, loc="left", color=INK)
    left.set_ylim(0, 108)
    right.set_ylim(0, max(a["cost"] for a in attempts) * 1.2)
    plt.show()


def plot_judges(judges: dict[str, list[float]], right: list[bool], cutoff: float) -> None:
    """One row for each judge and one dot for each trace, orange if its answer was wrong."""
    figure, axes = new_chart(0.9 * len(judges) + 1)
    shake = random.Random(0)
    for row, probabilities in enumerate(judges.values()):
        for is_right, name, color in ((True, "right", "#b9b9b9"), (False, "wrong", "#f47230")):
            found = [p for p, r in zip(probabilities, right) if r == is_right]
            heights = [row + shake.uniform(-0.28, 0.28) for _ in found]
            label = name if row == 0 else None
            axes.scatter(found, heights, s=22, color=color, alpha=0.8, linewidth=0, label=label)
    axes.axvline(cutoff, color=INK, linewidth=1, linestyle=":")
    axes.set_yticks(range(len(judges)), list(judges))
    axes.invert_yaxis()
    axes.set_xlim(-0.02, 1.02)
    axes.set_xlabel("Probability of yes", color=GRAY)
    axes.set_title("What each judge said about the 100 answers", loc="left", color=INK)
    figure.legend(ncols=2, frameon=False, loc="outside lower center")
    plt.show()
