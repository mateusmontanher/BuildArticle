"""W9 - parallel/sequential equivalence and predictor-perturbation invariance on the fakes.

The engine is imported here (TEST ONLY) to produce tiny synthetic runs; the comparisons and the
QA verdicts are computed by ``scripts/lp_independent_qa.py`` from the written artifacts.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

from buildarticle.longitudinal.contracts import (
    HistorySnapshot,
    LessonPlan,
    PredictionRecord,
    lesson_id,
    order_by_risk,
)
from buildarticle.longitudinal.engine import (
    GenerationComponents,
    ReplayConfig,
    RunLayout,
    TrajectorySpec,
    build_schedule,
    generate_trajectory,
    replay_predictions,
    run_live,
    write_schedule,
)
from buildarticle.longitudinal.mock_providers import (
    FakeBank,
    FakeCorrector,
    FakeOrdinalPredictor,
    FakeProbabilityPredictor,
    FakeSampler,
    FakeSimulator,
    fake_initial_state,
)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "lp_independent_qa.py"
TIDS = ("lp1-A-r1", "lp1-D-r1")
N_DAYS = 5
SEED = 11
TIMING_FIELDS = ("latency_ms",)
USAGE_TIMING_FIELDS = ("wall_ms", "cpu_ms", "phases_ms", "peak_memory_bytes")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lp_independent_qa_eq", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


qa = _load()


class ReversedProbability(FakeProbabilityPredictor):
    """Perturbed predictor: same interface, opposite risks."""

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        base = super().predict(snapshot)
        risk = {s: round(1.0 - p, 9) for s, p in (base.risk_by_subject or {}).items()}
        return PredictionRecord(
            **{
                **{f: getattr(base, f) for f in PredictionRecord.__dataclass_fields__},
                "ordered_subject_ids": order_by_risk(risk),
                "risk_by_subject": risk,
                "raw_scores": dict(risk),
            }
        )


def _adapters(delay: float = 0.0, perturbed: bool = False) -> list[Any]:
    p = (
        ReversedProbability("P", delay_s=delay)
        if perturbed
        else FakeProbabilityPredictor("P", delay_s=delay)
    )
    return [
        p,
        FakeOrdinalPredictor("JEV", delay_s=delay),
        FakeOrdinalPredictor("QWEN", delay_s=delay),
    ]


class PairedFakeSampler(FakeSampler):
    """Common random numbers like the frozen design: same replica => same schedule content."""

    def schedule(self, trajectory_id: str, seed: int) -> tuple[LessonPlan, ...]:
        shared = super().schedule("lp1-pair-" + trajectory_id.rsplit("-", 1)[1], seed)
        return tuple(
            replace(p, trajectory_id=trajectory_id, lesson_id=lesson_id(trajectory_id, p.day))
            for p in shared
        )


def _setup(root: Path) -> tuple[RunLayout, dict[str, Any], GenerationComponents, dict[str, Any]]:
    layout = RunLayout(root)
    bank = FakeBank()
    plans = build_schedule(PairedFakeSampler(bank, n_days=N_DAYS), TIDS, seed=SEED)
    write_schedule(layout, plans, seed=SEED)
    comps = GenerationComponents(bank, FakeSimulator(), FakeCorrector())
    specs = {t: TrajectorySpec(t, t.split("-")[1], N_DAYS, fake_initial_state()) for t in TIDS}
    return layout, dict(plans), comps, specs


def decoupled_run(root: Path, config: ReplayConfig, delay: float = 0.0) -> RunLayout:
    layout, plans, comps, specs = _setup(root)
    for t in TIDS:
        assert generate_trajectory(layout, specs[t], plans[t], comps).status == "SEALED"
    replay_predictions(layout, TIDS, _adapters(delay), config)
    return layout


def live_run(root: Path, *, perturbed: bool) -> RunLayout:
    layout, plans, comps, specs = _setup(root)
    run_live(layout, list(specs.values()), plans, comps, _adapters(perturbed=perturbed))
    return layout


def _strip_timing(line: str) -> str:
    row = json.loads(line)
    rec = row.get("record", row)
    for f in TIMING_FIELDS:
        rec.pop(f, None)
    for f in USAGE_TIMING_FIELDS:
        rec.get("usage", {}).pop(f, None)
    return json.dumps(row, sort_keys=True)


def _artifacts(root: Path, patterns: Sequence[str]) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for pattern in patterns:
        for p in sorted(root.glob(pattern)):
            out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


def _predictions(root: Path) -> dict[str, list[str]]:
    return {
        p.relative_to(root).as_posix(): [
            _strip_timing(x) for x in p.read_text("utf-8").splitlines() if x.strip()
        ]
        for p in sorted(root.glob("predictions/*/*.jsonl"))
    }


def test_parallel_equals_sequential(tmp_path: Path) -> None:
    seq = decoupled_run(
        tmp_path / "seq",
        ReplayConfig(concurrency={"P": 1, "JEV": 1, "QWEN": 1}, trajectory_workers=1),
    )
    par = decoupled_run(
        tmp_path / "par",
        ReplayConfig(concurrency={"P": 3, "JEV": 3, "QWEN": 3}, trajectory_workers=2),
        delay=0.002,
    )
    events = ("trajectories/*/events.jsonl", "trajectories/*/seal.json", "schedule/*")
    a, b = _artifacts(seq.root, events), _artifacts(par.root, events)
    assert a and a == b
    assert _predictions(seq.root) == _predictions(par.root)
    assoc = ("evaluation/associations.jsonl",)
    sa, pa = _artifacts(seq.root, assoc), _artifacts(par.root, assoc)
    assert sa and sa == pa


def test_predictor_perturbation_does_not_change_schedule_or_events(tmp_path: Path) -> None:
    base = live_run(tmp_path / "base", perturbed=False)
    pert = live_run(tmp_path / "pert", perturbed=True)
    invariant = (
        "schedule/*",
        "trajectories/*/events.jsonl",
        "trajectories/*/seal.json",
        "simulator/*/state_d*.json",
        "simulator/*/d*_corrections.json",
    )
    a, b = _artifacts(base.root, invariant), _artifacts(pert.root, invariant)
    assert a and a == b
    # sanity: the perturbation really changed the P outputs
    assert (
        _predictions(base.root)["predictions/P/lp1-A-r1.jsonl"]
        != _predictions(pert.root)["predictions/P/lp1-A-r1.jsonl"]
    )


def _qa(root: Path) -> dict[str, Any]:
    report: dict[str, Any] = qa.run_qa(
        root, bank_dir=root / "no-bank", p_model=root / "no-model.json", rebuild_schedule=False
    )
    return report


def _write_metrics(root: Path, values: dict[tuple[str, str], dict[str, Any]]) -> None:
    cells = []
    for (model, prof), res in values.items():
        cells.append(
            {
                "model": model,
                "profile": prof,
                "view": "FULL_INTENDED",
                "time": "all",
                "subject": None,
                "coverage": {"n_intended": res["n_intended"], "n_scored": res["n_scored"]},
                "probabilistic": {k: res.get(k) for k in ("micro_log_loss", "brier")},
                "ranking": {
                    "concordance_pooled": res["concordance_pooled"],
                    "concordance_credit": res["concordance_credit"],
                    "concordance_pairs": res["concordance_pairs"],
                    "auc": res["auc"],
                    "auc_by_trajectory": {
                        t: {"auc": v} for t, v in res["auc_by_trajectory"].items()
                    },
                },
            }
        )
    (root / "evaluation" / "metrics.json").write_text(json.dumps({"cells": cells}), "utf-8")


def test_metrics_check_matches_cells_and_flags_perturbation(tmp_path: Path) -> None:
    layout = decoupled_run(tmp_path / "run", ReplayConfig())
    run = qa.Run(layout.root, layout.root / "no-bank")
    values = qa.compute_metrics(
        qa.expected_associations(run),
        {"P": "PROBABILITY", "JEV": "ORDINAL", "QWEN": "ORDINAL"},
        ["A", "D"],
    )
    assert set(values) == {(m, p) for m in ("P", "JEV", "QWEN") for p in ("A", "D", "ALL")}
    assert "micro_log_loss" in values[("P", "ALL")] and "brier" not in values[("JEV", "ALL")]
    _write_metrics(layout.root, values)
    c8 = _qa(layout.root)["checks"]["8_metrics"]
    assert c8["status"] == "PASS" and c8["evidence"]["n_comparisons"] > 30
    values[("P", "A")]["brier"] += 1e-6  # beyond the 1e-9 tolerance
    _write_metrics(layout.root, values)
    c8 = _qa(layout.root)["checks"]["8_metrics"]
    assert c8["status"] == "FAIL"
    assert [(d["model"], d["metric"]) for d in c8["discrepancies"]] == [("P", "brier")]


def test_independent_qa_passes_on_fake_run_and_detects_tampering(tmp_path: Path) -> None:
    layout = decoupled_run(tmp_path / "run", ReplayConfig())
    report = _qa(layout.root)
    checks = report["checks"]
    for name in (
        "1_shared_history",
        "2_sampler",
        "3_simulator_isolation",
        "6_ranking_construction",
        "7_associations",
    ):
        assert checks[name]["status"] == "PASS", (name, checks[name]["discrepancies"])
    assert checks["4_correction"]["status"] == "NOT_APPLICABLE"
    assert checks["5_p_numerical"]["status"] == "NOT_APPLICABLE"
    assert checks["8_metrics"]["status"] == "NOT_AVAILABLE"
    assert checks["7_associations"]["evidence"]["n_stored"] == len(TIDS) * N_DAYS * 8 * 3

    # tamper 1: an association's rank -> check 7 fails
    bad = tmp_path / "bad_assoc"
    shutil.copytree(layout.root, bad)
    path = bad / "evaluation" / "associations.jsonl"
    lines = path.read_text("utf-8").splitlines()
    row = json.loads(lines[3])
    row["rank_position"] = (row["rank_position"] or 0) + 1
    lines[3] = json.dumps(row, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", "utf-8")
    assert _qa(bad)["checks"]["7_associations"]["status"] == "FAIL"

    # tamper 2: one sealed outcome flipped -> seal/snapshot ids no longer match (check 1)
    bad2 = tmp_path / "bad_event"
    shutil.copytree(layout.root, bad2)
    epath = bad2 / "trajectories" / TIDS[0] / "events.jsonl"
    elines = epath.read_text("utf-8").splitlines()
    e0 = json.loads(elines[0])
    e0["y"], e0["outcome_status"] = (1, "INCORRECT") if e0["y"] == 0 else (0, "CORRECT")
    elines[0] = json.dumps(e0, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    epath.write_text("\n".join(elines) + "\n", "utf-8")
    c1 = _qa(bad2)["checks"]["1_shared_history"]
    assert c1["status"] == "FAIL"
    issues = {d.get("issue") for d in c1["discrepancies"]}
    assert "seal mismatch" in issues and "snapshot_id" in issues
