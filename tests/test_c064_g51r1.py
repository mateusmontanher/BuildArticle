"""Regression tests for C0.6.4 G5.1-R.1 (residual semantic validation): synthetic data only, no store access."""

from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g51r1 import adjudicate as adj
from buildarticle.data.c064.g51r1 import common as c
from buildarticle.data.c064.g51r1 import controls as ctl
from buildarticle.data.c064.g51r1 import remediation as rm
from buildarticle.data.c064.g51r1 import review as rv
from buildarticle.data.c064.g51r1 import sample as sp

FROZEN_RULES_FP = "117d59eb8a52a3abb7b09dd86c8c39bcb9457780bb0a9174b7a5c1a7231b3b35"
FROZEN_CONTROLS_FP = "d313759a99fbc5071b10e14c65da41be9717220ab7c2f30f1d6ee86a87203e60"


def test_adjudication_rules_and_controls_are_the_preregistered_ones() -> None:
    assert adj.rules_fingerprint() == FROZEN_RULES_FP
    assert ctl.manifest()["controls_fingerprint"] == FROZEN_CONTROLS_FP


def test_controls_shape() -> None:
    rows = ctl.manifest()["rows"]
    assert len(rows) == 20
    for lang in ("en", "es"):
        kinds = [r["kind"] for r in rows if r["language"] == lang]
        assert (kinds.count("hard_negative"), kinds.count("hard_positive"), kinds.count("ambiguous")) == (4, 3, 3)
    assert {r["subject_id"] for r in rows if r["language"] == "es"} == {c.FIA}


@pytest.mark.parametrize(
    ("kind", "decision", "strict", "lenient", "fail"),
    [
        ("hard_negative", "NOT_SUPPORTED", True, True, False),
        ("hard_negative", "SUPPORTED", False, False, True),
        ("hard_negative", "AMBIGUOUS", False, False, False),
        ("hard_positive", "SUPPORTED", True, True, False),
        ("hard_positive", "NOT_SUPPORTED", False, False, True),
        ("ambiguous", "AMBIGUOUS", True, True, False),
        ("ambiguous", "ABSTAIN", True, True, False),
        ("ambiguous", "NOT_SUPPORTED", False, True, False),
        ("ambiguous", "SUPPORTED", False, False, True),
    ],
)
def test_control_scoring(kind: str, decision: str, strict: bool, lenient: bool, fail: bool) -> None:
    s = ctl.score(kind, decision)
    assert (s["strict_pass"], s["lenient_pass"], s["failure"]) == (strict, lenient, fail)


def _corrections() -> list[dict[str, Any]]:
    return [{"correction_id": f"x{i:03d}", "corpus": "STAPLE" if i < 40 else "SLAM"} for i in range(60)]


def test_group_b_sample_reproducible_and_stratified() -> None:
    a, b = sp.draw(_corrections()), sp.draw(list(reversed(_corrections())))
    assert [x["correction_id"] for x in a] == [x["correction_id"] for x in b]
    assert [x["corpus"] for x in a] == ["STAPLE"] * 15 + ["SLAM"] * 15
    assert len({x["correction_id"] for x in a}) == 30
    assert [x["correction_id"] for x in sp.draw(_corrections(), seed=1)] != [x["correction_id"] for x in a]


def test_validate_line_abstain_and_uncertainty() -> None:
    p = "¿Qué haces?"
    ok, errs = rv.validate_line({"item_id": "t", "decision": "ABSTAIN", "evidence": [], "criterion": "x",
                                 "reason": "y", "uncertainty": "high"}, p)  # fmt: skip
    assert ok is not None and ok["decision"] == "ABSTAIN" and not errs
    bad, errs = rv.validate_line({"item_id": "t", "decision": "ABSTAIN", "evidence": [{"text": "haces"}],
                                  "criterion": "x", "reason": "y", "uncertainty": "low"}, p)  # fmt: skip
    assert bad is None and "ABSTAIN with evidence" in errs
    bad, errs = rv.validate_line({"item_id": "t", "decision": "SUPPORTED", "evidence": [{"text": "haces"}],
                                  "criterion": "x", "reason": "y"}, p)  # fmt: skip
    assert bad is None and "bad uncertainty" in errs
    bad, errs = rv.validate_line({"item_id": "t", "decision": "SUPPORTED", "evidence": [{"text": "hace"}, {"text": "tú"}],
                                  "criterion": "x", "reason": "y", "uncertainty": "low"}, p)  # fmt: skip
    assert bad is None and "evidence not verbatim" in errs


def test_prepare_batch_requires_authorisation_and_respects_ceiling(tmp_path: Path) -> None:
    auth, ledger = tmp_path / "auth.json", tmp_path / "ledger.jsonl"
    with pytest.raises(rv.AuthorisationMissing):
        rv.prepare_batch("B1", "primary", "es", [("A:x", "Hola")], {}, root=tmp_path, ledger=ledger, auth_path=auth)
    assert not (tmp_path / "B1").exists()
    ceiling = {"max_unique_cases": 2, "max_retries_per_case": 1, "absolute_ceiling": 4}
    rows = [{"request": "A:x", "kind": "primary"}, {"request": "A:y", "kind": "primary"}]
    with pytest.raises(rv.BudgetExceeded):
        rv.check_budget(rows, [{"request": "A:z", "kind": "primary"}], ceiling)
    with pytest.raises(rv.BudgetExceeded):
        rv.check_budget(rows + [{"request": "A:x", "kind": "retry"}], [{"request": "A:x", "kind": "retry"}], ceiling)
    rv.check_budget(rows, [{"request": "A:x", "kind": "retry"}], ceiling)


def test_batches_interleave_and_cover_all() -> None:
    reqs = [f"A:{i}" for i in range(3)] + [f"B:{i}" for i in range(15)] + [f"C:{i}" for i in range(10)]
    bs = rv.plan_batches("en", reqs)
    assert sorted(r for b in bs for r in b) == sorted(reqs)
    assert [len(b) for b in bs] == [14, 14]
    assert bs == rv.plan_batches("en", list(reversed(reqs)))


def _cases(n_neg_fail: int = 0, dispute: int = 0) -> tuple[dict[str, Any], dict[str, Any]]:
    controls = ctl.manifest()["rows"]
    group_a = [{"candidate_id": f"a{i}", "defect": "D2", "corpus": "SLAM", "phase": "A1", "prompt_key": f"k{i}",
                "subject_under_investigation": c.FIA, "flags": [{"text": "haces"}]} for i in range(3)]  # fmt: skip
    group_b = [{"sample_id": f"b{i}", "correction_id": f"x{i}", "corpus": cp, "phase": "A1" if cp == "SLAM" else "A2",
                "prompt_key": f"p{cp}{i}", "subject_id": c.FIA} for cp in ("STAPLE", "SLAM") for i in range(15)]  # fmt: skip
    res: dict[str, Any] = {}

    def rec(d: str, unc: str = "low", ev: list[str] | None = None) -> dict[str, Any]:
        return {"record": {"decision": d, "evidence": ev or [], "criterion": "c", "reason": "r", "uncertainty": unc}}

    res["A:a0"] = rec("SUPPORTED", ev=["haces"])
    res["A:a1"] = rec("SUPPORTED", unc="high", ev=["haces"])
    res["A:a2"] = rec("NOT_SUPPORTED")
    for i, b in enumerate(group_b):
        res[f"B:{b['sample_id']}"] = rec("NOT_SUPPORTED" if (b["corpus"] == "SLAM" and i % 15 < dispute) else "SUPPORTED")
    neg = 0
    for k in controls:
        dec = k["expected"]
        if k["kind"] == "hard_negative" and k["corpus_stratum"] == "SLAM" and neg < n_neg_fail:
            dec, neg = "SUPPORTED", neg + 1
        res[f"C:{k['control_id']}"] = rec(dec, ev=["x"] if dec in ("SUPPORTED", "AMBIGUOUS") else None)
    return {"group_a": group_a, "group_b": group_b, "group_c": controls, "case_manifest_fingerprint": "f"}, res


def test_adjudication_rules_on_synthetic_cases() -> None:
    cases, res = _cases()
    doc = adj.run(cases, res, "test")
    by = {r["candidate_id"]: r for r in doc["group_a"]}
    assert (by["a0"]["decision"], by["a0"]["approved_for_correction"]) == ("CONFIRMED_OMISSION", True)
    assert (by["a1"]["decision"], by["a1"]["rule"]) == ("AMBIGUOUS", "A5b")
    assert by["a2"]["decision"] == "ALREADY_CORRECT"
    assert doc["calibration"]["SLAM"]["calibration_gate"] == "PASS"
    assert doc["methodological_warnings"] == {"STAPLE": [], "SLAM": []}


def test_failed_control_holds_promotion_and_warns() -> None:
    cases, res = _cases(n_neg_fail=1)
    doc = adj.run(cases, res, "test")
    a0 = next(r for r in doc["group_a"] if r["candidate_id"] == "a0")
    assert a0["decision"] == "CONFIRMED_OMISSION" and not a0["approved_for_correction"]
    assert a0["hold_reason"] == "CALIBRATION_HOLD"
    assert doc["methodological_warnings"]["SLAM"] == ["CALIBRATION_GATE_FAIL"]


def test_systematic_group_b_disagreement_warns_but_never_reverses() -> None:
    cases, res = _cases(dispute=3)
    doc = adj.run(cases, res, "test")
    assert doc["group_b"]["summary"]["SLAM"]["disputed"] == 3
    assert "SYSTEMATIC_GROUP_B_DISAGREEMENT" in doc["methodological_warnings"]["SLAM"]
    assert {r["status"] for r in doc["group_b"]["rows"]} == {"SUPPORTED", "DISPUTED"}
    g = adj.as_g51r_adjudication(doc)
    assert all(r["decision"] != "CONFIRMED_INCORRECT_INCLUSION" for r in g["rows"])
    assert not any(r["approved_for_correction"] for r in g["rows"])


def test_promotion_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rm, "PROMOTION_AUTH", tmp_path / "missing.json")
    man = {"manifest_fingerprint": "m", "corrections": [{"corpus": "SLAM"}]}
    qa = {"result": "PASS", "correction_manifest_fingerprint": "m", "dry_run_diff_fingerprint": "d"}
    ok_adj = {"calibration": {"SLAM": {"calibration_gate": "PASS"}}, "methodological_warnings": {"SLAM": []}}
    with pytest.raises(rm.PromotionNotAuthorised):
        rm.require_promotion(man, qa, "d", ok_adj)
    auth = tmp_path / "auth.json"
    c.write_json(auth, {"status": "RECORDED"})
    monkeypatch.setattr(rm, "PROMOTION_AUTH", auth)
    rm.require_promotion(man, qa, "d", ok_adj)
    for bad_qa, diff in (({**qa, "result": "FAIL"}, "d"), (qa, "other"), ({**qa, "correction_manifest_fingerprint": "x"}, "d")):
        with pytest.raises(rm.PromotionNotAuthorised):
            rm.require_promotion(man, bad_qa, diff, ok_adj)
    warn = {"calibration": {"SLAM": {"calibration_gate": "FAIL"}}, "methodological_warnings": {"SLAM": ["W"]}}
    with pytest.raises(rm.PromotionNotAuthorised):
        rm.require_promotion(man, qa, "d", warn)
