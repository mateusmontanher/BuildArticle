"""C1 final contract of the classical error-risk function P (frozen 29 Nov 2026, ADR-0023).

The active feature vector of P is ``X_P = [alpha, E*, V, T]`` in exactly this order. The lesson
variation R (``alpha_after_lesson - alpha_before_lesson``) is REMOVED from the active
architecture: under the approved C1-C rule 0 of 1,291,189 Policy B training P30 positions can
compute it (data/reports/c1_r_availability_audit_20261129.md). R stays documented as a possible
future extension conditional on logs with certified pedagogical lesson boundaries; no substitute
is defined.

This module is the single machine-readable source of the contract. It computes nothing on real
histories: it only states the rules that a future (C2+) state builder must implement. The
historical C0.5 smoke implementation (``buildarticle.data.micro_pilot_ml``) still returns five
values including a session-proxy R; it is a frozen historical artifact cited by line in G5.2-R
audits, not an active component, and must not be reused for P.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Final

CONTRACT_VERSION: Final = "c1-p-contract-v1"
FROZEN_ON: Final = "2026-11-29"

P_FEATURES: Final[tuple[str, ...]] = ("alpha", "e_star", "v", "t")
"""Canonical names and order of the active P feature vector."""

P_FEATURE_SYMBOLS: Final[tuple[str, ...]] = ("alpha", "E*", "V", "T")
"""Specification symbols, aligned index by index with :data:`P_FEATURES`."""

REMOVED_FEATURES: Final[tuple[str, ...]] = ("r",)
"""Feature names that were part of the historical five-feature vector and are now removed."""


@dataclass(frozen=True)
class FeatureRule:
    name: str
    symbol: str
    definition: str
    updated_by: str
    cold_start: str
    unavailable: str


@dataclass(frozen=True)
class GateDecision:
    gate: str
    topic: str
    status: str
    rule: str


@dataclass(frozen=True)
class RemovedFeature:
    name: str
    symbol: str
    historical_definition: str
    status: str
    evidence: str
    reintroduction_condition: str


FEATURE_RULES: Final[tuple[FeatureRule, ...]] = (
    FeatureRule(
        name="alpha",
        symbol="alpha",
        definition=(
            "alpha = (errors + m * pi_train) / (outcomes + m), m = 5 (initial, "
            "tunable_hyperparameters.classical.prior_strength_m); pi_train is estimated on the "
            "authorized project-train primary outcomes only; outcomes = 0 gives pi_train. "
            "Primary label coding: 1 = error, 0 = correct."
        ),
        updated_by="observed primary outcome of the subject (P30, G6.8 primary mask), after the "
        "exact-time batch closes",
        cold_start="pi_train with outcome counter 0 exposed",
        unavailable="never unavailable (prior)",
    ),
    FeatureRule(
        name="e_star",
        symbol="E*",
        definition=(
            "E* = 1 - 2^(-dt / h), dt in exact source days since the latest confirmed prior "
            "exposure of the subject, h = 7 days initial "
            "(tunable_hyperparameters.classical.half_life_days)"
        ),
        updated_by="confirmed P30 exposure (C1-B), with or without observed outcome, after the "
        "batch closes",
        cold_start="E* = 0 with a separate no-prior-exposure indicator/counter",
        unavailable="never unavailable (cold-start convention)",
    ),
    FeatureRule(
        name="v",
        symbol="V",
        definition=(
            "Primary: raw alternation rate V = switches / m over identifiable transitions of "
            "observed primary outcomes. n < 2 gives V = 0 with support exposed; n >= 2 and "
            "m = 0 gives V_UNAVAILABLE. A boundary between consecutive exact-time groups counts "
            "only if both groups hold one outcome or external proof of adjacency and precedence "
            "exists. Sensitivity only: V_corrected = V - 2p(1-p), p = errors / n unsmoothed, "
            "same n, m and cold-start convention."
        ),
        updated_by="observed primary outcome of the subject, after the batch closes; tied "
        "outcomes enter n but create no transition with unidentifiable order",
        cold_start="V = 0 when n < 2, with n and m exposed",
        unavailable="V_UNAVAILABLE when n >= 2 and m = 0",
    ),
    FeatureRule(
        name="t",
        symbol="T",
        definition=(
            "T = arithmetic mean of eligible prior attempt durations (seconds) associated with "
            "the subject; one duration per attempt shared, never divided, across sibling "
            "subjects. Negative source values use the approved train mean "
            "14,340,321 / 522,827 s via the C1.1 overlay; originally missing durations stay "
            "null."
        ),
        updated_by="confirmed P30 exposure with verified subject association and a valid or "
        "C1-D-imputed duration, with or without outcome, after the batch closes",
        cold_start="no eligible prior duration: history unavailable, exposed by a separate "
        "indicator; any fallback must be fitted on train only",
        unavailable="T history unavailable without eligible prior duration",
    ),
)

GATES: Final[tuple[GateDecision, ...]] = (
    GateDecision(
        "C1-A",
        "grain",
        "APPROVED",
        "One observation per student x original attempt x eligible subject; history per "
        "student x subject; canonical exercise identity separate from the attempt.",
    ),
    GateDecision(
        "C1-B",
        "exposure versus outcome",
        "APPROVED",
        "Confirmed P30 exposures update E* recency; valid or imputed durations update T when "
        "the subject association is confirmed; without an observed primary outcome alpha and V "
        "are not updated. NP5, abstentions and unobserved states keep provenance.",
    ),
    GateDecision(
        "C1-C",
        "R and lesson boundaries",
        "APPROVED_R_REMOVED",
        "R_UNAVAILABLE without a certified pedagogical boundary; R = 0 reserved to legitimate "
        "cold start. Audit: 0 / 1,291,189 positions computable. R removed from P.",
    ),
    GateDecision(
        "C1-D",
        "duration",
        "APPROVED",
        "Seconds per attempt; negative values replaced by the approved train mean in the "
        "derived overlay only; originally missing durations preserved as null; raw G6.7 values "
        "untouched.",
    ),
    GateDecision(
        "C1-E",
        "ties and atomicity",
        "APPROVED",
        "All attempts of a student at the same exact `days` and all sibling subjects read one "
        "shared pre-batch state; updates apply after the batch closes; tied outcomes are "
        "preserved without creating transitions of unidentifiable order.",
    ),
    GateDecision(
        "C1-F",
        "variability",
        "APPROVED",
        "Raw alternation rate is the primary V; the 2p(1-p) correction is a sensitivity "
        "analysis only.",
    ),
)

REMOVED: Final[tuple[RemovedFeature, ...]] = (
    RemovedFeature(
        name="r",
        symbol="R",
        historical_definition="R = alpha_after_lesson - alpha_before_lesson of the last "
        "comparable completed lesson",
        status="REMOVED_FROM_ACTIVE_ARCHITECTURE",
        evidence="C1-R audit: 0 of 1,291,189 Policy B train P30 positions computable under the "
        "approved rule (all R_UNAVAILABLE_NO_BOUNDARY)",
        reintroduction_condition="only through a new versioned decision with logs that certify "
        "pedagogical lesson boundaries and a new availability audit; no substitute or proxy",
    ),
)


def require_p_features(names: Sequence[str]) -> tuple[str, ...]:
    """Return ``names`` as a tuple if it is exactly the canonical P vector, else raise."""
    given = tuple(names)
    if given != P_FEATURES:
        raise ValueError(f"P feature vector must be exactly {P_FEATURES}, got {given}")
    return given


def contract_document() -> dict[str, object]:
    """Canonical, JSON-serialisable description of the frozen contract."""
    return {
        "version": CONTRACT_VERSION,
        "frozen_on": FROZEN_ON,
        "p_features": list(P_FEATURES),
        "p_feature_symbols": list(P_FEATURE_SYMBOLS),
        "feature_rules": [asdict(rule) for rule in FEATURE_RULES],
        "removed_features": [asdict(item) for item in REMOVED],
        "gates": [asdict(gate) for gate in GATES],
    }


def canonical_json(document: dict[str, object]) -> str:
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def contract_fingerprint() -> str:
    """SHA-256 of the canonical JSON of :func:`contract_document`."""
    return hashlib.sha256(canonical_json(contract_document()).encode("utf-8")).hexdigest()
