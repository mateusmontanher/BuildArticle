"""B2.4: calibration of billed prompt tokens against LP2 history bytes (read-only source)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.context.calibration import (
    DEFAULT_LP2_ROOT,
    CalibrationError,
    _balanced_object,
    calibrate_lp2,
    route_statistics,
    write_calibration,
)


def _pairs(slope: float, intercept: float, sizes: list[int]) -> list[dict[str, Any]]:
    return [
        {
            "history_bytes": size,
            "body_bytes": size + 500,
            "prompt_tokens": int(round(intercept + slope * size)),
            "cached_tokens": None,
        }
        for size in sizes
    ]


def test_balanced_object_respects_nested_braces_and_string_literals() -> None:
    text = 'prefix {"a": {"b": "}{"}, "c": [1, 2]} suffix {x}'
    start = text.index("{")
    assert _balanced_object(text, start) == '{"a": {"b": "}{"}, "c": [1, 2]}'


def test_balanced_object_refuses_unbalanced_text() -> None:
    with pytest.raises(CalibrationError, match="unbalanced"):
        _balanced_object('{"a": 1', 0)


def test_route_statistics_recovers_an_exact_affine_relation() -> None:
    sizes = [1_000 * k for k in range(1, 21)]
    pairs = _pairs(slope=0.5, intercept=100.0, sizes=sizes)
    stats = route_statistics(pairs, route="test")
    affine = stats["affine_for_projection"]
    assert affine["slope_tokens_per_byte"]["central"] == pytest.approx(0.5, abs=1e-6)
    assert affine["intercept_tokens"]["central"] == pytest.approx(100.0, abs=1e-6)
    assert stats["affine_fit"]["r_squared"] == pytest.approx(1.0, abs=1e-9)
    bounds = stats["bounds_for_projection"]
    assert bounds["low"] <= bounds["central"] <= bounds["high"]
    low, high = stats["pooled_ratio_bootstrap_95ci"]
    assert low <= stats["pooled_ratio_tokens_per_byte"] <= high
    assert stats["n_calls"] == 20


def test_route_statistics_needs_at_least_three_calls() -> None:
    with pytest.raises(CalibrationError, match="at least three"):
        route_statistics(_pairs(0.5, 10.0, [100, 200]), route="test")


def test_route_statistics_is_reproducible_with_the_frozen_seed() -> None:
    pairs = _pairs(slope=0.4, intercept=50.0, sizes=[500 + 37 * k for k in range(15)])
    first = route_statistics(pairs, route="test")
    second = route_statistics(pairs, route="test")
    assert first == second


@pytest.mark.skipif(not DEFAULT_LP2_ROOT.exists(), reason="LP2 raw records not present")
def test_calibration_on_the_frozen_lp2_records_has_the_expected_sample() -> None:
    document = calibrate_lp2(DEFAULT_LP2_ROOT)
    assert document["read_only"] is True
    assert document["counts"]["deepseek"]["attempts_read"] == 136
    assert document["counts"]["deepseek"]["not_ok_excluded"] == 0
    assert document["counts"]["jev"]["predictions_read"] == 100
    assert document["counts"]["jev"]["usage_mismatch"] == 0
    assert document["counts"]["jev"]["no_unique_request"] == 0
    assert document["routes"]["openrouter_deepseek"]["n_calls"] == 136
    assert document["routes"]["typesafe_jev"]["n_calls"] == 100
    cached = document["routes"]["openrouter_deepseek"]["cached_share_of_prompt_tokens"]
    assert 0.80 < cached < 0.90
    assert document["jev_questions_per_request"] == [21]
    assert len(document["subject_ids"]) == 21
    assert 0.0 < document["routes"]["typesafe_jev"]["pooled_ratio_tokens_per_byte"] < 2.0


def test_write_calibration_writes_only_to_the_given_path(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "calibration.json"
    document = {"artifact": "calibration_lp2", "value": 1}
    written = write_calibration(document, target)
    assert written == target
    assert json.loads(target.read_text(encoding="utf-8")) == document
