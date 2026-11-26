"""Synthetic checks of staging, reconciliation failure and deterministic output."""

import hashlib
import json
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.reader import Event, ProjectionError, Token
from buildarticle.data.c064.g6.source import Membership, _iter_authorized, load_membership
from buildarticle.data.c064.g6.store import _write_transaction
from buildarticle.data.c064.g52r import partition
from buildarticle.data.slam.ids import attempt_id, student_id
from buildarticle.data.splits import student_ref_of


def test_late_failure_never_publishes_staging(tmp_path: Path) -> None:
    target = tmp_path / "train.sqlite3"
    target.write_bytes(b"existing")
    event = Event("synthetic-event", "student", None, {},
                  (Token("1", "word", "N", "_", "root", "0", 1),))

    def interrupted() -> Iterator[tuple[str, Event]]:
        yield "train", event
        raise ProjectionError("late reconciliation failure")

    with pytest.raises(ProjectionError):
        _write_transaction(target, interrupted(), {event.event_id: 1})
    assert target.read_bytes() == b"existing"
    assert list(tmp_path.iterdir()) == [target]


def test_store_is_reproducible_and_contains_only_supplied_training_events(tmp_path: Path) -> None:
    target = tmp_path / "train.sqlite3"
    event = Event("synthetic-event", "student", "prompt", {},
                  (Token("1", "word", "N", "_", "root", "0", 0),))
    first = _write_transaction(target, [("dev", event)], {event.event_id: 1})
    second = _write_transaction(target, [("dev", event)], {event.event_id: 1})
    assert first == second and first[0] == 1
    with sqlite3.connect(target) as conn:
        assert conn.execute("select event_id, provider from events").fetchall() == [
            ("synthetic-event", "dev")
        ]


def test_abandoned_staging_does_not_prevent_recovery_or_change_published_store(tmp_path: Path) -> None:
    target = tmp_path / "train.sqlite3"
    stale = tmp_path / ".g6-staging-abandoned.sqlite3"
    stale.write_bytes(b"incomplete")
    first_event = Event("first", "student", None, {}, ())
    first = _write_transaction(target, [("train", first_event)], {"first": 1})
    second_event = Event("second", "student", None, {}, ())
    second = _write_transaction(target, [("dev", second_event)], {"second": 1})
    assert first != second and stale.read_bytes() == b"incomplete"
    with sqlite3.connect(target) as conn:
        assert conn.execute("select event_id from events").fetchall() == [("second",)]


def test_training_store_is_guarded_and_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(outcome_guard, "ROOT", tmp_path)
    target = tmp_path / "data/processed/m1_1_c064_g6/restricted/train_tokens_v1.sqlite3"
    event = Event("synthetic", "student", None, {}, ())
    _write_transaction(target, [("train", event)], {"synthetic": 1})
    with outcome_guard.outcome_audit():
        with pytest.raises(outcome_guard.OutcomeAccessViolation):
            sqlite3.connect(target)
        with outcome_guard._g6_store_connection(target) as conn:
            assert conn.execute("select count(*) from events").fetchone() == (1,)
            with pytest.raises(sqlite3.OperationalError):
                conn.execute("delete from events")


def test_invalid_membership_fails_before_any_source_open(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject() -> None:
        raise ProjectionError("forged or held-out membership")

    def unexpected_open(*args: object) -> None:
        pytest.fail("source was opened before membership verification")

    monkeypatch.setattr("buildarticle.data.c064.g6.source.load_membership", reject)
    monkeypatch.setattr(outcome_guard, "_g6_source_open", unexpected_open)
    with pytest.raises(ProjectionError, match="membership"):
        list(_iter_authorized())


def test_all_provider_streams_with_mixed_synthetic_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(outcome_guard, "ROOT", tmp_path)
    root = tmp_path / "datasets"
    root.mkdir()
    events = [attempt_id("en_es", c * 10) for c in "ABC"]
    ref = student_ref_of(student_id("en_es", "training"))
    membership = Membership(dict.fromkeys(events, ref), dict(zip(events, ("train", "dev", "test"),
                                                                 strict=True)),
                            dict.fromkeys(events, 1))
    monkeypatch.setattr("buildarticle.data.c064.g6.source.load_membership", lambda: membership)
    for part, letter in zip(("train", "dev", "test"), "ABC", strict=True):
        path = root / f"en_es.slam.20190204.{part}"
        good = f"{letter * 10}01 word N _ root 0"
        bad = f"{letter.lower() * 10}01 word N _ root 0"
        inline = part == "train"
        path.write_bytes((f"# prompt: synthetic\n# user:training\n{good}{' 1' if inline else ''}\n\n"
                          f"# prompt: synthetic\n# user:held\n{bad}{' SENTINEL' if inline else ''}\n\n").encode())
        if not inline:
            Path(f"{path}.key").write_bytes(
                f"{letter * 10}01 1\n{letter.lower() * 10}01 SENTINEL\n".encode()
            )
    target = tmp_path / "restricted.sqlite3"
    count, _ = _write_transaction(target, _iter_authorized(), membership.replay_order)
    assert count == 3
    with sqlite3.connect(target) as conn:
        assert conn.execute("select count(*) from events").fetchone() == (3,)
        assert conn.execute("select count(*) from events where payload like '%SENTINEL%'").fetchone() == (0,)


@pytest.mark.parametrize("tampered", ["manifest", "split", "table", "forged_rehashed"])
def test_actual_membership_loader_rejects_tampering_before_source_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tampered: str
) -> None:
    manifest = tmp_path / "protocol.json"
    split = tmp_path / "data/manifests/split-v1.csv"
    table = tmp_path / "training.csv.gz"
    split.parent.mkdir(parents=True)
    shutil.copyfile(partition.MANIFEST, manifest)
    shutil.copyfile(outcome_guard.ROOT / "data/manifests/split-v1.csv", split)
    shutil.copyfile(partition.RESTRICTED_TABLE, table)
    if tampered == "forged_rehashed":
        with table.open("ab") as handle:
            handle.write(b"forged-heldout")
        value = json.loads(manifest.read_text(encoding="utf-8"))
        value["restricted_table"]["sha256"] = hashlib.sha256(table.read_bytes()).hexdigest()
        body = {k: v for k, v in value.items() if k not in ("semantic_fingerprint", "operational")}
        value["semantic_fingerprint"]["value"] = hashlib.sha256(json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()).hexdigest()
        manifest.write_text(json.dumps(value), encoding="utf-8")
    elif tampered == "manifest":
        value = json.loads(manifest.read_text(encoding="utf-8"))
        value["contract"]["policy"] = "forged-heldout"
        manifest.write_text(json.dumps(value), encoding="utf-8")
    else:
        path = split if tampered == "split" else table
        with path.open("ab") as handle:
            handle.write(b"forged-heldout")
    monkeypatch.setattr(outcome_guard, "ROOT", tmp_path)
    monkeypatch.setattr(partition, "MANIFEST", manifest)
    monkeypatch.setattr(partition, "RESTRICTED_TABLE", table)
    def unexpected_open(*args: object) -> None:
        pytest.fail("source was opened before membership verification")
    monkeypatch.setattr(outcome_guard, "_g6_source_open", unexpected_open)
    with pytest.raises(ProjectionError):
        load_membership()
    with pytest.raises(ProjectionError):
        list(_iter_authorized())
