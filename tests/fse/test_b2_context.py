"""B2.3: causal window policy and context measurement. Synthetic fixtures; no model call."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse import contracts as fse
from buildarticle.fse.context.measure import (
    LEGEND_OVERHEAD_BYTES,
    Outcome,
    build_projection,
    build_snapshot,
    candidate_policies,
    estimate,
    measure_prefixes,
    payload_bytes,
    ratios_from_calibration,
    sample_irregular_days,
    synthetic_lessons,
)
from buildarticle.fse.context.window import parse_policy, window_membership
from buildarticle.longitudinal.contracts import serialize_history_calendar_v2

REPO = Path(__file__).resolve().parents[2]
POLICY_PATH = REPO / "configs" / "fse" / "context_policy_v1.json"
SUBJECTS = [f"subject_{i:02d}" for i in range(21)]


def _policy() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    return loaded


def _calibration() -> dict[str, Any]:
    """A fixed calibration fixture with the shape of runs/fse-v1/context/calibration_lp2.json."""
    return {
        "subject_ids": SUBJECTS,
        "duration_mean_s": 22.5,
        "jev_questions_per_request": [21],
        "per_call_pairs": {"typesafe_jev": []},
        "routes": {
            "typesafe_jev": {
                "bounds_for_projection": {"low": 0.75, "central": 0.77, "high": 0.80},
                "affine_for_projection": {
                    "intercept_tokens": {"central": 5199.0, "low": 5000.0, "high": 5400.0},
                    "slope_tokens_per_byte": {"central": 0.565, "low": 0.55, "high": 0.58},
                },
            },
            "openrouter_deepseek": {
                "bounds_for_projection": {"low": 0.383, "central": 0.388, "high": 0.395},
                "affine_for_projection": {
                    "intercept_tokens": {"central": 1121.0, "low": 1000.0, "high": 1200.0},
                    "slope_tokens_per_byte": {"central": 0.3375, "low": 0.33, "high": 0.345},
                },
            },
        },
    }


def _random_days(seed: int, n: int) -> list[int]:
    rng = random.Random(seed)
    days = [1]
    for _ in range(n - 1):
        days.append(days[-1] + rng.randint(1, 3))
    return days


# ---------------------------------------------------------------- window policy (B2.3)


@pytest.mark.parametrize("seed", range(40))
def test_membership_never_includes_a_lesson_on_or_after_the_prediction_day(seed: int) -> None:
    rng = random.Random(1000 + seed)
    days = _random_days(seed, 30)
    prediction = rng.randint(1, days[-1] + 3)
    width = rng.randint(1, 12)
    for policy in ("FULL", {"kind": "days", "value": width}):
        members = window_membership(prediction, days, policy)
        assert all(days[i] < prediction for i in members)


def test_same_day_lesson_is_excluded_by_the_strict_rule() -> None:
    assert window_membership(3, [1, 2, 3], "FULL") == (0, 1)
    assert window_membership(3, [1, 2, 3], {"kind": "days", "value": 9}) == (0, 1)


def test_days_window_is_d_minus_w_through_d_minus_one() -> None:
    days = list(range(1, 11))
    assert window_membership(10, days, {"kind": "days", "value": 3}) == (6, 7, 8)
    assert window_membership(10, days, {"kind": "days", "value": 1}) == (8,)


def test_lessons_window_uses_the_last_w_lessons_before_the_prediction() -> None:
    days = list(range(1, 11))
    assert window_membership(
        10, days, {"kind": "lessons", "value": 3}, prediction_lesson_index=10
    ) == (6, 7, 8)


@pytest.mark.parametrize("seed", range(20))
def test_full_and_windowed_memberships_are_nested(seed: int) -> None:
    rng = random.Random(2000 + seed)
    days = _random_days(seed, 25)
    prediction = rng.randint(2, days[-1] + 2)
    full = set(window_membership(prediction, days, "FULL"))
    previous: set[int] = set()
    for width in range(1, 15):
        current = set(window_membership(prediction, days, {"kind": "days", "value": width}))
        assert previous <= current <= full
        previous = current
    previous = set()
    consistent_index = sum(1 for d in days if d < prediction) + 1
    for width in range(1, 15):
        policy = {"kind": "lessons", "value": width}
        current = set(
            window_membership(prediction, days, policy, prediction_lesson_index=consistent_index)
        )
        assert previous <= current <= full
        previous = current


def test_every_competitor_calls_the_same_function() -> None:
    def p_history(
        prediction: int, days: list[int], policy: object, lesson_index: int | None
    ) -> tuple[int, ...]:
        return window_membership(prediction, days, policy, prediction_lesson_index=lesson_index)

    def deepseek_history(
        prediction: int, days: list[int], policy: object, lesson_index: int | None
    ) -> tuple[int, ...]:
        return window_membership(prediction, days, policy, prediction_lesson_index=lesson_index)

    days = _random_days(7, 20)
    index = sum(1 for d in days if d < 15) + 1
    for policy in candidate_policies():
        lesson_index = index if parse_policy(policy)[0] == "lessons" else None
        first = p_history(15, days, policy, lesson_index)
        assert first == deepseek_history(15, days, policy, lesson_index)
        assert first == window_membership(15, days, policy, prediction_lesson_index=lesson_index)


def test_inconsistent_clock_and_bad_input_are_refused() -> None:
    with pytest.raises(ValueError, match="disagree"):
        window_membership(3, [1, 2, 3], "FULL", prediction_lesson_index=2)
    with pytest.raises(ValueError, match="needs prediction_lesson_index"):
        window_membership(3, [1, 2, 3], {"kind": "lessons", "value": 2})
    with pytest.raises(ValueError, match="strictly increasing"):
        window_membership(3, [1, 3, 2], "FULL")
    with pytest.raises(ValueError, match="positive integer"):
        window_membership(0, [1], "FULL")
    with pytest.raises(ValueError):
        parse_policy("LAST")
    with pytest.raises(ValueError):
        parse_policy({"kind": "weeks", "value": 3})
    with pytest.raises(ValueError):
        parse_policy({"kind": "days", "value": True})
    with pytest.raises(ValueError):
        parse_policy({"kind": "days", "value": 0})


# ---------------------------------------------------------------- measurement (B2.3)


def test_payload_is_serializer_output_plus_the_fixed_legend() -> None:
    lessons = synthetic_lessons(range(1, 6), SUBJECTS, duration_s=20.0)
    snapshot = build_snapshot(
        lessons, prediction_elapsed_day=6, prediction_lesson_index=6, subject_ids=SUBJECTS
    )
    text = serialize_history_calendar_v2(snapshot)
    assert payload_bytes(snapshot) == len(text.encode("utf-8")) + LEGEND_OVERHEAD_BYTES
    assert LEGEND_OVERHEAD_BYTES == 1024


def test_bytes_grow_strictly_with_the_number_of_lessons() -> None:
    lessons = synthetic_lessons(range(1, 61), SUBJECTS, duration_s=22.5)
    sizes = [
        payload_bytes(
            build_snapshot(
                lessons[:n],
                prediction_elapsed_day=n + 1,
                prediction_lesson_index=n + 1,
                subject_ids=SUBJECTS,
            )
        )
        for n in range(1, 61)
    ]
    assert all(later > earlier for earlier, later in zip(sizes, sizes[1:], strict=False))


def test_outcomes_per_lesson_match_the_agenda() -> None:
    lessons = synthetic_lessons(range(1, 4), SUBJECTS, duration_s=20.0)
    assert all(len(lesson.outcomes) == fse.OUTCOMES_PER_LESSON == 8 for lesson in lessons)
    assert isinstance(lessons[0].outcomes[0], Outcome)


def test_irregular_sampler_is_deterministic_and_follows_the_frozen_gap_law() -> None:
    days = sample_irregular_days(1)
    assert days == sample_irregular_days(1)
    gaps = [later - earlier for earlier, later in zip(days, days[1:], strict=False)]
    assert set(gaps) <= set(fse.IRREGULAR_GAP_WEIGHTS)
    assert days[-1] <= fse.IRREGULAR_MAX_SPAN_DAYS
    for replica in fse.REPLICAS:
        mean_gap = (sample_irregular_days(replica)[-1] - 1) / 199
        assert 1.5 < mean_gap < 2.7


def test_projection_at_200_lessons_is_reported_with_ordered_bounds() -> None:
    ratios = ratios_from_calibration(_calibration())
    lessons = synthetic_lessons(range(1, 201), SUBJECTS, duration_s=22.5)
    rows = measure_prefixes(
        lessons,
        (200,),
        subject_ids=SUBJECTS,
        calendar="daily",
        policies=["FULL", {"kind": "days", "value": 20}],
        ratios=ratios,
        context_policy=_policy(),
        questions_per_request=21,
    )
    full = next(r for r in rows if r["axis"] == "lesson_index" and r["policy"] == "FULL")
    assert full["n_lessons"] == 200
    assert full["n_events"] == 1600
    for route in ("typesafe_jev", "openrouter_deepseek"):
        bounds = full["est_prompt_tokens"][route]
        assert bounds["low"] <= bounds["central"] <= bounds["high"]
    jev = full["limit_checks"]["typesafe_jev"]
    assert jev["per_request"]["limit_tokens"] == 64000
    assert jev["per_request"]["fits_raw"] is False
    assert jev["per_question"]["fits_raw"] is False
    small = next(r for r in rows if r["axis"] == "lesson_index" and r["policy"] == "days:20")
    assert small["n_lessons"] == 20
    assert small["limit_checks"]["typesafe_jev"]["per_question"]["fits_with_margin"] is True
    assert small["fits_all_routes_with_margin"] is True


def test_estimate_widens_the_spec_bounds_with_the_affine_model() -> None:
    ratio = ratios_from_calibration(_calibration())["typesafe_jev"]
    result = estimate(100_000, ratio)
    assert result["low"] <= result["central"] <= result["high"]
    assert result["affine_central"] == pytest.approx(5199.0 + 0.565 * 100_000)


def test_projection_has_worst_case_irregular_and_recommendation_sections() -> None:
    doc = build_projection(_calibration(), _policy(), replicas=(1,))
    assert len(doc["worst_case_daily"]) == 2 * 4 * len(candidate_policies())
    assert len(doc["irregular_cases"]["1"]["rows"]) == len(doc["worst_case_daily"])
    assert set(doc["scopes"]) == {"daily", "irregular-r1"}
    assert doc["recommendation"]["reference_full_fits_every_scope"] is False
    assert doc["recommendation"]["first_fitting_fallback_candidate"] == "days:20"
    assert doc["verified_limits_used"]["typesafe_jev"]["per_question_tokens"] == 32000


def test_projection_refuses_a_calibration_without_21_subjects() -> None:
    calibration = _calibration()
    calibration["subject_ids"] = SUBJECTS[:20]
    with pytest.raises(ValueError, match="21 subjects"):
        build_projection(calibration, _policy(), replicas=(1,))


def test_policy_file_holds_the_verified_limits_with_citation_and_marks_the_rest() -> None:
    policy = _policy()
    limits = policy["verified_limits"]
    assert limits["typesafe_jev"]["per_request_tokens"] == 64000
    assert limits["typesafe_jev"]["per_question_tokens"] == 32000
    assert limits["openrouter_deepseek"]["context_tokens"] == 1048576
    assert limits["typesafe_jev_request_bytes"]["status"] == "NOT_VERIFIED"
    assert limits["any_other_limit"]["status"] == "NOT_VERIFIED"
    assert limits["haiku_subagent_subscription"]["used_as_constraint"] is False
    assert policy["selected"] is None
    cited = policy["verified_limit_source"]["report"]
    assert (REPO / cited).exists()
    assert policy["margin_fraction"] == 0.8
