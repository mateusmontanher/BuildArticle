"""Aggregate comparison of candidate policies over the same raw event-subject states.

Experimental sensitivity analysis only (G6.2 contract; evaluated in G6.4). All policies
are projected from one preserved set of raw states, so no new inference is needed to
compare them. Output is aggregate: subject identifiers and stratum values appear, event
and student identifiers never do; per-student coverage is reported only as quantiles.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c064.g6.aggregation import EventSubject
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

COMPARISON_VERSION = "g6-policy-sensitivity-v1"
QUANTILES = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)


@dataclass(frozen=True)
class PolicyRow:
    """One aggregated event-subject state plus local grouping attributes.

    ``cluster`` is a local grouping key (e.g. student) used only for coverage quantiles;
    ``strata`` are (dimension, value) pairs such as exercise format or label density.
    """

    subject: EventSubject
    event_has_errors: bool
    cluster: str
    strata: tuple[tuple[str, str], ...] = ()


def _cell() -> Counter[str]:
    return Counter({"error": 0, "correct": 0, "censored": 0})


def _finish(cell: Counter[str]) -> dict[str, Any]:
    observed = cell["error"] + cell["correct"]
    total = observed + cell["censored"]
    return {
        "rows": total,
        "observed": observed,
        "errors": cell["error"],
        "corrects": cell["correct"],
        "censored": cell["censored"],
        "error_rate": cell["error"] / observed if observed else None,
        "coverage": observed / total if total else None,
    }


def _quantiles(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {str(q): ordered[int((len(ordered) - 1) * q)] for q in QUANTILES}


def summarize(
    rows: Iterable[PolicyRow], policies: tuple[Policy, ...] = tuple(Policy)
) -> dict[str, Any]:
    """Project every row under every policy and aggregate rates, coverage and censoring."""
    materialized = list(rows)
    identities = [(r.subject.event_id, r.subject.subject_id) for r in materialized]
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate event-subject row")
    overall: dict[Policy, Counter[str]] = defaultdict(_cell)
    by_subject: dict[Policy, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(_cell))
    by_stratum: dict[Policy, dict[tuple[str, str], Counter[str]]] = defaultdict(
        lambda: defaultdict(_cell)
    )
    by_cluster: dict[Policy, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(_cell))
    censored_states: dict[Policy, Counter[str]] = defaultdict(Counter)
    states: Counter[str] = Counter()
    for row in materialized:
        raw = row.subject
        states[raw.state.value] += 1
        observation = Observation(raw.subject_id, raw.state, raw.assessable)
        for policy in policies:
            value = project(observation, policy, event_has_errors=row.event_has_errors)
            outcome = "censored" if value is None else "error" if value == 1 else "correct"
            if value is None:
                censored_states[policy][raw.state.value] += 1
            overall[policy][outcome] += 1
            by_subject[policy][raw.subject_id][outcome] += 1
            by_cluster[policy][row.cluster][outcome] += 1
            for stratum in row.strata:
                by_stratum[policy][stratum][outcome] += 1
    result: dict[str, Any] = {
        "version": COMPARISON_VERSION,
        "status": "EXPERIMENTAL_SENSITIVITY_NOT_A_POLICY_DECISION",
        "event_subject_rows": len(materialized),
        "raw_states": {s.value: states[s.value] for s in State},
        "policies": {},
    }
    for policy in policies:
        coverage = [
            (c["error"] + c["correct"]) / sum(c.values()) for c in by_cluster[policy].values()
        ]
        strata: dict[str, dict[str, Any]] = defaultdict(dict)
        for (dimension, level), cell in sorted(by_stratum[policy].items()):
            strata[dimension][level] = _finish(cell)
        result["policies"][policy.value] = {
            "overall": _finish(overall[policy]),
            "censored_raw_states": dict(sorted(censored_states[policy].items())),
            "by_subject": {k: _finish(v) for k, v in sorted(by_subject[policy].items())},
            "by_stratum": dict(strata),
            "cluster_coverage_quantiles": _quantiles(coverage),
        }
    return result
