"""G5.1-R targeted remediation: discovery rules, counterexamples, review validation, pre-registered adjudication,
versioned correction engine (dry-run on a temporary store; no model call, no restricted data needed except where
marked)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g5 import semantic as g5s
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.g51r import adjudicate as adj
from buildarticle.data.c064.g51r import common as c
from buildarticle.data.c064.g51r import discovery as dv
from buildarticle.data.c064.g51r import remediation as rm
from buildarticle.data.c064.g51r import review as rv
from buildarticle.data.c064.scale import store as st

from .test_c064_g4 import make, needs_tax

PNA, FIA = c.PNA, c.FIA
HAVE_RUN = (c.RESTRICTED / "adjudication.json").exists() and (c.SANITIZED / "independent_qa.json").exists()
needs_run = pytest.mark.skipif(not HAVE_RUN, reason="G5.1-R restricted execution artefacts not present")


# ------------------------------------------------------------------------------ D1 discovery (STAPLE, en)
def test_d1_rule_is_the_g5_heuristic() -> None:
    g5_regex = g5s.PATTERNS["STAPLE_person_number_agreement_auxiliary_omission"]["regex"]
    assert g5_regex == dv.D1_REGEX


@pytest.mark.parametrize(
    ("text", "classes"),
    [
        ("she is here.", ["be_3sg_present"]),
        ("They were happy.", ["be_were_past"]),
        ("Where does he work?", ["do_3sg"]),
        ("It's late.", ["contraction_s"]),
        ("I'm tired and you're late.", ["contraction_m", "contraction_re"]),
        ("He has a car.", ["have_3sg"]),
    ],
)
def test_d1_auxiliary_markers_are_retrieved(text: str, classes: list[str]) -> None:
    assert sorted({m["class"] for m in dv.markers("D1", text)}) == classes


@pytest.mark.parametrize("text", ["They walked home.", "She can swim.", "I work here.", "We went out."])
def test_d1_zero_marked_forms_are_not_candidates(text: str) -> None:
    assert dv.markers("D1", text) == []  # v2.1 en criteria: zero-marked forms and modals do not qualify


def test_d1_counterexample_opaque_formula_is_hard() -> None:
    found = dv.markers("D1", "You're welcome!")
    t = dv.triage("D1", "You're welcome!", found, "classified")
    assert found and t["hard_counterexample"] and "opaque_formula_inventory" in t["flags"]


def test_d1_counterexample_clock_am_is_hard_but_real_am_is_not() -> None:
    t = dv.triage("D1", "The train leaves at 7 am.", dv.markers("D1", "The train leaves at 7 am."), "classified")
    assert t["hard_counterexample"] and "am_time_expression" in t["flags"]
    t2 = dv.triage("D1", "I am at home.", dv.markers("D1", "I am at home."), "classified")
    assert not t2["hard_counterexample"]


def test_d1_contraction_s_is_informational_only() -> None:
    t = dv.triage("D1", "It's cold.", dv.markers("D1", "It's cold."), "classified")
    assert "contraction_s_is_or_has" in t["flags"] and not t["hard_counterexample"]


@needs_tax
def test_opaque_formula_inventory_matches_frozen_taxonomy() -> None:
    by = {s["subject_id"]: s for s in tx.all_subjects(t21.load_frozen())}
    text = " ".join(by["lexical_phraseology.formulaic_expressions"]["boundary_conditions"])
    for f in dv.EN_OPAQUE_FORMULAS:
        assert f in text


# ------------------------------------------------------------------------------ D2 discovery (SLAM, es)
@pytest.mark.parametrize(
    ("text", "classes"),
    [
        ("Es tu casa.", ["possessive_tu"]),
        ("Tus libros están aquí.", ["possessive_tus"]),
        ("Tú hablas inglés.", ["subject_pronoun_tu"]),
        ("Te quiero.", ["clitic_te"]),
        ("Es para ti.", ["prepositional_ti"]),
        ("Voy contigo.", ["prepositional_contigo"]),
    ],
)
def test_d2_explicit_tu_markers_are_retrieved(text: str, classes: list[str]) -> None:
    assert sorted({m["class"] for m in dv.markers("D2", text)}) == classes


@pytest.mark.parametrize("text", ["Ella vive aquí.", "Ustedes viven aquí.", "¿Dónde vive usted?", "Tomar café."])
def test_d2_no_tu_marker_no_candidate(text: str) -> None:
    assert dv.markers("D2", text) == []


def test_d2_counterexample_unaccented_tea_noun_is_hard() -> None:
    text = "Quiero un te con leche."
    t = dv.triage("D2", text, dv.markers("D2", text), "classified")
    assert t["hard_counterexample"] and "te_possible_tea_noun" in t["flags"]


def test_d2_clitic_te_next_to_tea_context_word_only_flags_that_token() -> None:
    text = "Te doy el te."
    t = dv.triage("D2", text, dv.markers("D2", text), "classified")
    assert not t["hard_counterexample"]  # the clitic Te is real 2sg evidence


# ------------------------------------------------------------------------------ review validation and gate
def test_review_output_validation() -> None:
    p = "she is here."
    ok, errs = rv.validate_line({"item_id": "t", "decision": "SUPPORTED", "evidence": [{"text": "is"}],
                                 "criterion": "assign when: is", "reason": "3sg be"}, p)  # fmt: skip
    assert ok is not None and not errs
    for bad in (
        {"item_id": "t", "decision": "SUPPORTED", "evidence": [{"text": "was"}], "criterion": "x", "reason": "y"},
        {"item_id": "t", "decision": "SUPPORTED", "evidence": [], "criterion": "x", "reason": "y"},
        {"item_id": "t", "decision": "NOT_SUPPORTED", "evidence": [{"text": "is"}], "criterion": "x", "reason": "y"},
        {"item_id": "t", "decision": "YES", "evidence": [], "criterion": "x", "reason": "y"},
        {"item_id": "t", "decision": "AMBIGUOUS", "evidence": [{"text": "is"}], "criterion": "x", "reason": "y",
         "subjects": []},
    ):  # fmt: skip
        rec, errs = rv.validate_line(bad, p)
        assert rec is None and errs


def test_review_requires_authorisation_before_writing_text(tmp_path: Path) -> None:
    with pytest.raises(rv.AuthorisationMissing):
        rv.prepare_batch("B", "primary", "D1", [("cand:x", "she is here.")], {}, root=tmp_path,
                         ledger=tmp_path / "l.jsonl", auth_path=tmp_path / "none.json")  # fmt: skip
    assert not any(tmp_path.iterdir())


@needs_tax
def test_review_batch_is_blinded_and_budgeted(tmp_path: Path) -> None:
    auth = tmp_path / "auth.json"
    c.write_json(auth, {"schema": "c064-g51r-review-authorisation-v1", "status": "RECORDED", "ceiling": rv.ceiling(1)})
    tax = t21.load_frozen()
    d = rv.prepare_batch("B1", "primary", "D1", [("cand:x", "she is here.")], tax, root=tmp_path,
                         ledger=tmp_path / "l.jsonl", auth_path=auth)  # fmt: skip
    lines = c.read_jsonl(d / "input.jsonl")
    assert [set(x) for x in lines] == [{"item_id", "prompt_language", "original_prompt"}]
    instr = (d / "instructions.md").read_text(encoding="utf-8")
    assert PNA in instr and "production" not in instr.lower()
    with pytest.raises(rv.BudgetExceeded):  # ceiling: one primary
        rv.prepare_batch("B2", "primary", "D1", [("cand:y", "he has.")], tax, root=tmp_path,
                         ledger=tmp_path / "l.jsonl", auth_path=auth)  # fmt: skip


# ------------------------------------------------------------------------------ pre-registered adjudication
def _cand(**g5: Any) -> dict[str, Any]:
    base = {"in_g5_review": False, "g5_reviewer_supported": None, "g5_reviewer_ambiguous": None,
            "g5_adjudication": None, "g5_adjudication_ref": None}  # fmt: skip
    return {"candidate_id": "c1", "defect": "D1", "phase": "A2", "prompt_key": "q4", "subject_under_investigation": PNA,
            "triage": {"flags": [], "hard_counterexample": False}, "g5": base | g5,
            "evidence_markers": [{"text": "is", "start": 4, "end": 6, "class": "be_3sg_present"}]}  # fmt: skip


def _review(decision: str, ev: list[str]) -> dict[str, Any]:
    return {"status": "VALID", "attempts": [{"batch_id": "B", "kind": "primary", "ok": True}],
            "record": {"decision": decision, "evidence": ev, "criterion": "c", "reason": "r"}}  # fmt: skip


@pytest.mark.parametrize(
    ("cand", "review", "decision", "rule"),
    [
        (_cand(), _review("SUPPORTED", ["is"]), "CONFIRMED_OMISSION", "R5"),
        (_cand(), _review("NOT_SUPPORTED", []), "ALREADY_CORRECT", "R4"),
        (_cand(), _review("AMBIGUOUS", ["is"]), "AMBIGUOUS", "R3"),
        (_cand(), None, "INSUFFICIENT_EVIDENCE", "R2"),
        (_cand(g5_adjudication="production_omission", g5_adjudication_ref="r"), None, "CONFIRMED_OMISSION", "R1"),
        (_cand(g5_adjudication="taxonomy_ambiguity", g5_adjudication_ref="r"), None, "AMBIGUOUS", "R1"),
        (_cand(in_g5_review=True, g5_reviewer_supported=False, g5_reviewer_ambiguous=False),
         _review("SUPPORTED", ["is"]), "AMBIGUOUS", "R5b-conflict"),
        (_cand(in_g5_review=True, g5_reviewer_supported=True, g5_reviewer_ambiguous=False),
         _review("NOT_SUPPORTED", []), "AMBIGUOUS", "R4-conflict"),
    ],
)  # fmt: skip
def test_disposition_rules(cand: dict[str, Any], review: Any, decision: str, rule: str) -> None:
    r = adj.decide(cand, review, ["is"])
    assert (r["decision"], r["rule"]) == (decision, rule)


def test_hard_counterexample_never_becomes_a_confirmed_omission() -> None:
    x = _cand()
    x["triage"]["hard_counterexample"] = True
    assert adj.decide(x, _review("SUPPORTED", ["is"]), None)["decision"] == "AMBIGUOUS"


def _manifest(cands: list[dict[str, Any]], controls: list[dict[str, Any]]) -> dict[str, Any]:
    return {"manifest_fingerprint": "m", "candidates": cands, "controls": controls}


def test_calibration_failure_holds_review_derived_confirmations_but_not_g5_reuse() -> None:
    a, b = _cand(), _cand(g5_adjudication="production_omission", g5_adjudication_ref="r")
    b["candidate_id"], b["prompt_key"] = "c2", "q5"
    ctrls = [{"control_id": "k1", "defect": "D1", "control_kind": "negative", "prompt_key": "n"}]
    results = {"cand:c1": _review("SUPPORTED", ["is"]), "ctrl:k1": _review("SUPPORTED", ["is"])}
    pairs = {"A2:q5": {"reviewer_evidence": {PNA: ["is"]}}}
    doc = adj.run(_manifest([a, b], ctrls), results, pairs)
    rows = {r["candidate_id"]: r for r in doc["rows"]}
    assert not doc["calibration"]["D1"]["calibrated"]
    assert rows["c1"]["decision"] == "CONFIRMED_OMISSION" and not rows["c1"]["approved_for_correction"]
    assert rows["c1"]["hold_reason"] == "CALIBRATION_HOLD"
    assert rows["c2"]["approved_for_correction"]


def test_uncertainty_is_never_approved() -> None:
    doc = adj.run(_manifest([_cand()], []), {"cand:c1": _review("AMBIGUOUS", ["is"])}, {})
    assert not doc["rows"][0]["approved_for_correction"]


# ------------------------------------------------------------------------------ correction engine (temp store)
def _adjudication(decision: str = "CONFIRMED_OMISSION", subject: str = PNA, key: str = "q4") -> dict[str, Any]:
    row = {"candidate_id": "c1", "defect": "D1", "phase": "A2", "prompt_key": key, "subject_id": subject,
           "decision": decision, "rule": "R5", "source": "g51r_review", "provenance": {"reviewer": "test"},
           "evidence": ["is"], "criterion": "c", "reason": "r", "approved_for_correction": True, "hold_reason": None,
           "decision_fingerprint": "d"}  # fmt: skip
    return {"rows": [row], "rules_version": adj.RULES_VERSION, "adjudication_fingerprint": "a",
            "candidate_manifest_fingerprint": "m"}  # fmt: skip


def _refingerprint(man: dict[str, Any]) -> dict[str, Any]:
    for x in man["corrections"]:
        x["correction_fingerprint"] = c.fp({k: v for k, v in x.items() if k != "correction_fingerprint"})
    body = {k: v for k, v in man.items() if k != "manifest_fingerprint"}
    return {**body, "manifest_fingerprint": c.fp(body)}


@needs_tax
def test_dry_run_apply_is_idempotent_preserves_unrelated_and_is_reconstructible(tmp_path: Path) -> None:
    e, store = make(tmp_path)
    path = Path(store.path)
    before = tmp_path / "scale" / "before.sqlite"
    rm.sqlite_copy(path, before)
    man = rm.build_manifest(_adjudication(), path)
    assert man["corrections"][0]["added"] == [PNA] and man["corrections"][0]["removed"] == []
    tax = t21.load_frozen()
    assert rm.validate_manifest(man, tax, path, approved={"c1"})["state"] == {man["corrections"][0]["correction_id"]:
                                                                              "pending"}  # fmt: skip
    assert rm.apply(man, path, e)["outcomes"] == {"applied": 1}
    assert rm.apply(man, path, e)["outcomes"] == {"already_applied": 1}  # idempotent
    assert set(rm.validate_manifest(man, tax, path, approved={"c1"})["state"].values()) == {"already_applied"}
    d = rm.diff(before, path)
    assert [(r["prompt_key"], r["added"], r["removed"]) for r in d["changed"]] == [("q4", [PNA], [])]
    assert d["changed"][0]["unrelated_subject_evidence_preserved"] and d["key_sets_equal_and_unchanged_records_identical"]
    assert rm.reconstruct_previous(path)["A2"]["q4"] == ["pronouns.subject_pronouns"]
    after = store.cache_get("q4")
    assert after is not None and after["revision"]["previous_output_fingerprint"] == man["corrections"][0][
        "baseline_record_fingerprint"]  # fmt: skip
    assert store.reconcile("A2")["ok"]


@needs_tax
@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda x: x.update(subject_id="no.such_subject"), "unknown subject"),
        (lambda x: x.update(subject_id=FIA), "not applicable"),
        (lambda x: x.update(baseline_record_fingerprint="0" * 64), "stale baseline"),
        (lambda x: x.update(prompt_key="zz"), "not a VALIDATED"),
        (lambda x: x.update(evidence=[]), "without verbatim evidence"),
        (lambda x: x.update(phase="B"), "phase B"),
    ],
)  # fmt: skip
def test_invalid_corrections_are_rejected(tmp_path: Path, mutate: Any, message: str) -> None:
    _, store = make(tmp_path)
    man = rm.build_manifest(_adjudication(), Path(store.path))
    mutate(man["corrections"][0])
    with pytest.raises(rm.InvalidCorrection, match=message):
        rm.validate_manifest(_refingerprint(man), t21.load_frozen(), Path(store.path), approved={"c1"})


@needs_tax
def test_duplicate_reserved_unapproved_and_tampered_corrections_are_rejected(tmp_path: Path) -> None:
    _, store = make(tmp_path)
    path, tax = Path(store.path), t21.load_frozen()
    man = rm.build_manifest(_adjudication(), path)
    dup = copy.deepcopy(man)
    dup["corrections"].append(copy.deepcopy(dup["corrections"][0]))
    with pytest.raises(rm.InvalidCorrection, match="duplicate"):
        rm.validate_manifest(_refingerprint(dup), tax, path, approved={"c1"})
    with pytest.raises(rm.InvalidCorrection, match="reserved"):
        rm.validate_manifest(man, tax, path, reserved=frozenset({"q4"}), approved={"c1"})
    with pytest.raises(rm.InvalidCorrection, match="not an approved"):
        rm.validate_manifest(man, tax, path, approved=set())
    tampered = copy.deepcopy(man)
    tampered["corrections"][0]["proposed_subjects"] = []
    with pytest.raises(rm.InvalidCorrection, match="fingerprint"):
        rm.validate_manifest(tampered, tax, path, approved={"c1"})


@needs_tax
def test_unapproved_rows_never_enter_the_manifest(tmp_path: Path) -> None:
    _, store = make(tmp_path)
    a = _adjudication(decision="AMBIGUOUS")
    a["rows"][0]["approved_for_correction"] = False
    assert rm.build_manifest(a, Path(store.path))["corrections"] == []


def test_promotion_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rm, "PROMOTION_AUTH", tmp_path / "p.json")
    man, dry = {"manifest_fingerprint": "m"}, {"diff": {"diff_fingerprint": "d"}}
    qa = {"result": "PASS", "correction_manifest_fingerprint": "m", "dry_run_diff_fingerprint": "d"}
    with pytest.raises(rm.PromotionNotAuthorised):
        rm.require_promotion(man, qa, dry)
    c.write_json(tmp_path / "p.json", {"status": "RECORDED"})
    rm.require_promotion(man, qa, dry)
    for bad in ({**qa, "result": "FAIL"}, {**qa, "correction_manifest_fingerprint": "x"},
                {**qa, "dry_run_diff_fingerprint": "x"}):  # fmt: skip
        with pytest.raises(rm.PromotionNotAuthorised):
            rm.require_promotion(man, bad, dry)


def test_store_fingerprint_convention_is_shared() -> None:
    rec = {"b": 1, "a": "é"}
    assert st.fingerprint(rec) == c.fp(rec)


# ------------------------------------------------------------------------------ executed run (restricted data)
@needs_run
def test_executed_run_artifacts_are_consistent() -> None:
    m = c.read_json(c.RESTRICTED / "candidate_manifest.json")
    a = c.read_json(c.RESTRICTED / "adjudication.json")
    man = c.read_json(c.RESTRICTED / "correction_manifest.json")
    qa = c.read_json(c.SANITIZED / "independent_qa.json")
    assert m["counts"]["D1"]["regex_retrieved"] == 108 and m["counts"]["D2"]["regex_retrieved"] == 26
    assert len(a["rows"]) == len(m["candidates"])  # every candidate has exactly one disposition
    approved = {r["candidate_id"] for r in a["rows"] if r["approved_for_correction"]}
    assert {x["candidate_id"] for x in man["corrections"]} == approved
    assert qa["result"] == "PASS" and qa["correction_manifest_fingerprint"] == man["manifest_fingerprint"]
    promo = c.SANITIZED / "promotion_report.json"
    if promo.exists():  # promoted: production must equal the verified dry-run diff, and be reconstructible
        p = c.read_json(promo)
        assert p["status"] == "PROMOTED" and p["diff_fingerprint"] == qa["dry_run_diff_fingerprint"]
        assert rm.apply(man, c.STORE)["outcomes"] == {"already_applied": len(man["corrections"])}


@needs_run
def test_sanitized_outputs_contain_no_prompt_keys() -> None:
    m = c.read_json(c.RESTRICTED / "candidate_manifest.json")
    keys = {x["prompt_key"] for x in m["candidates"]} | {k["prompt_key"] for k in m["controls"]}
    for p in sorted(c.SANITIZED.rglob("*")):
        if p.is_file():
            text = p.read_text(encoding="utf-8")
            assert not any(k in text for k in keys), p.name


def test_json_roundtrip_of_sanitized_rows() -> None:
    doc = {"candidates": [_cand() | {"corpus": "STAPLE", "rule_id": "r", "rule_version": "v1", "existing_status":
           "classified", "existing_subjects": [], "canonical_items": 1, "training_events": None,
           "marker_classes": ["be_3sg_present"], "candidate_fingerprint": "f"}]}  # fmt: skip
    row = dv.sanitized(doc)[0]
    assert "prompt_key" not in row and row["opaque_prompt"].startswith("g51r-")
    json.dumps(row)
