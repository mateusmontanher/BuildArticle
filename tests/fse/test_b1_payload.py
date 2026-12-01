"""B1.1: FSE payload ``fse-history-calendar-v1-legend`` with an explicit outcome legend."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from typing import Any

import pytest

from buildarticle.fse.adapters import payload as pl
from buildarticle.fse.contracts import canonical_json
from buildarticle.longitudinal.contracts import HistorySnapshot

from .test_b1_fixtures import POOL_21, build_snapshot, flip_outcome, rebuild


def _sha_of(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def test_explicit_window_accepts_only_a_contiguous_suffix() -> None:
    snap = build_snapshot(POOL_21, 6)
    suffix = rebuild(snap, events=tuple(e for e in snap.events if e.day >= 4))
    with pytest.raises(pl.PayloadError):
        pl.build_payload(suffix)
    result = pl.build_payload(suffix, windowed=True)
    pl.verify_payload_text(result.text, suffix, windowed=True)
    assert [lesson["lesson_index"] for lesson in result.doc["lessons"]] == [4, 5, 6]
    assert "earlier lessons may be omitted" in result.doc["legend"]["format_note"]
    gap = rebuild(snap, events=tuple(e for e in snap.events if e.day in (4, 6)))
    with pytest.raises(pl.PayloadError):
        pl.build_payload(gap, windowed=True)
    assert pl.build_payload(rebuild(snap, events=()), windowed=True).doc["lessons"] == []


def test_noneligible_cotag_is_preserved_without_adding_prediction_subject() -> None:
    snap = build_snapshot(POOL_21, 1)
    event = dataclasses.replace(
        snap.events[0], all_tags=(*snap.events[0].all_tags, "outside.cotag")
    )
    snap = rebuild(snap, events=(event, *snap.events[1:]))
    doc = pl.build_payload(snap).doc
    assert set(doc["subject_codes"].values()) == set(POOL_21)
    assert set(doc["secondary_tag_codes"].values()) == {"outside.cotag"}
    assert "outside.cotag" in pl.decode_events(doc)[0].secondary_subjects


def test_legend_block_is_present_and_pinned() -> None:
    snap = build_snapshot(POOL_21, 12)
    doc = pl.build_payload(snap).doc
    assert doc["legend"] == json.loads(canonical_json(pl.LEGEND))
    assert _sha_of(doc["legend"]) == pl.LEGEND_SHA256
    assert doc["legend"]["outcome_encoding"] == {
        "0": "CORRECT",
        "1": "INCORRECT",
        "null": "NOT_ASSESSABLE",
    }
    assert dict(pl.OUTCOME_ENCODING) == doc["legend"]["outcome_encoding"]
    assert doc["format"] == "fse-history-calendar-v2-legend"
    assert "Target-only" in doc["legend"]["outcome_scope"]
    assert "elapsed_day" in doc["legend"] and "timestamp_seconds" in doc["legend"]


def test_outcome_values_equal_the_source_events() -> None:
    snap = build_snapshot(POOL_21, 12)
    assert {e.outcome_status for e in snap.events} == {"CORRECT", "INCORRECT", "NOT_ASSESSABLE"}
    decoded = pl.decode_events(pl.build_payload(snap).doc)
    assert len(decoded) == len(snap.events) == 96
    for got, src in zip(decoded, snap.events, strict=True):
        assert got.outcome == src.y
        assert got.target_subject == src.target_subject
        assert got.lesson_index == src.day
        assert got.timestamp_seconds == src.t_seconds
        assert got.duration_seconds == src.duration_s
        assert set(got.secondary_subjects) == set(src.all_tags) - {src.target_subject}
        key = "null" if got.outcome is None else str(got.outcome)
        assert pl.OUTCOME_ENCODING[key] == src.outcome_status


def test_elapsed_day_and_prediction_fields_are_consistent() -> None:
    snap = build_snapshot(POOL_21, 12)
    doc = pl.build_payload(snap).doc
    for lesson in doc["lessons"]:
        for event in lesson["events"]:
            assert lesson["elapsed_day"] == event["timestamp_seconds"] // 86_400 + 1
    assert doc["prediction_lesson_index"] == snap.as_of_day == 13
    assert doc["prediction_timestamp_seconds"] == snap.prediction_t_seconds
    assert doc["prediction_elapsed_day"] == snap.prediction_t_seconds // 86_400 + 1
    days = [lesson["elapsed_day"] for lesson in doc["lessons"]]
    assert max(b - a for a, b in zip(days, days[1:], strict=False)) > 1  # pauses are present


def test_legend_to_value_check_accepts_the_real_payload() -> None:
    snap = build_snapshot(POOL_21, 12)
    built = pl.build_payload(snap)
    pl.check_legend_values(built.doc, snap.events)
    pl.verify_payload_text(built.text, snap)


def test_inversion_control_flipped_outcome_in_a_copy_fails() -> None:
    snap = build_snapshot(POOL_21, 6)
    doc = json.loads(pl.build_payload(snap).text)
    event = next(e for e in doc["lessons"][0]["events"] if e["outcome"] is not None)
    event["outcome"] = 1 - event["outcome"]
    with pytest.raises(pl.PayloadMismatch, match="LEGEND_VALUE_MISMATCH"):
        pl.check_legend_values(doc, snap.events)
    with pytest.raises(pl.PayloadMismatch):
        pl.verify_payload_text(canonical_json(doc), snap)


def test_inversion_control_flipped_source_event_fails_against_the_original() -> None:
    snap = build_snapshot(POOL_21, 6)
    index = next(i for i, e in enumerate(snap.events) if e.outcome_status == "CORRECT")
    flipped_events = list(snap.events)
    flipped_events[index] = flip_outcome(snap.events[index])
    flipped_snap = rebuild(snap, events=tuple(flipped_events))
    flipped_doc = pl.build_payload(flipped_snap).doc
    # The copy is self-consistent; only the comparison with the original input can catch it.
    with pytest.raises(pl.PayloadMismatch):
        pl.check_legend_values(flipped_doc, snap.events)


def test_inversion_control_swapped_legend_fails() -> None:
    snap = build_snapshot(POOL_21, 6)
    doc = json.loads(pl.build_payload(snap).text)
    doc["legend"]["outcome_encoding"] = {"0": "INCORRECT", "1": "CORRECT", "null": "NOT_ASSESSABLE"}
    with pytest.raises(pl.PayloadMismatch, match="LEGEND_CHANGED"):
        pl.check_legend_values(doc, snap.events)


def test_permutation_of_subject_labels_keeps_the_code_mapping() -> None:
    base = build_snapshot(POOL_21, 10)
    ordered = sorted(POOL_21)
    # A bijection that changes the alphabetical order of the subjects (5 is coprime with 21).
    mapping = {sid: f"perm-{(j * 5) % 21:02d}" for j, sid in enumerate(ordered)}
    assert len(set(mapping.values())) == 21
    relabelled = rebuild(
        base,
        eligible_subject_ids=tuple(sorted(mapping.values())),
        events=tuple(
            dataclasses.replace(
                e,
                target_subject=mapping[e.target_subject],
                all_tags=tuple(sorted(mapping[t] for t in e.all_tags)),
            )
            for e in base.events
        ),
    )
    base_decoded = pl.decode_events(pl.build_payload(base).doc)
    relabelled_doc = pl.build_payload(relabelled).doc
    relabelled_decoded = pl.decode_events(relabelled_doc)
    assert len(base_decoded) == len(relabelled_decoded)
    for before, after in zip(base_decoded, relabelled_decoded, strict=True):
        assert after.target_subject == mapping[before.target_subject]
        assert set(after.secondary_subjects) == {mapping[s] for s in before.secondary_subjects}
    codes = relabelled_doc["subject_codes"]
    assert sorted(codes.values()) == sorted(mapping.values())
    assert set(codes) == {f"S{i:02d}" for i in range(1, 22)}
    assert codes == {c: s for s, c in pl.subject_codes_for(relabelled.eligible_subject_ids).items()}


def test_leak_control_key_allow_list() -> None:
    doc = pl.build_payload(build_snapshot(POOL_21, 8)).doc
    assert set(doc) == {
        "format",
        "prediction_lesson_index",
        "prediction_elapsed_day",
        "prediction_timestamp_seconds",
        "subject_codes",
        "secondary_tag_codes",
        "lessons",
        "legend",
    }
    for lesson in doc["lessons"]:
        assert set(lesson) == {"lesson_index", "elapsed_day", "events"}
        for event in lesson["events"]:
            assert set(event) == {
                "timestamp_seconds",
                "target",
                "outcome",
                "duration_seconds",
                "secondary_tags",
            }
    assert pl.find_forbidden_keys(doc) == []


def test_leak_control_text_has_no_identifiers() -> None:
    snap = build_snapshot(POOL_21, 8)
    text = pl.build_payload(snap).text
    for event in snap.events:
        assert event.exercise_id not in text
        assert event.event_id not in text
        assert event.lesson_id not in text
    assert snap.trajectory_id not in text
    assert "student-" not in text


@pytest.mark.parametrize(
    "planted",
    [
        {"exercise_text": "x"},
        {"p_feature": 0.2},
        {"latent_mastery": 0.3},
        {"state": {}},
        {"future_outcome": 1},
        {"profile_params": {}},
        {"competitor_output": []},
        {"lessons": [{"events": [{"seed": 1}]}]},
    ],
)
def test_forbidden_keys_are_detected_at_any_depth(planted: dict[str, Any]) -> None:
    assert pl.find_forbidden_keys(planted) != []


def test_determinism_same_input_same_bytes() -> None:
    first = pl.build_payload(build_snapshot(POOL_21, 9))
    second = pl.build_payload(build_snapshot(POOL_21, 9))
    assert first.text == second.text
    assert first.data == second.data
    assert first.sha256 == second.sha256
    assert canonical_json(json.loads(first.text)) == first.text
    assert canonical_json(first.doc) == first.text
    assert pl.build_payload(build_snapshot(POOL_21, 10)).sha256 != first.sha256


def test_subject_codes_follow_the_sorted_eligible_order() -> None:
    doc = pl.build_payload(build_snapshot(POOL_21, 4)).doc
    assert doc["subject_codes"]["S01"] == sorted(POOL_21)[0]
    assert doc["subject_codes"]["S21"] == sorted(POOL_21)[-1]


def test_fails_closed_on_a_gap_in_the_lessons() -> None:
    snap = build_snapshot(POOL_21, 5)
    without_lesson_2 = tuple(e for e in snap.events if e.day != 2)
    with pytest.raises(pl.PayloadError, match="every completed lesson"):
        pl.build_payload(rebuild(snap, events=without_lesson_2))


def test_fails_closed_on_an_event_at_or_after_the_prediction_instant() -> None:
    snap = build_snapshot(POOL_21, 5)
    late = snap.events[-1]
    moved = dataclasses.replace(late, t_seconds=snap.prediction_t_seconds + 1)
    with pytest.raises(pl.PayloadError):
        pl.build_payload(rebuild(snap, events=(*snap.events[:-1], moved)))


def test_fails_closed_on_non_chronological_events() -> None:
    snap = build_snapshot(POOL_21, 5)
    swapped = list(snap.events)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    with pytest.raises(pl.PayloadError, match="strictly chronological"):
        pl.build_payload(rebuild(snap, events=tuple(swapped)))


def test_fails_closed_when_a_lesson_spans_calendar_days() -> None:
    snap = build_snapshot(POOL_21, 5)
    first = snap.events[0]
    shifted = dataclasses.replace(first, t_seconds=first.t_seconds + 86_400)
    with pytest.raises(pl.PayloadError):
        pl.build_payload(rebuild(snap, events=(shifted, *snap.events[1:])))


def test_fails_closed_when_a_target_is_outside_the_eligible_subjects() -> None:
    snap = build_snapshot(POOL_21, 4)
    reduced = tuple(s for s in POOL_21 if s != snap.events[0].target_subject)
    with pytest.raises(pl.PayloadError, match="eligible"):
        pl.build_payload(rebuild(snap, eligible_subject_ids=reduced))


def test_fails_closed_on_more_subjects_than_two_digit_codes() -> None:
    many = tuple(f"subj-{i:03d}" for i in range(100))
    with pytest.raises(pl.PayloadError, match="two-digit"):
        pl.subject_codes_for(many)


def test_the_snapshot_identity_is_not_in_the_payload() -> None:
    snap: HistorySnapshot = build_snapshot(POOL_21, 3)
    assert snap.snapshot_id not in pl.build_payload(snap).text
