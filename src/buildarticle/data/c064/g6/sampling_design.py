"""G6 Phase II sampling-design PROPOSAL generator; nothing is drawn, frozen or sent.

Inputs are aggregate stratum sizes only (patterns and events per stratum); this module has
no access to pattern identifiers and never calls :func:`pilot.sample`. It proposes how many
probability patterns to request per (split, stratum) for the existing sampler, which first
splits patterns by seeded hash with audit fraction ``f`` and then draws an equal-probability
sample within each split and stratum.

Allocation rule (per family and split): ``n_h`` proportional to ``sqrt(events_h)``, with a
floor of ``min(minimum, N_h)`` and a cap of ``N_h``; integers by largest remainder with the
stratum name as deterministic tie-break. Because the split is random, the stratum population
inside a split is only known in expectation (``N_h * f`` or ``N_h * (1 - f)``); expected
inclusion probabilities and design weights are reported on that basis and every stratum whose
request exceeds its expected split population is flagged (the realized split counts must be
checked before drawing, since :func:`pilot.sample` refuses oversize requests).

Directed diagnostic records carry no inclusion probability and are only an upper bound on
additional unique patterns (they may overlap probability records and each other).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

DESIGN_VERSION = "g6-phase2-sampling-design-proposal-v1"
STATUS = "PROPOSAL_NOT_FROZEN_NO_SAMPLE_DRAWN"
Z95 = 1.96
SPLITS = ("audit", "development")
DIGITS = 6


@dataclass(frozen=True, slots=True)
class StratumSize:
    patterns: int
    events: int

    def __post_init__(self) -> None:
        if self.patterns < 0 or self.events < 0:
            raise ValueError("stratum sizes must be non-negative")
        if self.events < self.patterns:
            raise ValueError("every pattern represents at least one event")


@dataclass(frozen=True, slots=True)
class FamilyTargets:
    audit_n: int
    development_n: int
    audit_min: int = 4
    development_min: int = 2

    def __post_init__(self) -> None:
        if min(self.audit_n, self.development_n, self.audit_min, self.development_min) < 0:
            raise ValueError("sample targets must be non-negative")


@dataclass(frozen=True, slots=True)
class DesignParameters:
    """Proposed planning parameters; none of them is an approved or frozen value."""

    audit_fraction: Fraction = Fraction(1, 2)
    error: FamilyTargets = field(default_factory=lambda: FamilyTargets(180, 60))
    correct: FamilyTargets = field(default_factory=lambda: FamilyTargets(60, 20))
    directed_audit_limit: int = 5
    directed_development_limit: int = 3
    repeat_error_patterns: int = 20
    repeat_correct_patterns: int = 20
    models: int = 2
    retry_fraction: Fraction = Fraction(1, 10)
    adjudication_fraction: Fraction = Fraction(1, 4)

    def __post_init__(self) -> None:
        if not 0 < self.audit_fraction < 1:
            raise ValueError("audit fraction must lie strictly between 0 and 1")
        if min(self.directed_audit_limit, self.directed_development_limit,
               self.repeat_error_patterns, self.repeat_correct_patterns) < 0:
            raise ValueError("limits must be non-negative")
        if self.models < 1:
            raise ValueError("at least one model is required")
        if not 0 <= self.retry_fraction <= 1 or not 0 <= self.adjudication_fraction <= 1:
            raise ValueError("fractions must lie in [0, 1]")

    def share(self, split: str) -> Fraction:
        if split == "audit":
            return self.audit_fraction
        if split == "development":
            return 1 - self.audit_fraction
        raise ValueError("unknown split")

    def as_dict(self) -> dict[str, Any]:
        return {
            "audit_fraction": str(self.audit_fraction),
            "error": _targets(self.error),
            "correct": _targets(self.correct),
            "directed_audit_limit_per_tag": self.directed_audit_limit,
            "directed_development_limit_per_tag": self.directed_development_limit,
            "repeat_error_patterns_per_model": self.repeat_error_patterns,
            "repeat_correct_patterns_per_model": self.repeat_correct_patterns,
            "models": self.models,
            "retry_fraction": str(self.retry_fraction),
            "adjudication_fraction": str(self.adjudication_fraction),
            "status": "PROPOSED_PARAMETERS_NOT_APPROVED",
        }


def _targets(t: FamilyTargets) -> dict[str, int]:
    return {"audit_n": t.audit_n, "development_n": t.development_n,
            "audit_min": t.audit_min, "development_min": t.development_min}


def _round(x: float) -> float:
    return round(x, DIGITS)


def allocate(sizes: Mapping[str, StratumSize], total: int, minimum: int) -> dict[str, int]:
    """Integer sqrt(events) allocation with floor min(minimum, N_h) and cap N_h.

    ``total`` is reduced to the overall population when it exceeds it. Empty strata get 0.
    Raises when the floors alone exceed ``total``.
    """
    if total < 0 or minimum < 0:
        raise ValueError("total and minimum must be non-negative")
    live = {h: s for h, s in sizes.items() if s.patterns > 0}
    total = min(total, sum(s.patterns for s in live.values()))
    floors = {h: min(minimum, s.patterns) for h, s in live.items()}
    if sum(floors.values()) > total:
        raise ValueError("stratum minimums exceed the requested total")
    weights = {h: math.sqrt(s.events) for h, s in live.items()}
    fixed: dict[str, int] = {}
    targets: dict[str, float] = {}
    while True:
        free = sorted(h for h in live if h not in fixed)
        if not free:
            targets = {}
            break
        budget = total - sum(fixed.values())
        mass = math.fsum(weights[h] for h in free)
        targets = {h: budget * weights[h] / mass for h in free}
        high = [h for h in free if targets[h] > live[h].patterns]
        if high:
            fixed.update({h: live[h].patterns for h in high})
            continue
        low = [h for h in free if targets[h] < floors[h]]
        if low:
            fixed.update({h: floors[h] for h in low})
            continue
        break
    result = {h: fixed.get(h, 0) for h in live}
    result.update({h: math.floor(t) for h, t in targets.items()})
    leftover = total - sum(result.values())
    order = sorted(targets, key=lambda h: (-(targets[h] - math.floor(targets[h])), h))
    while leftover > 0:
        eligible = [h for h in order if result[h] < live[h].patterns]
        if not eligible:
            raise ValueError("allocation cannot reach the requested total")
        for h in eligible[:leftover]:
            result[h] += 1
        leftover = total - sum(result.values())
    if leftover < 0 or any(result[h] < floors[h] or result[h] > live[h].patterns for h in live):
        raise ValueError("allocation violated its floors or caps")
    return {h: result.get(h, 0) for h in sorted(sizes)}


def proportion_half_width(n: int, population: int, p: float, z: float = Z95) -> float:
    """95% normal-approximation half-width of an SRSWOR proportion, with FPC (N-n)/(N-1)."""
    if not 0 < n <= population or not 0 <= p <= 1:
        raise ValueError("invalid sample, population or proportion")
    fpc = (population - n) / (population - 1) if population > 1 else 0.0
    return z * math.sqrt(fpc * p * (1 - p) / n)


def stratified_half_width(
    cells: Mapping[str, tuple[int, int]], p: float, z: float = Z95
) -> float:
    """Half-width for the stratified pattern-level proportion; cells map to (N_h, n_h).

    Uses W_h = N_h / N and the stratum SRSWOR variance with FPC; ``p`` is assumed in every
    stratum (p = 0.5 is the maximum-variance planning value).
    """
    population = sum(n_pop for n_pop, _ in cells.values())
    if population <= 0:
        raise ValueError("empty population")
    variance = 0.0
    for n_pop, n_s in (cells[h] for h in sorted(cells)):
        if n_pop == 0:
            continue
        if n_s <= 0:
            raise ValueError("every non-empty stratum needs a sample for a stratified estimate")
        variance += (n_pop / population) ** 2 * (proportion_half_width(n_s, n_pop, p, 1.0)) ** 2
    return z * math.sqrt(variance)


def _split_row(n: int, population: int, share: Fraction) -> dict[str, Any]:
    expected = population * share
    row: dict[str, Any] = {
        "n": n,
        "expected_split_population": _round(float(expected)),
        "exceeds_expected_split_population": n > expected,
    }
    if n > 0 and population > 0:
        probability = Fraction(n) / expected
        row["expected_inclusion_probability"] = _round(float(probability))
        row["expected_design_weight_within_split"] = _round(float(1 / probability))
        row["population_expansion_weight"] = _round(population / n)
    else:
        row["expected_inclusion_probability"] = None
        row["expected_design_weight_within_split"] = None
        row["population_expansion_weight"] = None
    return row


def _family(
    sizes: Mapping[str, StratumSize], targets: FamilyTargets, params: DesignParameters
) -> dict[str, Any]:
    audit = allocate(sizes, targets.audit_n, targets.audit_min)
    development = allocate(sizes, targets.development_n, targets.development_min)
    rows: dict[str, Any] = {}
    for h in sorted(sizes):
        s = sizes[h]
        rows[h] = {
            "population_patterns": s.patterns,
            "population_events": s.events,
            "audit": _split_row(audit[h], s.patterns, params.share("audit")),
            "development": _split_row(development[h], s.patterns, params.share("development")),
            "audit_plus_development_exceeds_population": audit[h] + development[h] > s.patterns,
        }
    cells = {h: (sizes[h].patterns, audit[h]) for h in sizes if sizes[h].patterns > 0}
    precision: dict[str, Any] = {
        "unit": "pattern",
        "estimand": "stratified proportion over the family's pattern population, audit split",
        "fpc": "(N_h - n_h) / (N_h - 1) relative to the full stratum, since a seeded hash "
        "split followed by SRS within the split is SRS from the stratum",
        "z": Z95,
    }
    for label, p in (("p_0.5", 0.5), ("p_0.1", 0.1)):
        per_stratum = {h: proportion_half_width(n_s, n_pop, p) for h, (n_pop, n_s) in cells.items()}
        worst = min(per_stratum, key=lambda h: (-per_stratum[h], h))
        precision[label] = {
            "overall_stratified_half_width": _round(stratified_half_width(cells, p)),
            "worst_stratum": worst,
            "worst_stratum_half_width": _round(per_stratum[worst]),
        }
    flagged = sorted(
        f"{split}:{h}" for h in rows for split in SPLITS
        if rows[h][split]["exceeds_expected_split_population"]
    )
    return {
        "strata": rows,
        "totals": {"audit": sum(audit.values()), "development": sum(development.values())},
        "audit_precision": precision,
        "flags_exceeds_expected_split_population": flagged,
        "flags_audit_plus_development_exceeds_population": sorted(
            h for h in rows if rows[h]["audit_plus_development_exceeds_population"]
        ),
    }


def _directed(tags: Mapping[str, int], params: DesignParameters) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for tag in sorted(tags):
        population = tags[tag]
        if population < 0:
            raise ValueError("directed tag sizes must be non-negative")
        entry: dict[str, Any] = {"population_patterns": population}
        for split, limit in (("audit", params.directed_audit_limit),
                             ("development", params.directed_development_limit)):
            expected = population * params.share(split)
            n = min(limit, population)
            entry[split] = {
                "limit": n,
                "expected_split_population": _round(float(expected)),
                "exceeds_expected_split_population": n > expected,
                "inclusion_probability": "NOT_ASSERTED_DIRECTED",
            }
        rows[tag] = entry
    return {
        "tags": rows,
        "totals": {split: sum(rows[t][split]["limit"] for t in rows) for split in SPLITS},
        "flags_exceeds_expected_split_population": sorted(
            f"{split}:{t}" for t in rows for split in SPLITS
            if rows[t][split]["exceeds_expected_split_population"]
        ),
        "note": "directed records are diagnostic, may overlap probability records and each "
        "other, and never enter weighted estimates",
    }


def proposal(
    error_strata: Mapping[str, StratumSize],
    correct_strata: Mapping[str, StratumSize],
    directed_tags: Mapping[str, int],
    params: DesignParameters | None = None,
) -> dict[str, Any]:
    """Deterministic allocation proposal; aggregate sizes in, sizes per (split, stratum) out."""
    params = params or DesignParameters()
    if not error_strata or not correct_strata:
        raise ValueError("error and fully-correct strata are both required")
    error = _family(error_strata, params.error, params)
    correct = _family(correct_strata, params.correct, params)
    directed = _directed(directed_tags, params)
    probability_sizes = {
        f"{split}|{family}|{h}": rows["strata"][h][split]["n"]
        for family, rows in (("error", error), ("correct", correct))
        for h in rows["strata"] for split in SPLITS
    }
    return {
        "schema": DESIGN_VERSION,
        "status": STATUS,
        "parameters": params.as_dict(),
        "allocation_rule": "n_h proportional to sqrt(events_h); floor min(minimum, N_h); cap "
        "N_h; largest remainder, ties by stratum name",
        "error": error,
        "correct": correct,
        "directed": directed,
        "probability_sizes": dict(sorted(probability_sizes.items())),
        "totals": {
            "error_audit": error["totals"]["audit"],
            "error_development": error["totals"]["development"],
            "correct_audit": correct["totals"]["audit"],
            "correct_development": correct["totals"]["development"],
            "directed_audit": directed["totals"]["audit"],
            "directed_development": directed["totals"]["development"],
        },
        "caveat": "expected split populations are expectations; realized split counts from "
        "the frozen seed must be checked and flagged strata resolved before any draw",
    }


def expected_inference_volume(
    design: Mapping[str, Any], params: DesignParameters | None = None
) -> dict[str, Any]:
    """Unique patterns, per-model inferences incl. repeats, retries and adjudication counts."""
    params = params or DesignParameters()
    t = {k: int(v) for k, v in design["totals"].items()}
    if params.repeat_error_patterns > t["error_audit"] or (
        params.repeat_correct_patterns > t["correct_audit"]
    ):
        raise ValueError("repeat subset must come from the audit probability sample")
    probability = t["error_audit"] + t["error_development"] + t["correct_audit"] + (
        t["correct_development"]
    )
    directed = t["directed_audit"] + t["directed_development"]
    unique_upper = probability + directed
    repeats = params.repeat_error_patterns + params.repeat_correct_patterns
    per_model = unique_upper + repeats
    total = per_model * params.models
    retries = math.ceil(total * params.retry_fraction)
    audit_probability = t["error_audit"] + t["correct_audit"]
    return {
        "unique_probability_patterns": probability,
        "directed_patterns_upper_bound": directed,
        "unique_patterns_upper_bound": unique_upper,
        "repeat_inferences_per_model": repeats,
        "inferences_per_model": per_model,
        "inferences_per_model_without_directed": probability + repeats,
        "models": params.models,
        "model_inferences_total": total,
        "retry_allowance": retries,
        "model_attempts_upper_bound": total + retries,
        "independent_adjudication_planned": math.ceil(
            audit_probability * params.adjudication_fraction
        ),
        "independent_adjudication_upper_bound": audit_probability + t["directed_audit"],
        "note": "directed counts are an upper bound (overlap reduces unique patterns); "
        "adjudication is counted separately from model inferences",
    }
