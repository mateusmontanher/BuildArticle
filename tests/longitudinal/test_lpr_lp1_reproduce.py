"""LP-R W2 LP1 reproduction script on a synthetic run directory (never LP1 data)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from scripts.lpr_lp1_reproduce import (
    JSON_NAME,
    LP1_RUN,
    MD_NAME,
    OutputLocationError,
    check_out_location,
    compute,
    main,
)

SUBJECTS = ("s1", "s2", "s3")
# (day, target subject, y) per trajectory: 2 lessons x 3 exercises
LESSONS: dict[str, list[tuple[int, str, int]]] = {
    "tA": [(1, "s1", 1), (1, "s2", 0), (1, "s3", 0), (2, "s1", 1), (2, "s2", 1), (2, "s3", 0)],
    "tD": [(1, "s1", 0), (1, "s2", 1), (1, "s3", 1), (2, "s1", 0), (2, "s2", 1), (2, "s3", 0)],
}
PROFILE = {"tA": "A", "tD": "D"}
SCORES: dict[str, dict[str, float]] = {
    "P": {"s1": 0.7, "s2": 0.4, "s3": 0.2},
    "JEV": {"s1": 0.6, "s2": 0.6, "s3": 0.1},
    "QWEN": {"s1": 0.5, "s2": 0.5, "s3": 0.5},
}


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def make_run(root: Path) -> Path:
    run = root / "fake-run"
    assoc: list[dict[str, Any]] = []
    for tid, lessons in LESSONS.items():
        events: list[dict[str, Any]] = []
        for i, (day, subject, y) in enumerate(lessons):
            events.append(
                {
                    "all_tags": [subject],
                    "day": day,
                    "duration_kind": "SIMULATED",
                    "duration_s": 10.0,
                    "event_id": f"{tid}/d{day:02d}/p{i:02d}",
                    "exercise_id": f"x{i}",
                    "lesson_id": f"{tid}/d{day:02d}",
                    "outcome_status": "INCORRECT" if y else "CORRECT",
                    "position": i,
                    "t_seconds": (day - 1) * 86400 + 32400 + 20 * i,
                    "target_subject": subject,
                    "trajectory_id": tid,
                    "y": y,
                }
            )
        _write_jsonl(run / "trajectories" / tid / "events.jsonl", events)
        for model, scores in SCORES.items():
            ordered = sorted(SUBJECTS, key=lambda s: (-scores[s], s))
            records = [
                {
                    "attempt": 1,
                    "record": {
                        "trajectory_id": tid,
                        "day": day,
                        "status": "OK",
                        "eligible_subject_ids": list(SUBJECTS),
                        "ordered_subject_ids": ordered,
                        "raw_scores": scores,
                    },
                }
                for day in (1, 2)
            ]
            _write_jsonl(run / "predictions" / model / f"{tid}.jsonl", records)
            for e in events:
                s = e["target_subject"]
                assoc.append(
                    {
                        "day": e["day"],
                        "model_key": model,
                        "prediction_status": "OK",
                        "profile_id": PROFILE[tid],
                        "raw_score": scores[s],
                        "risk": None if model == "JEV" else scores[s],
                        "subject_id": s,
                        "trajectory_id": tid,
                        "y": e["y"],
                    }
                )
    _write_jsonl(run / "evaluation" / "associations.jsonl", assoc)
    metrics = {
        "rule_set": "fake",
        "cells": [
            {
                "view": "FULL_INTENDED",
                "time": "all",
                "subject": None,
                "model": "QWEN",
                "profile": "ALL",
                "ranking": {"concordance_pooled": 0.75},
                "probabilistic": {},
            }
        ],
    }
    (run / "evaluation" / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    return run


def test_reproduction_on_synthetic_run(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    result = compute(run)
    s = result["corrected_summary"]
    # tA d1 rates s1=1,s2=0,s3=0 -> 2 pairs; d2 s1=1,s2=1,s3=0 -> 2 pairs
    # tD d1 s1=0,s2=1,s3=1 -> 2 pairs; d2 s1=0,s2=1,s3=0 -> 2 pairs
    assert s["P"]["pairs"] == 8 and s["P"]["by_profile"]["A"]["pairs"] == 4
    # P: tA all 4 correct; tD d1 (s2>s1 wrong, s3>s1 wrong), d2 (s2>s1 wrong, s2>s3 right)
    assert s["P"]["by_profile"]["A"]["concordance"] == 1.0
    assert s["P"]["by_profile"]["D"]["concordance"] == 0.25
    assert s["P"]["micro"] == pytest.approx(5 / 8)
    assert s["QWEN"]["micro"] == 0.5 and s["QWEN"]["prediction_tied_pairs"] == 8
    assert result["qwen_degeneracy"]["all_subject_degenerate_model_days"] == 4
    assert result["qwen_degeneracy"]["share_scores_equal_0_5"] == 1.0
    assert result["baselines"]["B0_NULL"]["summary"]["micro"] == 0.5
    assert result["corrected_metrics"]["JEV"]["probabilistic"]["status"] == "NOT_APPLICABLE"
    orig = result["lp1_original_reported"]["values"]["QWEN"]["ALL"]["concordance_pooled"]
    assert orig == 0.75  # original kept separate from corrected
    assert set(result["inputs_sha256"]) >= {"evaluation/associations.jsonl"}
    # B1 prevalence on lesson 2 of tA from prefix (1 error of 3): (1+1)/(3+2)
    b1 = result["baselines"]["B1_PREVALENCE"]["metrics"]["probabilistic"]
    assert b1["status"] == "EVALUABLE" and b1["n"] == 12


def test_main_writes_then_check_detects_changes(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    out = tmp_path / "out"
    assert main(["--run", str(run), "--out", str(out)]) == 0
    first = (out / JSON_NAME).read_bytes()
    assert (out / MD_NAME).exists()
    assert main(["--run", str(run), "--out", str(out), "--check"]) == 0
    assert main(["--run", str(run), "--out", str(out)]) == 0
    assert (out / JSON_NAME).read_bytes() == first  # deterministic
    (out / MD_NAME).write_text("tampered", encoding="utf-8")
    assert main(["--run", str(run), "--out", str(out), "--check"]) == 1


def test_refuses_output_inside_run(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    assert main(["--run", str(run), "--out", str(run / "evaluation")]) == 2
    assert not (run / "evaluation" / JSON_NAME).exists()
    with pytest.raises(OutputLocationError):
        check_out_location(LP1_RUN / "evaluation", run)
