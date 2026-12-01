"""Causal history-window policy for the FSE (DECISION_LOG D-14; spec FSE-0.3).

One membership function serves every competitor (P, baselines, Jev, DeepSeek). It is causal,
deterministic and never summarizes history. Positions are 0-based indices into the chronological
history, where ``history_elapsed_days[i]`` is the elapsed day of lesson index ``i + 1``.

Same-day rule (the frozen rule of ``buildarticle.longitudinal.history_windows``: "the current
lesson/day is never included"): a history lesson is a candidate only when its elapsed day is
strictly less than the prediction's elapsed day. A lesson on the prediction day, or any later
lesson, is never a member, and the function never repairs an inconsistent clock silently.

Policies:
- ``"FULL"``: every candidate (complete causal prefix).
- ``{"kind": "days", "value": W}``: candidates with elapsed day in [D - W, D - 1].
- ``{"kind": "lessons", "value": W}``: candidates with lesson index in [k - W, k - 1], where k is
  ``prediction_lesson_index`` (required for this kind).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

WINDOW_VERSION: Final[str] = "fse-causal-window-v1"
_KINDS: Final[frozenset[str]] = frozenset({"days", "lessons"})


def _positive_int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def parse_policy(policy: object) -> tuple[str, int | None]:
    """Return ``("FULL", None)``, ``("days", W)`` or ``("lessons", W)``; reject anything else."""
    if isinstance(policy, str):
        if policy != "FULL":
            raise ValueError(f"unknown policy string {policy!r}; use 'FULL' or a mapping")
        return "FULL", None
    if isinstance(policy, Mapping):
        if set(policy) != {"kind", "value"}:
            raise ValueError("a window policy mapping needs exactly the keys kind and value")
        kind: Any = policy["kind"]
        if kind not in _KINDS:
            raise ValueError(f"window kind must be 'days' or 'lessons', got {kind!r}")
        return str(kind), _positive_int(policy["value"], "window value")
    raise ValueError("policy must be 'FULL' or {'kind': 'days'|'lessons', 'value': W}")


def window_membership(
    prediction_elapsed_day: int,
    history_elapsed_days: Sequence[int],
    policy: object,
    *,
    prediction_lesson_index: int | None = None,
) -> tuple[int, ...]:
    """Positions of the history lessons available to a prediction on ``prediction_elapsed_day``.

    Raises ``ValueError`` for malformed input, for a history that is not strictly chronological,
    for a lesson-index history shorter than the prediction index, and for any disagreement between
    the calendar and the lesson index about which lessons precede the prediction.
    """
    kind, value = parse_policy(policy)
    prediction_day = _positive_int(prediction_elapsed_day, "prediction_elapsed_day")
    days = [_positive_int(day, "history elapsed day") for day in history_elapsed_days]
    if any(later <= earlier for earlier, later in zip(days, days[1:], strict=False)):
        raise ValueError("history elapsed days must be strictly increasing")
    if kind == "lessons" and prediction_lesson_index is None:
        raise ValueError("a lessons window needs prediction_lesson_index")
    causal = tuple(i for i, day in enumerate(days) if day < prediction_day)
    if prediction_lesson_index is not None:
        index = _positive_int(prediction_lesson_index, "prediction_lesson_index")
        if len(days) < index - 1:
            raise ValueError("history is shorter than the prediction lesson index")
        if causal != tuple(range(index - 1)):
            raise ValueError("calendar and lesson indices disagree about the causal prefix")
    if kind == "FULL":
        return causal
    if kind == "days":
        lower = prediction_day - int(value or 0)
        return tuple(i for i in causal if days[i] >= lower)
    assert prediction_lesson_index is not None
    lower_index = int(prediction_lesson_index) - int(value or 0)
    return tuple(i for i in causal if i + 1 >= lower_index)
