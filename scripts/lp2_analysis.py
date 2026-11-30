"""LP2 scientific analysis (post-execution; never feeds back into any model or the simulator).

    python scripts/lp2_analysis.py --run-dir RUN --freeze FREEZE.json --out RUN/analysis

Reads sealed trajectories, full-history predictions, ablation outputs, ledgers and (for the
simulator-validity section only) private simulator traces; writes metrics.json and tables.
Every formula, window, anchor, baseline and C4-V2 rule is taken from the frozen manifest.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import SECONDS_PER_DAY, HistoricalEvent
from buildarticle.longitudinal.evaluation_v2 import prequential_baselines
from buildarticle.longitudinal.history import TrajectoryStore
from buildarticle.longitudinal.scientific_v2 import (
    ModelDayScores,
    ScoredOutcome,
    evaluate_model,
    target_depths_from_events,
)
from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import TargetAttempt, annotate_gaps

BASELINES = ("B0_null", "B1_prevalence", "B2_frequency", "B3_alpha")


def elapsed(t_seconds: int) -> int:
    return t_seconds // SECONDS_PER_DAY + 1


def load_predictions(run_dir: Path, model: str, tid: str) -> dict[int, dict[str, Any]]:
    path = run_dir / "predictions" / model / f"{tid}.jsonl"
    out: dict[int, dict[str, Any]] = {}
    if not path.exists():
        return out
    for line in path.read_text("utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)["record"]
        day = int(rec["day"])
        if day not in out or out[day]["status"] != "OK" or rec["status"] == "OK":
            out[day] = rec
    return out


def record_scores(rec: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, float] | None]:
    raw = {str(k): float(v) for k, v in (rec.get("raw_scores") or {}).items()}
    probs = rec.get("risk_by_subject")
    if rec.get("score_semantics") != "PROBABILITY":
        probs = None
    return raw, ({str(k): float(v) for k, v in probs.items()} if probs else None)


def baseline_scores(
    prefix: Sequence[HistoricalEvent],
    subjects: Sequence[str],
    *,
    tid: str,
    t_pred: int,
    lesson: int,
    cfg: Mapping[str, Any],
) -> dict[str, tuple[dict[str, float], dict[str, float] | None]]:
    b = prequential_baselines(
        prefix,
        subjects,
        trajectory_id=tid,
        prediction_t_seconds=t_pred,
        prediction_lesson_index=lesson,
        prior=float(cfg["B3_alpha"]["prior"]),
        frequency_strength=float(cfg["B2_frequency"]["strength"]),
        alpha_strength=float(cfg["B3_alpha"]["m"]),
    )
    return {
        "B0_null": (dict(b.null), None),
        "B1_prevalence": (dict(b.prevalence), dict(b.prevalence)),
        "B2_frequency": (dict(b.frequency), dict(b.frequency)),
        "B3_alpha": (dict(b.alpha), dict(b.alpha)),
    }


def scored_rows(
    tid: str,
    profile: str,
    model: str,
    lesson_events: Sequence[HistoricalEvent],
    scores: Mapping[str, float],
    probs: Mapping[str, float] | None,
) -> list[ScoredOutcome]:
    return [
        ScoredOutcome(
            trajectory_id=tid,
            profile_id=profile,
            model_key=model,
            lesson_index=e.day,
            elapsed_day=elapsed(e.t_seconds),
            subject_id=e.target_subject,
            score=scores[e.target_subject],
            probability=None if probs is None else probs[e.target_subject],
            y=e.y,
        )
        for e in lesson_events
    ]


def usage_cost(rec: Mapping[str, Any]) -> tuple[float | None, str]:
    u = rec.get("usage") or {}
    if u.get("cost_usd_observed") is not None:
        return float(u["cost_usd_observed"]), "observed"
    if u.get("cost_usd_estimated") is not None:
        return float(u["cost_usd_estimated"]), "estimated"
    return None, "unavailable"


def summarize_ops(
    recs: Sequence[Mapping[str, Any]], p_cpu_usd_per_s: float | None
) -> dict[str, Any]:
    costs, kinds, lat, inp, out, rsn, cpu, wall = [], defaultdict(int), [], [], [], [], [], []
    retries = 0
    for r in recs:
        c, kind = usage_cost(r)
        kinds[kind] += 1
        if c is not None:
            costs.append(c)
        u = r.get("usage") or {}
        if r.get("latency_ms") is not None:
            lat.append(float(r["latency_ms"]))
        for key, bucket in (
            ("input_tokens", inp),
            ("output_tokens", out),
            ("reasoning_tokens", rsn),
        ):
            if u.get(key) is not None:
                bucket.append(int(u[key]))
        if u.get("cpu_ms") is not None:
            cpu.append(float(u["cpu_ms"]))
        if u.get("wall_ms") is not None:
            wall.append(float(u["wall_ms"]))
        retries += int(u.get("retries") or 0)
    doc: dict[str, Any] = {
        "calls": len(recs),
        "cost_usd_total": math.fsum(costs) if costs else None,
        "cost_basis_counts": dict(kinds),
        "latency_ms_mean": statistics.fmean(lat) if lat else None,
        "latency_ms_p50": statistics.median(lat) if lat else None,
        "latency_ms_max": max(lat) if lat else None,
        "input_tokens_total": sum(inp) if inp else None,
        "input_tokens_mean": statistics.fmean(inp) if inp else None,
        "output_tokens_total": sum(out) if out else None,
        "reasoning_tokens_total": sum(rsn) if rsn else None,
        "retries": retries,
        "status_counts": {
            s: sum(1 for r in recs if r["status"] == s) for s in sorted({r["status"] for r in recs})
        },
    }
    if cpu:
        doc["cpu_ms_total"] = math.fsum(cpu)
        doc["cpu_ms_mean"] = statistics.fmean(cpu)
        if p_cpu_usd_per_s is not None:
            doc["estimated_cost_usd_from_cpu"] = math.fsum(cpu) / 1000.0 * p_cpu_usd_per_s
    if wall:
        doc["wall_ms_mean"] = statistics.fmean(wall)
    return doc


def c4_analysis(
    events_by_tid: Mapping[str, Sequence[HistoricalEvent]],
    profile_of: Mapping[str, str],
    traces: Mapping[str, Sequence[Mapping[str, Any]]],
    rule: Mapping[str, Any],
) -> dict[str, Any]:
    trace_index = {
        (t["trajectory_id"], int(t["day"]), int(t["position"])): t
        for rows in traces.values()
        for t in rows
    }
    attempts: list[TargetAttempt] = []
    for tid, events in events_by_tid.items():
        for e in events:
            tr = trace_index.get((tid, e.day, e.position))
            attempts.append(
                TargetAttempt(
                    trajectory=tid,
                    profile=profile_of[tid],
                    lesson_index=e.day,
                    elapsed_day=elapsed(e.t_seconds),
                    target=e.target_subject,
                    outcome=e.y,
                    expected_error=None if tr is None else 1.0 - float(tr["p_correct"]),
                    intended_error=None if tr is None else not bool(tr["intended_correct"]),
                )
            )
    rows = annotate_gaps(attempts)
    lo_short, hi_short = rule["short_gap_days"]
    min_long = int(rule["long_gap_min_days"])

    def rate(sel: Sequence[Any]) -> tuple[float | None, int]:
        ys = [r.attempt.outcome for r in sel if r.attempt.outcome is not None]
        return (sum(ys) / len(ys) if ys else None), len(ys)

    out: dict[str, Any] = {"profiles": {}}
    F: dict[str, float | None] = {}
    support_ok = True
    for p in sorted(set(profile_of.values())):
        sub = [r for r in rows if r.attempt.profile == p]
        short = [
            r for r in sub if r.target_gap is not None and lo_short <= r.target_gap <= hi_short
        ]
        long_ = [r for r in sub if r.target_gap is not None and r.target_gap >= min_long]
        first = [r for r in sub if r.target_gap is None]
        rs, ns = rate(short)
        rl, nl = rate(long_)
        rf, nf = rate(first)
        F[p] = None if rs is None or rl is None else rl - rs
        if min(ns, nl) < int(rule["min_assessable_per_cell"]):
            support_ok = False
        bins = {}
        for name, sel in (
            ("first", first),
            ("1", [r for r in sub if r.target_gap == 1]),
            ("2-3", [r for r in sub if r.target_gap is not None and 2 <= r.target_gap <= 3]),
            ("4-7", [r for r in sub if r.target_gap is not None and 4 <= r.target_gap <= 7]),
            ("8+", [r for r in sub if r.target_gap is not None and r.target_gap >= 8]),
        ):
            rr, nn = rate(sel)
            exp = [r.attempt.expected_error for r in sel if r.attempt.expected_error is not None]
            inten = [r.attempt.intended_error for r in sel if r.attempt.intended_error is not None]
            bins[name] = {
                "assessable": nn,
                "observed_error_rate": rr,
                "model_expected_error_rate": statistics.fmean(exp) if exp else None,
                "intended_error_rate": (sum(inten) / len(inten)) if inten else None,
            }
        strata = {}
        for period in ("1-25", "26-50"):
            for depth in ("1-3", "4+"):

                def keep(r: Any, period: str = period, depth: str = depth) -> bool:
                    in_period = (
                        r.attempt.lesson_index <= 25
                        if period == "1-25"
                        else r.attempt.lesson_index > 25
                    )
                    in_depth = (
                        r.previous_exposures <= 3 if depth == "1-3" else r.previous_exposures >= 4
                    )
                    return bool(in_period and in_depth)

                s_rate, s_n = rate([r for r in short if keep(r)])
                l_rate, l_n = rate([r for r in long_ if keep(r)])
                strata[f"period {period} | prior exposures {depth}"] = {
                    "short_rate": s_rate,
                    "short_n": s_n,
                    "long_rate": l_rate,
                    "long_n": l_n,
                    "F": None if s_rate is None or l_rate is None else l_rate - s_rate,
                }
        assess = [r for r in sub if r.attempt.outcome is not None]
        disagreements = sum(
            1
            for r in assess
            if r.attempt.intended_error is not None
            and r.attempt.outcome != int(r.attempt.intended_error)
        )
        by_subject = {}
        for s in sorted({r.attempt.target for r in sub}):
            rs_, ns_ = rate([r for r in short if r.attempt.target == s])
            rl_, nl_ = rate([r for r in long_ if r.attempt.target == s])
            by_subject[s] = {"short_n": ns_, "short_rate": rs_, "long_n": nl_, "long_rate": rl_}
        out["profiles"][p] = {
            "overall_error_rate": rate(sub)[0],
            "assessable": rate(sub)[1],
            "short": {"rate": rs, "n": ns},
            "long": {"rate": rl, "n": nl},
            "first_exposure": {"rate": rf, "n": nf},
            "F": F[p],
            "bins": bins,
            "strata_period_x_depth": strata,
            "intended_observed_disagreements": disagreements,
            "intended_observed_pairs": sum(
                1 for r in assess if r.attempt.intended_error is not None
            ),
            "by_subject": by_subject,
        }
    fa, fd = F.get("A"), F.get("D")
    interaction = None if fa is None or fd is None else fd - fa
    # stratified interaction: mean over strata where both profiles have F
    strat_I = []
    for key in out["profiles"]["A"]["strata_period_x_depth"]:
        a = out["profiles"]["A"]["strata_period_x_depth"][key]["F"]
        d = out["profiles"]["D"]["strata_period_x_depth"][key]["F"]
        if a is not None and d is not None:
            strat_I.append(d - a)
    stratified = statistics.fmean(strat_I) if strat_I else None
    # subject-cluster bootstrap (descriptive only)
    rng = random.Random(int(rule["bootstrap_seed"]))
    subjects = sorted({r.attempt.target for r in rows})
    boots = []
    for _ in range(int(rule["bootstrap_replicates"])):
        draw = [rng.choice(subjects) for _ in subjects]
        vals = {}
        for p in ("A", "D"):
            sh, lg = [], []
            for s in draw:
                for r in rows:
                    if r.attempt.profile != p or r.attempt.target != s or r.attempt.outcome is None:
                        continue
                    if r.target_gap is not None and lo_short <= r.target_gap <= hi_short:
                        sh.append(r.attempt.outcome)
                    elif r.target_gap is not None and r.target_gap >= min_long:
                        lg.append(r.attempt.outcome)
            vals[p] = (sum(lg) / len(lg) - sum(sh) / len(sh)) if sh and lg else None
        if vals["A"] is not None and vals["D"] is not None:
            boots.append(vals["D"] - vals["A"])
    boots.sort()
    ci = [boots[int(0.05 * len(boots))], boots[int(0.95 * len(boots)) - 1]] if boots else None
    thr = float(rule["min_relevant_interaction"])
    fd_min = float(rule["min_F_D"])
    if not support_ok or interaction is None:
        verdict = "NOT_EVALUABLE"
    elif interaction >= thr and fd is not None and fd >= fd_min and (stratified or 0) > 0:
        verdict = "MET"
    elif interaction < 0 or (fd is not None and fd <= 0):
        verdict = "NOT_MET"
    else:
        verdict = "INCONCLUSIVE"
    out.update(
        {
            "F_A": fa,
            "F_D": fd,
            "I_forgetting": interaction,
            "I_stratified_period_x_depth": stratified,
            "bootstrap_subject_cluster_90ci": ci,
            "bootstrap_note": "descriptive; one trajectory per profile, subjects resampled",
            "support_ok": support_ok,
            "verdict": verdict,
            "rule": dict(rule),
        }
    )
    return out


def ledger_summary(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"status": "MISSING"}
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute(
            "SELECT component,status,COUNT(*),COALESCE(SUM(reserved),0),COALESCE(SUM(charged),0) "
            "FROM reservations GROUP BY component,status"
        ).fetchall()
        refused = db.execute("SELECT COUNT(*) FROM events WHERE kind='refused'").fetchone()[0]
    finally:
        db.close()
    return {
        "groups": [
            {"component": c, "status": s, "n": n, "reserved_usd": r / 1e9, "charged_usd": ch / 1e9}
            for c, s, n, r, ch in rows
        ],
        "refused_events": refused,
    }


def _fmt(v: Any, nd: int = 4) -> str:
    if v is None:
        return "N/A"
    return f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def write_exports(
    out: Path,
    run: Path,
    doc: dict[str, Any],
    events_by_tid: Mapping[str, Sequence[HistoricalEvent]],
    profile_of: Mapping[str, str],
    models: Sequence[str],
    freeze: Mapping[str, Any],
) -> None:
    """Evidence files: outcomes, associations, history fingerprints, C4, operations, tables."""
    from buildarticle.longitudinal.history import HistoryAccess

    with (out / "observed_outcomes.csv").open("w", encoding="utf-8", newline="") as fh:
        fh.write(
            "trajectory_id,profile,lesson_index,elapsed_day,event_id,position,"
            "target_subject,y,outcome_status\n"
        )
        for tid, events in events_by_tid.items():
            for e in events:
                y = "" if e.y is None else str(e.y)
                fh.write(
                    f"{tid},{profile_of[tid]},{e.day},{elapsed(e.t_seconds)},{e.event_id},"
                    f"{e.position},{e.target_subject},{y},{e.outcome_status}\n"
                )
    fps: dict[str, Any] = {}
    assoc: list[str] = []
    for tid, events in events_by_tid.items():
        access = HistoryAccess(TrajectoryStore.open(run / "trajectories" / tid), require_seal=True)
        preds = {m: load_predictions(run, m, tid) for m in models}
        for lesson in sorted({e.day for e in events}):
            snap = access.snapshot(lesson)
            used = {m: (preds[m].get(lesson) or {}).get("snapshot_id") for m in models}
            fps[f"{tid}/L{lesson:02d}"] = {
                "snapshot_id": snap.snapshot_id,
                "prediction_t_seconds": snap.prediction_t_seconds,
                "n_prefix_events": len(snap.events),
                "last_prefix_event": snap.events[-1].event_id if snap.events else None,
                "model_snapshot_ids_match": all(v == snap.snapshot_id for v in used.values()),
            }
            for e in (x for x in events if x.day == lesson):
                for m in models:
                    rec = preds[m].get(lesson)
                    ok = rec is not None and rec["status"] == "OK"
                    raw, prob = record_scores(rec) if ok and rec else ({}, None)
                    assoc.append(
                        json.dumps(
                            {
                                "trajectory_id": tid,
                                "lesson_index": lesson,
                                "event_id": e.event_id,
                                "subject_id": e.target_subject,
                                "y": e.y,
                                "model_key": m,
                                "prediction_status": None if rec is None else rec["status"],
                                "snapshot_id": None if rec is None else rec["snapshot_id"],
                                "score": raw.get(e.target_subject),
                                "probability": None if prob is None else prob.get(e.target_subject),
                            },
                            sort_keys=True,
                        )
                    )
    (out / "history_fingerprints.json").write_text(
        json.dumps(fps, indent=1, sort_keys=True), "utf-8"
    )
    (out / "associations.jsonl").write_text("\n".join(assoc) + "\n", "utf-8")
    (out / "c4_v2.json").write_text(json.dumps(doc["c4_v2"], indent=1, sort_keys=True), "utf-8")
    sim_ledger = run / "simulator_attempts" / "ledger.jsonl"
    sim_rows = (
        [json.loads(x) for x in sim_ledger.read_text("utf-8").splitlines() if x.strip()]
        if sim_ledger.exists()
        else []
    )
    harness = [r for r in sim_rows if r["event"] == "harness_usage"]
    ops = {
        "models": {m: doc["main"][m]["operations"] for m in models},
        "ablation": {
            w: {m: (v.get(m) or {}).get("operations") for m in models}
            for w, v in doc["historical_ablation"]["windows"].items()
        },
        "ledger": doc["ledger"],
        "simulator_attempts": {
            "dispatched": sum(1 for r in sim_rows if r["event"] == "dispatched"),
            "accepted": sum(1 for r in sim_rows if r["event"] == "response_accepted"),
            "rejected": sum(1 for r in sim_rows if r["event"] == "response_rejected"),
            "harness_usage_records": len(harness),
            "harness_tokens_total": sum(int(r["subagent_tokens_total"]) for r in harness),
            "harness_duration_ms_total": sum(int(r["duration_ms"]) for r in harness),
            "api_charge_usd": None,
            "note": "subscription subagents: API charge unknown (null), never zero",
        },
        "p_cost_assumption": freeze["cost_assumptions"]["P"],
    }
    (out / "operations.json").write_text(json.dumps(ops, indent=1, sort_keys=True), "utf-8")
    names = {"P": "P", "JEV": "Jev (ordinal)", "QWEN": "LLM DeepSeek V4.1 Flash"}
    lines = ["# LP2 - tabelas principais", "", str(doc["statistical_note"]), ""]
    for scope in ("A", "D", "macro", "micro"):
        title = scope if scope in ("macro", "micro") else f"Perfil {scope}"
        lines += [f"## {title}", ""]
        lines += [
            "| Modelo | Concordância | LL | Brier | Cobertura | Custo US$ | Latência ms |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for m in [*models, *BASELINES]:
            r = doc["main"][m]
            c = r["concordance"]
            pa = r.get("probabilistic_aggregation") or {}
            if scope in ("A", "D"):
                conc = c["profile_macro"].get(scope)
                prob = (pa.get("profile_macro") or {}).get(scope) or {}
            else:
                conc = c[scope]
                prob = pa.get(scope) or {}
            opsm = r["operations"] if m in models else {}
            cost = (
                opsm.get("estimated_cost_usd_from_cpu") if m == "P" else opsm.get("cost_usd_total")
            )
            micro = scope == "micro"
            lines.append(
                f"| {names.get(m, m)} | {_fmt(conc)} | {_fmt(prob.get('log_loss'))} | "
                f"{_fmt(prob.get('brier'))} | {_fmt(r['coverage']['share'], 3)} | "
                f"{_fmt(cost, 6) if micro else '-'} | "
                f"{_fmt(opsm.get('latency_ms_mean'), 1) if micro else '-'} |"
            )
        lines.append("")
    lines.append(
        "Custo de P: estimativa a partir da CPU medida (premissa no freeze). "
        "Jev é ordinal: LL/Brier N/A. Baselines não têm custo de inferência."
    )
    (out / "tables_ptbr.md").write_text("\n".join(lines) + "\n", "utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--freeze", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    freeze = json.loads(args.freeze.read_text("utf-8"))
    lp2 = freeze["lp2"]
    models: list[str] = list(lp2["competitors"])
    tids: list[str] = list(lp2["trajectories"])
    bcfg = freeze["baselines"]
    p_cpu = freeze["cost_assumptions"]["P"]["usd_per_cpu_second"]
    run = args.run_dir
    rows_by_model: dict[str, list[ScoredOutcome]] = defaultdict(list)
    dayscores: dict[str, list[ModelDayScores]] = defaultdict(list)
    recs_by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
    coverage: dict[str, dict[str, int]] = defaultdict(lambda: {"expected": 0, "ok": 0})
    events_by_tid: dict[str, list[HistoricalEvent]] = {}
    profile_of: dict[str, str] = {}
    traces: dict[str, list[dict[str, Any]]] = {}
    all_events: list[HistoricalEvent] = []
    for tid in tids:
        store = TrajectoryStore.open(run / "trajectories" / tid)
        store.verify_seal()
        profile = store.meta.profile_id
        profile_of[tid] = profile
        events = list(store.events())
        events_by_tid[tid] = events
        all_events.extend(events)
        subjects = list(store.meta.eligible_subject_ids)
        preds = {m: load_predictions(run, m, tid) for m in models}
        trace_rows = []
        for day in range(1, store.meta.n_days + 1):
            sp = run / "simulator" / tid / f"state_d{day:02d}.json"
            if sp.exists():
                trace_rows.extend(json.loads(sp.read_text("utf-8")).get("last_lesson_trace", []))
        traces[tid] = trace_rows
        for day in range(1, store.meta.n_days + 1):
            lesson = [e for e in events if e.day == day]
            prefix = [e for e in events if e.day < day]
            t_pred = min(e.t_seconds for e in lesson)
            for name, (sc, pr) in baseline_scores(
                prefix, subjects, tid=tid, t_pred=t_pred, lesson=day, cfg=bcfg
            ).items():
                rows_by_model[name].extend(scored_rows(tid, profile, name, lesson, sc, pr))
                dayscores[name].append(ModelDayScores(tid, profile, name, day, sc))
            for m in models:
                coverage[m]["expected"] += 1
                rec = preds[m].get(day)
                if rec is None:
                    continue
                recs_by_model[m].append(rec)
                if rec["status"] != "OK":
                    continue
                coverage[m]["ok"] += 1
                sc, pr = record_scores(rec)
                rows_by_model[m].extend(scored_rows(tid, profile, m, lesson, sc, pr))
                dayscores[m].append(ModelDayScores(tid, profile, m, day, sc))
    depths = target_depths_from_events(all_events)
    main_results: dict[str, Any] = {}
    for name in [*models, *BASELINES]:
        res = evaluate_model(rows_by_model[name], day_scores=dayscores[name], depths=depths)
        if name in models:
            res["coverage"] = {
                **coverage[name],
                "share": coverage[name]["ok"] / coverage[name]["expected"],
            }
            res["operations"] = summarize_ops(recs_by_model[name], p_cpu if name == "P" else None)
        else:
            res["coverage"] = {
                "expected": len(dayscores[name]),
                "ok": len(dayscores[name]),
                "share": 1.0,
            }
            res["operations"] = {"note": "computed offline from the prefix; no inference cost"}
        main_results[name] = res

    # ---------------------------------------------------------------- ablation
    abl = freeze["historical_ablation"]
    windows = [int(w) for w in abl["calendar_windows_days"]]
    anchors = [int(a) for a in abl["anchor_lessons"]]
    ablation: dict[str, Any] = {"windows": {}, "membership": {}}
    for w in [*windows, None]:
        wname = "full" if w is None else f"days_{w}"
        per_model: dict[str, list[ScoredOutcome]] = defaultdict(list)
        ops: dict[str, list[dict[str, Any]]] = defaultdict(list)
        missing: dict[str, int] = defaultdict(int)
        for tid in tids:
            events = events_by_tid[tid]
            subjects = list(
                TrajectoryStore.open(run / "trajectories" / tid).meta.eligible_subject_ids
            )
            for lesson in anchors:
                adir = run / "ablation" / tid / f"L{lesson:02d}"
                targets = json.loads((adir / "targets.json").read_text("utf-8"))
                ids = {t["event_id"] for t in targets["targets"]}
                lesson_events = [e for e in events if e.event_id in ids]
                if w is None:
                    member = set(targets["full_prefix_event_ids"])
                else:
                    wdoc = json.loads((adir / f"w{w:02d}" / "window.json").read_text("utf-8"))
                    member = set(wdoc["member_event_ids"])
                    ablation["membership"][f"{tid}/L{lesson:02d}/{wname}"] = {
                        "n_events": len(member),
                        "subjects_with_history": len(
                            {
                                e.target_subject
                                for e in events
                                if e.event_id in member and e.y is not None
                            }
                        ),
                    }
                prefix = [e for e in events if e.event_id in member]
                t_pred = int(targets["prediction_t_seconds"])
                for name, (sc, pr) in baseline_scores(
                    prefix, subjects, tid=tid, t_pred=t_pred, lesson=lesson, cfg=bcfg
                ).items():
                    per_model[name].extend(
                        scored_rows(tid, profile_of[tid], name, lesson_events, sc, pr)
                    )
                for m in models:
                    if w is None:
                        rec = load_predictions(run, m, tid).get(lesson)
                    else:
                        path = adir / f"w{w:02d}" / f"{m}.json"
                        rec = (
                            json.loads(path.read_text("utf-8"))["record"] if path.exists() else None
                        )
                    if rec is None or rec["status"] != "OK":
                        missing[m] += 1
                        if rec is not None:
                            ops[m].append(rec)
                        continue
                    ops[m].append(rec)
                    sc, pr = record_scores(rec)
                    per_model[m].extend(scored_rows(tid, profile_of[tid], m, lesson_events, sc, pr))
        ablation["windows"][wname] = {
            name: {
                "evaluation": evaluate_model(per_model[name]) if per_model[name] else None,
                "missing_predictions": missing.get(name, 0),
                "operations": summarize_ops(ops[name], p_cpu if name == "P" else None)
                if name in models
                else None,
            }
            for name in [*models, *BASELINES]
        }

    c4 = c4_analysis(events_by_tid, profile_of, traces, freeze["c4_v2"])
    cost_series: dict[str, list[dict[str, Any]]] = {}
    for m in models:
        by_lesson: dict[int, float] = defaultdict(float)
        for rec in recs_by_model[m]:
            c, _ = usage_cost(rec)
            if c is None and m == "P":
                cpu = (rec.get("usage") or {}).get("cpu_ms")
                c = None if cpu is None else float(cpu) / 1000.0 * p_cpu
            if c is not None:
                by_lesson[int(rec["day"])] += c
        acc, series = 0.0, []
        for lesson in sorted(by_lesson):
            acc += by_lesson[lesson]
            series.append({"lesson_index": lesson, "cumulative_usd": acc})
        cost_series[m] = series
    prevalence_series: dict[str, list[dict[str, Any]]] = {}
    for tid, events in events_by_tid.items():
        rates = []
        for lesson in range(1, max(e.day for e in events) + 1):
            ys = [e.y for e in events if lesson - 4 <= e.day <= lesson and e.y is not None]
            day_ys = [e.y for e in events if e.day == lesson and e.y is not None]
            rates.append(
                {
                    "lesson_index": lesson,
                    "daily": sum(day_ys) / len(day_ys) if day_ys else None,
                    "rolling5": sum(ys) / len(ys) if ys else None,
                }
            )
        prevalence_series[profile_of[tid]] = rates
    doc = {
        "format": "lp2-analysis-v1",
        "freeze_fingerprint": freeze["freeze_fingerprint"],
        "trajectories": tids,
        "profiles": profile_of,
        "competitors": models,
        "baselines": list(BASELINES),
        "main": main_results,
        "historical_ablation": ablation,
        "c4_v2": c4,
        "cost_series": cost_series,
        "prevalence_series": prevalence_series,
        "ledger": ledger_summary(Path(freeze["budget"]["ledger_path"])),
        "statistical_note": (
            "One simulated trajectory per profile: all comparisons are descriptive. Exercises, "
            "days and subject pairs are not independent samples; no significance is claimed."
        ),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(json.dumps(doc, indent=1, sort_keys=True), "utf-8")
    write_exports(args.out, run, doc, events_by_tid, profile_of, models, freeze)
    brief = {
        m: {
            "micro": main_results[m]["concordance"]["micro"],
            "macro": main_results[m]["concordance"]["macro"],
        }
        for m in [*models, *BASELINES]
    }
    print(
        json.dumps({"concordance": brief, "c4": c4["verdict"], "I": c4["I_forgetting"]}, indent=1)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
