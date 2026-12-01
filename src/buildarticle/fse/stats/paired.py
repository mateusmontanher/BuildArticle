"""Paired macro differences, replica-block bootstrap, and optional exact sign-flip inference.

Design (design_v1.json uncertainty and primary_endpoint; DECISION_LOG D-06):

* A contrast A - B is paired per trajectory: the same trajectory (same agenda, calendar and
  outcomes)
  is scored by both models, so the trajectory difference is ``value_A - value_B``.
* Macro difference: cell mean of the replica differences, then equal weight per cell. Because the
  macro is linear in the trajectory values, it equals ``macro(A) - macro(B)`` when all replicas are
  supported for both models (tested in the S1 and S2 suites).
* Uncertainty: resample whole replica blocks with replacement, applying the same replica draw to
  all cells and both models. This preserves the shared exogenous agenda and calendars.
* Seed: ``derive_seed("bootstrap", replica=1)``. The bootstrap purpose has no replica dependence;
  the
  replica argument is a fixed convention of this package (replica 1), recorded in the report.
  The plan of resampling indices is drawn once per analysis and reused for every contrast, so the
  contrasts share the same resamples (a joint bootstrap over trajectories).
* Optional p-values use an exact two-sided block sign-flip test; it requires a defensible null
  symmetry/exchangeability assumption for independent replica-block contrasts. The design does
  not establish that assumption, so inference is disabled unless explicitly requested.
* Holm step-down over the three primary contrasts (design_v1.json). A primary contrast that is not
  evaluable is kept in the Holm family with p = 1 (conservative; it cannot lower any other adjusted
  p).
* The exploratory contrasts are reported with unadjusted intervals and p-values and no Holm step.

Constants that are not in ``contracts.py`` are defined here; the integrator may move them there.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.stats.records import parse_trajectory_id

BOOTSTRAP_REPLICATES: Final = 10_000
"""design_v1.json: uncertainty.replicates."""

BOOTSTRAP_ALPHA: Final = 0.05
"""Two-sided percentile interval level (95%)."""

HOLM_ALPHA: Final = 0.05
"""Familywise level of the Holm step-down over the primary contrasts."""

BOOTSTRAP_REPLICA_CONVENTION: Final = 1
"""Replica argument passed to ``derive_seed("bootstrap", ...)``; the purpose ignores the replica."""

PRIMARY_CONTRASTS: Final[tuple[tuple[str, str], ...]] = (
    ("P_FULL", "B2"),
    ("P_FULL", "DEEPSEEK_PROB"),
    ("P_FULL", "JEV_V2_1"),
)
PRIMARY_CONTRAST_NAMES: Final[tuple[str, ...]] = (
    "P_minus_B2",
    "P_minus_DEEPSEEK_PROB",
    "P_minus_JEV_V2_1",
)

INTERVAL_NOTE: Final = (
    "With only two independent replica blocks, bootstrap intervals are highly discrete and "
    "may be degenerate; a non-significant contrast is not evidence of equivalence or no effect."
)

EVALUABLE: Final = "EVALUABLE"
NOT_EVALUABLE: Final = "NOT_EVALUABLE"


def bootstrap_seed() -> int:
    """The bootstrap seed of this study (``derive_seed("bootstrap", replica=1)``)."""
    return c.derive_seed("bootstrap", replica=BOOTSTRAP_REPLICA_CONVENTION)


@dataclass(frozen=True, slots=True)
class BootstrapPlan:
    """Identical replica-block indices across cells for each bootstrap replicate."""

    seed: int
    replicates: int
    cells: tuple[str, ...]
    sizes: tuple[int, ...]
    draws: tuple[tuple[tuple[int, ...], ...], ...]


def make_bootstrap_plan(
    cell_sizes: Mapping[str, int],
    *,
    replicates: int = BOOTSTRAP_REPLICATES,
    seed: int | None = None,
) -> BootstrapPlan:
    """Draw one shared resampling plan for all equally sized paired cells.

    Indices come from ``random.Random(seed).random()``, whose stream is guaranteed stable across
    Python versions, so the plan is reproducible without depending on ``randrange`` internals.
    """
    if replicates < 1:
        raise ValueError("replicates must be >= 1")
    if set(cell_sizes) - set(c.CELLS):
        raise ValueError(f"unknown cells {sorted(set(cell_sizes) - set(c.CELLS))}")
    cells = tuple(cell for cell in c.CELLS if cell in cell_sizes)
    sizes = tuple(cell_sizes[cell] for cell in cells)
    if any(n < 1 for n in sizes):
        raise ValueError("every cell needs at least one replica")
    if not sizes or len(set(sizes)) != 1:
        raise ValueError("paired cells must have the same positive number of replica blocks")
    seed_value = bootstrap_seed() if seed is None else seed
    rng = random.Random(seed_value)
    n = sizes[0]
    shared = tuple(
        tuple(min(int(rng.random() * n), n - 1) for _ in range(n)) for _ in range(replicates)
    )
    draws = tuple(shared for _ in sizes)
    return BootstrapPlan(
        seed=seed_value,
        replicates=replicates,
        cells=cells,
        sizes=sizes,
        draws=draws,
    )


def percentile_interval(
    sorted_distribution: Sequence[float], alpha: float = BOOTSTRAP_ALPHA
) -> tuple[float, float]:
    """Percentile interval from a sorted bootstrap distribution.

    Index arithmetic is exact (``Fraction(str(alpha))``): lower = floor(alpha/2 * B),
    upper = ceil((1 - alpha/2) * B) - 1, both clamped to the sample.
    """
    b = len(sorted_distribution)
    if b == 0:
        raise ValueError("empty bootstrap distribution")
    half = Fraction(str(alpha)) / 2
    low = min(max(math.floor(half * b), 0), b - 1)
    high = min(max(math.ceil((1 - half) * b) - 1, 0), b - 1)
    return sorted_distribution[low], sorted_distribution[high]


def exact_block_sign_flip_p(block_differences: Sequence[float]) -> float:
    """Exact two-sided p under independent, null-symmetric replica-block differences.

    This assumption is not established by pairing alone. Refuse impractically large enumerations.
    """
    n = len(block_differences)
    if not 1 <= n <= 20 or any(not math.isfinite(x) for x in block_differences):
        raise ValueError("need 1..20 finite block differences")
    observed = abs(math.fsum(block_differences))
    extreme = sum(
        abs(math.fsum(s * x for s, x in zip(signs, block_differences, strict=True)))
        >= observed - 1e-12
        for signs in product((-1, 1), repeat=n)
    )
    return extreme / (2**n)


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values, returned in the input order.

    Sorted ascending p_(1) <= ... <= p_(m), the adjusted value of rank i (1-based) is
    ``max_{j <= i} min(1, (m - j + 1) * p_(j))``.
    """
    m = len(p_values)
    for p in p_values:
        if not math.isfinite(p) or not 0.0 <= p <= 1.0:
            raise ValueError(f"p-value must be finite in [0, 1], got {p!r}")
    order = sorted(range(m), key=lambda i: (p_values[i], i))
    adjusted = [0.0] * m
    running = 0.0
    for rank, index in enumerate(order):
        candidate = min(1.0, (m - rank) * p_values[index])
        running = max(running, candidate)
        adjusted[index] = running
    return adjusted


@dataclass(frozen=True, slots=True)
class ContrastResult:
    name: str
    minuend: str
    subtrahend: str
    axis: str
    milestone: str
    primary: bool
    status: str
    reason: str | None
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    p_two_sided: float | None
    p_holm: float | None
    holm_rejects: bool | None
    adjusted: bool
    replicas_per_cell: tuple[tuple[str, int], ...]
    replicates: int
    inference_status: str


@dataclass(frozen=True, slots=True)
class _Core:
    status: str
    reason: str | None
    estimate: float | None
    distribution: tuple[float, ...] | None
    block_differences: tuple[float, ...] | None


def _paired_core(
    minuend: Mapping[str, float | None],
    subtrahend: Mapping[str, float | None],
    plan: BootstrapPlan,
    members: Mapping[str, Sequence[str]],
) -> _Core:
    if tuple(sorted(members)) != tuple(sorted(plan.cells)):
        raise ValueError("bootstrap plan cells must match the trajectory membership cells")
    if not plan.draws or any(draws != plan.draws[0] for draws in plan.draws[1:]):
        raise ValueError("bootstrap plan must use the same replica block draws in every cell")
    cell_diffs: list[list[float]] = []
    replica_ids: tuple[int, ...] | None = None
    missing: list[str] = []
    for cell, size in zip(plan.cells, plan.sizes, strict=True):
        ids = list(members[cell])
        if len(ids) != size:
            raise ValueError(f"cell {cell} has {len(ids)} replicas, plan expects {size}")
        parsed = [(parse_trajectory_id(tid), tid) for tid in ids]
        if any(parsed_cell != cell for (parsed_cell, _), _tid in parsed):
            raise ValueError(f"trajectory membership does not match cell {cell}")
        parsed.sort(key=lambda pair: pair[0][1])
        current = tuple(pair[0][1] for pair in parsed)
        if len(set(current)) != len(current) or (
            replica_ids is not None and current != replica_ids
        ):
            raise ValueError("cells must contain identical, unique replica block IDs")
        replica_ids = current
        ids = [tid for _key, tid in parsed]
        diffs: list[float] = []
        for tid in ids:
            a = minuend.get(tid)
            b = subtrahend.get(tid)
            if a is None or b is None:
                missing.append(tid)
            else:
                if not math.isfinite(a) or not math.isfinite(b):
                    raise ValueError(f"non-finite contrast value for {tid}")
                diffs.append(a - b)
        cell_diffs.append(diffs)
    if missing:
        return _Core(
            NOT_EVALUABLE, f"unsupported trajectories: {sorted(missing)}", None, None, None
        )
    cell_means = [math.fsum(d) / len(d) for d in cell_diffs]
    estimate = math.fsum(cell_means) / len(cell_means)
    distribution: list[float] = []
    n_cells = len(cell_diffs)
    for b in range(plan.replicates):
        total = 0.0
        for ci, diffs in enumerate(cell_diffs):
            idx = plan.draws[ci][b]
            total += math.fsum(diffs[i] for i in idx) / len(idx)
        distribution.append(total / n_cells)
    distribution.sort()
    block_differences = tuple(
        math.fsum(d[i] for d in cell_diffs) / n_cells for i in range(len(cell_diffs[0]))
    )
    return _Core(EVALUABLE, None, estimate, tuple(distribution), block_differences)


def _result(
    name: str,
    minuend: str,
    subtrahend: str,
    core: _Core,
    plan: BootstrapPlan,
    *,
    axis: str,
    milestone: str,
    primary: bool,
    assume_sign_symmetry: bool,
) -> ContrastResult:
    ci_low: float | None = None
    ci_high: float | None = None
    p_value: float | None = None
    if core.status == EVALUABLE and core.distribution is not None:
        ci_low, ci_high = percentile_interval(core.distribution)
        if assume_sign_symmetry and core.block_differences is not None:
            p_value = exact_block_sign_flip_p(core.block_differences)
    return ContrastResult(
        name=name,
        minuend=minuend,
        subtrahend=subtrahend,
        axis=axis,
        milestone=milestone,
        primary=primary,
        status=core.status,
        reason=core.reason,
        estimate=core.estimate,
        ci_low=ci_low,
        ci_high=ci_high,
        p_two_sided=p_value,
        p_holm=None,
        holm_rejects=None,
        adjusted=False,
        replicas_per_cell=tuple(zip(plan.cells, plan.sizes, strict=True)),
        replicates=plan.replicates,
        inference_status=(
            "NOT_EVALUABLE"
            if core.status != EVALUABLE
            else "EXACT_SIGN_FLIP_ASSUMPTION_DECLARED"
            if assume_sign_symmetry
            else "NOT_EVALUABLE_NULL_SYMMETRY_UNESTABLISHED"
        ),
    )


def paired_contrast(
    name: str,
    minuend: str,
    subtrahend: str,
    values_by_model: Mapping[str, Mapping[str, float | None]],
    plan: BootstrapPlan,
    members: Mapping[str, Sequence[str]],
    *,
    axis: str,
    milestone: str,
    primary: bool = False,
    assume_sign_symmetry: bool = False,
) -> ContrastResult:
    """Paired macro contrast with a replica-block bootstrap interval.

    Set ``assume_sign_symmetry`` only when the independent-block, null-symmetry assumption is
    justified prospectively; otherwise the point estimate and interval remain descriptive and
    the p-value is unavailable.
    """
    # Validate membership and the shared draw even when a model arm is absent. An absent arm
    # represents an unavailable scientific contrast, not an exceptional analysis failure.
    core = _paired_core(
        values_by_model.get(minuend, {}), values_by_model.get(subtrahend, {}), plan, members
    )
    absent = sorted({model for model in (minuend, subtrahend) if model not in values_by_model})
    if absent:
        core = _Core(NOT_EVALUABLE, f"model arms unavailable: {absent}", None, None, None)
    return _result(
        name,
        minuend,
        subtrahend,
        core,
        plan,
        axis=axis,
        milestone=milestone,
        primary=primary,
        assume_sign_symmetry=assume_sign_symmetry,
    )


def primary_contrasts(
    values_by_model: Mapping[str, Mapping[str, float | None]],
    plan: BootstrapPlan,
    members: Mapping[str, Sequence[str]],
    *,
    axis: str,
    milestone: str,
    alpha: float = HOLM_ALPHA,
    assume_sign_symmetry: bool = False,
) -> list[ContrastResult]:
    """The three primary contrasts; Holm is applied only to available justified p-values."""
    if set(plan.cells) not in (set(c.CELLS), set(c.ACTIVE_CELLS)):
        raise ValueError("primary macro comparisons require all cells of a recognized design")
    results = [
        paired_contrast(
            name,
            a,
            b,
            values_by_model,
            plan,
            members,
            axis=axis,
            milestone=milestone,
            primary=True,
            assume_sign_symmetry=assume_sign_symmetry,
        )
        for name, (a, b) in zip(PRIMARY_CONTRAST_NAMES, PRIMARY_CONTRASTS, strict=True)
    ]
    raw = [r.p_two_sided if r.p_two_sided is not None else 1.0 for r in results]
    adjusted = holm_adjust(raw)
    out: list[ContrastResult] = []
    for r, p_adj in zip(results, adjusted, strict=True):
        out.append(
            replace(
                r,
                p_holm=p_adj if r.p_two_sided is not None else None,
                holm_rejects=(p_adj <= alpha) if r.p_two_sided is not None else None,
                adjusted=r.p_two_sided is not None,
            )
        )
    return out


def primary_report(
    results: Sequence[ContrastResult], plan: BootstrapPlan, *, alpha: float = HOLM_ALPHA
) -> dict[str, Any]:
    """JSON-ready primary report: contrasts, Holm decisions, seed convention and the width note."""
    return {
        "family": "Holm over the three primary contrasts",
        "holm_alpha": alpha,
        "bootstrap": {
            "method": "percentile bootstrap over paired replica blocks shared across cells",
            "replicates": plan.replicates,
            "seed": plan.seed,
            "seed_derivation": "derive_seed('bootstrap', replica=1); no replica dependence",
            "replicas_per_cell": dict(zip(plan.cells, plan.sizes, strict=True)),
            "interval_level": 1.0 - BOOTSTRAP_ALPHA,
        },
        "note": INTERVAL_NOTE,
        "inference_note": (
            "Exact sign-flip p-values require independent, null-symmetric block differences; "
            "absent that explicit assumption, p-values and Holm decisions are not evaluable."
        ),
        "contrasts": [
            {
                "name": r.name,
                "minuend": r.minuend,
                "subtrahend": r.subtrahend,
                "status": r.status,
                "reason": r.reason,
                "estimate": r.estimate,
                "ci_low": r.ci_low,
                "ci_high": r.ci_high,
                "p_two_sided": r.p_two_sided,
                "inference_status": r.inference_status,
                "p_holm": r.p_holm,
                "holm_rejects": r.holm_rejects,
                "adjusted": r.adjusted,
            }
            for r in results
        ],
    }


def exploratory_contrasts(
    values_by_model: Mapping[str, Mapping[str, float | None]],
    plan: BootstrapPlan,
    members: Mapping[str, Sequence[str]],
    pairs: Sequence[tuple[str, str]],
    *,
    axis: str,
    milestone: str,
) -> list[ContrastResult]:
    """Exploratory contrasts: unadjusted intervals and p-values, no Holm step."""
    return [
        paired_contrast(
            f"{a}_minus_{b}", a, b, values_by_model, plan, members, axis=axis, milestone=milestone
        )
        for a, b in pairs
    ]
