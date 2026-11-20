"""ModelRun (state separation, config hash) and Branch (lineage rules)."""

import hashlib
import json
from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import Branch, ModelFamily, ModelRun, compute_config_hash
from tests.fixtures.factories import CONFIG, make_branch, make_fork_point, make_model_run

# --- ModelRun ----------------------------------------------------------------


def test_valid_model_run() -> None:
    run = make_model_run()
    assert run.family is ModelFamily.CLASSICAL
    assert run.config_hash == compute_config_hash(CONFIG)
    assert run.seed == 20261119


@pytest.mark.parametrize("family", ["classical", "transformer", "llm"])
def test_families(family: str) -> None:
    assert make_model_run(family=family).family.value == family


def test_unknown_family_rejected() -> None:
    with pytest.raises(ValidationError):
        make_model_run(family="hybrid")


def test_config_hash_is_stable_and_order_independent() -> None:
    assert compute_config_hash({"a": 1, "b": [1, 2]}) == compute_config_hash({"b": [1, 2], "a": 1})
    assert compute_config_hash({"a": 1}) != compute_config_hash({"a": 2})
    assert len(compute_config_hash({})) == 64


def test_config_hash_must_match_snapshot() -> None:
    with pytest.raises(ValidationError, match="config_hash"):
        make_model_run(config_snapshot={**CONFIG, "half_life_days": 30})


@pytest.mark.parametrize("bad", ["", "abc", "G" * 64, "A" * 64, "0" * 63])
def test_config_hash_must_be_lowercase_sha256_hex(bad: str) -> None:
    with pytest.raises(ValidationError):
        make_model_run(config_hash=bad)


def lenient_hash(config: dict[str, Any]) -> str:
    """Hash of the config with NaN/inf allowed: what a weakened implementation would compute."""
    text = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_config_value_is_rejected_for_being_non_canonical(bad: float) -> None:
    config: dict[str, Any] = {"x": bad, "nested": {"y": [1, bad]}}
    with pytest.raises(ValueError, match="Out of range float values"):
        compute_config_hash(config)
    # A well-formed hash that matches the NaN config: only the canonical-JSON rule can reject it.
    good_shape_hash = lenient_hash(config)
    assert len(good_shape_hash) == 64
    with pytest.raises(ValidationError, match="not canonical JSON"):
        make_model_run(config_snapshot=config, config_hash=good_shape_hash)


def test_non_json_config_rejected() -> None:
    with pytest.raises(ValidationError):
        make_model_run(config_snapshot={"x": object()}, config_hash="0" * 64)


def test_config_snapshot_is_deeply_read_only() -> None:
    run = make_model_run()
    snapshot: Any = run.config_snapshot
    with pytest.raises(TypeError):
        snapshot["half_life_days"] = 999
    with pytest.raises(TypeError):
        snapshot["nested"]["k2"] = 1
    assert isinstance(snapshot["nested"]["k"], tuple)  # lists are frozen into tuples
    assert run.config_hash == compute_config_hash(run.config_snapshot)  # hash cannot go stale


def test_config_snapshot_is_a_copy_of_the_input() -> None:
    source: dict[str, Any] = {"a": [1, 2], "b": {"c": 1}}
    run = make_model_run(config_snapshot=source, config_hash=compute_config_hash(source))
    source["a"].append(3)
    source["b"]["c"] = 2
    assert run.model_dump()["config_snapshot"] == {"a": [1, 2], "b": {"c": 1}}


def test_config_snapshot_serialises_as_plain_json_and_round_trips() -> None:
    run = make_model_run()
    data = run.model_dump(mode="json")
    assert data["config_snapshot"] == CONFIG | {"nested": {"k": [1, 2]}}
    assert isinstance(data["config_snapshot"]["nested"]["k"], list)
    assert type(data["config_snapshot"]) is dict
    assert ModelRun.model_validate(json.loads(json.dumps(data))) == run
    assert ModelRun.model_validate(run.model_dump()) == run


def test_model_run_has_no_history_or_state_field() -> None:
    forbidden = ("history", "event", "state", "weight", "student", "snapshot", "cache")
    for name in ModelRun.model_fields:
        if name == "config_snapshot":
            continue
        assert not any(word in name for word in forbidden), name
    for name in ("history", "events", "state", "student_id", "weights"):
        with pytest.raises(ValidationError, match="Extra inputs"):
            make_model_run(**{name: 1})


def test_model_run_timestamp_aware_and_seed_int() -> None:
    with pytest.raises(ValidationError):
        make_model_run(created_at="2026-01-05T12:00:00")
    for seed in (-1, 1.5, True, "7"):
        with pytest.raises(ValidationError):
            make_model_run(seed=seed)
    assert make_model_run(seed=None).seed is None


def test_environment_requires_python_and_platform() -> None:
    with pytest.raises(ValidationError):
        make_model_run(environment={"python_version": "3.12"})


# --- Branch ------------------------------------------------------------------


def test_root_branch() -> None:
    branch = make_branch()
    assert branch.is_root
    assert branch.parent_branch_id is None and branch.fork_point is None


def test_forked_branch() -> None:
    branch = make_branch(
        branch_id="fork-1", parent_branch_id="main", fork_point=make_fork_point(day_index=3)
    )
    assert not branch.is_root
    assert branch.fork_point is not None and branch.fork_point.day_index == 3


def test_fork_point_required_iff_parent_present() -> None:
    with pytest.raises(ValidationError, match="requires a fork_point"):
        make_branch(branch_id="fork-1", parent_branch_id="main")
    with pytest.raises(ValidationError, match="root branch"):
        make_branch(fork_point=make_fork_point())


def test_branch_cannot_be_its_own_parent() -> None:
    with pytest.raises(ValidationError, match="own parent"):
        make_branch(branch_id="main", parent_branch_id="main", fork_point=make_fork_point())


@pytest.mark.parametrize(
    "fork",
    [{}, {"day_index": 0}, {"last_event_id": "bad id"}],
)
def test_fork_point_needs_a_valid_locator(fork: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_branch(branch_id="f", parent_branch_id="main", fork_point=fork)


def test_fork_point_locators() -> None:
    for fork in ({"lesson_id": "l3"}, {"last_event_id": "e9"}, {"day_index": 2, "lesson_id": "l2"}):
        make_branch(branch_id="f", parent_branch_id="main", fork_point=fork)


def test_branch_timestamp_aware_and_model_optional() -> None:
    with pytest.raises(ValidationError):
        make_branch(created_at="2026-01-05T12:00:00")
    assert make_branch(active_model_id="llm_qwen3_4b").active_model_id == "llm_qwen3_4b"
    assert isinstance(make_branch(), Branch)
