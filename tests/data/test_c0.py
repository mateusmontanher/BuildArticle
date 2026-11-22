"""C0 contracts tested with synthetic data and a network-denied dry run."""

import hashlib
import json
import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest

from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item
from buildarticle.data.identity.commands import plan_classification
from buildarticle.data.identity.costing import Pricing, estimate
from buildarticle.data.identity.mapping import (
    INSERT_MAPPING,
    Source,
    insert_item,
    quarantine_conflicts,
)
from buildarticle.data.label_cache import (
    PAID_CALLS_ENABLED,
    Result,
    Versions,
    claim,
    connect,
    enqueue,
    finish,
    lookup,
    plan_status,
    supersede,
)

EVIDENCE = Evidence(
    "es",
    "en",
    "reverse_translate",
    "¿Está bien?",
    ("Is", "it", "fine", "?"),
    "ordered_reference_tokens",
)
VERSIONS = Versions("test-taxonomy", "test-protocol")
ITEM = canonicalize_item(EVIDENCE)


def test_hash_bytes() -> None:
    assert ITEM.item_hash == hashlib.sha256(ITEM.payload.encode("utf-8")).hexdigest()
    assert list(json.loads(ITEM.payload)) == sorted(json.loads(ITEM.payload))
    assert canonicalize_item(replace(EVIDENCE, prompt="  ¿Esta\u0301\t bien?\r\n ")) == ITEM


@pytest.mark.parametrize(
    "different",
    [
        replace(EVIDENCE, prompt="¿Esta bien?"),
        replace(EVIDENCE, prompt="¿Está bien!"),
        replace(EVIDENCE, prompt="¿No está bien?"),
        replace(EVIDENCE, prompt="¿Está\nbien?"),
        replace(EVIDENCE, prompt="¿está bien?"),
        replace(EVIDENCE, exercise_type="reverse_tap"),
        replace(EVIDENCE, source_language="en", target_language="es"),
        replace(EVIDENCE, reference=("Was", "it", "fine", "?")),
        replace(EVIDENCE, task_context="dictation"),
    ],
)
def test_relevant_evidence_changes_identity(different: Evidence) -> None:
    assert canonicalize_item(different).item_hash != ITEM.item_hash


def test_missing_and_empty_evidence() -> None:
    missing = canonicalize_item(replace(EVIDENCE, prompt=None))
    empty = canonicalize_item(replace(EVIDENCE, prompt=" "))
    assert missing.status == empty.status == "insufficient_evidence"
    assert missing.item_hash != empty.item_hash


def test_staple_alternatives_form_unordered_set() -> None:
    gold = Evidence(
        "en", "pt", "translation", "Good morning", ("Bom dia", "Olá"), "accepted_translations"
    )
    assert canonicalize_item(gold) == canonicalize_item(
        replace(gold, reference=("Olá", " Bom dia ", "Olá"))
    )
    assert (
        canonicalize_item(gold).item_hash
        != canonicalize_item(replace(gold, reference=("Bom dia",))).item_hash
    )


def deny_network(*args: object, **kwargs: object) -> None:
    pytest.fail("C0 attempted to open a network socket")


def test_plan_retains_events_and_excludes_conflicting_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(socket, "socket", deny_network)
    source = Source("slam", "en_es", "train", "fixture", "digest")
    variant = canonicalize_item(replace(EVIDENCE, prompt="¿Está mal?"))
    insufficient = canonicalize_item(replace(EVIDENCE, prompt=None))
    with connect(tmp_path / "test.sqlite") as db, db:
        for item in (ITEM, variant, insufficient):
            insert_item(db, item)
        events = [
            source.row(i, f"native{i}", ITEM, event=f"event{i}", outcome=i % 2, evidence="fixture")
            for i in range(1, 1001)
        ]
        events += [
            source.row(1001, "native1", variant, event="event1001", outcome=1, evidence="fixture"),
            source.row(
                1002, "missing", insufficient, event="event1002", outcome=0, evidence="fixture"
            ),
        ]
        db.executemany(INSERT_MAPPING, events)
        quarantine_conflicts(db)
        report, samples = plan_classification(db, VERSIONS, Pricing())
        group = report["metrics"]["slam/en_es"]
        assert group["observed_event_count"] == 1002
        assert group["covered_events"] == 999
        assert group["ambiguous_identity_count"] == 2
        assert group["insufficient_evidence_count"] == 1
        assert group["cache_miss_count"] == len(samples) == 1
        assert list(samples[0]["item"]) == sorted(json.loads(ITEM.payload))
        assert all(
            word not in str(samples)
            for word in ("student", "target_content", "event", "outcome", "native")
        )
        assert PAID_CALLS_ENABLED is False
        key = enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS)
        assert claim(db, key, "reviewer")
        finish(
            db,
            key,
            "reviewer",
            Result("classified", "human_review", "fixture", ("greeting",), True),
            {"greeting"},
        )
        report, samples = plan_classification(db, VERSIONS, Pricing())
        assert not samples
        assert report["metrics"]["slam/en_es"]["cache_hit_count"] == 1
        assert report["metrics"]["slam/en_es"]["cache_miss_count"] == 0
        assert plan_classification(db, VERSIONS, Pricing()) == (report, samples)


def test_concurrent_insert_and_claim(tmp_path: Path) -> None:
    path = tmp_path / "parallel.sqlite"
    with connect(path) as db, db:
        insert_item(db, ITEM)
    start = Barrier(8)

    def work(index: int) -> bool:
        with connect(path) as db:
            start.wait(timeout=10)
            key = enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS)
            return claim(db, key, str(index))

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(work, range(8))) == 1
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM label_cache").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM label_audit_events").fetchone()[0] == 2


def test_cache_versions_review_and_history(tmp_path: Path) -> None:
    with connect(tmp_path / "versions.sqlite") as db:
        with db:
            insert_item(db, ITEM)
        key = enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS)
        assert key == VERSIONS.key(ITEM.item_hash)
        assert key != Versions("another-taxonomy", VERSIONS.protocol).key(ITEM.item_hash)
        next_versions = replace(VERSIONS, protocol="next")
        assert lookup(db, ITEM.payload, ITEM.item_hash, next_versions) is None
        assert claim(db, key, "owner")
        good = Result("classified", "human_review", "fixture", ("tag",), True)
        with pytest.raises(ValueError, match="active claim"):
            finish(db, key, "other", good, {"tag"})
        with pytest.raises(ValueError, match="valid tags"):
            finish(db, key, "owner", good, {"other"})
        finish(db, key, "owner", replace(good, approved=False), {"tag"})
        assert plan_status(lookup(db, ITEM.payload, ITEM.item_hash, VERSIONS)) == "needs_review"
        later = enqueue(db, ITEM.payload, ITEM.item_hash, next_versions)
        assert claim(db, later, "owner")
        finish(db, later, "owner", good, {"tag"})
        supersede(db, key, later)
        old = lookup(db, ITEM.payload, ITEM.item_hash, VERSIONS)
        assert old is not None
        assert old["status"] == "superseded"
        assert json.loads(old["all_tags"]) == ["tag"]
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM label_audit_events")
        with pytest.raises(ValueError, match="payload"):
            lookup(db, "{}", ITEM.item_hash, VERSIONS)


def test_transition_rolls_back_if_audit_fails(tmp_path: Path) -> None:
    with connect(tmp_path / "rollback.sqlite") as db:
        with db:
            insert_item(db, ITEM)
        key = enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS)
        db.execute("""CREATE TRIGGER fail_audit BEFORE INSERT ON label_audit_events
                      BEGIN SELECT RAISE(ABORT, 'test rollback'); END;""")
        with pytest.raises(sqlite3.IntegrityError, match="test rollback"):
            claim(db, key, "owner")
        assert plan_status(lookup(db, ITEM.payload, ITEM.item_hash, VERSIONS)) == "pending"


def test_uncertain_billing_is_terminal_for_same_key(tmp_path: Path) -> None:
    with connect(tmp_path / "failed.sqlite") as db:
        with db:
            insert_item(db, ITEM)
        key = enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS)
        assert claim(db, key, "owner")
        finish(
            db,
            key,
            "owner",
            Result("failed", "jev", "fixture", request_id="mock", error_code="uncertain_billing"),
            set(),
        )
        assert enqueue(db, ITEM.payload, ITEM.item_hash, VERSIONS) == key
        assert not claim(db, key, "owner")
        assert plan_status(lookup(db, ITEM.payload, ITEM.item_hash, VERSIONS)) == "failed"


def test_cost_uses_unique_request_sizes_and_marks_unknown_price() -> None:
    projected = estimate([300] * 100, Pricing())
    assert projected["scenarios"]["optimistic"]["eligible_items"] == 90
    assert projected["scenarios"]["expected"]["estimated_attempts"] == 110
    assert projected["scenarios"]["expected"]["estimated_input_tokens"] == 129250
    assert projected["scenarios"]["conservative"]["estimated_input_cost"] is None
    priced = estimate([300] * 100, Pricing(price_per_million_input_tokens=2))
    assert priced["scenarios"]["expected"]["estimated_input_cost"] == pytest.approx(0.2585)
