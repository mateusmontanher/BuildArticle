"""LP-R3 LLM development experiment (Qwen / DeepSeek x probability / direct ranking).

    python scripts/lpr_llm_dev.py freeze-plan   # writes sample + variants + criteria (no calls)
    python scripts/lpr_llm_dev.py run [--live]  # mock transport unless --live
    python scripts/lpr_llm_dev.py analyze       # diagnostics + pre-declared selection

The development population is a preselected, stratified sample of LP1 pre-lesson snapshots
(both profiles, lessons 4, 8, ..., 48), read-only from runs/longitudinal-pilot-v1 and
re-serialized in the corrected calendar-v2 / target-only representation (the LP1 originals
are untouched; the LP1-serialization Qwen control is kept as a reference variant). Synthetic
target-only sensitivity fixtures and input-order permutations complete the diagnostics.
Selection criteria are written by ``freeze-plan`` before any call and never use LP2 data.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.adapters.llm_v2 import (
    LlmAdapterConfig,
    LlmAdapterV2,
    MockTransport,
    OpenRouterHttpTransport,
    deterministic_mock_reply_v2,
)
from buildarticle.longitudinal.contracts import (
    HistorySnapshot,
    PredictionRecord,
    canonical_json,
    sha256_text,
)
from buildarticle.longitudinal.evaluation_v2 import concordance
from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore, plain
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary
from buildarticle.longitudinal.scientific_v2 import kendall_tau_b
from buildarticle.longitudinal.sensitivity_fixtures_v2 import (
    SensitivityFixture,
    assess_response,
    standard_fixture_set,
)
from buildarticle.longitudinal.wiring import load_env_file

LP1 = Path("runs/longitudinal-pilot-v1/trajectories")
OUT = Path("runs/longitudinal-pilot-v2/llm_dev")
LEDGER = Path("runs/longitudinal-pilot-v2/ledger/budget-v2.sqlite3")
BUDGET = Path("configs/longitudinal/budget_lpr_v2.json")
DEV_LESSONS = tuple(range(4, 49, 4))
ORDER_LESSONS = (12, 28, 44)
ORDER_SEED = 7
DEV_SPEND_LIMIT_USD = 0.60

QWEN_BASE = LlmAdapterConfig()
DEEPSEEK_BASE = LlmAdapterConfig(
    variant_id="deepseek-base",
    model_id="deepseek/deepseek-v4.1-flash-1017",
    canonical_slug=None,
    expected_provider_name="DeepInfra",
    provider_order=("deepinfra/fp8",),
    quantizations=("fp8",),
    max_tokens=4096,
    endpoint_price_prompt_usd_per_mtok=0.098,
    endpoint_price_completion_usd_per_mtok=0.294,
    price_ceiling_prompt_usd_per_mtok=0.20,
    price_ceiling_completion_usd_per_mtok=0.60,
)
VARIANTS: dict[str, LlmAdapterConfig] = {
    "qwen_prob_lp1control": replace(QWEN_BASE, variant_id="qwen_prob_lp1control"),
    "qwen_prob_cal2": replace(
        QWEN_BASE, variant_id="qwen_prob_cal2", history_serialization="calendar-v2"
    ),
    "qwen_rank_cal2": replace(
        QWEN_BASE,
        variant_id="qwen_rank_cal2",
        history_serialization="calendar-v2",
        output_mode="DIRECT_RANKING",
    ),
    "deepseek_prob_cal2": replace(
        DEEPSEEK_BASE, variant_id="deepseek_prob_cal2", history_serialization="calendar-v2"
    ),
    "deepseek_rank_cal2": replace(
        DEEPSEEK_BASE,
        variant_id="deepseek_rank_cal2",
        history_serialization="calendar-v2",
        output_mode="DIRECT_RANKING",
    ),
}
REFERENCE_ONLY = {"qwen_prob_lp1control"}

CRITERIA: dict[str, Any] = {
    "version": "lpr3-selection-criteria-v1",
    "scope": "Applied only to LP1 development snapshots and synthetic fixtures; never to LP2.",
    "eligible_variants": [v for v in VARIANTS if v not in REFERENCE_ONLY],
    "reference_only": sorted(REFERENCE_ONLY),
    "reference_only_reason": (
        "Exact LP1 control (LP1 serialization); LP2 uses the calendar-v2 target-only history "
        "format for every model, so this variant documents reproduction of the LP1 behaviour."
    ),
    "C1_validity": "valid outputs / dev snapshot calls >= 0.95 (after the adapter's retries)",
    "C2_coverage": (
        "every valid output covers all eligible subjects exactly once (adapter-enforced)"
    ),
    "C3_tied_pairs": "share of tied predictions among comparable dev pairs <= 0.25",
    "C4_degenerate_days": "model-days with all eligible subjects tied <= 1",
    "C5_input_order": (
        "mean Kendall tau-b between rankings of the same snapshot under sorted vs permuted "
        "subject input order (seed 7, lessons 12/28/44 x A/D) >= 0.60"
    ),
    "C6_alphabetical_bias": (
        "|mean Kendall tau-b between model ranking and alphabetical order| <= 0.35"
    ),
    "C7_history_sensitivity": (
        "semantic fixtures (increase_errors, errors_to_correct, recency): >= 2 COHERENT and "
        "<= 1 INCOHERENT"
    ),
    "C8_cost": "mean observed cost per dev call <= USD 0.006 (LP2 has ~360 calls per model)",
    "C9_context": "every dev prompt within the configured context budget",
    "selection_rule": (
        "Among variants meeting C1-C9, select the highest pooled tie-aware concordance on the "
        "development sample; differences < 0.01 are resolved by lower mean cost. If none meets "
        "all criteria, select the variant failing the fewest criteria (ties: concordance) and "
        "flag the LP2 LLM comparison as REVISE-risk. Exactly one LLM competitor enters LP2 "
        "(including both requires explicit researcher approval, which was not given)."
    ),
    "dev_spend_limit_usd": DEV_SPEND_LIMIT_USD,
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def dev_snapshots() -> list[tuple[str, HistorySnapshot, dict[str, list[int | None]]]]:
    out = []
    for tid in ("lp1-A-r1", "lp1-D-r1"):
        store = TrajectoryStore.open(LP1 / tid)
        access = HistoryAccess(store, require_seal=True)
        for lesson in DEV_LESSONS:
            snap = access.snapshot(lesson)
            outcomes: dict[str, list[int | None]] = {}
            for e in store.lesson_events(lesson):
                outcomes.setdefault(e.target_subject, []).append(e.y)
            out.append((f"{tid}/d{lesson:02d}", snap, outcomes))
    return out


def cmd_freeze_plan() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    plan_path = OUT / "plan.json"
    if plan_path.exists():
        print("plan already frozen:", plan_path)
        return 0
    sample = [
        {
            "key": key,
            "snapshot_id": snap.snapshot_id,
            "n_events": len(snap.events),
            "outcome_subjects": sorted(outcomes),
        }
        for key, snap, outcomes in dev_snapshots()
    ]
    doc = {
        "format": "lpr3-dev-plan-v1",
        "frozen_at": _now(),
        "development_population": {
            "source": str(LP1),
            "lessons": list(DEV_LESSONS),
            "profiles": ["A", "D"],
            "representation": "calendar-v2 target-only re-serialization of LP1 events (derived)",
            "snapshots": sample,
        },
        "input_order_diagnostic": {"lessons": list(ORDER_LESSONS), "seed": ORDER_SEED},
        "fixtures": [f.document() for f in standard_fixture_set()],
        "variants": {k: v.document() for k, v in VARIANTS.items()},
        "criteria": CRITERIA,
    }
    doc["plan_sha256"] = sha256_text(canonical_json(doc))
    plan_path.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({"plan_sha256": doc["plan_sha256"], "snapshots": len(sample)}))
    return 0


def _ledger(live: bool = True) -> SQLiteBudgetLedger:
    cfg = json.loads(BUDGET.read_text("utf-8"))
    return SQLiteBudgetLedger(
        LEDGER if live else OUT / "mock_ledger" / "budget-mock.sqlite3",
        {k: float(v) for k, v in cfg["caps_usd"].items()},
        global_cap_usd=float(cfg["global_cap_usd"]),
    )


_WRITE_LOCK = threading.Lock()


def _append(path: Path, row: dict[str, Any]) -> None:
    with _WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(canonical_json(row) + "\n")


def _done_keys(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["task"] for line in path.read_text("utf-8").splitlines() if line}


def _tasks(variant: str) -> list[tuple[str, HistorySnapshot, LlmAdapterConfig, Any]]:
    cfg = VARIANTS[variant]
    tasks: list[tuple[str, HistorySnapshot, LlmAdapterConfig, Any]] = []
    snaps = dev_snapshots()
    for key, snap, outcomes in snaps:
        tasks.append((f"dev:{key}", snap, cfg, outcomes))
    if variant in REFERENCE_ONLY:
        return tasks
    for key, snap, outcomes in snaps:
        lesson = int(key.rsplit("/d", 1)[1])
        if lesson in ORDER_LESSONS:
            tasks.append(
                (f"order:{key}", snap, replace(cfg, input_order_seed=ORDER_SEED), outcomes)
            )
    for fx in standard_fixture_set():
        fcfg = replace(cfg, **dict(fx.presentation)) if fx.presentation else cfg
        tasks.append((f"fixture:{fx.fixture_id}", fx.snapshot, fcfg, None))
    return tasks


def _spent_usd() -> float:
    if not LEDGER.exists():
        return 0.0
    return float(read_budget_summary(LEDGER)["global_committed_usd"])


def run_variant(variant: str, live: bool, ledger: SQLiteBudgetLedger) -> dict[str, int]:
    out = OUT / variant / "predictions.jsonl"
    done = _done_keys(out)
    counts = {"done": 0, "skipped": 0}
    transport: Any
    if live:
        load_env_file()
        auth = str(json.loads(BUDGET.read_text("utf-8"))["authorization_ref"])
        transport = OpenRouterHttpTransport(live_calls_authorized=bool(auth))
    else:
        transport = MockTransport(default=deterministic_mock_reply_v2)
    for task, snap, cfg, _ in _tasks(variant):
        if task in done:
            counts["skipped"] += 1
            continue
        if live and _spent_usd() > DEV_SPEND_LIMIT_USD:
            raise SystemExit(f"dev spend limit reached before {variant} {task}")
        adapter = LlmAdapterV2(
            transport=transport,
            ledger=ledger,
            raw_dir=OUT / variant / ("raw" if live else "raw_mock"),
            config=cfg,
        )
        t0 = time.perf_counter()
        rec: PredictionRecord = adapter.predict(snap)
        _append(
            out if live else OUT / variant / "predictions_mock.jsonl",
            {
                "task": task,
                "variant": variant,
                "config_fingerprint": cfg.fingerprint(),
                "snapshot_id": snap.snapshot_id,
                "wall_s": time.perf_counter() - t0,
                "at": _now(),
                "record": plain(rec),
            },
        )
        counts["done"] += 1
    return counts


def cmd_run(args: argparse.Namespace) -> int:
    ledger = _ledger(args.live)
    variants = args.variants.split(",") if args.variants else list(VARIANTS)
    t0 = _now()
    with ThreadPoolExecutor(max_workers=len(variants)) as pool:
        futures = {v: pool.submit(run_variant, v, args.live, ledger) for v in variants}
        result = {v: f.result() for v, f in futures.items()}
    _append(
        OUT / "execution_log.jsonl",
        {"started": t0, "finished": _now(), "live": args.live, "result": result},
    )
    print(json.dumps(result))
    print(json.dumps(read_budget_summary(LEDGER)["global_committed_usd"]) if args.live else "mock")
    return 0


def _scores(rec: dict[str, Any]) -> dict[str, float] | None:
    if rec["status"] != "OK" or not rec.get("raw_scores"):
        return None
    return {str(k): float(v) for k, v in rec["raw_scores"].items()}


def _order(rec: dict[str, Any]) -> list[str]:
    return [str(s) for s in rec["ordered_subject_ids"]]


def _tau(a: Sequence[str], b: Sequence[str]) -> float | None:
    pos_b = {s: i for i, s in enumerate(b)}
    return kendall_tau_b([-float(i) for i in range(len(a))], [-float(pos_b[s]) for s in a])


def analyze_variant(variant: str) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in (OUT / variant / "predictions.jsonl").read_text("utf-8").splitlines()
        if line
    ]
    by_task = {r["task"]: r for r in rows}
    snaps = {k: (s, o) for k, s, o in dev_snapshots()}
    dev = [r for r in rows if r["task"].startswith("dev:")]
    valid = [r for r in dev if _scores(r["record"]) is not None]
    credit = pairs = ties = 0.0
    degenerate = 0
    alpha_taus = []
    per_snapshot = {}
    for r in valid:
        sc = _scores(r["record"])
        assert sc is not None
        if len(set(sc.values())) == 1:
            degenerate += 1
        key = r["task"][4:]
        c = concordance(snaps[key][1], sc)
        credit += c.credit
        pairs += c.pairs
        ties += c.prediction_ties
        per_snapshot[key] = {"credit": c.credit, "pairs": c.pairs, "ties": c.prediction_ties}
        order = _order(r["record"])
        tau = _tau(order, sorted(order))
        if tau is not None:
            alpha_taus.append(tau)
    order_taus = []
    for key in snaps:
        o = by_task.get(f"order:{key}")
        d = by_task.get(f"dev:{key}")
        if o and d and _scores(o["record"]) and _scores(d["record"]):
            t = _tau(_order(d["record"]), _order(o["record"]))
            if t is not None:
                order_taus.append(t)
    fixtures: dict[str, Any] = {}
    fxs: dict[str, SensitivityFixture] = {f.fixture_id: f for f in standard_fixture_set()}
    base = by_task.get("fixture:base")
    if base and _scores(base["record"]):
        for fid, fx in fxs.items():
            if fid == "base":
                continue
            r = by_task.get(f"fixture:{fid}")
            if r and _scores(r["record"]):
                fixtures[fid] = plain(
                    assess_response(fx, _order(base["record"]), _order(r["record"]))
                )
            else:
                fixtures[fid] = {"verdict": "NO_VALID_OUTPUT"}
    costs = []
    latencies = []
    prompt_tokens = []
    completion_tokens = []
    reasoning_tokens = []
    for r in rows:
        u = r["record"].get("usage") or {}
        cost = u.get("cost_usd_observed")
        if cost is None:
            cost = u.get("cost_usd_estimated")
        if cost is not None:
            costs.append(float(cost))
        if r["record"].get("latency_ms") is not None:
            latencies.append(float(r["record"]["latency_ms"]))
        for name, bucket in (
            ("input_tokens", prompt_tokens),
            ("output_tokens", completion_tokens),
            ("reasoning_tokens", reasoning_tokens),
        ):
            if u.get(name) is not None:
                bucket.append(int(u[name]))
    sem = [v for k, v in fixtures.items() if not k.startswith(("permute", "opaque"))]
    coherent = sum(1 for v in sem if v.get("verdict") == "COHERENT")
    incoherent = sum(1 for v in sem if v.get("verdict") == "INCOHERENT")
    tie_share = ties / pairs if pairs else None
    mean_cost = statistics.fmean(costs) if costs else None
    metrics = {
        "dev_calls": len(dev),
        "dev_valid": len(valid),
        "validity": len(valid) / len(dev) if dev else 0.0,
        "pooled_concordance": credit / pairs if pairs else None,
        "comparable_pairs": pairs,
        "tied_pairs": ties,
        "tied_pair_share": tie_share,
        "degenerate_days": degenerate,
        "input_order_tau_mean": statistics.fmean(order_taus) if order_taus else None,
        "input_order_n": len(order_taus),
        "alphabetical_tau_mean": statistics.fmean(alpha_taus) if alpha_taus else None,
        "fixtures": fixtures,
        "semantic_coherent": coherent,
        "semantic_incoherent": incoherent,
        "calls": len(rows),
        "mean_cost_usd": mean_cost,
        "total_cost_usd": math.fsum(costs),
        "mean_latency_ms": statistics.fmean(latencies) if latencies else None,
        "mean_input_tokens": statistics.fmean(prompt_tokens) if prompt_tokens else None,
        "mean_output_tokens": statistics.fmean(completion_tokens) if completion_tokens else None,
        "mean_reasoning_tokens": statistics.fmean(reasoning_tokens) if reasoning_tokens else None,
        "reasoning_tokens_reported": len(reasoning_tokens),
        "status_counts": {
            s: sum(1 for r in rows if r["record"]["status"] == s)
            for s in sorted({r["record"]["status"] for r in rows})
        },
        "per_snapshot": per_snapshot,
    }
    checks = {
        "C1_validity": metrics["validity"] >= 0.95,
        "C2_coverage": True,
        "C3_tied_pairs": tie_share is not None and tie_share <= 0.25,
        "C4_degenerate_days": degenerate <= 1,
        "C5_input_order": metrics["input_order_tau_mean"] is not None
        and metrics["input_order_tau_mean"] >= 0.60,
        "C6_alphabetical_bias": metrics["alphabetical_tau_mean"] is not None
        and abs(metrics["alphabetical_tau_mean"]) <= 0.35,
        "C7_history_sensitivity": coherent >= 2 and incoherent <= 1,
        "C8_cost": mean_cost is not None and mean_cost <= 0.006,
        "C9_context": all(r["record"]["status"] != "CONTEXT_EXCEEDED" for r in rows),
    }
    metrics["checks"] = checks
    metrics["failed_checks"] = [k for k, ok in checks.items() if not ok]
    return metrics


def cmd_analyze() -> int:
    plan = json.loads((OUT / "plan.json").read_text("utf-8"))
    results = {v: analyze_variant(v) for v in VARIANTS if (OUT / v / "predictions.jsonl").exists()}
    eligible = [v for v in plan["criteria"]["eligible_variants"] if v in results]
    passing = [v for v in eligible if not results[v]["failed_checks"]]
    pool = passing or eligible

    def key(v: str) -> tuple[float, float]:
        conc = results[v]["pooled_concordance"] or 0.0
        return (round(conc, 2) if passing else -len(results[v]["failed_checks"]), conc)

    ranked = sorted(pool, key=key, reverse=True)
    selected = ranked[0] if ranked else None
    if passing and len(ranked) > 1:
        top = results[ranked[0]]["pooled_concordance"] or 0.0
        close = [v for v in ranked if top - (results[v]["pooled_concordance"] or 0.0) < 0.01]
        selected = min(close, key=lambda v: results[v]["mean_cost_usd"] or math.inf)
    doc = {
        "format": "lpr3-dev-analysis-v1",
        "analyzed_at": _now(),
        "plan_sha256": plan["plan_sha256"],
        "results": results,
        "passing_all_criteria": passing,
        "selected_variant": selected,
        "selection_basis": "ALL_CRITERIA" if passing else "FEWEST_FAILURES_REVISE_RISK",
        "selected_config": VARIANTS[selected].document() if selected else None,
        "ledger": read_budget_summary(LEDGER) if LEDGER.exists() else None,
    }
    (OUT / "analysis.json").write_text(json.dumps(doc, indent=1, sort_keys=True), "utf-8")
    brief = {
        v: {
            k: results[v][k]
            for k in (
                "validity",
                "pooled_concordance",
                "tied_pair_share",
                "degenerate_days",
                "input_order_tau_mean",
                "alphabetical_tau_mean",
                "semantic_coherent",
                "semantic_incoherent",
                "mean_cost_usd",
                "failed_checks",
            )
        }
        for v in results
    }
    print(
        json.dumps(
            {"brief": brief, "selected": selected, "basis": doc["selection_basis"]}, indent=1
        )
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze-plan")
    r = sub.add_parser("run")
    r.add_argument("--live", action="store_true")
    r.add_argument("--variants", default="")
    sub.add_parser("analyze")
    args = ap.parse_args(argv)
    if args.cmd == "freeze-plan":
        return cmd_freeze_plan()
    if args.cmd == "run":
        if not (OUT / "plan.json").exists():
            raise SystemExit("freeze the plan first")
        return cmd_run(args)
    return cmd_analyze()


if __name__ == "__main__":
    sys.exit(main())
