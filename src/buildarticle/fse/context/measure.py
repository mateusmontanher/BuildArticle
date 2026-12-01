"""Context-growth measurement and projection for the FSE (FSE0-B2; DECISION_LOG D-14, D-17).

Nothing here calls a model. For every milestone on both axes (lesson index and elapsed calendar
day) the module builds the causal prefix, applies the window policy through the single
``window_membership`` function, and reports lessons, events, payload bytes, estimated prompt tokens
and the check against each route's verified public limit (``configs/fse/context_policy_v1.json``).

Payload bytes: UTF-8 length of ``serialize_history_calendar_v2`` (read-only import from the
longitudinal module) plus a fixed legend overhead. Estimated prompt tokens follow the spec
(bytes x calibrated ratio, with low and high bounds) and are widened to include the affine model
(intercept + slope x bytes) fitted on LP2, so the high bound is the conservative one.

Limits come only from the policy file: Jev 64000 per request and 32000 per question (VERIFIED,
unit inferred), DeepSeek 1048576 combined (VERIFIED). Every other limit is NOT_VERIFIED and is not
used. The irregular calendar here is a measurement sampler using the frozen gap law and seeds; the
temporal front's generator (FSE0-T1) replaces it when available.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final, Literal

from buildarticle.fse import contracts as fse
from buildarticle.fse.context.window import parse_policy, window_membership
from buildarticle.fse.ledger.authorization import REPO_ROOT
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    serialize_history_calendar_v2,
)

PROJECTION_VERSION: Final[str] = "fse-context-projection-v1"
LEGEND_OVERHEAD_BYTES: Final[int] = 1024
MEASURE_TRAJECTORY_ID: Final[str] = "fse-measure"
SERIALIZER_ID: Final[str] = (
    "buildarticle.longitudinal.contracts.serialize_history_calendar_v2 (read-only import) "
    f"+ {LEGEND_OVERHEAD_BYTES}-byte fixed legend; fallback used because "
    "buildarticle.fse.adapters.payload is not available"
)
AXES: Final[tuple[str, ...]] = ("lesson_index", "calendar_days")
JEV: Final[str] = "typesafe_jev"
DEEPSEEK: Final[str] = "openrouter_deepseek"
DEFAULT_POLICY: Final[Path] = REPO_ROOT / "configs" / "fse" / "context_policy_v1.json"
DEFAULT_CALIBRATION: Final[Path] = (
    REPO_ROOT / "runs" / "fse-v1" / "context" / "calibration_lp2.json"
)
DEFAULT_PROJECTION: Final[Path] = REPO_ROOT / "runs" / "fse-v1" / "context" / "projection_v1.json"


@dataclass(frozen=True, slots=True)
class Outcome:
    target_subject: str
    y: int | None
    duration_s: float
    secondary_tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LessonRecord:
    lesson_index: int
    elapsed_day: int
    outcomes: tuple[Outcome, ...]


@dataclass(frozen=True, slots=True)
class Triple:
    low: float
    central: float
    high: float


@dataclass(frozen=True, slots=True)
class TokenRatio:
    route: str
    pooled_ratio: Triple
    intercept_tokens: Triple
    slope_tokens_per_byte: Triple


def candidate_policies() -> list[object]:
    """FULL plus the fallback candidates 5, 10 and 20 on both the day and the lesson axis."""
    policies: list[object] = ["FULL"]
    for kind in ("days", "lessons"):
        for value in (5, 10, 20):
            policies.append({"kind": kind, "value": value})
    return policies


def policy_label(policy: object) -> str:
    kind, value = parse_policy(policy)
    return "FULL" if value is None else f"{kind}:{value}"


def _outcome_status(y: int | None) -> Literal["CORRECT", "INCORRECT", "NOT_ASSESSABLE"]:
    if y == 0:
        return "CORRECT"
    if y == 1:
        return "INCORRECT"
    if y is None:
        return "NOT_ASSESSABLE"
    raise ValueError(f"outcome must be 0, 1 or None, got {y!r}")


def events_for(lessons: Sequence[LessonRecord]) -> tuple[HistoricalEvent, ...]:
    """One public event per outcome; lesson k starts at its day's 09:00, one minute per outcome."""
    events: list[HistoricalEvent] = []
    for lesson in lessons:
        start = fse.timestamp_s(lesson.elapsed_day)
        for position, outcome in enumerate(lesson.outcomes):
            tags = tuple(dict.fromkeys((outcome.target_subject, *outcome.secondary_tags)))
            events.append(
                HistoricalEvent(
                    event_id=f"L{lesson.lesson_index:03d}-E{position}",
                    trajectory_id=MEASURE_TRAJECTORY_ID,
                    lesson_id=f"L{lesson.lesson_index:03d}",
                    day=lesson.lesson_index,
                    position=position,
                    t_seconds=start + 60 * position,
                    target_subject=outcome.target_subject,
                    all_tags=tags,
                    exercise_id=f"E{position}",
                    y=outcome.y,
                    outcome_status=_outcome_status(outcome.y),
                    duration_s=outcome.duration_s,
                )
            )
    return tuple(events)


def build_snapshot(
    lessons: Sequence[LessonRecord],
    *,
    prediction_elapsed_day: int,
    prediction_lesson_index: int,
    subject_ids: Sequence[str],
) -> HistorySnapshot:
    return HistorySnapshot(
        trajectory_id=MEASURE_TRAJECTORY_ID,
        as_of_day=prediction_lesson_index,
        prediction_t_seconds=fse.timestamp_s(prediction_elapsed_day),
        eligible_subject_ids=tuple(sorted(set(subject_ids))),
        events=events_for(lessons),
    )


def payload_bytes(snapshot: HistorySnapshot) -> int:
    """Bytes of the serialized causal history plus the fixed legend overhead."""
    return len(serialize_history_calendar_v2(snapshot).encode("utf-8")) + LEGEND_OVERHEAD_BYTES


def sample_irregular_days(replica: int, n_lessons: int = fse.N_LESSONS) -> list[int]:
    """Measurement sampler for one irregular calendar: frozen gap law and frozen seed."""
    if replica not in fse.REPLICAS:
        raise ValueError(f"replica must be one of {fse.REPLICAS}")
    rng = random.Random(fse.derive_seed("calendar_irregular", replica=replica))
    gaps = sorted(fse.IRREGULAR_GAP_WEIGHTS)
    weights = [fse.IRREGULAR_GAP_WEIGHTS[gap] for gap in gaps]
    days = [1]
    for _ in range(n_lessons - 1):
        days.append(days[-1] + rng.choices(gaps, weights=weights, k=1)[0])
    fse.validate_elapsed_days(days, "irregular")
    return days


def synthetic_lessons(
    days: Sequence[int],
    subject_ids: Sequence[str],
    *,
    duration_s: float,
) -> list[LessonRecord]:
    """Lessons with the agenda shape: 4 subjects x 2 exercises = 8 outcomes per lesson.

    Targets cycle through the subject pool and outcomes alternate 0 and 1. Only sizes are
    measured, so the content is a representative shape, not a simulated learner.
    """
    subjects = sorted(set(subject_ids))
    per_lesson = fse.OUTCOMES_PER_LESSON
    lessons: list[LessonRecord] = []
    for lesson_index, day in enumerate(days, start=1):
        outcomes = tuple(
            Outcome(
                target_subject=subjects[((lesson_index - 1) * per_lesson + p) % len(subjects)],
                y=(lesson_index + p) % 2,
                duration_s=duration_s,
            )
            for p in range(per_lesson)
        )
        lessons.append(LessonRecord(lesson_index=lesson_index, elapsed_day=day, outcomes=outcomes))
    return lessons


def _triple(block: Mapping[str, Any]) -> Triple:
    return Triple(
        low=float(block["low"]), central=float(block["central"]), high=float(block["high"])
    )


def ratios_from_calibration(calibration: Mapping[str, Any]) -> dict[str, TokenRatio]:
    ratios: dict[str, TokenRatio] = {}
    for route, block in calibration["routes"].items():
        affine = block["affine_for_projection"]
        ratios[route] = TokenRatio(
            route=route,
            pooled_ratio=_triple(block["bounds_for_projection"]),
            intercept_tokens=_triple(affine["intercept_tokens"]),
            slope_tokens_per_byte=_triple(affine["slope_tokens_per_byte"]),
        )
    return ratios


def estimate(size: int, ratio: TokenRatio) -> dict[str, float]:
    """Spec estimate (bytes x pooled ratio) with bounds widened to include the affine model."""
    pooled = ratio.pooled_ratio
    affine = ratio.intercept_tokens
    slope = ratio.slope_tokens_per_byte
    affine_low = affine.low + slope.low * size
    affine_central = affine.central + slope.central * size
    affine_high = affine.high + slope.high * size
    return {
        "low": min(size * pooled.low, affine_low),
        "central": size * pooled.central,
        "high": max(size * pooled.high, affine_high),
        "affine_central": affine_central,
    }


def _check(value: float, limit: float, margin: float) -> dict[str, Any]:
    fraction = value / limit
    return {
        "estimate_high_tokens": round(value),
        "limit_tokens": limit,
        "limit_status": "VERIFIED",
        "fraction_of_limit": round(fraction, 4),
        "fits_raw": value <= limit,
        "fits_with_margin": fraction <= margin,
    }


def route_checks(
    size: int,
    ratios: Mapping[str, TokenRatio],
    policy: Mapping[str, Any],
    *,
    questions_per_request: int,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Checks of one payload against every verified limit, with the margin from the policy."""
    margin = float(policy["margin_fraction"])
    limits = policy["verified_limits"]
    checks: dict[str, dict[str, dict[str, Any]]] = {}
    if JEV in ratios:
        ratio = ratios[JEV]
        jev = limits[JEV]
        question_share = ratio.intercept_tokens.high / questions_per_request
        question_high = ratio.slope_tokens_per_byte.high * size + question_share
        checks[JEV] = {
            "per_request": _check(
                estimate(size, ratio)["high"], float(jev["per_request_tokens"]), margin
            ),
            "per_question": _check(question_high, float(jev["per_question_tokens"]), margin),
        }
    if DEEPSEEK in ratios:
        completion = float(policy["deepseek_completion_reserve_tokens"])
        checks[DEEPSEEK] = {
            "prompt_plus_completion": _check(
                estimate(size, ratios[DEEPSEEK])["high"] + completion,
                float(limits[DEEPSEEK]["context_tokens"]),
                margin,
            )
        }
    return checks


def _max_fraction(checks: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> float:
    return max(
        (float(item["fraction_of_limit"]) for route in checks.values() for item in route.values()),
        default=0.0,
    )


def _row(
    *,
    calendar: str,
    axis: str,
    milestone: int,
    policy: object,
    prefix: Sequence[LessonRecord],
    prediction_day: int,
    prediction_index: int,
    subject_ids: Sequence[str],
    ratios: Mapping[str, TokenRatio],
    context_policy: Mapping[str, Any] | None,
    questions_per_request: int,
) -> dict[str, Any]:
    members = window_membership(
        prediction_day,
        [lesson.elapsed_day for lesson in prefix],
        policy,
        prediction_lesson_index=prediction_index,
    )
    selected = [prefix[i] for i in members]
    size = payload_bytes(
        build_snapshot(
            selected,
            prediction_elapsed_day=prediction_day,
            prediction_lesson_index=prediction_index,
            subject_ids=subject_ids,
        )
    )
    estimates = {
        route: {key: round(value) for key, value in estimate(size, ratio).items()}
        for route, ratio in ratios.items()
    }
    checks: dict[str, dict[str, dict[str, Any]]] = {}
    if context_policy is not None:
        checks = route_checks(
            size, ratios, context_policy, questions_per_request=questions_per_request
        )
    return {
        "calendar": calendar,
        "axis": axis,
        "milestone": milestone,
        "policy": policy_label(policy),
        "prediction_elapsed_day": prediction_day,
        "prediction_lesson_index": prediction_index,
        "n_lessons": len(selected),
        "n_events": sum(len(lesson.outcomes) for lesson in selected),
        "payload_bytes": size,
        "est_prompt_tokens": estimates,
        "limit_checks": checks,
        "max_fraction_of_limit": round(_max_fraction(checks), 4),
        "fits_all_routes_with_margin": bool(checks)
        and _max_fraction(checks) <= float((context_policy or {}).get("margin_fraction", 0.0)),
    }


def measure_prefixes(
    lessons: Sequence[LessonRecord],
    milestones: Sequence[int] = fse.MILESTONES,
    *,
    subject_ids: Sequence[str],
    calendar: str,
    policies: Sequence[object] = ("FULL",),
    ratios: Mapping[str, TokenRatio] | None = None,
    context_policy: Mapping[str, Any] | None = None,
    questions_per_request: int = 21,
) -> list[dict[str, Any]]:
    """Measure every milestone on both axes for every policy.

    Lesson axis: prefix = lessons with index <= M; the prediction is for lesson M + 1 on the day
    after the prefix's last lesson. Calendar axis: prefix = lessons with elapsed day <= M; the
    prediction is on day M + 1. Both prefixes are cumulative and right-closed, as in contracts.
    """
    ordered = sorted(lessons, key=lambda lesson: lesson.lesson_index)
    rows: list[dict[str, Any]] = []
    for axis in AXES:
        for milestone in milestones:
            if axis == "lesson_index":
                prefix = [lesson for lesson in ordered if lesson.lesson_index <= milestone]
                prediction_day = prefix[-1].elapsed_day + 1 if prefix else 1
            else:
                prefix = [lesson for lesson in ordered if lesson.elapsed_day <= milestone]
                prediction_day = milestone + 1
            prediction_index = (prefix[-1].lesson_index if prefix else 0) + 1
            for policy in policies:
                rows.append(
                    _row(
                        calendar=calendar,
                        axis=axis,
                        milestone=milestone,
                        policy=policy,
                        prefix=prefix,
                        prediction_day=prediction_day,
                        prediction_index=prediction_index,
                        subject_ids=subject_ids,
                        ratios=ratios or {},
                        context_policy=context_policy,
                        questions_per_request=questions_per_request,
                    )
                )
    return rows


def _fits(rows: Sequence[Mapping[str, Any]]) -> bool:
    return all(bool(row["fits_all_routes_with_margin"]) for row in rows)


def max_window_fitting(
    lessons: Sequence[LessonRecord],
    *,
    kind: str,
    subject_ids: Sequence[str],
    calendar: str,
    ratios: Mapping[str, TokenRatio],
    context_policy: Mapping[str, Any],
    questions_per_request: int,
) -> int:
    """Largest window W (days or lessons) whose rows fit every route with margin (0 if none).

    Payload grows with W for a fixed prefix, so the fit is monotone and a binary search is exact.
    """

    def fits(width: int) -> bool:
        return _fits(
            measure_prefixes(
                lessons,
                subject_ids=subject_ids,
                calendar=calendar,
                policies=[{"kind": kind, "value": width}],
                ratios=ratios,
                context_policy=context_policy,
                questions_per_request=questions_per_request,
            )
        )

    low, high = 1, fse.N_LESSONS
    if not fits(low):
        return 0
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return low


def max_full_prefix(
    lessons: Sequence[LessonRecord],
    *,
    axis: str,
    subject_ids: Sequence[str],
    ratios: Mapping[str, TokenRatio],
    context_policy: Mapping[str, Any],
    questions_per_request: int,
) -> int:
    """Largest milestone M (lessons or elapsed days) whose FULL prefix fits every route."""
    ordered = sorted(lessons, key=lambda lesson: lesson.lesson_index)

    def fits(milestone: int) -> bool:
        if axis == "lesson_index":
            prefix = [lesson for lesson in ordered if lesson.lesson_index <= milestone]
            prediction_day = prefix[-1].elapsed_day + 1 if prefix else 1
        else:
            prefix = [lesson for lesson in ordered if lesson.elapsed_day <= milestone]
            prediction_day = milestone + 1
        row = _row(
            calendar="search",
            axis=axis,
            milestone=milestone,
            policy="FULL",
            prefix=prefix,
            prediction_day=prediction_day,
            prediction_index=(prefix[-1].lesson_index if prefix else 0) + 1,
            subject_ids=subject_ids,
            ratios=ratios,
            context_policy=context_policy,
            questions_per_request=questions_per_request,
        )
        return bool(row["fits_all_routes_with_margin"])

    low, high = 1, fse.N_LESSONS
    if not fits(low):
        return 0
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return low


def scope_summary(rows: Sequence[Mapping[str, Any]], margin: float) -> dict[str, dict[str, Any]]:
    """Per policy: the largest fraction of any limit over all axes and milestones of a scope."""
    summary: dict[str, dict[str, Any]] = {}
    for row in rows:
        label = str(row["policy"])
        entry = summary.setdefault(label, {"max_fraction_of_limit": 0.0})
        entry["max_fraction_of_limit"] = max(
            float(entry["max_fraction_of_limit"]), float(row["max_fraction_of_limit"])
        )
    for entry in summary.values():
        entry["fits_with_margin"] = float(entry["max_fraction_of_limit"]) <= margin
    return summary


def serializer_validation(
    calibration: Mapping[str, Any],
    subject_ids: Sequence[str],
    duration_s: float,
) -> dict[str, Any]:
    """Compare the synthetic 49-lesson payload with the real LP2 history of 49 lessons."""
    matches = [
        pair for pair in calibration["per_call_pairs"][JEV] if int(pair["history_lessons"]) == 49
    ]
    if not matches:
        return {"status": "NOT_AVAILABLE", "reason": "no LP2 Jev history with 49 lessons"}
    real = int(matches[0]["history_bytes"])
    lessons = synthetic_lessons(range(1, 50), subject_ids, duration_s=duration_s)
    snapshot = build_snapshot(
        lessons,
        prediction_elapsed_day=50,
        prediction_lesson_index=50,
        subject_ids=subject_ids,
    )
    synthetic = len(serialize_history_calendar_v2(snapshot).encode("utf-8"))
    return {
        "status": "COMPUTED",
        "lp2_history_bytes_49_lessons": real,
        "synthetic_history_bytes_49_lessons": synthetic,
        "relative_difference": round((synthetic - real) / real, 4),
        "note": "same serializer; differences come from duration digits and subject content",
    }


def build_projection(
    calibration: Mapping[str, Any],
    context_policy: Mapping[str, Any],
    *,
    replicas: Sequence[int] = fse.REPLICAS,
) -> dict[str, Any]:
    """Worst case (daily calendar, 8 outcomes per lesson) and irregular cases, every policy."""
    subject_ids = [str(s) for s in calibration["subject_ids"]]
    if len(set(subject_ids)) != fse.SUBJECT_POOL_SIZE:
        raise ValueError(f"expected {fse.SUBJECT_POOL_SIZE} subjects in the calibration")
    duration = float(calibration["duration_mean_s"])
    questions = int(calibration["jev_questions_per_request"][0])
    margin = float(context_policy["margin_fraction"])
    ratios = ratios_from_calibration(calibration)
    policies = candidate_policies()
    daily = synthetic_lessons(range(1, fse.N_LESSONS + 1), subject_ids, duration_s=duration)
    common: dict[str, Any] = {
        "subject_ids": subject_ids,
        "ratios": ratios,
        "context_policy": context_policy,
        "questions_per_request": questions,
    }
    scopes: dict[str, Any] = {}
    daily_rows = measure_prefixes(daily, calendar="daily", policies=policies, **common)
    scopes["daily"] = {
        "rows_source": "worst_case_daily",
        "policies": scope_summary(daily_rows, margin),
        "max_window": {
            "days": max_window_fitting(daily, kind="days", calendar="daily", **_limit_args(common)),
            "lessons": max_window_fitting(
                daily, kind="lessons", calendar="daily", **_limit_args(common)
            ),
        },
        "max_full_lessons": max_full_prefix(
            daily,
            axis="lesson_index",
            subject_ids=subject_ids,
            ratios=ratios,
            context_policy=context_policy,
            questions_per_request=questions,
        ),
    }
    irregular_rows: dict[str, Any] = {}
    for replica in replicas:
        days = sample_irregular_days(replica)
        lessons = synthetic_lessons(days, subject_ids, duration_s=duration)
        label = f"irregular-r{replica}"
        rows = measure_prefixes(lessons, calendar=label, policies=policies, **common)
        irregular_rows[str(replica)] = {
            "elapsed_day_span": days[-1],
            "mean_gap_days": round((days[-1] - 1) / (len(days) - 1), 4),
            "rows": rows,
        }
        scopes[label] = {
            "rows_source": f"irregular_cases.{replica}.rows",
            "policies": scope_summary(rows, margin),
            "max_window": {
                "days": max_window_fitting(
                    lessons, kind="days", calendar=label, **_limit_args(common)
                ),
                "lessons": max_window_fitting(
                    lessons, kind="lessons", calendar=label, **_limit_args(common)
                ),
            },
            "max_full_lessons": max_full_prefix(
                lessons,
                axis="lesson_index",
                subject_ids=subject_ids,
                ratios=ratios,
                context_policy=context_policy,
                questions_per_request=questions,
            ),
        }
    recommendation = _recommend(scopes, context_policy)
    return {
        "artifact": "projection_v1",
        "contract": PROJECTION_VERSION,
        "created_by": "implementation agent B2 (FSE0-B2)",
        "policy_source": "configs/fse/context_policy_v1.json",
        "policy_status": context_policy["status"],
        "margin_fraction": margin,
        "serializer": SERIALIZER_ID,
        "legend_overhead_bytes": LEGEND_OVERHEAD_BYTES,
        "outcomes_per_lesson": fse.OUTCOMES_PER_LESSON,
        "duration_mean_s_used": duration,
        "jev_questions_per_request": questions,
        "ratios_used": {route: asdict(ratio) for route, ratio in ratios.items()},
        "verified_limits_used": context_policy["verified_limits"],
        "not_verified_limits": [
            "typesafe_jev_request_bytes",
            "typesafe_jev_long_context_header",
            "haiku_subagent_subscription (informational only, not a constraint)",
            "any_other_limit",
        ],
        "serializer_validation": serializer_validation(calibration, subject_ids, duration),
        "scopes": scopes,
        "recommendation": recommendation,
        "worst_case_daily": daily_rows,
        "irregular_cases": irregular_rows,
    }


def _limit_args(common: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "subject_ids": common["subject_ids"],
        "ratios": common["ratios"],
        "context_policy": common["context_policy"],
        "questions_per_request": common["questions_per_request"],
    }


def _recommend(scopes: Mapping[str, Any], context_policy: Mapping[str, Any]) -> dict[str, Any]:
    labels = [policy_label(policy) for policy in candidate_policies()]
    fits_everywhere = {
        label: all(scope["policies"][label]["fits_with_margin"] for scope in scopes.values())
        for label in labels
    }
    chosen = next(
        (
            policy_label(candidate)
            for candidate in context_policy["fallback_candidates"]
            if fits_everywhere[policy_label(candidate)]
        ),
        None,
    )
    return {
        "reference_full_fits_every_scope": fits_everywhere["FULL"],
        "policies_fitting_every_scope": [label for label in labels if fits_everywhere[label]],
        "first_fitting_fallback_candidate": chosen,
        "note": (
            "Recommendation only. The window is decided by the integrator (D-14, D-17) and "
            "recorded "
            "in the freeze; this field does not set context_policy_v1.json 'selected'."
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project FSE context growth (no model call).")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--calibration", type=Path, default=DEFAULT_CALIBRATION)
    parser.add_argument("--out", type=Path, default=DEFAULT_PROJECTION)
    args = parser.parse_args(argv)
    context_policy = json.loads(args.policy.read_text(encoding="utf-8"))
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    document = build_projection(calibration, context_policy)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
