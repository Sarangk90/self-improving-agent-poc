"""Build a page for looking through every recorded run, call by call.

    uv run traces.py              writes traces.html, open it in a browser

It reads evidence/ and versions/ and calls no model.
"""
from __future__ import annotations

import json
from pathlib import Path

from questions import build, fingerprint
from versions import Store

TITLES = {"practice": "Practice", "check": "Check", "final": "Final test", "changed": "After the data changed"}


def right_answers(e: dict) -> dict[str, str]:
    """The evidence doesn't store the right answers. Rebuild them, but only if the questions are still the same."""
    checks = build(e.get("source", e["set"]), e.get("seed", 1))[1]
    return {c.question: c.right for c in checks} if fingerprint(checks) == e["questions"] else {}


def collect(evidence: Path, store: Store) -> dict:
    runs = []
    for path in sorted(evidence.glob("*.json")):
        e = json.loads(path.read_text())
        base = e["baseline"]["version"]
        runs.append({"id": path.stem, "title": f"{path.stem[:2]} {TITLES[e['set']]}", "at": e["at"], "usd": e["usd"], "base": base,
                     "right": right_answers(e), "results": e.get("results", {}),
                     "runs": e["runs"] if isinstance(e["runs"], dict) else {base: e["runs"]}})
    versions = {n: {k: store.record(n)[k] for k in ("hash", "parent", "author", "reason")} for n in store.names()}
    for n, v in versions.items():
        v["diff"] = store.diff(v["parent"], n) if v["parent"] else ""
    return {"runs": runs, "versions": versions, "live": store.live()}


def page(data: dict) -> str:
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return Path(__file__).with_name("traces_page.html").read_text().replace("/*DATA*/null", text)


if __name__ == "__main__":
    Path("traces.html").write_text(page(collect(Path("evidence"), Store())))
    print("Wrote traces.html. Open it in a browser.")
