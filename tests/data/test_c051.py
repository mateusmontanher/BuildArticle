"""Offline tests for C0.5.1 decision boundaries, versioning and financial isolation."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c051_commands import agreement
from buildarticle.data.identity.canonicalization import Evidence, canonical_json, canonicalize_item
from buildarticle.data.identity.mapping import insert_item
from buildarticle.data.label_cache import connect, enqueue, lookup

CATALOG = Path("data/taxonomy/pedagogical-c0_5-provisional-v1.json")
ITEM = canonicalize_item(
    Evidence("es", "en", "reverse_translate", "Hola", ("Hello",), "ordered_reference_tokens")
)


def test_v2_boundaries_and_operational_abstention() -> None:
    assert v2.decision({"a": 0.3}) == ("abstained", (), "no_applicable_subject")
    assert v2.decision({"a": 0.69}) == ("needs_review", (), "ambiguous_requires_review")
    assert v2.decision({"a": 0.7, "b": 0.8}) == ("classified", ("a", "b"), None)
    assert v2.operational(("a", "b"), {"a": 0.7, "b": 0.8}) is None
    assert v2.operational(("a",), {"a": 0.7, "b": 0.31}) is None
    assert v2.operational(("a",), {"a": 0.7, "b": 0.3}) == "a"


def test_short_prompt_sent_without_sufficiency_gate() -> None:
    catalog = jev.Taxonomy.read(CATALOG)
    payload = json.loads(ITEM.payload)
    payload.update(student_id="private", outcome=1)
    wire = json.loads(v2.request_body(canonical_json(payload), catalog))
    assert set(wire["state"]) == set(jev.STATE_KEYS)
    assert set(wire["questions"]) == catalog.ids
    assert jev.EVIDENCE not in wire["questions"]
    assert v2.short(ITEM.payload)
    with pytest.raises(ValueError, match="missing"):
        v2.request_body(canonical_json({**payload, "prompt_normalized": None}), catalog)


def test_ledgers_and_protocols_separate(tmp_path: Path) -> None:
    catalog = jev.Taxonomy.read(CATALOG)

    def mock(body: bytes) -> jev.Reply:
        return jev.Reply(
            canonical_json(
                {
                    "model": jev.MODEL,
                    "answers": {
                        key: {"type": "noul", "noul": 0.5} for key in json.loads(body)["questions"]
                    },
                    "usage": {"input_tokens": 234, "output_tokens": 12},
                }
            ).encode(),
            "fixture-request",
        )

    with connect(tmp_path / "test.sqlite") as db:
        with db:
            insert_item(db, ITEM)
        key_v1 = jev.VERSIONS.key(ITEM.item_hash)
        key_v2 = v2.V2.key(ITEM.item_hash)
        assert key_v1 != key_v2
        jev.bind_scope(db, "v1", {key_v1})
        jev.bind_scope(db, "v2", {key_v2}, "c051")
        assert jev.classify(db, ITEM.item_hash, ITEM.payload, catalog, mock)
        old = tuple(lookup(db, ITEM.payload, ITEM.item_hash, jev.VERSIONS) or ())
        assert jev.classify(
            db,
            ITEM.item_hash,
            ITEM.payload,
            catalog,
            mock,
            scope="c051",
            versions=v2.V2,
            build=v2.request_body,
            decide=v2.decision,
        )
        assert not jev.classify(
            db,
            ITEM.item_hash,
            ITEM.payload,
            catalog,
            mock,
            scope="c051",
            versions=v2.V2,
            build=v2.request_body,
            decide=v2.decision,
        )
        assert tuple(lookup(db, ITEM.payload, ITEM.item_hash, jev.VERSIONS) or ()) == old
        row = lookup(db, ITEM.payload, ITEM.item_hash, v2.V2)
        assert row and row["status"] == "needs_review"
        assert jev.totals(db)["successful_calls"] == jev.totals(db, "c051")["successful_calls"] == 1


def test_c051_budget_hard_cap(tmp_path: Path) -> None:
    with connect(tmp_path / "test.sqlite") as db:
        with db:
            insert_item(db, ITEM)
        key = enqueue(db, ITEM.payload, ITEM.item_hash, v2.V2)
        jev.bind_scope(db, "v2", {key}, "c051")
        with pytest.raises(ValueError, match="invalid task budget"):
            jev.reserve(db, key, jev.C051_BUDGET + 1, scope="c051")
        with pytest.raises(ValueError, match="budget exhausted"):
            jev.reserve(db, key, jev.REQUEST_RESERVE - 1, scope="c051")
        assert jev.totals(db, "c051")["reserved_calls"] == 0


def test_modalities_pair_without_merging_identities() -> None:
    tap = canonicalize_item(
        replace(
            Evidence(
                "es", "en", "reverse_translate", "Hola", ("Hello",), "ordered_reference_tokens"
            ),
            exercise_type="reverse_tap",
        )
    )
    keys: dict[str, tuple[str, list[dict[str, Any]]]] = {
        item.item_hash: (item.payload, []) for item in (ITEM, tap)
    }
    assert v2.modality_groups(keys) == [sorted(keys)]
    a = {"status": "classified", "tags": ("lexical_expression",)}
    assert agreement(a, {"status": "pending", "tags": ()}) == "pending_pair"
    assert agreement(a, {"status": "needs_review", "tags": ()}) == "classification_to_abstention"
