"""Count what a run costs, and stop it from passing its limit."""

import threading
from typing import Any

from anthropic.types import Message

from gallium_watch.agent.analyst import Complete

PRICES = {
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}
"""Dollars per million tokens: input, cache write, cache read, output. As of 2026-12-10."""


class WrongModelError(Exception):
    """Another model answered, so the score would measure the wrong thing."""


def dollars(model: str, message: Message) -> float:
    usage = message.usage
    tokens = (
        usage.input_tokens,
        usage.cache_creation_input_tokens or 0,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )
    return sum(n * price for n, price in zip(tokens, PRICES[model], strict=True)) / 1e6


class Budget:
    """The run's spending, shared by its threads."""

    def __init__(self, limit: float) -> None:
        self.limit = limit
        self.spent = 0.0
        self._lock = threading.Lock()

    @property
    def is_spent(self) -> bool:
        return self.spent >= self.limit

    def add(self, amount: float) -> None:
        with self._lock:
            self.spent += amount


class Meter:
    """A stand-in for client.messages.create that adds up the cost of every request."""

    def __init__(self, complete: Complete, budget: Budget) -> None:
        self._complete = complete
        self._budget = budget
        self.cost = 0.0

    def __call__(self, **request: Any) -> Message:
        message = self._complete(**request)
        cost = dollars(request["model"], message)
        self.cost += cost
        self._budget.add(cost)
        if not message.model.startswith(request["model"]):
            raise WrongModelError(f"asked for {request['model']}, got {message.model}")
        return message
