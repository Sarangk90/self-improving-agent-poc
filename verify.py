"""Check that every version now or ever live got there by the rules. Calls no model.

    uv run verify.py                      replay all decisions from the saved results
    uv run verify.py --since origin/main  also check what a pull request changes

The saved verdicts are not trusted. Every answer is scored again and every rule applied
again. What this can't see is whether the recorded answers really came from the model.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from gate import GOALS, judge, summary
from grading import is_right
from questions import build, fingerprint
from research_agent import Trace
from versions import Store


def check_evidence(e: dict, store: Store) -> list[str]:
    """Recompute one test: the questions, the scores and the verdicts."""
    checks = build(e.get("source", e["set"]), e.get("seed", 1))[1]
    if fingerprint(checks) != e["questions"]:
        return ["the questions are not the ones in questions.py"]
    base = e["baseline"]["version"]
    runs = e["runs"] if isinstance(e["runs"], dict) else {base: e["runs"]}
    found = []
    for name, rows in runs.items():
        if [r["question"] for r in rows] != [c.question for c in checks]:
            return [f"{name} was not asked every question"]
        wrong = sum(t["right"] != is_right(c, Trace(c.question, reply=f"ANSWER: {t['answer']}", status="completed")) for c, r in zip(checks, rows) for t in r["tries"])
        if wrong:
            found.append(f"{name} has {wrong} answer(s) scored wrongly")
        if any(len(r["tries"]) != e.get("repeats", 3) for r in rows):
            found.append(f"{name} has missing tries")
    named = {base: e["baseline"], **e.get("results", {}), **e.get("references", {})}
    if set(named) != set(runs):
        found.append("the versions tested and the versions recorded differ")
    for name, r in named.items():
        if store.record(name)["hash"] != r["hash"]:
            found.append(f"the hash of {name} is not the one in versions/")
        if name in runs and "summary" in r and r["summary"] != summary(runs[name]):
            found.append(f"the summary of {name} does not match its answers")
    if e["set"] in ("check", "final") and not found:
        for name, r in e["results"].items():
            rules = judge(store.get(base), store.get(name), runs[base], runs[name], e["limits"])
            if r["rules"] != rules or r["passed"] != all(x["passed"] for x in rules):
                found.append(f"the verdict on {name} does not follow from its answers")
    return found


def replay(store: Store, evidence: list[dict]) -> list[str]:
    """Make every change of the live version again. `approve` and `rollback` refuse whatever the rules don't allow."""
    with tempfile.TemporaryDirectory() as folder:
        again = Store(folder)
        for name in store.names():
            (again.root / f"{name}.json").write_text((store.root / f"{name}.json").read_text())
        for i, entry in enumerate(store.log(), 1):
            try:
                if entry["action"] == "start":
                    again.start(entry["live"])
                elif entry["action"] == "approve":
                    again.approve(entry["live"], entry["by"], [e for e in evidence if e["at"] <= entry["at"]])
                elif entry["action"] == "rollback":
                    again.rollback(entry["by"], entry["reason"])
                else:
                    return [f"log entry {i} has an unknown action, {entry['action']}"]
            except SystemExit as why:
                return [f"log entry {i} is not allowed: {why}"]
            if again.live() != entry["live"]:
                return [f"log entry {i} says {entry['live']} is live, but the rules give {again.live()}"]
    return []


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def check_changes(since: str, store: Store, evidence_dir: Path) -> list[str]:
    """Saved records only grow, and a change of the live version comes alone, so it can't loosen the rules it needs."""
    start = git("merge-base", since, "HEAD").strip()
    changed = [line.split("\t") for line in git("diff", "--no-renames", "--name-status", start, "HEAD").splitlines()]
    log, records = f"{store.root}/log.json", (f"{store.root}/", f"{evidence_dir}/")
    found = [f"{path} was changed or removed after it was saved" for how, path in changed if path.startswith(records) and path != log and how != "A"]
    if log in [path for _, path in changed]:
        old = json.loads(git("show", f"{start}:{log}"))
        if store.log()[:len(old)] != old:
            found.append("old entries in the log were changed")
        if others := [path for _, path in changed if not path.startswith(records)]:
            found.append(f"a change of the live version must come alone, but this also changes {', '.join(others)}")
        new = [e["live"] for e in store.log()[len(old):] if e["action"] == "approve"]
        for path in sorted(evidence_dir.glob("*.json")):
            e = json.loads(path.read_text())
            if e["set"] in ("check", "final") and any(e["results"].get(n, {}).get("passed") for n in new) and e["limits"] != GOALS[e.get("goal", "better")]:
                found.append(f"{path} used other limits than gate.py has now")
    return found


def verify(store: Store, evidence_dir: Path, since: str | None = None) -> list[str]:
    found, evidence = [], []
    try:
        for path in sorted(evidence_dir.glob("*.json")):
            evidence.append(json.loads(path.read_text()))
            found += [f"{path}: {problem}" for problem in check_evidence(evidence[-1], store)]
        found += replay(store, evidence)
    except SystemExit as why:  # an edited version file
        found.append(str(why))
    return found + (check_changes(since, store, evidence_dir) if since else [])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--since", help="branch or commit to compare with")
    problems = verify(Store(), Path("evidence"), p.parse_args().since)
    if problems:
        raise SystemExit("NOT ALLOWED\n" + "\n".join(f"- {x}" for x in problems))
    print(f"All good. {Store().live()} is live, and every step to it follows the rules.")
