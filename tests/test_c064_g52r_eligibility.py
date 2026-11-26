"""G5.2-R phase 5 (Agent E): scenario gating per reliability input, matrix completeness, freeze guard.

Synthetic: no store, no corpus file and no G5 artefact is opened or written.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from buildarticle.data.c064.g5 import policy
from buildarticle.data.c064.g52r import eligibility as el

FIA, PNA = el.FIA, el.PNA
SUBJECTS = (FIA, PNA, "other.subject")


# ------------------------------------------------------------------------------------- fixtures
def _grid(n: int) -> dict[tuple[int, int], int]:
    return {(e, d): n for e in policy.E_LEVELS for d in policy.D_LEVELS}


def _status(
    scenario: str, s: str, slam: str, staple: str, *, applicable_en: bool
) -> dict[str, str]:
    d: Any = SimpleNamespace(tax=SimpleNamespace(shared_candidates=[PNA, "other.subject"]))
    rel = {"SLAM_reliability_flag": slam, "STAPLE_reliability_flag": staple}
    cov = {"applicable_en": applicable_en, "staple_exercises": 1000}
    return policy.scenario_status(
        d, scenario, policy.SCENARIOS[scenario], s, _grid(1500), cov, rel,
        {"n_eff_concentration": 1200.0},
        {"H10_students_with_prior_and_future_exposure_position": 1500},
    )  # fmt: skip


def _reliability(flags: dict[str, tuple[str, str]]) -> list[dict[str, Any]]:
    return [
        {"subject_id": s, "SLAM_reliability_flag": a, "STAPLE_reliability_flag": b}
        for s, (a, b) in flags.items()
    ]


G5_FLAGS = {
    FIA: ("SEMANTIC_REVIEW_REQUIRED", "NA"),
    PNA: ("NO_MATERIAL_CONCERN", "SEMANTIC_REVIEW_REQUIRED"),
    "other.subject": ("MINOR_CONCERNS", "NO_MATERIAL_CONCERN"),
}
RETRO_FLAGS = {
    **G5_FLAGS,
    FIA: ("NO_MATERIAL_CONCERN", "NA"),
    PNA: ("NO_MATERIAL_CONCERN", "NO_MATERIAL_CONCERN"),
}


# ------------------------------------------------------------------------------------- reliability inputs
def test_reliability_inputs_change_only_the_two_remediated_pairs() -> None:
    inputs, others = el.reliability_inputs(_reliability(RETRO_FLAGS), _reliability(G5_FLAGS))
    assert others == []
    assert set(inputs) == set(el.INPUTS)
    assert el.flags_of(inputs["i_carryover_g5"]) == {f"{FIA}@SLAM": "SEMANTIC_REVIEW_REQUIRED",
                                                     f"{PNA}@STAPLE": "SEMANTIC_REVIEW_REQUIRED"}  # fmt: skip
    assert set(el.flags_of(inputs["ii_reassessed"]).values()) == {"MINOR_CONCERNS"}
    assert set(el.flags_of(inputs["iii_retrospective_mechanical"]).values()) == {
        "NO_MATERIAL_CONCERN"
    }
    for rows in inputs.values():
        other = next(r for r in rows if r["subject_id"] == "other.subject")
        assert other["SLAM_reliability_flag"] == "MINOR_CONCERNS"
        fia = next(r for r in rows if r["subject_id"] == FIA)
        assert fia["STAPLE_reliability_flag"] == "NA"


def test_other_flag_changes_are_reported() -> None:
    retro = {**RETRO_FLAGS, "other.subject": ("NO_MATERIAL_CONCERN", "NO_MATERIAL_CONCERN")}
    _, others = el.reliability_inputs(_reliability(retro), _reliability(G5_FLAGS))
    assert others == [{"subject_id": "other.subject", "corpus": "SLAM", "g5": "MINOR_CONCERNS",
                       "current": "NO_MATERIAL_CONCERN"}]  # fmt: skip


@pytest.mark.parametrize(
    ("flag", "expected"),
    [
        ("SEMANTIC_REVIEW_REQUIRED", {"A_permissive": "CANDIDATE", "B_intermediate": "SEMANTIC_REVIEW_REQUIRED",
                                      "C_conservative": "SEMANTIC_REVIEW_REQUIRED"}),
        ("MINOR_CONCERNS", {"A_permissive": "CANDIDATE", "B_intermediate": "CANDIDATE",
                            "C_conservative": "SEMANTIC_REVIEW_REQUIRED"}),
        ("NO_MATERIAL_CONCERN", {"A_permissive": "CANDIDATE", "B_intermediate": "CANDIDATE",
                                 "C_conservative": "CANDIDATE"}),
    ],
)  # fmt: skip
def test_training_gate_per_reliability_input(flag: str, expected: dict[str, str]) -> None:
    for sc, want in expected.items():
        st = _status(sc, FIA, flag, "NA", applicable_en=False)
        assert st["supervised_training"] == want
        assert st["recommendation_bank"] == "NOT_APPLICABLE"
        assert st["shared_operational"] == ("CANDIDATE_SLAM_ONLY" if want == "CANDIDATE" else want)


@pytest.mark.parametrize(
    ("flag", "b_op", "c_op"),
    [
        ("SEMANTIC_REVIEW_REQUIRED", "CANDIDATE_SLAM_ONLY", "CANDIDATE_SLAM_ONLY"),
        ("MINOR_CONCERNS", "CANDIDATE_SHARED", "CANDIDATE_SLAM_ONLY"),
        ("NO_MATERIAL_CONCERN", "CANDIDATE_SHARED", "CANDIDATE_SHARED"),
    ],
)
def test_bank_gate_per_reliability_input(flag: str, b_op: str, c_op: str) -> None:
    assert _status("A_permissive", PNA, "NO_MATERIAL_CONCERN", flag, applicable_en=True)[
        "shared_operational"
    ] == ("CANDIDATE_SHARED")
    assert (
        _status("B_intermediate", PNA, "NO_MATERIAL_CONCERN", flag, applicable_en=True)[
            "shared_operational"
        ]
        == b_op
    )
    assert (
        _status("C_conservative", PNA, "NO_MATERIAL_CONCERN", flag, applicable_en=True)[
            "shared_operational"
        ]
        == c_op
    )


def test_status_counts_and_attribution() -> None:
    def st(train: str, op: str) -> dict[str, str]:
        return {"supervised_training": train, "predictive_evaluation": train, "recommendation_bank": "CANDIDATE",
                "shared_operational": op}  # fmt: skip

    hist = {
        n: {FIA: st("SEMANTIC_REVIEW_REQUIRED", "SEMANTIC_REVIEW_REQUIRED")} for n in el.SCENARIOS
    }
    same = {
        n: {FIA: st("SEMANTIC_REVIEW_REQUIRED", "SEMANTIC_REVIEW_REQUIRED")} for n in el.SCENARIOS
    }
    moved = {n: {FIA: st("CANDIDATE", "CANDIDATE_SLAM_ONLY")} for n in el.SCENARIOS}
    by_input = {
        "i_carryover_g5": same,
        "ii_reassessed": moved,
        "iii_retrospective_mechanical": moved,
    }
    assert el.status_counts(hist["B_intermediate"])["review"] == 1
    assert el.status_counts(moved["B_intermediate"]) == {"training": 1, "shared": 0, "slam_only": 1, "bank_only": 0,
                                                         "review": 0, "insufficient": 0}  # fmt: skip
    ch = el.attribute_changes(hist, by_input)
    assert ch and {r["attribution"] for r in ch} == {"RELIABILITY_INPUT"}
    assert {r["reliability_input"] for r in ch} == {"ii_reassessed", "iii_retrospective_mechanical"}
    by_input_ev = {
        "i_carryover_g5": moved,
        "ii_reassessed": moved,
        "iii_retrospective_mechanical": moved,
    }
    assert {r["attribution"] for r in el.attribute_changes(hist, by_input_ev)} == {
        "EVIDENCE (annotation remediation)"
    }


def test_g5_historical_expectation_matches_specification() -> None:
    assert el.G5_HISTORICAL_EXPECTED["B_intermediate"] == {"training": 26, "shared": 21, "slam_only": 5,
                                                           "bank_only": 9, "review": 1, "insufficient": 2}  # fmt: skip


# ------------------------------------------------------------------------------------- matrix completeness
def _row(s: str, **over: Any) -> dict[str, Any]:
    r: dict[str, Any] = {"subject_id": s, "category": "CANDIDATE_SHARED", "preliminary_training_eligibility": "CANDIDATE",
                         "preliminary_evaluation_eligibility": "CANDIDATE", "preliminary_bank_eligibility": "CANDIDATE",
                         "reliability_slam_ii": "MINOR_CONCERNS", "reliability_staple_ii": "NA", "slam_events": 3,
                         "top10pct_share": None, "policy_status": el.STATUS}  # fmt: skip
    r.update(over)
    return r


def test_matrix_complete_38_rows() -> None:
    assert el.matrix_problems([_row(f"s{i}") for i in range(38)]) == []


def test_matrix_problems_detected() -> None:
    rows = [_row(f"s{i}") for i in range(37)]
    assert any("expected 38" in p for p in el.matrix_problems(rows))
    rows.append(_row("bad", category="CANDIDATE"))
    assert any("category" in p for p in el.matrix_problems(rows))
    rows[-1] = _row("bad", reliability_slam_ii="FINE")
    assert any("reliability_slam_ii" in p for p in el.matrix_problems(rows))
    rows[-1] = _row("bad", slam_events=None)
    assert any("empty slam_events" in p for p in el.matrix_problems(rows))
    rows[-1] = _row("bad", policy_status="FROZEN")
    assert any("policy_status" in p for p in el.matrix_problems(rows))


# ------------------------------------------------------------------------------------- not-frozen guard
def _draft() -> dict[str, Any]:
    doc: dict[str, Any] = {"schema": el.MANIFEST_SCHEMA, "status": el.STATUS, "recommended_scenario": "B_intermediate",
                           "dispositions": {"a": {"training": "CANDIDATE"}}}  # fmt: skip
    doc["semantic_fingerprint"] = {"value": el.semantic_fingerprint(doc)}
    doc["generated_at"] = "2026-01-01T00:00:00+00:00"
    doc["operational"] = {"x": 1}
    return doc


def _approval(draft: dict[str, Any], **over: Any) -> dict[str, Any]:
    a: dict[str, Any] = {"decision": "APPROVED", "approved_by": "researcher", "approved_at": "2026-12-01",
                         "verbatim_answer_sha256": "0" * 64,
                         "approved_semantic_fingerprint": draft["semantic_fingerprint"]["value"],
                         "decisions": {k: "x" for k in el.REQUIRED_DECISIONS}}  # fmt: skip
    a.update(over)
    return a


def test_freeze_refuses_without_approval() -> None:
    d = _draft()
    bad_records: tuple[dict[str, Any] | None, ...] = (None, {})
    for bad in bad_records:
        with pytest.raises(PermissionError, match="no researcher approval"):
            el.freeze_manifest(d, bad)


@pytest.mark.parametrize(
    "over",
    [
        {"decision": "REJECTED"},
        {"approved_semantic_fingerprint": "f" * 64},
        {"decisions": {"scenario": "B"}},
        {"verbatim_answer_sha256": ""},
    ],
)
def test_freeze_refuses_incomplete_or_mismatched_approval(over: dict[str, Any]) -> None:
    d = _draft()
    with pytest.raises(PermissionError):
        el.freeze_manifest(d, _approval(d, **over))


def test_freeze_refuses_tampered_or_non_draft() -> None:
    d = _draft()
    d["recommended_scenario"] = "A_permissive"
    with pytest.raises(PermissionError, match="does not match"):
        el.freeze_manifest(d, _approval(d))
    d = _draft()
    d["status"] = "FROZEN_PRELIMINARY"
    with pytest.raises(PermissionError, match="expected PROPOSED_NOT_FROZEN"):
        el.freeze_manifest(d, _approval(d))


def test_freeze_with_explicit_approval_and_status_constant() -> None:
    d = _draft()
    f = el.freeze_manifest(d, _approval(d))
    assert (
        f["status"] == el.FROZEN_STATUS
        and f["semantic_fingerprint"]["draft_value"] == d["semantic_fingerprint"]["value"]
    )
    assert d["status"] == el.STATUS == "PROPOSED_NOT_FROZEN"
    assert "generated_at" not in f and "operational" not in f


# ------------------------------------------------------------------------------------- fingerprint determinism
def test_semantic_fingerprint_is_deterministic_and_ignores_volatile_fields() -> None:
    a = _draft()
    b = _draft()
    b["generated_at"] = "2030-01-01T00:00:00+00:00"
    b["operational"] = {"y": 2}
    assert el.semantic_fingerprint(a) == el.semantic_fingerprint(b)
    reordered = dict(reversed(list(a.items())))
    assert el.semantic_fingerprint(reordered) == el.semantic_fingerprint(a)
    b["dispositions"] = {"a": {"training": "INSUFFICIENT_SUPPORT"}}
    assert el.semantic_fingerprint(a) != el.semantic_fingerprint(b)


def test_main_never_freezes() -> None:
    import inspect

    src = inspect.getsource(el.main) + inspect.getsource(el.package) + inspect.getsource(el.compute)
    assert "freeze_manifest" not in src
