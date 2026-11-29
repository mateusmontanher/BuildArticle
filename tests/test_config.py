"""Tests for the central configuration (configs/default.toml + buildarticle.config)."""

from __future__ import annotations

import copy
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import buildarticle.config.loader as loader_module
from buildarticle.config import DEFAULT_CONFIG_PATH, ProjectConfig, load_config, parse_config

LLM = "needs_empirical_validation.llm"
HORIZON = "engineering_defaults.evaluation_horizon"
METRICS = "engineering_defaults.evaluation_metrics"
COLD_START = "engineering_defaults.cold_start_conventions"
H_OF_P = "needs_empirical_validation.h_of_p"
EXERCISE_TARGET = "needs_empirical_validation.exercise_target"


def raw_default() -> dict[str, Any]:
    """The default TOML parsed independently of the loader (deep-copied, mutable)."""
    with DEFAULT_CONFIG_PATH.open("rb") as handle:
        return copy.deepcopy(tomllib.load(handle))


def mutated(path: str, value: object) -> dict[str, Any]:
    """Default config data with the dotted ``path`` replaced by ``value``."""
    data = raw_default()
    node = data
    *parents, leaf = path.split(".")
    for key in parents:
        node = node[key]
    node[leaf] = value
    return data


# ---------------------------------------------------------------- loading / determinism


def test_default_config_file_exists_in_repo() -> None:
    assert DEFAULT_CONFIG_PATH.is_file()
    assert DEFAULT_CONFIG_PATH.parts[-2:] == ("configs", "default.toml")


def test_missing_default_config_gives_explicit_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(loader_module, "DEFAULT_CONFIG_PATH", tmp_path / "absent.toml")
    with pytest.raises(FileNotFoundError, match="source checkout") as excinfo:
        load_config()
    assert "pass an explicit path" in str(excinfo.value)


def test_missing_explicit_path_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "absent.toml")


def test_load_default_returns_validated_frozen_config() -> None:
    cfg = load_config()
    assert isinstance(cfg, ProjectConfig)
    assert cfg.schema_version == 1
    with pytest.raises(ValidationError):
        cfg.schema_version = 2  # type: ignore[assignment,misc]
    with pytest.raises(ValidationError):
        cfg.locked.reproducibility.seed = 1  # type: ignore[misc]


def test_loading_twice_is_equal_and_hash_is_stable() -> None:
    a, b = load_config(), load_config(DEFAULT_CONFIG_PATH)
    assert a == b
    assert a.config_hash() == b.config_hash()
    assert len(a.config_hash()) == 64
    assert a.canonical_json() == b.canonical_json()


def test_config_hash_matches_model_run_hash_convention() -> None:
    """ModelRun stores a config hash computed by the schemas package; they must agree."""
    from buildarticle.schemas import compute_config_hash

    cfg = load_config()
    assert compute_config_hash(cfg.model_dump(mode="json")) == cfg.config_hash()


def test_hash_changes_when_a_value_changes() -> None:
    base = load_config()
    changed = parse_config(mutated("locked.reproducibility.seed", 1))
    assert changed.config_hash() != base.config_hash()


def test_hash_ignores_toml_formatting(tmp_path: Path) -> None:
    text = DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")
    reformatted = tmp_path / "reformatted.toml"
    reformatted.write_text("# extra comment\n\n" + text, encoding="utf-8")
    assert load_config(reformatted).config_hash() == load_config().config_hash()


def test_seed_matches_independent_toml_parse() -> None:
    """Guards against schema drift: the loader must not alter or relocate the seed."""
    with DEFAULT_CONFIG_PATH.open("rb") as handle:
        raw = tomllib.load(handle)
    assert raw["locked"]["reproducibility"]["seed"] == 20261119
    assert load_config().locked.reproducibility.seed == raw["locked"]["reproducibility"]["seed"]


def test_status_groups_present_and_nothing_else_at_top_level() -> None:
    raw = raw_default()
    assert set(raw) == {
        "schema_version",
        "locked",
        "engineering_defaults",
        "tunable_hyperparameters",
        "needs_empirical_validation",
    }
    assert set(ProjectConfig.model_fields) == set(raw)


def test_locked_group_contains_only_closed_decisions() -> None:
    """Guards MAJ-1: provisional values must not drift back into `locked`."""
    assert set(raw_default()["locked"]) == {
        "reproducibility",
        "split",
        "labels",
        "lesson_structure",
        "online_update",
        "p_features",
    }
    assert set(raw_default()["locked"]["lesson_structure"]) == {"m_review"}
    assert set(raw_default()["locked"]["p_features"]) == {"vector"}
    assert set(raw_default()["locked"]["labels"]) == {
        "error_label",
        "correct_label",
        "target_granularity",
    }


# ---------------------------------------------------------------- values by group


def test_locked_values_from_spec() -> None:
    locked = load_config().locked
    assert locked.reproducibility.seed == 20261119
    split = locked.split
    assert (split.train, split.validation, split.test) == (0.70, 0.20, 0.10)
    assert split.unit == "student"
    assert split.stratify_by == "language_track"
    assert split.language_tracks == ("en_es", "es_en", "fr_en")
    assert locked.labels.error_label == 1
    assert locked.labels.correct_label == 0
    assert locked.labels.target_granularity == "subject"
    assert locked.lesson_structure.m_review == 5
    assert locked.online_update.sgd_steps_per_lesson == 1
    assert locked.online_update.regularise_intercept is False
    assert locked.p_features.vector == ("alpha", "e_star", "v", "t")


def test_p_feature_vector_matches_c1_contract_and_excludes_r() -> None:
    from buildarticle.data.c1.contract import P_FEATURES, REMOVED_FEATURES

    vector = load_config().locked.p_features.vector
    assert vector == P_FEATURES
    assert len(vector) == 4
    assert not set(vector) & set(REMOVED_FEATURES)


@pytest.mark.parametrize(
    "vector",
    [
        ["alpha", "e_star", "t", "v", "r"],
        ["alpha", "e_star", "t", "v"],
        ["alpha", "e_star", "v", "t", "r"],
        ["alpha", "e_star", "v"],
    ],
)
def test_p_feature_vector_rejects_r_and_other_orders(vector: list[str]) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("locked.p_features.vector", vector))


def test_demo_lesson_structure_values() -> None:
    cfg = load_config()
    demo = cfg.engineering_defaults.demo_lesson_structure
    assert demo.m_intro == 3
    assert demo.lessons_per_virtual_day == 1
    assert demo.sessions == 10
    assert demo.lessons_per_session == 5
    assert demo.lessons_total == 50
    assert cfg.demo_slots_per_lesson == 8  # locked M_review 5 + demo m_intro 3


def test_evaluation_horizon_values() -> None:
    horizon = load_config().engineering_defaults.evaluation_horizon
    assert horizon.primary == 1
    assert horizon.control == 5
    assert horizon.secondary == (1, 3, 5, 10)
    hp = load_config().needs_empirical_validation.h_of_p
    assert hp.status == "proposed_not_measured"
    assert (hp.base, hp.amplitude) == (5, 5)
    assert (hp.minimum, hp.maximum) == (5, 10)


def test_evaluation_metric_values() -> None:
    metrics = load_config().engineering_defaults.evaluation_metrics
    assert metrics.clip_eps == 1e-6
    assert metrics.primary_metric == "log_loss_micro"
    assert metrics.co_reported_metric == "brier"
    assert metrics.reliability_quantiles == 10
    assert metrics.bootstrap_replicates == 2000
    assert metrics.ci_level == 0.95
    assert metrics.min_students_per_band == 30
    assert metrics.n_band_lower_bounds == (0, 1, 5, 10, 20, 50)
    assert metrics.total_history_band_lower_bounds == (0, 10, 50)


def test_engineering_defaults() -> None:
    eng = load_config().engineering_defaults
    assert eng.directories.reports == "reports"
    assert eng.directories.raw == "data/raw"
    assert eng.virtual_time.epoch.tzinfo is not None
    ids = eng.models.identities()
    assert set(ids) == {"classical_p_q", "transformer_kt", "llm_qwen3_4b"}
    assert {i.family for i in ids.values()} == {"classical", "transformer", "llm"}
    assert all(i.version == "0.0.0-unversioned" for i in ids.values())
    assert all(key == identity.model_id for key, identity in ids.items())


def test_tunable_hyperparameters_have_defaults_inside_grids() -> None:
    tun = load_config().tunable_hyperparameters
    c = tun.classical
    assert (c.prior_strength_m.value, c.prior_strength_m.grid) == (5, (2, 5, 10))
    assert (c.half_life_days.value, c.half_life_days.grid) == (7, (1, 7, 30))
    assert c.inverse_regularisation_c.value is None  # spec gives a grid but no default
    assert c.inverse_regularisation_c.grid == (0.1, 1.0, 10.0)
    assert (c.sgd_learning_rate.value, c.sgd_learning_rate.grid) == (0.01, (0.001, 0.01, 0.05))
    assert (c.l2_strength.value, c.l2_strength.grid) == (0.1, (0.01, 0.1, 1.0))
    beta = tun.selection_policy.repetition_penalty_beta
    assert (beta.value, beta.grid) == (0.5, (0.25, 0.5, 1.0))
    t = tun.transformer
    assert (t.max_events, t.d_model, t.layers, t.heads, t.ff_dim) == (64, 64, 2, 4, 128)
    assert t.dropout == 0.1
    assert (t.optimizer, t.loss) == ("adamw", "bce")


def test_needs_empirical_validation_items_are_flagged_not_measured() -> None:
    nev = load_config().needs_empirical_validation
    for item in (nev.llm, nev.tag_audit, nev.exercise_target, nev.h_of_p, nev.horizon_budget):
        assert item.status == "proposed_not_measured"
    assert nev.exercise_target.rule == "max_token_error_label"
    assert nev.exercise_target.token_length_band_lower_bounds == (1, 4, 8)
    assert nev.llm.model_family == "Qwen3-4B"
    assert nev.llm.quantisation == "GGUF Q4_K_M"
    assert nev.llm.runtime == "llama.cpp"
    assert "unpinned" in nev.llm.checkpoint
    assert "unpinned" in nev.llm.runtime_version
    assert (nev.llm.context_tokens, nev.llm.fallback_context_tokens) == (8192, 4096)
    assert nev.llm.thinking is False
    assert nev.llm.temperature == 0.0
    assert nev.llm.weights_frozen is True
    assert (nev.llm.history_events_variant_a, nev.llm.history_events_variant_b) == (32, 64)
    assert nev.tag_audit.micro_f1_min == 0.90
    assert nev.tag_audit.exact_match_min == 0.80
    assert nev.tag_audit.pilot_exercises_per_track == 100
    assert nev.tag_audit.independent_review_fraction == 0.20


def test_cold_start_conventions_and_recorded_rules() -> None:
    cfg = load_config()
    cold = cfg.engineering_defaults.cold_start_conventions
    assert cold.e_star_first_exposure == 0
    assert (cold.v_min_observations, cold.v_default) == (2, 0)
    assert "r_before_comparable_pair" not in type(cold).model_fields
    assert cold.t_imputation_fit_on == "train"
    assert cold.alpha_prior == "global_train_prior"
    nev = cfg.needs_empirical_validation
    assert nev.h_of_p.rounding == "round_as_in_spec"
    assert nev.horizon_budget.rule == "round_mean_h_of_p_on_validation"
    assert nev.tag_audit.primary_pipeline == "local_orchestration"
    assert nev.tag_audit.fallback_classifier == "Jev"


def test_cold_start_conventions_cannot_be_altered_silently() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{COLD_START}.t_imputation_fit_on", "test"))


def test_removed_r_cold_start_convention_cannot_return() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{COLD_START}.r_before_comparable_pair", 0))


def test_proposed_items_cannot_be_unflagged() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{LLM}.status", "validated"))
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{EXERCISE_TARGET}.status", "validated"))


# ---------------------------------------------------------------- H is not M


def test_horizon_and_lesson_size_are_distinct_groups() -> None:
    cfg = load_config()
    locked_fields = set(type(cfg.locked).model_fields)
    eng_fields = set(type(cfg.engineering_defaults).model_fields)
    assert "lesson_structure" in locked_fields
    assert "evaluation_horizon" in eng_fields
    assert "evaluation_horizon" not in locked_fields
    assert "lesson_structure" not in eng_fields
    horizon_keys = set(type(cfg.engineering_defaults.evaluation_horizon).model_fields)
    lesson_keys = set(type(cfg.locked.lesson_structure).model_fields)
    demo_keys = set(type(cfg.engineering_defaults.demo_lesson_structure).model_fields)
    assert horizon_keys.isdisjoint(lesson_keys)
    assert horizon_keys.isdisjoint(demo_keys)
    assert lesson_keys.isdisjoint(demo_keys)


def test_changing_m_review_leaves_horizon_group_identical() -> None:
    base = load_config()
    new_lesson = base.locked.lesson_structure.model_copy(update={"m_review": 7})
    other = base.model_copy(
        update={"locked": base.locked.model_copy(update={"lesson_structure": new_lesson})}
    )
    assert other.locked.lesson_structure.m_review == 7
    assert (
        other.engineering_defaults.evaluation_horizon
        == base.engineering_defaults.evaluation_horizon
    )
    assert other.needs_empirical_validation.h_of_p == base.needs_empirical_validation.h_of_p
    assert other.config_hash() != base.config_hash()


def test_changing_horizon_leaves_lesson_size_groups_identical() -> None:
    base = load_config()
    new_horizon = base.engineering_defaults.evaluation_horizon.model_copy(update={"control": 3})
    new_eng = base.engineering_defaults.model_copy(update={"evaluation_horizon": new_horizon})
    other = base.model_copy(update={"engineering_defaults": new_eng})
    assert other.engineering_defaults.evaluation_horizon.control == 3
    assert other.locked.lesson_structure == base.locked.lesson_structure
    assert (
        other.engineering_defaults.demo_lesson_structure
        == base.engineering_defaults.demo_lesson_structure
    )


def test_changing_m_review_in_toml_does_not_alter_horizon() -> None:
    base = load_config()
    other = parse_config(mutated("locked.lesson_structure.m_review", 7))
    assert (
        other.engineering_defaults.evaluation_horizon
        == base.engineering_defaults.evaluation_horizon
    )


# ---------------------------------------------------------------- invalid configs


def test_splits_must_sum_to_one() -> None:
    with pytest.raises(ValidationError, match="sum to 1.0"):
        parse_config(mutated("locked.split.test", 0.20))


def test_splits_must_be_positive() -> None:
    data = mutated("locked.split.test", 0.0)
    data["locked"]["split"]["train"] = 0.8
    data["locked"]["split"]["validation"] = 0.2
    with pytest.raises(ValidationError):
        parse_config(data)


@pytest.mark.parametrize("tracks", [[], ["en_es", "en_es"], ["en_es", " "], ["en_es", " fr_en"]])
def test_language_tracks_must_be_non_empty_unique_and_clean(tracks: list[str]) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("locked.split.language_tracks", tracks))


@pytest.mark.parametrize("seed", [-1, -20261119])
def test_negative_seed_rejected(seed: int) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("locked.reproducibility.seed", seed))


def test_m_review_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("locked.lesson_structure.m_review", 0))


def test_unknown_keys_are_rejected_at_every_level() -> None:
    paths = (
        "",
        "locked.",
        "locked.split.",
        "engineering_defaults.",
        "engineering_defaults.models.classical_p_q.",
        "engineering_defaults.demo_lesson_structure.",
        "needs_empirical_validation.exercise_target.",
    )
    for path in paths:
        data = raw_default()
        node = data
        for key in [k for k in path.split(".") if k]:
            node = node[key]
        node["surprise"] = 1
        with pytest.raises(ValidationError, match="surprise"):
            parse_config(data)


def test_h_of_p_min_greater_than_max_rejected() -> None:
    with pytest.raises(ValidationError, match="minimum"):
        parse_config(mutated(f"{H_OF_P}.minimum", 11))


def test_h_of_p_amplitude_outside_bounds_rejected() -> None:
    with pytest.raises(ValidationError, match="within"):
        parse_config(mutated(f"{H_OF_P}.amplitude", 6))


def test_h_of_p_base_below_minimum_rejected() -> None:
    # minimum (6) <= maximum (10) and base + amplitude (10) <= maximum, only base < minimum fails.
    with pytest.raises(ValidationError, match="within"):
        parse_config(mutated(f"{H_OF_P}.minimum", 6))


def test_primary_horizon_must_be_in_secondary_set() -> None:
    with pytest.raises(ValidationError, match="secondary"):
        parse_config(mutated(f"{HORIZON}.secondary", [3, 5, 10]))


def test_control_horizon_must_be_in_secondary_set() -> None:
    with pytest.raises(ValidationError, match="secondary"):
        parse_config(mutated(f"{HORIZON}.secondary", [1, 3, 10]))


@pytest.mark.parametrize("value", [2, 0, -1])
def test_error_label_convention_is_fixed(value: int) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("locked.labels.error_label", value))


@pytest.mark.parametrize("eps", [0.0, -1e-6, 0.5, 0.7])
def test_clip_eps_must_be_in_open_interval(eps: float) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{METRICS}.clip_eps", eps))


@pytest.mark.parametrize(
    ("path", "bounds"),
    [
        (f"{METRICS}.n_band_lower_bounds", [0, 5, 1]),  # decreasing
        (f"{METRICS}.n_band_lower_bounds", [0, 5, 5, 10]),  # repeated
        (f"{METRICS}.n_band_lower_bounds", [1, 5]),  # must start at 0
        (f"{METRICS}.n_band_lower_bounds", []),
        (f"{METRICS}.total_history_band_lower_bounds", [0, 10, 10]),
        (f"{METRICS}.total_history_band_lower_bounds", [5, 10]),
        (f"{EXERCISE_TARGET}.token_length_band_lower_bounds", [1, 4, 4]),  # repeated
        (f"{EXERCISE_TARGET}.token_length_band_lower_bounds", [2, 4, 8]),  # must start at 1
        (f"{EXERCISE_TARGET}.token_length_band_lower_bounds", [0, 4, 8]),
        (f"{HORIZON}.secondary", [1, 3, 3, 5, 10]),  # repeated
    ],
)
def test_bands_must_be_strictly_increasing_and_start_correctly(
    path: str, bounds: list[int]
) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(path, bounds))


@pytest.mark.parametrize(
    "path",
    [
        "tunable_hyperparameters.classical.prior_strength_m.grid",
        "tunable_hyperparameters.classical.inverse_regularisation_c.grid",
        "tunable_hyperparameters.selection_policy.repetition_penalty_beta.grid",
    ],
)
def test_empty_grid_rejected(path: str) -> None:
    with pytest.raises(ValidationError, match="grid"):
        parse_config(mutated(path, []))


def test_default_must_be_inside_grid() -> None:
    with pytest.raises(ValidationError, match="grid"):
        parse_config(mutated("tunable_hyperparameters.classical.half_life_days.value", 8))


def test_grid_duplicates_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicates"):
        parse_config(mutated("tunable_hyperparameters.classical.half_life_days.grid", [1, 7, 7]))


@pytest.mark.parametrize("spec_ref", ["", "  ", " §11.2"])
def test_tunable_spec_ref_must_be_non_blank_and_trimmed(spec_ref: str) -> None:
    with pytest.raises(ValidationError, match="spec_ref"):
        parse_config(mutated("tunable_hyperparameters.classical.half_life_days.spec_ref", spec_ref))


def test_nonpositive_grid_values_rejected() -> None:
    data = mutated("tunable_hyperparameters.classical.sgd_learning_rate.grid", [0.0, 0.01])
    with pytest.raises(ValidationError, match="> 0"):
        parse_config(data)


def test_transformer_d_model_must_divide_by_heads() -> None:
    with pytest.raises(ValidationError, match="divisible"):
        parse_config(mutated("tunable_hyperparameters.transformer.heads", 5))


def test_llm_fallback_context_cannot_exceed_context() -> None:
    with pytest.raises(ValidationError, match="fallback"):
        parse_config(mutated(f"{LLM}.fallback_context_tokens", 16384))


def test_llm_history_variant_a_cannot_exceed_b() -> None:
    with pytest.raises(ValidationError, match="variant A"):
        parse_config(mutated(f"{LLM}.history_events_variant_a", 65))


def test_llm_weights_must_stay_frozen() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{LLM}.weights_frozen", False))


@pytest.mark.parametrize(
    "field",
    [
        "model_family",
        "checkpoint",
        "quantisation",
        "runtime",
        "runtime_version",
        "reference_hardware",
    ],
)
@pytest.mark.parametrize("value", ["", "   "])
def test_llm_strings_must_not_be_blank(field: str, value: str) -> None:
    with pytest.raises(ValidationError, match="non-empty"):
        parse_config(mutated(f"{LLM}.{field}", value))


@pytest.mark.parametrize("value", ["", "  ", " Jev"])
def test_fallback_classifier_must_be_a_non_blank_string(value: str) -> None:
    with pytest.raises(ValidationError, match="fallback_classifier"):
        parse_config(mutated("needs_empirical_validation.tag_audit.fallback_classifier", value))


@pytest.mark.parametrize("value", ["", "  ", " local_orchestration"])
def test_primary_pipeline_must_be_a_non_blank_string(value: str) -> None:
    with pytest.raises(ValidationError, match="primary_pipeline"):
        parse_config(mutated("needs_empirical_validation.tag_audit.primary_pipeline", value))


def test_primary_pipeline_is_a_plain_string_not_a_fixed_literal() -> None:
    data = mutated("needs_empirical_validation.tag_audit.primary_pipeline", "other-pipeline")
    assert parse_config(data).needs_empirical_validation.tag_audit.primary_pipeline == (
        "other-pipeline"
    )


def test_fallback_classifier_is_a_plain_string_not_a_fixed_literal() -> None:
    """Jev is undefined in the spec (SC-12): another name must be accepted."""
    data = mutated("needs_empirical_validation.tag_audit.fallback_classifier", "other-labeller")
    cfg = parse_config(data)
    assert cfg.needs_empirical_validation.tag_audit.fallback_classifier == "other-labeller"


@pytest.mark.parametrize("version", ["", "  ", " 1.0 "])
def test_model_version_must_be_non_blank_and_trimmed(version: str) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("engineering_defaults.models.classical_p_q.version", version))


def test_model_id_must_match_its_key() -> None:
    with pytest.raises(ValidationError, match="must equal"):
        parse_config(mutated("engineering_defaults.models.classical_p_q.model_id", "other"))


def test_each_model_must_have_a_distinct_family() -> None:
    with pytest.raises(ValidationError, match="distinct family"):
        parse_config(mutated("engineering_defaults.models.transformer_kt.family", "classical"))


def test_model_family_must_be_known() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("engineering_defaults.models.llm_qwen3_4b.family", "gpu"))


@pytest.mark.parametrize(
    "path", ["/abs/data", "C:\\data", "C:/data", "\\\\server\\share", "../outside", "a/../b", ""]
)
def test_directories_must_be_relative(path: str) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("engineering_defaults.directories.reports", path))


def test_virtual_time_epoch_must_be_timezone_aware() -> None:
    naive = datetime(2026, 1, 1)
    with pytest.raises(ValidationError, match="timezone-aware"):
        parse_config(mutated("engineering_defaults.virtual_time.epoch", naive))


def test_schema_version_mismatch_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated("schema_version", 2))


@pytest.mark.parametrize("value", [0, -1])
def test_cold_start_v_min_observations_must_be_at_least_one(value: int) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"{COLD_START}.v_min_observations", value))


def test_sources_defaults() -> None:
    sources = load_config().engineering_defaults.sources
    assert sources.slam_release == "20190204"
    assert sources.slam_tracks == ("en_es", "es_en", "fr_en")
    assert sources.staple_tracks == ("en_pt",)
    anchor = sources.slam_synthetic_time_anchor
    assert anchor.tzinfo is not None
    assert anchor.year == 1970  # deliberately synthetic, never a plausible collection date


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("slam_tracks", []),
        ("slam_tracks", ["en_es", "en_es"]),
        ("staple_tracks", [" "]),
        ("slam_release", ""),
    ],
)
def test_sources_invalid_values_rejected(key: str, value: object) -> None:
    with pytest.raises(ValidationError):
        parse_config(mutated(f"engineering_defaults.sources.{key}", value))


def test_sources_anchor_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError):
        parse_config(
            mutated("engineering_defaults.sources.slam_synthetic_time_anchor", datetime(1970, 1, 1))
        )
