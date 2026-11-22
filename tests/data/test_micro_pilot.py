"""CSV chronology and strict-past checks for disposable C0.5 supervision."""

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item
from buildarticle.data.identity.mapping import insert_item
from buildarticle.data.jev_adapter import Taxonomy, bind_scope
from buildarticle.data.label_cache import connect
from buildarticle.data.micro_pilot_commands import EVENT_FIELDS, export, write_csv
from buildarticle.data.micro_pilot_ml import (
    Example,
    Observation,
    features,
    histories,
    smoke,
    window,
)


def test_csv_retains_excluded_and_repeated_events(tmp_path: Path) -> None:
    item = canonicalize_item(
        Evidence("en", "fr", "listen", None, ("Bonjour",), "ordered_reference_tokens")
    )
    events = [
        {
            "student_alias": "s01",
            "day_relative": day,
            "sequence_index": i,
            "event_id_alias": f"e{i}",
            "track": "fr_en",
            "exercise_type": "listen",
            "canonical_item_hash": None,
            "mapping_status": "insufficient_evidence",
            "y_exercise": 1,
            "response_time": None,
        }
        for i, day in [(1, 1.5), (0, 0.001)]
    ]
    with connect(tmp_path / "cache.sqlite") as db:
        bind_scope(db, "fixture", set())
        with db:
            insert_item(db, item)
        export(
            db,
            {item.item_hash: (item.payload, events)},
            Taxonomy.read(Path("data/taxonomy/pedagogical-c0_5-provisional-v1.json")),
            tmp_path,
        )
    with (tmp_path / "m1_1_micro_pilot_events.csv").open(encoding="utf-8", newline="") as stream:
        exported = list(csv.DictReader(stream))
    assert [r["event_id_alias"] for r in exported] == ["e0", "e1"]
    assert all(r["response_time"] == r["offline_training_subject"] == "" for r in exported)
    assert all(r["classification_status"] == "insufficient_evidence" for r in exported)


def test_features_and_window_do_not_observe_query_outcome() -> None:
    previous = Observation("s", "tense", 0.5, 1, 0, 1, None)
    now = Observation("s", "tense", 7.5, 2, 1, 0, 99)
    sample = Example(now, (previous,))
    changed = Example(replace(now, outcome=1, duration=15), (previous,))
    assert features(sample, 0.4, 5) == pytest.approx((0.5, 0.5, 5, 0, 0.1))
    assert features(sample, 0.4, 5) == features(changed, 0.4, 5)
    assert window(sample, {"tense": 1}) == window(changed, {"tense": 1})
    assert features(Example(now, ()), 0.4, 5) == (0.4, 0, 5, 0, 0)


def test_equal_times_and_other_students_excluded(tmp_path: Path) -> None:
    file = tmp_path / "events.csv"
    rows = [
        {
            "student_alias": student,
            "day_relative": day,
            "session_index": 1,
            "sequence_index": i,
            "offline_training_subject": "tense",
            "y_exercise": i % 2,
        }
        for student, day, i in [("s1", 2, 2), ("s1", 1, 1), ("s1", 1, 0), ("s2", 1, 0)]
    ]
    write_csv(file, EVENT_FIELDS, rows)
    actual = histories(file)
    assert [len(example.history) for example in actual] == [0, 0, 2, 0]
    assert all(
        e.query.student == p.student and p.day < e.query.day for e in actual for p in e.history
    )


def test_p_and_transformer_forward_backward_and_mask() -> None:
    pytest.importorskip("torch")
    observations = [
        Observation("s", "pronoun" if i % 3 else "tense", float(i), 1 + i // 3, i, i % 2, None)
        for i in range(12)
    ]
    evidence = smoke(
        [Example(target, tuple(observations[:i])) for i, target in enumerate(observations)],
        0.4,
        6,
        force_cpu=True,
    )
    assert evidence["status"] == "ok"
    assert evidence["p"]["losses"][0] > evidence["p"]["losses"][-1]
    assert evidence["kt"]["causal_mask_check"]
    assert evidence["kt"]["batches"] == 1
