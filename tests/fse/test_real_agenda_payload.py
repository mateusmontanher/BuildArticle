"""Regression: real bank co-tags survive serialization without expanding prediction targets."""

import json

from buildarticle.fse import agenda, calendars
from buildarticle.fse.adapters.payload import build_payload, decode_events
from buildarticle.fse.adapters.requests import build_jev_request, fse_jev_route
from buildarticle.fse.context.measure import LessonRecord, Outcome, build_snapshot
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary


def test_real_agenda_tags_round_trip() -> None:
    bank = agenda.load_bank_and_check_hash()
    subjects = bank.eligible_subjects()
    draws = agenda.build_agenda(1, bank=bank).lessons[:5]
    days = calendars.irregular_elapsed_days(1)
    lessons = []
    for k, draw in enumerate(draws, start=1):
        outcomes = tuple(
            Outcome(
                target_subject=target,
                y=i % 2,
                duration_s=20.0,
                secondary_tags=tuple(t for t in tags if t != target),
            )
            for i, ((target, _), tags) in enumerate(zip(draw.draws, draw.draw_tags, strict=True))
        )
        lessons.append(LessonRecord(lesson_index=k, elapsed_day=days[k - 1], outcomes=outcomes))
    snap = build_snapshot(
        lessons, prediction_elapsed_day=days[5], prediction_lesson_index=6, subject_ids=subjects
    )
    payload = build_payload(snap)
    assert payload.doc["secondary_tag_codes"]
    decoded = decode_events(payload.doc)
    assert [set(e.secondary_subjects) | {e.target_subject} for e in decoded] == [
        set(e.all_tags) for e in snap.events
    ]
    request = build_jev_request(fse_jev_route(), payload, dict(subject_glossary(subjects)))
    assert len(json.loads(request.body)["questions"]) == len(subjects) == 21
