"""Independent hand-calculated C4 examples, not LP2 acceptance criteria."""

import pytest

from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import (
    TargetAttempt,
    annotate_gaps,
    c4_report,
)


def attempt(profile: str, lesson: int, day: int, subject: str, y: int | None) -> TargetAttempt:
    return TargetAttempt(profile, profile, lesson, day, subject, y)


def test_prelesson_gaps_use_target_only_and_calendar_days() -> None:
    rows = [
        attempt("A", 1, 1, "x", 0),
        attempt("A", 1, 1, "x", 1),
        attempt("A", 2, 3, "y", None),
        attempt("A", 2, 3, "x", 0),
        attempt("A", 3, 9, "y", 1),
        attempt("A", 3, 9, "x", 1),
    ]
    annotated = annotate_gaps(rows)
    assert [r.target_gap for r in annotated] == [None, None, None, 2, None, 6]
    assert [r.usage_gap for r in annotated] == [None, None, 2, 2, 6, 6]
    assert [r.previous_exposures for r in annotated] == [0, 0, 0, 2, 0, 3]


def test_hand_computed_interaction_and_missing_support() -> None:
    rows = []
    for profile in ("A", "D"):
        rows.extend(
            [
                attempt(profile, 1, 1, "x", 0),
                attempt(profile, 2, 2, "x", 0),
                attempt(profile, 3, 6, "x", 1 if profile == "D" else 0),
            ]
        )
    report = c4_report(rows)
    assert report["I_forgetting"] == 1.0
    assert report["verdict"] == "NOT_ASSESSED"
    assert c4_report(rows[:2])["I_forgetting"] is None


def test_invalid_calendar_and_outcomes_are_rejected() -> None:
    with pytest.raises(ValueError):
        TargetAttempt("a", "A", 1, 1, "x", 2)
    with pytest.raises(ValueError):
        annotate_gaps([attempt("A", 1, 2, "x", 0), attempt("A", 2, 2, "x", 1)])
    with pytest.raises(ValueError):
        annotate_gaps([attempt("A", 1, 1, "x", 0), attempt("A", 3, 5, "x", 1)])
