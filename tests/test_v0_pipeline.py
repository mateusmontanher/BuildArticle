"""V0 pipeline guards (synthetic): isolation of interfaces, frozen parameters, test isolation."""

from __future__ import annotations

import inspect
import json
import sqlite3
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.reader import ByteBlock, project_blocks
from buildarticle.data.c2.contract import DurationStatus
from buildarticle.data.slam.ids import attempt_id, student_id
from buildarticle.data.splits import student_ref_of
from buildarticle.data.v0 import access, materialize, observations, schema, snapshots, store
from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.access import (
    Authorization,
    EventMeta,
    FrozenParameters,
    Population,
    VerifiedInputs,
)
from buildarticle.data.v0.contract import AttributionOrigin, EventRoute
from buildarticle.data.v0.observations import LedgerEvent, ObservationSet, SubjectObservation

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_INPUT_COLUMNS = {
    "y", "target_status", "raw_state", "raw_assessability", "route", "terminal_status",
    "effective_duration", "raw_response_seconds", "response_time_original", "duration_status",
    "attribution_origin", "attribution_policy", "pattern_fp", "n_subsequent_outcomes",
    "h1", "h5", "h10", "unavailable_reason", "quarantine_reason",
}  # fmt: skip


# --------------------------------------------------------------------------- frozen parameters


def test_frozen_parameters_equal_the_c2_manifest_at_full_precision() -> None:
    manifest = json.loads((ROOT / "data/manifests/c2_dataset_manifest_v1.json").read_text("utf-8"))
    pre = manifest["preprocessing"]
    assert v0.PI_TRAIN == pre["pi_train"] == float(Fraction(110_244, 1_291_189))
    assert pre["t_imputation"]["fill_value"] == v0.T_FILL
    assert pre["v_imputation"]["fill_value"] == v0.V_FILL
    assert (pre["prior_strength_m"], pre["half_life_days"]) == (v0.DEFAULT_M, v0.DEFAULT_H)
    assert pytest.approx(27.428424699, abs=1e-9) == v0.NEGATIVE_DURATION_FILL
    assert manifest["store"]["logical_sha256"] == v0.C2_LOGICAL["logical_sha256"]


def test_no_fit_is_ever_invoked_by_v0() -> None:
    for module in (access, materialize, observations, schema, snapshots, store):
        source = inspect.getsource(module)
        for name in ("fit_mean", "fit_median", "loso_prior", "global_prior(", "PriorTotals"):
            assert name not in source, (module.__name__, name)


def test_model_features_are_the_c1_vector() -> None:
    assert v0.MODEL_FEATURES == ("alpha", "e_star", "v", "t")


def test_output_tree_is_isolated_from_training_trees() -> None:
    out = v0.OUTPUT_ROOT
    assert out.startswith("data/processed/m2_validation/restricted")
    for training in ("m1_1_c2", "m1_1_c064_g6", "m1_1_c064_scale", "m1_1_c064_g1"):
        assert training not in out


# --------------------------------------------------------------------------- authorization


def _auth_doc(**scope: str) -> dict[str, object]:
    doc: dict[str, object] = {
        "schema": "v0-validation-authorization-v1",
        "population": "PROJECT_VALIDATION",
        "scope": {"local_validation_processing": "AUTHORIZED", "project_test_access": "FORBIDDEN"}
        | scope,
    }
    doc["fingerprint"] = access.authorization_fingerprint(doc)
    return doc


def test_authorization_is_required_and_fingerprinted(tmp_path: Path) -> None:
    with pytest.raises(access.AccessError):
        access.load_authorization(tmp_path)
    path = tmp_path / v0.AUTHORIZATION
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_auth_doc()), encoding="utf-8")
    auth = access.load_authorization(tmp_path)
    assert auth.local_processing and not auth.external_inference and not auth.test_access
    tampered = _auth_doc(project_test_access="ALLOWED")
    path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(access.AccessError):
        access.load_authorization(tmp_path)
    denied = _auth_doc(local_validation_processing="NOT_AUTHORIZED")
    path.write_text(json.dumps(denied), encoding="utf-8")
    with pytest.raises(access.AccessError):
        access.load_authorization(tmp_path)


def test_recorded_authorization_binds_decision_register_and_keeps_training_closed() -> None:
    auth = access.load_authorization(ROOT)
    assert auth.local_processing and not auth.training_use and not auth.test_access
    assert auth.external_inference  # D1: conditional, bound to the decision register
    register = json.loads((ROOT / auth.document["decision_register"]["path"]).read_text("utf-8"))
    assert register["fingerprint"] == auth.document["decision_register"]["fingerprint"]
    assert (
        register["decisions"]["D1_external_attribution"]["approved_scope"]["api_spend_ceiling_usd"]
        == 0.0
    )


def test_pinned_inputs_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(access.AccessError):
        access.verify_pinned(tmp_path)


# --------------------------------------------------------------------------- test isolation


def test_test_student_labels_are_never_decoded() -> None:
    """Blocks of non-authorized (e.g. PROJECT_TEST) students are skipped before decoding."""
    decoded: list[str] = []

    def decoder(value: str) -> int:
        decoded.append(value)
        return int(value)

    def block(user: str, native: str, label: str) -> ByteBlock:
        line = f"{native}01 word NOUN x=y ROOT 0 {label}".encode()
        return ByteBlock(None, {"user": user, "days": "0.1"}, [line])

    val_event = attempt_id("en_es", "AAAAAAAA01")
    authorized = {val_event: student_ref_of(student_id("en_es", "valuser"))}
    blocks = [block("testuser", "BBBBBBBB01", "1"), block("valuser", "AAAAAAAA01", "0")]
    events = list(project_blocks(blocks, authorized, decoder=decoder))
    assert [e.event_id for e in events] == [val_event] and decoded == ["0"]


@pytest.mark.parametrize("name", ["slam_events_test.csv.gz", "en_es.slam.20190204.test.key"])
def test_test_partition_files_are_refused_inside_the_audit(name: str) -> None:
    path = outcome_guard.ROOT / "data/processed/m1_1_c064_g1/slam/events" / name
    with outcome_guard.outcome_audit(), pytest.raises(outcome_guard.OutcomeAccessViolation):
        open(path, "rb")  # noqa: SIM115


def test_population_refuses_a_non_validation_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import csv
    import gzip

    split = tmp_path / "data/manifests/split-v1.csv"
    split.parent.mkdir(parents=True)
    split.write_text(
        "student_ref,track,group_key,split,history_complete,n_exercises\n"
        "u1,en_es,g,validation,true,1\nu2,en_es,g,test,true,1\n",
        encoding="utf-8",
    )
    with pytest.raises(access.AccessError):  # counts differ from the frozen Policy B split
        access.load_population(tmp_path)
    for key, value in (("students", 1), ("train_students", 0), ("test_students", 1)):
        monkeypatch.setitem(v0.EXPECTED, key, value)
    index = tmp_path / v0.G1_VALIDATION_EVENTS
    index.parent.mkdir(parents=True)
    with gzip.open(index, "wt", encoding="utf-8", newline="") as h:
        w = csv.writer(h)
        w.writerow(access.G1_COLUMNS)
        w.writerow(["e", "u2", "i", "p", "en_es", "test", "test", "lesson", "0.1", "1", "0"])
    with pytest.raises(access.AccessError):
        access.load_population(tmp_path)


# --------------------------------------------------------------------------- end-to-end synthetic


def _ledger(event: str, student: str, day: str, route: str, duration: float | None) -> LedgerEvent:
    status = DurationStatus.VALID if duration is not None else DurationStatus.MISSING_ORIGINAL
    return LedgerEvent(
        event, student, "item", "prompt", "SESSION1", 1, "train", int(event[1:]), int(event[1:]),
        float(day), day,
        Decimal(day), 0, "lesson", "reverse_tap", 3, route, "fp", None, duration,
        None if duration is None else str(duration), duration, status,
    )  # fmt: skip


def _obs(
    student: str, event: str, subject: str, y: int | None, pending: bool = False
) -> SubjectObservation:
    origin = AttributionOrigin.CACHE_G66_SEMANTIC
    if pending:
        origin = AttributionOrigin.PENDING_SEMANTIC_ATTRIBUTION
    return SubjectObservation(
        student, event, subject, True, y, False, None, None,
        None if y is not None else ("PENDING" if pending else "UNOBSERVED"),
        "ABSTAIN", origin, "claude-haiku-5-5", "fp", pending,
    )  # fmt: skip


def _inputs(students: frozenset[str]) -> VerifiedInputs:
    auth = Authorization(True, False, False, False, "f", {})
    params = FrozenParameters(
        v0.PI_TRAIN, v0.PI_TRAIN_ERRORS, v0.PI_TRAIN_OUTCOMES, v0.T_FILL, v0.V_FILL,
        v0.NEGATIVE_DURATION_FILL, v0.DEFAULT_M, v0.DEFAULT_H,
    )  # fmt: skip
    meta = {
        "e": EventMeta("e", "u1", "i", "p", "train", "lesson", 0.1, 1, False, 1),
    }
    return VerifiedInputs(auth, {}, params, ("a", "b"), frozenset(), Population(students, meta, {}))


def _build(tmp_path: Path, ys: dict[str, int | None]) -> Path:
    obs = ObservationSet()
    route = EventRoute.ERROR_SEMANTIC.value
    days = {"e1": "1", "e2": "2", "e3": "2", "e4": "3", "f1": "1"}
    for event, day in days.items():
        student = "u2" if event.startswith("f") else "u1"
        obs.ledger[event] = _ledger(event, student, day, route, 10.0)
    for event in ("e1", "e2", "e3", "e4"):
        obs.observations.append(_obs("u1", event, "a", ys.get(event), ys.get(event) == -1))
    obs.observations.append(_obs("u1", "e2", "b", 1))
    obs.observations.append(_obs("u2", "f1", "a", 1))
    obs.observations = [
        o if o.y != -1 else _obs(o.student_id, o.event_id, o.subject_id, None, True)
        for o in obs.observations
    ]
    staging = tmp_path / "rev"
    staging.mkdir(parents=True)
    materialize.build(staging, _inputs(frozenset({"u1", "u2"})), obs, {})
    return staging


def test_end_to_end_stores_and_interface_isolation(tmp_path: Path) -> None:
    staging = _build(tmp_path, {"e1": 1, "e2": 0, "e3": 1, "e4": 0})
    with store.PredictionInputs(staging) as inputs:
        ids, xs = inputs.numeric_matrix()
        assert len(ids) == 6 and all(len(x) == 4 for x in xs)
        columns = set(inputs.snapshot(ids[0]))
        assert not columns & FORBIDDEN_INPUT_COLUMNS
        with pytest.raises(sqlite3.DatabaseError):
            inputs.db.execute("ATTACH DATABASE ? AS ev", (str(staging / v0.EVALUATION_DB),))
        with pytest.raises(sqlite3.DatabaseError):
            inputs.db.execute("SELECT * FROM anchor_targets")
        _, xs10 = inputs.numeric_matrix(m=10.0, h=30.0)
        with pytest.raises(ValueError):
            inputs.numeric_matrix(m=3.0)
        assert xs10 != xs
    with store.ValidationEvaluation(staging) as ev:
        targets = ev.h1_targets()
        assert len(targets) == 6
        e1 = v0.snapshot_id("u1", "e1", "a")
        status, members = ev.window(e1, 2)
        assert status.value == "ORDER_AMBIGUOUS"  # e2/e3 tied at day 2 occupy positions 2..3
        assert ev.window(e1, 3)[0].value == "COMPLETE"
        status, members = ev.window(e1, 4)
        assert status.value == "COMPLETE" and [m["y"] for m in members][0] == 1
    with store.ObservableHistory(staging) as hist:
        e4 = v0.snapshot_id("u1", "e4", "a")
        prefix = hist.prefix(e4)
        assert {r["event_id"] for r in prefix} == {"e1", "e2", "e3"}
        assert all(r["causal_batch_index"] < 3 for r in prefix)
        assert {r["event_id"] for r in hist.prefix(v0.snapshot_id("u2", "f1", "a"))} == set()


def test_changing_targets_leaves_input_fingerprints_of_earlier_snapshots(tmp_path: Path) -> None:
    a = _build(tmp_path / "a", {"e1": 1, "e2": 0, "e3": 1, "e4": 0})
    b = _build(tmp_path / "b", {"e1": 1, "e2": 0, "e3": 1, "e4": 1})  # last outcome flipped
    with store.PredictionInputs(a) as x, store.PredictionInputs(b) as y:
        assert x.numeric_matrix() == y.numeric_matrix()
    with store.ValidationEvaluation(a) as x, store.ValidationEvaluation(b) as y:
        assert x.h1_targets() != y.h1_targets()


def test_pending_attribution_is_reported_not_invented(tmp_path: Path) -> None:
    staging = _build(tmp_path, {"e1": -1, "e2": 0, "e3": 1, "e4": 0})
    with store.ValidationEvaluation(staging) as ev:
        target = ev.target(v0.snapshot_id("u1", "e1", "a"))
        assert target["target_status"] == "ATTRIBUTION_PENDING" and target["y"] is None
    with store.PredictionInputs(staging) as inputs:
        snap = inputs.snapshot(v0.snapshot_id("u1", "e4", "a"))
        assert snap["history_status"] == "PROVISIONAL_PENDING_ATTRIBUTION"


def test_prediction_snapshot_contract() -> None:
    good = store.PredictionSnapshot("s", "m", "p", (0.1, 0.2, 0.3, 0.4), 0.3, "prov")
    good.validate()
    for bad in (
        store.PredictionSnapshot("s", "m", "p", (0.1, 0.2, 0.3), 0.3, "prov"),
        store.PredictionSnapshot("s", "m", "p", (0.1, 0.2, 0.3, 0.4), 1.3, "prov"),
        store.PredictionSnapshot("s", "", "p", (0.1, 0.2, 0.3, 0.4), 0.3, "prov"),
    ):
        with pytest.raises(ValueError):
            bad.validate()


def test_snapshot_ids_are_stable_and_contract_versioned() -> None:
    a = v0.snapshot_id("u", "e", "s")
    assert a == v0.snapshot_id("u", "e", "s") and len(a) == 32
    assert a != v0.snapshot_id("u", "e", "t") and a != v0.snapshot_id("v", "e", "s")
