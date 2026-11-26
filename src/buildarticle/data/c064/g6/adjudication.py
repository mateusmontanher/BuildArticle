"""G6.3 independent adjudication: quota-aware plan, exact request accounting, reduction rule.

Pure, deterministic planning code. Nothing here sends a request, reads restricted data or
spends money. It encodes the Gate A v2 proposal:

* Exact accounting that separates every request type: classifier primaries, repeats and
  retries (per model), Jev HTTP requests vs the questions inside one Jev request, blinded
  two-stage adjudication requests per unit (stage 1 payload-only, stage 2 A/B rating),
  MEDIUM-effort escalations and adjudication retries.
* Token / quota / cost projections for the adjudicator at LOW effort (default) and MEDIUM
  effort (exception only), on both routes: Anthropic API (monetary) and a Claude plan
  (weekly quota; harness overhead per request is an assumption to be measured).
* A quota gate with an operational reserve, and a pre-registered two-phase reduction rule
  that keeps known inclusion probabilities and preserves agreement and disagreement cells.

Token figures not measured locally are labelled ASSUMED_PRE_CALIBRATION and must be replaced
by the calibration segment's observed usage before any projection is acted upon.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Any

ADJUDICATION_PROTOCOL_VERSION = "g6.3-adjudication-protocol-v2-PROPOSED"
ADJUDICATOR_MODEL = "claude-opus-5-5"

# Measured locally (data/reports/c064_g6_phase2_payload_sizes.json): minimized payload bytes.
PAYLOAD_BYTES_MEAN_ERROR = 6999
PAYLOAD_BYTES_MEAN_CORRECT = 6529
PAYLOAD_BYTES_MAX = 16195
TOKENS_PER_BYTE_EXPECTED = Fraction(1, 4)
TOKENS_PER_BYTE_WORST = Fraction(7, 20)

# Prices in nano-USD per token (claude-opus-5-5: US$4 / US$20 per MTok; re-verify at approval).
OPUS_INPUT_NANO = 4000
OPUS_OUTPUT_NANO = 20000


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"


MAX_TOKENS = {Effort.LOW: 4096, Effort.MEDIUM: 8192}

# ASSUMED_PRE_CALIBRATION token figures (expected, worst) per request component.
INSTRUCTION_TOKENS = (1200, 1800)  # frozen, concise system instructions (cacheable prefix)
STAGE2_INSTRUCTION_TOKENS = (300, 300)
CLASSIFIER_OUTPUT_TOKENS = (1600, 4000)  # both candidate outputs, normalized, provider-blind
STAGE_OUTPUT_EXPECTED = {
    Effort.LOW: (700, 900),  # (stage 1, stage 2) incl. adaptive thinking at low effort
    Effort.MEDIUM: (1750, 2250),
}
HARNESS_OVERHEAD_TOKENS_ASSUMED = 20000  # Claude plan route only: per subagent request

ESCALATION_CAP = Fraction(15, 100)  # max share of units re-run at MEDIUM; above -> halt
ESCALATION_EXPECTED = Fraction(5, 100)
RETRY_ALLOWANCE = Fraction(1, 10)  # of primary adjudication requests
RETRY_EXPECTED = Fraction(5, 100)
RESERVE_DEFAULT = Fraction(1, 4)  # proposed operational reserve (band 20-30%)

ESCALATION_REASONS = (
    "competing_construction_correspondence",
    "lexical_or_orthographic_ambiguity",
    "multi_error_interaction",
    "definition_boundary_case",
)


class Unit(StrEnum):
    """Adjudication unit types. Each unit = 2 primary requests (stage 1 + stage 2)."""

    CALIBRATION_DEV = "calibration_development"
    CALIBRATION_RETEST = "calibration_test_retest"
    AUDIT_PROBABILITY = "audit_probability"
    AUDIT_DIRECTED = "audit_directed"
    S0_CHANGED = "s0_changed_statistical_assisted"


# Observation family of each unit: never pooled across families.
OBSERVATION_FAMILY = {
    Unit.CALIBRATION_DEV: "adjudicator_calibration_only",
    Unit.CALIBRATION_RETEST: "adjudicator_calibration_only",
    Unit.AUDIT_PROBABILITY: "semantic_only_design_based",
    Unit.AUDIT_DIRECTED: "semantic_only_directed_no_inclusion_probability",
    Unit.S0_CHANGED: "statistical_assisted_separate",
}

DEFAULT_UNITS: dict[Unit, int] = {
    Unit.CALIBRATION_DEV: 20,  # 15 error + 5 correct development probability patterns
    Unit.CALIBRATION_RETEST: 5,  # blind re-adjudication of 5 calibration units
    Unit.AUDIT_PROBABILITY: 240,  # 180 error + 60 correct (all audit probability patterns)
    Unit.AUDIT_DIRECTED: 44,  # upper bound (5 per tag; overlap reduces it)
    Unit.S0_CHANGED: 40,  # upper bound, targeted sample of S0-changed rows
}


@dataclass(frozen=True)
class ClassifierDesign:
    unique_patterns: int = 391
    probability_patterns: int = 320
    directed_patterns_max: int = 71
    repeats_per_model: int = 40
    models: int = 2
    retry_fraction: Fraction = Fraction(1, 10)
    max_attempts_per_key: int = 2

    @property
    def nominal_per_model(self) -> int:
        return self.unique_patterns + self.repeats_per_model

    @property
    def retry_allowance_per_model(self) -> int:
        return math.ceil(self.nominal_per_model * self.retry_fraction)

    @property
    def attempt_cap_per_model(self) -> int:
        return self.nominal_per_model + self.retry_allowance_per_model


def jev_questions(subjects: int, has_error: bool) -> int:
    """Questions inside ONE Jev HTTP request (adapters.jev_request): not separate requests."""
    if subjects < 0:
        raise ValueError("subjects must be >= 0")
    per_subject = 3 if has_error else 2  # assess + state (+ errpos when any token is incorrect)
    flags = 4 if has_error else 2  # 4 event flags, 2 of them error-only
    return per_subject * subjects + flags


def classifier_accounting(design: ClassifierDesign = ClassifierDesign()) -> dict[str, Any]:
    nominal = design.nominal_per_model
    cap = design.attempt_cap_per_model
    return {
        "unique_patterns_upper_bound": design.unique_patterns,
        "probability_patterns": design.probability_patterns,
        "directed_patterns_upper_bound": design.directed_patterns_max,
        "per_model": {
            "primary_inferences": design.unique_patterns,
            "repeat_inferences": design.repeats_per_model,
            "nominal_inferences": nominal,
            "retry_allowance": design.retry_allowance_per_model,
            "attempt_cap": cap,
            "max_attempts_per_key": design.max_attempts_per_key,
        },
        "nominal_inferences_total": nominal * design.models,
        "attempt_cap_total": cap * design.models,
        "binding_rule": (
            "the cap is per model (431 nominal + 44 retries = 475); 950 = 2 x 475. The design "
            "report's global figure 949 = 862 + ceil(10% x 862) is a rounding artefact of the "
            "same allowance and is not a separate limit"
        ),
        "haiku_http_requests": "1 Messages API request per attempt (thinking is internal, not a request)",
        "jev_http_requests": "1 POST /v1/systemone per attempt; questions inside it are not requests",
        "jev_questions_per_request": {
            "error_pattern": "3 x subjects + 4",
            "correct_pattern": "2 x subjects + 2",
            "error_mean_subjects_4_2": float(3 * Fraction(42, 10) + 4),
            "correct_mean_subjects_4_0": jev_questions(4, False),
            "max_error_10_subjects": jev_questions(10, True),
        },
        "adjudication": "counted separately (adjudication_accounting); never part of the 950",
    }


@dataclass(frozen=True)
class RequestTokens:
    input_tokens: int
    output_tokens: int

    def nano_usd(self) -> int:
        return self.input_tokens * OPUS_INPUT_NANO + self.output_tokens * OPUS_OUTPUT_NANO


def unit_requests(effort: Effort, *, worst: bool) -> tuple[RequestTokens, RequestTokens]:
    """(stage 1, stage 2) tokens for one adjudication unit. Stage 2 resends the stage-1 turn."""
    k = 1 if worst else 0
    ratio = TOKENS_PER_BYTE_WORST if worst else TOKENS_PER_BYTE_EXPECTED
    payload_bytes = PAYLOAD_BYTES_MAX if worst else PAYLOAD_BYTES_MEAN_ERROR
    payload = math.ceil(payload_bytes * ratio)
    out1, out2 = (
        (MAX_TOKENS[effort], MAX_TOKENS[effort]) if worst else STAGE_OUTPUT_EXPECTED[effort]
    )
    s1_in = INSTRUCTION_TOKENS[k] + payload
    s2_in = s1_in + out1 + CLASSIFIER_OUTPUT_TOKENS[k] + STAGE2_INSTRUCTION_TOKENS[k]
    return RequestTokens(s1_in, out1), RequestTokens(s2_in, out2)


def _unit_cost(effort: Effort, worst: bool) -> tuple[int, int, int]:
    s1, s2 = unit_requests(effort, worst=worst)
    return (s1.input_tokens + s2.input_tokens, s1.output_tokens + s2.output_tokens,
            s1.nano_usd() + s2.nano_usd())


def adjudication_accounting(units: Mapping[Unit, int] = DEFAULT_UNITS) -> dict[str, Any]:
    if any(n < 0 for n in units.values()):
        raise ValueError("unit counts must be >= 0")
    total_units = sum(units.values())
    primary = 2 * total_units
    esc_cap_units = math.ceil(total_units * ESCALATION_CAP)
    esc_exp_units = math.ceil(total_units * ESCALATION_EXPECTED)
    retry_cap = math.ceil(primary * RETRY_ALLOWANCE)
    retry_exp = math.ceil(primary * RETRY_EXPECTED)

    def scenario(worst: bool) -> dict[str, Any]:
        esc_units = esc_cap_units if worst else esc_exp_units
        retries = retry_cap if worst else retry_exp
        li, lo, lc = _unit_cost(Effort.LOW, worst)
        mi, mo, mc = _unit_cost(Effort.MEDIUM, worst)
        # a retry is charged as the most expensive single request of the scenario
        heavy = max(unit_requests(Effort.MEDIUM if worst else Effort.LOW, worst=worst),
                    key=lambda r: r.nano_usd())
        requests = primary + 2 * esc_units + retries
        input_tokens = total_units * li + esc_units * mi + retries * heavy.input_tokens
        output_tokens = total_units * lo + esc_units * mo + retries * heavy.output_tokens
        nano = total_units * lc + esc_units * mc + retries * heavy.nano_usd()
        return {
            "escalated_units": esc_units,
            "retries": retries,
            "requests": requests,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "api_usd": round(nano / 1e9, 2),
            "plan_route_tokens_incl_harness_overhead": input_tokens + output_tokens
            + requests * HARNESS_OVERHEAD_TOKENS_ASSUMED,
        }

    per_unit = {}
    for effort in Effort:
        for worst in (False, True):
            i, o, c = _unit_cost(effort, worst)
            per_unit[f"{effort.value}_{'worst' if worst else 'expected'}"] = {
                "input_tokens": i, "output_tokens": o, "api_usd": round(c / 1e9, 4)}
    return {
        "units": {u.value: n for u, n in units.items()},
        "observation_family": {u.value: OBSERVATION_FAMILY[u] for u in units},
        "total_units": total_units,
        "primary_requests": primary,
        "request_types": {
            "stage1_blind_payload_only": total_units,
            "stage2_ab_rating": total_units,
            "medium_escalation_requests_cap": 2 * esc_cap_units,
            "retry_allowance": retry_cap,
        },
        "request_upper_bound": primary + 2 * esc_cap_units + retry_cap,
        "per_unit": per_unit,
        "expected": scenario(False),
        "worst_case": scenario(True),
        "label": "ASSUMED_PRE_CALIBRATION (payload sizes measured; other tokens assumed)",
    }


def quota_gate(
    projected_use: float,
    allowance_remaining: float,
    allowance_total: float,
    reserve: Fraction = RESERVE_DEFAULT,
) -> dict[str, Any]:
    """May a segment start? Units are whatever the meter shows (tokens or % of weekly use)."""
    if not Fraction(1, 5) <= reserve <= Fraction(3, 10):
        raise ValueError("reserve must stay within the 20-30% band")
    if min(projected_use, allowance_remaining, allowance_total) < 0:
        raise ValueError("negative quota figures")
    usable = allowance_remaining - float(reserve) * allowance_total
    return {
        "reserve": str(reserve),
        "usable_before_reserve": max(0.0, usable),
        "projected_use": projected_use,
        "decision": "PROCEED" if projected_use <= usable else "STOP_AND_PROPOSE_REDUCTION",
    }


def minimum_probability_units(
    threshold: Fraction = Fraction(5, 100), design_effect: Fraction = Fraction(2), z: float = 1.96
) -> int:
    """Smallest audit probability adjudication sample for the 2x-threshold upper-bound rule.

    Under the pre-registered rule a classifier passes only if the upper 95% bound is <= 2x the
    threshold; with a true rate at the threshold the half-width must be <= the threshold.
    """
    p = float(threshold)
    return math.ceil(float(design_effect) * z * z * p * (1 - p) / (p * p))


@dataclass(frozen=True)
class Cell:
    stratum: str
    agreement: str  # "agree" | "disagree" (classifier subject-set agreement, known pre-adjudication)
    population: int  # phase-1 sampled units in the cell


def reduced_allocation(cells: list[Cell], target: int, minimum_per_cell: int = 2) -> dict[str, Any]:
    """Pre-registered phase-2 (two-phase) subsample of the audit probability adjudication.

    Disagreement cells are taken first (take-all while the target allows), then agreement cells
    at a common rate; every non-empty cell keeps at least min(minimum, N) units so both agreement
    and disagreement remain observed. Phase-2 inclusion probability n/N per cell; the final
    weight is the phase-1 weight times N/n (double-expansion estimator).
    """
    floor = minimum_probability_units()
    total = sum(c.population for c in cells)
    if target >= total:
        n = {(c.stratum, c.agreement): c.population for c in cells}
    else:
        if target < floor:
            raise ValueError(f"target {target} below the defensible floor {floor}")
        n = {(c.stratum, c.agreement): min(minimum_per_cell, c.population) for c in cells}
        left = target - sum(n.values())
        if left < 0:
            raise ValueError("target cannot cover the per-cell minimum")
        for c in sorted((c for c in cells if c.agreement == "disagree"), key=lambda c: c.stratum):
            extra = min(c.population - n[(c.stratum, c.agreement)], left)
            n[(c.stratum, c.agreement)] += extra
            left -= extra
        agree = [c for c in cells if c.agreement == "agree"]
        room = {(c.stratum, c.agreement): c.population - n[(c.stratum, c.agreement)] for c in agree}
        pool = sum(room.values())
        if pool and left:
            shares = {k: Fraction(v * left, pool) for k, v in room.items()}
            base = {k: math.floor(s) for k, s in shares.items()}
            rest = left - sum(base.values())
            order = sorted(shares, key=lambda k: (-(shares[k] - base[k]), k))
            for k in order[:rest]:
                base[k] += 1
            for k, v in base.items():
                n[k] += v
    alloc = []
    for c in cells:
        k = (c.stratum, c.agreement)
        alloc.append({
            "stratum": c.stratum, "agreement": c.agreement, "population": c.population,
            "n": n[k], "phase2_inclusion_probability": str(Fraction(n[k], c.population))
            if c.population else None,
        })
    return {"target": min(target, total), "floor": floor, "cells": alloc,
            "selected": sum(a["n"] for a in alloc)}


def checkpoint_key(protocol_fingerprint: str, unit_id: str, stage: int, effort: Effort,
                   attempt: int) -> str:
    """Idempotency key for one adjudication request; a key with a success row is never resent."""
    if stage not in (1, 2) or attempt not in (1, 2):
        raise ValueError("stage and attempt must be 1 or 2")
    raw = f"{protocol_fingerprint}|{unit_id}|{stage}|{effort.value}|{attempt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
