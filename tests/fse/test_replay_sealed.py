"""Sealed FSE replay bridge using only short synthetic trajectories."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import read_json_object
from buildarticle.fse.replay.local import commit_predictions, read_commit
from buildarticle.fse.replay.sealed import (
    FREEZE_FORMAT,
    ReplayAnchorError,
    prepare_anchored_predictions,
    sealed_public_prefix,
)
from tests.fse.test_t2_smoke import _run_sealed


def _fixture(tmp_path: Path):
    _, layout = _run_sealed(tmp_path, calendar="irregular", subdir="test-run")
    spec = read_json_object(layout.spec_path)
    manifest = tmp_path / "mock-freeze.json"
    manifest.write_text(
        json.dumps(
            {
                "format": FREEZE_FORMAT,
                "status": "FROZEN",
                "trajectory_specs": {layout.trajectory_id: spec["spec_sha256"]},
                "test_only": True,
            }
        ),
        encoding="utf-8",
    )

    def sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    return layout, manifest, sha(manifest), sha(layout.seal_path)


def test_verified_prefix_never_exposes_target_or_future_events(tmp_path: Path) -> None:
    layout, manifest, freeze_hash, seal_hash = _fixture(tmp_path)
    result = sealed_public_prefix(
        layout,
        lesson_index=3,
        freeze_manifest=manifest,
        freeze_sha256=freeze_hash,
        trajectory_seal_sha256=seal_hash,
    )
    events = result.snapshot.events
    assert len(events) == 16
    assert {event.day for event in events} == {1, 2}
    assert all(event.t_seconds < result.snapshot.prediction_t_seconds for event in events)
    assert all(event.duration_s > 0 and event.target_subject in event.all_tags for event in events)
    # The actual observed value, tags and duration match the persisted source, not a reconstruction.
    exposure = read_json_object(layout.lesson_path(1))["exposures"][0]
    assert (events[0].y, events[0].all_tags, events[0].duration_s) == (
        exposure["observed_y"],
        tuple(exposure["all_tags"]),
        exposure["duration_s"],
    )
    body = prepare_anchored_predictions(result, {"kind": "days", "value": 1})
    assert body["provenance"]["freeze_sha256"] == freeze_hash
    path = tmp_path / "prediction.json"
    commit_predictions(path, body)
    assert read_commit(path)["provenance"]["trajectory_seal_sha256"] == seal_hash


def test_requires_independent_hashes_and_binding(tmp_path: Path) -> None:
    layout, manifest, freeze_hash, seal_hash = _fixture(tmp_path)
    with pytest.raises(ReplayAnchorError, match="independently retained"):
        sealed_public_prefix(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256=None,
            trajectory_seal_sha256=seal_hash,
        )
    with pytest.raises(ReplayAnchorError, match="independently retained"):
        sealed_public_prefix(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256=freeze_hash,
            trajectory_seal_sha256=None,
        )
    with pytest.raises(ReplayAnchorError, match="independent hash"):
        sealed_public_prefix(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256="0" * 64,
            trajectory_seal_sha256=seal_hash,
        )
    with pytest.raises(ReplayAnchorError, match="independent hash"):
        sealed_public_prefix(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256=freeze_hash,
            trajectory_seal_sha256="0" * 64,
        )
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["trajectory_specs"][layout.trajectory_id] = "f" * 64
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    changed = hashlib.sha256(manifest.read_bytes()).hexdigest()
    with pytest.raises(ReplayAnchorError, match="freeze binding"):
        sealed_public_prefix(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256=changed,
            trajectory_seal_sha256=seal_hash,
        )


def test_unsealed_or_mutated_trajectory_is_rejected(tmp_path: Path) -> None:
    layout, manifest, freeze_hash, seal_hash = _fixture(tmp_path)
    path = layout.lesson_path(1)
    doc = read_json_object(path)
    doc["exposures"][0]["duration_s"] += 1
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(FseIntegrityError):
        sealed_public_prefix(
            layout,
            lesson_index=2,
            freeze_manifest=manifest,
            freeze_sha256=freeze_hash,
            trajectory_seal_sha256=seal_hash,
        )
