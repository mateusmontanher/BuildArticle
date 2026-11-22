"""Offline Jev contract and transactional accounting tests."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest

from buildarticle.data import jev_adapter as jev
from buildarticle.data.identity.canonicalization import Evidence, canonical_json, canonicalize_item
from buildarticle.data.identity.mapping import insert_item
from buildarticle.data.label_cache import connect, enqueue, lookup

CATALOG = Path("data/taxonomy/pedagogical-c0_5-provisional-v1.json")
FIXTURE = Evidence(
    "es",
    "en",
    "reverse_translate",
    "¿Dónde estás?",
    ("Where", "are", "you"),
    "ordered_reference_tokens",
)
ITEM = canonicalize_item(FIXTURE)


def accepted(body: bytes) -> jev.Reply:
    answers = {
        name: {
            "type": "noul",
            "noul": 0.92 if name in {jev.EVIDENCE, "tense_aspect", "interrogatives"} else 0.05,
        }
        for name in json.loads(body)["questions"]
    }
    return jev.Reply(
        canonical_json(
            {
                "model": jev.MODEL,
                "answers": answers,
                "usage": {"input_tokens": 100, "output_tokens": 22},
            }
        ).encode(),
        "mock-request",
    )


def sandbox(path: Path) -> None:
    with connect(path) as db:
        jev.bind_scope(db, "fake-scope", {jev.VERSIONS.key(ITEM.item_hash)})
        with db:
            insert_item(db, ITEM)


def test_schema_multilabel_and_no_student_data() -> None:
    taxonomy = jev.Taxonomy.read(CATALOG)
    item = json.loads(ITEM.payload)
    item.update(student_id="never-send", y_exercise=1, response_time=23)
    wire = jev.request_body(canonical_json(item), taxonomy)
    assert set(json.loads(wire)["state"]) == set(jev.STATE_KEYS)
    assert b"never-send" not in wire
    reply = accepted(wire)
    result = jev.decode(reply, wire)
    assert jev.tags_from(result) == ("interrogatives", "tense_aspect")
    assert (
        jev.operational_subject(
            jev.tags_from(result), {name: score.noul for name, score in result.answers.items()}
        )
        == "interrogatives"
    )
    result.answers[jev.EVIDENCE] = jev.Noul(type="noul", noul=0.5)
    assert jev.tags_from(result) == ()
    with pytest.raises(ValueError, match="missing"):
        jev.request_body(canonicalize_item(replace(FIXTURE, prompt=None)).payload, taxonomy)


@pytest.mark.parametrize("field", ["unknown", "nan", "model", "usage"])
def test_provider_rejects_invalid_reply(field: str) -> None:
    body = jev.request_body(ITEM.payload, jev.Taxonomy.read(CATALOG))
    data = json.loads(accepted(body).body)
    if field == "unknown":
        data["answers"]["fake"] = data["answers"][jev.EVIDENCE]
    elif field == "nan":
        data["answers"][jev.EVIDENCE]["noul"] = "NaN"
    elif field == "model":
        data["model"] = "unfrozen"
    else:
        data["usage"]["input_tokens"] = jev.DEFAULT_CONTEXT_BOUND + 1
    with pytest.raises(jev.ProviderFailure):
        jev.decode(jev.Reply(canonical_json(data).encode(), None), body)


def test_duplicate_taxonomy_rejected(tmp_path: Path) -> None:
    data = json.loads(CATALOG.read_bytes())
    data["subjects"].append(data["subjects"][0])
    path = tmp_path / "bad.json"
    path.write_text(canonical_json(data), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        jev.Taxonomy.read(path)


def test_budget_fails_before_attempt(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite"
    sandbox(path)
    with connect(path) as db:
        key = enqueue(db, ITEM.payload, ITEM.item_hash, jev.VERSIONS)
        with pytest.raises(ValueError, match="budget exhausted"):
            jev.reserve(db, key, jev.REQUEST_RESERVE - 1)
        assert jev.totals(db)["reserved_calls"] == 0


def test_out_of_scope_request_never_reaches_transport(tmp_path: Path) -> None:
    path = tmp_path / "scope.sqlite"
    item = canonicalize_item(replace(FIXTURE, prompt="¿Cómo estás?"))
    sandbox(path)
    with connect(path) as db:
        with db:
            insert_item(db, item)
        with pytest.raises(ValueError, match="outside"):
            jev.classify(db, item.item_hash, item.payload, jev.Taxonomy.read(CATALOG), accepted)
        assert jev.totals(db)["reserved_calls"] == 0


def test_failure_conservatively_held_and_no_retry(tmp_path: Path) -> None:
    path = tmp_path / "fail.sqlite"
    sandbox(path)
    taxonomy = jev.Taxonomy.read(CATALOG)

    def error(_: bytes) -> jev.Reply:
        raise jev.ProviderFailure("uncertain_billing")

    with connect(path) as db:
        with pytest.raises(jev.ProviderFailure, match="uncertain_billing"):
            jev.classify(db, ITEM.item_hash, ITEM.payload, taxonomy, error)
        assert not jev.classify(db, ITEM.item_hash, ITEM.payload, taxonomy, error)
        report = jev.totals(db)
        assert report["failed_calls"] == report["uncertain_calls"] == 1
        assert report["accounted_nano_usd"] == jev.REQUEST_RESERVE
        row = lookup(db, ITEM.payload, ITEM.item_hash, jev.VERSIONS)
        assert row is not None and row["status"] == "failed"


def test_concurrent_request_and_cache_reuse(tmp_path: Path) -> None:
    path = tmp_path / "parallel.sqlite"
    sandbox(path)
    taxonomy = jev.Taxonomy.read(CATALOG)
    barrier = Barrier(4)

    def work(_: int) -> bool:
        with connect(path) as db:
            barrier.wait(timeout=10)
            return jev.classify(db, ITEM.item_hash, ITEM.payload, taxonomy, accepted)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(work, range(4))) == 1
    with connect(path) as db:
        row = lookup(db, ITEM.payload, ITEM.item_hash, jev.VERSIONS)
        assert row is not None and row["status"] == "classified"
        assert row["review_status"] == "unreviewed"
        assert jev.totals(db)["accounted_nano_usd"] == 4200
        assert not jev.classify(db, ITEM.item_hash, ITEM.payload, taxonomy, accepted)
