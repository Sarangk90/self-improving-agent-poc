"""Finds the memories that fit a question, by comparing their meaning."""

from __future__ import annotations

from research_agent.config import AgentConfig, Memory, bullets


class MemorySearch:
    def __init__(self, client):
        self.client = client
        self.embeddings: dict[tuple[str, str], list[float]] = {}

    def find(self, config: AgentConfig, question: str) -> list[Memory]:
        return [
            memory
            for memory in config.memories
            if self.similarity(config.embedding_model, memory.when, question)
            >= memory.min_similarity
        ]

    def similarity(self, embedding_model: str, first: str, second: str) -> float:
        """1 means the same meaning, 0 means unrelated."""
        self.load(embedding_model, [first, second])
        first_embedding = self.embeddings[embedding_model, first]
        second_embedding = self.embeddings[embedding_model, second]
        return sum(a * b for a, b in zip(first_embedding, second_embedding))

    def load(self, embedding_model: str, texts: list[str]) -> None:
        """Fetch the embeddings we don't have yet, in one request."""
        missing = sorted({t for t in texts if (embedding_model, t) not in self.embeddings})
        if not missing:
            return
        reply = self.client.embeddings.create(model=embedding_model, input=missing)
        for text, row in zip(missing, reply.data):
            self.embeddings[embedding_model, text] = row.embedding


def add_memories(question: str, memories: list[Memory]) -> str:
    """Put the lessons in front of the question."""
    if not memories:
        return question
    lessons = "\n".join(bullets(memory.lesson for memory in memories))
    return f"Lessons from past work:\n{lessons}\n\nQuestion: {question}"
