"""The agent's config: everything that decides how it behaves, in one file.

config.toml is what is live. Git keeps its history, so a change is a pull request and
undoing it is a revert. The outer loop improves the agent only by suggesting another config.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import tomli_w

LIVE_CONFIG = Path(__file__).parent / "config.toml"

# A workflow step is something code always does, whatever the model decides.
LOOK_FOR_CORRECTIONS = "after query_records, search_documents for corrections"


@dataclass(frozen=True)
class Memory:
    """A lesson the agent sees only when a question looks like the kind it is for."""

    when: str  # the kind of question, compared with each new question
    lesson: str
    min_similarity: float


@dataclass(frozen=True)
class AgentConfig:
    model: str
    effort: str
    instructions: str
    tools: dict[str, str]  # tool name -> the description the model reads
    rules: tuple[str, ...]
    memories: tuple[Memory, ...]
    embedding_model: str
    workflow: tuple[str, ...] = ()

    # Each of these returns a new config. A config itself never changes.

    def with_rule(self, rule: str) -> AgentConfig:
        return replace(self, rules=(*self.rules, rule))

    def with_memory(self, memory: Memory) -> AgentConfig:
        return replace(self, memories=(*self.memories, memory))

    def with_tool_descriptions(self, descriptions: dict[str, str]) -> AgentConfig:
        return replace(self, tools={**self.tools, **descriptions})

    def with_workflow_step(self, step: str) -> AgentConfig:
        return replace(self, workflow=(*self.workflow, step))

    def with_effort(self, effort: str) -> AgentConfig:
        return replace(self, effort=effort)

    def system_prompt(self) -> str:
        first_rule, *lessons = self.rules
        return self.instructions.format(rules="\n".join([first_rule, *bullets(lessons)]))

    @property
    def hash(self) -> str:
        """A fingerprint. It changes if anything in the config changes."""
        text = json.dumps(self.to_dict(), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:10]

    def to_dict(self) -> dict:
        data = asdict(self)
        if not self.workflow:
            # Workflow steps were added after v6. Leaving out an empty list keeps the
            # fingerprints of the older configs the same.
            del data["workflow"]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> AgentConfig:
        return cls(
            **{
                **data,
                "rules": tuple(data["rules"]),
                "memories": tuple(Memory(**memory) for memory in data["memories"]),
                "workflow": tuple(data.get("workflow", ())),
            }
        )

    def to_toml(self) -> str:
        return tomli_w.dumps(self.to_dict(), multiline_strings=True)

    @classmethod
    def from_toml(cls, text: str) -> AgentConfig:
        return cls.from_dict(tomllib.loads(text))


def load_config(path: Path = LIVE_CONFIG) -> AgentConfig:
    return AgentConfig.from_toml(path.read_text())


def bullets(lines) -> list[str]:
    return [f"- {line}" for line in lines]
