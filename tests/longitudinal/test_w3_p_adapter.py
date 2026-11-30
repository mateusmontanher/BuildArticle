"""W3: frozen P adapter (feature reconstruction, inference, ranking, instrumentation)."""

from __future__ import annotations

import json
import math
import random
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from buildarticle.data.c2.contract import VStatus
from buildarticle.data.c2.engine import Exposure, replay_student
from buildarticle.data.v0.snapshots import input_values
from buildarticle.longitudinal.adapters import p_adapter as pa
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    event_id,
    lesson_id,
    lesson_start_seconds,
    order_by_risk,
)

ROOT = Path(__file__).resolve().parents[2]
TRAJ = "lp1-T-r1"
REAL_MODEL = pa.MODEL_PATH.exists()
needs_model = pytest.mark.skipif(not REAL_MODEL, reason="restricted frozen model not present")

SYNTHETIC_MODEL = pa.parse_frozen_model(
    json.dumps(
        {
            "version": "synthetic",
            "id": "m10-h1-c0.1",
            "m": 10,
            "h": 1,
            "C": 0.1,
            "feature_order": ["alpha", "e_star", "v", "t"],
            "preprocessing_version": "synthetic",
            "mean": [0.1, 0.2, 0.15, 20.0],
            "scale": [0.05, 0.25, 0.2, 100.0],
            "weights": [0.5, 0.1, -0.02, 0.01],
            "intercept": -2.0,
            "class_order": [0, 1],
        }
    ).encode(),
    expected_sha256=None,
)


def ev(
    day: int,
    pos: int,
    t: int,
    subject: str,
    y: int | None,
    dur: float,
    tags: tuple[str, ...] = (),
) -> HistoricalEvent:
    status = {0: "CORRECT", 1: "INCORRECT", None: "NOT_ASSESSABLE"}[y]
    return HistoricalEvent(
        event_id=event_id(lesson_id(TRAJ, day), pos),
        trajectory_id=TRAJ,
        lesson_id=lesson_id(TRAJ, day),
        day=day,
        position=pos,
        t_seconds=t,
        target_subject=subject,
        all_tags=tuple(sorted({subject, *tags})),
        exercise_id=f"x{day}-{pos}",
        y=y,
        outcome_status=status,  # type: ignore[arg-type]
        duration_s=dur,
    )


def snap(
    day: int, events: list[HistoricalEvent], subjects: tuple[str, ...], t: int | None = None
) -> HistorySnapshot:
    return HistorySnapshot(
        TRAJ,
        day,
        lesson_start_seconds(day) if t is None else t,
        subjects,
        tuple(e for e in events if e.day < day),
    )


SUBJECTS = tuple(f"s{i:02d}" for i in range(10))


def synthetic_history(seed: int, days: int = 50) -> list[HistoricalEvent]:
    """4 distinct subjects x 2 exercises per lesson, sequential times, random co-tags."""
    rng = random.Random(seed)
    events: list[HistoricalEvent] = []
    for day in range(1, days + 1):
        t = lesson_start_seconds(day)
        targets = [s for s in rng.sample(SUBJECTS, 4) for _ in range(2)]
        rng.shuffle(targets)
        for pos, subject in enumerate(targets):
            dur = rng.uniform(2.0, 90.0)
            y = rng.choice((0, 0, 0, 1, None))
            co = tuple(rng.sample(SUBJECTS + ("zz-ineligible",), rng.choice((0, 0, 1, 2))))
            events.append(ev(day, pos, t, subject, y, dur, co))
            t += round(dur) + 5
    return events


def reference_features(
    events: list[HistoricalEvent], subject: str, t_pred: int, eligible: set[str]
) -> tuple[float, float, float | None, float | None]:
    """Independent C1 reference for histories with pairwise distinct attempt times."""
    seq = sorted(events, key=lambda e: e.t_seconds)
    outcomes = [e.y for e in seq if e.target_subject == subject and e.y is not None]
    touched = [
        e
        for e in seq
        if e.target_subject == subject or (subject in e.all_tags and subject in eligible)
    ]
    n, err = len(outcomes), sum(outcomes)
    alpha = (err + 10 * pa.PI_TRAIN) / (n + 10)
    if touched:
        delta = float(Fraction(t_pred - touched[-1].t_seconds, 86400))
        e_star = 1.0 - float(2.0 ** (-delta / 1.0))
    else:
        e_star = 0.0
    pairs = list(zip(outcomes, outcomes[1:], strict=False))
    v: float | None = 0.0 if n < 2 else sum(a != b for a, b in pairs) / len(pairs)
    t = (
        float(sum((Fraction(e.duration_s) for e in touched), Fraction(0)) / len(touched))
        if touched
        else None
    )
    return alpha, e_star, v, t


# --------------------------------------------------------------------------- hand fixtures


def test_days_coordinate_exact_on_lesson_starts() -> None:
    for d in (1, 2, 50):
        assert pa.days_coordinate(lesson_start_seconds(d)) == Decimal(d - 1) + Decimal("0.375")


def test_cold_start_uses_prior_zero_recency_zero_v_and_t_fill() -> None:
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    row = adapter.trace(snap(1, [], ("a",))).subjects[0]
    assert row.raw_x == (pa.PI_TRAIN, 0.0, 0.0, None)
    assert row.filled_x == (pa.PI_TRAIN, 0.0, 0.0, pa.T_FILL)
    assert pa.PI_TRAIN == 110244 / 1291189
    assert (row.alpha_status, row.e_status) == ("COLD_START_PRIOR", "FIRST_EXPOSURE")
    assert row.v_status == VStatus.COLD_START_N_LT_2 and not row.v_imputed and row.t_imputed


def test_hand_computed_few_events() -> None:
    s1, s2 = lesson_start_seconds(1), lesson_start_seconds(2)
    events = [
        ev(1, 0, s1, "A", 1, 10.0, ("B",)),
        ev(1, 1, s1 + 15, "A", 0, 20.0),
        ev(1, 2, s1 + 40, "D", 1, 4.0),
        ev(1, 3, s1 + 40, "D", 0, 6.0),  # identical time: tied outcome group
        ev(2, 0, s2, "A", None, 30.0),  # not assessable: E*/T only
    ]
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    rows = {r.subject_id: r for r in adapter.trace(snap(3, events, ("A", "B", "C", "D"))).subjects}
    pi = pa.PI_TRAIN
    a = rows["A"]
    assert (a.n_outcomes, a.n_errors, a.n_valid_transitions, a.n_alternations) == (2, 1, 1, 1)
    assert a.raw_x == ((1 + 10 * pi) / 12, 0.5, 1.0, 20.0)  # dt = 1 day exactly, T=(10+20+30)/3
    b = rows["B"]  # exposure-only co-tag with the undivided duration
    assert b.raw_x == (pi, 0.75, 0.0, 10.0) and b.n_outcomes == 0
    c = rows["C"]
    assert c.filled_x == (pi, 0.0, 0.0, pa.T_FILL)
    d = rows["D"]  # n = 2 but no identifiable transition -> V unavailable -> train-mean fill
    assert d.v_status == VStatus.UNAVAILABLE_NO_TRANSITION and d.v_imputed
    assert d.filled_x[2] == pa.V_FILL and d.raw_x[3] == 5.0 and d.n_tie_excluded_boundaries == 0
    dt = Fraction(2 * 86400 - 40, 86400)
    assert d.raw_x[1] == 1.0 - float(2.0 ** (-float(dt)))


def test_not_assessable_updates_recency_and_t_only() -> None:
    s1 = lesson_start_seconds(1)
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    with_na = adapter.trace(snap(2, [ev(1, 0, s1, "A", None, 12.0)], ("A",))).subjects[0]
    assert with_na.n_outcomes == 0 and with_na.raw_x[0] == pa.PI_TRAIN
    assert with_na.n_exposures == 1 and with_na.raw_x[3] == 12.0 and with_na.raw_x[1] == 0.5


def test_two_items_per_lesson_create_one_identifiable_transition() -> None:
    s1 = lesson_start_seconds(1)
    events = [ev(1, 0, s1, "A", 1, 8.0), ev(1, 1, s1 + 13, "A", 0, 9.0)]
    row = (
        pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
        .trace(snap(2, events, ("A",)))
        .subjects[0]
    )
    assert (row.n_valid_transitions, row.n_alternations, row.raw_x[2]) == (1, 1, 1.0)
    assert row.v_status == VStatus.AVAILABLE


# --------------------------------------------------------------------------- equivalence


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_equivalence_with_reference_engine_and_v0_projection(seed: int) -> None:
    events = synthetic_history(seed)
    assert len(events) == 400 and len({e.t_seconds for e in events}) == 400
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    eligible = set(SUBJECTS)
    for day in (1, 2, 7, 26, 50):
        s = snap(day, events, SUBJECTS)
        states = pa.prediction_instant_states(s)
        for row in adapter.trace(s).subjects:
            ref = reference_features(
                list(s.events), row.subject_id, s.prediction_t_seconds, eligible
            )
            assert row.raw_x == ref
            assert row.delta_days == row.delta_days_exact
            _, numeric = input_values(
                states[row.subject_id], pa.PI_TRAIN, 10, 1, pa.V_FILL, pa.T_FILL
            )
            assert row.filled_x == numeric[:4]
            assert (row.v_imputed, row.t_imputed) == (bool(numeric[4]), bool(numeric[5]))


def test_probe_state_equals_direct_engine_replay() -> None:
    events = synthetic_history(9)
    s = snap(30, events, SUBJECTS)
    direct = replay_student(pa.exposures_from_history(s))
    for subject, state in pa.prediction_instant_states(s).items():
        final = direct.states.get(subject)
        if final is None:
            assert state.n_exposures == 0
            continue
        assert (state.n_exposures, state.n_outcomes, state.n_errors) == (
            final.n_exposures,
            final.n_outcomes,
            final.n_errors,
        )
        assert state.n_alternations == final.n_alternations
        assert state.sum_response_times == final.sum_response_times
        assert state.last_exposure_days == final.last_exposure_days


def test_mapping_targets_and_eligible_cotags_only() -> None:
    s1 = lesson_start_seconds(1)
    e = ev(1, 0, s1, "A", 1, 7.0, ("B", "Z"))
    exposures = pa.exposures_from_history(snap(2, [e], ("A", "B")))
    assert exposures == [
        Exposure(e.event_id, "A", Decimal("0.375"), 7.0, False, 1),
        Exposure(e.event_id, "B", Decimal("0.375"), 7.0, False, None),
    ]


# --------------------------------------------------------------------------- inference/ranking


def test_inference_matches_frozen_equation() -> None:
    m = SYNTHETIC_MODEL
    x = pa._matrix([(0.2, 0.5, 0.25, 40.0)])
    logit, p = pa.infer(pa.standardize(x, m), m)
    z = [(xi - mu) / sd for xi, mu, sd in zip(x[0], m.mean, m.scale, strict=True)]
    expected = m.intercept + sum(w * zi for w, zi in zip(m.weights, z, strict=True))
    assert logit[0] == pytest.approx(expected, rel=1e-15)
    assert p[0] == pytest.approx(1 / (1 + math.exp(-expected)), rel=1e-15)


def test_ranking_tie_break_and_record_consistency() -> None:
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    cold = adapter.predict(snap(1, [], ("a", "b", "c")))
    assert cold.status == "OK" and cold.ordered_subject_ids == ("a", "b", "c")
    events = synthetic_history(4)
    record = adapter.predict(snap(20, events, SUBJECTS))
    assert record.risk_by_subject is not None
    assert record.ordered_subject_ids == tuple(
        sorted(SUBJECTS, key=lambda s: (-record.risk_by_subject[s], s))  # type: ignore[index]
    )
    assert record.ordered_subject_ids == order_by_risk(record.risk_by_subject)
    assert record.raw_scores == record.risk_by_subject
    assert record.score_semantics == "PROBABILITY"
    trace = adapter.trace(snap(20, events, SUBJECTS))
    assert {r.subject_id: r.p for r in trace.subjects} == record.risk_by_subject
    assert trace.ordered_subject_ids == record.ordered_subject_ids


def test_empty_eligible_set_is_ok() -> None:
    record = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False).predict(snap(1, [], ()))
    assert record.status == "OK" and record.ordered_subject_ids == ()


# --------------------------------------------------------------------------- causality


def test_snapshot_contract_rejects_events_at_or_after_prediction_day() -> None:
    events = synthetic_history(5, days=3)
    with pytest.raises(ValueError, match="at or after"):
        HistorySnapshot(TRAJ, 2, lesson_start_seconds(2), SUBJECTS, tuple(events))


def test_event_not_before_prediction_instant_gives_failed_record() -> None:
    s1 = lesson_start_seconds(1)
    bad = snap(2, [ev(1, 0, s1, "A", 1, 5.0)], ("A",), t=s1)  # instant == event time
    record = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False).predict(bad)
    assert record.status == "FAILED" and record.ordered_subject_ids == ()
    assert (
        record.failure_detail is not None and "PredictionInstantViolation" in record.failure_detail
    )


def test_prediction_depends_only_on_prefix() -> None:
    a, b = synthetic_history(6), synthetic_history(7)
    cut = 25
    mixed = [e for e in a if e.day < cut] + [e for e in b if e.day >= cut]
    adapter = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    ra = adapter.predict(snap(cut, a, SUBJECTS))
    rm = adapter.predict(snap(cut, mixed, SUBJECTS))
    assert ra.snapshot_id == rm.snapshot_id
    assert ra.risk_by_subject == rm.risk_by_subject


# --------------------------------------------------------------------------- instrumentation


def test_usage_record_instrumentation() -> None:
    record = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=True).predict(
        snap(10, synthetic_history(8), SUBJECTS)
    )
    u = record.usage
    assert (u.component, u.category, u.cost_basis) == ("P", "COMPETITOR", "MEASURED_RESOURCES_ONLY")
    assert u.cost_usd_observed is None and u.cost_usd_estimated is None
    assert set(u.phases_ms) == {
        "feature_reconstruction",
        "preprocessing",
        "inference",
        "ranking",
        "end_to_end",
    }
    assert u.wall_ms == record.latency_ms == u.phases_ms["end_to_end"]
    assert u.cpu_ms is not None and u.cpu_ms >= 0
    assert u.peak_memory_bytes is not None and u.peak_memory_bytes > 0
    assert u.primitive_evaluations == len(SUBJECTS)


def test_config_fingerprint_is_stable_and_covers_mapping() -> None:
    a = pa.PAdapter(SYNTHETIC_MODEL, measure_memory=False)
    assert a.config_fingerprint() == pa.PAdapter(SYNTHETIC_MODEL).config_fingerprint()
    doc = a.config_document()
    assert doc["event_mapping"]["version"] == pa.EVENT_MAPPING_VERSION
    assert doc["online_adaptation"] == "NONE"


# --------------------------------------------------------------------------- frozen P


def test_model_sha_mismatch_is_rejected() -> None:
    with pytest.raises(pa.FrozenModelMismatch):
        pa.parse_frozen_model(b"{}", expected_sha256=pa.FROZEN_MODEL_SHA256)


@needs_model
def test_frozen_model_identity_and_cold_start_example() -> None:
    adapter = pa.PAdapter()
    assert adapter.model_id == "p-global-v1/m10-h1-c0.1"
    assert adapter.model_version == pa.FROZEN_MODEL_SHA256
    example = json.loads((pa.MODEL_DIR / "synthetic_example.json").read_text(encoding="utf-8"))
    row = adapter.trace(snap(1, [], ("a",))).subjects[0]
    assert list(row.filled_x) == example["pre_response_x"]


@needs_model
def test_probabilities_from_frozen_coefficients_match_training_predict() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from p_train import predict

    model_doc = json.loads(pa.MODEL_PATH.read_text(encoding="utf-8"))
    adapter = pa.PAdapter(measure_memory=False)
    trace = adapter.trace(snap(33, synthetic_history(10), SUBJECTS))
    x = np.asarray([r.filled_x for r in trace.subjects])
    expected = predict(x, model_doc)
    assert [r.p for r in trace.subjects] == [float(v) for v in expected]
    for r in trace.subjects:
        z = [
            (xi - mu) / sd
            for xi, mu, sd in zip(r.filled_x, model_doc["mean"], model_doc["scale"], strict=True)
        ]
        logit = model_doc["intercept"] + sum(
            w * zi for w, zi in zip(model_doc["weights"], z, strict=True)
        )
        assert r.logit == pytest.approx(logit, rel=1e-13, abs=1e-15)
        assert r.p == pytest.approx(1 / (1 + math.exp(-logit)), rel=1e-13)


@needs_model
def test_fingerprint_unchanged_after_predictions() -> None:
    before = pa.file_sha256(pa.MODEL_PATH)
    adapter = pa.PAdapter()
    events = synthetic_history(11)
    for day in range(1, 51):
        assert adapter.predict(snap(day, events, SUBJECTS)).status == "OK"
    assert pa.file_sha256(pa.MODEL_PATH) == before == pa.FROZEN_MODEL_SHA256
    assert adapter.model == pa.load_frozen_model()
    assert adapter.model_version == before
