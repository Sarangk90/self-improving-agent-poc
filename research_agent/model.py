"""Calls to OpenAI, with a spending limit."""

from __future__ import annotations

import os
from threading import Lock

from dotenv import load_dotenv
from openai import OpenAI

from research_agent.errors import NotAllowedError

# Dollars per million tokens (input, output), December 2026. Cached input is cheaper,
# so the costs we report are slightly too high.
PRICES = {
    "gpt-6.3-astra": (8.00, 40.00),
    "gpt-6.1-terra": (1.00, 5.00),
}
MAX_OUTPUT_TOKENS = 16_000


def connect() -> OpenAI:
    load_dotenv()  # a variable set in the shell wins over .env
    if not os.environ.get("OPENAI_API_KEY"):
        raise NotAllowedError("Set OPENAI_API_KEY in your shell or in .env first.")
    return OpenAI(max_retries=5)


class Budget:
    """A spending limit shared by every model call in one command."""

    def __init__(self, limit_usd: float):
        self.limit_usd = limit_usd
        self.spent_usd = 0.0
        self._lock = Lock()  # questions run in parallel

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent_usd += usd

    def stop_if_spent(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise NotAllowedError(
                f"Spent ${self.spent_usd:.2f}, and the limit is ${self.limit_usd:.2f}."
            )


class Model:
    """One OpenAI model at a fixed reasoning effort."""

    def __init__(self, client, name: str, effort: str, budget: Budget):
        self.client = client
        self.name = name
        self.effort = effort
        self.budget = budget

    def call(self, **request):
        self.budget.stop_if_spent()
        reply = self.client.responses.create(
            model=self.name,
            reasoning={"effort": self.effort},
            max_output_tokens=MAX_OUTPUT_TOKENS,
            store=False,  # OpenAI keeps nothing, so each request carries the whole conversation
            **request,
        )
        self.budget.add(self.cost(reply))
        if not reply.model.startswith(self.name):
            # Versions can only be compared if the same model answered for all of them.
            raise RuntimeError(f"Asked for {self.name}, but {reply.model} answered.")
        return reply

    def cost(self, reply) -> float:
        input_price, output_price = PRICES[self.name]
        tokens = reply.usage
        return (tokens.input_tokens * input_price + tokens.output_tokens * output_price) / 1e6
