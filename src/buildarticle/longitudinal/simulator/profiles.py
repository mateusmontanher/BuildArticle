"""Learner-profile configuration of the student simulator (W2).

The configuration file ``configs/longitudinal/profiles_v1.json`` holds exactly two PROPOSED
profiles (``A`` regular learner, ``D`` high-forgetting learner) plus settings shared by both.
Profile parameters are SIMULATOR-PRIVATE: they parameterise the latent-state rules in
``state.py``/``lesson.py`` and must never reach a predictor or the public history.

Loading is strict: unknown or missing keys and out-of-range values raise ``ProfileConfigError``
so a silently edited configuration cannot change the methodology. The ``documentation`` blocks
of the file (grounding, intended ranges, caveats) are carried verbatim and are part of the
fingerprint but are not interpreted by code.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from buildarticle.longitudinal.contracts import fingerprint

PROFILES_VERSION = "lp-profiles-v1"
PROFILES_STATUS = "PROPOSED_NOT_FROZEN"
PROFILES_V2_VERSION = "lp-profiles-v2"
PROFILES_V2_FROZEN_STATUS = "FROZEN_LP2_V2"
ALLOWED_VERSION_STATUS: frozenset[tuple[str, str]] = frozenset(
    {
        (PROFILES_VERSION, PROFILES_STATUS),
        (PROFILES_V2_VERSION, PROFILES_STATUS),
        (PROFILES_V2_VERSION, PROFILES_V2_FROZEN_STATUS),
    }
)
EXPECTED_PROFILE_IDS: tuple[str, ...] = ("A", "D")
DEFAULT_PROFILES_PATH = (
    Path(__file__).resolve().parents[4] / "configs" / "longitudinal" / "profiles_v1.json"
)

SteeringMode = Literal["DESCRIPTOR", "INTENDED_OUTCOME"]
MemoryMode = Literal["NONE", "LAST_LESSON_SUMMARY"]
STEERING_MODES: tuple[SteeringMode, ...] = ("DESCRIPTOR", "INTENDED_OUTCOME")
MEMORY_MODES: tuple[MemoryMode, ...] = ("NONE", "LAST_LESSON_SUMMARY")


class ProfileConfigError(ValueError):
    """The profile configuration is malformed or outside the documented ranges."""


# --------------------------------------------------------------------------------------------
# Typed configuration
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InitialMastery:
    """Per-subject initial mastery: ``logit(m0_s) = logit(mean) + subject_sd_logit * z_s``."""

    mean: float
    subject_sd_logit: float
    min: float
    max: float


@dataclass(frozen=True, slots=True)
class Learning:
    """Post-lesson gains ``r <- r + w * gain * (1 - r)`` from CORRECTED outcomes."""

    gain_correct: float
    gain_error_with_feedback: float
    gain_error_without_feedback: float
    gain_not_assessable: float
    consolidation_rate: float
    """Share of the gap ``(recall - floor)`` that a successful retrieval makes permanent."""


@dataclass(frozen=True, slots=True)
class Retention:
    """Exponential forgetting of the labile part of mastery with an adaptive half-life."""

    initial_half_life_days: float
    subject_sd_log_half_life: float
    stability_growth_on_success: float
    """Multiplicative half-life growth after a successful retrieval at full spacing (R = 0)."""
    massed_growth_share: float
    """Share of that growth obtained when recall had not decayed at all (R = 1)."""
    lapse_factor_on_error: float
    """Half-life multiplier after an error (< 1: lapses shorten retention)."""
    min_half_life_days: float
    max_half_life_days: float


@dataclass(frozen=True, slots=True)
class Volatility:
    """Gaussian logit-scale noise: one shared draw per day, one per exercise."""

    day_sd_logit: float
    item_sd_logit: float


@dataclass(frozen=True, slots=True)
class DurationModel:
    """Lognormal SIMULATED duration, sampled by code (never by the language model).

    ``log T = log(median_s_at_reference) + prompt_length_elasticity * log(chars / reference)
    + weak_mastery_log_slope * (1 - p_correct) + day_log_sd * z_day + log_sd * z_item``,
    clipped to ``[min_s, max_s]`` and rounded to 0.1 s.
    """

    median_s_at_reference: float
    reference_prompt_chars: float
    prompt_length_elasticity: float
    weak_mastery_log_slope: float
    log_sd: float
    day_log_sd: float
    min_s: float
    max_s: float


@dataclass(frozen=True, slots=True)
class Profile:
    profile_id: str
    label: str
    persona_text: str
    initial_mastery: InitialMastery
    learning: Learning
    retention: Retention
    volatility: Volatility
    duration: DurationModel


@dataclass(frozen=True, slots=True)
class DescriptorBands:
    """Lower ``p_correct`` thresholds of the qualitative mastery descriptors."""

    solid: float
    partial: float
    fragile: float

    def describe(self, p_correct: float) -> str:
        if p_correct >= self.solid:
            return "solid"
        if p_correct >= self.partial:
            return "partial"
        if p_correct >= self.fragile:
            return "fragile"
        return "mostly-forgotten"


@dataclass(frozen=True, slots=True)
class SharedSettings:
    steering_mode: SteeringMode
    longitudinal_memory: MemoryMode
    feedback_on_error: bool
    co_tag_update_weight: float
    co_tag_risk_weight: float
    length_logit_slope: float
    item_difficulty_sd_logit: float
    """Persistent per-exercise difficulty, keyed on ``exercise_id`` only (same for A and D)."""
    reference_prompt_words: float
    p_correct_min: float
    p_correct_max: float
    descriptor_bands: DescriptorBands


@dataclass(frozen=True, slots=True)
class ProfileSet:
    version: str
    status: str
    shared: SharedSettings
    profiles: Mapping[str, Profile]
    document: Mapping[str, Any]
    fingerprint: str

    def profile(self, profile_id: str) -> Profile:
        try:
            return self.profiles[profile_id]
        except KeyError as exc:
            raise ProfileConfigError(f"unknown profile {profile_id!r}") from exc


# --------------------------------------------------------------------------------------------
# Strict parsing helpers
# --------------------------------------------------------------------------------------------


def _obj(value: object, where: str, keys: tuple[str, ...]) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ProfileConfigError(f"{where}: expected an object")
    missing = [k for k in keys if k not in value]
    extra = sorted(set(value) - set(keys))
    if missing or extra:
        raise ProfileConfigError(f"{where}: missing {missing} extra {extra}")
    return value


def _num(m: Mapping[str, Any], key: str, where: str, lo: float, hi: float) -> float:
    value = m[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ProfileConfigError(f"{where}.{key}: expected a number")
    out = float(value)
    if not (math.isfinite(out) and lo <= out <= hi):
        raise ProfileConfigError(f"{where}.{key}={out} outside [{lo}, {hi}]")
    return out


def _str(m: Mapping[str, Any], key: str, where: str) -> str:
    value = m[key]
    if not isinstance(value, str) or not value.strip():
        raise ProfileConfigError(f"{where}.{key}: expected a non-empty string")
    return value


def _parse_profile(pid: str, raw: object) -> Profile:
    w = f"profiles.{pid}"
    m = _obj(
        raw,
        w,
        (
            "label",
            "persona_text",
            "initial_mastery",
            "learning",
            "retention",
            "volatility",
            "duration",
            "documentation",
        ),
    )
    im = _obj(
        m["initial_mastery"], f"{w}.initial_mastery", ("mean", "subject_sd_logit", "min", "max")
    )
    initial = InitialMastery(
        mean=_num(im, "mean", f"{w}.initial_mastery", 0.05, 0.95),
        subject_sd_logit=_num(im, "subject_sd_logit", f"{w}.initial_mastery", 0.0, 2.0),
        min=_num(im, "min", f"{w}.initial_mastery", 0.01, 0.99),
        max=_num(im, "max", f"{w}.initial_mastery", 0.01, 0.99),
    )
    if not initial.min < initial.mean < initial.max:
        raise ProfileConfigError(f"{w}.initial_mastery: need min < mean < max")
    lk = (
        "gain_correct",
        "gain_error_with_feedback",
        "gain_error_without_feedback",
        "gain_not_assessable",
        "consolidation_rate",
    )
    lr = _obj(m["learning"], f"{w}.learning", lk)
    learning = Learning(*(_num(lr, k, f"{w}.learning", 0.0, 1.0) for k in lk))
    rt = _obj(
        m["retention"],
        f"{w}.retention",
        (
            "initial_half_life_days",
            "subject_sd_log_half_life",
            "stability_growth_on_success",
            "massed_growth_share",
            "lapse_factor_on_error",
            "min_half_life_days",
            "max_half_life_days",
        ),
    )
    rw = f"{w}.retention"
    retention = Retention(
        initial_half_life_days=_num(rt, "initial_half_life_days", rw, 0.25, 365.0),
        subject_sd_log_half_life=_num(rt, "subject_sd_log_half_life", rw, 0.0, 2.0),
        stability_growth_on_success=_num(rt, "stability_growth_on_success", rw, 1.0, 5.0),
        massed_growth_share=_num(rt, "massed_growth_share", rw, 0.0, 1.0),
        lapse_factor_on_error=_num(rt, "lapse_factor_on_error", rw, 0.05, 1.0),
        min_half_life_days=_num(rt, "min_half_life_days", rw, 0.25, 365.0),
        max_half_life_days=_num(rt, "max_half_life_days", rw, 0.25, 3650.0),
    )
    if not (
        retention.min_half_life_days
        <= retention.initial_half_life_days
        <= retention.max_half_life_days
    ):
        raise ProfileConfigError(f"{rw}: need min <= initial <= max half-life")
    vo = _obj(m["volatility"], f"{w}.volatility", ("day_sd_logit", "item_sd_logit"))
    volatility = Volatility(
        day_sd_logit=_num(vo, "day_sd_logit", f"{w}.volatility", 0.0, 2.0),
        item_sd_logit=_num(vo, "item_sd_logit", f"{w}.volatility", 0.0, 2.0),
    )
    dk = (
        "median_s_at_reference",
        "reference_prompt_chars",
        "prompt_length_elasticity",
        "weak_mastery_log_slope",
        "log_sd",
        "day_log_sd",
        "min_s",
        "max_s",
    )
    du = _obj(m["duration"], f"{w}.duration", dk)
    dw = f"{w}.duration"
    duration = DurationModel(
        median_s_at_reference=_num(du, "median_s_at_reference", dw, 1.0, 300.0),
        reference_prompt_chars=_num(du, "reference_prompt_chars", dw, 1.0, 500.0),
        prompt_length_elasticity=_num(du, "prompt_length_elasticity", dw, 0.0, 2.0),
        weak_mastery_log_slope=_num(du, "weak_mastery_log_slope", dw, 0.0, 3.0),
        log_sd=_num(du, "log_sd", dw, 0.0, 2.0),
        day_log_sd=_num(du, "day_log_sd", dw, 0.0, 2.0),
        min_s=_num(du, "min_s", dw, 0.5, 60.0),
        max_s=_num(du, "max_s", dw, 10.0, 3600.0),
    )
    if not duration.min_s < duration.median_s_at_reference < duration.max_s:
        raise ProfileConfigError(f"{dw}: need min_s < median < max_s")
    return Profile(
        profile_id=pid,
        label=_str(m, "label", w),
        persona_text=_str(m, "persona_text", w),
        initial_mastery=initial,
        learning=learning,
        retention=retention,
        volatility=volatility,
        duration=duration,
    )


def _parse_shared(raw: object) -> SharedSettings:
    w = "shared"
    m = _obj(
        raw,
        w,
        (
            "steering_mode",
            "longitudinal_memory",
            "feedback_on_error",
            "co_tag_update_weight",
            "co_tag_risk_weight",
            "length_logit_slope",
            "item_difficulty_sd_logit",
            "reference_prompt_words",
            "p_correct_min",
            "p_correct_max",
            "descriptor_bands",
            "documentation",
        ),
    )
    steering = m["steering_mode"]
    if steering not in STEERING_MODES:
        raise ProfileConfigError(f"{w}.steering_mode must be one of {STEERING_MODES}")
    memory = m["longitudinal_memory"]
    if memory not in MEMORY_MODES:
        raise ProfileConfigError(f"{w}.longitudinal_memory must be one of {MEMORY_MODES}")
    if not isinstance(m["feedback_on_error"], bool):
        raise ProfileConfigError(f"{w}.feedback_on_error must be a boolean")
    bands_raw = _obj(
        m["descriptor_bands"], f"{w}.descriptor_bands", ("solid", "partial", "fragile")
    )
    bands = DescriptorBands(
        solid=_num(bands_raw, "solid", f"{w}.descriptor_bands", 0.0, 1.0),
        partial=_num(bands_raw, "partial", f"{w}.descriptor_bands", 0.0, 1.0),
        fragile=_num(bands_raw, "fragile", f"{w}.descriptor_bands", 0.0, 1.0),
    )
    if not bands.solid > bands.partial > bands.fragile:
        raise ProfileConfigError(f"{w}.descriptor_bands must be strictly decreasing")
    shared = SharedSettings(
        steering_mode=steering,
        longitudinal_memory=memory,
        feedback_on_error=m["feedback_on_error"],
        co_tag_update_weight=_num(m, "co_tag_update_weight", w, 0.0, 1.0),
        co_tag_risk_weight=_num(m, "co_tag_risk_weight", w, 0.0, 1.0),
        length_logit_slope=_num(m, "length_logit_slope", w, -3.0, 3.0),
        item_difficulty_sd_logit=_num(m, "item_difficulty_sd_logit", w, 0.0, 2.0),
        reference_prompt_words=_num(m, "reference_prompt_words", w, 1.0, 100.0),
        p_correct_min=_num(m, "p_correct_min", w, 0.0, 0.5),
        p_correct_max=_num(m, "p_correct_max", w, 0.5, 1.0),
        descriptor_bands=bands,
    )
    return shared


def parse_profiles(document: Mapping[str, Any]) -> ProfileSet:
    """Validate a decoded configuration document and build the typed ``ProfileSet``."""
    top = _obj(
        dict(document),
        "profiles_config",
        ("version", "status", "documentation", "shared", "profiles"),
    )
    if (top["version"], top["status"]) not in ALLOWED_VERSION_STATUS:
        raise ProfileConfigError(
            f"(version, status) must be one of {sorted(ALLOWED_VERSION_STATUS)}"
        )
    raw_profiles = top["profiles"]
    if not isinstance(raw_profiles, dict) or tuple(sorted(raw_profiles)) != EXPECTED_PROFILE_IDS:
        raise ProfileConfigError(f"profiles must be exactly {EXPECTED_PROFILE_IDS}")
    profiles = {pid: _parse_profile(pid, raw_profiles[pid]) for pid in EXPECTED_PROFILE_IDS}
    return ProfileSet(
        version=top["version"],
        status=top["status"],
        shared=_parse_shared(top["shared"]),
        profiles=profiles,
        document=document,
        fingerprint=fingerprint(document),
    )


def load_profiles(path: Path | str | None = None) -> ProfileSet:
    """Load and validate the profile configuration (default: the repository v1 file)."""
    target = Path(path) if path is not None else DEFAULT_PROFILES_PATH
    document = json.loads(target.read_bytes().decode("utf-8"))
    if not isinstance(document, dict):
        raise ProfileConfigError("profile configuration must be a JSON object")
    return parse_profiles(document)
