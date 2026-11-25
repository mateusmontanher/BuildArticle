"""C0.6.4 / G5: focused tests on synthetic data (no corpus text, no outcome, no model call)."""

import json
import sqlite3
from collections import Counter
from pathlib import Path

import pytest

from buildarticle.data.c064.g5 import access, coverage, metrics, policy, review, sampling, semantic
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5 import cooccurrence as co
from buildarticle.data.c064.g5 import longitudinal as lg
from buildarticle.data.c064.g5.dataset import Data, Slam, Taxonomy

IDS = ["x.a", "x.b", "x.c", "x.es_only"]


def _tax() -> Taxonomy:
    by_id = {
        s: {"subject_id": s, "domain": "x", "cross_language_equivalence_status": "language_specific" if s == "x.es_only"
            else "shared_equivalent", "recommendation_candidate": "candidate", "remaining_limitations": ""}
        for s in IDS
    }
    return Taxonomy(raw={}, sha256="0", ids=IDS, by_id=by_id,
                    applicable={"es": frozenset(IDS), "en": frozenset(IDS[:3])}, shared_candidates=IDS[:3])


def ev(i: int, u: str, item: str, pk: str, days: float, order: int, split: str = "train") -> access.Event:
    return access.Event(f"e{i}", u, item, pk, split, "lesson", days, order, False)


def _data() -> Data:
    # prompts: p1 {a,b}, p2 {a}, p3 {} (valid none), p4 {c, es_only}
    a1 = access.Annotations("A1")
    for pk, subs in {"p1": {"x.a", "x.b"}, "p2": {"x.a"}, "p3": set(), "p4": {"x.c", "x.es_only"}}.items():
        a1.subjects[pk] = frozenset(subs)
        a1.status[pk] = "classified" if subs else "none"
        a1.evidence[pk] = {s: [] for s in subs}
    a2 = access.Annotations("A2")
    for pk, subs in {"q1": {"x.a"}, "q2": {"x.a", "x.b"}, "q3": set()}.items():
        a2.subjects[pk] = frozenset(subs)
        a2.status[pk] = "classified" if subs else "none"
        a2.evidence[pk] = {}
    events = [
        ev(1, "u1", "i1", "p1", 0.0, 1), ev(2, "u1", "i2", "p2", 0.0, 2), ev(3, "u1", "i1", "p1", 1.5, 3),
        ev(4, "u1", "i3", "p3", 2.2, 4), ev(5, "u2", "i4", "p4", 0.0, 1), ev(6, "u2", "i2", "p2", 3.0, 2, "dev"),
        ev(7, "u3", "i3", "p3", 0.0, 1),
    ]
    item_to_prompt = {e.item: e.prompt_key for e in events}
    slam = Slam(events, sorted({e.student_id for e in events}), item_to_prompt, Counter(e.prompt_key for e in events),
                Counter(e.item for e in events))
    return Data(tax=_tax(), slam=slam, staple_items={"s1": "q1", "s2": "q2", "s3": "q3"}, ann={"A1": a1, "A2": a2})


# ------------------------------------------------------------------------------------------ sampling
def test_sampling_is_deterministic_and_without_replacement() -> None:
    pop = [f"k{i}" for i in range(500)]
    a = sampling.probabilistic(pop, 100, "A:A1")
    assert a == sampling.probabilistic(list(reversed(pop)), 100, "A:A1")
    assert len(set(a)) == 100 and set(a) <= set(pop)
    assert a != sampling.probabilistic(pop, 100, "A:A2")
    with pytest.raises(ValueError):
        sampling.probabilistic(pop, 501, "A:A1")
    with pytest.raises(ValueError):
        sampling.probabilistic(["k", "k"], 1, "A:A1")


def test_review_requests_are_deduplicated_but_membership_kept() -> None:
    plan = {"review_requests": {"A1:k1": {"phase": "A1", "prompt_key": "k1", "membership": ["A", "C"]}}}
    idx = sampling.membership_index(plan)
    assert idx("A1", "k1") == ["A", "C"] and idx("A1", "zz") == []


def test_probabilistic_and_targeted_denominators_are_separate() -> None:
    rows = metrics.pair_rows([
        {"request": "A1:1", "phase": "A1", "membership": ["A"], "production": ["x.a"], "reviewer": ["x.a"], "ambiguous": []},
        {"request": "A1:2", "phase": "A1", "membership": ["B:risk_pos:a"], "production": ["x.a"], "reviewer": [], "ambiguous": []},
        {"request": "A1:3", "phase": "A1", "membership": ["A", "C"], "production": [], "reviewer": [], "ambiguous": []},
    ])
    st = semantic.strata(rows, "A1")
    assert len(st["A_probabilistic"]) == 2 and len(st["B_targeted"]) == 1 and len(st["C_known_g4"]) == 1
    agg = metrics.aggregate(st["A_probabilistic"], IDS, probabilistic=True, seed=1)
    assert agg["exact_set_agreement"] == 1.0 and "exact_set_agreement_ci95_wilson" in agg
    assert "exact_set_agreement_ci95_wilson" not in metrics.aggregate(st["B_targeted"], IDS, probabilistic=False, seed=1)


def test_empty_set_jaccard_is_one_and_wilson_bounds() -> None:
    assert metrics.jaccard([], []) == 1.0
    assert metrics.jaccard(["a"], []) == 0.0
    assert metrics.jaccard(["a", "b"], ["a"]) == 0.5
    lo, hi = metrics.wilson(91, 100)
    assert lo is not None and hi is not None and lo < 0.91 < hi
    assert metrics.wilson(0, 0) == (None, None)


def test_undefined_conditional_probability_is_na_not_zero() -> None:
    s = co.pair_stats(0, 0, 0, 10)
    assert s["p_b_given_a"] is None and s["p_a_given_b"] is None and s["jaccard"] is None and s["phi"] is None
    assert c.cell(None) == "NA"


# ------------------------------------------------------------------------------------------ boundaries
def test_language_applicability_enforced_in_review_validation() -> None:
    ok, errs = review.validate_line(
        {"item_id": "r1", "status": "classified", "subjects": [{"subject_id": "x.es_only", "evidence": [{"text": "hola"}]}],
         "ambiguous": [], "uncertainty": ""}, "hola", "en", frozenset(IDS[:3]))
    assert ok is None and any("not applicable" in e for e in errs)
    ok2, _ = review.validate_line(
        {"item_id": "r1", "status": "classified", "subjects": [{"subject_id": "x.a", "evidence": [{"text": "hola"}]}],
         "ambiguous": [], "uncertainty": ""}, "hola amigo", "en", frozenset(IDS[:3]))
    assert ok2 is not None and ok2["subjects"] == ["x.a"]
    bad, errs = review.validate_line(
        {"item_id": "r1", "status": "classified", "subjects": [{"subject_id": "x.a", "evidence": [{"text": "adios"}]}],
         "ambiguous": [], "uncertainty": ""}, "hola", "es", frozenset(IDS))
    assert bad is None and any("verbatim" in e for e in errs)


def test_reserved_and_outcome_files_are_refused() -> None:
    for name in ("slam/outcomes/slam_train_outcomes.csv.gz", "slam/events/slam_events_validation.csv.gz",
                 "slam/events/slam_events_test.csv.gz"):
        with pytest.raises(access.BoundaryViolation):
            access.guard_path(Path("data") / name)
    assert access.guard_path(Path("data/slam/events/slam_events_train.csv.gz"))


def test_outcome_fields_never_in_the_projection() -> None:
    assert not any(m in k for k in access.EVENT_ALLOWLIST for m in access.FORBIDDEN_FIELD_MARKERS)
    with pytest.raises(access.BoundaryViolation):
        access.check_header(["label", *access.EVENT_ALLOWLIST], (*access.EVENT_ALLOWLIST, "label"))
    with pytest.raises(ValueError):
        access.check_header(["event_id"])


def test_store_is_opened_read_only(tmp_path: Path) -> None:
    db = tmp_path / "s.sqlite"
    sqlite3.connect(db).execute("CREATE TABLE t(x)").connection.commit()
    cx = access.connect_ro(db)
    with pytest.raises(sqlite3.OperationalError):
        cx.execute("INSERT INTO t VALUES (1)")
    cx.close()


# ------------------------------------------------------------------------------------------ coverage
def test_coverage_reconciles_and_counts_unique_events_once() -> None:
    d = _data()
    rows = {r["subject_id"]: r for r in coverage.subject_coverage(d)}
    assert rows["x.a"]["slam_prompts"] == 2 and rows["x.a"]["slam_events"] == 4 and rows["x.a"]["slam_students"] == 2
    assert rows["x.b"]["slam_events"] == 2 and rows["x.b"]["slam_exclusive_prompts"] == 0
    assert rows["x.a"]["slam_exclusive_prompts"] == 1 and rows["x.a"]["slam_multilabel_prompts"] == 1
    # multilabel incidences exceed unique events; union coverage does not
    assert sum(r["slam_events"] for r in rows.values()) == 8 > 7 - 2
    assert rows["x.es_only"]["staple_status"] == "NOT_APPLICABLE"
    assert rows["x.c"]["staple_status"] == "APPLICABLE_NOT_OBSERVED" and rows["x.c"]["slam_status"] == "OBSERVED"
    dist = coverage.distribution(d, list(rows.values()))
    assert dist["label_density_SLAM_event"]["n"] == 7 and dist["label_density_SLAM_event"]["valid_none"] == 2


# ------------------------------------------------------------------------------------------ longitudinal
def test_exposure_matrix_ties_zero_students_and_concentration() -> None:
    d = _data()
    ex = lg.build(d)
    assert ex.pairs["x.a"]["u1"].n == 3 and ex.pairs["x.a"]["u2"].n == 1 and "u3" not in ex.pairs["x.a"]
    assert ex.chronology["consecutive_equal_days_ties"] == 1 and ex.chronology["days_decreasing_along_order"] == 0
    assert ex.provider_train_counts["x.a"]["u2"] == 0  # the dev-file event is excluded from the provider-train view
    s = {r["subject_id"]: r for r in lg.summaries(d, ex)["exposure"]}
    assert s["x.a"]["students_ge_1_exposures"] == 2 and s["x.a"]["zero_exposure_share"] == pytest.approx(1 / 3)
    conc = {r["subject_id"]: r for r in lg.summaries(d, ex)["concentration"]}
    assert conc["x.a"]["n_eff_concentration"] == pytest.approx(16 / 10)
    assert conc["x.es_only"]["n_eff_concentration"] == pytest.approx(1.0)
    empty = {r["subject_id"]: r for r in lg.summaries(d, ex)["concentration"]}
    d.ann["A1"].subjects["p4"] = frozenset()
    ex2 = lg.build(d)
    conc2 = {r["subject_id"]: r for r in lg.summaries(d, ex2)["concentration"]}
    assert conc2["x.c"]["n_eff_concentration"] is None and empty["x.c"]["total_exposures"] == 1


def test_temporal_support_and_horizon() -> None:
    d = _data()
    ex = lg.build(d)
    t = {r["subject_id"]: r for r in lg.summaries(d, ex)["temporal"]}
    assert t["x.a"]["students_ge_2_active_days"] == 1  # u1 on days 0 and 1; u2 only day 3
    # u1 sequence: p1(a) p2(a) p1(a) p3() ; positions 0..3; next-1 exposure to a at t=0,1
    h = lg.horizon_support(ex.pairs["x.a"], ex.seq_len, 1)
    assert h["positions_with_future_exposure"] == 3  # u1 t=0,1 ; u2 t=0 (p4 then p2)
    assert h["positions_with_prior_and_future_exposure"] == 2


# ------------------------------------------------------------------------------------------ co-occurrence
def test_pairwise_cooccurrence_and_identical_columns() -> None:
    d = _data()
    rows = {(r["subject_a"], r["subject_b"]): r for r in co.pairwise(d, "SLAM_prompt")}
    ab = rows[("x.a", "x.b")]
    assert (ab["joint"], ab["a_only"], ab["b_only"], ab["joint_absence"]) == (1, 1, 0, 2)
    assert ab["p_a_given_b"] == 1.0 and ab["p_b_given_a"] == 0.5
    flags = {(f["subject_a"], f["subject_b"]): f["flags"] for f in co.redundancy_flags(list(rows.values()))}
    assert "identical_columns" in flags[("x.c", "x.es_only")]
    ev_rows = {(r["subject_a"], r["subject_b"]): r for r in co.pairwise(d, "SLAM_event")}
    assert ev_rows[("x.a", "x.b")]["joint"] == 2 and ev_rows[("x.a", "x.b")]["units"] == 7


# ------------------------------------------------------------------------------------------ policy
def test_sensitivity_monotone_and_union_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    d = _data()
    ex = lg.build(d)
    cov = {r["subject_id"]: r for r in coverage.subject_coverage(d)}
    grid = policy.support_grid(d, ex)
    covg = policy.Coverage(d, ex)
    u = covg.slam(frozenset({"x.a", "x.b"}))
    assert u["event_coverage"] == pytest.approx(4 / 7)  # unique events carrying a OR b
    assert u["student_coverage"] == pytest.approx(2 / 3)
    monkeypatch.setitem(c.CONFIG, "sensitivity_grid", {"min_students": [1, 2, 3], "min_exposures_per_student": [1, 2],
                                                        "min_active_days": [1, 2], "min_staple_exercises": [1, 2]})
    monkeypatch.setattr(policy, "E_LEVELS", (1, 2))
    monkeypatch.setattr(policy, "D_LEVELS", (1, 2))
    grid = policy.support_grid(d, ex)
    rows = policy.sensitivity(d, grid, cov, covg)
    assert policy.monotonicity(rows)["violations"] == 0
    first = rows[0]
    assert first["training_subjects_retained"] == 4


# ------------------------------------------------------------------------------------------ review gate and budget
def test_external_review_requires_authorisation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review, "AUTH_PATH", tmp_path / "missing.json")
    with pytest.raises(review.AuthorisationMissing):
        review.prepare_batch("b1", "primary", "es", [("A1:k", "hola")], {}, root=tmp_path, ledger=tmp_path / "l.jsonl")
    assert not (tmp_path / "b1").exists()
    (tmp_path / "auth.json").write_text(json.dumps({"status": "RECORDED", "reviewer": "haiku"}), encoding="utf-8")
    monkeypatch.setattr(review, "AUTH_PATH", tmp_path / "auth.json")
    with pytest.raises(review.AuthorisationMissing):
        review.require_authorisation()


def test_review_budget_enforced() -> None:
    b = {"max_primary": 2, "max_technical_retries": 1, "absolute_ceiling": 3, "max_retries_per_primary": 1}
    done = [{"request": "r1", "kind": "primary"}, {"request": "r2", "kind": "primary"}]
    with pytest.raises(review.BudgetExceeded):
        review.check_budget(done, [{"request": "r3", "kind": "primary"}], b)
    with pytest.raises(review.BudgetExceeded):
        review.check_budget(done[:1], [{"request": "r1", "kind": "primary"}], b)
    review.check_budget(done, [{"request": "r1", "kind": "retry"}], b)
    with pytest.raises(review.BudgetExceeded):
        review.check_budget([*done, {"request": "r1", "kind": "retry"}], [{"request": "r1", "kind": "retry"}],
                            {**b, "max_technical_retries": 5, "absolute_ceiling": 9})


def test_reliability_flag_rule() -> None:
    assert semantic.reliability_flag(Counter({"production_omission": 3}), 10, 40) == "SEMANTIC_REVIEW_REQUIRED"
    assert semantic.reliability_flag(Counter({"production_false_inclusion": 1}), 4, 3) == "MINOR_CONCERNS"
    assert semantic.reliability_flag(Counter(), 0, 0) == "NO_REVIEW_EVIDENCE"
    assert semantic.reliability_flag(Counter(), 5, 5) == "NO_MATERIAL_CONCERN"


def test_protected_artifact_integrity_check_detects_change(tmp_path: Path) -> None:
    p = tmp_path / "f.bin"
    p.write_bytes(b"abc")
    before = c.sha256_file(p)
    p.write_bytes(b"abd")
    assert c.sha256_file(p) != before


def test_config_fingerprint_is_stable() -> None:
    assert c.config_fingerprint() == c.config_fingerprint()
    assert c.CONFIG["policy_status"] == "PROPOSED_NOT_FROZEN"
