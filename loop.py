"""Stage 2: improve the agent through versions, a release gate and rollback.

    uv run loop.py practice              see what the live version gets wrong
    uv run loop.py practice --wide       the same, with more kinds of question
    uv run loop.py propose               turn the failures into candidate versions
    uv run loop.py propose --lesson ".." make a candidate from your own lesson
    uv run loop.py propose --tools       let the improver rewrite tool descriptions instead
    uv run loop.py propose --workflow    make code do the extra lookup every time
    uv run loop.py propose --effort low  a cheaper candidate that thinks less
    uv run loop.py check v2 v3           test candidates against the live version
    uv run loop.py final v2 v3           last test, on questions that open only once
    uv run loop.py approve v2 --by NAME  make a version live
    uv run loop.py pr v2                 or open a pull request: merging it makes the version live
    uv run loop.py monitor v2            has the world changed under this version?
    uv run loop.py rollback --by NAME --reason ".."
    uv run loop.py history               every version and every change of the live one
    uv run loop.py diff v1 v2            exactly what changed

A better version passes the tests by getting more answers right. With --goal cheaper, it
passes by being as good and costing less. uv run verify.py replays every decision.

propose, check and final compare with the live version. Use --against v1 for another one.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from gate import CHECK_CORRECTIONS, GOALS, Embedder, judge, measure, summary
from questions import COMPANIES, build, fingerprint
from research_agent import PRICES, TOOLS, Budget, Model
from release import open_pull_request
from versions import Memory, Store, Version, failed_final

EVIDENCE = Path("evidence")
IMPROVER = "gpt-6.3-astra"
MAX_CANDIDATES_PER_CHECK_SET = 6
FINAL = "final2"  # the newest final set; `final` is used up

IMPROVER_SYSTEM = """You improve another agent by writing one lesson for it.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Write one lesson of at most 50 words that says when it applies and what to do. It should help with other questions that fail for the same reason, and leave alone questions that already go right. It must hold as a general rule, so do not name companies or repeat figures from the runs.

Also describe, in one sentence, the kind of question the lesson is for. That sentence is used to find the lesson again."""

LESSON_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string", "description": d} for k, d in {
        "wrong_decision": "The decision that went wrong",
        "likely_cause": "Why the agent probably made it",
        "lesson": "The lesson",
        "when": "The kind of question the lesson is for",
    }.items()},
    "required": ["wrong_decision", "likely_cause", "lesson", "when"],
    "additionalProperties": False,
}


TOOLS_SYSTEM = """You improve another agent by rewriting the descriptions of its tools. You can change nothing else.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Rewrite only the descriptions that need it, each in at most 50 words. A description says what the tool holds and when to use it. It must hold as general information, so do not name companies or repeat figures from the runs."""

TOOLS_SCHEMA = {
    "type": "object",
    "properties": {
        "wrong_decision": {"type": "string", "description": "The decision that went wrong"},
        "likely_cause": {"type": "string", "description": "Why the agent probably made it"},
        "descriptions": {"type": "array", "items": {
            "type": "object",
            "properties": {"tool": {"type": "string", "enum": [n for n, _, _ in TOOLS]}, "description": {"type": "string"}},
            "required": ["tool", "description"], "additionalProperties": False}},
    },
    "required": ["wrong_decision", "likely_cause", "descriptions"],
    "additionalProperties": False,
}


class Session:
    def __init__(self, client, max_usd: float, store: Store, repeats: int = 3, seed: int = 1, against: str | None = None):
        self.client, self.budget, self.store, self.repeats, self.seed = client, Budget(max_usd), store, repeats, seed
        self.embedder = Embedder(client)
        self.base = against or store.live()

    # Evidence ---------------------------------------------------------------
    def evidence(self) -> list[dict]:
        return [json.loads(p.read_text()) for p in sorted(EVIDENCE.glob("*.json"))]

    def save(self, data: dict) -> Path:
        EVIDENCE.mkdir(exist_ok=True)
        path = EVIDENCE / f"{len(list(EVIDENCE.glob('*.json'))) + 1:02d}-{data['set']}.json"
        path.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **data}, indent=1) + "\n")
        return path

    def _measure(self, names: list[str], set_name: str):
        world, checks = build(set_name, self.seed)
        runs = measure(self.client, self.budget, self.embedder, {n: self.store.get(n) for n in names}, world, checks, self.repeats)
        return checks, runs

    # Steps ------------------------------------------------------------------
    def practice(self, source: str = "practice") -> dict:
        live = self.base
        checks, runs = self._measure([live], source)
        print(f"\n{live} on the practice questions ({len(checks)} questions)\n")
        for row in runs[live]:
            right = sum(t["right"] for t in row["tries"])
            print(f"  {right}/{self.repeats}  {row['group']:<16} {row['question']}")
        data = {"set": "practice", "source": source, "questions": fingerprint(checks), "baseline": {"version": live, "hash": self.store.get(live).hash},
                "summary": summary(runs[live]), "runs": runs[live], "usd": self.budget.spent}
        self.save(data)
        return data

    def _ask_improver(self, system: str, schema: dict) -> tuple[dict, list[str]]:
        """Show the improver the practice runs. Returns its idea and the questions that failed."""
        live = self.base
        live_version = self.store.get(live)
        practice = [e for e in self.evidence() if e["set"] == "practice" and e["baseline"]["hash"] == live_version.hash]
        if not practice:
            raise SystemExit(f"Run `practice` with {live} first.")
        rows = practice[-1]["runs"]
        answers = {c.question: c for c in build(practice[-1].get("source", "practice"), self.seed)[1]}
        failing = [r for r in rows if sum(t["right"] for t in r["tries"]) * 2 < len(r["tries"])]
        if len(failing) < 2:
            raise SystemExit("Fewer than two questions fail most of the time. One failure is not a pattern, so nothing is proposed.")
        strip = lambda t: {"calls": t["calls"], "answer": t["answer"]}
        evidence = {
            "tools": live_version.tools,
            "current_rules": live_version.rules,
            "failed_runs": [{"question": r["question"], **strip(next(t for t in r["tries"] if not t["right"])),
                             "feedback": f"The correct answer is {answers[r['question']].right}. The company restated the figure in a later "
                                         "press release. The records database still has the figure as first filed."} for r in failing],
            "successful_runs": [{"question": r["question"], **strip(r["tries"][0])} for r in rows if all(t["right"] for t in r["tries"])],
        }
        reply = Model(self.client, IMPROVER, self.budget).call(
            instructions=system, input=json.dumps(evidence, indent=1),
            text={"format": {"type": "json_schema", "name": "idea", "strict": True, "schema": schema}})
        if reply.status != "completed" or not reply.output_text:
            raise SystemExit(f"The improver gave no lesson (status: {reply.status}).")
        idea = json.loads(reply.output_text)
        leaks = find_leaks(json.dumps({k: v for k, v in idea.items() if k not in ("wrong_decision", "likely_cause")}), [answers[r["question"]] for r in rows])
        if leaks:
            raise SystemExit(f"Rejected before testing: the idea repeats case details ({', '.join(leaks)}).")
        print(f"\nWrong decision: {idea['wrong_decision']}\nLikely cause:   {idea['likely_cause']}")
        return idea, [r["question"] for r in failing]

    def propose(self) -> list[str]:
        live = self.base
        live_version = self.store.get(live)
        idea, questions = self._ask_improver(IMPROVER_SYSTEM, LESSON_SCHEMA)
        print(f"Lesson:         {idea['lesson']}\nFor questions:  {idea['when']}")
        self.embedder.load(live_version.embedding_model, [idea["when"], *questions])
        # Loose enough to be found for every practice failure, with a little room. Set without looking at other sets.
        threshold = round(min(self.embedder.similarity(live_version.embedding_model, idea["when"], q) for q in questions) - 0.05, 3)
        why = f"{idea['wrong_decision']} {idea['likely_cause']}"
        return [self._add(live_version.add_rule(idea["lesson"]), live, IMPROVER, f"Lesson as a rule. {why}"),
                self._add(live_version.add_memory(Memory(idea["when"], idea["lesson"], threshold)), live, IMPROVER, f"Lesson as a memory. {why}")]

    def propose_tools(self) -> str:
        idea, _ = self._ask_improver(TOOLS_SYSTEM, TOOLS_SCHEMA)
        old = self.store.get(self.base)
        new = replace(old, tools={**old.tools, **{d["tool"]: d["description"] for d in idea["descriptions"]}})
        return self._add(new, self.base, IMPROVER, f"New tool descriptions. {idea['wrong_decision']} {idea['likely_cause']}")

    def propose_workflow(self, author: str) -> str:
        old = self.store.get(self.base)
        return self._add(replace(old, workflow=(*old.workflow, CHECK_CORRECTIONS)), self.base, author, "Hand-written workflow step: code always looks for corrections.")

    def propose_effort(self, effort: str, author: str) -> str:
        return self._add(replace(self.store.get(self.base), effort=effort), self.base, author, f"Same agent with {effort} reasoning effort.")

    def propose_own(self, lesson: str, author: str) -> str:
        live = self.base
        return self._add(self.store.get(live).add_rule(lesson), live, author, "Hand-written lesson as a rule.")

    def _add(self, version: Version, parent: str, author: str, reason: str) -> str:
        name = self.store.add(version, parent, author, reason)
        print(f"\nCreated {name} from {parent}:\n{self.store.diff(parent, name)}")
        return name

    def test(self, set_name: str, names: list[str], references: list[str] = (), goal: str = "better") -> dict:
        """`check` or `final`: measure the candidates next to the live version and apply the rules.

        References are measured for comparison only. They get no pass and count as no attempt.
        """
        live = self.base
        live_hash = self.store.get(live).hash
        source = FINAL if set_name == "final" else set_name
        prints = fingerprint(build(source, self.seed)[1])
        past = [e for e in self.evidence() if e["set"] == set_name and e["questions"] == prints]
        if live in [*names, *references]:
            raise SystemExit(f"{live} is the version the others are compared with.")
        for n in names:
            for e in self.evidence():
                if e["set"] in ("check", "final") and e.get("goal", "better") != goal and any(r["hash"] == self.store.get(n).hash for r in e["results"].values()):
                    raise SystemExit(f"{n} was already tested with the goal '{e.get('goal', 'better')}'. Trying another goal would be a second chance to pass.")
        if set_name == "check":
            seen = {h["hash"] for e in past for h in e["results"].values()} | {self.store.get(n).hash for n in names}
            if len(seen) > MAX_CANDIDATES_PER_CHECK_SET:
                raise SystemExit("These check questions have judged too many candidates. After enough tries, one passes by luck. Use --seed for new ones.")
        else:
            if past:
                raise SystemExit("The final questions were already opened. A second try would turn them into practice questions. Use --seed for new ones.")
            for n in names:
                if failed_final(self.evidence(), self.store.get(n).hash):
                    raise SystemExit(f"{n} has failed a final test. New questions don't give it a second try. Make a new version instead.")
                if not any(e["set"] == "check" and e["baseline"]["hash"] == live_hash and e["results"].get(n, {}).get("passed") for e in self.evidence()):
                    raise SystemExit(f"{n} has not passed the check against {live}.")

        checks, runs = self._measure([live, *names, *references], source)
        results = {}
        for n in names:
            verdict = judge(self.store.get(live), self.store.get(n), runs[live], runs[n], GOALS[goal])
            results[n] = {"hash": self.store.get(n).hash, "passed": all(r["passed"] for r in verdict), "rules": verdict, "summary": summary(runs[n])}
        data = {"set": set_name, "source": source, "questions": prints, "seed": self.seed, "repeats": self.repeats, "goal": goal, "limits": GOALS[goal],
                "baseline": {"version": live, "hash": live_hash, "summary": summary(runs[live])}, "results": results,
                "references": {n: {"hash": self.store.get(n).hash, "summary": summary(runs[n])} for n in references},
                "runs": runs, "usd": self.budget.spent}
        path = self.save(data)
        show_test(data)
        print(f"\nEvidence: {path}")
        return data

    def monitor(self, name: str) -> dict:
        """Ask the newest questions again, with this version and with the one it came from."""
        parent = self.store.record(name)["parent"]
        if not parent:
            raise SystemExit(f"{name} has no parent to compare with.")
        checks, runs = self._measure([parent, name], "changed")
        now, before = summary(runs[name]), summary(runs[parent])
        stale = now["right"] < before["right"]
        data = {"set": "changed", "questions": fingerprint(checks), "baseline": {"version": parent, "hash": self.store.get(parent).hash, "summary": before},
                "results": {name: {"hash": self.store.get(name).hash, "stale": stale, "summary": now}}, "runs": runs, "usd": self.budget.spent}
        path = self.save(data)
        print(f"\nNew questions, after the records team began applying corrections:\n  {parent}: {before['right']:.0%} right\n  {name}: {now['right']:.0%} right")
        print(f"\n{name} now does worse than {parent}. Its lesson has gone stale, so roll it back or replace it." if stale else f"\n{name} still holds up.")
        print(f"\nEvidence: {path}")
        return data


def find_leaks(text: str, checks) -> list[str]:
    names = [c for group in COMPANIES.values() for c in group if c.lower() in text.lower()]
    return names + [v for c in checks for v in (c.right, c.wrong) if "." in v and v in text]


def show_test(data: dict) -> None:
    base, results = data["baseline"], data["results"]
    arms = {base["version"]: base["summary"], **{n: r["summary"] for n, r in [*results.items(), *data["references"].items()]}}
    print(f"\nThe {data['set']} questions, {data['repeats']} tries each\n")
    print(f"  {'':<18}" + "".join(f"{n + (' (base)' if n == base['version'] else ' (ref)' if n in data['references'] else ''):>12}" for n in arms))
    for g in base["summary"]["groups"]:
        print(f"  {g:<18}" + "".join(f"{s['groups'][g]['right']:>9}/{s['groups'][g]['tries']}" for s in arms.values()))
    print(f"  {'all, right':<18}" + "".join(f"{s['right']:>12.0%}" for s in arms.values()))
    print(f"  {'cost per question':<18}" + "".join(f"{'$' + format(s['usd_per_question'], '.5f'):>12}" for s in arms.values()))
    print(f"  {'median seconds':<18}" + "".join(f"{s['median_seconds']:>12}" for s in arms.values()))
    for n, r in results.items():
        print(f"\n{n}: {'PASSED' if r['passed'] else 'REJECTED'}")
        for rule in r["rules"]:
            print(f"  {'ok  ' if rule['passed'] else 'FAIL'} {rule['rule']:<20} {rule['found']:<24} limit {rule['limit']}")
            for q in rule.get("questions", []):
                print(f"         {q}")


def show_history(store: Store) -> None:
    live = store.live()
    for n in store.names():
        r = store.record(n)
        print(f"{'* ' if n == live else '  '}{n}  {r['hash']}  from {r['parent'] or '-':<4} by {r['author']}: {r['reason']}")
    print("\nChanges of the live version:")
    for e in store.log():
        print(f"  {e['at']}  {e['action']:<8} {e['live']}  by {e['by']}: {e['reason']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["practice", "propose", "check", "final", "approve", "pr", "monitor", "rollback", "history", "diff"])
    p.add_argument("versions", nargs="*")
    p.add_argument("--by", default="", help="your name, for approve, rollback and propose --lesson")
    p.add_argument("--reason", default="", help="why you are rolling back")
    p.add_argument("--dry-run", action="store_true", help="for pr: only print the pull request")
    p.add_argument("--note", default="", help="for pr: text to add to the commit and the pull request")
    p.add_argument("--lesson", help="your own lesson, for propose")
    p.add_argument("--tools", action="store_true", help="for propose: rewrite tool descriptions instead of writing a lesson")
    p.add_argument("--workflow", action="store_true", help="for propose: add the lookup as a step in code")
    p.add_argument("--effort", choices=["low"], help="for propose: the same agent with less reasoning")
    p.add_argument("--goal", choices=GOALS, default="better", help="for check and final: what the candidate has to prove")
    p.add_argument("--against", help="version to compare with or start from (default: the live one)")
    p.add_argument("--reference", nargs="*", default=[], help="for check and final: versions to measure for comparison only")
    p.add_argument("--wide", action="store_true", help="for practice: use the set with more kinds of question")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--seed", type=int, default=1, help="another seed gives new figures")
    p.add_argument("--model", default="gpt-6.1-terra", choices=PRICES, help="model for v1, used only the first time")
    p.add_argument("--max-usd", type=float, default=3.0)
    a = p.parse_args()

    needs = {"check": (1, 9), "final": (1, 9), "approve": (1, 1), "pr": (1, 1), "monitor": (1, 1), "diff": (2, 2)}.get(a.step, (0, 0))
    if not needs[0] <= len(a.versions) <= needs[1]:
        p.error(f"{a.step} takes {needs[0] or 'no'} version name(s)")
    store = Store()
    if not store.log():
        store.start(store.add(Version(model=a.model), None, "setup", "Baseline."))
    if a.step == "history":
        return show_history(store)
    if a.step == "diff":
        return print(store.diff(*a.versions))
    if a.step == "rollback":
        if not a.by or not a.reason:
            p.error("rollback needs --by and --reason")
        return print(f"{store.rollback(a.by, a.reason)} is live again.")

    session = Session(None, a.max_usd, store, a.repeats, a.seed, a.against)
    if a.step == "approve":
        store.approve(a.versions[0], a.by, session.evidence())
        return print(f"{a.versions[0]} is live. Undo with: uv run loop.py rollback --by NAME --reason \"...\"")
    if a.step == "pr":
        return print(open_pull_request(store, a.versions[0], session.base, session.evidence(), EVIDENCE, a.note, a.dry_run))
    if a.step == "propose" and a.lesson:
        session.propose_own(a.lesson, a.by or "unnamed")
        return None
    if a.step == "propose" and a.workflow:
        session.propose_workflow(a.by or "unnamed")
        return None

    if a.step == "propose" and a.effort:
        session.propose_effort(a.effort, a.by or "unnamed")
        return None

    from openai import OpenAI
    client = OpenAI(max_retries=5)
    session.client = session.embedder.client = client
    if a.step in ("check", "final"):
        session.test(a.step, a.versions, a.reference, a.goal)
    elif a.step == "monitor":
        session.monitor(a.versions[0])
    elif a.step == "practice":
        session.practice("wide" if a.wide else "practice")
    elif a.tools:
        session.propose_tools()
    else:
        session.propose()
    print(f"Spent ${session.budget.spent:.2f}.")


if __name__ == "__main__":
    main()
