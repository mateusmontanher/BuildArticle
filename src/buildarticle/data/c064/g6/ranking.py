"""Causal token-history primitives for the two authorized representations."""

from __future__ import annotations

import math
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

Representation = Literal["S0", "S1"]
NORMALIZATION_VERSION = "unicode-nfc-case-preserving-v1"


@dataclass(frozen=True)
class Token:
    surface: str
    pos: str | None
    error: int


@dataclass(frozen=True)
class Event:
    student: str
    order: int
    tokens: tuple[Token, ...]


@dataclass(frozen=True)
class Estimate:
    correct: int
    incorrect: int

    @property
    def probability(self) -> float:
        return (self.correct + 1) / (self.correct + self.incorrect + 2)


def key(token: Token, representation: Representation) -> tuple[str, str | None]:
    surface = unicodedata.normalize("NFC", token.surface)
    if representation == "S0":
        return surface, None
    if representation == "S1":
        return surface, token.pos
    raise ValueError("unsupported representation")


class History:
    """Per-student counts. Each batch is evaluated before any batch update."""

    def __init__(self, representation: Representation) -> None:
        self.representation = representation
        self._counts: dict[tuple[str, tuple[str, str | None]], list[int]] = defaultdict(
            lambda: [0, 0]
        )
        self._last_order: dict[str, int] = {}

    def evaluate_batch(self, events: tuple[Event, ...]) -> tuple[tuple[Estimate, ...], ...]:
        if not events:
            return ()
        student, order = events[0].student, events[0].order
        if any(e.student != student or e.order != order for e in events):
            raise ValueError("batch must contain one student and one order")
        if student in self._last_order and order <= self._last_order[student]:
            raise ValueError("orders must increase; tied events must be batched")
        if any(t.error not in (0, 1) for e in events for t in e.tokens):
            raise ValueError("non-binary outcome")
        result = tuple(
            tuple(Estimate(*self._counts[(student, key(t, self.representation))]) for t in e.tokens)
            for e in events
        )
        for event in events:
            for token in event.tokens:
                counts = self._counts[(student, key(token, self.representation))]
                counts[token.error] += 1
        self._last_order[student] = order
        return result


def scores(probability: float, error: int) -> tuple[float, float]:
    """Brier and log loss for correctness; input outcome is provider error (1=error)."""
    if error not in (0, 1) or not 0 < probability < 1:
        raise ValueError("invalid probability or outcome")
    correct = 1 - error
    return (probability - correct) ** 2, -(
        correct * math.log(probability) + error * math.log1p(-probability)
    )
