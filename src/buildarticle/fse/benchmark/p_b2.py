"""Local CPU and wall-clock benchmark of P (frozen adapter) and B2 (frozen baseline).

Scope (stated in every output): these are MEASUREMENTS ON THIS MACHINE, with no network and no API
call.
They are not a hardware-equivalent benchmark of any API, competitor or provider, and they are not an
API
cost. Cost basis: ``MEASURED_LOCAL_CPU`` (unit: CPU seconds). Never compare them with invoices.

Inputs (read only): the LP1 trajectories ``runs/longitudinal-pilot-v1/trajectories/<tid>/``
(events.jsonl
and meta.json). Nothing is written under ``runs/longitudinal-*``.

Protocol per model:

1. One untimed pass warms up; three timed probe passes estimate the duration of one pass over the
   workload (one prediction call per snapshot of every trajectory; each call scores every eligible
   subject). The fastest probe is used, so batches tend to overshoot the target rather than
   undershoot.
2. A batch is ``reps`` consecutive passes, with ``reps = ceil(target / pass_seconds)`` and
   ``target = max(min_batch_seconds, BATCH_MARGIN_FACTOR * clock_resolution)``. The clock resolution
   is the
   larger of the measured wall and process-time resolutions, so each batch exceeds the clock
   resolution
   by the margin on both clocks.
3. ``warmup`` batches are discarded; ``repetitions`` batches are recorded (at least 5 by default).

Timers: ``time.perf_counter_ns`` for wall time and ``time.process_time_ns`` for CPU time. Both
resolutions
are MEASURED at run time and written to the output. Process CPU time includes the threads of the
numerical
library, so it is reported beside wall time and never instead of it.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import platform
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.stats import economics
from buildarticle.longitudinal import evaluation_v2
from buildarticle.longitudinal.adapters import p_adapter
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    lesson_start_seconds,
)
from buildarticle.longitudinal.history import event_from_dict

ROOT: Final = Path(__file__).resolve().parents[4]
LP1_RUN_DIR: Final = ROOT / "runs" / "longitudinal-pilot-v1"
DEFAULT_TRAJECTORIES: Final[tuple[str, ...]] = ("lp1-A-r1", "lp1-D-r1")
DEFAULT_DAYS: Final[tuple[int, ...]] = tuple(range(1, 51))

SCHEMA: Final = "fse-benchmark-p-b2-v1"
SCOPE_STATEMENT: Final = (
    "Local measurements on this machine only, without network and without any API call. Not a "
    "hardware-equivalent benchmark of any API, competitor or provider, and not an API cost. "
    "Cost basis MEASURED_LOCAL_CPU (CPU seconds)."
)

B2_PRIOR: Final = 0.08538176827714611
"""LP-R freeze prior (110244 / 1291189), used by B2's shrinkage toward the prevalence."""
B2_FREQUENCY_STRENGTH: Final = 5.0
"""B2 = smoothed frequency with force k = 5 toward B1 (design_v1.json)."""
B2_ALPHA_STRENGTH: Final = 10.0

DEFAULT_REPETITIONS: Final = 7
DEFAULT_WARMUP: Final = 2
DEFAULT_MIN_BATCH_SECONDS: Final = 0.05
BATCH_MARGIN_FACTOR: Final = 20
"""Minimum batch length in clock resolutions, on both clocks (when enforced)."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    trajectory_id: str
    snapshot: HistorySnapshot

    @property
    def history_events(self) -> int:
        return len(self.snapshot.events)


def measure_clock_resolution(samples: int = 2000, process_steps: int = 20) -> dict[str, Any]:
    """Measured resolution of the two clocks: the smallest and median positive increments
    observed."""
    perf = [time.perf_counter_ns() for _ in range(samples)]
    perf_steps = [b - a for a, b in zip(perf, perf[1:], strict=False) if b > a]
    if not perf_steps:
        raise RuntimeError("perf_counter_ns did not advance during the probe")
    steps: list[int] = []
    last = time.process_time_ns()
    deadline = time.perf_counter() + 5.0
    while len(steps) < process_steps and time.perf_counter() < deadline:
        now = time.process_time_ns()
        if now != last:
            steps.append(now - last)
            last = now
    return {
        "perf_counter_ns": {
            "min_step_ns": min(perf_steps),
            "median_step_ns": statistics.median(perf_steps),
            "probe_samples": samples,
        },
        "process_time_ns": {
            "min_step_ns": min(steps) if steps else None,
            "median_step_ns": statistics.median(steps) if steps else None,
            "observed_steps": len(steps),
        },
        "method": "consecutive reads; smallest and median positive increments observed",
    }


def resolution_seconds(clock: Mapping[str, Any]) -> float:
    """The binding clock resolution in seconds: the larger of the two medians (wall, process)."""
    wall = float(clock["perf_counter_ns"]["median_step_ns"]) / 1e9
    proc_ns = clock["process_time_ns"]["median_step_ns"]
    proc = float(proc_ns) / 1e9 if proc_ns else wall
    return max(wall, proc)


def load_workload(
    trajectory_ids: Sequence[str], days: Sequence[int], run_dir: Path = LP1_RUN_DIR
) -> dict[str, list[Snapshot]]:
    """Snapshots (one per day) of each trajectory, built from the LP1 event files (read only)."""
    workload: dict[str, list[Snapshot]] = {}
    for tid in trajectory_ids:
        base = run_dir / "trajectories" / tid
        meta = json.loads((base / "meta.json").read_text(encoding="utf-8"))
        eligible = tuple(meta["eligible_subject_ids"])
        if list(eligible) != sorted(set(eligible)):
            raise ValueError(f"{tid}: eligible subjects must be sorted and unique")
        events: list[HistoricalEvent] = []
        with (base / "events.jsonl").open("r", encoding="utf-8") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped:
                    events.append(event_from_dict(json.loads(stripped)))
        events.sort(key=lambda e: (e.day, e.position))
        snaps: list[Snapshot] = []
        for day in days:
            if not 1 <= day <= int(meta["n_days"]):
                raise ValueError(f"day {day} outside the trajectory's {meta['n_days']} days")
            prefix = tuple(e for e in events if e.day < day)
            snap = HistorySnapshot(
                trajectory_id=tid,
                as_of_day=day,
                prediction_t_seconds=lesson_start_seconds(day),
                eligible_subject_ids=eligible,
                events=prefix,
            )
            snaps.append(Snapshot(tid, snap))
        workload[tid] = snaps
    return workload


def _flatten(workload: Mapping[str, Sequence[Snapshot]]) -> list[Snapshot]:
    return [s for tid in sorted(workload) for s in workload[tid]]


def p_call(adapter: p_adapter.PAdapter, item: Snapshot) -> bool:
    """One P prediction; True when the status is OK and every subject has a finite probability."""
    record = adapter.predict(item.snapshot)
    risk = record.risk_by_subject or {}
    return (
        record.status == "OK"
        and set(risk) == set(item.snapshot.eligible_subject_ids)
        and all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in risk.values())
    )


def b2_call(item: Snapshot) -> bool:
    """One B2 prediction: the frozen ``prequential_baselines`` frequency component."""
    snap = item.snapshot
    base = evaluation_v2.prequential_baselines(
        snap.events,
        snap.eligible_subject_ids,
        trajectory_id=snap.trajectory_id,
        prediction_t_seconds=snap.prediction_t_seconds,
        prediction_lesson_index=snap.as_of_day,
        prior=B2_PRIOR,
        frequency_strength=B2_FREQUENCY_STRENGTH,
        alpha_strength=B2_ALPHA_STRENGTH,
    )
    values = base.frequency
    return set(values) == set(snap.eligible_subject_ids) and all(
        math.isfinite(v) and 0.0 <= v <= 1.0 for v in values.values()
    )


def _summary(values: Sequence[float]) -> dict[str, float]:
    return {
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
    }


def run_model(
    label: str,
    call: Callable[[Snapshot], bool],
    items: Sequence[Snapshot],
    *,
    repetitions: int,
    warmup: int,
    min_batch_seconds: float,
    enforce_margin: bool,
    clock: Mapping[str, Any],
) -> dict[str, Any]:
    """Time one model: calibration, warm-up batches, then ``repetitions`` recorded batches."""
    per_call_s: list[float] = []

    def one_pass(record_calls: bool) -> int:
        for item in items:
            t0 = time.perf_counter_ns()
            valid = call(item)
            t1 = time.perf_counter_ns()
            if record_calls:
                per_call_s.append((t1 - t0) / 1e9)
            if not valid:
                raise RuntimeError(
                    f"{label}: invalid output for {item.trajectory_id} "
                    f"day {item.snapshot.as_of_day}"
                )
        return len(items)

    one_pass(False)  # untimed first pass (cold caches, lazy imports)
    probes: list[float] = []
    for _ in range(3):
        t0 = time.perf_counter_ns()
        one_pass(False)
        probes.append((time.perf_counter_ns() - t0) / 1e9)
    # The fastest probe gives the most repetitions, so batches tend to overshoot rather than
    # undershoot.
    pass_seconds = min(probes)
    resolution = resolution_seconds(clock)
    target = (
        max(min_batch_seconds, BATCH_MARGIN_FACTOR * resolution)
        if enforce_margin
        else min_batch_seconds
    )
    reps = max(1, math.ceil(target / pass_seconds)) if pass_seconds > 0 else 1

    for _ in range(warmup):
        for _ in range(reps):
            one_pass(False)

    batch_wall: list[float] = []
    batch_cpu: list[float] = []
    batch_predictions: list[int] = []
    for _ in range(repetitions):
        w0 = time.perf_counter_ns()
        c0 = time.process_time_ns()
        n = 0
        for _ in range(reps):
            n += one_pass(True)
        c1 = time.process_time_ns()
        w1 = time.perf_counter_ns()
        batch_wall.append((w1 - w0) / 1e9)
        batch_cpu.append((c1 - c0) / 1e9)
        batch_predictions.append(n)

    perf_res = float(clock["perf_counter_ns"]["median_step_ns"]) / 1e9
    proc_ns = clock["process_time_ns"]["median_step_ns"]
    proc_res = float(proc_ns) / 1e9 if proc_ns else perf_res
    exceeds = (
        min(batch_wall) >= BATCH_MARGIN_FACTOR * perf_res
        and min(batch_cpu) >= BATCH_MARGIN_FACTOR * proc_res
    )
    return {
        "calls_per_pass": len(items),
        "reps_per_batch": reps,
        "predictions_per_batch": batch_predictions[0],
        "pass_seconds_estimate": pass_seconds,
        "target_batch_seconds": target,
        "margin_enforced": enforce_margin,
        "warmup_batches": warmup,
        "repetitions": repetitions,
        "batch_wall_s": batch_wall,
        "batch_cpu_s": batch_cpu,
        "batch_predictions": batch_predictions,
        "batch_exceeds_clock_resolution": exceeds,
        "per_prediction_wall_ms": _summary(
            [w / p * 1e3 for w, p in zip(batch_wall, batch_predictions, strict=True)]
        ),
        "per_prediction_cpu_ms": _summary(
            [c / p * 1e3 for c, p in zip(batch_cpu, batch_predictions, strict=True)]
        ),
        "throughput_predictions_per_s_wall": _summary(
            [p / w for w, p in zip(batch_wall, batch_predictions, strict=True)]
        ),
        "per_call_latency_s": economics.latency_summary(per_call_s),
        "cost_basis": "MEASURED_LOCAL_CPU",
        "cost_unit": "cpu_seconds",
        "cost_usd": None,
    }


def run_benchmark(
    *,
    run_dir: Path = LP1_RUN_DIR,
    trajectory_ids: Sequence[str] = DEFAULT_TRAJECTORIES,
    days: Sequence[int] = DEFAULT_DAYS,
    repetitions: int = DEFAULT_REPETITIONS,
    warmup: int = DEFAULT_WARMUP,
    min_batch_seconds: float = DEFAULT_MIN_BATCH_SECONDS,
    enforce_margin: bool = True,
    clock_samples: int = 2000,
    model_path: Path = p_adapter.MODEL_PATH,
) -> dict[str, Any]:
    """Measure P and B2 on the LP1 workload and return the benchmark document."""
    if repetitions < 1 or warmup < 0 or min_batch_seconds < 0:
        raise ValueError("repetitions >= 1, warmup >= 0 and min_batch_seconds >= 0 are required")
    frozen = p_adapter.load_frozen_model(model_path)  # hash-checked against the frozen reference
    adapter = p_adapter.PAdapter(frozen, measure_memory=False)
    workload = load_workload(trajectory_ids, days, run_dir)
    items = _flatten(workload)
    if not items:
        raise ValueError("empty workload")
    clock = measure_clock_resolution(samples=clock_samples)
    history_sizes = [s.history_events for s in items]
    common: dict[str, Any] = {
        "repetitions": repetitions,
        "warmup": warmup,
        "min_batch_seconds": min_batch_seconds,
        "enforce_margin": enforce_margin,
        "clock": clock,
    }
    p_block = run_model("P_FULL", lambda item: p_call(adapter, item), items, **common)
    p_block.update(
        {
            "model_key": "P_FULL",
            "model_id": adapter.model_id,
            "model_sha256": frozen.sha256,
            "model_sha256_verified_against_frozen": frozen.sha256 == p_adapter.FROZEN_MODEL_SHA256,
            "adapter_version": p_adapter.ADAPTER_VERSION,
            "measure_memory": False,
        }
    )
    b2_block = run_model("B2", b2_call, items, **common)
    b2_block.update(
        {
            "model_key": "B2",
            "definition": (
                "smoothed frequency, force k = 5 toward B1 (frozen prequential_baselines)"
            ),
            "prior": B2_PRIOR,
            "frequency_strength": B2_FREQUENCY_STRENGTH,
            "alpha_strength": B2_ALPHA_STRENGTH,
        }
    )
    recorded = sum(sum(p["batch_predictions"]) for p in (p_block, b2_block))
    return {
        "schema": SCHEMA,
        "scope": SCOPE_STATEMENT,
        "network_calls": 0,
        "api_calls": 0,
        "generated_at_utc": _dt.datetime.now(tz=_dt.UTC).isoformat(timespec="seconds"),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "clock": clock,
        "clock_resolution_used_s": resolution_seconds(clock),
        "inputs": {
            "run_dir": "runs/longitudinal-pilot-v1 (read only)",
            "trajectories": list(trajectory_ids),
            "days": list(days),
            "calls_per_pass": len(items),
            "subject_scores_per_call": len(items[0].snapshot.eligible_subject_ids),
            "history_events_per_snapshot": {
                "min": min(history_sizes),
                "median": statistics.median(history_sizes),
                "max": max(history_sizes),
            },
        },
        "settings": {
            "repetitions": repetitions,
            "warmup": warmup,
            "min_batch_seconds": min_batch_seconds,
            "enforce_margin": enforce_margin,
            "margin_factor": BATCH_MARGIN_FACTOR,
        },
        "models": {"P_FULL": p_block, "B2": b2_block},
        "predictions_recorded_total": recorded,
    }
