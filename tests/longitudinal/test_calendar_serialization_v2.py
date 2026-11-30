import json

import pytest

from buildarticle.longitudinal.adapters.jev_adapter import JevConfig, build_requests
from buildarticle.longitudinal.adapters.qwen_adapter import (
    QwenInferenceConfig,
    build_request_payload,
)
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    serialize_history_calendar_v2,
)


def test_irregular_calendar_serialization_and_future_rejection() -> None:
    event = HistoricalEvent(
        "e", "t", "l2", 2, 0, 4 * 86400 + 60, "A", ("A", "B"), "x", 1, "INCORRECT", 10.0
    )
    snapshot = HistorySnapshot("t", 3, 5 * 86400, ("A", "B"), (event,))
    data = json.loads(serialize_history_calendar_v2(snapshot))
    assert data["prediction_lesson_index"] == 3
    assert data["prediction_elapsed_day"] == 6
    assert data["lessons"][0]["elapsed_day"] == 5
    assert data["lessons"][0]["events"][0]["timestamp_seconds"] == 4 * 86400 + 60
    glossary = {"A": "A", "B": "B"}
    jev = json.loads(
        build_requests(snapshot, JevConfig(calendar_serialization_v2=True), glossary)[0][1]
    )
    qwen = build_request_payload(
        QwenInferenceConfig(calendar_serialization_v2=True), snapshot, glossary
    )
    assert jev["state"]["history"] == data
    assert '"prediction_elapsed_day":6' in qwen["messages"][1]["content"]
    assert "prediction_elapsed_day" in next(iter(jev["questions"].values()))["instructions"]
    assert "prediction_elapsed_day" in qwen["messages"][0]["content"]
    bad = HistorySnapshot("t", 3, 4 * 86400, ("A", "B"), (event,))
    with pytest.raises(ValueError, match="prefix"):
        serialize_history_calendar_v2(bad)
