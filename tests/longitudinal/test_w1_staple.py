"""W1: STAPLE exercise bank and deterministic retrieval (synthetic fixtures only)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from buildarticle.longitudinal.contracts import ExerciseBank, InsufficientCoverage
from buildarticle.longitudinal.staple import (
    BANK_FILE,
    FINGERPRINT_FILE,
    BankEntry,
    BankIntegrityError,
    StapleExerciseBank,
    build_fixture_bank,
    load_bank,
    synthetic_entry,
    write_bank,
)

SUBJECTS = {"a.one": 6, "b.two": 5, "c.three": 3}


def fixture() -> StapleExerciseBank:
    return build_fixture_bank(SUBJECTS, multi_tag_pairs=3, extra_tags=("z.not_eligible",))


def test_bank_satisfies_protocol_and_counts() -> None:
    bank = fixture()
    assert isinstance(bank.bank_fingerprint, str) and len(bank.bank_fingerprint) == 64
    protocol_view: ExerciseBank = bank
    assert protocol_view.eligible_subjects() == ("a.one", "b.two", "c.three")
    # multi-tag items count for both of their eligible subjects
    assert bank.subject_counts() == {"a.one": 8, "b.two": 7, "c.three": 5}
    assert len(bank) == 17


def test_fingerprint_is_deterministic_and_content_sensitive() -> None:
    assert fixture().bank_fingerprint == fixture().bank_fingerprint
    other = build_fixture_bank({**SUBJECTS, "c.three": 4}, multi_tag_pairs=3)
    assert other.bank_fingerprint != fixture().bank_fingerprint


def test_retrieve_is_deterministic_distinct_and_seeded() -> None:
    bank = fixture()
    kwargs = {"trajectory_id": "lp1-A-r1", "lesson_id": "lp1-A-r1/d01", "seed": 7, "n": 3}
    first = bank.retrieve("a.one", **kwargs)  # type: ignore[arg-type]
    assert first == bank.retrieve("a.one", **kwargs)  # type: ignore[arg-type]
    assert len(set(first)) == 3
    assert all("a.one" in bank.item(e).all_tags for e in first)
    draws = {
        bank.retrieve("a.one", trajectory_id="t", lesson_id=f"t/d{d:02d}", seed=7, n=3)
        for d in range(1, 30)
    }
    assert len(draws) > 1  # the lesson id enters the seed


def test_retrieve_respects_exclusions_and_never_returns_fewer() -> None:
    bank = fixture()
    pool = bank.exercise_ids("c.three")
    got = bank.retrieve(
        "c.three", trajectory_id="t", lesson_id="t/d01", seed=1, n=2, exclude=pool[:3]
    )
    assert set(got) == set(pool[3:])
    with pytest.raises(InsufficientCoverage):
        bank.retrieve(
            "c.three", trajectory_id="t", lesson_id="t/d01", seed=1, n=3, exclude=pool[:3]
        )
    with pytest.raises(InsufficientCoverage):
        bank.retrieve("c.three", trajectory_id="t", lesson_id="t/d01", seed=1, n=6)
    with pytest.raises(KeyError):
        bank.retrieve("z.not_eligible", trajectory_id="t", lesson_id="t/d01", seed=1, n=1)
    with pytest.raises(ValueError):
        bank.retrieve("a.one", trajectory_id="t", lesson_id="t/d01", seed=1, n=0)


def test_tags_and_provenance_preserved() -> None:
    bank = fixture()
    multi = [e for e in bank.exercise_ids() if len(bank.item(e).all_tags) > 1]
    assert multi
    for eid in multi:
        item = bank.item(eid)
        assert "z.not_eligible" in item.all_tags  # approved tags kept verbatim
        assert "z.not_eligible" not in bank.eligible_tags(eid)
        assert item.provenance["dataset"] == "SYNTHETIC"


def test_write_load_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    bank = fixture()
    doc = write_bank(bank, tmp_path)
    loaded = load_bank(tmp_path, expected_fingerprint=doc["bank_fingerprint"])
    assert loaded.bank_fingerprint == bank.bank_fingerprint
    assert loaded.item(bank.exercise_ids()[0]) == bank.item(bank.exercise_ids()[0])
    with pytest.raises(BankIntegrityError):
        load_bank(tmp_path, expected_fingerprint="0" * 64)
    raw = (tmp_path / BANK_FILE).read_text("utf-8").replace("synthetic prompt 0", "tampered")
    (tmp_path / BANK_FILE).write_text(raw, "utf-8")
    with pytest.raises(BankIntegrityError):
        load_bank(tmp_path)
    meta = json.loads((tmp_path / FINGERPRINT_FILE).read_text("utf-8"))
    assert meta["n_items"] == len(bank)


def test_constructor_rejects_invalid_entries() -> None:
    subjects = ("a.one", "b.two")
    good = synthetic_entry(0, ("a.one",), subjects)
    with pytest.raises(BankIntegrityError):
        StapleExerciseBank([good, good], subjects)
    with pytest.raises(BankIntegrityError):  # eligible_tags must equal the eligible subset
        StapleExerciseBank([BankEntry(good.item, None, ("b.two",))], subjects)
    with pytest.raises(BankIntegrityError):  # no eligible tag at all
        StapleExerciseBank([synthetic_entry(1, ("z.other",), subjects)], subjects)
    bad_ref = replace(good.item, reference_answer="not accepted")
    with pytest.raises(BankIntegrityError):
        StapleExerciseBank([BankEntry(bad_ref, None, good.eligible_tags)], subjects)
    with pytest.raises(BankIntegrityError):
        StapleExerciseBank([good], ("b.two", "a.one"))  # unsorted subject list
