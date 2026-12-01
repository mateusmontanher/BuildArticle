"""Sealing and verification of an FSE trajectory (T2.1).

Sealing refuses any trajectory whose lesson records do not hold exactly 8 outcomes per lesson
(4 sampled subjects x 2 exercises, positions 0..7), whose elapsed days are not strictly increasing
or whose exposures fall outside their elapsed day. ``verify_trajectory`` recomputes every hash
(lesson records, private state chain, ledger chain, seal) from disk, so a removed or added outcome
is detected even when the record hash was recomputed by whoever tampered with it.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.constants import (
    ATTRIBUTION_VERSION,
    ENGINE_VERSION,
    LESSON_FORMAT,
    SEAL_FORMAT,
    STEERING_MODE,
)
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.ledger import AttemptLedger
from buildarticle.fse.engine.plan import agenda_to_document, exposure_id, lesson_id_for
from buildarticle.fse.engine.spec import TrajectorySpec


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_chain_sha256(lesson_index: int, state_sha256: str, previous: str | None) -> str:
    """Chain link over the private state: ``sha256({lesson_index, prev, state_sha256})``."""
    return fse.sha256_of_json(
        {"lesson_index": lesson_index, "prev": previous, "state_sha256": state_sha256}
    )


def verify_state_chain(
    layout: TrajectoryLayout, spec: TrajectorySpec, records: Sequence[Mapping[str, Any]]
) -> None:
    """Verify the pinned initial state and each committed private state before reuse."""
    initial = read_json_object(layout.state_path(0))
    if fse.sha256_of_json(initial) != spec.initial_state_sha256:
        raise FseIntegrityError("initial private state differs from the trajectory spec")
    previous = state_chain_sha256(
        0, text_sha256(layout.state_path(0).read_bytes().decode("utf-8")), None
    )
    for index, record in enumerate(records, start=1):
        state_sha = text_sha256(layout.state_path(index).read_bytes().decode("utf-8"))
        if state_sha != record["state_sha256"] or record["prev_state_chain_sha256"] != previous:
            raise FseIntegrityError(f"lesson {index}: private state or chain differs")
        previous = state_chain_sha256(index, state_sha, previous)
        if previous != record["state_chain_sha256"]:
            raise FseIntegrityError(f"lesson {index}: state chain value differs")


def load_records(layout: TrajectoryLayout) -> list[dict[str, Any]]:
    """Committed lesson records 1..K (consecutive), each with its record hash verified."""
    records: list[dict[str, Any]] = []
    index = 1
    while layout.lesson_path(index).exists():
        record = read_json_object(layout.lesson_path(index))
        body = {key: value for key, value in record.items() if key != "record_sha256"}
        if record.get("format") != LESSON_FORMAT or record.get("lesson_index") != index:
            raise FseIntegrityError(f"lesson file {index} has the wrong identity")
        if fse.sha256_of_json(body) != record.get("record_sha256"):
            raise FseIntegrityError(f"lesson {index} record does not match its hash")
        records.append(record)
        index += 1
    lessons_dir = layout.lesson_path(1).parent
    if lessons_dir.exists():
        for stray in lessons_dir.glob("d*.json"):
            if int(stray.stem[1:]) > index:
                raise FseIntegrityError("lesson records are not consecutive")
    return records


def verify_lesson_records(
    records: Sequence[Mapping[str, Any]], spec: TrajectorySpec, *, require_complete: bool
) -> None:
    """Exact outcome counts, lesson identities, elapsed-day and timestamp monotonicity."""
    if len(records) > spec.n_lessons or (require_complete and len(records) != spec.n_lessons):
        raise FseIntegrityError(
            f"{len(records)} lesson records for {spec.n_lessons} lessons (complete required)"
        )
    previous_day = 0
    previous_ts = -1
    seen: set[str] = set()
    for index, record in enumerate(records, start=1):
        where = f"lesson {index}"
        if record.get("lesson_index") != index or record.get("format") != LESSON_FORMAT:
            raise FseIntegrityError(f"{where}: wrong identity")
        if record.get("trajectory_id") != spec.trajectory_id or record.get("cell") != spec.cell:
            raise FseIntegrityError(f"{where}: trajectory or cell differs from the spec")
        day = spec.elapsed_days[index - 1]
        if record.get("elapsed_day") != day:
            raise FseIntegrityError(f"{where}: elapsed day differs from the calendar")
        lesson_ts = fse.timestamp_s(day)
        if record.get("lesson_timestamp_s") != lesson_ts:
            raise FseIntegrityError(f"{where}: lesson timestamp differs from the lesson clock")
        if day <= previous_day:
            raise FseIntegrityError("elapsed days must strictly increase across lessons")
        previous_day = day
        exposures = record.get("exposures")
        if not isinstance(exposures, list):
            raise FseIntegrityError(f"{where}: exposures missing")
        if len(exposures) != fse.OUTCOMES_PER_LESSON:
            raise FseIntegrityError(
                f"{where}: {len(exposures)} outcomes, expected {fse.OUTCOMES_PER_LESSON}"
            )
        slots = spec.agenda[index - 1].slots
        if [e.get("position") for e in exposures] != list(range(fse.OUTCOMES_PER_LESSON)):
            raise FseIntegrityError(f"{where}: positions are not exactly 0..7")
        if [e.get("exercise_id") for e in exposures] != [s.exercise_id for s in slots]:
            raise FseIntegrityError(f"{where}: exercises differ from the agenda")
        if [e.get("subject_id") for e in exposures] != [s.target_subject for s in slots]:
            raise FseIntegrityError(f"{where}: target subjects differ from the agenda slots")
        if [e.get("all_tags") for e in exposures] != [list(s.all_tags) for s in slots]:
            raise FseIntegrityError(f"{where}: exercise tags differ from the agenda slots")
        subjects = Counter(e.get("subject_id") for e in exposures)
        wanted = dict.fromkeys(spec.agenda[index - 1].sampled_subjects, fse.EXERCISES_PER_SUBJECT)
        if dict(subjects) != wanted:
            raise FseIntegrityError(f"{where}: subject counts differ from the agenda")
        if exposures[0].get("timestamp_s") != lesson_ts:
            raise FseIntegrityError(f"{where}: first exposure is not at the lesson start")
        for exposure in exposures:
            duration = exposure.get("duration_s")
            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration <= 0
            ):
                raise FseIntegrityError(f"{where}: invalid simulated duration")
            ts = exposure.get("timestamp_s")
            if not isinstance(ts, int) or ts // fse.DAY_S + 1 != day:
                raise FseIntegrityError(f"{where}: exposure outside its elapsed day")
            if ts <= previous_ts:
                raise FseIntegrityError("exposure timestamps must strictly increase")
            previous_ts = ts
            event_id = exposure.get("event_id")
            if not isinstance(event_id, str) or event_id in seen:
                raise FseIntegrityError(f"{where}: duplicate or missing event identifier")
            seen.add(event_id)
            expected_lesson = lesson_id_for(spec.trajectory_id, index)
            if (
                exposure.get("trajectory_id") != spec.trajectory_id
                or exposure.get("cell") != spec.cell
                or exposure.get("lesson_id") != expected_lesson
                or event_id != exposure_id(expected_lesson, exposure["position"])
            ):
                raise FseIntegrityError(f"{where}: exposure identity differs from the trajectory")
            intended = exposure.get("intended_y")
            observed = exposure.get("observed_y")
            if intended not in (0, 1) or observed not in (0, 1, None):
                raise FseIntegrityError(f"{where}: outcome outside the legend")
            if (
                exposure.get("observed_status")
                != {0: "CORRECT", 1: "INCORRECT", None: "NOT_ASSESSABLE"}[observed]
            ):
                raise FseIntegrityError(f"{where}: outcome status contradicts outcome value")
            if bool(exposure.get("divergence")) != (observed != intended):
                raise FseIntegrityError(f"{where}: divergence flag is inconsistent")
            if exposure.get("lesson_index") != index or exposure.get("elapsed_day") != day:
                raise FseIntegrityError(f"{where}: exposure coordinates differ from the lesson")


def build_seal_document(
    spec: TrajectorySpec, records: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Seal document of a complete trajectory (raises on any count or order defect)."""
    verify_lesson_records(records, spec, require_complete=True)
    exposures = [e for record in records for e in record["exposures"]]
    doc: dict[str, Any] = {
        "format": SEAL_FORMAT,
        "engine_version": ENGINE_VERSION,
        "trajectory_id": spec.trajectory_id,
        "cell": spec.cell,
        "profile_key": spec.profile_key,
        "calendar": spec.calendar,
        "replica": spec.replica,
        "n_lessons": spec.n_lessons,
        "outcomes_per_lesson": fse.OUTCOMES_PER_LESSON,
        "outcomes_total": len(exposures),
        "lesson_outcome_counts": [len(r["exposures"]) for r in records],
        "last_elapsed_day": spec.elapsed_days[-1],
        "elapsed_days_sha256": fse.sha256_of_json(list(spec.elapsed_days)),
        "agenda_sha256": fse.sha256_of_json(agenda_to_document(spec.agenda)),
        "exposures_sha256": fse.sha256_of_json(exposures),
        "lesson_records_sha256": fse.sha256_of_json([r["record_sha256"] for r in records]),
        "state_chain_head_sha256": records[-1]["state_chain_sha256"],
        "divergent_outcomes": sum(1 for e in exposures if e["divergence"]),
        "bank_fingerprint": spec.bank_fingerprint,
        "corrector_version": spec.corrector_version,
        "attribution_version": ATTRIBUTION_VERSION,
        "steering_mode": STEERING_MODE,
    }
    doc["seal_sha256"] = fse.sha256_of_json(doc)
    return doc


def verify_trajectory(layout: TrajectoryLayout, spec: TrajectorySpec) -> dict[str, Any]:
    """Recompute and check every hash of one trajectory from disk. Raises on any defect."""
    ledger = AttemptLedger(layout.ledger_path, spec.trajectory_id)
    ledger.rows()  # verifies the ledger chain
    records = load_records(layout)
    verify_lesson_records(records, spec, require_complete=False)
    verify_state_chain(layout, spec, records)
    state_text = layout.state_path(0).read_bytes().decode("utf-8")
    previous: str = state_chain_sha256(0, text_sha256(state_text), None)
    for index, record in enumerate(records, start=1):
        attempt = int(record["attempt_count"])
        accepted = ledger.find("response_accepted", index)
        response_hash = text_sha256(
            layout.response_path(index, attempt).read_bytes().decode("utf-8")
        )
        if (
            accepted is None
            or accepted["attempt"] != attempt
            or accepted["content_sha256"] != response_hash
            or record.get("accepted_response_sha256") != response_hash
        ):
            raise FseIntegrityError(
                f"lesson {index}: accepted response differs from its recorded hash"
            )
        state_text = layout.state_path(index).read_bytes().decode("utf-8")
        state_sha = text_sha256(state_text)
        if state_sha != record["state_sha256"]:
            raise FseIntegrityError(f"lesson {index}: private state does not match its hash")
        if record["prev_state_chain_sha256"] != previous:
            raise FseIntegrityError(f"lesson {index}: state chain link broken")
        previous = state_chain_sha256(index, state_sha, previous)
        if previous != record["state_chain_sha256"]:
            raise FseIntegrityError(f"lesson {index}: state chain value differs")
        committed = ledger.find("lesson_committed", index)
        if committed is None or committed["content_sha256"] != record["record_sha256"]:
            raise FseIntegrityError(f"lesson {index}: no matching commit row in the ledger")
    summary: dict[str, Any] = {
        "trajectory_id": spec.trajectory_id,
        "committed_lessons": len(records),
        "ledger_rows": len(ledger.rows()),
        "sealed": layout.seal_path.exists(),
    }
    if layout.seal_path.exists():
        seal = read_json_object(layout.seal_path)
        body = {key: value for key, value in seal.items() if key != "seal_sha256"}
        if fse.sha256_of_json(body) != seal.get("seal_sha256"):
            raise FseIntegrityError("seal document does not match its hash")
        if build_seal_document(spec, records) != seal:
            raise FseIntegrityError("seal does not match the recomputed trajectory")
        summary["outcomes_total"] = seal["outcomes_total"]
    return summary
