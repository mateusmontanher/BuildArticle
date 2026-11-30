import json
from pathlib import Path

import pytest

from buildarticle.longitudinal.simulator.attempt_manifest_v2 import validate_attempt_manifest


def test_attempt_manifest_requires_complete_ordered_bound_evidence(tmp_path: Path) -> None:
    path = tmp_path / "attempts.json"
    request, response = "a" * 64, "b" * 64
    row = {
        "number": 1,
        "provider": "mock",
        "model": "mock-v1",
        "request_id": "1",
        "started_at": "2026-01-01T00:00:00+00:00",
        "status": "accepted",
        "response_sha256": response,
        "input_tokens": None,
        "output_tokens": None,
        "cost_usd": None,
    }
    doc = {
        "version": "lp-simulator-attempts-v2",
        "request_sha256": request,
        "complete": True,
        "attempts": [row],
    }
    with pytest.raises(ValueError, match="missing"):
        validate_attempt_manifest(path, request_sha256=request, response_sha256=response)
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert (
        len(validate_attempt_manifest(path, request_sha256=request, response_sha256=response)) == 64
    )
    with pytest.raises(ValueError, match="response mismatch"):
        validate_attempt_manifest(path, request_sha256=request, response_sha256="c" * 64)
    doc["complete"] = False
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="complete"):
        validate_attempt_manifest(path, request_sha256=request, response_sha256=response)
