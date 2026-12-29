"""Agent versions: what a version contains, who approved it and how to go back.

A version holds everything that changes how the agent behaves: model, reasoning
effort, instructions, tool descriptions, rules, memories and workflow steps. If any of these
changed outside a version, a test result could not be tied to what is running.

versions/v1.json ...   the versions, never edited after they are written
versions/log.json      every change of the live version, in order
"""
from __future__ import annotations

import difflib
import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from research_agent import BASE_RULE, SYSTEM, TOOLS

EMBEDDING_MODEL = "text-embedding-3-small"


@dataclass(frozen=True)
class Memory:
    when: str  # the situation; compared with each question
    lesson: str  # added to the prompt when the situation matches
    min_similarity: float  # set on practice questions only


@dataclass(frozen=True)
class Version:
    model: str = "gpt-6.1-terra"
    effort: str = "medium"
    instructions: str = SYSTEM
    tools: dict[str, str] = field(default_factory=lambda: {name: text for name, text, _ in TOOLS})
    rules: tuple[str, ...] = (BASE_RULE,)
    memories: tuple[Memory, ...] = ()
    embedding_model: str = EMBEDDING_MODEL
    workflow: tuple[str, ...] = ()  # steps that code always takes, see gate.py

    def data(self) -> dict:
        """The version as saved and hashed. `workflow` came later, so it is left out when
        empty. That keeps the hashes of the versions written before it."""
        d = asdict(self)
        if not self.workflow:
            del d["workflow"]
        return d

    @property
    def hash(self) -> str:
        return hashlib.sha256(json.dumps(self.data(), sort_keys=True).encode()).hexdigest()[:10]

    def add_rule(self, text: str) -> "Version":
        return replace(self, rules=(*self.rules, text))

    def add_memory(self, memory: Memory) -> "Version":
        return replace(self, memories=(*self.memories, memory))

    @classmethod
    def from_dict(cls, d: dict) -> "Version":
        return cls(**{**d, "rules": tuple(d["rules"]), "workflow": tuple(d.get("workflow", ())), "memories": tuple(Memory(**m) for m in d["memories"])})


class Store:
    def __init__(self, root: Path | str = "versions"):
        self.root = Path(root)

    # Versions ---------------------------------------------------------------
    def names(self) -> list[str]:
        return sorted((p.stem for p in self.root.glob("v*.json")), key=lambda n: int(n[1:]))

    def record(self, name: str) -> dict:
        path = self.root / f"{name}.json"
        if not path.exists():
            raise SystemExit(f"There is no version {name}.")
        r = json.loads(path.read_text())
        if Version.from_dict(r["config"]).hash != r["hash"]:
            raise SystemExit(f"{name} was edited after it was written. Make a new version instead.")
        return r

    def get(self, name: str) -> Version:
        return Version.from_dict(self.record(name)["config"])

    def add(self, version: Version, parent: str | None, author: str, reason: str) -> str:
        for name in self.names():
            if self.record(name)["hash"] == version.hash:
                raise SystemExit(f"This is the same as {name}.")
        name = f"v{len(self.names()) + 1}"
        self._write(self.root / f"{name}.json", {"version": name, "hash": version.hash, "parent": parent, "author": author,
                                                "reason": reason, "created": _now(), "config": version.data()})
        return name

    def diff(self, old: str, new: str) -> str:
        a, b = (json.dumps(self.get(n).data(), indent=2).splitlines() for n in (old, new))
        return "\n".join(difflib.unified_diff(a, b, old, new, lineterm="", n=1))

    # What is live -----------------------------------------------------------
    def log(self) -> list[dict]:
        path = self.root / "log.json"
        return json.loads(path.read_text()) if path.exists() else []

    def live(self) -> str | None:
        return self.log()[-1]["live"] if self.log() else None

    def start(self, name: str) -> None:
        if self.log():
            raise SystemExit("A version is already live.")
        self._append("start", name, "setup", "baseline")

    def approve(self, name: str, by: str, evidence: list[dict]) -> None:
        """Make a version live. Needs a person's name and a passed check and final test against what is live now."""
        record, live = self.record(name), self.live()
        if not by.strip():
            raise SystemExit("Say who approves it: --by NAME")
        if failed_final(evidence, record["hash"]):
            raise SystemExit(f"{name} has failed a final test, so it can't be approved. Make a new version instead.")
        for stage in ("check", "final"):
            if not passed_tests(evidence, stage, record["hash"], self.record(live)["hash"]):
                raise SystemExit(f"{name} has not passed the {stage} test against {live}, which is live now.")
        self._append("approve", name, by, record["reason"])

    def rollback(self, by: str, reason: str) -> str:
        """Go back to the version that was live before the newest approval still in force."""
        stack = []
        for entry in self.log():
            stack.pop() if entry["action"] == "rollback" else stack.append(entry["live"])
        if len(stack) < 2:
            raise SystemExit("There is nothing to roll back to.")
        self.get(stack[-2])  # refuses if the old version was edited
        self._append("rollback", stack[-2], by, reason)
        return stack[-2]

    def _append(self, action: str, name: str, by: str, reason: str) -> None:
        self._write(self.root / "log.json", [*self.log(), {"action": action, "live": name, "by": by, "reason": reason, "at": _now()}])

    def _write(self, path: Path, data) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        tmp.replace(path)


def passed_tests(evidence: list[dict], stage: str, version_hash: str, base_hash: str) -> list[dict]:
    return [e for e in evidence if e["set"] == stage and e["baseline"]["hash"] == base_hash
            and any(r["hash"] == version_hash and r["passed"] for r in e["results"].values())]


def failed_final(evidence: list[dict], version_hash: str) -> bool:
    """One failed final test counts for good. Otherwise a version could retry on new questions until it got lucky."""
    return any(e["set"] == "final" and r["hash"] == version_hash and not r["passed"] for e in evidence for r in e.get("results", {}).values())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
