"""G4 annotation closure: deterministic evidence recovery, targeted re-inference, versioned revisions (mocked; no model).

Every store here is a temporary production store; quarantines are produced by the real supervisor with a scripted
classifier, then recovered by ``recovery.G4``. Nothing touches the restricted production data.
"""

import json
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import analysis, recovery, runner
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import store as st

HAVE_TAX = (c.V21_DIR / "taxonomy_manifest.json").exists()
needs_tax = pytest.mark.skipif(not HAVE_TAX, reason="frozen taxonomy v2.1 not present")
PREFLIGHT = {
    "records": {
        k: {
            "license_verification_status": "VERIFIED",
            "external_processing_status": "PROCESSING_PERMITTED",
        }
        for k in ("slam", "staple")
    }
}
PROMPTS = {
    "q1": "how long has she been an actress?",
    "q2": "where are they going now?",
    "q3": "why is the table painted in red?",
    "q4": "she is here.",
}


def _record(phase: str) -> dict[str, Any]:
    from buildarticle.data.c064.scale import authorisation as auth

    doc: dict[str, Any] = auth.template()
    _, flag = auth.PHASES[phase]
    doc["records"][phase].update(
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


BAD: dict[str, list[dict[str, Any]]] = {
    "q1": [{"subject_id": "tense_aspect.present_perfect", "evidence": [{"text": "has been"}]},
           {"subject_id": "pronouns.subject_pronouns", "evidence": [{"text": "she"}]}],
    "q2": [{"subject_id": "future_reference", "evidence": [{"text": "are going"}]}],
    "q3": [{"subject_id": "clause_structure.passive_voice", "evidence": [{"text": "is painted"}]}],
}  # fmt: skip


def _classifier(good: set[str]) -> Callable[[list[dict[str, str]]], list[str]]:
    def classify(items: list[dict[str, str]]) -> list[str]:
        out = []
        for it in items:
            key = next(k for k, p in PROMPTS.items() if p == it["original_prompt"])
            if key in good:
                subs = [{"subject_id": "pronouns.subject_pronouns", "evidence": [{"text": "she"}]}]
            else:
                subs = BAD[key]
            out.append(
                json.dumps({"item_id": it["item_id"], "status": "classified", "subjects": subs})
            )
        return out

    return classify


def make(
    tmp_path: Path, *, reserved: frozenset[str] = frozenset()
) -> tuple[recovery.G4, st.ProductionStore]:
    tax = t21.load_frozen()
    ident = st.Identity(tx.taxonomy_sha256(tax), "pfp", "sfp", "haiku-alias-native-agent")
    b = {
        "primary_outputs": 4,
        "monitoring_outputs": 2,
        "maximum_technical_retry_outputs": 4,
        "maximum_requested_outputs": 10,
    }
    store = st.ProductionStore(tmp_path / "scale" / "store.sqlite", ident, {"A1": b, "A2": b})
    units = {
        k: {"prompt_key": k, "language": "en", "original_prompt": p} for k, p in PROMPTS.items()
    }
    store.seed_units(
        "A2",
        "primary",
        [{"prompt_key": k, "language": "en", "ordinal": i} for i, k in enumerate(sorted(units))],
    )
    sup = runner.Supervisor(
        "A2", store, tax, units, run_root=tmp_path / "runs", manifest_fingerprint="mf", reserved=frozenset(),
        preflight=PREFLIGHT, record=_record("A2"), checkpoint_dir=tmp_path / "cp",
    )  # fmt: skip
    sup.run_with_classifier(_classifier({"q4"}))
    prompts = {"A1": {}, "A2": dict(PROMPTS)}
    return recovery.G4(store, tax, prompts, run_root=tmp_path / "g4runs", reserved=reserved), store


SUPPORT = {
    "q1": {"supported": True, "reason": "has + participle"},
    "q3": {"supported": False, "reason": "stative/eventive"},
}


# ------------------------------------------------------------------------------ pure rule
def test_split_rule_repairs_a_joined_discontinuous_construction_only() -> None:
    raw: dict[str, Any] = {"item_id": "x", "status": "classified", "subjects": BAD["q1"]}
    rep, changes, refusal = recovery.split_discontinuous_evidence(raw, PROMPTS["q1"])
    assert refusal is None and rep is not None
    assert rep["subjects"][0]["evidence"] == [{"text": "has"}, {"text": "been"}]
    assert rep["subjects"][1] == BAD["q1"][1]  # untouched
    assert [s["subject_id"] for s in rep["subjects"]] == [s["subject_id"] for s in raw["subjects"]]
    assert changes == [
        {
            "subject_id": "tense_aspect.present_perfect",
            "before": "has been",
            "after": ["has", "been"],
        }
    ]
    assert raw["subjects"][0]["evidence"] == [{"text": "has been"}]  # input never mutated


def test_split_rule_handles_unicode_normalisation() -> None:
    nfd = unicodedata.normalize("NFD", "¿Qué está él haciendo?")
    raw = {
        "subjects": [
            {
                "subject_id": "tense_aspect.present_progressive",
                "evidence": [{"text": "está haciendo"}],
            }
        ]
    }
    rep, _, refusal = recovery.split_discontinuous_evidence(raw, nfd)
    assert refusal is None and rep is not None
    assert [e["text"] for e in rep["subjects"][0]["evidence"]] == ["está", "haciendo"]


@pytest.mark.parametrize(
    ("prompt", "text", "code"),
    [
        ("it is what it is", "it is what", None),  # present verbatim: nothing to repair
        (
            "is it what it was?",
            "it is",
            "word_absent_or_not_unique",
        ),  # 'it' occurs twice: ambiguous
        ("his book is red", "is his", "word_absent_or_not_unique"),  # 'is' also inside 'his'
        ("has she gone home?", "has left", "word_absent_or_not_unique"),  # paraphrase: word absent
        ("she is here", "was", "single_word_not_in_prompt"),
        ("he said he", "he he", "repeated_word_ambiguous"),
    ],
)
def test_split_rule_refuses_ambiguous_or_fabricated_evidence(
    prompt: str, text: str, code: str | None
) -> None:
    raw = {"subjects": [{"subject_id": "x", "evidence": [{"text": text}]}]}
    rep, _, refusal = recovery.split_discontinuous_evidence(raw, prompt)
    assert rep is None
    assert refusal == (code or "nothing_to_repair")


# ------------------------------------------------------------------------------ store-backed recovery
@needs_tax
def test_quarantine_to_validated_transition_is_atomic_idempotent_and_audited(
    tmp_path: Path,
) -> None:
    e, store = make(tmp_path)
    q = {u["prompt_key"]: u for u in e.quarantined()}
    assert set(q) == {"q1", "q2", "q3"} and store.summary("A2")["quarantined"] == 3
    with store._raw() as cx:
        pre_attempts = cx.execute("SELECT * FROM attempts ORDER BY attempt_id").fetchall()
    cand, _ = e.plan_deterministic(q["q1"], SUPPORT)
    assert cand is not None and cand["source_attempt_no"] == 2
    kw = dict(
        phase="A2", prompt_key="q1", method="deterministic_evidence_split", record=cand["record"],
        source_attempt=cand["source_attempt"], source_raw_sha256=cand["source_raw_sha256"],
        repaired_output=cand["repaired"], changes=cand["changes"], new_attempt_count=0,
        semantic_review_result="SUPPORTED", decision_reason="test", review_provenance="test",
    )  # fmt: skip
    assert e.apply_recovery(**kw) == "applied"
    assert e.apply_recovery(**kw) == "already_applied"
    s = store.summary("A2")
    assert (s["validated"], s["quarantined"]) == (2, 2)
    assert store.reconcile("A2")["ok"]
    rec = store.cache_get("q1")
    assert rec is not None and rec["g4_recovery"]["method"] == "deterministic_evidence_split"
    perfect = next(s for s in rec["subjects"] if s["subject_id"] == "tense_aspect.present_perfect")
    assert [ev["text"] for ev in perfect["evidence"]] == ["has", "been"]
    assert all(
        PROMPTS["q1"][ev["start"] : ev["end"]] == ev["text"] for ev in perfect["evidence"]
    )  # offsets
    with store._raw() as cx:
        assert (
            cx.execute("SELECT * FROM attempts ORDER BY attempt_id").fetchall() == pre_attempts
        )  # history immutable
        assert cx.execute("SELECT COUNT(*) FROM g4_recovery").fetchone()[0] == 1
    other = dict(kw, record={**cand["record"], "status": "classified", "subjects": []})
    with pytest.raises(
        recovery.NotRecoverable
    ):  # a different recovery for the same prompt is refused
        e.apply_recovery(**other)


@needs_tax
def test_schema_failures_and_unconfirmed_support_are_never_repaired_deterministically(
    tmp_path: Path,
) -> None:
    e, _ = make(tmp_path)
    q = {u["prompt_key"]: u for u in e.quarantined()}
    cand, reasons = e.plan_deterministic(q["q2"], SUPPORT)  # invalid subject id: schema failure
    assert cand is None and all("not_an_evidence_only_failure" in r for r in reasons)
    cand, reasons = e.plan_deterministic(q["q3"], SUPPORT)  # splittable, but support not confirmed
    assert cand is None and all("evidence_support_not_confirmed" in r for r in reasons)


@needs_tax
def test_targeted_reinference_budget_duplicates_interruption_and_reserved_exclusion(
    tmp_path: Path,
) -> None:
    e, store = make(tmp_path, reserved=frozenset({"q2"}))
    with pytest.raises(recovery.NotRecoverable):
        e.prepare("A2", ["q2"])  # reserved keys are never prepared
    with pytest.raises(recovery.NotRecoverable):
        e.prepare("A2", ["q4"])  # a VALIDATED prompt is never re-sent
    info = e.prepare("A2", ["q3"])
    body = (Path(info["dir"]) / "input.jsonl").read_text(encoding="utf-8")
    assert set(json.loads(body)) == {
        "item_id",
        "prompt_language",
        "original_prompt",
    }  # source-only contract
    with pytest.raises(st.NotClaimable):
        e.prepare("A2", ["q3"])  # duplicate dispatch while in flight
    assert (
        e.recover_interrupted() == 1 and e.usage()["recovery_primary"] == 1
    )  # interrupted, still counted
    info2 = e.prepare("A2", ["q3"])  # second (last) G4 attempt
    item_id = json.loads((Path(info2["dir"]) / "input.jsonl").read_text(encoding="utf-8"))[
        "item_id"
    ]
    out = {"item_id": item_id, "status": "classified", "subjects": [
        {"subject_id": "clause_structure.passive_voice", "evidence": [{"text": "is the table painted"}]}]}  # fmt: skip
    (Path(info2["dir"]) / "output.jsonl").write_text(json.dumps(out) + "\n", encoding="utf-8")
    assert e.ingest(info2["batch_id"], observable_model="mock") == {
        "recovered": 1,
        "failed": 0,
        "skipped": 0,
    }
    assert (
        e.ingest(info2["batch_id"], observable_model="mock")["skipped"] == 1
    )  # idempotent re-ingest
    assert e.usage() == {
        "recovery_primary": 1,
        "recovery_retry": 1,
        "alert_primary": 0,
        "alert_retry": 0,
        "absolute": 2,
    }
    assert store.status_of("A2", "primary", "q3") == "VALIDATED" and store.reconcile("A2")["ok"]
    with pytest.raises(recovery.NotRecoverable):
        e.prepare("A2", ["q3"])


@needs_tax
def test_invalid_reinference_keeps_the_quarantine_and_never_becomes_none(tmp_path: Path) -> None:
    e, store = make(tmp_path)
    info = e.prepare("A2", ["q3"])
    item_id = json.loads((Path(info["dir"]) / "input.jsonl").read_text(encoding="utf-8"))["item_id"]
    out = {"item_id": item_id, "status": "classified", "subjects": BAD["q3"]}
    (Path(info["dir"]) / "output.jsonl").write_text(json.dumps(out) + "\n", encoding="utf-8")
    assert e.ingest(info["batch_id"], observable_model="mock")["failed"] == 1
    assert store.status_of("A2", "primary", "q3") == "QUARANTINED" and store.cache_get("q3") is None


@needs_tax
def test_g4_budget_ceiling_is_enforced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    e, _ = make(tmp_path)
    monkeypatch.setitem(recovery.BUDGET, "recovery_primary", 1)
    e.prepare("A2", ["q1"])
    with pytest.raises(recovery.G4BudgetExhausted):
        e.prepare("A2", ["q3"])


@needs_tax
def test_semantic_correction_is_versioned_and_preserves_the_original(tmp_path: Path) -> None:
    e, store = make(tmp_path)
    before = store.cache_get("q4")
    assert before is not None
    corrected = {"item_id": before["item_id"], "status": "classified", "subjects": [
        {"subject_id": "pronouns.subject_pronouns", "evidence": [{"text": "she"}]},
        {"subject_id": "verb_forms.person_number_agreement", "evidence": [{"text": "is"}]}]}  # fmt: skip
    assert (
        e.revise(phase="A2", prompt_key="q4", corrected_raw=corrected, reason="r", provenance="p")
        == "applied"
    )
    assert (
        e.revise(phase="A2", prompt_key="q4", corrected_raw=corrected, reason="r", provenance="p")
        == "already_applied"
    )
    after = store.cache_get("q4")
    assert after is not None and after["revision"]["revision_no"] == 1
    assert after["revision"]["previous_output_fingerprint"] == st.fingerprint(before)
    with store._raw() as cx:
        prev = json.loads(cx.execute("SELECT previous_record FROM record_revisions").fetchone()[0])
    assert prev == before and store.reconcile("A2")["ok"]
    bad = {"item_id": before["item_id"], "status": "classified", "subjects": [
        {"subject_id": "pronouns.subject_pronouns", "evidence": [{"text": "they"}]}]}  # fmt: skip
    with pytest.raises(recovery.NotRecoverable):  # a correction must pass the frozen validator
        e.revise(phase="A2", prompt_key="q4", corrected_raw=bad, reason="r", provenance="p")


@needs_tax
def test_final_coverage_reconciles_after_full_recovery(tmp_path: Path) -> None:
    e, store = make(tmp_path)
    for k in ("q1", "q2", "q3"):
        info = e.prepare("A2", [k])
        item_id = json.loads((Path(info["dir"]) / "input.jsonl").read_text(encoding="utf-8"))[
            "item_id"
        ]
        out = {"item_id": item_id, "status": "none", "subjects": []} if k == "q2" else {
            "item_id": item_id, "status": "classified",
            "subjects": [{"subject_id": "questions.wh_questions", "evidence": [{"text": PROMPTS[k].split()[0]}]}]}  # fmt: skip
        (Path(info["dir"]) / "output.jsonl").write_text(json.dumps(out) + "\n", encoding="utf-8")
        e.ingest(info["batch_id"], observable_model="mock")
    s = store.summary("A2")
    assert (s["validated"], s["quarantined"], s["valid_none"]) == (
        4,
        0,
        1,
    )  # a valid none stays distinct
    recs = store.validated_records("A2")
    cov = analysis.coverage(recs, {f"i{k}": k for k in PROMPTS})
    assert cov["exercises_without_annotation"] == 0 and store.reconcile("A2")["ok"]
