import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from buildarticle.data.c064.g6.comparison import compare
from buildarticle.data.c064.g6.source import Membership


def test_equal_timestamps_are_atomic(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
        db.execute("INSERT INTO metadata VALUES ('schema', 'c064-g6-training-token-store-v1')")
        db.execute("CREATE TABLE events (event_id TEXT, student_ref TEXT, provider TEXT, "
                   "replay_order INTEGER, payload TEXT)")
        digest = hashlib.sha256()
        for i in range(2):
            payload = json.dumps({"event_id": str(i), "student_ref": "u", "header": {"days": "1"}, "tokens": [
                {"surface": "x", "pos": "NOUN", "outcome": 0}]})
            row = (str(i), "u", "train", i, payload)
            db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", row)
            digest.update((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        db.execute("INSERT INTO metadata VALUES ('content_sha256', ?)", (digest.hexdigest(),))

    @contextmanager
    def connect(_: Path) -> Iterator[sqlite3.Connection]:
        with sqlite3.connect(path) as db:
            yield db

    membership = Membership({"0": "u", "1": "u"}, {"0": "train", "1": "train"},
                            {"0": 0, "1": 1})
    with patch("buildarticle.data.c064.g6.comparison.load_membership", return_value=membership), \
         patch("buildarticle.data.c064.g6.comparison.outcome_guard._g6_store_connection", connect):
        report = compare(path, expected_fingerprint=digest.hexdigest(), bootstrap=10)
    assert report["arms"]["S0"]["cold_start_rate"] == 1
    assert report["arms"]["S1"]["brier_micro"] == 0.25
    assert report["arms"]["S0"]["calibration"]["5"] == {
        "n": 2, "mean_prediction": 0.5, "correct_rate": 1.0,
    }
    assert report["arms"]["S0"]["stored_keys"] == 1
    assert report["strata"]["support_0"]["S1"]["observations"] == 2
    assert report["strata"]["single_pos"]["S0"]["brier"] == 0.25
    assert report["student_paired_differences"]["brier"]["fraction_equal"] == 1

    with sqlite3.connect(path) as db:
        db.execute("UPDATE events SET payload = payload || ' ' WHERE event_id = '0'")
    with patch("buildarticle.data.c064.g6.comparison.load_membership", return_value=membership), \
         patch("buildarticle.data.c064.g6.comparison.outcome_guard._g6_store_connection", connect), \
         pytest.raises(ValueError, match="fingerprint"):
        compare(path, expected_fingerprint=digest.hexdigest(), bootstrap=10)
