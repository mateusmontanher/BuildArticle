"""W9 - independent QA recomputation helpers on tiny hand-made fixtures (all synthetic)."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    canonical_json,
    fingerprint,
    sha256_text,
)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "lp_independent_qa.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lp_independent_qa_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


qa = _load()
TID = "lp1-A-r1"
ELIGIBLE = ["s1", "s2", "s3"]


def ev(
    day: int,
    pos: int,
    t: int,
    target: str,
    tags: list[str],
    status: str,
    dur: float = 10.0,
) -> dict[str, Any]:
    y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[status]
    return {
        "event_id": f"{TID}/d{day:02d}/p{pos:02d}",
        "trajectory_id": TID,
        "lesson_id": f"{TID}/d{day:02d}",
        "day": day,
        "position": pos,
        "t_seconds": t,
        "target_subject": target,
        "all_tags": sorted(tags),
        "exercise_id": sha256_text(f"x{day}{pos}"),
        "y": y,
        "outcome_status": status,
        "duration_s": dur,
        "duration_kind": "SIMULATED",
    }


# ------------------------------------------------------------------ correction


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Eu  como\tPÃO.", "eu como pão"),
        ("ele disse “sim”!", 'ele disse "sim"'),
        ("it’s ok?! ", "it's ok"),
        ("dá-me isso, por favor…", "dá-me isso, por favor"),
        ("terminal comma ,", "terminal comma"),
        ("   ", ""),
        ("é", "é"),  # NFC composition
    ],
)
def test_normalize_answer(raw: str, expected: str) -> None:
    assert qa.normalize_answer(raw) == expected


def test_classify_response() -> None:
    accepted = ["Eu como pão.", "eu como o pão."]
    assert qa.classify_response("eu como pão", accepted) == "CORRECT"
    assert qa.classify_response("EU COMO O PÃO!!", accepted) == "CORRECT"
    assert qa.classify_response("eu como pao", accepted) == "NOT_CORRECT"  # diacritics matter
    assert qa.classify_response(" . ", accepted) == "NOT_ASSESSABLE"
    # comma-only difference: sensitive to the terminal-set variant
    assert qa.classify_response("eu como pão,", accepted) == "CORRECT"
    assert (
        qa.classify_response("eu como pão,", accepted, qa.TERMINAL_CHARS_NO_COMMA) == "NOT_CORRECT"
    )


# ------------------------------------------------------------------ snapshots and seal


def _contract_events(events: list[dict[str, Any]]) -> tuple[HistoricalEvent, ...]:
    return tuple(HistoricalEvent(**{**e, "all_tags": tuple(e["all_tags"])}) for e in events)


def test_snapshot_id_matches_contract_and_excludes_future() -> None:
    events = [
        ev(1, 0, 32400, "s1", ["s1"], "CORRECT"),
        ev(1, 1, 32415, "s2", ["s1", "s2"], "INCORRECT"),
        ev(2, 0, 118800, "s3", ["s3"], "NOT_ASSESSABLE"),
    ]
    prior = [e for e in events if e["day"] < 2]
    own = qa.recompute_snapshot_id(TID, 2, ELIGIBLE, prior)
    snap = HistorySnapshot(TID, 2, 86400 + 32400, tuple(ELIGIBLE), _contract_events(prior))
    assert own == snap.snapshot_id == qa.contract_snapshot_id(TID, 2, ELIGIBLE, prior)
    # including a same-day event changes the id (would be future access)
    assert qa.recompute_snapshot_id(TID, 2, ELIGIBLE, events) != own
    # day-1 snapshot is the empty history
    assert (
        qa.recompute_snapshot_id(TID, 1, ELIGIBLE, [])
        == HistorySnapshot(TID, 1, 32400, tuple(ELIGIBLE), ()).snapshot_id
    )


def test_recompute_seal_detects_changes() -> None:
    events = [ev(1, 0, 32400, "s1", ["s1"], "CORRECT"), ev(2, 0, 118800, "s2", ["s2"], "CORRECT")]
    text = "".join(canonical_json(e) + "\n" for e in events).encode()
    meta = b'{"trajectory_id":"lp1-A-r1"}'
    seal = qa.recompute_seal(TID, events, text, meta, "lp-trajectory-seal-v1")
    assert seal["n_days"] == 2 and seal["n_events"] == 2
    body = {k: v for k, v in seal.items() if k != "seal_id"}
    assert seal["seal_id"] == fingerprint(body)
    assert seal["lessons"][0]["sha256"] == fingerprint([events[0]])
    tampered = [dict(events[0], y=1, outcome_status="INCORRECT"), events[1]]
    assert qa.recompute_seal(TID, tampered, text, meta, "lp-trajectory-seal-v1") != seal


# ------------------------------------------------------------------ P features


def test_p_features_hand_computed() -> None:
    day3_t = 2 * 86400 + 32400
    events = [
        ev(1, 0, 32400, "s1", ["s1"], "INCORRECT", dur=10.0),
        ev(1, 1, 32415, "s2", ["s1", "s2"], "CORRECT", dur=20.0),  # co-tag: exposure only
        ev(1, 2, 32440, "s1", ["s1"], "CORRECT", dur=30.0),
        ev(2, 0, 118800, "s1", ["s1"], "NOT_ASSESSABLE", dur=40.0),  # exposure/T only
        ev(2, 1, 118845, "s1", ["s1"], "INCORRECT", dur=50.0),
    ]
    alpha, e_star, v, t = qa.p_features(events, "s1", day3_t)
    m, prior = qa.P_M, qa.P_PRIOR
    assert alpha == pytest.approx((2 + m * prior) / (3 + m), abs=1e-15)
    assert v == pytest.approx(2 / 2)  # outcomes 1,0,1 -> 2 alternations / 2 transitions
    assert t == pytest.approx((10 + 20 + 30 + 40 + 50) / 5)
    delta = (day3_t - 118845) / 86400
    assert e_star == pytest.approx(1 - 2 ** (-delta / qa.P_H), abs=1e-15)
    # s2: a single target outcome (correct) -> n=1, V=0 (n<2)
    a2, e2, v2, t2 = qa.p_features(events, "s2", day3_t)
    assert a2 == pytest.approx(m * prior / (1 + m)) and v2 == 0.0 and t2 == pytest.approx(20.0)
    assert e2 == pytest.approx(1 - 2 ** (-((day3_t - 32415) / 86400)))
    # never exposed: fills
    assert qa.p_features(events, "s3", day3_t) == pytest.approx((prior, 0.0, 0.0, qa.P_T_FILL))


def test_p_features_v_fill_when_no_valid_transition() -> None:
    events = [
        ev(1, 0, 32400, "s1", ["s1"], "INCORRECT"),
        dict(ev(1, 1, 32400, "s1", ["s1"], "CORRECT"), event_id="dup"),  # same timestamp
    ]
    _a, _e, v, _t = qa.p_features(events, "s1", 86400 + 32400)
    assert v == qa.P_V_FILL


def test_p_probability_matches_equation() -> None:
    model = {
        "intercept": -1.0,
        "mean": [0.1, 0.2, 0.3, 10.0],
        "scale": [1.0, 2.0, 0.5, 5.0],
        "weights": [2.0, -1.0, 0.5, 0.1],
    }
    x = (0.3, 0.6, 0.3, 20.0)
    z = -1.0 + 2.0 * 0.2 - 1.0 * 0.2 + 0.0 + 0.1 * 2.0
    assert qa.p_probability(x, model) == pytest.approx(1 / (1 + math.exp(-z)), abs=1e-15)


# ------------------------------------------------------------------ ranking and metrics


def test_order_ids_tie_break() -> None:
    assert qa.order_ids({"b": 0.5, "a": 0.5, "c": 0.9}) == ["c", "a", "b"]


def _auc_average_ranks(scores: list[float], labels: list[int]) -> float:
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    n1 = sum(labels)
    n0 = len(labels) - n1
    r1 = sum(r for r, y in zip(ranks, labels, strict=True) if y == 1)
    return (r1 - n1 * (n1 + 1) / 2) / (n1 * n0)


def test_auc_pairwise_with_ties_matches_mann_whitney() -> None:
    scores = [-1.0, -2.0, -2.0, -3.0, -4.0, -1.0]
    labels = [1, 0, 1, 0, 0, 0]
    assert qa.auc_pairwise(scores, labels) == pytest.approx(_auc_average_ranks(scores, labels))
    assert qa.auc_pairwise([1.0, 2.0], [1, 1]) is None


def test_log_loss_term_clipping() -> None:
    assert qa.log_loss_term(0.0, 1) == pytest.approx(-math.log(1e-6))
    assert qa.log_loss_term(1.0, 0) == pytest.approx(-math.log1p(-(1 - 1e-6)))
    assert qa.log_loss_term(0.25, 0) == pytest.approx(-math.log(0.75))


def test_concordance_day() -> None:
    rates = {"a": 1.0, "b": 0.5, "c": 0.0, "d": 0.5}
    ranks = {"a": 2, "b": 1, "c": 3, "d": 4}
    # pairs with different rates: a-b(0), a-c(1), a-d(1), b-c(1), c-d(0) -> 3 of 5
    assert qa.concordance_day(rates, ranks) == (3.0, 5)


# ------------------------------------------------------------------ isolation scan and ledger


def test_scan_for_predictor_info() -> None:
    clean = {"day": 3, "lesson_instruction": "Translate: he will probably come."}
    hits = qa.scan_for_predictor_info(clean, {"probably", "he", "will", "come"})
    assert hits and all(h["benign"] for h in hits)
    dirty = {"P": 0.3, "notes": "the JEV ranking", "nested": [{"qwen_rank": 1}]}
    bad = [h for h in qa.scan_for_predictor_info(dirty, set()) if not h["benign"]]
    words = {h["word"] for h in bad}
    assert {"P", "JEV", "ranking", "qwen_rank"} <= words


def test_replay_ledger_caps_and_settles() -> None:
    rows = [
        {"seq": 1, "op": "open", "caps_usd": {"JEV": 1.0}, "global_cap_usd": 1.5},
        {"seq": 2, "op": "reserve", "key": "k1", "component": "JEV", "usd": 0.6},
        {"seq": 3, "op": "settle", "key": "k1", "component": "JEV", "charge_usd": 0.2},
        {"seq": 4, "op": "reserve", "key": "k2", "component": "JEV", "usd": 0.7},
        {"seq": 5, "op": "release", "key": "k2", "component": "JEV"},
        {"seq": 6, "op": "usage", "key": "SIM/x", "component": "SIMULATOR"},
    ]
    led = qa.replay_ledger(rows)
    assert led["spent"] == {"JEV": pytest.approx(0.2)}
    assert led["settles"] == {"JEV": 1} and led["usage_only"] == {"SIMULATOR": 1}
    assert led["violations"] == [] and led["outstanding"] == {}
    over = qa.replay_ledger([*rows[:3], {**rows[3], "usd": 0.9}])
    assert over["violations"] and over["violations"][0]["component"] == "JEV"
