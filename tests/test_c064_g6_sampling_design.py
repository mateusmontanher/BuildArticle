"""G6 Phase II sampling-design proposal: synthetic aggregate sizes only."""

import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from buildarticle.data.c064.g6 import sampling_design as sd

ROOT = Path(__file__).resolve().parents[1]
S = sd.StratumSize

ERRORS = {
    "a|labels=0|errors=1": S(77, 1000),
    "a|labels=0|errors=3+": S(2, 7),
    "a|labels=1|errors=1": S(410, 5894),
    "a|labels=2+|errors=1": S(2609, 16423),
    "b|labels=1|errors=2": S(256, 1859),
    "b|labels=2+|errors=1": S(7464, 64607),
    "b|labels=2+|errors=2": S(5666, 19194),
    "b|labels=2+|errors=3+": S(3537, 7153),
}
CORRECT = {
    "a|labels=0": S(40, 900),
    "a|labels=1": S(300, 9000),
    "a|labels=2+": S(1500, 60000),
    "b|labels=0": S(3, 10),
    "b|labels=1": S(500, 20000),
    "b|labels=2+": S(3000, 150000),
}
DIRECTED = {"multilabel": 20362, "no_labels": 331, "only_non_candidates": 4, "singleton": 11222}


def test_allocation_sums_minimums_and_caps() -> None:
    for total, minimum in ((180, 4), (60, 2)):
        alloc = sd.allocate(ERRORS, total, minimum)
        assert sum(alloc.values()) == total
        for h, n in alloc.items():
            assert min(minimum, ERRORS[h].patterns) <= n <= ERRORS[h].patterns
    assert sd.allocate(ERRORS, 180, 4)["a|labels=0|errors=3+"] == 2


def test_allocation_is_proportional_to_sqrt_events_when_unconstrained() -> None:
    sizes = {"x": S(100, 100), "y": S(100, 400), "z": S(100, 900)}
    assert sd.allocate(sizes, 60, 0) == {"x": 10, "y": 20, "z": 30}


def test_allocation_caps_redistribute_and_capacity_bounds_total() -> None:
    sizes = {"small": S(3, 10_000), "big": S(1000, 1000)}
    assert sd.allocate(sizes, 20, 0) == {"big": 17, "small": 3}
    assert sd.allocate({"x": S(5, 5), "y": S(2, 2)}, 50, 4) == {"x": 5, "y": 2}
    assert sd.allocate({"x": S(0, 0), "y": S(9, 9)}, 3, 2) == {"x": 0, "y": 3}


def test_allocation_rejects_infeasible_minimums_and_bad_sizes() -> None:
    with pytest.raises(ValueError):
        sd.allocate({"x": S(10, 10), "y": S(10, 10)}, 5, 4)
    with pytest.raises(ValueError):
        S(3, 2)
    with pytest.raises(ValueError):
        sd.DesignParameters(audit_fraction=Fraction(1))


def test_allocation_is_deterministic_and_order_independent() -> None:
    reversed_sizes = dict(reversed(list(ERRORS.items())))
    assert sd.allocate(ERRORS, 180, 4) == sd.allocate(reversed_sizes, 180, 4)
    first = sd.proposal(ERRORS, CORRECT, DIRECTED)
    second = sd.proposal(dict(reversed(list(ERRORS.items()))), CORRECT, DIRECTED)
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_proposal_totals_and_family_targets() -> None:
    p = sd.proposal(ERRORS, CORRECT, DIRECTED)
    assert p["status"] == sd.STATUS
    assert p["totals"] == {
        "error_audit": 180, "error_development": 60, "correct_audit": 60,
        "correct_development": 20, "directed_audit": 5 + 5 + 4 + 5,
        "directed_development": 3 + 3 + 3 + 3,
    }
    sizes = p["probability_sizes"]
    assert sum(v for k, v in sizes.items() if k.startswith("audit|error|")) == 180
    assert sum(v for k, v in sizes.items() if k.startswith("development|correct|")) == 20
    for h, row in p["correct"]["strata"].items():
        assert row["audit"]["n"] >= min(4, CORRECT[h].patterns)
        assert row["development"]["n"] >= min(2, CORRECT[h].patterns)


def test_expected_weights_and_flags() -> None:
    params = sd.DesignParameters(audit_fraction=Fraction(1, 2))
    row = sd._split_row(10, 100, params.share("audit"))
    assert row["expected_split_population"] == 50.0
    assert row["expected_inclusion_probability"] == 0.2
    assert row["expected_design_weight_within_split"] == 5.0
    assert row["population_expansion_weight"] == 10.0
    assert row["exceeds_expected_split_population"] is False
    assert sd._split_row(2, 2, Fraction(1, 2))["exceeds_expected_split_population"] is True
    p = sd.proposal(ERRORS, CORRECT, DIRECTED, params)
    assert "audit:a|labels=0|errors=3+" in p["error"]["flags_exceeds_expected_split_population"]
    assert p["error"]["flags_audit_plus_development_exceeds_population"] == ["a|labels=0|errors=3+"]
    assert p["directed"]["tags"]["only_non_candidates"]["audit"]["limit"] == 4
    assert "audit:only_non_candidates" in p["directed"]["flags_exceeds_expected_split_population"]
    assert p["directed"]["tags"]["singleton"]["audit"]["inclusion_probability"] == (
        "NOT_ASSERTED_DIRECTED"
    )


def test_confidence_interval_formula_matches_hand_values() -> None:
    hand = 1.96 * math.sqrt((90 / 99) * 0.25 / 10)
    assert sd.proportion_half_width(10, 100, 0.5) == pytest.approx(hand, rel=1e-12)
    assert sd.proportion_half_width(5, 5, 0.5) == 0.0
    stratified_hand = 1.96 * math.sqrt(2 * 0.5**2 * (90 / 99) * 0.25 / 10)
    cells = {"x": (100, 10), "y": (100, 10)}
    assert sd.stratified_half_width(cells, 0.5) == pytest.approx(stratified_hand, rel=1e-12)
    hand_01 = 1.96 * math.sqrt((90 / 99) * 0.09 / 10)
    assert sd.proportion_half_width(10, 100, 0.1) == pytest.approx(hand_01, rel=1e-12)


def test_precision_block_reports_overall_and_worst_stratum() -> None:
    p = sd.proposal(ERRORS, CORRECT, DIRECTED)
    block = p["error"]["audit_precision"]
    for key in ("p_0.5", "p_0.1"):
        assert 0 < block[key]["overall_stratified_half_width"] < block[key]["worst_stratum_half_width"]
    assert block["p_0.1"]["overall_stratified_half_width"] < block["p_0.5"]["overall_stratified_half_width"]


def test_expected_inference_volume() -> None:
    params = sd.DesignParameters()
    v = sd.expected_inference_volume(sd.proposal(ERRORS, CORRECT, DIRECTED, params), params)
    assert v["unique_probability_patterns"] == 320
    assert v["directed_patterns_upper_bound"] == 19 + 12
    assert v["unique_patterns_upper_bound"] == 351
    assert v["inferences_per_model"] == 351 + 40
    assert v["model_inferences_total"] == 2 * 391
    assert v["retry_allowance"] == math.ceil(782 / 10)
    assert v["independent_adjudication_planned"] == 60
    assert v["independent_adjudication_upper_bound"] == 240 + 19
    too_many = sd.DesignParameters(repeat_correct_patterns=61)
    with pytest.raises(ValueError):
        sd.expected_inference_volume(sd.proposal(ERRORS, CORRECT, DIRECTED, too_many), too_many)


def test_script_reports_missing_correct_strata_file(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "g6_phase2_design_proposal.py"),
         str(tmp_path / "absent.json"), "--output", str(tmp_path / "out.json")],
        capture_output=True, text=True, cwd=ROOT, check=False,
    )
    assert result.returncode == 2
    assert "fully-correct strata file not found" in result.stderr
    assert not (tmp_path / "out.json").exists()


def test_script_writes_proposal_from_reconciled_synthetic_sizes(tmp_path: Path) -> None:
    aggregate = {
        "population_fingerprint": "f" * 64,
        "probability_strata": {k: {"patterns": v.patterns, "events": v.events}
                               for k, v in ERRORS.items()},
        "directed_strata": {k: {"patterns": v, "events": v} for k, v in DIRECTED.items()},
        "routing_scenarios": {
            "R1_exact_pattern_cache": {"calls": 100, "events_covered": 500},
            "R2_exact_cache_labelled_patterns_only": {"calls": 90, "events_covered": 450},
            "R3_exact_cache_preliminary_candidates_only": {"calls": 80, "events_covered": 400},
            "correct_events_assessability": {
                "exact_correct_patterns": sum(s.patterns for s in CORRECT.values()),
                "usable_correct_events": sum(s.events for s in CORRECT.values()),
            },
        },
    }
    agg_path, correct_path, out = tmp_path / "agg.json", tmp_path / "c.json", tmp_path / "o.json"
    agg_path.write_text(json.dumps(aggregate), encoding="utf-8")
    correct_path.write_text(json.dumps({"strata": {k: {"patterns": v.patterns, "events": v.events}
                                                   for k, v in CORRECT.items()}}), encoding="utf-8")
    command = [sys.executable, str(ROOT / "scripts" / "g6_phase2_design_proposal.py"),
               str(correct_path), "--aggregate", str(agg_path), "--output", str(out)]
    assert subprocess.run(command, cwd=ROOT, check=False, capture_output=True).returncode == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["assumed_inputs"]["label"] == "ASSUMED_PRE_PILOT"
    assert report["design"]["totals"]["error_audit"] == 180
    jev = report["pilot_cost"]["jev"]
    assert jev["worst_case"]["nano_usd"] >= jev["expected"]["nano_usd"] > 0
    assert report["pilot_cost"]["haiku"]["expected"]["nano_usd"] == 0
    first = out.read_bytes()
    subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
    assert out.read_bytes() == first
    bad = {"strata": {"a|labels=0": {"patterns": 1, "events": 1}}}
    correct_path.write_text(json.dumps(bad), encoding="utf-8")
    result = subprocess.run(command, cwd=ROOT, check=False, capture_output=True, text=True)
    assert result.returncode == 2 and "do not reconcile" in result.stderr
