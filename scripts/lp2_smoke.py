"""LP-R5 smoke test on short Haiku-simulated trajectories (before the final freeze).

    python scripts/lp2_smoke.py --run-dir runs/longitudinal-pilot-v2/smoke \
        --candidate runs/longitudinal-pilot-v2/freeze/lp2_freeze_v2_candidate.json \
        --lp-run-args "<common args incl. candidate freeze options>" --out SMOKE.json

Assesses simulator behaviour (intended vs observed, prevalence, gaps), target-only state
transitions, live adapter validity/informativeness/ties, baselines, a calendar-window
prediction, ledger reconciliation, attempt-ledger completeness and per-call cost. A schema-
valid output alone never passes the smoke test.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lp2_ablation  # noqa: E402

from buildarticle.longitudinal.calendar_v2 import LessonTime  # noqa: E402
from buildarticle.longitudinal.contracts import SECONDS_PER_DAY  # noqa: E402
from buildarticle.longitudinal.evaluation_v2 import concordance, prequential_baselines  # noqa: E402
from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore, plain  # noqa: E402
from buildarticle.longitudinal.history_windows import window_at_lesson  # noqa: E402
from buildarticle.longitudinal.simulator.attempt_manifest_v2 import (  # noqa: E402
    validate_attempt_manifest,
)
from buildarticle.longitudinal.simulator.state import LearnerState  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--candidate", type=Path, required=True)
    ap.add_argument("--lp-run-args", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    cand = json.loads(args.candidate.read_text("utf-8"))
    run = args.run_dir
    wiring = lp2_ablation.build_wiring(run, shlex.split(args.lp_run_args, posix=True))
    models = ["P", "JEV", "QWEN"]
    adapters = {m: wiring.build(f"adapter.{m}") for m in models}
    report: dict[str, Any] = {"trajectories": {}, "predictions": [], "checks": {}}
    bcfg = cand["baselines"]
    ledger_before = (
        sqlite3.connect(Path(cand["budget"]["ledger_path"]))
        .execute("SELECT COUNT(*) FROM reservations")
        .fetchone()[0]
    )
    for tid in cand["smoke"]["trajectories"]:
        store = TrajectoryStore.open(run / "trajectories" / tid)
        n = store.completed_days()
        access = HistoryAccess(store, require_seal=False)
        events = list(store.events())
        sim_dir = run / "simulator" / tid
        traces = []
        manifests_ok = 0
        for day in range(1, n + 1):
            state = json.loads((sim_dir / f"state_d{day:02d}.json").read_text("utf-8"))
            traces.extend(state["last_lesson_trace"])
            req = json.loads((sim_dir / f"d{day:02d}_request.json").read_text("utf-8"))
            resp = (sim_dir / f"d{day:02d}_response.json").read_bytes()
            import hashlib

            validate_attempt_manifest(
                sim_dir / f"d{day:02d}_attempts.json",
                request_sha256=req["request_core_sha256"],
                response_sha256=hashlib.sha256(resp).hexdigest(),
            )
            manifests_ok += 1
        # target-only state transition check: subjects never targeted keep the initial state
        s0 = LearnerState.from_mapping(json.loads((sim_dir / "state_d00.json").read_text("utf-8")))
        sn_raw = json.loads((sim_dir / f"state_d{n:02d}.json").read_text("utf-8"))
        sn_raw.pop("last_lesson_trace", None)
        sn = LearnerState.from_mapping(sn_raw)
        targeted = {e.target_subject for e in events if e.y is not None}
        secondary_only = {t for e in events for t in e.all_tags} - targeted
        changed_secondary = sorted(
            s for s in secondary_only if s in s0.subjects and sn.subjects.get(s) != s0.subjects[s]
        )
        assess = [t for t in traces if t["y"] is not None]
        report["trajectories"][tid] = {
            "lessons": n,
            "assessable": len(assess),
            "observed_error_rate": sum(t["y"] for t in assess) / len(assess) if assess else None,
            "intended_error_rate": sum(not t["intended_correct"] for t in assess) / len(assess)
            if assess
            else None,
            "intended_observed_disagreements": sum(
                1 for t in assess if t["y"] != int(not t["intended_correct"])
            ),
            "not_assessable": len(traces) - len(assess),
            "attempt_manifests_valid": manifests_ok,
            "secondary_only_subjects": len(secondary_only),
            "secondary_only_subjects_changed": changed_secondary,
        }
        subjects = list(store.meta.eligible_subject_ids)
        for lesson in range(2, n + 1):
            prefix = access.snapshot(lesson)
            outcomes: dict[str, list[int | None]] = {}
            for e in store.lesson_events(lesson):
                outcomes.setdefault(e.target_subject, []).append(e.y)
            b = prequential_baselines(
                prefix.events,
                subjects,
                trajectory_id=tid,
                prediction_t_seconds=prefix.prediction_t_seconds,
                prediction_lesson_index=lesson,
                prior=float(bcfg["B3_alpha"]["prior"]),
                frequency_strength=float(bcfg["B2_frequency"]["strength"]),
                alpha_strength=float(bcfg["B3_alpha"]["m"]),
            )
            for name, sc in (
                ("B0_null", b.null),
                ("B2_frequency", b.frequency),
                ("B3_alpha", b.alpha),
            ):
                c = concordance(outcomes, sc)
                report["predictions"].append(
                    {
                        "tid": tid,
                        "lesson": lesson,
                        "model": name,
                        "pairs": c.pairs,
                        "credit": c.credit,
                    }
                )
            snaps = [("full", prefix)]
            if lesson == n:
                anchor = LessonTime(
                    lesson,
                    prefix.prediction_t_seconds // SECONDS_PER_DAY + 1,
                    prefix.prediction_t_seconds,
                )
                snaps.append(
                    ("window_1day", window_at_lesson(prefix, anchor=anchor, days=1).snapshot)
                )
            for label, snap in snaps:
                for m in models:
                    rec = adapters[m].predict(snap)
                    d = plain(rec)
                    entry: dict[str, Any] = {
                        "tid": tid,
                        "lesson": lesson,
                        "input": label,
                        "n_events": len(snap.events),
                        "model": m,
                        "model_version": rec.model_version,
                        "status": rec.status,
                        "failure_detail": rec.failure_detail,
                        "latency_ms": rec.latency_ms,
                        "usage": d["usage"],
                    }
                    if rec.status == "OK" and rec.raw_scores:
                        sc = dict(rec.raw_scores)
                        entry["distinct_scores"] = len(set(sc.values()))
                        entry["all_equal"] = len(set(sc.values())) == 1
                        if label == "full":
                            c = concordance(outcomes, sc)
                            entry.update(
                                {
                                    "pairs": c.pairs,
                                    "credit": c.credit,
                                    "pred_ties": c.prediction_ties,
                                }
                            )
                    report["predictions"].append(entry)
    preds = [p for p in report["predictions"] if p["model"] in models]
    ok = [p for p in preds if p["status"] == "OK"]
    db = sqlite3.connect(Path(cand["budget"]["ledger_path"]))
    reservations = db.execute(
        "SELECT status, COUNT(*) FROM reservations GROUP BY status"
    ).fetchall()
    open_res = db.execute("SELECT COUNT(*) FROM reservations WHERE status='reserved'").fetchone()[0]
    ledger_after = db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
    db.close()
    cost_by_model: dict[str, list[float]] = {}
    for p in preds:
        u = p["usage"] or {}
        cost = u.get("cost_usd_observed")
        if cost is None:
            cost = u.get("cost_usd_estimated")
        if cost is not None:
            cost_by_model.setdefault(p["model"], []).append(float(cost))
    per_model = {}
    for m in models:
        mp = [p for p in preds if p["model"] == m]
        mo = [p for p in mp if p["status"] == "OK"]
        pairs = sum(p.get("pairs", 0) for p in mo)
        per_model[m] = {
            "calls": len(mp),
            "ok": len(mo),
            "versions": sorted({p["model_version"] for p in mp}),
            "all_equal_days": sum(1 for p in mo if p.get("all_equal")),
            "mean_distinct_scores": sum(p.get("distinct_scores", 0) for p in mo) / len(mo)
            if mo
            else None,
            "pairs": pairs,
            "pred_ties": sum(p.get("pred_ties", 0) for p in mo),
            "concordance": sum(p.get("credit", 0.0) for p in mo) / pairs if pairs else None,
            "mean_cost_usd": sum(cost_by_model.get(m, [])) / len(cost_by_model[m])
            if cost_by_model.get(m)
            else None,
            "mean_latency_ms": sum(p["latency_ms"] for p in mp) / len(mp) if mp else None,
        }
    checks = {
        "all_model_calls_ok": len(ok) == len(preds),
        "jev_model_identity_pinned": all("jev-1.14.0" in v for v in per_model["JEV"]["versions"]),
        "no_degenerate_all_equal_llm": per_model["QWEN"]["all_equal_days"] == 0,
        "no_degenerate_all_equal_jev": per_model["JEV"]["all_equal_days"] == 0,
        "secondary_only_subjects_unchanged": all(
            not t["secondary_only_subjects_changed"] for t in report["trajectories"].values()
        ),
        "attempt_manifests_complete": all(
            t["attempt_manifests_valid"] == t["lessons"] for t in report["trajectories"].values()
        ),
        "no_open_reservations": open_res == 0,
        "ledger_reservations_added": ledger_after - ledger_before,
        "prevalence_in_plausible_range": all(
            t["observed_error_rate"] is not None and 0.05 <= t["observed_error_rate"] <= 0.6
            for t in report["trajectories"].values()
        ),
    }
    report["per_model"] = per_model
    report["ledger"] = {"reservations_by_status": reservations, "open_reservations": open_res}
    report["checks"] = checks
    failed = [k for k, v in checks.items() if v is False]
    report["summary"] = {
        "passed": not failed,
        "failed_checks": failed,
        "per_model": {
            m: {
                k: per_model[m][k]
                for k in ("ok", "calls", "concordance", "all_equal_days", "mean_cost_usd")
            }
            for m in models
        },
        "simulator": {
            t: {
                k: v[k]
                for k in (
                    "observed_error_rate",
                    "intended_error_rate",
                    "intended_observed_disagreements",
                )
            }
            for t, v in report["trajectories"].items()
        },
        "note": "3 lessons per profile: informativeness and C4 support are only indicative.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, sort_keys=True), "utf-8")
    print(json.dumps(report["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
