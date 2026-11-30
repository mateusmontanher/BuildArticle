"""Smoke-test diagnostics of simulated trajectories: intended vs observed behaviour (W2).

Inputs are SIMULATOR-PRIVATE ``TraceRecord`` sequences (from ``lesson.trace_from_state`` or
``synthetic.run_mock_trajectory``). Outputs are plain dictionaries for smoke reports; they
are private run diagnostics, never predictor inputs and never evaluation metrics of the
comparison.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import median
from typing import Any

from buildarticle.longitudinal.simulator.lesson import TraceRecord

DEFAULT_GAP_BINS: tuple[tuple[int, int | None], ...] = ((1, 1), (2, 3), (4, 7), (8, 14), (15, None))


def _rate(errors: int, n: int) -> float | None:
    return errors / n if n else None


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (type 7) of already sorted values."""
    if not sorted_values:
        raise ValueError("empty sample")
    pos = (len(sorted_values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _block(records: Sequence[TraceRecord]) -> dict[str, Any]:
    assessable = [r for r in records if r.y is not None]
    errors = sum(1 for r in assessable if r.y == 1)
    return {
        "n": len(records),
        "n_assessable": len(assessable),
        "errors": errors,
        "observed_error_rate": _rate(errors, len(assessable)),
        "expected_error_rate": (
            sum(1.0 - r.p_correct for r in records) / len(records) if records else None
        ),
        "intended_error_rate": (
            sum(1 for r in records if not r.intended_correct) / len(records) if records else None
        ),
    }


def error_prevalence(trace: Sequence[TraceRecord]) -> dict[str, Any]:
    """Overall prevalence plus agreement between intended and corrected outcomes."""
    out = _block(trace)
    assessable = [r for r in trace if r.y is not None]
    agree = sum(1 for r in assessable if (r.y == 0) == r.intended_correct)
    out["not_assessable"] = len(trace) - len(assessable)
    out["intended_observed_agreement"] = _rate(agree, len(assessable))
    out["intended_error_rendered_correct"] = sum(
        1 for r in assessable if not r.intended_correct and r.y == 0
    )
    out["intended_correct_rendered_error"] = sum(
        1 for r in assessable if r.intended_correct and r.y == 1
    )
    return out


def learning_progression(
    trace: Sequence[TraceRecord], window_days: int = 10
) -> list[dict[str, Any]]:
    """Error rates by consecutive windows of simulated days."""
    if window_days < 1:
        raise ValueError("window must be positive")
    if not trace:
        return []
    last = max(r.day for r in trace)
    rows = []
    for start in range(1, last + 1, window_days):
        end = min(start + window_days - 1, last)
        block = [r for r in trace if start <= r.day <= end]
        rows.append(
            {
                "days": f"{start}-{end}",
                **_block(block),
                "mean_recall": (sum(r.recall_target for r in block) / len(block))
                if block
                else None,
            }
        )
    return rows


def retention_after_gaps(
    trace: Sequence[TraceRecord],
    bins: Sequence[tuple[int, int | None]] = DEFAULT_GAP_BINS,
) -> list[dict[str, Any]]:
    """Error rates by days since the target subject was last practised (first exposures apart)."""
    rows: list[dict[str, Any]] = [
        {"gap": "first_exposure", **_block([r for r in trace if r.first_exposure])}
    ]
    later = [r for r in trace if not r.first_exposure]
    for lo, hi in bins:
        block = [r for r in later if r.gap_days >= lo and (hi is None or r.gap_days <= hi)]
        label = f"{lo}+" if hi is None else (str(lo) if lo == hi else f"{lo}-{hi}")
        rows.append(
            {
                "gap": label,
                **_block(block),
                "mean_recall": (sum(r.recall_target for r in block) / len(block))
                if block
                else None,
            }
        )
    return rows


def duration_summary(trace: Sequence[TraceRecord]) -> dict[str, Any]:
    """Distribution of SIMULATED durations, overall and by mastery descriptor."""
    values = sorted(r.duration_s for r in trace)
    if not values:
        return {"n": 0, "duration_kind": "SIMULATED"}
    by_descriptor: dict[str, float] = {}
    for d in sorted({r.descriptor for r in trace}):
        by_descriptor[d] = median(r.duration_s for r in trace if r.descriptor == d)
    return {
        "n": len(values),
        "duration_kind": "SIMULATED",
        "min": values[0],
        "p25": _quantile(values, 0.25),
        "median": _quantile(values, 0.5),
        "p75": _quantile(values, 0.75),
        "p95": _quantile(values, 0.95),
        "max": values[-1],
        "mean": sum(values) / len(values),
        "median_by_descriptor": by_descriptor,
    }


def summarize_trajectory(trace: Sequence[TraceRecord]) -> dict[str, Any]:
    return {
        "prevalence": error_prevalence(trace),
        "progression": learning_progression(trace),
        "retention_after_gaps": retention_after_gaps(trace),
        "durations": duration_summary(trace),
    }


def profile_contrast(
    summaries: Mapping[str, Mapping[str, Any]], regular: str = "A", forgetting: str = "D"
) -> dict[str, Any]:
    """Intended-behaviour checks between the regular (A) and high-forgetting (D) summaries.

    Returns each check with the compared quantities; ``None`` when a quantity is undefined.
    The gap-penalty check compares error after a 1-day gap with error after gaps of 4+ days,
    both on the model-expected error (``1 - p_correct``, low variance: the intended behaviour)
    and on the observed corrected outcomes (``ok_observed``).
    """
    short, long = ("1",), ("4-7", "8-14", "15+")

    def gap_rate(
        summary: Mapping[str, Any], labels: tuple[str, ...], expected: bool
    ) -> float | None:
        rows = [r for r in summary["retention_after_gaps"] if r["gap"] in labels and r["n"]]
        if expected:
            n = sum(r["n"] for r in rows)
            return sum(r["expected_error_rate"] * r["n"] for r in rows) / n if n else None
        return _rate(sum(r["errors"] for r in rows), sum(r["n_assessable"] for r in rows))

    def penalty(summary: Mapping[str, Any], expected: bool) -> float | None:
        lo, hi = gap_rate(summary, short, expected), gap_rate(summary, long, expected)
        return None if lo is None or hi is None else hi - lo

    def first_last(summary: Mapping[str, Any]) -> tuple[float | None, float | None]:
        prog = summary["progression"]
        return prog[0]["observed_error_rate"], prog[-1]["observed_error_rate"]

    a, d = summaries[regular], summaries[forgetting]
    a_first, a_last = first_last(a)
    d_first, d_last = first_last(d)

    def lt(x: float | None, y: float | None) -> bool | None:
        return None if x is None or y is None else x < y

    return {
        "regular_improves": {"first": a_first, "last": a_last, "ok": lt(a_last, a_first)},
        "forgetting_gap_penalty_larger": {
            "regular_expected": penalty(a, True),
            "forgetting_expected": penalty(d, True),
            "regular_observed": penalty(a, False),
            "forgetting_observed": penalty(d, False),
            "ok": lt(penalty(a, True), penalty(d, True)),
            "ok_observed": lt(penalty(a, False), penalty(d, False)),
        },
        "forgetting_worse_overall": {
            "regular": a["prevalence"]["observed_error_rate"],
            "forgetting": d["prevalence"]["observed_error_rate"],
            "ok": lt(
                a["prevalence"]["observed_error_rate"], d["prevalence"]["observed_error_rate"]
            ),
        },
        "forgetting_first_vs_last": {"first": d_first, "last": d_last},
    }
