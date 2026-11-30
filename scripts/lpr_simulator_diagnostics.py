"""LP-R1 offline simulator diagnostics (no predictors, no external inference).

    python scripts/lpr_simulator_diagnostics.py --profiles configs/longitudinal/profiles_v2.json \
        --seeds 1-20 --out runs/longitudinal-pilot-v2/simulator_diagnostics/<name>.json \
        [--co-tag-risk-weight 0.25] [--calendar daily|irregular]

Simulates paired A/D trajectories with the deterministic MOCK renderer (intended outcome
rendered perfectly; STAPLE correction decides the observed outcome) over the real frozen
STAPLE bank and the V2 exogenous agenda, under target-only attribution, for many agenda and
simulator seeds. Reports overall prevalence, period prevalence, C4 gap support, F_A, F_D and
I_forgetting per seed and their distribution. Competitor predictions are never computed or
read: the simulator is calibrated only against its own documented intended ranges.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.agenda_v2 import audit_agenda, paired_exercise_agenda
from buildarticle.longitudinal.contracts import (
    LessonPlan,
    LessonSimulationRequest,
    canonical_json,
    sha256_text,
)
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import TargetAttempt, c4_report
from buildarticle.longitudinal.simulator.lesson import (
    finish_lesson,
    prepare_lesson,
)
from buildarticle.longitudinal.simulator.mock import corrupt_answer
from buildarticle.longitudinal.simulator.profiles import ProfileSet, load_profiles
from buildarticle.longitudinal.simulator.state import initial_state
from buildarticle.longitudinal.staple import StapleExerciseBank, load_bank

BANK_DIR = Path("runs/longitudinal-pilot-v1/bank")


def _seeds(spec: str) -> list[int]:
    if "-" in spec:
        lo, hi = spec.split("-", 1)
        return list(range(int(lo), int(hi) + 1))
    return [int(s) for s in spec.split(",") if s]


def with_co_tag_risk(profiles: ProfileSet, weight: float | None) -> ProfileSet:
    if weight is None:
        return profiles
    return replace(profiles, shared=replace(profiles.shared, co_tag_risk_weight=weight))


def irregular_elapsed_days(n: int, seed: int) -> list[int]:
    """Exogenous irregular calendar used only for L6-readiness diagnostics (not LP2)."""
    from buildarticle.longitudinal.simulator.state import keyed_uniform

    day, out = 0, []
    for i in range(n):
        u = keyed_uniform("lpr-irregular-calendar", seed, i)
        day += 1 if u < 0.55 else 2 if u < 0.8 else 3 if u < 0.92 else 5
        out.append(day)
    return out


def simulate_pair(
    bank: StapleExerciseBank,
    profiles: ProfileSet,
    *,
    agenda_seed: int,
    sim_seed: int,
    elapsed_days: Sequence[int] | None = None,
) -> tuple[list[TargetAttempt], dict[str, Any]]:
    paired = paired_exercise_agenda(bank, seed=agenda_seed)
    corrector = AcceptedAnswerCorrector()
    rows: list[TargetAttempt] = []
    extra: dict[str, Any] = {"reuse": len(paired.reuse)}
    for profile_id, plans in (("A", paired.plans_a), ("D", paired.plans_d)):
        tid = f"diag-{profile_id}-a{agenda_seed}-s{sim_seed}"
        state: dict[str, Any] = dict(
            initial_state(
                profiles.profile(profile_id),
                trajectory_id=tid,
                seed=sim_seed,
                subject_ids=bank.eligible_subjects(),
                profile_fingerprint=profiles.fingerprint,
            ).to_mapping()
        )
        state["attribution_version"] = "target-only-v2"
        disagreements = 0
        for plan in plans:
            day = plan.day
            elapsed = elapsed_days[day - 1] if elapsed_days is not None else day
            lp = LessonPlan(tid, day, f"{tid}/d{day:02d}", plan.sampled_subjects, plan.slots)
            items = tuple(bank.item(s.exercise_id) for s in lp.slots)
            request = LessonSimulationRequest(
                trajectory_id=tid,
                profile_id=profile_id,
                day=day,
                plan=lp,
                items=items,
                private_state=state,
                own_history=(),
                elapsed_day=elapsed,
            )
            item_plans = prepare_lesson(profiles, request)
            corrections = {}
            by_id = {it.exercise_id: it for it in items}
            for ip in item_plans:
                item = by_id[ip.exercise_id]
                text = (
                    item.reference_answer
                    if ip.intended_correct
                    else corrupt_answer(
                        item.reference_answer,
                        item.accepted_answers,
                        sim_seed,
                        tid,
                        day,
                        ip.position,
                    )
                )
                corrections[ip.position] = corrector.correct(item, text)
            after, trace = finish_lesson(
                profiles, request, item_plans, corrections, attribution_version="target-only-v2"
            )
            for ip, tr in zip(item_plans, trace, strict=True):
                if tr.y is not None and tr.y != int(not ip.intended_correct):
                    disagreements += 1
                rows.append(
                    TargetAttempt(
                        trajectory=tid,
                        profile=profile_id,
                        lesson_index=day,
                        elapsed_day=elapsed,
                        target=ip.target_subject,
                        outcome=tr.y,
                        expected_error=1.0 - ip.p_correct,
                        intended_error=not ip.intended_correct,
                    )
                )
            state = dict(after)
            state.pop("last_lesson_trace", None)
        extra[f"intended_observed_disagreements_{profile_id}"] = disagreements
    return rows, extra


def _rate(rows: Sequence[TargetAttempt], lo: int, hi: int, profile: str) -> float | None:
    ys = [
        r.outcome
        for r in rows
        if r.profile == profile and lo <= r.lesson_index <= hi and r.outcome is not None
    ]
    return sum(ys) / len(ys) if ys else None


def summarize_seed(rows: Sequence[TargetAttempt]) -> dict[str, Any]:
    report = c4_report(rows)
    profiles: dict[str, Any] = report["profiles"]  # type: ignore[assignment]
    out: dict[str, Any] = {"I_forgetting": report["I_forgetting"]}
    for p in ("A", "D"):
        pr = profiles[p]
        out[p] = {
            "overall_error": pr["overall"]["observed_error_rate"],
            "expected_error": pr["overall"]["expected_error_rate"],
            "days_1_10": _rate(rows, 1, 10, p),
            "days_41_50": _rate(rows, 41, 50, p),
            "F": pr["F"],
            "short": {k: pr["short"][k] for k in ("assessable", "observed_error_rate")},
            "long": {k: pr["long"][k] for k in ("assessable", "observed_error_rate")},
            "bins": {
                b: {k: v[k] for k in ("assessable", "observed_error_rate", "expected_error_rate")}
                for b, v in pr["gap_bins"].items()
            },
        }
    return out


def _dist(values: Sequence[float]) -> dict[str, float]:
    s = sorted(values)
    q = statistics.quantiles(s, n=10) if len(s) >= 2 else [s[0]] * 9
    return {
        "n": len(s),
        "mean": statistics.fmean(s),
        "sd": statistics.stdev(s) if len(s) > 1 else 0.0,
        "min": s[0],
        "p10": q[0],
        "median": statistics.median(s),
        "p90": q[-1],
        "max": s[-1],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", type=Path, required=True)
    ap.add_argument("--seeds", default="1-20")
    ap.add_argument("--co-tag-risk-weight", type=float, default=None)
    ap.add_argument("--calendar", choices=("daily", "irregular"), default="daily")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    bank = load_bank(BANK_DIR)
    profiles = with_co_tag_risk(load_profiles(args.profiles), args.co_tag_risk_weight)
    per_seed = []
    for seed in _seeds(args.seeds):
        cal = irregular_elapsed_days(50, seed) if args.calendar == "irregular" else None
        rows, extra = simulate_pair(
            bank, profiles, agenda_seed=seed, sim_seed=1000 + seed, elapsed_days=cal
        )
        summary = summarize_seed(rows)
        summary.update(extra)
        summary["agenda_seed"] = seed
        summary["agenda_audit_gap_support"] = audit_agenda(
            [p.sampled_subjects for p in paired_exercise_agenda(bank, seed=seed).plans_a]
        )["gap_support"]
        per_seed.append(summary)
    i_values = [s["I_forgetting"] for s in per_seed if s["I_forgetting"] is not None]
    doc = {
        "format": "lpr-simulator-diagnostics-v1",
        "profiles_path": str(args.profiles),
        "profiles_fingerprint": profiles.fingerprint,
        "steering_mode_config": profiles.shared.steering_mode,
        "renderer": "MOCK deterministic (intended outcome rendered; STAPLE correction observed)",
        "attribution": "target-only-v2",
        "co_tag_risk_weight": profiles.shared.co_tag_risk_weight,
        "calendar": args.calendar,
        "bank_dir": str(BANK_DIR),
        "seeds": _seeds(args.seeds),
        "distribution": {
            "I_forgetting": _dist(i_values),
            "share_I_ge_0.05": sum(v >= 0.05 for v in i_values) / len(i_values),
            "share_I_gt_0": sum(v > 0 for v in i_values) / len(i_values),
            **{
                f"{p}_{k}": _dist([s[p][k] for s in per_seed if s[p][k] is not None])
                for p in ("A", "D")
                for k in ("overall_error", "days_1_10", "days_41_50", "F")
            },
            **{
                f"{p}_support_{k}": _dist([float(s[p][k]["assessable"]) for s in per_seed])
                for p in ("A", "D")
                for k in ("short", "long")
            },
        },
        "per_seed": per_seed,
        "note": "Development diagnostics only. No competitor output was computed or consulted.",
    }
    doc["content_sha256"] = sha256_text(canonical_json(doc))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    d = doc["distribution"]
    print(
        json.dumps(
            {
                k: d[k]
                for k in (
                    "I_forgetting",
                    "share_I_ge_0.05",
                    "A_overall_error",
                    "D_overall_error",
                    "A_F",
                    "D_F",
                    "A_support_long",
                    "D_support_short",
                )
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
