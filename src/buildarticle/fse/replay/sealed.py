"""Verified sealed-trajectory to public-prefix bridge for a future FSE freeze.

This module does not authorize experiment execution. Its small manifest schema is a proposed
integration contract, not evidence that an FSE freeze exists or is scientifically approved.
The caller must independently retain the prospective manifest digest before generation and the
sealed trajectory digest before replay. Hashes ensure integrity against those anchors; they do
not authenticate who approved them or establish when they were created.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.seal import build_seal_document, load_records, verify_trajectory
from buildarticle.fse.engine.spec import spec_from_document
from buildarticle.fse.replay.local import prepare_predictions
from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot

FREEZE_FORMAT = "fse-replay-freeze-anchor-v1"
_HEX = re.compile(r"[a-f0-9]{64}")


class ReplayAnchorError(ValueError):
    """A prospective or post-generation integrity anchor is missing or mismatched."""


@dataclass(frozen=True, slots=True)
class VerifiedPrefix:
    snapshot: HistorySnapshot
    freeze_sha256: str
    trajectory_seal_sha256: str
    trajectory_spec_sha256: str


def _require_digest(value: str | None, label: str) -> str:
    if not isinstance(value, str) or _HEX.fullmatch(value) is None:
        raise ReplayAnchorError(f"{label} needs an independently retained SHA-256")
    return value


def _verified_bytes(path: Path, expected: str, label: str) -> bytes:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReplayAnchorError(f"{label} is unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ReplayAnchorError(f"{label} does not match its independent hash")
    return raw


def sealed_public_prefix(
    layout: TrajectoryLayout,
    *,
    lesson_index: int,
    freeze_manifest: Path,
    freeze_sha256: str | None,
    trajectory_seal_sha256: str | None,
) -> VerifiedPrefix:
    """Verify independent anchors and full seal, returning ONLY events before the anchor lesson.

    Manifest contract: {format: FREEZE_FORMAT, status: FROZEN, trajectory_specs:
    {trajectory_id: canonical_spec_sha256}, ...}. The manifest digest must be independently
    retained before trajectory generation; the seal digest must be retained separately after
    sealing. This function cannot itself prove those temporal or human-authorization claims.
    """
    frozen = _require_digest(freeze_sha256, "freeze manifest")
    seal_digest = _require_digest(trajectory_seal_sha256, "trajectory seal")
    manifest_bytes = _verified_bytes(Path(freeze_manifest), frozen, "freeze manifest")
    try:
        manifest = json.loads(manifest_bytes)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReplayAnchorError("freeze manifest is not valid JSON") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != FREEZE_FORMAT
        or manifest.get("status") != "FROZEN"
    ):
        raise ReplayAnchorError("freeze manifest lacks the required replay anchor contract")
    bindings = manifest.get("trajectory_specs")
    if not isinstance(bindings, dict) or layout.trajectory_id not in bindings:
        raise ReplayAnchorError("freeze does not bind this trajectory specification")
    raw_seal = _verified_bytes(layout.seal_path, seal_digest, "trajectory seal")
    spec_doc = read_json_object(layout.spec_path)
    spec = spec_from_document(spec_doc)
    if spec.trajectory_id != layout.trajectory_id or bindings[layout.trajectory_id] != spec_doc.get(
        "spec_sha256"
    ):
        raise ReplayAnchorError("trajectory specification does not match its freeze binding")
    if type(lesson_index) is not int or not 1 <= lesson_index <= spec.n_lessons:
        raise ValueError("prediction lesson is outside the sealed trajectory")
    summary = verify_trajectory(layout, spec)
    if summary.get("sealed") is not True or summary.get("committed_lessons") != spec.n_lessons:
        raise ReplayAnchorError("trajectory is not completely sealed")
    records = load_records(layout)
    try:
        seal_doc = json.loads(raw_seal)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReplayAnchorError("trajectory seal is not valid JSON") from exc
    if build_seal_document(spec, records) != seal_doc:
        raise ReplayAnchorError("reloaded lesson records do not match the anchored seal")
    if layout.seal_path.read_bytes() != raw_seal or read_json_object(layout.spec_path) != spec_doc:
        raise ReplayAnchorError("trajectory anchors changed during verification")
    events = tuple(
        HistoricalEvent(
            event_id=e["event_id"],
            trajectory_id=spec.trajectory_id,
            lesson_id=e["lesson_id"],
            day=e["lesson_index"],
            position=e["position"],
            t_seconds=e["timestamp_s"],
            target_subject=e["subject_id"],
            all_tags=tuple(e["all_tags"]),
            exercise_id=e["exercise_id"],
            y=e["observed_y"],
            outcome_status=e["observed_status"],
            duration_s=e["duration_s"],
        )
        for record in records[: lesson_index - 1]
        for e in record["exposures"]
    )
    snapshot = HistorySnapshot(
        trajectory_id=spec.trajectory_id,
        as_of_day=lesson_index,
        prediction_t_seconds=fse.timestamp_s(spec.elapsed_days[lesson_index - 1]),
        eligible_subject_ids=spec.eligible_subjects,
        events=events,
    )
    return VerifiedPrefix(snapshot, frozen, seal_digest, str(spec_doc["spec_sha256"]))


def prepare_anchored_predictions(prefix: VerifiedPrefix, policy: object) -> dict[str, Any]:
    """Attach verified provenance to local predictions; caller must persist before evaluation."""
    body = prepare_predictions(prefix.snapshot, policy)
    body["provenance"] = {
        "freeze_sha256": prefix.freeze_sha256,
        "trajectory_seal_sha256": prefix.trajectory_seal_sha256,
        "trajectory_spec_sha256": prefix.trajectory_spec_sha256,
    }
    return body
