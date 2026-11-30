"""Fast tests of the independent QA (WQA) helper formulas in scripts/lpr_independent_qa.py."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "lpr_independent_qa.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("wqa_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


qa = _load()


def test_tie_aware_concordance_hand_example() -> None:
    # rates: a 1.0, b 0.5, c 0.0, d excluded (only NA); a/b concordant, a/c tie, b/c discordant
    outcomes = {"a": [1, 1], "b": [1, 0], "c": [0], "d": [None]}
    scores = {"a": 0.9, "b": 0.2, "c": 0.9, "d": 0.0}
    credit, pairs, pred_ties, obs_ties = qa.tie_aware_concordance(outcomes, scores)
    assert (credit, pairs, pred_ties, obs_ties) == (1.5, 3, 1, 0)


def test_observed_ties_are_skipped_and_id_tiebreak_differs() -> None:
    outcomes = {"a": [0], "b": [1], "c": [1]}
    scores = {"a": 0.5, "b": 0.5, "c": 0.5}
    assert qa.tie_aware_concordance(outcomes, scores) == (1.0, 2, 2, 1)
    # ID tie-break ranks "a" (rate 0) first: both comparable pairs discordant
    assert qa.id_tiebreak_concordance(outcomes, scores) == 0.0


def test_baseline_formulas() -> None:
    events = [("s1", 1), ("s1", 0), ("s2", 1), ("s2", None), ("s3", 1)]
    b = qa.my_baselines(events, ["s1", "s2", "s4"])
    prev = (3 + 1) / (4 + 2)
    assert b["prevalence"]["s4"] == pytest.approx(prev)
    assert b["null"] == {"s1": 0.0, "s2": 0.0, "s4": 0.0}
    assert b["frequency"]["s1"] == pytest.approx((1 + 5 * prev) / (2 + 5))
    assert b["frequency"]["s4"] == pytest.approx(prev)
    assert b["alpha"]["s2"] == pytest.approx((1 + 10 * qa.PRIOR_P) / (1 + 10))


@pytest.mark.parametrize(
    ("gap", "label"), [(None, "first"), (1, "1"), (2, "2-3"), (3, "2-3"), (4, "4-7"), (7, "4-7"),
                       (8, "8+"), (40, "8+")],
)  # fmt: skip
def test_gap_bins(gap: int | None, label: str) -> None:
    assert qa.gap_bin(gap) == label


def test_calendar_and_lesson_windows_differ_on_irregular_calendar() -> None:
    by_day = [("e1", 1), ("e2", 2), ("e3", 6), ("e4", 7)]
    by_lesson = [("e1", 1), ("e2", 2), ("e3", 3), ("e4", 4)]
    assert qa.calendar_members(by_day, 12, 2) == []
    assert qa.calendar_members(by_day, 12, 6) == ["e3", "e4"]
    assert qa.calendar_members(by_day, 7, 1) == ["e3"]
    assert qa.lesson_members(by_lesson, 5, 2) == ["e3", "e4"]


def test_recall_and_e_star() -> None:
    assert qa.recall_value(0.5, 0.9, 2.0, 2) == pytest.approx(0.5 + 0.4 * 0.5)
    assert qa.recall_value(0.5, 0.9, 2.0, 0) == pytest.approx(0.9)
    assert qa.e_star_value(None, 1.0) == 0.0
    assert qa.e_star_value(1.0, 1.0) == pytest.approx(0.5)
    assert qa.log_loss_value(0.0, 1) == pytest.approx(-math.log(1e-6))


def test_expected_subject_update_incorrect_then_correct() -> None:
    params = {
        "learning": {
            "gain_correct": 0.1,
            "gain_error_with_feedback": 0.05,
            "gain_error_without_feedback": 0.0,
            "gain_not_assessable": 0.0,
            "consolidation_rate": 0.2,
        },
        "retention": {
            "stability_growth_on_success": 2.0,
            "massed_growth_share": 0.5,
            "lapse_factor_on_error": 0.5,
            "min_half_life_days": 0.5,
            "max_half_life_days": 30.0,
        },
    }
    subj = {"mastery": 0.8, "floor": 0.4, "half_life_days": 2.0, "last_day": 1,
            "attempts": 0, "correct": 0, "errors": 0}  # fmt: skip
    out = qa.expected_subject_update(subj, params, 3, ["INCORRECT", "CORRECT"])
    r = 0.4 + 0.4 * 0.5  # recall after a 2-day gap with half-life 2
    r += 0.05 * (1 - r)
    h = 2.0 * 0.5
    r += 0.1 * (1 - r)
    h *= 1 + 1.0 * (0.5 + 0.5 * 0.0)  # second attempt: r_now = 1 (massed)
    b = 0.4 + 0.2 * (r - 0.4)
    assert out["mastery"] == pytest.approx(r)
    assert out["half_life_days"] == pytest.approx(h)
    assert out["floor"] == pytest.approx(b)
    assert (out["attempts"], out["correct"], out["errors"], out["last_day"]) == (2, 1, 1, 3)


def test_canonical_fingerprint_is_key_order_independent() -> None:
    assert qa.fp({"b": 1, "a": [1, 2]}) == qa.fp({"a": [1, 2], "b": 1})
    assert qa.canon({"b": 1, "a": "é"}) == '{"a":"é","b":1}'


def test_post_lp2_refuses_output_inside_run(tmp_path: Path) -> None:
    assert qa.main(["post-lp2", "--run-dir", str(tmp_path), "--out", str(tmp_path / "qa")]) == 2


def test_response_schema_check() -> None:
    expected = [{"position": 0, "exercise_id": "e0"}]
    good = b'{"responses":[{"position":0,"exercise_id":"e0","response_text":"ola"}]}'
    assert qa.response_schema_ok(good, expected) is None
    assert qa.response_schema_ok(good.replace(b"0,", b"false,", 1), expected) == "position"
    dup = (
        b'{"responses":[{"position":0,"exercise_id":"e0","response_text":"a","response_text":"b"}]}'
    )
    assert qa.response_schema_ok(dup, expected) is not None
    long_text = b'{"responses":[{"position":0,"exercise_id":"e0","response_text":"' + b"a" * 601
    assert qa.response_schema_ok(long_text + b'"}]}', expected) == "response_text"


def test_own_snapshot_id_matches_contract() -> None:
    from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot
    from buildarticle.longitudinal.history import event_to_dict

    ev = HistoricalEvent("t/d01/p00", "t", "t/d01", 1, 0, 32400, "a", ("a", "b"), "x", 1,
                         "INCORRECT", 9.5)  # fmt: skip
    snap = HistorySnapshot("t", 2, 86400 + 32400, ("a", "b"), (ev,))
    assert qa.own_snapshot_id("t", 2, 86400 + 32400, ["a", "b"], [event_to_dict(ev)]) == (
        snap.snapshot_id
    )


def test_own_evaluation_profiles_macro_micro() -> None:
    rows = [
        ("tA", "A", 1, "s1", 1, 0.9, 0.9), ("tA", "A", 1, "s2", 0, 0.1, 0.1),
        ("tD", "D", 1, "s1", 1, 0.2, 0.2), ("tD", "D", 1, "s2", 0, 0.2, 0.2),
        ("tD", "D", 2, "s1", 0, 0.7, 0.7), ("tD", "D", 2, "s2", 1, 0.3, 0.3),
    ]  # fmt: skip
    out = qa.own_evaluation(rows)
    assert out["profiles"]["A"]["concordance"] == 1.0
    assert out["profiles"]["D"]["concordance"] == pytest.approx(0.25)
    assert out["macro"] == pytest.approx(0.625)
    assert out["micro"] == pytest.approx(1.5 / 3)
    assert out["brier"] == pytest.approx(sum((p - y) ** 2 for *_, y, _s, p in rows) / len(rows))
