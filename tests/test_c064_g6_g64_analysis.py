"""Synthetic tests for the G6.4/G6.5 analysis helpers (no restricted data is read)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import g6_phase2_g64_analysis as g64  # noqa: E402


def _subject(sid: str, state: str, assess: str = "ASSESSABLE", pos: int = 0) -> dict[str, Any]:
    return {
        "subject_id": sid,
        "assessability": assess,
        "state": state,
        "positions": [pos],
        "direct_positions": [pos],
        "relational_positions": [],
    }


def _unit(
    uid: str,
    weight: float | None,
    haiku: str,
    jev: str,
    *,
    adjudicator: str = "opus",
    stratum: str = "s1",
    state: str = "ERROR_SUPPORTED",
    events: int = 1,
) -> g64.Unit:
    return g64.Unit(
        uid,
        "S-AUD-P" if weight else "S-AUD-D",
        f"p-{uid}",
        f"fp-{uid}",
        "error",
        stratum if weight else None,
        weight,
        events,
        adjudicator,
        "low",
        False,
        {"a.b": _subject("a.b", state)},
        {"haiku": {"a.b": haiku}, "jev": {"a.b": jev}},
    )


def test_ht_ratio_equal_weights_is_mean_and_events_reweight() -> None:
    units = [
        _unit("1", 2.0, "SUPPORTED", "SUPPORTED", events=1),
        _unit("2", 2.0, "OTHER_UNSUPPORTED", "SUPPORTED", events=3),
    ]
    by_pattern = g64._ht_ratio(units, lambda u: g64._indicator(u, "haiku", "all_supported"), False)
    by_event = g64._ht_ratio(units, lambda u: g64._indicator(u, "haiku", "all_supported"), True)
    assert by_pattern is not None and by_pattern["estimate"] == pytest.approx(0.5)
    assert by_event is not None and by_event["estimate"] == pytest.approx(0.25)
    assert g64._ht_ratio([_unit("3", None, "SUPPORTED", "SUPPORTED")], lambda u: 1.0, False) is None


def test_other_unsupported_sensitivity_indicator() -> None:
    unit = _unit("1", 1.0, "OTHER_UNSUPPORTED", "SUPPORTED")
    assert g64._indicator(unit, "haiku", "all_supported") == 0
    assert g64._indicator(unit, "haiku", "all_supported_other_as_supported") == 1
    assert g64._indicator(unit, "haiku", "any_other_unsupported") == 1


def test_paired_counts_discordant_patterns_per_adjudicator() -> None:
    units = [
        _unit("1", 1.0, "SUPPORTED", "UNSUPPORTED_ATTRIBUTION"),
        _unit("2", 1.0, "SUPPORTED", "SUPPORTED", adjudicator="gpt"),
        _unit("3", 1.0, "OTHER_UNSUPPORTED", "SUPPORTED", adjudicator="gpt"),
    ]
    result = g64.paired(units)["all_supported"]
    assert (result["opus"]["haiku_only"], result["opus"]["jev_only"]) == (1, 0)
    assert (result["gpt"]["haiku_only"], result["gpt"]["jev_only"]) == (0, 1)
    combined = result["combined_with_provenance"]
    assert combined["patterns"] == 3 and combined["both"] == 1


def test_disagree_compares_state_and_assessability() -> None:
    outputs = {
        "haiku": {"fp": {"subjects": [_subject("a", "AMBIGUOUS", "PARTIAL")]}},
        "jev": {"fp": {"subjects": [_subject("a", "AMBIGUOUS", "ASSESSABLE")]}},
    }
    assert g64._disagree(outputs, "fp") == 1.0
    outputs["jev"]["fp"]["subjects"][0]["assessability"] = "PARTIAL"
    assert g64._disagree(outputs, "fp") == 0.0


def test_s0_flags_contradiction_against_adjudicator_rating() -> None:
    unit = _unit("1", 1.0, "UNSUPPORTED_ATTRIBUTION", "SUPPORTED")
    outputs = {
        arm: {unit.payload_fp: {"subjects": [_subject("a.b", "ERROR_SUPPORTED")]}}
        for arm in g64.ARMS
    }
    snapshots = {
        "patterns": {
            unit.pattern_id: [
                {"event_has_errors": True, "support": [[9, 0]]},  # historically easy token
                {"event_has_errors": True, "support": [[0, 0]]},  # cold start
            ]
        }
    }
    result = g64.s0([unit], outputs, snapshots)["S-AUD-P"]
    assert result["haiku"]["events"] == 2
    assert result["haiku"]["contradiction_rows_by_adjudicator_rating"] == {
        "combined:not_supported": 1,
        "opus:not_supported": 1,
    }
    assert result["jev"]["contradiction_rows_by_adjudicator_rating"] == {
        "combined:supported": 1,
        "opus:supported": 1,
    }
    assert result["haiku"]["overall"]["cold_start_rows"] == 1


def test_policies_compare_classifier_with_reference_projection() -> None:
    unit = _unit("1", 1.0, "SUPPORTED", "SUPPORTED", state="AMBIGUOUS")
    outputs = {
        "haiku": {unit.payload_fp: {"subjects": [_subject("a.b", "ERROR_SUPPORTED")]}},
        "jev": {unit.payload_fp: {"subjects": [_subject("a.b", "AMBIGUOUS")]}},
    }
    result = g64.policies([unit], outputs)["S-AUD-P"]
    abstain_haiku = result["haiku"]["ABSTAIN"]["opus"]
    assert abstain_haiku["classifier_only"] == 1 and abstain_haiku["agreement_when_both"] is None
    pessimistic_jev = result["jev"]["PESSIMISTIC"]["combined"]
    assert pessimistic_jev["both"] == 1 and pessimistic_jev["agreement_when_both"] == 1.0
