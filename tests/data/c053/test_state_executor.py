"""V4 request control, disabled-by-default paid path, budget guard, cache isolation and replay."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c053 import executor as ex
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.c053 import state as st
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item
from buildarticle.data.identity.mapping import insert_item
from buildarticle.data.label_cache import lookup
from tests.data.c052.builders import open_db, reply, taxonomy

TAX = taxonomy()
BIG = 250_000_000
ITEM = canonicalize_item(
    Evidence(
        "es",
        "en",
        "reverse_translate",
        "¿Dónde estás?",
        ("Where", "are", "you"),
        "ordered_reference_tokens",
    )
)


def v4_state(pipes: lg.Pipelines) -> dict[str, Any]:
    segs = lg.segments_for(ITEM.payload, "slam")
    rows = lg.analyze(pipes, [(ITEM.item_hash, s) for s in segs])
    analyses = {a["text_role"]: a for a, _ in rows}
    return st.build_state(ITEM.payload, "slam", analyses, pipes.fingerprint())


def make_db(path: Path) -> sqlite3.Connection:
    db = open_db(path)
    with db:
        insert_item(db, ITEM)
    ex.setup(db)
    ex.bind_scope(db, "plan-fp", BIG)
    return db


class Mock:
    def __init__(
        self,
        noul: dict[str, float] | None = None,
        choice: dict[str, str] | None = None,
        tokens: int = 100,
    ) -> None:
        self.calls: list[bytes] = []
        self.noul, self.choice, self.tokens = noul or {}, choice or {}, tokens

    def __call__(self, body: bytes) -> jev.Reply:
        self.calls.append(body)
        return reply(body, self.noul, self.choice, tokens=self.tokens)


GOOD = (
    {"domain_applies__questions": 0.95, "sub_applies__questions.wh_questions": 0.9},
    {"domain_choice": "questions", "sub_choice__questions": "wh_questions"},
)


def item(pipes: lg.Pipelines) -> ex.Item:
    return ex.Item(ITEM.item_hash, ITEM.payload, v4_state(pipes))


# ----------------------------------------------------------------------------- request control


def test_v4_differs_from_v3_only_by_the_new_state_field(pipes: lg.Pipelines) -> None:
    state = v4_state(pipes)
    assert list(state)[-1] == st.NEW_FIELD
    assert st.v3_view(state) == p.evidence_state(ITEM.payload, "slam")
    v3 = p.domain_request(st.v3_view(state), TAX, ITEM.item_hash)
    v4 = st.domain_request(state, TAX, ITEM.item_hash)
    st.assert_controlled(v3, v4)
    assert json.loads(v3)["questions"] == json.loads(v4)["questions"]
    assert list(json.loads(v3)["questions"]["domain_choice"]["criteria"]) == list(
        json.loads(v4)["questions"]["domain_choice"]["criteria"]
    )  # same option permutation (position bias control)
    assert set(json.loads(v4)) == {"model", "state", "questions"}  # no `context` field
    domains = [TAX.domains_for("en")[0].domain_id, TAX.domains_for("en")[1].domain_id]
    st.assert_controlled(
        p.subdomain_request(st.v3_view(state), TAX, ITEM.item_hash, domains),
        st.subdomain_request(state, TAX, ITEM.item_hash, domains),
    )


def test_control_check_detects_any_drift(pipes: lg.Pipelines) -> None:
    state = v4_state(pipes)
    v3 = p.domain_request(st.v3_view(state), TAX, ITEM.item_hash)
    v4 = json.loads(st.domain_request(state, TAX, ITEM.item_hash))
    reordered = json.loads(json.dumps(v4))
    keys = list(reordered["questions"])
    reordered["questions"] = {k: reordered["questions"][k] for k in reversed(keys)}
    edited = json.loads(json.dumps(v4))
    edited["questions"]["any_competency"]["instructions"] += " Please also use the analysis."
    changed_evidence = json.loads(json.dumps(v4))
    changed_evidence["state"]["prompt"] = "otro"
    no_field = json.loads(v3)
    extra = json.loads(json.dumps(v4))
    extra["context"] = "taxonomy"
    for broken in (reordered, edited, changed_evidence, no_field, extra):
        with pytest.raises(ValueError):
            st.assert_controlled(v3, json.dumps(broken, ensure_ascii=False).encode())


def test_no_outcome_identity_or_history_in_the_state(pipes: lg.Pipelines) -> None:
    state = v4_state(pipes)
    assert st.leaks(state) == []
    dirty = {**state, "student_id": "s1", "task": {**state["task"], "y_error": 1}}
    assert {leak.split("/")[-1] for leak in st.leaks(dirty)} == {"student_id", "y_error"}
    blob = json.dumps(state)
    assert "student" not in blob.lower() and "outcome" not in blob.lower()


def test_versions_embed_the_pipeline_and_never_collide_with_v3() -> None:
    a, b = st.versions("a" * 64), st.versions("b" * 64)
    assert a.key(ITEM.item_hash) != b.key(ITEM.item_hash) != p.V3.key(ITEM.item_hash)
    assert a.protocol.startswith(st.PROTOCOL_V4) and a.taxonomy == p.V3.taxonomy


# ------------------------------------------------------------------------------ paid path guard


def test_paid_calls_are_disabled_by_default(tmp_path: Path, pipes: lg.Pipelines) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    send = Mock(*GOOD)
    with pytest.raises(ex.PaidCallsDisabled):
        ex.run_item(ex.Runner(db, send, BIG), item(pipes), TAX, pipes.fingerprint())
    assert send.calls == [] and ex.totals(db)["requests_total"] == 0


def test_hierarchical_flow_replays_without_new_requests_and_isolates_v3(
    tmp_path: Path, pipes: lg.Pipelines
) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    fp = pipes.fingerprint()
    send = Mock(*GOOD)
    first = ex.run_item(ex.Runner(db, send, BIG, paid_calls_enabled=True), item(pipes), TAX, fp)
    assert first["decision"]["status"] == "classified" and first["tags"] == [
        "questions.wh_questions"
    ]
    assert len(send.calls) == 2
    again = ex.Runner(db, send, BIG)  # NOT enabled: replay must not need authorization
    second = ex.run_item(again, item(pipes), TAX, fp)
    assert second["decision"] == first["decision"] and again.sent == 0 and len(send.calls) == 2
    row = lookup(db, ITEM.payload, ITEM.item_hash, st.versions(fp))
    assert row is not None and row["status"] == "classified"
    assert json.loads(row["all_tags"]) == ["questions.wh_questions"]
    assert lookup(db, ITEM.payload, ITEM.item_hash, p.V3) is None  # V3 cache untouched
    assert ex.totals(db)["metered_nano_usd"] == 200 * p.PRICE_NANO_USD_PER_INPUT_TOKEN
    # a different analysis stack is a different cache identity (old entry kept)
    other = ex.run_item(
        ex.Runner(db, Mock(*GOOD), BIG, paid_calls_enabled=True), item(pipes), TAX, "f" * 64
    )
    assert other["classification_key"] != first["classification_key"]
    assert ex.result_row(db, ITEM.item_hash, fp) is not None


def test_out_of_taxonomy_and_ambiguity_keep_distinct_states(
    tmp_path: Path, pipes: lg.Pipelines
) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    fp = pipes.fingerprint()
    res = ex.run_item(
        ex.Runner(db, Mock({"any_competency": 0.95}), BIG, paid_calls_enabled=True),
        item(pipes),
        TAX,
        fp,
    )
    assert res["decision"]["status"] == "out_of_taxonomy"
    row = lookup(db, ITEM.payload, ITEM.item_hash, st.versions(fp))
    assert row is not None and row["status"] == "abstained" and row["all_tags"] == "[]"


def test_budget_is_enforced_before_any_send(tmp_path: Path, pipes: lg.Pipelines) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    send = Mock()
    with pytest.raises(ex.BudgetExhausted):
        ex.run_item(
            ex.Runner(db, send, 1_000, paid_calls_enabled=True),
            item(pipes),
            TAX,
            pipes.fingerprint(),
        )
    assert send.calls == [] and ex.totals(db)["requests_total"] == 0


def test_provider_failure_is_never_retried_and_blocks_resume(
    tmp_path: Path, pipes: lg.Pipelines
) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    calls: list[bytes] = []

    def broken(body: bytes) -> jev.Reply:
        calls.append(body)
        raise jev.ProviderFailure("http_500", "abc", "rid")

    fp = pipes.fingerprint()
    with pytest.raises(ex.RunStopped):
        ex.run_item(ex.Runner(db, broken, BIG, paid_calls_enabled=True), item(pipes), TAX, fp)
    with pytest.raises(ex.RunStopped, match="failed"):
        ex.run_item(ex.Runner(db, broken, BIG, paid_calls_enabled=True), item(pipes), TAX, fp)
    assert len(calls) == 1 and ex.totals(db)["failed_requests"] == 1


def test_reservation_overrun_and_request_limit(tmp_path: Path, pipes: lg.Pipelines) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    with pytest.raises(ex.RunStopped, match="reservation_exceeded"):
        ex.run_item(
            ex.Runner(db, Mock(tokens=65_000), BIG, paid_calls_enabled=True),
            item(pipes),
            TAX,
            pipes.fingerprint(),
        )
    db2 = make_db(tmp_path / "d.sqlite3")
    send = Mock(*GOOD)
    with pytest.raises(ex.RunStopped, match="limit"):
        ex.run_item(
            ex.Runner(db2, send, BIG, paid_calls_enabled=True, limit=1),
            item(pipes),
            TAX,
            pipes.fingerprint(),
        )
    assert len(send.calls) == 1


def test_scope_is_bound_to_one_plan_and_budget(tmp_path: Path) -> None:
    db = open_db(tmp_path / "c.sqlite3")
    ex.setup(db)
    ex.bind_scope(db, "fp", BIG)
    with pytest.raises(ValueError, match="bound"):
        ex.bind_scope(db, "another", BIG)
    with pytest.raises(ValueError, match="bound"):
        ex.bind_scope(db, "fp", BIG + 1)


def test_c052_ledger_is_not_used_or_created(tmp_path: Path, pipes: lg.Pipelines) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    names = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    assert {"c053_requests", "c053_results", "c053_scope", "c053_spacy_analysis"} <= names
    assert not any(n.startswith("c052_") for n in names)


def test_analysis_cache_is_insert_once_and_skips_failed_analyses(
    tmp_path: Path, pipes: lg.Pipelines
) -> None:
    db = make_db(tmp_path / "c.sqlite3")
    segs = lg.segments_for(ITEM.payload, "slam")
    analysis = lg.analyze(pipes, [(ITEM.item_hash, segs[0])])[0][0]
    assert ex.store_analysis(db, analysis) is True
    mutated = {**analysis, "analysis_status": "failed_empty_text", "analysis_sha256": "x"}
    assert ex.store_analysis(db, mutated) is False  # never overwritten
    assert ex.load_analysis(db, analysis["analysis_key"]) == analysis
    failed = lg.analyze(lg.Pipelines({}, {"es": "gone"}), [(ITEM.item_hash, segs[0])])[0][0]
    assert (
        ex.store_analysis(db, failed) is False
        and db.execute("select count(*) from c053_spacy_analysis").fetchone()[0] == 1
    )
