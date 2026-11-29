"""Pure feature formulas of the C1 contract (``c1-p-contract-v1``), evaluated on frozen counters.

Every function takes only counters of the admissible causal prefix; none sees the current
attempt. Unavailable values are returned as ``None`` with an explicit status, never as zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from buildarticle.data.c2.contract import AlphaStatus, EStatus, TStatus, VStatus


def alpha(n_errors: int, n_outcomes: int, prior: float, m: float) -> float:
    """Smoothed error rate ``(e + m * prior) / (n + m)``; ``n = 0`` gives the prior."""
    if n_outcomes < 0 or not 0 <= n_errors <= n_outcomes or m <= 0:
        raise ValueError("invalid alpha counters")
    if not 0.0 <= prior <= 1.0:
        raise ValueError("prior outside [0, 1]")
    return (n_errors + m * prior) / (n_outcomes + m)


def alpha_status(n_outcomes: int) -> AlphaStatus:
    return AlphaStatus.COLD_START_PRIOR if n_outcomes == 0 else AlphaStatus.HISTORY


def e_star(delta_days: float | None, h: float) -> float:
    """``1 - 2 ** (-dt / h)``; ``None`` (no prior exposure) gives the C1 convention 0."""
    if h <= 0:
        raise ValueError("half-life must be positive")
    if delta_days is None:
        return 0.0
    if delta_days < 0:
        raise ValueError("negative elapsed time is an integrity violation")
    return 1.0 - float(2.0 ** (-delta_days / h))


def e_status(n_exposures: int) -> EStatus:
    return EStatus.FIRST_EXPOSURE if n_exposures == 0 else EStatus.PRIOR_EXPOSURE


def v_raw(
    n_outcomes: int, n_valid_transitions: int, n_alternations: int
) -> tuple[float | None, VStatus]:
    """Raw alternation rate over identifiable transitions (C1-F)."""
    if not 0 <= n_alternations <= n_valid_transitions or n_valid_transitions > max(
        n_outcomes - 1, 0
    ):
        raise ValueError("invalid V counters")
    if n_outcomes < 2:
        return 0.0, VStatus.COLD_START_N_LT_2
    if n_valid_transitions == 0:
        return None, VStatus.UNAVAILABLE_NO_TRANSITION
    return n_alternations / n_valid_transitions, VStatus.AVAILABLE


def v_corrected(v: float | None, status: VStatus, n_outcomes: int, n_errors: int) -> float | None:
    """Sensitivity estimator ``V - 2p(1-p)``, ``p = errors / n`` unsmoothed (never in X)."""
    if status is VStatus.UNAVAILABLE_NO_TRANSITION or v is None:
        return None
    if status is VStatus.COLD_START_N_LT_2:
        return 0.0
    p = n_errors / n_outcomes
    return v - 2.0 * p * (1.0 - p)


def t_raw(n_response_times: int, sum_response_times: Fraction) -> tuple[float | None, TStatus]:
    """Mean prior attempt duration (seconds); unavailable without an eligible prior duration."""
    if n_response_times < 0 or sum_response_times < 0:
        raise ValueError("invalid T counters")
    if n_response_times == 0:
        return None, TStatus.UNAVAILABLE_NO_PRIOR_DURATION
    return float(sum_response_times / n_response_times), TStatus.AVAILABLE


@dataclass(frozen=True, slots=True)
class FeatureValues:
    alpha: float
    alpha_status: AlphaStatus
    e_star: float
    e_status: EStatus
    v: float | None
    v_status: VStatus
    v_corrected: float | None
    t: float | None
    t_status: TStatus
