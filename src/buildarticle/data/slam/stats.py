"""Streaming accumulators for per-track / per-partition counts (no per-record storage).

Everything that the processing report and the label-bias audit need is accumulated while the
files stream by and stored as plain JSON (``stats/{track}.json``), so the reports can be
regenerated without re-reading the 1.1 GB source.
"""

from __future__ import annotations

import math
from array import array
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from buildarticle.data.slam.policy import LABEL_ERROR, LABEL_UNKNOWN

QUANTILES = (
    ("p05", 0.05),
    ("p25", 0.25),
    ("p50", 0.5),
    ("p75", 0.75),
    ("p95", 0.95),
    ("p99", 0.99),
)
EXTRA_QUANTILES = (("p995", 0.995), ("p999", 0.999))

TIME_SENSITIVITY = (300, 600, 3600)
"""Thresholds (seconds) at which the count of large times is reported (flag-only policy)."""

# index meaning of the per-length counters
EX, Y1, YMISS, TOKEN_ERRORS, FIRST_ERR, TOKEN_UNKNOWN = range(6)


def describe(values: Sequence[float], *, extra: bool = False) -> dict[str, Any]:
    """Summary of a numeric column; quantile rule ``index = round(p (n - 1))`` (as Gate A)."""
    n = len(values)
    if n == 0:
        return {"n": 0}
    ordered = sorted(values)

    def q(p: float) -> float:
        return float(ordered[min(n - 1, max(0, round(p * (n - 1))))])

    out: dict[str, Any] = {"n": n, "min": float(ordered[0]), "max": float(ordered[-1])}
    out["mean"] = round(sum(ordered) / n, 6)
    for name, p in QUANTILES + (EXTRA_QUANTILES if extra else ()):
        out[name] = q(p)
    return out


def wilson_interval(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval of a proportion (95 percent for the default ``z``)."""
    if n <= 0:
        return (math.nan, math.nan)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def band_labels(bounds: Sequence[int]) -> list[str]:
    labels = []
    for index, lower in enumerate(bounds):
        if index + 1 < len(bounds):
            labels.append(f"{lower}-{bounds[index + 1] - 1}")
        else:
            labels.append(f"{lower}+")
    return labels


def band_index(n: int, bounds: Sequence[int]) -> int | None:
    """Index of the length band containing ``n`` tokens, or ``None`` below the first bound."""
    if n < bounds[0]:
        return None
    return bisect_right(bounds, n) - 1


class PartitionStats:
    """Counters of one (track, partition) file."""

    def __init__(self, partition: str) -> None:
        self.partition = partition
        self.exercises = 0
        self.tokens = 0
        self.users: set[int] = set()
        self.y: Counter[str] = Counter()
        self.token_labels: Counter[str] = Counter()
        self.by_n: dict[int, list[int]] = defaultdict(lambda: [0] * 6)
        self.k_hist: dict[int, Counter[int]] = defaultdict(Counter)
        self.by_format_n: dict[str, dict[int, list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0, 0])
        )
        self.formats: Counter[str] = Counter()
        self.clients: Counter[str] = Counter()
        self.session_types: Counter[str] = Counter()
        self.prompt_by_format: dict[str, Counter[str]] = defaultdict(Counter)
        self.flags: Counter[str] = Counter()
        self.days = array("d")
        self.time = array("d")
        self.ties = 0
        self.ties_cross_session = 0
        self.days_decreases = 0
        self.user_returns = 0
        self.identical_signature_same_labels = 0

    def add(
        self,
        *,
        user_index: int,
        fmt: str,
        n_tokens: int,
        labels: str,
        y: int | None,
        flags: Sequence[str],
        days: float,
        time: int | None,
        client: str,
        session_type: str,
        has_prompt: bool,
    ) -> None:
        self.exercises += 1
        self.tokens += n_tokens
        self.users.add(user_index)
        errors = labels.count(LABEL_ERROR)
        unknown = labels.count(LABEL_UNKNOWN)
        self.token_labels["1"] += errors
        self.token_labels["?"] += unknown
        self.token_labels["0"] += n_tokens - errors - unknown
        if y is None:
            self.y["missing"] += 1
        else:
            self.y[str(y)] += 1
        row = self.by_n[n_tokens]
        row[EX] += 1
        row[Y1] += 1 if y == 1 else 0
        row[YMISS] += 1 if y is None else 0
        row[TOKEN_ERRORS] += errors
        row[FIRST_ERR] += 1 if labels[:1] == LABEL_ERROR else 0
        row[TOKEN_UNKNOWN] += unknown
        if y is not None:
            self.k_hist[n_tokens][errors] += 1
        frow = self.by_format_n[fmt][n_tokens]
        frow[0] += 1
        frow[1] += 1 if y == 1 else 0
        frow[2] += 1 if y is None else 0
        self.formats[fmt] += 1
        self.clients[client] += 1
        self.session_types[session_type] += 1
        counter = self.prompt_by_format[fmt]
        counter["exercises"] += 1
        counter["with_prompt"] += 1 if has_prompt else 0
        self.flags.update(flags)
        self.days.append(days)
        if time is not None:
            self.time.append(float(time))

    def to_json(self) -> dict[str, Any]:
        return {
            "partition": self.partition,
            "exercises": self.exercises,
            "tokens": self.tokens,
            "users": len(self.users),
            "y": dict(sorted(self.y.items())),
            "token_labels": dict(sorted(self.token_labels.items())),
            "by_n": {str(n): list(v) for n, v in sorted(self.by_n.items())},
            "k_hist": {
                str(n): {str(k): c for k, c in sorted(h.items())}
                for n, h in sorted(self.k_hist.items())
            },
            "by_format_n": {
                fmt: {str(n): list(v) for n, v in sorted(rows.items())}
                for fmt, rows in sorted(self.by_format_n.items())
            },
            "formats": dict(sorted(self.formats.items())),
            "clients": dict(sorted(self.clients.items())),
            "session_types": dict(sorted(self.session_types.items())),
            "prompt_by_format": {
                fmt: dict(sorted(c.items())) for fmt, c in sorted(self.prompt_by_format.items())
            },
            "flags": dict(sorted(self.flags.items())),
            "days": describe(self.days),
            "time": describe(self.time, extra=True),
            "time_over_seconds": {
                str(limit): sum(1 for v in self.time if v > limit) for limit in TIME_SENSITIVITY
            },
            "ties": self.ties,
            "ties_cross_session": self.ties_cross_session,
            "days_decreases": self.days_decreases,
            "user_returns": self.user_returns,
            "identical_signature_same_labels": self.identical_signature_same_labels,
        }
