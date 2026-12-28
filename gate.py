"""The release gate: measure versions side by side, then apply fixed rules.

The rules were written down before the first live run. Changing them after
seeing a result would be the same mistake as tuning on the test questions.
"""
from __future__ import annotations

import random
import tempfile
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, median

from grading import Check, is_right
from research_agent import Model, Trace, World, answer, run_tool
from versions import Store, Version

RULES = {
    "min_gain": 0.10,  # right answers must rise by at least 10 points
    "confidence": 0.95,  # and the gain must hold up in 95% of resamples of the questions
    "max_broken": 0,  # questions that go from mostly right to mostly wrong
    "max_group_drop": 0.10,  # no group of questions may lose more than 10 points
    "max_cost": 1.5,  # average cost per question, compared with the live version
    "max_time": 1.5,  # median time per question, compared with the live version
}

# A good agent has no 10 points left to gain. A second goal lets it become cheaper instead.
# The goal is chosen before the check, and a version keeps it, so it can't try both.
CHEAPER = {
    "max_loss": 0.02,  # right answers may fall by at most 2 points
    "max_likely_loss": 0.06,  # and by less than 6 points in 95% of resamples; one lost try still fits
    "confidence": 0.95,
    "max_broken": 0,
    "max_group_drop": 0.10,
    "max_cost": 0.9,  # must cost at least 10% less, and cost less in 95% of resamples
    "max_time": 1.1,
}
GOALS = {"better": RULES, "cheaper": CHEAPER}


CHECK_CORRECTIONS = "after query_records, search_documents for corrections"


def add_workflow(version: Version):
    """Steps that code always takes, whatever the model decides."""
    def run(name: str, args: dict, world: World) -> str:
        output = run_tool(name, args, world)
        if name == "query_records" and CHECK_CORRECTIONS in version.workflow and not output.startswith("No matching"):
            found = run_tool("search_documents", {"query": f"{args['company']} {args['period']} {args['field']} restated"}, world)
            output += f"\n\nThe records hold results as first filed. Documents that may correct this one:\n{found}"
        return output
    return run


class Embedder:
    def __init__(self, client):
        self.client, self.cache = client, {}

    def load(self, model: str, texts: list[str]) -> None:
        todo = sorted({t for t in texts if (model, t) not in self.cache})
        if todo:
            for text, row in zip(todo, self.client.embeddings.create(model=model, input=todo).data):
                self.cache[model, text] = row.embedding

    def similarity(self, model: str, a: str, b: str) -> float:
        self.load(model, [a, b])
        return sum(x * y for x, y in zip(self.cache[model, a], self.cache[model, b]))


def ask_version(model: Model, embedder: Embedder, version: Version, question: str, world: World) -> tuple[Trace, int]:
    """Run one version on one question. Returns the trace and how many memories were used."""
    used = [m for m in version.memories if embedder.similarity(version.embedding_model, m.when, question) >= m.min_similarity]
    prompt = question
    if used:
        prompt = "Lessons from past work:\n" + "\n".join(f"- {m.lesson}" for m in used) + f"\n\nQuestion: {question}"
    rules = "\n".join([version.rules[0], *(f"- {r}" for r in version.rules[1:])])
    return answer(model, Trace(question), version.instructions.format(rules=rules), prompt, world, version.tools, run=add_workflow(version)), len(used)


def measure(client, budget, embedder: Embedder, versions: dict[str, Version], world: World, checks: list[Check], repeats: int) -> dict:
    """Ask every version every question. Jobs are shuffled so that a slow minute hits all versions alike."""
    for v in versions.values():
        if v.memories:
            embedder.load(v.embedding_model, [m.when for m in v.memories] + [c.question for c in checks])
    jobs = [(name, i) for name in versions for i in range(len(checks)) for _ in range(repeats)]
    random.Random(0).shuffle(jobs)

    def work(job):
        name, i = job
        v = versions[name]
        return ask_version(Model(client, v.model, budget, v.effort), embedder, v, checks[i].question, world)

    with ThreadPoolExecutor(12) as pool:
        done = list(pool.map(work, jobs))
    runs = {name: [{"group": c.group, "question": c.question, "tries": []} for c in checks] for name in versions}
    for (name, i), (trace, used) in zip(jobs, done):
        runs[name][i]["tries"].append({"right": is_right(checks[i], trace), "answer": trace.answer, "status": trace.status, "route": trace.route,
                                       "memories": used, "usd": trace.usd, "seconds": trace.seconds, "calls": trace.calls})
    return runs


def rate(rows: list[dict]) -> float:
    return mean(mean(t["right"] for t in r["tries"]) for r in rows)


def summary(rows: list[dict]) -> dict:
    tries = [t for r in rows for t in r["tries"]]
    groups = {g: [r for r in rows if r["group"] == g] for g in dict.fromkeys(r["group"] for r in rows)}
    return {
        "right": round(rate(rows), 4),
        "groups": {g: {"right": sum(t["right"] for r in rs for t in r["tries"]), "tries": sum(len(r["tries"]) for r in rs),
                       "memory_used": sum(t["memories"] > 0 for r in rs for t in r["tries"])} for g, rs in groups.items()},
        "usd_per_question": round(mean(t["usd"] for t in tries), 6),
        "median_seconds": max(round(median(t["seconds"] for t in tries), 2), 0.01),
        "calls_per_question": round(mean(len(t["calls"]) for t in tries), 2),
    }


def share_above(old: list[dict], new: list[dict], least: float = 0, of: str = "right", draws: int = 4000) -> float:
    """Resample the questions. In what share of the draws does the new version gain more than `least`?"""
    gains = [mean(t[of] for t in n["tries"]) - mean(t[of] for t in o["tries"]) - least for o, n in zip(old, new)]
    rng = random.Random(0)
    return mean(sum(rng.choices(gains, k=len(gains))) > 0 for _ in range(draws))


def rollback_works(old: Version, new: Version) -> bool:
    """Practise the rollback in a scratch folder: does going back restore exactly the old version?"""
    with tempfile.TemporaryDirectory() as folder:
        store = Store(folder)
        a = store.add(old, None, "drill", "old")
        store.start(a)
        b = store.add(new, a, "drill", "new")
        store._append("approve", b, "drill", "new")
        return store.get(store.rollback("drill", "drill")).hash == old.hash and store.live() == a


def judge(old_version: Version, new_version: Version, old: list[dict], new: list[dict], rules: dict = RULES) -> list[dict]:
    """Apply every rule. Returns one row per rule, so a rejection says why."""
    a, b = summary(old), summary(new)
    half = lambda r: mean(t["right"] for t in r["tries"]) > 0.5
    broken = [o["question"] for o, n in zip(old, new) if half(o) and not half(n)]
    drops = {g: a["groups"][g]["right"] / a["groups"][g]["tries"] - b["groups"][g]["right"] / b["groups"][g]["tries"] for g in a["groups"]}
    worst = max(drops, key=drops.get)
    gain, sure = b["right"] - a["right"], share_above(old, new)
    cost, seconds = b["usd_per_question"] / a["usd_per_question"], b["median_seconds"] / a["median_seconds"]
    if "max_loss" in rules:
        safe, saves = share_above(old, new, -rules["max_likely_loss"]), share_above(new, old, of="usd")
        first = [
            {"rule": "as many right answers", "passed": gain >= -rules["max_loss"], "found": f"{gain:+.1%}", "limit": f"{-rules['max_loss']:+.0%}"},
            {"rule": "no hidden loss", "passed": safe >= rules["confidence"], "found": f"{safe:.0%}", "limit": f"{rules['confidence']:.0%}"},
            {"rule": "saving is not luck", "passed": saves >= rules["confidence"], "found": f"{saves:.0%}", "limit": f"{rules['confidence']:.0%}"},
        ]
    else:
        first = [
            {"rule": "more right answers", "passed": gain >= rules["min_gain"], "found": f"{gain:+.0%}", "limit": f"{rules['min_gain']:+.0%}"},
            {"rule": "gain is not luck", "passed": sure >= rules["confidence"], "found": f"{sure:.0%}", "limit": f"{rules['confidence']:.0%}"},
        ]
    return [
        *first,
        {"rule": "nothing broken", "passed": len(broken) <= rules["max_broken"], "found": f"{len(broken)} broken", "limit": f"{rules['max_broken']}", "questions": broken},
        {"rule": "no group got worse", "passed": drops[worst] <= rules["max_group_drop"], "found": f"{worst} {-drops[worst]:+.0%}", "limit": f"{-rules['max_group_drop']:+.0%}"},
        {"rule": "cost", "passed": cost <= rules["max_cost"], "found": f"{cost:.2f}x", "limit": f"{rules['max_cost']}x"},
        {"rule": "time", "passed": seconds <= rules["max_time"], "found": f"{seconds:.2f}x", "limit": f"{rules['max_time']}x"},
        {"rule": "rollback works", "passed": rollback_works(old_version, new_version), "found": "tested", "limit": "same version back"},
    ]
