"""C0.6.4 production-scale infrastructure tests (mocked outputs only; no real inference, no outcome access).

Covers the 18 mandatory cases of the scale specification plus protocol-fingerprint and materialisation invariants.
Tests needing restricted local artefacts skip when they are absent.
"""

import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import batching, inventory, materialize, monitoring, runner
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import protocol as proto
from buildarticle.data.c064.scale import store as st

HAVE_TAX = (c.V21_DIR / "taxonomy_manifest.json").exists()
HAVE_G31_CFG = (c.G31_CONFIG / "classification_protocol.json").exists()
HAVE_G1 = (c.G1_OUT / inventory.SLAM_INVENTORY).exists()
needs_tax = pytest.mark.skipif(not HAVE_TAX, reason="frozen taxonomy v2.1 not present")
needs_cfg = pytest.mark.skipif(not (HAVE_G31_CFG and HAVE_TAX), reason="frozen G3.1 config absent")
needs_g1 = pytest.mark.skipif(not HAVE_G1, reason="restricted G1 artefacts not present")

PREFLIGHT = {
    "records": {
        k: {
            "license_verification_status": "VERIFIED",
            "external_processing_status": "PROCESSING_PERMITTED",
        }
        for k in ("slam", "staple")
    }
}


def record_for(*phases: str) -> dict[str, Any]:
    doc = auth.template()
    for p in phases:
        corpus, flag = auth.PHASES[p]
        doc["records"][p].update(
            {flag: True, **dict.fromkeys(auth.ATTESTATIONS, True)}
            | {
                "provenance": {
                    "source": "test",
                    "statement": "explicit test confirmation",
                    "recorded_at": "t",
                }
            }
        )
    return doc


def ok_line(item: dict[str, str]) -> str:
    return json.dumps(
        {"item_id": item["item_id"], "status": "classified", "subjects": [
            {"subject_id": "tense_aspect.present_simple", "evidence": [{"text": "como"}]}
        ]}
    )  # fmt: skip


def none_line(item: dict[str, str]) -> str:
    return json.dumps({"item_id": item["item_id"], "status": "none", "subjects": []})


@dataclass
class Env:
    sup: runner.Supervisor
    store: st.ProductionStore
    units: dict[str, dict[str, str]]
    tax: dict[str, Any]
    root: Path
    identity: st.Identity
    budgets: dict[str, dict[str, int]]

    def keys(self) -> list[str]:
        return sorted(self.units)


def make_env(
    tmp_path: Path,
    n: int = 6,
    *,
    phase: str = "A1",
    record: dict[str, Any] | None = None,
    budgets: dict[str, int] | None = None,
    reserved: frozenset[str] = frozenset(),
    extra_units: int = 0,
) -> Env:
    tax = t21.load_frozen()
    ident = st.Identity(tx.taxonomy_sha256(tax), "pfp", "sfp", "haiku-alias-native-agent")
    b = budgets or {
        "primary_outputs": n,
        "monitoring_outputs": 0,
        "maximum_technical_retry_outputs": 4,
        "maximum_requested_outputs": n + 4,
    }
    allb = {
        "A1": b,
        "A2": {
            **b,
            "monitoring_outputs": 2,
            "maximum_requested_outputs": b["maximum_requested_outputs"] + 2,
        },
    }
    store = st.ProductionStore(tmp_path / "scale" / "store.sqlite", ident, allb)
    lang = "es" if phase == "A1" else "en"
    units = {
        f"k{i:03d}": {
            "prompt_key": f"k{i:03d}",
            "language": lang,
            "original_prompt": f"Yo como pan {i}",
        }
        for i in range(n + extra_units)
    }
    store.seed_units(
        phase,
        "primary",
        [{"prompt_key": k, "language": lang, "ordinal": i} for i, k in enumerate(sorted(units))],
    )
    sup = runner.Supervisor(
        phase, store, tax, units, run_root=tmp_path / "runs", manifest_fingerprint="mf",
        reserved=reserved, preflight=PREFLIGHT, record=record if record is not None else record_for(phase),
        checkpoint_dir=tmp_path / "cp",
    )  # fmt: skip
    return Env(sup, store, units, tax, tmp_path, ident, allb)


def classify_all(items: list[dict[str, str]]) -> list[str]:
    return [ok_line(i) for i in items]


def _record_and_empty(calls: list[int]) -> Callable[[list[dict[str, str]]], list[str]]:
    def classify(items: list[dict[str, str]]) -> list[str]:
        calls.append(len(items))
        return []

    return classify


# ------------------------------------------------------------------------------ 1 successful batch execution
@needs_tax
def test_successful_batch_execution_validates_and_caches(tmp_path: Path) -> None:
    e = make_env(tmp_path)
    res = e.sup.run_with_classifier(classify_all)
    assert [r["validated"] for r in res] == [6]
    s = e.store.summary("A1")
    assert (s["validated"], s["pending"], s["quarantined"], s["valid_classified"]) == (6, 0, 0, 6)
    assert e.store.reconcile("A1")["ok"]
    cp = json.loads((tmp_path / "cp" / "checkpoint_A1.json").read_text(encoding="utf-8"))
    assert cp["production_manifest_fingerprint"] == "mf" and len(cp["validated_prompt_keys"]) == 6
    assert not (tmp_path / "cp" / "checkpoint_A1.tmp").exists()


# ------------------------------------------------------------------------------ 2/3 partial failure, missing response
@needs_tax
def test_partial_batch_failure_retries_only_the_failed_items(tmp_path: Path) -> None:
    e = make_env(tmp_path)
    calls: list[int] = []

    def classify(items: list[dict[str, str]]) -> list[str]:
        calls.append(len(items))
        lines = [ok_line(i) for i in items]
        if len(calls) == 1:
            lines[0] = json.dumps(
                {"item_id": items[0]["item_id"], "status": "classified", "subjects": [], "foo": 1}
            )
            return lines[:-1]  # item 0 invalid_schema, last item missing
        return lines

    res = e.sup.run_with_classifier(classify)
    assert calls == [6, 2]  # the whole batch is NOT repeated: only the two failed items
    assert res[0]["validated"] == 4 and res[0]["failed"] == 2
    s = e.store.summary("A1")
    assert s["validated"] == 6 and s["usage"]["technical_retry_outputs"] == 2
    with e.store._raw() as cx:
        kinds = {r[0] for r in cx.execute("SELECT error_type FROM attempts WHERE outcome='failed'")}
    assert kinds == {"invalid_schema", "execution_failure"}  # both raw failures preserved


@needs_tax
def test_missing_response_is_an_execution_failure_never_none(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)
    e.sup.run_with_classifier(lambda items: [], max_batches=1)
    assert e.store.summary("A1")["valid_none"] == 0 and e.store.summary("A1")["validated"] == 0
    assert set(e.store.prompt_keys_in("A1", "primary", "PENDING")) == set(e.keys())
    with e.store._raw() as cx:
        assert {r[0] for r in cx.execute("SELECT error_type FROM units")} == {"execution_failure"}


# ------------------------------------------------------------------------------ 4/5/6 schema, evidence, duplicates
@needs_tax
def test_invalid_schema_and_invalid_evidence_are_typed(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)

    def classify(items: list[dict[str, str]]) -> list[str]:
        bad_schema = {
            "item_id": items[0]["item_id"],
            "status": "classified",
            "subjects": [{"subject_id": "nope.nope", "evidence": [{"text": "como"}]}],
        }
        bad_evidence = {
            "item_id": items[1]["item_id"],
            "status": "classified",
            "subjects": [
                {
                    "subject_id": "tense_aspect.present_simple",
                    "evidence": [{"text": "NOT IN PROMPT"}],
                }
            ],
        }
        return [json.dumps(bad_schema), json.dumps(bad_evidence)]

    e.sup.run_with_classifier(classify, max_batches=1)
    with e.store._raw() as cx:
        kinds = sorted(r[0] for r in cx.execute("SELECT error_type FROM units"))
    assert kinds == ["invalid_evidence", "invalid_schema"]


@needs_tax
def test_duplicate_subject_ids_are_canonicalised_and_flagged(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=1)

    def classify(items: list[dict[str, str]]) -> list[str]:
        subs = [
            {"subject_id": "tense_aspect.present_simple", "evidence": [{"text": "como"}]},
            {"subject_id": "tense_aspect.present_simple", "evidence": [{"text": "pan"}]},
        ]
        return [
            json.dumps({"item_id": items[0]["item_id"], "status": "classified", "subjects": subs})
        ]

    res = e.sup.run_with_classifier(classify)
    assert (
        res[0]["validated"] == 1 and res[0]["strict_valid"] == 0
    )  # strict and canonical validity differ
    rec = e.store.cache_get("k000")
    assert (
        rec is not None and len(rec["subjects"]) == 1 and len(rec["subjects"][0]["evidence"]) == 2
    )
    with e.store._raw() as cx:
        assert (
            cx.execute("SELECT validation_status FROM units")
            .fetchone()[0]
            .endswith("canonicalized")
        )


# ------------------------------------------------------------------------------ 7/8 cache key and taxonomy mismatch
@needs_tax
def test_cache_key_mismatch_and_tampering_are_refused(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)
    info = e.sup.prepare(e.keys())
    with e.store._tx() as cx:
        cx.execute("UPDATE units SET cache_key='deadbeef' WHERE prompt_key='k000'")
    with pytest.raises(st.IdentityMismatch):
        e.sup.ingest_lines(
            info["batch_id"],
            [
                ok_line(json.loads(x))
                for x in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
            ],
            observable_model="m",
            usage={},
        )
    e2 = make_env(tmp_path / "b", n=1)
    e2.sup.run_with_classifier(classify_all)
    with e2.store._tx() as cx:
        cx.execute("UPDATE cache SET output_fingerprint='0'*1")
    with pytest.raises(st.IdentityMismatch):
        e2.store.cache_get("k000")


@needs_tax
def test_taxonomy_mismatch_is_refused_everywhere(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=1)
    other = st.Identity(
        "0" * 64, e.identity.protocol_fingerprint, "sfp", e.identity.model_identifier
    )
    with pytest.raises(st.IdentityMismatch):
        st.ProductionStore(e.store.path, other, e.budgets)  # existing store has another taxonomy
    changed_tax = json.loads(json.dumps(e.tax))
    changed_tax["evidence_note"] = "tampered"
    assert tx.taxonomy_sha256(changed_tax) != e.identity.taxonomy_sha256
    with pytest.raises(st.IdentityMismatch):
        runner.Supervisor(
            "A1",
            e.store,
            changed_tax,
            e.units,
            run_root=tmp_path / "r2",
            manifest_fingerprint="m",
            preflight=PREFLIGHT,
            record=record_for("A1"),
        )
    info = e.sup.prepare(e.keys())
    plan = json.loads((info["dir"] / "plan.json").read_text(encoding="utf-8"))
    oid = next(iter(plan["item_map"]))
    attempt = plan["item_map"][oid]["attempt_id"]
    with pytest.raises(st.IdentityMismatch):
        e.store.complete(attempt, ok=True, strict_ok=True, kind=None, raw_output="x",
            record={"status": "none", "subjects": [], "taxonomy_sha256": "f" * 64})  # fmt: skip
    assert e.store.status_of("A1", "primary", "k000") == "INFLIGHT"  # nothing was committed


# ------------------------------------------------------------------------------ 9/10/11 interruption, atomicity, resume
@needs_tax
def test_interrupted_execution_is_uncertain_then_recovered_and_counted(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=3)
    e.sup.prepare(e.keys())  # claimed + materialised, then the process "dies" before ingestion
    assert e.store.summary("A1")["inflight"] == 3
    s2 = runner.Supervisor(
        "A1",
        e.store,
        e.tax,
        e.units,
        run_root=tmp_path / "runs",
        manifest_fingerprint="mf",
        preflight=PREFLIGHT,
        record=record_for("A1"),
        checkpoint_dir=tmp_path / "cp",
    )
    r = s2.resume()
    assert r["recovered_inflight"] == 3 and r["fresh_pending"] == 0 and r["retry_pending"] == 3
    assert (
        e.store.summary("A1")["usage"]["requested_outputs"] == 3
    )  # the uncertain attempt stays counted
    s2.run_with_classifier(classify_all)
    s = e.store.summary("A1")
    assert s["validated"] == 3 and s["usage"]["technical_retry_outputs"] == 3


@needs_tax
def test_atomic_commit_cache_conflict_leaves_ledger_untouched(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=1)
    info = e.sup.prepare(e.keys())
    key = e.identity.cache_key("k000")
    with e.store._tx() as cx:
        cx.execute(
            "INSERT INTO cache VALUES(?,?,?,?,?)",
            (key, json.dumps(e.identity.cache_identity("k000")), "{}", "other-fp", "t"),
        )
    lines = [
        ok_line(json.loads(x))
        for x in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    with pytest.raises(st.CacheConflict):
        e.sup.ingest_lines(info["batch_id"], lines, observable_model="m", usage={})
    assert e.store.status_of("A1", "primary", "k000") == "INFLIGHT"
    with e.store._raw() as cx:
        assert cx.execute("SELECT outcome FROM attempts").fetchone()[0] is None


@needs_tax
def test_idempotent_resume_never_reexecutes_validated_units(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=4)
    e.sup.run_with_classifier(classify_all)
    before = e.store.usage("A1")
    calls: list[int] = []
    again = e.sup.run_with_classifier(_record_and_empty(calls))
    assert again == [] and calls == [] and e.store.usage("A1") == before
    assert e.sup.resume()["validated"] == 4
    assert (
        e.store.seed_units(
            "A1", "primary", [{"prompt_key": "k000", "language": "es", "ordinal": 0}]
        )
        == 0
    )
    assert e.store.status_of("A1", "primary", "k000") == "VALIDATED"


# ------------------------------------------------------------------------------ 12 concurrent duplicate prevention
@needs_tax
def test_concurrent_claims_and_duplicate_completions_are_prevented(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=1)
    outcomes: list[str] = []
    barrier = threading.Barrier(6)

    def worker(i: int) -> None:
        barrier.wait()
        try:
            e.store.claim("A1", "primary", ["k000"], f"batch-{i}")
            outcomes.append("claimed")
        except st.NotClaimable:
            outcomes.append("refused")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("claimed") == 1 and outcomes.count("refused") == 5
    assert e.store.usage("A1")["requested_outputs"] == 1  # one requested output, not six
    with e.store._raw() as cx:
        att = cx.execute("SELECT attempt_id FROM attempts").fetchone()[0]
    rec = {
        "item_id": "x",
        "status": "none",
        "subjects": [],
        "taxonomy_sha256": e.identity.taxonomy_sha256,
    }
    e.store.complete(att, ok=True, strict_ok=True, kind=None, record=rec, raw_output="{}")
    with pytest.raises(st.DuplicateCompletion):
        e.store.complete(att, ok=True, strict_ok=True, kind=None, record=rec, raw_output="{}")
    assert (
        e.store.summary("A1")["validated"] == 1
        and e.store.reconcile("A1")["duplicate_records"] == 0
    )


# ------------------------------------------------------------------------------ 13 retry-budget exhaustion
@needs_tax
def test_retry_budget_exhaustion_stops_and_preserves_partial_work(tmp_path: Path) -> None:
    b = {
        "primary_outputs": 4,
        "monitoring_outputs": 0,
        "maximum_technical_retry_outputs": 1,
        "maximum_requested_outputs": 5,
    }
    e = make_env(tmp_path, n=4, budgets=b)

    def classify(items: list[dict[str, str]]) -> list[str]:
        return [ok_line(items[0])] if len(items) == 4 else []  # first batch: 1 valid, 3 missing

    e.sup.run_with_classifier(classify)
    s = e.store.summary("A1")
    assert (
        s["validated"] == 1 and s["pending"] == 3
    )  # 3 retries needed, only 1 allowed: nothing further runs
    assert s["usage"]["requested_outputs"] == 4 and s["usage"]["technical_retry_outputs"] == 0
    with pytest.raises(st.BudgetExhausted):
        e.sup.prepare(e.store.prompt_keys_in("A1", "primary", "PENDING"))
    e.sup.prepare(
        e.store.prompt_keys_in("A1", "primary", "PENDING")[:1]
    )  # exactly one retry still fits
    with pytest.raises(st.BudgetExhausted):
        e.sup.prepare(e.store.prompt_keys_in("A1", "primary", "PENDING")[:1])


# ------------------------------------------------------------------------------ 14 quarantine behaviour
@needs_tax
def test_two_failures_quarantine_and_never_become_none(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)
    e.sup.run_with_classifier(
        lambda items: [ok_line(items[0])] + [json.dumps({"item_id": items[1]["item_id"]})]
    )
    s = e.store.summary("A1")
    assert (s["validated"], s["quarantined"], s["pending"], s["valid_none"]) == (1, 1, 0, 0)
    with e.store._raw() as cx:
        n = cx.execute(
            "SELECT COUNT(*) FROM attempts WHERE outcome='failed' AND unit_id LIKE '%k001'"
        ).fetchone()[0]
    assert n == 2  # both failures preserved
    assert e.sup.resume()["quarantined"] == 1  # an ordinary resume leaves it alone
    with pytest.raises(st.NotClaimable):
        e.store.claim("A1", "primary", ["k001"], "again")


@needs_tax
def test_unsendable_inputs_are_quarantined_without_a_request(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)
    e.units["k000"]["original_prompt"] = "   "
    e.sup.run_with_classifier(classify_all)
    assert e.store.status_of("A1", "primary", "k000") == "QUARANTINED"
    with e.store._raw() as cx:
        assert (
            cx.execute("SELECT error_type FROM units WHERE prompt_key='k000'").fetchone()[0]
            == "missing_input"
        )
    assert e.store.usage("A1")["requested_outputs"] == 1


# ------------------------------------------------------------------------------ 15 independent corpus gates
@needs_tax
def test_corpus_gates_are_independent(tmp_path: Path) -> None:
    a1 = make_env(tmp_path / "x", n=2, phase="A1", record=record_for("A1"))
    a2_blocked = make_env(
        tmp_path / "y", n=2, phase="A2", record=record_for("A1")
    )  # only A1 confirmed
    assert auth.blockers("A1", preflight=PREFLIGHT, record=record_for("A1")) == []
    assert auth.blockers("A2", preflight=PREFLIGHT, record=record_for("A1")) != []
    a1.sup.prepare(a1.keys())  # A1 proceeds although A2 is not authorised
    with pytest.raises(PermissionError):
        a2_blocked.sup.prepare(a2_blocked.keys())
    only_a2 = record_for("A2")
    assert auth.blockers("A2", preflight=PREFLIGHT, record=only_a2) == []
    assert auth.blockers("A1", preflight=PREFLIGHT, record=only_a2) != []
    bad_license = {
        "records": {
            **PREFLIGHT["records"],
            "staple": {
                "license_verification_status": "VERIFIED",
                "external_processing_status": "PROCESSING_UNRESOLVED",
            },
        }
    }
    assert auth.blockers("A2", preflight=bad_license, record=only_a2) != []
    assert (
        auth.blockers("A1", preflight=bad_license, record=record_for("A1")) == []
    )  # A1 unaffected


# ------------------------------------------------------------------------------ 16 reserved-prompt exclusion
@needs_tax
def test_reserved_prompts_are_never_prepared(tmp_path: Path) -> None:
    with pytest.raises(runner.ReservedPromptError):
        make_env(tmp_path / "a", n=2, reserved=frozenset({"k001"}))
    e = make_env(tmp_path / "b", n=2, reserved=frozenset({"zz"}))
    e.units["zz"] = {"prompt_key": "zz", "language": "es", "original_prompt": "Reservado"}
    e.sup.units = {k: v for k, v in e.units.items() if k != "zz"}
    with pytest.raises(runner.ReservedPromptError):
        e.sup.prepare(["k000", "zz"])
    assert not (tmp_path / "b" / "runs").exists() or not list((tmp_path / "b" / "runs").iterdir())


@needs_g1
def test_real_a1_inventory_excludes_the_300_reserved_prompts() -> None:
    rows = inventory.slam_inventory()
    elig, reserved = inventory.split_slam(rows)
    keys = {u["prompt_key"] for u in inventory.phase_units("A1")}
    assert len(elig) == len(keys) == 5098 and len(reserved) == 300
    assert keys.isdisjoint(inventory.reserved_prompt_keys())


# ------------------------------------------------------------------------------ 17 unauthorised transmission prevention
@needs_tax
def test_unauthorised_phase_writes_no_corpus_text(tmp_path: Path) -> None:
    for rec in (None, auth.template(), record_for()):  # missing, unfilled, empty
        e = make_env(tmp_path / str(id(rec)), n=2, record={} if rec is None else rec)
        with pytest.raises(PermissionError):
            e.sup.prepare(e.keys())
        assert not (e.root / "runs").exists()
        assert e.store.usage("A1")["requested_outputs"] == 0
    partial = record_for("A1")
    partial["records"]["A1"]["external_processing_conditions_verified"] = None
    assert any(
        "external_processing" in b for b in auth.blockers("A1", preflight=PREFLIGHT, record=partial)
    )
    noprov = record_for("A1")
    noprov["records"]["A1"]["provenance"] = None
    assert any("provenance" in b for b in auth.blockers("A1", preflight=PREFLIGHT, record=noprov))
    assert (
        auth.blockers("B", preflight=PREFLIGHT, record=record_for("A1", "A2")) != []
    )  # phase B is always refused
    assert auth.template()["status"] == "NOT_RECORDED"
    assert all(
        v is None
        for p in auth.template()["records"].values()
        for k, v in p.items()
        if k not in ("corpus",)
    )


def test_authorisation_record_requires_provenance_and_never_defaults_true(tmp_path: Path) -> None:
    path = tmp_path / "rec.json"
    doc = auth.ensure_template(path)
    assert doc["records"]["A1"]["authorize_A1_SLAM"] is None
    with pytest.raises(ValueError):
        auth.record_confirmation(
            "A1",
            authorize=True,
            noncommercial_academic_purpose=True,
            required_attribution_preserved=True,
            external_processing_conditions_verified=True,
            source="",
            statement="",
            recorded_at="t",
            path=path,
        )
    with pytest.raises(ValueError):
        auth.record_confirmation(
            "B",
            authorize=True,
            noncommercial_academic_purpose=True,
            required_attribution_preserved=True,
            external_processing_conditions_verified=True,
            source="s",
            statement="q",
            recorded_at="t",
            path=path,
        )
    assert (
        auth.ensure_template(path)["records"]["A1"]["authorize_A1_SLAM"] is None
    )  # never overwritten/filled implicitly


# ------------------------------------------------------------------------------ 18 no outcome access
def test_scale_package_never_references_outcome_artefacts_or_target_fields() -> None:
    src = Path(c.ROOT / "src/buildarticle/data/c064/scale")
    forbidden = re.compile(
        r"slam_train_outcomes|outcomes/|exercise_outcome|error_rate|reference_answer|accepted_translations\"\]|student_answer"
    )
    for p in src.glob("*.py"):
        text = p.read_text(encoding="utf-8")
        if p.name == "independent_recompute.py":
            # it only counts the accepted translations of the bank (len), as the specification asks for reconciliation
            assert 'len(d["accepted_translations"])' in text
            assert not re.search(
                r"slam_train_outcomes|outcomes/", text.replace("never opens the outcomes file", "")
            )
            continue
        if p.name == "inventory.py":
            text = text.replace("no outcome file is opened", "")
        assert not forbidden.search(text.replace("accepted_translation_total", "")), p.name


@needs_tax
def test_classifier_input_has_exactly_the_three_contract_fields(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=2)
    info = e.sup.prepare(e.keys())
    for ln in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines():
        assert set(json.loads(ln)) == {"item_id", "prompt_language", "original_prompt"}
    assert not re.search(
        r"k00\d", (info["dir"] / "input.jsonl").read_text(encoding="utf-8")
    )  # no prompt_key leaks


@needs_g1
def test_exposure_reads_events_but_never_opens_the_outcomes_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import gzip as gz

    opened: list[str] = []
    real = gz.open

    def spy(path: Any, *a: Any, **k: Any) -> Any:
        opened.append(str(path))
        return real(path, *a, **k)

    monkeypatch.setattr(gz, "open", spy)
    exposure = inventory.slam_train_exposure()
    assert exposure["events"] == 535638 and exposure["students"] == 1815
    assert opened and not any("outcome" in p for p in opened)


# ------------------------------------------------------------------------------ protocol / identity invariants
@needs_cfg
def test_production_protocol_has_a_new_fingerprint_with_unchanged_semantics() -> None:
    doc = proto.production_document(5098, 5000)
    checks = proto.verify_unchanged_components(doc)
    assert all(checks.values()), checks
    assert doc["production_protocol_fingerprint"] != c.G31_PROTOCOL_SHA256
    assert doc["derived_from"]["classification_protocol_sha256"] == c.G31_PROTOCOL_SHA256
    assert doc["relationship_to_g31_protocol"]["same_fingerprint"] is False
    b = doc["execution_budgets"]
    assert (b["A1"]["maximum_requested_outputs"], b["A2"]["maximum_requested_outputs"]) == (
        5353,
        5275,
    )
    assert b["combined"]["absolute_maximum_requested_outputs"] == 10628
    assert b["combined"]["maximum_technical_retries"] == 505
    assert doc == proto.production_document(5098, 5000)  # deterministic


@needs_cfg
def test_semantic_contract_changes_when_a_label_affecting_component_changes() -> None:
    g31 = proto.load_g31_protocol()
    a = proto.semantic_contract(g31)
    budgets_only = json.loads(json.dumps(g31))
    budgets_only["retry_policy"]["maximum_retry_outputs"] = 999
    budgets_only["cache"] = {"production_cache_state": "x"}
    assert proto.semantic_contract(budgets_only) == a  # budgets are not semantics
    changed = json.loads(json.dumps(g31))
    changed["prompt_sha256"] = "0" * 64
    assert proto.semantic_contract(changed) != a


@needs_cfg
def test_instructions_are_byte_identical_to_the_validated_g31_instructions() -> None:
    from buildarticle.data.c064.g31 import runs as r31

    tax = t21.load_frozen()
    for lang in ("es", "en"):
        assert runner.instructions_text(lang, tax) == r31.instructions_text(lang, tax)


@needs_tax
def test_cache_identity_changes_with_every_identity_field(tmp_path: Path) -> None:
    base = st.Identity("a" * 64, "p", "s", "m")
    keys = {
        base.cache_key("pk"),
        st.Identity("b" * 64, "p", "s", "m").cache_key("pk"),
        st.Identity("a" * 64, "q", "s", "m").cache_key("pk"),
        st.Identity("a" * 64, "p", "t", "m").cache_key("pk"),
        st.Identity("a" * 64, "p", "s", "n").cache_key("pk"),
        base.cache_key("pk2"),
    }
    assert len(keys) == 6
    with pytest.raises(ValueError):
        st.ProductionStore(
            tmp_path / "label_cache" / "x.sqlite", base, {}
        )  # historical cache locations are protected


def test_batching_is_deterministic_language_homogeneous_and_stable() -> None:
    keys = [f"k{i}" for i in range(60)]
    lang = {k: ("es" if i < 40 else "en") for i, k in enumerate(keys)}
    a = batching.plan_batches("A1", keys, lang)
    b = batching.plan_batches("A1", list(reversed(keys)), lang)
    assert a == b
    assert all(len({lang[k] for k in x["members"]}) == 1 and len(x["members"]) <= 25 for x in a)
    assert sum(len(x["members"]) for x in a) == 60 and len({x["batch_id"] for x in a}) == len(a)
    head = batching.plan_batches("A2", keys[:40], lang, first_batch=keys[:25])
    assert head[0]["members"] == keys[:25] and len(head) == 2


# ------------------------------------------------------------------------------ halt, monitoring
@needs_tax
def test_rolling_validity_halt_uses_item_level_denominators_and_blocks_further_claims(
    tmp_path: Path,
) -> None:
    e = make_env(
        tmp_path,
        n=20,
        budgets={
            "primary_outputs": 20,
            "monitoring_outputs": 0,
            "maximum_technical_retry_outputs": 20,
            "maximum_requested_outputs": 40,
        },
    )
    keys = e.keys()
    halt = None
    for i in range(10):
        info = e.sup.prepare(keys[2 * i : 2 * i + 2])
        items = [
            json.loads(x)
            for x in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        res = e.sup.ingest_lines(
            info["batch_id"],
            [ok_line(items[0]), json.dumps({"item_id": items[1]["item_id"], "x": 1})],
            observable_model="m",
            usage={},
        )
        halt = res["halt"]
    rv = e.store.rolling_validity("A1")
    assert (
        (rv["items"], rv["strict_valid_items"]) == (20, 10) and halt is not None and "10/20" in halt
    )
    assert e.store.halted("A1") is not None
    with pytest.raises(st.Halted):
        e.sup.prepare(["k000"])
    assert e.store.summary("A1")["validated"] == 10  # completed work preserved


@needs_tax
def test_monitoring_pass_two_waits_for_pass_one_and_never_touches_the_cache(tmp_path: Path) -> None:
    e = make_env(tmp_path, n=3, phase="A2", record=record_for("A2"))
    sample = e.keys()[:2]
    e.store.seed_units(
        "A2",
        "monitor",
        [{"prompt_key": k, "language": "en", "ordinal": i} for i, k in enumerate(sample)],
    )
    for k in sample:
        e.units[k]["original_prompt"] = "I eat bread"
    with pytest.raises(st.NotClaimable):
        e.sup.prepare(sample, pass_kind="monitor")  # pass 1 not finished
    e.sup.run_with_classifier(lambda items: [none_line(i) for i in items])
    before = e.store.reconcile("A2")
    info = e.sup.prepare(sample, pass_kind="monitor")
    e.sup.ingest_lines(
        info["batch_id"],
        [
            none_line(json.loads(x))
            for x in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
        ],
        observable_model="m",
        usage={},
    )
    with e.store._raw() as cx:
        assert (
            cx.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 3
        )  # only the three primary entries
    assert e.store.reconcile("A2")["ok"] and before["ok"]
    assert e.store.usage("A2")["monitoring_first_attempts"] == 2
    assert opaque_ids_differ(e, sample)


def opaque_ids_differ(e: Env, sample: list[str]) -> bool:
    return runner.opaque_id("A2-pri-x", sample[0]) != runner.opaque_id("A2-mon-x", sample[0])


def rec(*subjects: str) -> dict[str, Any]:
    return {
        "status": "classified" if subjects else "none",
        "subjects": [{"subject_id": s, "evidence": []} for s in subjects],
    }


def test_monitoring_criteria_and_review_gate() -> None:
    sample = [f"k{i}" for i in range(25)]
    primary = {k: rec("a", "b") for k in sample}
    monitor = dict(primary)
    ok = monitoring.evaluate(
        primary, monitor, sample, frozenset({"a", "b"}), review_defect_free=True
    )
    assert ok["verdict"] == "PASS" and ok["exact_agreement"] == 25 and ok["mean_jaccard"] == 1.0
    assert (
        monitoring.evaluate(
            primary, monitor, sample, frozenset({"a", "b"}), review_defect_free=None
        )["verdict"]
        == "FAIL"
    )
    assert (
        monitoring.evaluate(primary, monitor, sample, frozenset({"a"}), review_defect_free=True)[
            "verdict"
        ]
        == "FAIL"
    )  # inapplicable subject
    drift = {**monitor, **{k: rec("a") for k in sample[:7]}}  # 7 disagreements -> 18 exact < 19
    assert (
        monitoring.evaluate(primary, drift, sample, frozenset({"a", "b"}), review_defect_free=True)[
            "exact_agreement"
        ]
        == 18
    )
    assert (
        monitoring.evaluate(primary, drift, sample, frozenset({"a", "b"}), review_defect_free=True)[
            "verdict"
        ]
        == "FAIL"
    )
    assert monitoring.jaccard(frozenset(), frozenset()) == 1.0
    assert (
        monitoring.evaluate(
            {k: primary[k] for k in sample[:24]},
            monitor,
            sample,
            frozenset({"a", "b"}),
            review_defect_free=True,
        )["verdict"]
        == "FAIL"
    )


def test_monitor_sample_is_deterministic_and_from_provider_training_only() -> None:
    units = [
        {"prompt_key": f"k{i}", "provider_partition": "train" if i % 5 else "dev"}
        for i in range(200)
    ]
    s1 = monitoring.select_sample(units)
    assert s1 == monitoring.select_sample(list(reversed(units))) and len(s1) == 25
    assert all(units[int(k[1:])]["provider_partition"] == "train" for k in s1)


# ------------------------------------------------------------------------------ offline reproduction
def test_offline_reproduction_accepts_a_consistent_bundle_and_rejects_a_forged_authorisation(
    tmp_path: Path,
) -> None:
    import hashlib
    import subprocess
    import sys

    prot = {
        "semantic_contract": {"x": 1},
        "derived_from": {"classification_protocol_sha256": "g31"},
        "execution_budgets": {
            "A1": {
                "primary_outputs": 40,
                "maximum_technical_retry_outputs": 2,
                "maximum_requested_outputs": 42,
            },
            "A2": {
                "primary_outputs": 20,
                "maximum_technical_retry_outputs": 1,
                "maximum_requested_outputs": 46,
            },
            "combined": {"absolute_maximum_requested_outputs": 88},
        },
    }
    prot["semantic_contract_sha256"] = hashlib.sha256(
        json.dumps(prot["semantic_contract"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    body = json.dumps(prot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    prot["production_protocol_fingerprint"] = hashlib.sha256(body.encode()).hexdigest()
    sem = {
        "production_protocol_fingerprint": prot["production_protocol_fingerprint"],
        "phase_A1_inventory": {"unique_training_present_prompts": 40},
        "phase_A2_inventory": {"unique_prompts": 20},
    }
    manifest = {
        "production_manifest_fingerprint": hashlib.sha256(
            json.dumps(sem, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "semantic": sem,
    }

    def build(forge: bool, name: str = "") -> Path:
        root = tmp_path / (name or ("forged" if forge else "ok"))
        (root / "audit").mkdir(parents=True)
        (root / "authorization").mkdir()
        (root / "execution").mkdir()
        (root / "code").mkdir()
        (root / "code" / "reproduce_offline.py").write_bytes(
            (c.ROOT / "src/buildarticle/data/c064/scale/reproduce_offline.py").read_bytes()
        )
        files: dict[str, str] = {
            "audit/production_protocol.json": json.dumps(prot),
            "production_manifest.json": json.dumps(manifest),
            "authorization/phase_authorization.json": json.dumps({"record": auth.template()}),
            "audit/final_qa_verdict.json": json.dumps(
                {
                    "phase_status": {
                        "A1": "COMPLETE" if forge else "NOT_AUTHORIZED",
                        "A2": "NOT_AUTHORIZED",
                        "B": "DEFERRED",
                    },
                    "requested_outputs": {"A1": 3 if forge else 0, "A2": 0},
                }
            ),
            "audit/protected_artifact_checksums.json": json.dumps({"changed": [], "removed": []}),
            "audit/independent_recomputation.csv": "metric,reported,independently_recomputed,match\nx,1,1,True\n",
            "execution/batch_statistics.csv": "phase,pass_kind,ordinal,batch_id,language,size,status\n"
            + "".join(f"A1,primary,{i},b{i},es,{s},NOT_EXECUTED\n" for i, s in enumerate((25, 15)))
            + "".join(f"A2,primary,{i},c{i},en,{s},NOT_EXECUTED\n" for i, s in enumerate((20,))),
        }
        for name, text in files.items():
            (root / name).write_text(text, encoding="utf-8")
        shas = {
            n: hashlib.sha256((root / n).read_bytes()).hexdigest()
            for n in [*files, "code/reproduce_offline.py"]
        }
        (root / "manifest.json").write_text(json.dumps({"member_sha256": shas}), encoding="utf-8")
        return root

    ok = subprocess.run(
        [sys.executable, "-I", str(build(False) / "code/reproduce_offline.py")],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0 and "RESULT: OK" in ok.stdout, ok.stdout + ok.stderr
    leaky = build(False, "leaky")
    (leaky / "execution" / "leak.json").write_text(
        '{"original_prompt": "Yo como pan"}', encoding="utf-8"
    )
    manifest_path = leaky / "manifest.json"
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    man["member_sha256"]["execution/leak.json"] = hashlib.sha256(
        (leaky / "execution" / "leak.json").read_bytes()
    ).hexdigest()
    manifest_path.write_text(json.dumps(man), encoding="utf-8")
    lk = subprocess.run(
        [sys.executable, "-I", str(leaky / "code/reproduce_offline.py")],
        capture_output=True,
        text=True,
    )
    assert lk.returncode == 1 and "restricted prompt field" in lk.stdout
    bad = subprocess.run(
        [sys.executable, "-I", str(build(True) / "code/reproduce_offline.py")],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1 and "without a recorded researcher confirmation" in bad.stdout


# ------------------------------------------------------------------------------ materialisation
@needs_tax
def test_materialisation_keeps_none_distinct_from_missing_and_never_duplicates_events() -> None:
    tax = t21.load_frozen()
    records = {"p1": rec("a", "b"), "p2": rec(), "p3": rec("a")}
    items = {"i1": "p1", "i2": "p1", "i3": "p2", "i4": "p3", "i5": "p9"}  # p9: no annotation
    rows = {r["canonical_item_hash"]: r for r in materialize.item_subject_rows(items, records)}
    assert rows["i3"]["annotation_status"] == "none" and rows["i3"]["all_tags"] == []
    assert rows["i5"]["annotation_status"] == "missing"  # missing is never none
    assert (
        rows["i1"]["all_tags"] == rows["i2"]["all_tags"] == ["a", "b"]
    )  # items share the prompt's annotation
    freq = {
        r["subject_id"]: r
        for r in materialize.subject_frequencies(
            ["a", "b"],
            records,
            items,
            {"p1": 10, "p2": 5, "p3": 7},
            {"p1": {"s1", "s2"}, "p2": {"s1"}, "p3": {"s2", "s3"}},
        )
    }
    assert (
        freq["a"]["prompts"],
        freq["a"]["exercises"],
        freq["a"]["events"],
        freq["a"]["students"],
    ) == (2, 3, 17, 3)
    assert (
        freq["b"]["prompts"],
        freq["b"]["exercises"],
        freq["b"]["events"],
        freq["b"]["students"],
    ) == (1, 2, 10, 2)
    d = materialize.label_density(records)
    assert d["valid_none"] == 1 and d["max"] == 2 and d["min"] == 0 and d["mean"] == 1.0
    co = materialize.cooccurrence(["a", "b"], records, {"p1": 10, "p2": 5, "p3": 7})
    assert (
        co[0]["cooccurrence_prompts"] == 1
        and co[0]["jaccard"] == 0.5
        and co[0]["p_b_given_a"] == 0.5
    )
    assert len(
        materialize.shared_candidate_ids(tax)
    ) == 32 and "noun_phrase.attributive_adjective" not in materialize.shared_candidate_ids(tax)
    assert len(tx.all_subjects(tax)) == 38


# ------------------------------------------------------------------------------ post-execution analysis
def test_exposure_coverage_counts_quarantined_prompts_as_uncovered_and_weights_density() -> None:
    from buildarticle.data.c064.scale import analysis

    records = {"p1": rec("a", "b"), "p2": rec()}  # p3 quarantined: no record
    items = {"i1": "p1", "i2": "p1", "i3": "p2", "i4": "p3"}
    cov = analysis.coverage(
        records, items, {"p1": 6, "p2": 3, "p3": 1}, {"p1": {"s1"}, "p2": {"s2"}, "p3": {"s3"}}
    )
    assert (
        cov["exercises_with_validated_annotation"] == 3 and cov["exercises_without_annotation"] == 1
    )
    assert (cov["events"], cov["events_covered"], cov["events_uncovered"]) == (10, 9, 1)
    assert (cov["students"], cov["students_with_any_covered_event"]) == (3, 2)
    assert analysis.weighted_density(records, {"p1": 2, "p2": 1}) == 4 / 3
    assert analysis.weighted_density({}, {}) is None


def test_offline_reproduction_flags_evidence_spans_and_identifier_columns(tmp_path: Path) -> None:
    from buildarticle.data.c064.scale import reproduce_offline as ro

    files = {
        "analysis/ok.csv": "subject_id,prompts\na,1\n",
        "analysis/ok.json": '{"evidence_policy": "none", "evidence": {}}',
        "analysis/ev.json": '{"evidence": {"s": "como pan"}}',
        "analysis/ev2.json": '{"evidence": "como pan"}',
        "analysis/ids.csv": "student_id,n\nx,1\n",
        "code/impl.py": '{"evidence": "allowed in code"}',
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    found = ro.restricted_findings(tmp_path, files)
    assert any("ev.json" in f for f in found) and any("ev2.json" in f for f in found)
    assert any("ids.csv" in f for f in found)
    assert not any(n in f for f in found for n in ("ok.csv", "ok.json", "impl.py"))
