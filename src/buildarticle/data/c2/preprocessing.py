"""Train-only global parameters of C2: alpha priors and numeric fallbacks for unavailable T/V.

These are the only quantities in C2 that are fitted on more than one history. They are fitted
exclusively on PROJECT_TRAIN P30 primary observations / feature rows and frozen in the store's
``preprocessing`` table. They never change a factual feature value.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any


@dataclass(frozen=True, slots=True)
class PriorTotals:
    """Error and outcome totals of the PROJECT_TRAIN P30 primary population."""

    errors: int
    outcomes: int

    def global_prior(self) -> float:
        """``pi_train = E / N`` (the C1-approved prior)."""
        if self.outcomes <= 0 or not 0 <= self.errors <= self.outcomes:
            raise ValueError("invalid prior totals")
        return float(Fraction(self.errors, self.outcomes))

    def loso_prior(self, student_errors: int, student_outcomes: int) -> float:
        """``pi_-u = (E - E_u) / (N - N_u)``: independent of every outcome of student ``u``."""
        if not 0 <= student_errors <= student_outcomes <= self.outcomes:
            raise ValueError("invalid student totals")
        if student_errors > self.errors:
            raise ValueError("student errors exceed population errors")
        rest = self.outcomes - student_outcomes
        if rest <= 0:
            raise ValueError("leave-one-student-out prior needs other students")
        return float(Fraction(self.errors - student_errors, rest))


@dataclass(frozen=True, slots=True)
class CentralFit:
    statistic: str
    n: int
    value: float

    @property
    def mean(self) -> float:
        """Fill value used by the projection (named for the SQL binding)."""
        return self.value

    def document(self) -> dict[str, Any]:
        return {
            "statistic": self.statistic,
            "n_fit_values": self.n,
            "fill_value": self.value,
            "fit_population": "PROJECT_TRAIN P30 supervised feature rows with an available value",
        }


def fit_mean(values: Sequence[float]) -> CentralFit:
    """Correctly rounded mean (``math.fsum``), independent of input order."""
    if not values or not all(math.isfinite(v) for v in values):
        raise ValueError("mean imputation needs at least one finite value")
    return CentralFit("mean", len(values), math.fsum(values) / len(values))


def fit_median(values: Sequence[float]) -> CentralFit:
    if not values or not all(math.isfinite(v) for v in values):
        raise ValueError("median imputation needs at least one finite value")
    return CentralFit("median", len(values), float(statistics.median(values)))
