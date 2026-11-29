"""Typed schema and validators for the central configuration.

This module defines structure and consistency rules ONLY. No experiment constant is
defined here: every number lives in ``configs/default.toml`` (single source of truth).

Values are grouped by epistemic status (see the TOML header):

* ``locked``                     only decisions the spec closes (decided, not validated);
* ``engineering_defaults``       values the spec calls defaults/initial settings, plus
                                 practical choices (directories, clock epoch, model ids);
* ``tunable_hyperparameters``    provisional defaults with validation grids;
* ``needs_empirical_validation`` proposals and hypotheses that have not been measured.

The evaluation horizon (``EvaluationHorizonConfig``) and the lesson size
(``LessonStructureConfig`` for M_review, ``DemoLessonStructureConfig`` for the demo-only
slots) are deliberately separate models with disjoint fields (spec §4.1, "H não é M").
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

_FRACTION_TOLERANCE = 1e-9
_MODEL_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class _Frozen(BaseModel):
    """Base for every config model: immutable and strict about unknown keys."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _require_increasing(values: tuple[int, ...], name: str, *, first: int | None = None) -> None:
    if not values:
        raise ValueError(f"{name} must not be empty")
    if any(b <= a for a, b in zip(values, values[1:], strict=False)):
        raise ValueError(f"{name} must be strictly increasing, got {values}")
    if first is not None and values[0] != first:
        raise ValueError(f"{name} must start at {first}, got {values[0]}")


def _require_non_blank(value: str, name: str) -> None:
    if not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a non-empty, trimmed string")


# --------------------------------------------------------------------------- locked


class ReproducibilityConfig(_Frozen):
    seed: int = Field(ge=0)


class SplitConfig(_Frozen):
    unit: Literal["student"]
    train: float = Field(gt=0, lt=1)
    validation: float = Field(gt=0, lt=1)
    test: float = Field(gt=0, lt=1)
    stratify_by: Literal["language_track"]
    language_tracks: tuple[str, ...]

    @model_validator(mode="after")
    def _check(self) -> SplitConfig:
        total = self.train + self.validation + self.test
        if not math.isclose(total, 1.0, abs_tol=_FRACTION_TOLERANCE):
            raise ValueError(f"split fractions must sum to 1.0, got {total}")
        if not self.language_tracks:
            raise ValueError("language_tracks must not be empty")
        if len(set(self.language_tracks)) != len(self.language_tracks):
            raise ValueError("language_tracks must be unique")
        for track in self.language_tracks:
            _require_non_blank(track, "language track")
        return self


class LabelConfig(_Frozen):
    # The label convention is a hard invariant: 1 = error, 0 = correct (spec §4, §11.2).
    error_label: Literal[1]
    correct_label: Literal[0]
    target_granularity: Literal["subject"]


class LessonStructureConfig(_Frozen):
    """Lesson size M of the scientific protocol (review slots). NOT the horizon H."""

    m_review: int = Field(ge=1)


class DemoLessonStructureConfig(_Frozen):
    """Demo-platform lesson shape only (spec §14.2). NOT the horizon H.

    The demo lesson has ``m_review + m_intro`` slots; ``m_review`` stays in the locked group
    because the scientific protocol keeps it unchanged.
    """

    m_intro: int = Field(ge=0)
    lessons_per_virtual_day: int = Field(ge=1)
    sessions: int = Field(ge=1)
    lessons_per_session: int = Field(ge=1)

    @property
    def lessons_total(self) -> int:
        return self.sessions * self.lessons_per_session


class HOfPConfig(_Frozen):
    """H(P) = base + round(amplitude * (2P - 1)^2), clamped to [min, max].

    An auxiliary measurement-protocol hypothesis (spec §11.1), hence it is configured under
    ``needs_empirical_validation`` and never mixed with the lesson size M.
    """

    status: Literal["proposed_not_measured"]
    base: int = Field(ge=1)
    amplitude: int = Field(ge=0)
    minimum: int = Field(ge=1)
    maximum: int = Field(ge=1)
    # Recorded, not implemented: the spec's round() tie rule is an open M2 item.
    rounding: Literal["round_as_in_spec"]

    @model_validator(mode="after")
    def _check(self) -> HOfPConfig:
        if self.minimum > self.maximum:
            raise ValueError("h_of_p.minimum must be <= h_of_p.maximum")
        if self.base < self.minimum or self.base + self.amplitude > self.maximum:
            raise ValueError("h_of_p base/amplitude must stay within [minimum, maximum]")
        return self


class EvaluationHorizonConfig(_Frozen):
    """Evaluation horizon H (future window). NOT the lesson size M."""

    primary: int = Field(ge=1)
    control: int = Field(ge=1)
    secondary: tuple[int, ...]

    @model_validator(mode="after")
    def _check(self) -> EvaluationHorizonConfig:
        _require_increasing(self.secondary, "secondary horizons")
        if self.secondary[0] < 1:
            raise ValueError("secondary horizons must be >= 1")
        for name, value in (("primary", self.primary), ("control", self.control)):
            if value not in self.secondary:
                raise ValueError(f"{name} horizon {value} must be in the secondary set")
        return self


class EvaluationMetricsConfig(_Frozen):
    clip_eps: float = Field(gt=0, lt=0.5)
    primary_metric: Literal["log_loss_micro"]
    co_reported_metric: Literal["brier"]
    reliability_quantiles: int = Field(ge=2)
    bootstrap_replicates: int = Field(ge=1)
    ci_level: float = Field(gt=0, lt=1)
    min_students_per_band: int = Field(ge=1)
    n_band_lower_bounds: tuple[int, ...]
    total_history_band_lower_bounds: tuple[int, ...]

    @model_validator(mode="after")
    def _check(self) -> EvaluationMetricsConfig:
        _require_increasing(self.n_band_lower_bounds, "n_band_lower_bounds", first=0)
        _require_increasing(
            self.total_history_band_lower_bounds, "total_history_band_lower_bounds", first=0
        )
        return self


class ColdStartConventions(_Frozen):
    """Cold-start conventions of spec §11.2 (documented flags, not computations)."""

    e_star_first_exposure: Literal[0]
    v_min_observations: int = Field(ge=1)
    v_default: Literal[0]
    t_imputation_fit_on: Literal["train"]
    alpha_prior: Literal["global_train_prior"]


class OnlineUpdateConfig(_Frozen):
    sgd_steps_per_lesson: int = Field(ge=1)
    regularise_intercept: bool


class PFeaturesConfig(_Frozen):
    """Active P feature vector frozen by C1 (ADR-0023): exactly [alpha, E*, V, T], no R."""

    vector: tuple[Literal["alpha"], Literal["e_star"], Literal["v"], Literal["t"]]


class LockedConfig(_Frozen):
    """Only decisions the spec closes. Locked means decided, not validated."""

    reproducibility: ReproducibilityConfig
    split: SplitConfig
    labels: LabelConfig
    lesson_structure: LessonStructureConfig
    online_update: OnlineUpdateConfig
    p_features: PFeaturesConfig


# ------------------------------------------------------------ engineering defaults


class DirectoriesConfig(_Frozen):
    """Project directories as repository-relative POSIX-style paths."""

    data: str
    source_datasets: str
    raw: str
    interim: str
    processed: str
    external: str
    manifests: str
    data_reports: str
    reports: str
    runs: str

    @model_validator(mode="after")
    def _check(self) -> DirectoriesConfig:
        for name, value in self.model_dump().items():
            _require_non_blank(value, f"directories.{name}")
            win, posix = PureWindowsPath(value), PurePosixPath(value)
            if win.is_absolute() or posix.is_absolute() or win.drive or win.root:
                raise ValueError(f"directories.{name} must be a relative path, got {value!r}")
            if ".." in win.parts or ".." in posix.parts:
                raise ValueError(f"directories.{name} must not contain '..', got {value!r}")
        return self


class SourcesConfig(_Frozen):
    """Source dataset scope (M1). Tracks are data-set identifiers, never inputs of P."""

    slam_release: str
    slam_tracks: tuple[str, ...]
    staple_tracks: tuple[str, ...]
    slam_synthetic_time_anchor: datetime
    """Technical anchor for SLAM's RELATIVE ``days`` field. NOT an observed date."""

    @model_validator(mode="after")
    def _check(self) -> SourcesConfig:
        _require_non_blank(self.slam_release, "sources.slam_release")
        for name in ("slam_tracks", "staple_tracks"):
            tracks: tuple[str, ...] = getattr(self, name)
            if not tracks or len(set(tracks)) != len(tracks):
                raise ValueError(f"sources.{name} must be non-empty and unique")
            for track in tracks:
                _require_non_blank(track, f"sources.{name}")
        if self.slam_synthetic_time_anchor.tzinfo is None:
            raise ValueError("sources.slam_synthetic_time_anchor must be timezone-aware")
        return self


class VirtualTimeConfig(_Frozen):
    epoch: datetime

    @model_validator(mode="after")
    def _check(self) -> VirtualTimeConfig:
        if self.epoch.tzinfo is None or self.epoch.utcoffset() is None:
            raise ValueError("virtual_time.epoch must be timezone-aware")
        return self


class ModelIdentity(_Frozen):
    """Stable identifier of a compared architecture; the version stays a placeholder."""

    model_id: str
    family: Literal["classical", "transformer", "llm"]
    version: str

    @model_validator(mode="after")
    def _check(self) -> ModelIdentity:
        if not _MODEL_ID_PATTERN.fullmatch(self.model_id):
            raise ValueError(f"model_id must match {_MODEL_ID_PATTERN.pattern}")
        _require_non_blank(self.version, "model version")
        return self


class ModelsConfig(_Frozen):
    classical_p_q: ModelIdentity
    transformer_kt: ModelIdentity
    llm_qwen3_4b: ModelIdentity

    @model_validator(mode="after")
    def _check(self) -> ModelsConfig:
        for key, identity in self.identities().items():
            if identity.model_id != key:
                raise ValueError(f"models.{key}.model_id must equal {key!r}")
        families = [i.family for i in self.identities().values()]
        if len(set(families)) != len(families):
            raise ValueError("each model must have a distinct family")
        return self

    def identities(self) -> dict[str, ModelIdentity]:
        """All model identities keyed by model_id."""
        return {
            "classical_p_q": self.classical_p_q,
            "transformer_kt": self.transformer_kt,
            "llm_qwen3_4b": self.llm_qwen3_4b,
        }


class EngineeringDefaultsConfig(_Frozen):
    """Defaults and initial settings; none of them is a validated or closed decision."""

    directories: DirectoriesConfig
    sources: SourcesConfig
    virtual_time: VirtualTimeConfig
    models: ModelsConfig
    demo_lesson_structure: DemoLessonStructureConfig
    evaluation_horizon: EvaluationHorizonConfig
    evaluation_metrics: EvaluationMetricsConfig
    cold_start_conventions: ColdStartConventions


# ------------------------------------------------------------ tunable hyperparameters

T = TypeVar("T", int, float)


class Tunable(_Frozen, Generic[T]):
    """A provisional default plus its validation grid.

    ``value`` is optional because the spec gives a grid but no default for some
    parameters (inverse regularisation C); such a value must be selected on validation.
    """

    value: T | None = None
    grid: tuple[T, ...]
    spec_ref: str

    @model_validator(mode="after")
    def _check(self) -> Tunable[T]:
        if not self.grid:
            raise ValueError("validation grid must not be empty")
        if len(set(self.grid)) != len(self.grid):
            raise ValueError("validation grid must not contain duplicates")
        if self.value is not None and self.value not in self.grid:
            raise ValueError(f"default {self.value} must be one of the grid values {self.grid}")
        _require_non_blank(self.spec_ref, "spec_ref")
        return self


def _require_all_positive(item: Tunable[int] | Tunable[float], name: str, *, strict: bool) -> None:
    for g in item.grid:
        if g < 0 or (strict and g == 0):
            raise ValueError(f"{name} grid values must be {'> 0' if strict else '>= 0'}")


class ClassicalHyperparameters(_Frozen):
    prior_strength_m: Tunable[int]
    half_life_days: Tunable[int]
    inverse_regularisation_c: Tunable[float]
    sgd_learning_rate: Tunable[float]
    l2_strength: Tunable[float]

    @model_validator(mode="after")
    def _check(self) -> ClassicalHyperparameters:
        _require_all_positive(self.prior_strength_m, "prior_strength_m", strict=True)
        _require_all_positive(self.half_life_days, "half_life_days", strict=True)
        _require_all_positive(
            self.inverse_regularisation_c, "inverse_regularisation_c", strict=True
        )
        _require_all_positive(self.sgd_learning_rate, "sgd_learning_rate", strict=True)
        _require_all_positive(self.l2_strength, "l2_strength", strict=False)
        return self


class SelectionPolicyHyperparameters(_Frozen):
    repetition_penalty_beta: Tunable[float]

    @model_validator(mode="after")
    def _check(self) -> SelectionPolicyHyperparameters:
        _require_all_positive(self.repetition_penalty_beta, "repetition_penalty_beta", strict=False)
        return self


class TransformerHyperparameters(_Frozen):
    """First-prototype hypotheses (spec §12.3); the spec defines no grid for them."""

    max_events: int = Field(ge=1)
    d_model: int = Field(ge=1)
    layers: int = Field(ge=1)
    heads: int = Field(ge=1)
    ff_dim: int = Field(ge=1)
    dropout: float = Field(ge=0, lt=1)
    optimizer: Literal["adamw"]
    loss: Literal["bce"]

    @model_validator(mode="after")
    def _check(self) -> TransformerHyperparameters:
        if self.d_model % self.heads != 0:
            raise ValueError("d_model must be divisible by heads")
        return self


class TunableHyperparametersConfig(_Frozen):
    classical: ClassicalHyperparameters
    selection_policy: SelectionPolicyHyperparameters
    transformer: TransformerHyperparameters


# ------------------------------------------------------- needs empirical validation


class LlmProposal(_Frozen):
    """LLM runtime proposals (spec §13.2, §13.3). All proposed, none measured."""

    status: Literal["proposed_not_measured"]
    model_family: str
    checkpoint: str
    quantisation: str
    runtime: str
    runtime_version: str
    context_tokens: int = Field(ge=1)
    fallback_context_tokens: int = Field(ge=1)
    thinking: bool
    temperature: float = Field(ge=0)
    weights_frozen: Literal[True]
    output_format: Literal["json_score_per_subject"]
    history_events_variant_a: int = Field(ge=1)
    history_events_variant_b: int = Field(ge=1)
    history_events_variant_c: int = Field(ge=1)
    reference_hardware: str

    @model_validator(mode="after")
    def _check(self) -> LlmProposal:
        for name in (
            "model_family",
            "checkpoint",
            "quantisation",
            "runtime",
            "runtime_version",
            "reference_hardware",
        ):
            _require_non_blank(getattr(self, name), name)
        if self.fallback_context_tokens > self.context_tokens:
            raise ValueError("fallback_context_tokens must be <= context_tokens")
        if self.history_events_variant_a > self.history_events_variant_b:
            raise ValueError("history variant A must not exceed variant B")
        return self


class TagAuditProposal(_Frozen):
    """Proposed (not measured) quality gates for the tag-classification pilot."""

    status: Literal["proposed_not_measured"]
    # Name of the primary labelling pipeline; free text like the fallback (spec leaves it open).
    primary_pipeline: str
    # Name of the fallback labelling classifier; the spec does not define it
    # (docs/spec-conflicts.md SC-12), so it is a plain non-empty string, not a fixed literal.
    fallback_classifier: str
    micro_f1_min: float = Field(gt=0, le=1)
    exact_match_min: float = Field(gt=0, le=1)
    pilot_exercises_per_track: int = Field(ge=1)
    independent_review_fraction: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _check(self) -> TagAuditProposal:
        _require_non_blank(self.primary_pipeline, "primary_pipeline")
        _require_non_blank(self.fallback_classifier, "fallback_classifier")
        return self


class ExerciseTargetProposal(_Frozen):
    """Y_exercise = max(token_error_labels) is the spec's initial target (§2, §11.2).

    Its length bias is untested; an alternative may only be tried on validation.
    """

    status: Literal["proposed_not_measured"]
    rule: Literal["max_token_error_label"]
    token_length_band_lower_bounds: tuple[int, ...]

    @model_validator(mode="after")
    def _check(self) -> ExerciseTargetProposal:
        _require_increasing(
            self.token_length_band_lower_bounds, "token_length_band_lower_bounds", first=1
        )
        return self


class HorizonBudgetProposal(_Frozen):
    """H_budget control (spec §11.1): a rule, derived on validation without the test set."""

    status: Literal["proposed_not_measured"]
    rule: Literal["round_mean_h_of_p_on_validation"]


class NeedsEmpiricalValidationConfig(_Frozen):
    exercise_target: ExerciseTargetProposal
    llm: LlmProposal
    h_of_p: HOfPConfig
    horizon_budget: HorizonBudgetProposal
    tag_audit: TagAuditProposal


# ---------------------------------------------------------------------- root


class ProjectConfig(_Frozen):
    """Complete project configuration. Immutable; identity is ``config_hash()``."""

    schema_version: Literal[1]
    locked: LockedConfig
    engineering_defaults: EngineeringDefaultsConfig
    tunable_hyperparameters: TunableHyperparametersConfig
    needs_empirical_validation: NeedsEmpiricalValidationConfig

    @property
    def demo_slots_per_lesson(self) -> int:
        """Demo lesson size: locked M_review plus the demo-only introduction slots.

        This is NOT the evaluation horizon and does not change the scientific M_review.
        """
        return (
            self.locked.lesson_structure.m_review
            + self.engineering_defaults.demo_lesson_structure.m_intro
        )

    def canonical_json(self) -> str:
        """Canonical JSON (sorted keys, no whitespace) of the validated content.

        Same canonical form as ``buildarticle.schemas.compute_config_hash`` so that a
        ``ModelRun`` config hash equals ``config_hash()`` for the same content.
        """
        return json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

    def config_hash(self) -> str:
        """SHA-256 (hex) of the canonical JSON; independent of TOML formatting/comments."""
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()
