"""A version is everything that decides how the agent behaves.

If any of this could change outside a version, a test result could not be tied to the
agent that is running. Improving the agent always means making a new version.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace

from research_agent.prompt import FIRST_RULE, INSTRUCTIONS
from research_agent.tools import TOOL_DESCRIPTIONS

# A workflow step is something code always does, whatever the model decides.
LOOK_FOR_CORRECTIONS = "after query_records, search_documents for corrections"


@dataclass(frozen=True)
class Memory:
    """A lesson the agent sees only when a question looks like the kind it is for."""

    when: str  # the kind of question, compared with each new question
    lesson: str
    min_similarity: float


@dataclass(frozen=True)
class Version:
    """The defaults are version 1."""

    model: str = "gpt-6.1-terra"
    effort: str = "medium"
    instructions: str = INSTRUCTIONS
    tools: dict[str, str] = field(default_factory=lambda: dict(TOOL_DESCRIPTIONS))
    rules: tuple[str, ...] = (FIRST_RULE,)
    memories: tuple[Memory, ...] = ()
    embedding_model: str = "text-embedding-3-small"
    workflow: tuple[str, ...] = ()

    # Each of these returns a new version. A version itself never changes.

    def with_rule(self, rule: str) -> Version:
        return replace(self, rules=(*self.rules, rule))

    def with_memory(self, memory: Memory) -> Version:
        return replace(self, memories=(*self.memories, memory))

    def with_tool_descriptions(self, descriptions: dict[str, str]) -> Version:
        return replace(self, tools={**self.tools, **descriptions})

    def with_workflow_step(self, step: str) -> Version:
        return replace(self, workflow=(*self.workflow, step))

    def with_effort(self, effort: str) -> Version:
        return replace(self, effort=effort)

    def system_prompt(self) -> str:
        first_rule, *lessons = self.rules
        return self.instructions.format(rules="\n".join([first_rule, *bullets(lessons)]))

    @property
    def hash(self) -> str:
        """A fingerprint. It changes if anything in the version changes."""
        text = json.dumps(self.to_dict(), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:10]

    def to_dict(self) -> dict:
        data = asdict(self)
        if not self.workflow:
            # Workflow steps were added after v6. Leaving out an empty list keeps the
            # fingerprints of the older versions the same.
            del data["workflow"]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Version:
        return cls(
            **{
                **data,
                "rules": tuple(data["rules"]),
                "memories": tuple(Memory(**memory) for memory in data["memories"]),
                "workflow": tuple(data.get("workflow", ())),
            }
        )


def bullets(lines) -> list[str]:
    return [f"- {line}" for line in lines]
