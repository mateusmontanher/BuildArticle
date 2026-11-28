"""Synthetic G6.8 audit tests, with no protected inputs."""

import hashlib
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from g6_g68_integrity import (  # noqa: E402
    TABLE_ORDER,
    canonical,
    event_pattern,
    logical_fingerprint,
    ordered_mask,
    structural_issues,
)
from g6_g68_statistics import concentration, distribution, sensitivity  # noqa: E402

TOKENS = [
    {
        "token_id": "synthetic01",
        "head": "2",
        "surface": "One",
        "pos": "NUM",
        "morph": "_",
        "dependency": "nummod",
        "outcome": 1,
    },
    {
        "token_id": "synthetic02",
        "head": "0",
        "surface": "thing",
        "pos": "NOUN",
        "morph": "_",
        "dependency": "root",
        "outcome": 0,
    },
]


def test_independent_pattern_binds_token_mask_candidates_and_revisions() -> None:
    payload = {"tokens": TOKENS, "header": {"format": "synthetic"}, "prompt": "Synthetic"}

    def fp(subjects: list[str], revision: str) -> bytes:
        return hashlib.sha256(canonical(event_pattern(payload, subjects, revision, "v1"))).digest()

    assert structural_issues(TOKENS) == set()
    fingerprint = fp(["subject"], "v1")
    assert fingerprint != fp(["other"], "v1")
    assert fingerprint != fp(["subject"], "v2")
    payload["tokens"] = [{**TOKENS[0], "outcome": 0}, TOKENS[1]]
    assert fingerprint != fp(["subject"], "v1")


def test_quarantine_reasons_and_invalid_binary() -> None:
    assert structural_issues([{**TOKENS[0], "head": "1"}, TOKENS[1]]) == {"cycle", "self_head"}
    assert structural_issues([{**TOKENS[0], "head": "9"}, TOKENS[1]]) == {
        "head_references_absent_position",
    }
    with pytest.raises(ValueError, match="invalid token label"):
        ordered_mask([{**TOKENS[0], "outcome": True}])


def test_logical_digest_is_ordered_and_detects_content_changes() -> None:
    with sqlite3.connect(":memory:") as db:
        for spec, order in TABLE_ORDER:
            table = spec.split()[0]
            db.execute(f"CREATE TABLE {table} ({order.replace(',', ' TEXT,')} TEXT)")
        db.execute("INSERT INTO metadata VALUES ('status'),('schema')")
        db.execute("INSERT INTO annotations VALUES ('b'),('a')")
        first = logical_fingerprint(db)
        db.execute("DELETE FROM annotations")
        db.execute("INSERT INTO annotations VALUES ('a'),('b')")
        assert logical_fingerprint(db) == first
        db.execute("UPDATE annotations SET prompt_key='c' WHERE prompt_key='b'")
        assert logical_fingerprint(db) != first


def test_longitudinal_zero_depth_denominator_and_concentration() -> None:
    values = [1, 4, 9, 19, 49, 50]
    result = distribution(values, 8)
    assert result["depth_intervals"] == {
        "0": 2,
        "1-4": 2,
        "5-9": 1,
        "10-19": 1,
        "20-49": 1,
        "50+": 1,
    }
    assert result["quantiles_nearest_rank"]["0.5"] == 4
    assert concentration([0, 2, 2])["effective_units_inverse_simpson"] == 2
    with pytest.raises(ValueError, match="denominator"):
        distribution(values, 2)


def test_sensitivity_masks_exposure_and_keeps_binary_denominator() -> None:
    rows: list[dict[str, Any]] = [
        {
            "n": 3,
            "np5": 1,
            "operational_y": 0,
            "abstain_y": None,
            "abstain_partial_y": None,
            "primary_y": None,
        },
        {
            "n": 1,
            "np5": 0,
            "operational_y": None,
            "abstain_y": 1,
            "abstain_partial_y": 1,
            "primary_y": 1,
        },
        {
            "n": 2,
            "np5": 0,
            "operational_y": None,
            "abstain_y": 0,
            "abstain_partial_y": None,
            "primary_y": 0,
        },
    ]
    result = sensitivity(rows)
    assert result["hybrid_unmasked_unmasked"]["correct"] == 5
    assert result["primary_y_masked"]["coverage"] == 0.5
    assert result["hybrid_partial_masked"]["correct"] == 0
    assert result["hybrid_partial_masked"]["error"] == 1
