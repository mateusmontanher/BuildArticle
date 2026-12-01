"""T2.3: irregular calendar with pauses on the elapsed-day clock.

Checks: no exposure on a pause day; timestamps follow elapsed days; usage gaps are elapsed-day
differences; target gaps follow calendar_v2 semantics (computed here independently from the
observed outcomes); a non-assessable outcome does not reset the target gap; sealing rejects a
manifest with a missing or an extra outcome.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, pretty_json, read_json_object
from buildarticle.fse.engine.seal import build_seal_document, load_records, verify_trajectory
from buildarticle.fse.engine.transport import MockRenderer
from tests.fse.test_t2_support import (
    fixture_agenda,
    frozen_profiles,
    irregular_days,
    make_bank,
    make_engine,
)

N_LESSONS = 14


class OverridingRenderer:
    """MockRenderer with explicit response overrides keyed by (lesson index, position)."""

    def __init__(self, inner: MockRenderer, overrides: dict[tuple[int, int], str]) -> None:
        self._inner = inner
        self._overrides = overrides

    def render(self, request: Any) -> str:
        document = json.loads(self._inner.render(request))
        for row in document["responses"]:
            key = (int(request["lesson_index"]), int(row["position"]))
            if key in self._overrides:
                row["response_text"] = self._overrides[key]
        return fse.canonical_json(document)


def _run(tmp_path: Path, overrides: dict[tuple[int, int], str] | None = None) -> Any:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = irregular_days(N_LESSONS)
    agenda = fixture_agenda(bank, N_LESSONS)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=days,
        agenda=agenda,
        calendar="irregular",
        bank_dir=tmp_path / "bank",
    )
    inner = MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id)
    transport = OverridingRenderer(inner, overrides or {})
    step = engine.advance(transport)
    assert step.status == "SEALED"
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    return days, spec, layout, load_records(layout)


def _expected_target_gaps(days: list[int], records: list[dict[str, Any]]) -> None:
    """calendar_v2 semantics, computed independently: last ASSESSABLE outcome before the lesson."""
    last_assessed: dict[str, int] = {}
    previous_day: int | None = None
    for k, record in enumerate(records, start=1):
        day = days[k - 1]
        expected_usage = None if previous_day is None else day - previous_day
        assert record["usage_gap"] == expected_usage
        for exposure in record["exposures"]:
            subject = exposure["subject_id"]
            expected = day - last_assessed[subject] if subject in last_assessed else None
            assert exposure["target_gap"] == expected, f"target gap at lesson {k}"
        for exposure in record["exposures"]:
            if exposure["observed_y"] is not None:
                last_assessed[exposure["subject_id"]] = day
        previous_day = day


def test_pause_days_have_no_events_and_timestamps_follow_elapsed_days(tmp_path: Path) -> None:
    days, _spec, _layout, records = _run(tmp_path)
    pauses = set(range(1, days[-1] + 1)) - set(days)
    assert pauses, "the fixture calendar must contain pause days"
    event_days = {e["elapsed_day"] for record in records for e in record["exposures"]}
    assert event_days == set(days)
    assert event_days.isdisjoint(pauses)
    for k, record in enumerate(records, start=1):
        day = days[k - 1]
        assert record["elapsed_day"] == day
        assert record["lesson_timestamp_s"] == fse.timestamp_s(day)
        for exposure in record["exposures"]:
            assert exposure["timestamp_s"] // fse.DAY_S + 1 == day
            assert exposure["timestamp_s"] >= fse.timestamp_s(day)


def test_usage_and_target_gaps_follow_elapsed_days_and_calendar_v2(tmp_path: Path) -> None:
    days, _spec, _layout, records = _run(tmp_path)
    _expected_target_gaps(days, records)
    assert any(
        record["usage_gap"] is not None and record["usage_gap"] >= 2 for record in records
    ), "a pause must appear in the usage gaps"


def test_non_assessable_outcome_does_not_reset_the_target_gap(tmp_path: Path) -> None:
    # Lesson 3, position 0: an empty-content answer is NOT_ASSESSABLE (correction rule EMPTY-like).
    days, _spec, _layout, records = _run(tmp_path, overrides={(3, 0): "?"})
    exposure = records[2]["exposures"][0]
    assert exposure["observed_status"] == "NOT_ASSESSABLE"
    assert exposure["observed_y"] is None
    assert exposure["divergence"] is True
    _expected_target_gaps(days, records)


def test_sealing_rejects_a_manifest_with_a_missing_or_extra_outcome(tmp_path: Path) -> None:
    _days, spec, layout, records = _run(tmp_path)
    assert build_seal_document(spec, records)["outcomes_total"] == 8 * N_LESSONS

    missing = copy.deepcopy(records)
    del missing[4]["exposures"][3]
    with pytest.raises(FseIntegrityError, match="outcomes"):
        build_seal_document(spec, missing)

    extra = copy.deepcopy(records)
    extra[4]["exposures"].append(copy.deepcopy(extra[4]["exposures"][0]))
    with pytest.raises(FseIntegrityError, match="outcomes"):
        build_seal_document(spec, extra)

    # On disk: a lesson record with one outcome removed and its hash recomputed by the tamperer.
    path = layout.lesson_path(5)
    tampered = read_json_object(path)
    del tampered["exposures"][7]
    body = {key: value for key, value in tampered.items() if key != "record_sha256"}
    tampered["record_sha256"] = fse.sha256_of_json(body)
    path.write_bytes(pretty_json(tampered).encode("utf-8"))  # the tamperer bypasses the guard
    with pytest.raises(FseIntegrityError):
        verify_trajectory(layout, spec)


def test_an_incomplete_trajectory_cannot_be_sealed(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = irregular_days(N_LESSONS)
    agenda = fixture_agenda(bank, N_LESSONS)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=days,
        agenda=agenda,
        calendar="irregular",
        bank_dir=tmp_path / "bank",
    )
    step = engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        stop_after=6,
    )
    assert step.status == "STOPPED"
    assert engine.committed_lessons == 6
    with pytest.raises(FseIntegrityError):
        engine.seal()
    assert not TrajectoryLayout(tmp_path / "run", spec.trajectory_id).seal_path.exists()
