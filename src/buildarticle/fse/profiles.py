"""FSE learner profiles A, D and E (T1.3).

Profiles A and D are copied BY VALUE from ``configs/longitudinal/profiles_v2.json`` into
``configs/fse/profiles_fse_v1.json``. The source file SHA-256 is recorded in the FSE file and is
recomputed on every load; the copied blocks are also compared with the frozen loader
(``buildarticle.longitudinal.simulator.profiles.parse_profiles``) on the source file, so a silent
edit of either file fails loudly.

Profile E = A's learning, retention, volatility, duration and persona exactly. Its initial
mastery is not produced by the frozen ``InitialMastery`` rule. The frozen rule draws each
subject's logit independently with one subject-level sd. E instead uses three balanced groups
(strong, intermediate, weak) with logit offsets, plus per-subject noise, and a base logit solved
so that the arithmetic mean over the 21 subjects equals the target 0.70. The adapter
``initial_state_fse`` builds the simulator state for every profile. For E it replaces the initial
mastery and keeps A's per-subject initial half-life draws, so E differs from A only in initial
mastery.

Adapter contract (no frozen code is modified):

* ``ProfileSet`` (frozen dataclass) holds the three ``Profile`` objects, ``SharedSettings`` and a
  fingerprint of the FSE document. ``lesson.prepare_lesson``/``finish_lesson`` and the mock
  renderer consume it directly;
* ``LearnerState`` (frozen dataclass) is created here with ALL 21 subjects pre-populated, so the
  frozen fallback in ``LearnerState.subject`` (which would apply A's initial-mastery rule to E)
  is never reached;
* the initial draws of A and D use the calendar-free seed ``profile_subject_draw`` with key
  ``<profile>-R<replica>``, so the calendar never changes a learner's starting state
  (pairing of daily and irregular cells).

Calibration is solved per population (replica, master seed) by bisection on the base logit; the
solver and the reference expectation constants are recorded in the FSE configuration.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.longitudinal.contracts import fingerprint
from buildarticle.longitudinal.simulator.profiles import (
    DescriptorBands,
    DurationModel,
    InitialMastery,
    Learning,
    Profile,
    ProfileSet,
    Retention,
    SharedSettings,
    Volatility,
    parse_profiles,
)
from buildarticle.longitudinal.simulator.state import (
    LearnerState,
    SubjectState,
    initial_subject_state,
    sigmoid,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
FSE_PROFILES_PATH: Final = REPO_ROOT / "configs" / "fse" / "profiles_fse_v1.json"
LONGITUDINAL_PROFILES_PATH: Final = REPO_ROOT / "configs" / "longitudinal" / "profiles_v2.json"
BANK_FINGERPRINT_PATH: Final = (
    REPO_ROOT / "runs" / "longitudinal-pilot-v1" / "bank" / "bank_fingerprint.json"
)

FSE_PROFILES_VERSION: Final = "fse-profiles-v1"
PROFILE_IDS: Final[tuple[str, ...]] = ("A", "D", "E")
E_GROUP_ORDER: Final[tuple[str, ...]] = ("strong", "intermediate", "weak")
E_GROUP_SIZE: Final = 7
BISECTION_STEPS: Final = 200
BASE_LOGIT_BRACKET: Final = 8.0


class ProfileConfigMismatch(ValueError):
    """The FSE profile file disagrees with its recorded source or the frozen loader."""


# --------------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_fse_config(path: Path | str | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else FSE_PROFILES_PATH
    document = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ProfileConfigMismatch("FSE profile configuration must be a JSON object")
    return document


def pinned_subjects(document: Mapping[str, Any]) -> tuple[str, ...]:
    subjects = tuple(document["subjects"])
    if list(subjects) != sorted(set(subjects)) or len(subjects) != c.SUBJECT_POOL_SIZE:
        raise ProfileConfigMismatch("subjects must be 21 sorted unique tags")
    return subjects


@dataclass(frozen=True, slots=True)
class EParams:
    """Parameters of E's initial-mastery rule (the only values that differ from A)."""

    offset_strong: float
    offset_intermediate: float
    offset_weak: float
    noise_sd: float
    clip_min: float
    clip_max: float
    target_mean: float

    def offset(self, group: str) -> float:
        offsets = {
            "strong": self.offset_strong,
            "intermediate": self.offset_intermediate,
            "weak": self.offset_weak,
        }
        return offsets[group]

    def as_json(self) -> dict[str, Any]:
        return {
            "group_logit_offsets": {
                "strong": self.offset_strong,
                "intermediate": self.offset_intermediate,
                "weak": self.offset_weak,
            },
            "subject_noise_sd_logit": self.noise_sd,
            "clip": {"min": self.clip_min, "max": self.clip_max},
            "target_mean": self.target_mean,
        }

    @classmethod
    def from_document(cls, document: Mapping[str, Any]) -> EParams:
        rule = document["profiles"]["E"]["initial_mastery_rule"]
        offsets = rule["group_logit_offsets"]
        return cls(
            offset_strong=float(offsets["strong"]),
            offset_intermediate=float(offsets["intermediate"]),
            offset_weak=float(offsets["weak"]),
            noise_sd=float(rule["subject_noise_sd_logit"]),
            clip_min=float(rule["clip"]["min"]),
            clip_max=float(rule["clip"]["max"]),
            target_mean=float(rule["target_mean"]),
        )


# --------------------------------------------------------------------------------------------
# Profile objects
# --------------------------------------------------------------------------------------------


def _profile_from_block(profile_id: str, block: Mapping[str, Any]) -> Profile:
    im = block["initial_mastery"]
    lr = block["learning"]
    rt = block["retention"]
    vo = block["volatility"]
    du = block["duration"]
    return Profile(
        profile_id=profile_id,
        label=str(block["label"]),
        persona_text=str(block["persona_text"]),
        initial_mastery=InitialMastery(
            mean=float(im["mean"]),
            subject_sd_logit=float(im["subject_sd_logit"]),
            min=float(im["min"]),
            max=float(im["max"]),
        ),
        learning=Learning(
            gain_correct=float(lr["gain_correct"]),
            gain_error_with_feedback=float(lr["gain_error_with_feedback"]),
            gain_error_without_feedback=float(lr["gain_error_without_feedback"]),
            gain_not_assessable=float(lr["gain_not_assessable"]),
            consolidation_rate=float(lr["consolidation_rate"]),
        ),
        retention=Retention(
            initial_half_life_days=float(rt["initial_half_life_days"]),
            subject_sd_log_half_life=float(rt["subject_sd_log_half_life"]),
            stability_growth_on_success=float(rt["stability_growth_on_success"]),
            massed_growth_share=float(rt["massed_growth_share"]),
            lapse_factor_on_error=float(rt["lapse_factor_on_error"]),
            min_half_life_days=float(rt["min_half_life_days"]),
            max_half_life_days=float(rt["max_half_life_days"]),
        ),
        volatility=Volatility(
            day_sd_logit=float(vo["day_sd_logit"]),
            item_sd_logit=float(vo["item_sd_logit"]),
        ),
        duration=DurationModel(
            median_s_at_reference=float(du["median_s_at_reference"]),
            reference_prompt_chars=float(du["reference_prompt_chars"]),
            prompt_length_elasticity=float(du["prompt_length_elasticity"]),
            weak_mastery_log_slope=float(du["weak_mastery_log_slope"]),
            log_sd=float(du["log_sd"]),
            day_log_sd=float(du["day_log_sd"]),
            min_s=float(du["min_s"]),
            max_s=float(du["max_s"]),
        ),
    )


def _shared_from_block(block: Mapping[str, Any]) -> SharedSettings:
    bands = block["descriptor_bands"]
    return SharedSettings(
        steering_mode=block["steering_mode"],
        longitudinal_memory=block["longitudinal_memory"],
        feedback_on_error=bool(block["feedback_on_error"]),
        co_tag_update_weight=float(block["co_tag_update_weight"]),
        co_tag_risk_weight=float(block["co_tag_risk_weight"]),
        length_logit_slope=float(block["length_logit_slope"]),
        item_difficulty_sd_logit=float(block["item_difficulty_sd_logit"]),
        reference_prompt_words=float(block["reference_prompt_words"]),
        p_correct_min=float(block["p_correct_min"]),
        p_correct_max=float(block["p_correct_max"]),
        descriptor_bands=DescriptorBands(
            solid=float(bands["solid"]),
            partial=float(bands["partial"]),
            fragile=float(bands["fragile"]),
        ),
    )


def build_profile_set(document: Mapping[str, Any]) -> ProfileSet:
    """Profile set (A, D, E) from an FSE configuration document."""
    profiles_block = document["profiles"]
    a_profile = _profile_from_block("A", profiles_block["A"])
    d_profile = _profile_from_block("D", profiles_block["D"])
    e_params = EParams.from_document(document)
    e_profile = replace(
        a_profile,
        profile_id="E",
        label=str(profiles_block["E"]["label"]),
        persona_text=str(profiles_block["E"]["persona_text"]),
        initial_mastery=InitialMastery(
            # The E group rule is used instead of the frozen InitialMastery rule. The subject
            # sd is deliberately zero: misapplying the frozen rule to E yields a homogeneous
            # state, which the offline diagnostics would flag as a failed heterogeneity criterion.
            mean=e_params.target_mean,
            subject_sd_logit=0.0,
            min=e_params.clip_min,
            max=e_params.clip_max,
        ),
    )
    return ProfileSet(
        version=FSE_PROFILES_VERSION,
        status=str(document["status"]),
        shared=_shared_from_block(document["shared"]),
        profiles={"A": a_profile, "D": d_profile, "E": e_profile},
        document=dict(document),
        fingerprint=fingerprint(document),
    )


def load_fse_profiles(path: Path | str | None = None) -> dict[str, object]:
    """Profiles A, D and E, the profile set and the verified provenance of the copied values.

    Returned keys: ``A``, ``D``, ``E`` (``Profile``), ``profile_set`` (``ProfileSet``),
    ``e_params`` (``EParams``), ``subjects`` (tuple), ``source_sha256`` (str), ``fingerprint``.
    """
    document = load_fse_config(path)
    source = document["source"]
    if source["path"] != "configs/longitudinal/profiles_v2.json":
        raise ProfileConfigMismatch("unexpected source path")
    actual_sha = sha256_file(LONGITUDINAL_PROFILES_PATH)
    if actual_sha != source["sha256"]:
        raise ProfileConfigMismatch(
            f"source file SHA-256 {actual_sha} differs from the recorded {source['sha256']}"
        )
    frozen_document = json.loads(LONGITUDINAL_PROFILES_PATH.read_text(encoding="utf-8"))
    frozen = parse_profiles(frozen_document)
    profile_set = build_profile_set(document)
    for pid in ("A", "D"):
        if profile_set.profiles[pid] != frozen.profiles[pid]:
            raise ProfileConfigMismatch(f"profile {pid} differs from the frozen source")
    if profile_set.shared != frozen.shared:
        raise ProfileConfigMismatch("shared settings differ from the frozen source")
    subjects = pinned_subjects(document)
    bank_meta = json.loads(BANK_FINGERPRINT_PATH.read_text(encoding="utf-8"))
    if tuple(bank_meta["eligible_subject_ids"]) != subjects:
        raise ProfileConfigMismatch("pinned subjects differ from the frozen bank")
    return {
        "A": profile_set.profiles["A"],
        "D": profile_set.profiles["D"],
        "E": profile_set.profiles["E"],
        "profile_set": profile_set,
        "e_params": EParams.from_document(document),
        "subjects": subjects,
        "source_sha256": actual_sha,
        "fingerprint": profile_set.fingerprint,
    }


# --------------------------------------------------------------------------------------------
# E initial mastery
# --------------------------------------------------------------------------------------------


def subject_draw_seed(profile_id: str, replica: int, master_seed: int = c.MASTER_SEED) -> int:
    """Seed of per-subject profile draws (purpose ``profile_subject_draw``; no calendar)."""
    return c.derive_seed(
        "profile_subject_draw", replica=replica, profile=profile_id, master_seed=master_seed
    )


def _e_draws(
    replica: int, subjects: Sequence[str], master_seed: int
) -> tuple[dict[str, str], dict[str, float]]:
    """Group assignment and standard-normal noise from one seeded stream.

    Order of consumption: a shuffle of the sorted subjects (the first 7 positions are strong,
    the next 7 intermediate, the last 7 weak), then one standard normal per subject in sorted
    order. Scaling the normals by the noise sd keeps every run on the same draws.
    """
    ordered = tuple(sorted(subjects))
    rng = random.Random(subject_draw_seed("E", replica, master_seed))
    permuted = list(ordered)
    rng.shuffle(permuted)
    groups = {
        subject: E_GROUP_ORDER[index // E_GROUP_SIZE] for index, subject in enumerate(permuted)
    }
    normals = {subject: rng.gauss(0.0, 1.0) for subject in ordered}
    return groups, normals


def _clipped_probability(logit_value: float, params: EParams) -> float:
    return min(max(sigmoid(logit_value), params.clip_min), params.clip_max)


def _mean_over(
    base: float,
    groups: Mapping[str, str],
    normals: Mapping[str, float],
    params: EParams,
) -> float:
    total = 0.0
    for subject in groups:
        logit_value = base + params.offset(groups[subject]) + params.noise_sd * normals[subject]
        total += _clipped_probability(logit_value, params)
    return total / len(groups)


def solve_base_logit(
    groups: Mapping[str, str], normals: Mapping[str, float], params: EParams
) -> tuple[float, float]:
    """Bisection on the base logit so that the mean clipped probability equals the target.

    Returns ``(base_logit, residual)``. The mean is non-decreasing in the base logit and the
    target lies strictly inside the clip interval, so the root is unique.
    """
    if not params.clip_min < params.target_mean < params.clip_max:
        raise ValueError("target mean must lie inside the clip interval")
    low, high = -BASE_LOGIT_BRACKET, BASE_LOGIT_BRACKET
    for _ in range(BISECTION_STEPS):
        mid = (low + high) / 2.0
        if _mean_over(mid, groups, normals, params) < params.target_mean:
            low = mid
        else:
            high = mid
    base = (low + high) / 2.0
    residual = _mean_over(base, groups, normals, params) - params.target_mean
    return base, residual


def e_group_assignment(
    replica: int,
    *,
    master_seed: int = c.MASTER_SEED,
    subjects: Sequence[str] | None = None,
) -> dict[str, str]:
    """Strong/intermediate/weak group of each subject (7/7/7) for ``replica``."""
    pool = tuple(subjects) if subjects is not None else pinned_subjects(load_fse_config())
    groups, _ = _e_draws(replica, pool, master_seed)
    return dict(sorted(groups.items()))


def e_base_logit(
    replica: int,
    *,
    master_seed: int = c.MASTER_SEED,
    params: EParams | None = None,
    subjects: Sequence[str] | None = None,
) -> tuple[float, float]:
    """Solved base logit and its residual for the population of ``replica``."""
    chosen = params if params is not None else EParams.from_document(load_fse_config())
    pool = tuple(subjects) if subjects is not None else pinned_subjects(load_fse_config())
    groups, normals = _e_draws(replica, pool, master_seed)
    return solve_base_logit(groups, normals, chosen)


def e_initial_mastery(
    replica: int,
    *,
    master_seed: int = c.MASTER_SEED,
    params: EParams | None = None,
    subjects: Sequence[str] | None = None,
) -> dict[str, float]:
    """Initial mastery of each subject of E for ``replica``; the mean equals the target."""
    chosen = params if params is not None else EParams.from_document(load_fse_config())
    pool = tuple(subjects) if subjects is not None else pinned_subjects(load_fse_config())
    groups, normals = _e_draws(replica, pool, master_seed)
    base, residual = solve_base_logit(groups, normals, chosen)
    if abs(residual) > 1e-9:
        raise ValueError(f"base-logit solver residual {residual} exceeds 1e-9")
    mastery = {
        subject: _clipped_probability(
            base + chosen.offset(groups[subject]) + chosen.noise_sd * normals[subject], chosen
        )
        for subject in sorted(pool)
    }
    return mastery


def expected_mean_a_initial_mastery(profile: Profile) -> float:
    """Expected arithmetic mean of A's initial mastery (reference value, not used in generation).

    ``InitialMastery.mean`` is the median of the initial probability; the arithmetic mean of the
    clipped sigmoid-normal distribution is lower. Computed by trapezoid integration over N(0, 1).
    """
    im = profile.initial_mastery
    centre = math.log(im.mean / (1.0 - im.mean))

    def integrand(z: float) -> float:
        value = min(max(sigmoid(centre + im.subject_sd_logit * z), im.min), im.max)
        return value * _std_normal_pdf(z)

    return _trapezoid_std_normal(integrand)


def expected_constant_base_logit(params: EParams) -> tuple[float, float]:
    """Base logit whose expected 21-subject mean equals the target (reference, not used).

    Under balanced groups each subject's offset is uniform over the three groups, and the noise
    is standard normal scaled by the noise sd. Returns ``(base_logit, residual)``.
    """
    offsets = (params.offset_strong, params.offset_intermediate, params.offset_weak)

    def mean_for(base: float) -> float:
        def integrand(z: float) -> float:
            total = 0.0
            for offset in offsets:
                value = base + offset + params.noise_sd * z
                total += _clipped_probability(value, params)
            return (total / len(offsets)) * _std_normal_pdf(z)

        return _trapezoid_std_normal(integrand)

    low, high = -BASE_LOGIT_BRACKET, BASE_LOGIT_BRACKET
    for _ in range(60):
        mid = (low + high) / 2.0
        if mean_for(mid) < params.target_mean:
            low = mid
        else:
            high = mid
    base = (low + high) / 2.0
    return base, mean_for(base) - params.target_mean


def _std_normal_pdf(z: float) -> float:
    return math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


def _trapezoid_std_normal(integrand: Any, low: float = -10.0, high: float = 10.0) -> float:
    steps = 8000
    width = (high - low) / steps
    total = 0.0
    for index in range(steps + 1):
        weight = 0.5 if index in (0, steps) else 1.0
        total += weight * integrand(low + index * width)
    return total * width


# --------------------------------------------------------------------------------------------
# Simulator initial state (adapter)
# --------------------------------------------------------------------------------------------


def initial_state_fse(
    profile_set: ProfileSet,
    profile_id: str,
    *,
    replica: int,
    calendar: str,
    master_seed: int = c.MASTER_SEED,
    subjects: Sequence[str] | None = None,
    e_params: EParams | None = None,
) -> LearnerState:
    """Starting private state of one trajectory, ready for ``lesson.prepare_lesson``.

    ``LearnerState.seed`` is the outcome seed (purpose ``outcome_draw``, per cell). The initial
    subject states use the calendar-free draws described in the module docstring.
    """
    if profile_id not in PROFILE_IDS:
        raise ValueError(f"unknown profile {profile_id!r}")
    trajectory = c.trajectory_id(profile_id, calendar, replica)
    pool = (
        tuple(sorted(subjects)) if subjects is not None else pinned_subjects(profile_set.document)
    )
    outcome_seed = c.derive_seed(
        "outcome_draw",
        replica=replica,
        profile=profile_id,
        calendar=calendar,
        master_seed=master_seed,
    )
    states: dict[str, SubjectState] = {}
    if profile_id in ("A", "D"):
        profile = profile_set.profile(profile_id)
        draw_seed = subject_draw_seed(profile_id, replica, master_seed)
        key = f"{profile_id}-R{replica}"
        for subject in pool:
            states[subject] = initial_subject_state(profile, draw_seed, key, subject)
    else:
        params = e_params if e_params is not None else EParams.from_document(profile_set.document)
        mastery = e_initial_mastery(replica, master_seed=master_seed, params=params, subjects=pool)
        a_profile = profile_set.profile("A")
        a_seed = subject_draw_seed("A", replica, master_seed)
        for subject in pool:
            a_state = initial_subject_state(a_profile, a_seed, f"A-R{replica}", subject)
            level = mastery[subject]
            states[subject] = SubjectState(
                mastery=level,
                floor=level,
                half_life_days=a_state.half_life_days,
                last_day=0,
            )
    return LearnerState(
        trajectory_id=trajectory,
        profile_id=profile_id,
        profile_fingerprint=profile_set.fingerprint,
        seed=outcome_seed,
        day_completed=0,
        subjects=states,
    )
