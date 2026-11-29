"""C1 closure: the frozen four-feature P contract (ADR-0023)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from buildarticle.config import load_config
from buildarticle.data.c1 import contract
from buildarticle.data.c1.contract import (
    FEATURE_RULES,
    GATES,
    P_FEATURE_SYMBOLS,
    P_FEATURES,
    REMOVED,
    REMOVED_FEATURES,
    canonical_json,
    contract_document,
    contract_fingerprint,
    require_p_features,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/manifests/c1_contract_v1.json"


def test_canonical_vector_names_order_and_symbols() -> None:
    assert P_FEATURES == ("alpha", "e_star", "v", "t")
    assert P_FEATURE_SYMBOLS == ("alpha", "E*", "V", "T")
    assert tuple(rule.name for rule in FEATURE_RULES) == P_FEATURES
    assert tuple(rule.symbol for rule in FEATURE_RULES) == P_FEATURE_SYMBOLS


def test_r_is_removed_and_documented_as_conditional_extension() -> None:
    assert REMOVED_FEATURES == ("r",)
    assert "r" not in P_FEATURES and "R" not in P_FEATURE_SYMBOLS
    (removed,) = REMOVED
    assert removed.status == "REMOVED_FROM_ACTIVE_ARCHITECTURE"
    assert "0 of 1,291,189" in removed.evidence
    assert "certif" in removed.reintroduction_condition


@pytest.mark.parametrize(
    "names",
    [
        ("alpha", "e_star", "t", "v", "r"),
        ("alpha", "e_star", "v", "t", "r"),
        ("alpha", "e_star", "t", "v"),
        ("e_star", "alpha", "v", "t"),
        ("alpha", "e_star", "v"),
    ],
)
def test_require_p_features_rejects_anything_but_the_four_vector(names: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        require_p_features(names)


def test_require_p_features_accepts_the_canonical_vector() -> None:
    assert require_p_features(["alpha", "e_star", "v", "t"]) == P_FEATURES


def test_gate_matrix_is_complete_and_approved() -> None:
    assert [gate.gate for gate in GATES] == [f"C1-{x}" for x in "ABCDEF"]
    assert all(gate.status.startswith("APPROVED") for gate in GATES)
    assert {gate.gate: gate.status for gate in GATES}["C1-C"] == "APPROVED_R_REMOVED"


def test_update_rules_follow_c1b_c1e_c1f() -> None:
    rules = {rule.name: rule for rule in FEATURE_RULES}
    assert "observed primary outcome" in rules["alpha"].updated_by
    assert "with or without observed outcome" in rules["e_star"].updated_by
    assert "with or without outcome" in rules["t"].updated_by
    assert "no transition with unidentifiable order" in rules["v"].updated_by
    assert "Sensitivity only: V_corrected = V - 2p(1-p)" in rules["v"].definition
    assert "(errors + m * pi_train) / (outcomes + m), m = 5" in rules["alpha"].definition
    assert "14,340,321 / 522,827" in rules["t"].definition


def test_config_and_contract_agree() -> None:
    assert load_config().locked.p_features.vector == P_FEATURES


def test_fingerprint_is_sha256_of_canonical_document() -> None:
    expected = hashlib.sha256(canonical_json(contract_document()).encode("utf-8")).hexdigest()
    assert contract_fingerprint() == expected


def test_frozen_manifest_matches_the_module() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["status"] == "C1_COMPLETE"
    assert manifest["contract_version"] == contract.CONTRACT_VERSION
    assert manifest["contract"] == contract_document()
    assert manifest["contract_fingerprint"] == contract_fingerprint()
    assert manifest["p_features"] == list(P_FEATURES)
    assert manifest["config"]["config_hash"] == load_config().config_hash()
    assert manifest["c1_r_evidence"]["r_available_under_approved_rule"] == 0
    assert manifest["c1_r_evidence"]["positions"] == 1291189


def test_no_active_component_carries_r_conventions() -> None:
    historical = {ROOT / "src/buildarticle/data/micro_pilot_ml.py"}
    offenders = [
        path.relative_to(ROOT).as_posix()
        for base in (ROOT / "src", ROOT / "configs")
        for path in base.rglob("*")
        if path.suffix in {".py", ".toml"}
        and path not in historical
        and any(
            token in path.read_text(encoding="utf-8")
            for token in ("r_before_comparable_pair", "lesson_delta")
        )
    ]
    assert offenders == []
