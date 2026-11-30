"""L5 analysis of the longitudinal pilot: simulator behaviour, operations/cost and acceptance.

Reads only pilot artifacts (sealed events, simulator request files, prediction records, ledger,
W7 metrics, W9 QA) and writes ``<run>/analysis/{simulator_analysis,cost_summary,acceptance}.json``
plus ``comparison_table.md``. P equivalent infrastructure cost uses an explicit assumption
(never observed): AWS EC2 c7i.large on-demand USD 0.08925/h for 2 vCPU (secondary source
instances.vantage.sh, updated 2026-11-30, region unverified) => USD 0.044625 per vCPU-hour.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

P_VCPU_HOUR_USD = 0.08925 / 2
P_PRICE_BASIS = (
    "ASSUMPTION: AWS EC2 c7i.large on-demand USD 0.08925/h / 2 vCPU (instances.vantage.sh, "
    "updated 2026-11-30, region not verified on aws.amazon.com); applied to measured CPU time"
)
JEV_USD_PER_TOKEN = 42e-9


def jl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text("utf-8-sig").splitlines() if x.strip()]


def q(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def rate(ys: list[int]) -> dict[str, Any]:
    return {"n": len(ys), "error_rate": (sum(ys) / len(ys)) if ys else None}


def simulator_analysis(run: Path, tids: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for tid in tids:
        ev = jl(run / "trajectories" / tid / "events.jsonl")
        ys = [e["y"] for e in ev if e["y"] is not None]
        windows = {
            f"{a:02d}-{a + 9:02d}": rate(
                [e["y"] for e in ev if a <= e["day"] <= a + 9 and e["y"] is not None]
            )
            for a in (1, 11, 21, 31, 41)
        }
        last: dict[str, int] = {}
        by_gap: dict[str, list[int]] = defaultdict(list)
        for e in sorted(ev, key=lambda x: x["t_seconds"]):
            s = e["target_subject"]
            gap = None if s not in last else e["day"] - last[s]
            if e["y"] is not None:
                key = (
                    "first_exposure"
                    if gap is None
                    else "same_day"
                    if gap == 0
                    else "1_day"
                    if gap == 1
                    else "2-3_days"
                    if gap <= 3
                    else "4-7_days"
                    if gap <= 7
                    else "8+_days"
                )
                by_gap[key].append(e["y"])
            for t in e["all_tags"]:
                last[t] = e["day"]
        gap_ge4 = by_gap["4-7_days"] + by_gap["8+_days"]
        # SENSITIVITY (not the pre-declared definition): gap since the last day on which the
        # subject was a TARGET on an earlier day (co-tag and same-day exposures ignored).
        last_target: dict[str, int] = {}
        target_gap_ge4: list[int] = []
        target_gap_le3: list[int] = []
        for d in range(1, 51):
            day_ev = [e for e in ev if e["day"] == d]
            for e in day_ev:
                s = e["target_subject"]
                if e["y"] is not None and s in last_target:
                    (target_gap_ge4 if d - last_target[s] >= 4 else target_gap_le3).append(e["y"])
            for e in day_ev:
                last_target[e["target_subject"]] = d
        desc: dict[str, list[int]] = defaultdict(list)
        sim_dir = run / "simulator" / tid
        by_eid = {(e["day"], e["exercise_id"]): e for e in ev}
        for d in range(1, 51):
            rq = sim_dir / f"d{d:02d}_request.json"
            if not rq.exists():
                continue
            doc = json.loads(rq.read_text("utf-8-sig"))
            items = json.loads(
                doc["lesson_instruction"].split("EXERCISES (JSON)")[1].split("Now write")[0]
            )
            for it in items:
                hit = by_eid.get((d, it["exercise_id"]))
                if hit is not None and hit["y"] is not None:
                    desc[it["mastery"]].append(hit["y"])
        durs = [e["duration_s"] for e in ev]
        out[tid] = {
            "n_events": len(ev),
            "outcome_status": dict(Counter(e["outcome_status"] for e in ev)),
            "assessable_fraction": len(ys) / len(ev) if ev else None,
            "error_prevalence": sum(ys) / len(ys) if ys else None,
            "by_window": windows,
            "first_half_vs_second_half": {
                "days_01_25": rate([e["y"] for e in ev if e["day"] <= 25 and e["y"] is not None]),
                "days_26_50": rate([e["y"] for e in ev if e["day"] > 25 and e["y"] is not None]),
            },
            "error_by_gap_since_last_exposure": {k: rate(v) for k, v in sorted(by_gap.items())},
            "error_gap_ge_4_days": rate(gap_ge4),
            "error_gap_ge_4_days_definition": (
                "PRE-DECLARED (C4): days since the subject's last exposure as target or co-tag"
            ),
            "sensitivity_target_only_gap": {
                "definition": "SENSITIVITY ONLY: days since last earlier day as target",
                "gap_ge_4": rate(target_gap_ge4),
                "gap_le_3": rate(target_gap_le3),
            },
            "error_by_mastery_descriptor_shown_to_haiku": {
                k: rate(v) for k, v in sorted(desc.items())
            },
            "duration_s": {
                "kind": "SIMULATED",
                "median": q(durs, 0.5),
                "p10": q(durs, 0.1),
                "p90": q(durs, 0.9),
                "mean": statistics.fmean(durs) if durs else None,
                "median_correct": q([e["duration_s"] for e in ev if e["y"] == 0], 0.5),
                "median_error": q([e["duration_s"] for e in ev if e["y"] == 1], 0.5),
            },
            "target_exposure_per_subject": dict(
                sorted(Counter(e["target_subject"] for e in ev).items())
            ),
        }
    return out


def load_records(run: Path) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    for f in sorted((run / "predictions").glob("*/*.jsonl")):
        for row in jl(f):
            rec = row.get("record", row)
            rec["_attempt"] = row.get("attempt")
            recs.append(rec)
    return recs


def effective(records: list[dict[str, Any]]) -> dict[tuple[str, str, int], dict[str, Any]]:
    """Last record per (model, trajectory, day) - the one used by the evaluation."""
    eff: dict[tuple[str, str, int], dict[str, Any]] = {}
    for r in records:
        eff[(r["model_key"], r["trajectory_id"], int(r["day"]))] = r
    return eff


def cost_summary(run: Path, tids: list[str]) -> dict[str, Any]:
    recs = load_records(run)
    by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in recs:
        by_model[r["model_key"]].append(r)
    models: dict[str, Any] = {}
    for m, rs in sorted(by_model.items()):
        lat = [float(r["latency_ms"]) for r in rs]
        u = [r["usage"] for r in rs]

        def tot(key: str, u: list[dict[str, Any]] = u) -> float | None:
            vals = [float(x[key]) for x in u if x.get(key) is not None]
            return math.fsum(vals) if vals else None

        cpu = tot("cpu_ms")
        entry: dict[str, Any] = {
            "records_all_attempts": len(rs),
            "status_counts": dict(Counter(r["status"] for r in rs)),
            "requests": tot("requests"),
            "primitive_evaluations": tot("primitive_evaluations"),
            "input_tokens": tot("input_tokens"),
            "output_tokens": tot("output_tokens"),
            "reasoning_tokens": tot("reasoning_tokens"),
            "cached_tokens": tot("cached_tokens"),
            "retries": tot("retries"),
            "cost_usd_observed": tot("cost_usd_observed"),
            "cost_usd_estimated": tot("cost_usd_estimated"),
            "latency_ms": {
                "mean": statistics.fmean(lat) if lat else None,
                "median": q(lat, 0.5),
                "p95": q(lat, 0.95),
                "max": max(lat) if lat else None,
            },
            "cpu_ms_total": cpu,
            "wall_ms_total": tot("wall_ms"),
        }
        if m == "P":
            entry["cost_usd_equivalent_infrastructure"] = (
                (cpu / 3_600_000.0) * P_VCPU_HOUR_USD if cpu is not None else None
            )
            entry["cost_basis"] = P_PRICE_BASIS
            entry["cpu_measurement_note"] = (
                "process_time is process-wide (includes concurrent Jev/Qwen threads) and ticks "
                "every ~15.6 ms on Windows: upper-bound-ish, coarse"
            )
        elif m == "JEV":
            entry["cost_basis"] = (
                "ESTIMATED: reported input tokens x USD 42 per billion (no billing field)"
            )
        elif m == "QWEN":
            entry["cost_basis"] = "OBSERVED: OpenRouter usage.cost (USD credits)"
        per_day: dict[str, dict[int, float]] = defaultdict(dict)
        for r in rs:
            uu = r["usage"]
            c = uu.get("cost_usd_observed")
            if c is None:
                c = uu.get("cost_usd_estimated")
            if c is None and m == "P" and uu.get("cpu_ms") is not None:
                c = uu["cpu_ms"] / 3_600_000.0 * P_VCPU_HOUR_USD
            if c is not None:
                per_day[r["trajectory_id"]][int(r["day"])] = (
                    per_day[r["trajectory_id"]].get(int(r["day"]), 0.0) + c
                )
        entry["cost_per_trajectory_usd"] = {t: math.fsum(v.values()) for t, v in per_day.items()}
        models[m] = entry
    budget_path = run / "ledger" / "budget.json"
    budget = json.loads(budget_path.read_text("utf-8-sig")) if budget_path.exists() else {}
    per_traj = {
        m: (
            statistics.fmean(e["cost_per_trajectory_usd"].values())
            if e["cost_per_trajectory_usd"]
            else None
        )
        for m, e in models.items()
    }
    return {
        "models": models,
        "ledger_budget_state": budget,
        "shared_overhead": {
            "SIMULATOR": "Claude Haiku 5.5 via Claude Code subagents (subscription): "
            "USD 0 API charge, 100 lessons, ~14k subagent tokens each (harness-reported); "
            "economic cost of the subscription not allocated",
            "CORRECTION_STAPLE_HARNESS_EVALUATION_STORAGE": "local CPU, not metered separately; "
            "common infrastructure, never attributed to competitors",
        },
        "expansion_estimate_per_additional_trajectory_usd": per_traj,
        "initial_costs": (
            "Historical data engineering and P training costs are not fully recorded (Haiku labels "
            "at USD 0 via subscription; earlier Jev runs in repo ledgers) - reported as incomplete"
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, default=Path("runs/longitudinal-pilot-v1"))
    args = ap.parse_args()
    run: Path = args.run_dir
    tids = sorted(p.name for p in (run / "trajectories").iterdir() if p.is_dir())
    out = run / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    sim = simulator_analysis(run, tids)
    cost = cost_summary(run, tids)
    (out / "simulator_analysis.json").write_text(json.dumps(sim, indent=1, sort_keys=True), "utf-8")
    (out / "cost_summary.json").write_text(json.dumps(cost, indent=1, sort_keys=True), "utf-8")
    print(
        json.dumps(
            {
                "simulator": {
                    t: (s["error_prevalence"], s["error_gap_ge_4_days"]) for t, s in sim.items()
                },
                "cost": {
                    m: (
                        e["cost_usd_observed"],
                        e["cost_usd_estimated"],
                        e.get("cost_usd_equivalent_infrastructure"),
                        e["latency_ms"]["median"],
                    )
                    for m, e in cost["models"].items()
                },
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
