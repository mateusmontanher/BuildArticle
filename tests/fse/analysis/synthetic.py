"""Synthetic FSE-1/FSE-2 directories for the FSE-3 analysis tests (never real FSE data).

The replay side mirrors ``replay.runner``: commits at ``predictions/<TID>/L<NNN>.json``, evaluations
in the ``fse-replay-evaluation-v1`` envelope, and the runner's CSV column names.

Eight trajectories with few lessons. Daily cells have lessons on days 1..6; irregular R1 has four
lessons on days 1, 30, 55, 90 and irregular R2 five lessons on days 1, 10, 49, 51, 100, so the
common lesson-index support is 4 and the calendar milestones differ from the lesson milestones.

Lesson 1 of A1-R1 is hand-built: target outcomes [1,1], [1,0], [0,0], [0,0] for its four sorted
subjects and P_FULL scores 0.9, 0.5, 0.5, 0.1, whose concordance is 4.5 / 5 = 0.9.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as c
from buildarticle.fse.replay.local import FORMAT, commit_predictions
from buildarticle.longitudinal.evaluation_v2 import concordance
from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import TargetAttempt, annotate_gaps

POOL = tuple(f"s{i:02d}" for i in range(1, 9))
DAYS = {
    "daily": {1: [1, 2, 3, 4, 5, 6], 2: [1, 2, 3, 4, 5, 6]},
    "irregular": {1: [1, 30, 55, 90], 2: [1, 10, 49, 51, 100]},
}
MODELS = ("P_FULL", "B0", "B1", "B2", "B3", "JEV_V2_1", "DEEPSEEK_PROB")
ROUTES = {"JEV_V2_1": "typesafe_jev", "DEEPSEEK_PROB": "openrouter_deepseek"}
SEMANTICS = {
    "P_FULL": "PROBABILITY",
    "B0": "NULL_CONSTANT_TIE",
    "B1": "PROBABILITY",
    "B2": "PROBABILITY",
    "B3": "PROBABILITY",
    "JEV_V2_1": "ORDINAL",
    "DEEPSEEK_PROB": "PROBABILITY",
}
SPECIAL = ("A1-R1", 1)
SPECIAL_OUTCOMES = ([1, 1], [1, 0], [0, 0], [0, 0])
SPECIAL_P = (0.9, 0.5, 0.5, 0.1)


def _tids() -> list[str]:
    return [f"{cell}-R{r}" for cell in c.ACTIVE_CELLS for r in c.ACTIVE_REPLICAS]


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")


def _lessons(tid: str) -> list[dict[str, Any]]:
    cell, rep = tid.split("-R")
    profile, calendar = cell[0], ("daily" if cell[1] == "1" else "irregular")
    days = DAYS[calendar][int(rep)]
    rng = random.Random(f"fixture-{tid}")
    base_error = 0.3 if profile == "A" else 0.45
    lessons: list[dict[str, Any]] = []
    for k, day in enumerate(days, start=1):
        subjects = sorted(POOL[(3 * k + j) % len(POOL)] for j in range(4))
        exposures = []
        for si, subject in enumerate(subjects):
            for rep_i in range(2):
                position = 2 * si + rep_i
                if (tid, k) == SPECIAL:
                    intended = SPECIAL_OUTCOMES[si][rep_i]
                    observed: int | None = intended
                else:
                    intended = 1 if rng.random() < base_error else 0
                    u = rng.random()
                    observed = None if u < 0.04 else (1 - intended if u < 0.12 else intended)
                exposures.append(
                    {
                        "lesson_index": k,
                        "elapsed_day": day,
                        "position": position,
                        "subject_id": subject,
                        "intended_y": intended,
                        "observed_y": observed,
                        "observed_status": {0: "CORRECT", 1: "INCORRECT", None: "NOT_ASSESSABLE"}[
                            observed
                        ],
                        "divergence": observed != intended,
                        "p_correct": round(1 - base_error + 0.01 * position, 6),
                    }
                )
        lessons.append({"k": k, "day": day, "exposures": exposures})
    attempts = [
        TargetAttempt(tid, cell[0], le["k"], le["day"], e["subject_id"], e["observed_y"])
        for le in lessons
        for e in le["exposures"]
    ]
    gaps = iter(annotate_gaps(attempts))
    for le in lessons:
        for e in le["exposures"]:
            g = next(gaps)
            e["target_gap"] = g.target_gap
            e["usage_gap"] = g.usage_gap
    return lessons


def _score(model: str, tid: str, k: int, subject: str, rate: float | None, pos: int) -> float:
    if (tid, k) == SPECIAL and model == "P_FULL":
        return SPECIAL_P[pos] if pos < len(SPECIAL_P) else 0.05
    r = 0.5 if rate is None else rate
    u = random.Random(f"{model}|{tid}|{k}|{subject}").random()
    if model == "P_FULL":
        return round(0.1 + 0.7 * r + 0.15 * u, 6)
    if model == "B0":
        return 0.0
    if model == "B1":
        return 0.3
    if model == "B2":
        return round(0.2 + 0.4 * r + 0.3 * u, 6)
    if model == "B3":
        return round(0.25 + 0.2 * r + 0.4 * u, 6)
    if model == "JEV_V2_1":
        return float(int(4 * u))
    return round(0.15 + 0.5 * r + 0.3 * u, 6)


def build_fixture(
    root: Path,
    *,
    write_commits: bool = True,
    drop: tuple[str, str, int] | None = None,
) -> dict[str, Path]:
    """Write trajectories, replay tables (+ optional commits), design and benchmark JSON."""
    traj_dir = root / "fse1" / "trajectories"
    replay = root / "fse2"
    pred_rows: list[dict[str, Any]] = []
    paid_rows: list[dict[str, Any]] = []
    design: dict[str, Any] = {"trajectories": {}}
    for tid in _tids():
        cell, rep = tid.split("-R")
        lessons = _lessons(tid)
        design["trajectories"][tid] = {"n_lessons": len(lessons)}
        for le in lessons:
            k, day = le["k"], le["day"]
            exposures = [
                {key: v for key, v in e.items() if key != "p_correct"} for e in le["exposures"]
            ]
            _write_json(
                traj_dir / "generation" / tid / "lessons" / f"d{k:03d}.json",
                {
                    "trajectory_id": tid,
                    "cell": cell,
                    "lesson_index": k,
                    "elapsed_day": day,
                    "exposures": exposures,
                },
            )
            trace = [
                {
                    "position": e["position"],
                    "target_subject": e["subject_id"],
                    "p_correct": e["p_correct"],
                    "intended_correct": e["intended_y"] == 0,
                    "y": e["observed_y"],
                }
                for e in le["exposures"]
            ]
            _write_json(
                traj_dir / "private" / tid / f"state_d{k:03d}.json",
                {"day_completed": k, "last_lesson_trace": trace},
            )
            outcomes: dict[str, list[int | None]] = {}
            for e in le["exposures"]:
                outcomes.setdefault(e["subject_id"], []).append(e["observed_y"])
            subjects = sorted(outcomes)
            extra = next(s for s in POOL if s not in outcomes)
            predictions: dict[str, dict[str, float]] = {}
            for model in MODELS:
                if drop == (model, tid, k):
                    continue
                scores: dict[str, float] = {}
                for pos, s in enumerate([*subjects, extra]):
                    obs = [y for y in outcomes.get(s, []) if y is not None]
                    rate = sum(obs) / len(obs) if obs else None
                    scores[s] = _score(model, tid, k, s, rate, pos)
                predictions[model] = scores
                for s, score in sorted(scores.items()):
                    pred_rows.append(
                        {
                            "trajectory": tid,
                            "cell": cell,
                            "profile": cell[0],
                            "calendar": "daily" if cell[1] == "1" else "irregular",
                            "replicate": int(rep),
                            "lesson_index": k,
                            "elapsed_day": day,
                            "model": model,
                            "subject_id": s,
                            "score": repr(score),
                            "rank_within_anchor": "",
                            "probability_or_null": repr(0.4 if model == "JEV_V2_1" else score),
                            "is_probability_valid": "True",  # adversarial for JEV_V2_1 and B0
                            "score_semantics": SEMANTICS[model],
                        }
                    )
            for model, base_in, out_tok, cost, lat in (
                ("JEV_V2_1", 1000 + 50 * k, 0, None, 0.5 + 0.01 * k),
                ("DEEPSEEK_PROB", 1200 + 60 * k, 30, 0.0001 + 1e-6 * k, 1.0 + 0.02 * k),
            ):
                if model not in predictions:
                    continue
                paid_rows.append(
                    {
                        "trajectory": tid,
                        "lesson": k,
                        "model": model,
                        "route": ROUTES[model],
                        "request_key": f"{model}-{tid}-{k}",
                        "input_tokens": base_in,
                        "output_tokens": out_tok,
                        "reasoning_tokens": 0,
                        "cached_input_tokens": 0,
                        "cost_usd_reported": "" if cost is None else repr(cost),
                        "from_cache": "False",
                        "latency_seconds": repr(lat),
                        "http_status": 200,
                        "reply_sha256": "",
                    }
                )
            if write_commits and drop is None:
                body = {
                    "format": FORMAT,
                    "phase": "PRIMARY_COMPLETE",
                    "trajectory_id": tid,
                    "prediction_lesson_index": k,
                    "prediction_timestamp_seconds": c.timestamp_s(day),
                    "predictions": {
                        "P_FULL": {
                            "status": "OK",
                            "score_semantics": "PROBABILITY",
                            "risk_by_subject": predictions["P_FULL"],
                            "latency_ms": 2.0,
                            "usage": {"wall_ms": 2.0 + k, "cpu_ms": 1.5},
                        },
                        **{m: predictions[m] for m in MODELS if m != "P_FULL"},
                    },
                    "paid_requests": {
                        "JEV_V2_1": {
                            "request_key": f"JEV_V2_1-{tid}-{k}",
                            "usage": {
                                "input_tokens": 1000 + 50 * k,
                                "output_tokens": 0,
                                "cost_usd": None,
                            },
                            "transport_observation": {
                                "wall_seconds": 0.5 + 0.01 * k,
                                "http_status": 200,
                            },
                        },
                        "DEEPSEEK_PROB": {
                            "request_key": f"DEEPSEEK_PROB-{tid}-{k}",
                            "usage": {
                                "input_tokens": 1200 + 60 * k,
                                "output_tokens": 30,
                                "cost_usd": 0.0001 + 1e-6 * k,
                            },
                            "transport_observation": {
                                "wall_seconds": 1.0 + 0.02 * k,
                                "http_status": 200,
                            },
                        },
                    },
                }
                digest = commit_predictions(replay / "predictions" / tid / f"L{k:03d}.json", body)
                evaluation = {
                    "prediction_sha256": digest,
                    "trajectory_id": tid,
                    "lesson_index": k,
                    "outcomes": outcomes,
                    "concordance": {},
                }
                for model in MODELS:
                    res = concordance(outcomes, predictions[model])
                    evaluation["concordance"][model] = {
                        "credit": res.credit,
                        "pairs": res.pairs,
                        "prediction_ties": res.prediction_ties,
                        "observed_ties": res.observed_ties,
                        "value": res.value,
                    }
                text = json.dumps(
                    evaluation, sort_keys=True, separators=(",", ":"), allow_nan=False
                )
                _write_json(
                    replay / "evaluations" / tid / f"L{k:03d}.json",
                    {
                        "format": "fse-replay-evaluation-v1",
                        "body": evaluation,
                        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    },
                )
    tables = replay / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    for name, rows in (("predictions_long.csv", pred_rows), ("paid_calls.csv", paid_rows)):
        with (tables / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    design_path = root / "design.json"
    _write_json(design_path, design)
    bench_path = root / "benchmark.json"
    _write_json(
        bench_path,
        {
            "schema": "fse-benchmark-p-b2-v1",
            "scope": "synthetic benchmark for tests",
            "models": {
                m: {
                    "per_prediction_cpu_ms": {"median": med, "mean": med},
                    "per_prediction_wall_ms": {"median": med * 1.1, "mean": med * 1.1},
                    "per_call_latency_s": {"median_s": med * 1.1e-3, "p95_s": med * 1.5e-3},
                    "throughput_predictions_per_s_wall": {"median": 1e3 / med},
                    "cost_basis": "MEASURED_LOCAL_CPU",
                }
                for m, med in (("P_FULL", 4.0), ("B2", 0.2))
            },
        },
    )
    return {
        "trajectories": traj_dir,
        "replay": replay,
        "design": design_path,
        "benchmark": bench_path,
    }
