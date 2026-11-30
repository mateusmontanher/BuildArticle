"""L2 live smoke (coordinator): run the real adapters on the short live-smoke trajectories.

The live smoke trajectories (3 Haiku-simulated days per profile) are not sealed (sealing needs
50 days), so this script builds the prefix snapshots directly with ``HistoryAccess`` without
the seal requirement and runs the adapters on days 1..3 (snapshot of day d = days < d). It also
sends ONE calibration request per external model on the day-50 snapshot of a MOCK-simulated
trajectory (simulated data only) to measure real token counts at the largest pilot context.

Smoke outputs are engineering evidence only and never pilot results.

Usage: python scripts/lp_smoke_live.py --models P,JEV,QWEN [--calibration]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import serialize_history
from buildarticle.longitudinal.engine import WiringContext, build_associations, prediction_to_dict
from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore, plain
from buildarticle.longitudinal.ledger import JsonlBudgetLedger
from buildarticle.longitudinal.wiring import (
    build_jev_adapter,
    build_p_adapter,
    build_qwen_adapter,
)

REPO = Path(__file__).resolve().parents[1]
LIVE = REPO / "runs" / "longitudinal-pilot-v1-smoke-live"
MOCK = REPO / "runs" / "longitudinal-pilot-v1-smoke-mock"
BUDGET = REPO / "configs" / "longitudinal" / "budget_smoke_live_v1.json"


def _ledger() -> tuple[JsonlBudgetLedger, str]:
    cfg = json.loads(BUDGET.read_text("utf-8"))
    caps = {str(k): float(v) for k, v in cfg["caps_usd"].items()}
    ledger = JsonlBudgetLedger(LIVE / "ledger", caps, global_cap_usd=float(cfg["global_cap_usd"]))
    return ledger, str(cfg["authorization_ref"])


def _adapters(models: list[str], ledger: JsonlBudgetLedger, auth: str) -> dict[str, Any]:
    ctx = WiringContext(
        run_dir=LIVE,
        options={"authorization_ref": auth, "jev_transport": "live", "qwen_transport": "live"},
        ledger=ledger,
    )
    builders = {"P": build_p_adapter, "JEV": build_jev_adapter, "QWEN": build_qwen_adapter}
    return {m: builders[m](ctx) for m in models}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="P,JEV,QWEN")
    parser.add_argument("--days", default="1,2,3")
    parser.add_argument("--calibration", action="store_true")
    args = parser.parse_args(argv)
    models = [m for m in args.models.split(",") if m]
    ledger, auth = _ledger()
    adapters = _adapters(models, ledger, auth)
    out_dir = LIVE / "smoke_predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"models": models, "records": [], "calibration": []}
    for tid in ("lp1-A-r8", "lp1-D-r8"):
        store = TrajectoryStore.open(LIVE / "trajectories" / tid)
        access = HistoryAccess(store, require_seal=False)
        records = []
        for day in [int(d) for d in args.days.split(",")]:
            snap = access.snapshot(day)
            for model in models:
                t0 = time.perf_counter()
                rec = adapters[model].predict(snap)
                elapsed = (time.perf_counter() - t0) * 1000.0
                records.append(rec)
                line = prediction_to_dict(rec)
                with (out_dir / f"{model}_{tid}.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(plain(line), sort_keys=True, ensure_ascii=False) + "\n")
                report["records"].append(
                    {
                        "trajectory": tid,
                        "day": day,
                        "model": model,
                        "status": rec.status,
                        "detail": rec.failure_detail,
                        "snapshot_id": rec.snapshot_id,
                        "n_events": len(snap.events),
                        "history_bytes": len(serialize_history(snap).encode("utf-8")),
                        "input_tokens": rec.usage.input_tokens,
                        "output_tokens": rec.usage.output_tokens,
                        "reasoning_tokens": rec.usage.reasoning_tokens,
                        "cost_observed": rec.usage.cost_usd_observed,
                        "cost_estimated": rec.usage.cost_usd_estimated,
                        "latency_ms": round(elapsed, 1),
                        "top3": list(rec.ordered_subject_ids[:3]),
                    }
                )
        n_assoc: int | str = 0
        try:
            for day in [int(d) for d in args.days.split(",")]:
                day_events = [e for e in store.events() if e.day == day]
                day_records = [r for r in records if r.day == day]
                n_assoc = int(n_assoc) + len(
                    build_associations(store.meta.profile_id, day_events, day_records)
                )
        except Exception as exc:  # smoke diagnostics only
            n_assoc = f"ERROR {exc!r}"
        report.setdefault("associations", {})[tid] = n_assoc
    if args.calibration:
        store = TrajectoryStore.open(MOCK / "trajectories" / "lp1-D-r9")
        snap = HistoryAccess(store, require_seal=True).snapshot(50)
        for model in [m for m in models if m != "P"]:
            rec = adapters[model].predict(snap)
            report["calibration"].append(
                {
                    "model": model,
                    "source": "MOCK-simulated lp1-D-r9 day-50 snapshot (simulated data only)",
                    "status": rec.status,
                    "detail": rec.failure_detail,
                    "n_events": len(snap.events),
                    "history_bytes": len(serialize_history(snap).encode("utf-8")),
                    "input_tokens": rec.usage.input_tokens,
                    "output_tokens": rec.usage.output_tokens,
                    "reasoning_tokens": rec.usage.reasoning_tokens,
                    "cost_observed": rec.usage.cost_usd_observed,
                    "cost_estimated": rec.usage.cost_usd_estimated,
                    "latency_ms": rec.latency_ms,
                }
            )
    stamp = time.strftime("%Y%m%dT%H%M%S")
    path = LIVE / f"smoke_report_{'_'.join(models)}_{stamp}.json"
    path.write_text(json.dumps(plain(report), indent=2, sort_keys=True), encoding="utf-8")
    json.dump(plain(report), sys.stdout, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
