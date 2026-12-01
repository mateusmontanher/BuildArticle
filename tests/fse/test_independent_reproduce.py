"""Tests of the clean-room reproduction tool (scripts/fse_independent_reproduce.py)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fse_independent_reproduce.py"
_spec = importlib.util.spec_from_file_location("fse_independent_reproduce", SCRIPT)
assert _spec and _spec.loader
ir = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ir)

SUBJECTS = ("s1", "s2", "s3", "s4")


def test_lesson_concordance_ties_and_credit() -> None:
    outcomes = {"s1": [1, 1], "s2": [1, 0], "s3": [0, 0], "s4": [0, None]}
    # rates: s1=1, s2=.5, s3=0, s4=0 -> s3/s4 observed tie; 5 comparable pairs
    scores = {"s1": 0.9, "s2": 0.9, "s3": 0.1, "s4": 0.5}
    c = ir.lesson_concordance(outcomes, scores)
    assert (c["pairs"], c["observed_ties"], c["prediction_ties"]) == (5, 1, 1)
    # s1>s2 tie .5; s1>s3 1; s1>s4 1; s2>s3 1; s2>s4 1
    assert c["credit"] == 4.5


def test_not_assessable_subject_excluded() -> None:
    c = ir.lesson_concordance(
        {"a": [None, None], "b": [1, 1], "c": [0, 0], "d": [0, 0]},
        {"a": 9.0, "b": 0.0, "c": 1.0, "d": 1.0},
    )
    assert c["n_observed_subjects"] == 3 and c["pairs"] == 2 and c["credit"] == 0.0


def _write_fixture(
    tmp: Path, *, drop: str | None = None, tamper: bool = False
) -> tuple[Path, Path, Path]:
    design = {"trajectories": {tid: {"n_lessons": 2} for tid in ir.TRAJECTORIES}}
    dpath = tmp / "design.json"
    dpath.write_text(json.dumps(design), encoding="utf-8")
    traj, preds = tmp / "traj", tmp / "preds"
    for i, tid in enumerate(ir.TRAJECTORIES):
        ldir = traj / "generation" / tid / "lessons"
        ldir.mkdir(parents=True)
        for k in (1, 2):
            day = 2 * k
            ys = [1, 1, 1, 0, 0, 0, 0, 0] if (i + k) % 2 else [0, 1, 1, 1, 0, 0, 1, 0]
            exps = [
                {
                    "subject_id": SUBJECTS[p // 2],
                    "observed_y": ys[p],
                    "lesson_index": k,
                    "elapsed_day": day,
                }
                for p in range(8)
            ]
            rec = {"trajectory_id": tid, "lesson_index": k, "elapsed_day": day, "exposures": exps}
            (ldir / f"d{k:03d}.json").write_text(json.dumps(rec), encoding="utf-8")
            if tid == drop and k == 2:
                continue
            probs = {s: round(0.1 + 0.2 * j + 0.01 * i, 4) for j, s in enumerate(SUBJECTS)}
            body = {
                "format": ir.COMMIT_FORMAT,
                "phase": ir.PRIMARY_PHASE,
                "trajectory_id": tid,
                "prediction_lesson_index": k,
                "prediction_timestamp_seconds": (day - 1) * ir.DAY_S + 100,
                "predictions": {
                    "P_FULL": {
                        "status": "OK",
                        "score_semantics": "PROBABILITY",
                        "risk_by_subject": probs,
                    },
                    "B0": {s: 0.0 for s in SUBJECTS},
                    "B1": dict(probs),
                    "B2": dict(probs),
                    "B3": dict(probs),
                    "JEV_V2_1": {s: 1 - v for s, v in probs.items()},
                    "DEEPSEEK_PROB": dict(probs),
                },
            }
            digest = hashlib.sha256(ir.canonical(body).encode("utf-8")).hexdigest()
            if tamper and tid == "A1-R1" and k == 1:
                digest = "0" * 64
            pdir = preds / tid
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / f"L{k:03d}.json").write_text(
                ir.canonical({"body": body, "sha256": digest}) + "\n", encoding="utf-8"
            )
    return traj, preds, dpath


def test_compute_complete_fixture(tmp_path: Path) -> None:
    traj, preds, design = _write_fixture(tmp_path)
    res = ir.compute(traj, preds, design)
    cov = res["coverage"]
    assert cov["expected_anchors_total"] == 16 and cov["common_intersection_anchors"] == 16
    inter = res["populations"]["common_intersection"]
    prim = inter["concordance"][ir.PRIMARY_SPEC]
    assert prim["P_FULL"]["macro"] is not None and prim["B0"]["micro"] == 0.5
    pc = inter["paired"][ir.PRIMARY_SPEC]["P_minus_B2"]
    assert pc["status"] == "EVALUABLE" and pc["estimate"] == 0.0
    jev = inter["paired"][ir.PRIMARY_SPEC]["P_minus_JEV_V2_1"]
    blocks = jev["replicate_blocks"]
    assert math.isclose(jev["estimate"], (blocks["R1"] + blocks["R2"]) / 2)
    assert math.isclose(jev["estimate"], jev["macro_A_minus_macro_B"])
    assert "JEV_V2_1" not in inter["probabilistic"] and "B0" not in inter["probabilistic"]
    assert inter["probabilistic"]["P_FULL"]["micro"]["n"] == 16 * 8


def test_missing_commit_and_bad_digest(tmp_path: Path) -> None:
    traj, preds, design = _write_fixture(tmp_path, drop="D1-R2", tamper=True)
    res = ir.compute(traj, preds, design)
    assert res["qa"]["commits"]["envelope_digest_failures"] == ["A1-R1/L001.json"]
    cov = res["coverage"]
    assert cov["anchors_with_primary_commit_total"] == 14
    assert cov["status_counts_by_model"]["P_FULL"]["MISSING"] == 2
    prim = res["populations"]["common_intersection"]["concordance"][ir.PRIMARY_SPEC]
    # both D1-R2 and A1-R1 keep one lesson, so every trajectory is still supported
    assert all(prim["P_FULL"]["trajectory"][t]["lessons"] >= 1 for t in ir.TRAJECTORIES)


def test_milestone_membership_is_right_closed() -> None:
    assert ir.in_spec((ir.CAL, 50, None), 40, 50) and not ir.in_spec((ir.CAL, 50, None), 40, 51)
    assert ir.in_spec((ir.CAL, None, (51, 100)), 1, 51) and ir.in_spec(
        (ir.CAL, None, (51, 100)), 1, 100
    )


@pytest.mark.parametrize("p,y", [(0.0, 1), (1.0, 0)])
def test_log_loss_clipped(p: float, y: int) -> None:
    out = ir.probabilistic([("A1-R1", p, y)])["micro"]
    assert math.isclose(out["log_loss"], -math.log(1e-6), rel_tol=1e-9) and out["n_clipped"] == 1
    assert out["brier"] == 1.0
