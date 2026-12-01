"""S3 tests: local benchmark of P and B2 (no network, no API call, no cost)."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from buildarticle.fse.benchmark import p_b2
from buildarticle.longitudinal import evaluation_v2
from buildarticle.longitudinal.adapters import p_adapter
from buildarticle.longitudinal.contracts import HistoricalEvent, lesson_start_seconds

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fse_benchmark.py"
LP1_A_EVENTS = (
    ROOT / "runs" / "longitudinal-pilot-v1" / "trajectories" / "lp1-A-r1" / "events.jsonl"
)


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fse_benchmark_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_clock_resolution_is_measured_on_both_clocks() -> None:
    clock = p_b2.measure_clock_resolution(samples=300, process_steps=3)
    assert clock["perf_counter_ns"]["min_step_ns"] > 0
    assert clock["perf_counter_ns"]["median_step_ns"] > 0
    assert clock["process_time_ns"]["observed_steps"] >= 1
    assert p_b2.resolution_seconds(clock) > 0.0


def test_benchmark_returns_the_required_keys_on_a_tiny_input() -> None:
    doc = p_b2.run_benchmark(
        days=(1, 2, 3),
        repetitions=2,
        warmup=0,
        min_batch_seconds=0.0,
        enforce_margin=False,
        clock_samples=200,
    )
    for key in ("schema", "scope", "platform", "python", "clock", "inputs", "settings", "models"):
        assert key in doc
    assert doc["network_calls"] == 0 and doc["api_calls"] == 0
    assert "Not a hardware-equivalent benchmark" in doc["scope"]
    assert {"system", "machine", "cpu_count"} <= set(doc["platform"])
    assert doc["python"]["version"]
    assert {"perf_counter_ns", "process_time_ns", "method"} <= set(doc["clock"])
    inputs = doc["inputs"]
    assert inputs["calls_per_pass"] == 6  # 2 trajectories x 3 snapshots
    assert inputs["subject_scores_per_call"] == 21
    assert set(inputs["history_events_per_snapshot"]) == {"min", "median", "max"}
    assert set(doc["models"]) == {"P_FULL", "B2"}
    for name in ("P_FULL", "B2"):
        block = doc["models"][name]
        for key in (
            "reps_per_batch",
            "predictions_per_batch",
            "batch_wall_s",
            "batch_cpu_s",
            "batch_exceeds_clock_resolution",
            "per_prediction_wall_ms",
            "per_prediction_cpu_ms",
            "per_call_latency_s",
            "cost_basis",
            "cost_unit",
            "cost_usd",
        ):
            assert key in block, (name, key)
        assert len(block["batch_wall_s"]) == 2
        assert block["cost_basis"] == "MEASURED_LOCAL_CPU"
        assert block["cost_usd"] is None
        assert block["per_call_latency_s"]["n"] == 2 * 6  # two batches of six calls, one rep
    assert doc["models"]["P_FULL"]["model_sha256_verified_against_frozen"] is True
    assert doc["predictions_recorded_total"] == 2 * 2 * 6


def test_p_checkpoint_hash_check_is_exercised_on_the_real_path() -> None:
    real = p_adapter.MODEL_PATH
    assert real == ROOT / "runs" / "p-m2m3-final-v1" / "model.json"
    loaded = p_adapter.load_frozen_model(real)  # default expected hash: the frozen reference
    assert loaded.sha256 == p_adapter.FROZEN_MODEL_SHA256
    assert loaded.sha256 == "9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19"
    with pytest.raises(p_adapter.FrozenModelMismatch):
        p_adapter.load_frozen_model(real, expected_sha256="0" * 64)
    adapter = p_adapter.PAdapter(loaded, measure_memory=False)
    assert adapter.model_id == "p-global-v1/m10-h1-c0.1"


def test_benchmark_refuses_a_modified_checkpoint(tmp_path: Path) -> None:
    altered = tmp_path / "model.json"
    raw = p_adapter.MODEL_PATH.read_bytes()
    altered.write_bytes(
        bytes([raw[0] ^ 0x01]) + raw[1:]
    )  # one bit differs; the hash check runs first
    with pytest.raises(p_adapter.FrozenModelMismatch):
        p_b2.run_benchmark(
            days=(1,),
            repetitions=1,
            warmup=0,
            min_batch_seconds=0.0,
            enforce_margin=False,
            clock_samples=50,
            model_path=altered,
        )


def test_b2_wrapper_matches_the_frozen_smoothed_frequency_on_a_hand_example() -> None:
    def event(eid: str, subject: str, day: int, position: int, y: int) -> HistoricalEvent:
        return HistoricalEvent(
            event_id=eid,
            trajectory_id="T",
            lesson_id=f"T/d{day:02d}",
            day=day,
            position=position,
            t_seconds=(day - 1) * 86400 + 32400 + position * 60,
            target_subject=subject,
            all_tags=(subject,),
            exercise_id=f"{eid}-ex",
            y=y,
            outcome_status="INCORRECT" if y == 1 else "CORRECT",
            duration_s=10.0,
        )

    events = [event("e1", "x", 1, 0, 1), event("e2", "x", 2, 0, 0), event("e3", "y", 2, 1, 0)]
    base = evaluation_v2.prequential_baselines(
        events,
        ("x", "y", "z"),
        trajectory_id="T",
        prediction_t_seconds=lesson_start_seconds(3),
        prediction_lesson_index=3,
        prior=p_b2.B2_PRIOR,
        frequency_strength=p_b2.B2_FREQUENCY_STRENGTH,
        alpha_strength=p_b2.B2_ALPHA_STRENGTH,
    )
    prevalence = (1 + 1) / (3 + 2)  # errors 1 of 3 assessable events
    assert base.prevalence["x"] == pytest.approx(prevalence)
    assert base.frequency["x"] == pytest.approx((1 + 5 * prevalence) / (2 + 5))
    assert base.frequency["y"] == pytest.approx((0 + 5 * prevalence) / (1 + 5))
    assert base.frequency["z"] == pytest.approx(prevalence)


def test_prior_constant_is_the_frozen_global_prior() -> None:
    assert abs(p_b2.B2_PRIOR - 110244 / 1291189) < 1e-15


def test_benchmark_does_not_modify_the_lp1_inputs() -> None:
    before = _sha256(LP1_A_EVENTS)
    p_b2.load_workload(("lp1-A-r1",), (1, 2, 3), p_b2.LP1_RUN_DIR)
    assert _sha256(LP1_A_EVENTS) == before


def test_output_guard_accepts_only_json_inside_the_fse_run_folder() -> None:
    script = _load_script()
    assert script.output_path_allowed(
        ROOT / "runs" / "fse-v1" / "benchmark" / "benchmark_p_b2.json"
    )
    assert not script.output_path_allowed(ROOT / "runs" / "longitudinal-pilot-v1" / "x.json")
    assert not script.output_path_allowed(ROOT / "runs" / "fse-v1" / "benchmark" / "x.txt")
    assert not script.output_path_allowed(ROOT / "docs" / "x.json")
    with pytest.raises(SystemExit):
        script.main(["--out", str(ROOT / "docs" / "not_allowed.json")])
    with pytest.raises(SystemExit):
        script.main(["--repetitions", "3"])


def test_recorded_output_path_is_the_declared_one() -> None:
    script = _load_script()
    assert script.DEFAULT_OUT == ROOT / "runs" / "fse-v1" / "benchmark" / "benchmark_p_b2.json"
    assert script.DEFAULT_OUT.parts[-3:] == ("fse-v1", "benchmark", "benchmark_p_b2.json")
