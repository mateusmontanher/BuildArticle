"""C2 preprocessing isolation, decision gating, fail-closed access and store guards (synthetic)."""

from __future__ import annotations

import json
import random
import sqlite3
from contextlib import closing
from fractions import Fraction
from pathlib import Path

import pytest

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c1.contract import P_FEATURES
from buildarticle.data.c2 import contract as c2
from buildarticle.data.c2.access import AccessError, imputed_duration_seconds, verify_pinned
from buildarticle.data.c2.decisions import (
    EXPOSURE_PREDICATE,
    Fallback,
    PriorVariant,
    load_decisions,
)
from buildarticle.data.c2.materialize import (
    DDL,
    attribution_policy,
    canonical_row,
    logical_fingerprints,
)
from buildarticle.data.c2.preprocessing import PriorTotals, fit_mean, fit_median
from buildarticle.data.c2.store import C2Store

# --------------------------------------------------------------------------- contract


def test_model_features_are_the_frozen_c1_vector_without_r() -> None:
    assert c2.MODEL_FEATURES == P_FEATURES == ("alpha", "e_star", "v", "t")
    assert "r" not in c2.MODEL_FEATURES and c2.TARGET not in c2.MODEL_FEATURES


def test_imputed_duration_is_the_c1_1_mean() -> None:
    assert imputed_duration_seconds() == float(Fraction(14_340_321, 522_827))
    assert imputed_duration_seconds() == pytest.approx(27.4284246988, abs=1e-10)


# --------------------------------------------------------------------------- priors


def test_global_prior_and_loso_definition() -> None:
    totals = PriorTotals(errors=110_244, outcomes=1_291_189)
    assert totals.global_prior() == 110_244 / 1_291_189
    assert totals.loso_prior(10, 100) == float(Fraction(110_234, 1_291_089))


def test_loso_prior_is_independent_of_the_students_own_outcomes() -> None:
    """Flipping any of u's outcomes moves E and E_u together, leaving pi_-u unchanged."""
    rng = random.Random(7)
    for _ in range(200):
        others = [rng.random() < 0.1 for _ in range(rng.randint(5, 50))]
        own = [rng.random() < 0.3 for _ in range(rng.randint(1, 20))]
        flipped = [not o for o in own]
        a = PriorTotals(sum(others) + sum(own), len(others) + len(own))
        b = PriorTotals(sum(others) + sum(flipped), len(others) + len(flipped))
        assert a.loso_prior(sum(own), len(own)) == b.loso_prior(sum(flipped), len(flipped))


def test_global_prior_dependence_is_bounded_and_documented() -> None:
    # The approved global prior moves by at most 1/N when one target flips (documented).
    n = 1_291_189
    a, b = PriorTotals(110_244, n), PriorTotals(110_245, n)
    assert abs(a.global_prior() - b.global_prior()) == pytest.approx(1 / n)


def test_prior_inputs_validated() -> None:
    with pytest.raises(ValueError):
        PriorTotals(5, 0).global_prior()
    with pytest.raises(ValueError):
        PriorTotals(5, 10).loso_prior(1, 10)


def test_fill_statistics_are_order_independent() -> None:
    values = [0.1, 1e16, -1e16, 3.3, 27.4284246988] * 3
    shuffled = values[::-1]
    assert fit_mean(values).value == fit_mean(shuffled).value
    assert fit_median([3.0, 1.0, 2.0]).value == 2.0
    with pytest.raises(ValueError):
        fit_mean([])
    with pytest.raises(ValueError):
        fit_mean([float("nan")])


# --------------------------------------------------------------------------- decisions gating


def _write_decisions(path: Path, **overrides: object) -> None:
    doc: dict[str, object] = {
        "schema": "c2-residual-decisions-v1",
        "status": "APPROVED",
        "approved_on": "2026-11-29",
        "source": "synthetic test",
        "decisions": {
            "first_supervised_observation": "INCLUDE_COLD_START",
            "alpha_prior_training_rows": "GLOBAL_TRAIN_PRIOR",
            "t_unavailable_projection": "TRAIN_MEAN_OF_AVAILABLE",
            "v_unavailable_projection": "TRAIN_MEAN_OF_AVAILABLE",
            "exposure_predicate": EXPOSURE_PREDICATE,
        },
    }
    doc.update(overrides)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_decisions_missing_means_factual_only(tmp_path: Path) -> None:
    assert load_decisions(tmp_path / "absent.json") is None


def test_decisions_require_approval(tmp_path: Path) -> None:
    path = tmp_path / "d.json"
    _write_decisions(path, status="PROPOSED")
    with pytest.raises(ValueError):
        load_decisions(path)
    _write_decisions(path)
    d = load_decisions(path)
    assert d is not None and d.include_first_observation
    assert d.prior is PriorVariant.GLOBAL and d.t_fallback is Fallback.TRAIN_MEAN


# --------------------------------------------------------------------------- fail-closed access


def test_pinned_inputs_fail_closed_on_missing_or_tampered_files(tmp_path: Path) -> None:
    with pytest.raises(AccessError):
        verify_pinned(tmp_path)
    for rel in c2.PINNED_INPUTS:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"tampered")
    with pytest.raises(AccessError):
        verify_pinned(tmp_path)


@pytest.mark.parametrize(
    "path",
    [
        "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz",
        "data/processed/m1_1_c064_g1/slam/events/slam_events_test.csv.gz",
        "datasets/en_es.slam.20190204.test.key",
    ],
)
def test_holdout_paths_are_refused_inside_the_c2_audit_block(path: str) -> None:
    with outcome_guard.outcome_audit(), pytest.raises(outcome_guard.OutcomeAccessViolation):
        open(outcome_guard.ROOT / path, "rb")  # noqa: SIM115 - refused before any OS call


def test_attribution_policy_rejects_events_without_candidates() -> None:
    assert attribution_policy("ERROR_SEMANTIC") == "ABSTAIN"
    assert attribution_policy("FULLY_CORRECT_DETERMINISTIC") == "OPTIMISTIC_DETERMINISTIC_CORRECT"
    with pytest.raises(ValueError):
        attribution_policy("NO_CANDIDATES")


# --------------------------------------------------------------------------- store


def _tiny_store(path: Path, status: str = "COMPLETE") -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(DDL)
        db.executemany(
            "INSERT INTO metadata VALUES (?,?)",
            [("status", status), ("model_features", json.dumps(list(P_FEATURES)))],
        )


def test_logical_fingerprint_is_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sqlite3", tmp_path / "b.sqlite3"
    _tiny_store(a)
    _tiny_store(b)
    with closing(sqlite3.connect(a)) as x, closing(sqlite3.connect(b)) as y:
        assert logical_fingerprints(x) == logical_fingerprints(y)
    assert canonical_row((1, 0.1, None, "é")) == '[1,0.1,null,"é"]'


def test_store_refuses_incomplete_revision(tmp_path: Path) -> None:
    path = tmp_path / "s.sqlite3"
    _tiny_store(path, status="FACTUAL_ONLY_PENDING_DECISIONS")
    with pytest.raises(ValueError):
        C2Store(path)
    with C2Store(path, require_complete=False) as store:
        assert store.pairs() == []


def test_store_exports_only_inside_the_restricted_tree(tmp_path: Path) -> None:
    path = tmp_path / "s.sqlite3"
    _tiny_store(path)
    with C2Store(path) as store, pytest.raises(PermissionError):
        store.export_pair_csv("u", "c", tmp_path / "leak.csv")
