"""Idempotent, budget-guarded execution: cache versions, retries, spend ceiling, replay."""

import json
import sqlite3
from pathlib import Path

import pytest

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import protocol as p
from buildarticle.data.identity.mapping import insert_item
from buildarticle.data.label_cache import lookup

from .builders import SLAM, STAPLE, old_taxonomy, open_db, reply, taxonomy

TAX = taxonomy()
BIG = 250_000_000


def setup(path: Path, budget: int = BIG) -> sqlite3.Connection:
    db = open_db(path)
    with db:
        insert_item(db, SLAM)
        insert_item(db, STAPLE)
    ex.setup(db, "fp", budget)
    return db


class Mock:
    def __init__(
        self,
        noul: dict[str, float] | None = None,
        choice: dict[str, str] | None = None,
        tokens: int = 100,
    ) -> None:
        self.calls: list[bytes] = []
        self.noul = noul or {}
        self.choice = choice or {}
        self.tokens = tokens

    def __call__(self, body: bytes) -> jev.Reply:
        self.calls.append(body)
        return reply(body, self.noul, self.choice, tokens=self.tokens)


def item() -> ex.Item:
    return ex.Item(SLAM.item_hash, SLAM.payload, "slam")


def test_hierarchical_flow_replays_without_new_requests(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    send = Mock(
        {"domain_applies__tense_aspect": 0.95, "sub_applies__tense_aspect.past_simple": 0.9},
        {"domain_choice": "tense_aspect", "sub_choice__tense_aspect": "past_simple"},
    )
    first = ex.run_item(ex.Runner(db, send, BIG), item(), "v3", TAX)
    assert first["decision"]["status"] == "classified"
    assert first["tags"] == ["tense_aspect.past_simple"] and len(send.calls) == 2
    again = ex.Runner(db, send, BIG)
    second = ex.run_item(again, item(), "v3", TAX)
    assert second["decision"] == first["decision"] and len(send.calls) == 2 and again.sent == 0
    # replaying the ledger directly is also free
    third = ex.Runner(db, send, BIG)
    third.ask(
        item_hash=SLAM.item_hash,
        protocol=p.PROTOCOL_V3,
        stage="domain",
        request=send.calls[0],
        classification_key=p.V3.key(SLAM.item_hash),
    )
    assert third.sent == 0 and third.replayed == 1 and len(send.calls) == 2
    row = lookup(db, SLAM.payload, SLAM.item_hash, p.V3)
    assert row is not None and row["status"] == "classified"
    assert json.loads(row["all_tags"]) == ["tense_aspect.past_simple"]
    assert ex.totals(db)["metered_nano_usd"] == 200 * p.PRICE_NANO_USD_PER_INPUT_TOKEN


def test_out_of_taxonomy_and_ambiguity_map_to_distinct_cache_states(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    out = Mock({"any_competency": 0.95})
    result = ex.run_item(ex.Runner(db, out, BIG), item(), "v3", TAX)
    assert result["decision"]["status"] == "out_of_taxonomy" and len(out.calls) == 1
    row = lookup(db, SLAM.payload, SLAM.item_hash, p.V3)
    assert row is not None and row["status"] == "abstained"
    assert row["error_code"] == "out_of_taxonomy:no_domain_applies" and row["all_tags"] == "[]"
    amb = Mock({"domain_applies__negation": 0.5}, {"domain_choice": "negation"})
    res2 = ex.run_item(
        ex.Runner(db, amb, BIG), ex.Item(STAPLE.item_hash, STAPLE.payload, "staple"), "v3", TAX
    )
    assert res2["decision"]["status"] == "ambiguous_requires_review"
    row2 = lookup(db, STAPLE.payload, STAPLE.item_hash, p.V3)
    assert row2 is not None and row2["status"] == "needs_review"


def test_versions_never_collide_and_old_protocols_are_untouched(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    keys = {v.key(SLAM.item_hash) for v in (jev.VERSIONS, v2.V2, p.V3, p.FLAT)}
    assert len(keys) == 4
    ex.run_item(ex.Runner(db, Mock(), BIG), item(), "flat", TAX)
    assert lookup(db, SLAM.payload, SLAM.item_hash, jev.VERSIONS) is None
    assert lookup(db, SLAM.payload, SLAM.item_hash, v2.V2) is None
    assert lookup(db, SLAM.payload, SLAM.item_hash, p.V3) is None
    assert lookup(db, SLAM.payload, SLAM.item_hash, p.FLAT) is not None


def test_baseline_protocols_run_through_the_same_ledger(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    send = Mock({jev.EVIDENCE: 0.9, "determination": 0.9})
    res = ex.run_item(ex.Runner(db, send, BIG), item(), "v1", TAX, old_taxonomy())
    assert (
        res["tags"] == ["determination"]
        and res["decision"]["offline_training_subject"] == "determination"
    )
    with pytest.raises(ValueError):
        ex.run_item(ex.Runner(db, send, BIG), item(), "v2", TAX)


def test_budget_is_enforced_before_any_send(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3", budget=1_000)
    send = Mock()
    with pytest.raises(ex.BudgetExhausted):
        ex.run_item(ex.Runner(db, send, 1_000), item(), "v3", TAX)
    assert send.calls == [] and ex.totals(db)["requests_total"] == 0


def test_spend_ceiling_stops_mid_run_without_exceeding_it(tmp_path: Path) -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    reserve = p.reserve_nano_usd(p.domain_request(state, TAX, SLAM.item_hash))
    db = setup(tmp_path / "c.sqlite3", budget=reserve + 10_000)
    send = Mock(
        {"domain_applies__tense_aspect": 0.95}, {"domain_choice": "tense_aspect"}, tokens=6000
    )
    with pytest.raises(ex.BudgetExhausted):  # stage 2 would exceed the ceiling
        ex.run_item(ex.Runner(db, send, reserve + 10_000), item(), "v3", TAX)
    assert len(send.calls) == 1
    assert ex.totals(db)["accounted_nano_usd"] <= reserve + 10_000


def test_provider_failure_is_never_retried(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    calls = []

    def broken(body: bytes) -> jev.Reply:
        calls.append(body)
        raise jev.ProviderFailure("http_500", "abc", "rid")

    with pytest.raises(ex.RunStopped):
        ex.run_item(ex.Runner(db, broken, BIG), item(), "v3", TAX)
    with pytest.raises(ex.RunStopped, match="failed"):
        ex.run_item(ex.Runner(db, broken, BIG), item(), "v3", TAX)
    assert len(calls) == 1 and ex.totals(db)["failed_requests"] == 1


def test_invalid_reply_and_reservation_overrun_stop_the_run(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")

    def invalid(body: bytes) -> jev.Reply:
        return jev.Reply(b'{"model": "jev-1.14.0", "answers": {}, "usage": {}}', None)

    with pytest.raises(ex.RunStopped):
        ex.run_item(ex.Runner(db, invalid, BIG), item(), "v3", TAX)
    db2 = setup(tmp_path / "d.sqlite3")
    with pytest.raises(ex.RunStopped, match="reservation_exceeded"):
        ex.run_item(ex.Runner(db2, Mock(tokens=65_000), BIG), item(), "v3", TAX)


def test_request_limit_supports_a_single_schema_probe(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    send = Mock({"domain_applies__tense_aspect": 0.95}, {"domain_choice": "tense_aspect"})
    with pytest.raises(ex.RunStopped, match="limit"):
        ex.run_item(ex.Runner(db, send, BIG, limit=1), item(), "v3", TAX)
    assert len(send.calls) == 1
    send2 = Mock({"domain_applies__tense_aspect": 0.95}, {"domain_choice": "tense_aspect"})
    ex.run_item(ex.Runner(db, send2, BIG), item(), "v3", TAX)  # resumes: stage 1 replayed
    assert len(send2.calls) == 1


def test_scope_is_bound_to_one_plan_and_budget(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    with pytest.raises(ValueError, match="bound"):
        ex.setup(db, "another-plan", BIG)
    with pytest.raises(ValueError, match="bound"):
        ex.setup(db, "fp", BIG + 1)


def test_cache_rejects_tags_outside_the_frozen_taxonomy(tmp_path: Path) -> None:
    db = setup(tmp_path / "c.sqlite3")
    with pytest.raises(ValueError):
        ex.persist(
            db,
            item(),
            "v3",
            "classified",
            ("invented.new_class",),
            None,
            {},
            TAX.subject_ids,
            p.MODEL,
            1,
        )
