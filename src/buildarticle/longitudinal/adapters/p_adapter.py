"""W3 adapter of the frozen classical competitor P (``p-global-v1``, configuration m10-h1-c0.1).

P is FULL frozen: one global logistic regression fitted once on PROJECT_TRAIN, never refitted,
never adapted online. For every eligible subject the adapter rebuilds the C1 feature vector
``X = [alpha, e_star, v, t]`` at the prediction instant (start of the lesson of day ``d``,
``snapshot.prediction_t_seconds``) from the shared public ``HistorySnapshot`` and scores it with
the frozen coefficients of ``runs/p-m2m3-final-v1/model.json``.

Semantics are reused, not reimplemented:

* causal state: :func:`buildarticle.data.c2.engine.replay_student` (atomic exact-time batches,
  C1-B exposure vs outcome, C1-E ties, C1-F identifiable V transitions);
* feature formulas: :meth:`buildarticle.data.c2.engine.Snapshot.features`
  (:mod:`buildarticle.data.c2.features`);
* frozen train-only parameters: :mod:`buildarticle.data.v0.contract` (``PI_TRAIN``, ``V_FILL``,
  ``T_FILL``), the same constants the validation and reserved evaluations used, cross-checked
  against the C2 store by ``scripts/lp_p_verify.py``;
* numeric projection: identical to :func:`buildarticle.data.v0.snapshots.input_values`;
* inference: identical to ``scripts/p_train.predict``
  (``sigmoid(((x - mean) / scale) @ weights + intercept)``, ``sigmoid = exp(-logaddexp(0,-v))``).

Prediction instant. The engine emits a frozen pre-batch snapshot for every exposure of a batch.
The adapter appends one *probe* exposure per eligible subject at the prediction coordinate
(``y = None``, no duration) and reads the probe snapshots: they are exactly the pre-batch state
after every historical event, which all lie strictly before the prediction instant. Probes are
the last batch, so their own (post-snapshot) update never influences anything.

Event mapping ``lp-p-event-mapping-v1`` (researcher decision pending, see module report):

* every ``HistoricalEvent`` is one attempt at ``days = Decimal(t_seconds) / 86400``;
* its ``target_subject`` receives an Exposure with the event's ``y`` (``None`` when not
  assessable: E*/T update, alpha/V do not, C1-B) and its SIMULATED duration;
* every other tag of the event that is an eligible subject receives an exposure-only Exposure
  (``y = None``) carrying the same, undivided duration (C2 P30 exposure-only convention and C1
  T rule "one duration per attempt shared, never divided, across sibling subjects").
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import tracemalloc
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from buildarticle.data.c1.contract import require_p_features
from buildarticle.data.c2.contract import VStatus
from buildarticle.data.c2.engine import Exposure, Snapshot, replay_student
from buildarticle.data.c2.features import FeatureValues
from buildarticle.data.v0 import contract as v0
from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    SECONDS_PER_DAY,
    HistorySnapshot,
    ModelKey,
    PredictionRecord,
    UsageRecord,
    fingerprint,
    order_by_risk,
)

Float = NDArray[np.float64]

ADAPTER_VERSION: Final = "lp-p-adapter-v1"
EVENT_MAPPING_VERSION: Final = "lp-p-event-mapping-v1"

ROOT: Final = Path(__file__).resolve().parents[4]
MODEL_DIR: Final = ROOT / "runs" / "p-m2m3-final-v1"
MODEL_PATH: Final = MODEL_DIR / "model.json"

# Immutable reference of the frozen FULL model (runs/p-m2m3-final-v1/model_manifest.json).
FROZEN_MODEL_SHA256: Final = "9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19"
FROZEN_CONFIGURATION_SHA256: Final = (
    "50fe403c529245e7d2a232bd7e7f9b2cc5595dc0553d1a99e3d0f914fc669cd0"
)
FROZEN_MODEL_GIT_COMMIT: Final = "e770027ed79bfffdfb52f776b64dd6f513edf30b"
P_TESTING_CLOSURE_COMMIT: Final = "f3c397639d290a52d99205ebe626b34bd0f076ce"
FROZEN_VERSION: Final = "p-global-v1"
FROZEN_CONFIGURATION_ID: Final = "m10-h1-c0.1"
MODEL_ID: Final = f"{FROZEN_VERSION}/{FROZEN_CONFIGURATION_ID}"

# Frozen PROJECT_TRAIN parameters (C2 store ``preprocessing`` table; v0 contract constants).
PRIOR_ERRORS: Final = v0.PI_TRAIN_ERRORS
PRIOR_OUTCOMES: Final = v0.PI_TRAIN_OUTCOMES
PI_TRAIN: Final = v0.PI_TRAIN
"""Global held-out prior ``110244 / 1291189`` (a pilot student is never a train student)."""
V_FILL: Final = v0.V_FILL
"""TRAIN_MEAN_OF_AVAILABLE v_raw; used only when n >= 2 and no identifiable transition."""
T_FILL: Final = v0.T_FILL
"""TRAIN_MEDIAN_OF_AVAILABLE t_raw; used when no prior duration exists."""

DAYS_PRECISION: Final = 60
"""Significant digits of the Decimal day coordinate (see :func:`days_coordinate`)."""
PROBE_EVENT_ID: Final = "\x00lp-p-prediction-instant"
COST_BASIS: Final = "MEASURED_RESOURCES_ONLY"

_TRACEMALLOC_LOCK = threading.Lock()


class FrozenModelMismatch(RuntimeError):
    """The model file on disk is not the frozen reference P."""


class PredictionInstantViolation(ValueError):
    """A snapshot event does not lie strictly before the prediction instant."""


# --------------------------------------------------------------------------------------------
# Frozen model
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FrozenModel:
    """Immutable numbers of ``model.json`` (never fitted or modified here)."""

    sha256: str
    version: str
    configuration_id: str
    m: float
    h: float
    C: float
    feature_order: tuple[str, ...]
    preprocessing_version: str
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    weights: tuple[float, ...]
    intercept: float

    @property
    def model_id(self) -> str:
        return f"{self.version}/{self.configuration_id}"


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parse_frozen_model(raw: bytes, *, expected_sha256: str | None) -> FrozenModel:
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise FrozenModelMismatch(f"model sha256 {digest} != frozen {expected_sha256}")
    doc: dict[str, Any] = json.loads(raw.decode("utf-8"))
    order = require_p_features(doc["feature_order"])
    vectors = {k: tuple(float(x) for x in doc[k]) for k in ("mean", "scale", "weights")}
    if any(len(v) != len(order) for v in vectors.values()):
        raise FrozenModelMismatch("coefficient vectors do not match the feature order")
    if not all(math.isfinite(s) and s > 0 for s in vectors["scale"]):
        raise FrozenModelMismatch("non-positive scale")
    if doc.get("class_order", [0, 1]) != [0, 1]:
        raise FrozenModelMismatch("unexpected class order")
    return FrozenModel(
        sha256=digest,
        version=str(doc["version"]),
        configuration_id=str(doc["id"]),
        m=float(doc["m"]),
        h=float(doc["h"]),
        C=float(doc["C"]),
        feature_order=order,
        preprocessing_version=str(doc["preprocessing_version"]),
        mean=vectors["mean"],
        scale=vectors["scale"],
        weights=vectors["weights"],
        intercept=float(doc["intercept"]),
    )


def load_frozen_model(
    path: Path = MODEL_PATH, *, expected_sha256: str | None = FROZEN_MODEL_SHA256
) -> FrozenModel:
    """Load and verify the frozen P; raises :class:`FrozenModelMismatch` on any deviation."""
    model = parse_frozen_model(path.read_bytes(), expected_sha256=expected_sha256)
    if expected_sha256 == FROZEN_MODEL_SHA256 and (
        model.model_id != MODEL_ID or (model.m, model.h, model.C) != (10.0, 1.0, 0.1)
    ):
        raise FrozenModelMismatch("frozen model identity disagrees with m10-h1-c0.1")
    return model


# --------------------------------------------------------------------------------------------
# Event mapping and causal state at the prediction instant
# --------------------------------------------------------------------------------------------


def days_coordinate(t_seconds: int) -> Decimal:
    """``Decimal(t_seconds) / 86400`` evaluated with :data:`DAYS_PRECISION` digits.

    The quotient is exact whenever ``27 | t_seconds`` (every lesson start is); otherwise it is
    rounded at the 60th significant digit, far below float64 resolution, so ``float`` of any
    difference equals the correctly rounded exact rational (asserted by the W3 tests).
    """
    with localcontext() as ctx:
        ctx.prec = DAYS_PRECISION
        return Decimal(t_seconds) / Decimal(SECONDS_PER_DAY)


def exposures_from_history(
    snapshot: HistorySnapshot, *, attribution_version: str = "lp1"
) -> list[Exposure]:
    """Map the public history to C2 engine exposures (mapping ``lp-p-event-mapping-v1``)."""
    if attribution_version not in ("lp1", "target-only-v2"):
        raise ValueError("unknown attribution version")
    eligible = set(snapshot.eligible_subject_ids)
    out: list[Exposure] = []
    for event in snapshot.events:
        if event.t_seconds >= snapshot.prediction_t_seconds:
            raise PredictionInstantViolation(
                f"event {event.event_id} at t={event.t_seconds} is not before the prediction "
                f"instant t={snapshot.prediction_t_seconds}"
            )
        if event.event_id == PROBE_EVENT_ID:
            raise PredictionInstantViolation("event id collides with the prediction probe")
        if attribution_version == "target-only-v2" and event.y is None:
            continue
        days = days_coordinate(event.t_seconds)
        out.append(
            Exposure(event.event_id, event.target_subject, days, event.duration_s, False, event.y)
        )
        if attribution_version == "lp1":
            for tag in event.all_tags:
                if tag != event.target_subject and tag in eligible:
                    out.append(Exposure(event.event_id, tag, days, event.duration_s, False, None))
    return out


def prediction_instant_states(
    snapshot: HistorySnapshot, *, attribution_version: str = "lp1"
) -> dict[str, Snapshot]:
    """Frozen C2 engine state of every eligible subject at ``snapshot.prediction_t_seconds``."""
    exposures = exposures_from_history(snapshot, attribution_version=attribution_version)
    instant = days_coordinate(snapshot.prediction_t_seconds)
    probes = [
        Exposure(PROBE_EVENT_ID, subject, instant, None, False, None)
        for subject in snapshot.eligible_subject_ids
    ]
    with localcontext() as ctx:
        ctx.prec = DAYS_PRECISION
        replay = replay_student([*exposures, *probes], emit_all=True)
    states = {s.subject_id: s for s in replay.snapshots if s.event_id == PROBE_EVENT_ID}
    if sorted(states) != list(snapshot.eligible_subject_ids):
        raise RuntimeError("probe snapshots do not cover the eligible subjects")
    return states


def raw_features(states: Mapping[str, Snapshot], model: FrozenModel) -> dict[str, FeatureValues]:
    return {s: state.features(prior=PI_TRAIN, m=model.m, h=model.h) for s, state in states.items()}


def fill(values: FeatureValues) -> tuple[tuple[float, float, float, float], bool, bool]:
    """Numeric C1-order projection, identical to ``v0.snapshots.input_values``."""
    v_missing = values.v is None
    t_missing = values.t is None
    if v_missing != (values.v_status is VStatus.UNAVAILABLE_NO_TRANSITION):
        raise ValueError("V availability inconsistent with its status")
    x = (
        values.alpha,
        values.e_star,
        V_FILL if values.v is None else values.v,
        T_FILL if values.t is None else values.t,
    )
    return x, v_missing, t_missing


def standardize(x: Float, model: FrozenModel) -> Float:
    z: Float = (x - np.asarray(model.mean)) / np.asarray(model.scale)
    return z


def infer(z: Float, model: FrozenModel) -> tuple[Float, Float]:
    """(logit, probability) exactly as ``scripts/p_train.predict``."""
    logit: Float = z @ np.asarray(model.weights) + model.intercept
    p: Float = np.exp(-np.logaddexp(0.0, -logit))
    return logit, p


def _matrix(rows: Sequence[Sequence[float]]) -> Float:
    return np.asarray(rows, dtype=np.float64).reshape(len(rows), 4)


# --------------------------------------------------------------------------------------------
# Feature trace (independent QA recomputation)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjectTrace:
    subject_id: str
    n_exposures: int
    last_exposure_days: str | None
    delta_days: float | None
    """Engine value ``float(days - last_exposure_days)``."""
    delta_days_exact: float | None
    """``float(Fraction(prediction_t - last_exposure_t, 86400))`` (independent check)."""
    n_outcomes: int
    n_errors: int
    n_valid_transitions: int
    n_alternations: int
    n_tie_excluded_boundaries: int
    n_response_times: int
    sum_response_times: str
    """Exact rational sum of prior durations (``numerator/denominator``)."""
    alpha_status: str
    e_status: str
    v_status: str
    t_status: str
    raw_x: tuple[float, float, float | None, float | None]
    filled_x: tuple[float, float, float, float]
    v_imputed: bool
    t_imputed: bool
    z: tuple[float, float, float, float]
    logit: float
    p: float


@dataclass(frozen=True, slots=True)
class SnapshotTrace:
    snapshot_id: str
    trajectory_id: str
    day: int
    prediction_t_seconds: int
    model_sha256: str
    adapter_config_fingerprint: str
    prior: float
    v_fill: float
    t_fill: float
    subjects: tuple[SubjectTrace, ...]
    ordered_subject_ids: tuple[str, ...]

    def document(self) -> dict[str, Any]:
        return asdict(self)


def _last_exposure_seconds(
    snapshot: HistorySnapshot, *, attribution_version: str = "lp1"
) -> dict[str, int]:
    eligible = set(snapshot.eligible_subject_ids)
    last: dict[str, int] = {}
    for e in snapshot.events:
        if attribution_version == "target-only-v2":
            if e.y is not None:
                last[e.target_subject] = max(last.get(e.target_subject, e.t_seconds), e.t_seconds)
            continue
        for tag in e.all_tags:
            if tag == e.target_subject or tag in eligible:
                last[tag] = max(last.get(tag, e.t_seconds), e.t_seconds)
    return last


# --------------------------------------------------------------------------------------------
# Adapter
# --------------------------------------------------------------------------------------------


class PAdapter:
    """``PredictorAdapter`` for the frozen global P (no fitting, no online adaptation)."""

    def __init__(
        self,
        model: FrozenModel | None = None,
        *,
        measure_memory: bool = True,
        attribution_version: str = "lp1",
    ) -> None:
        if attribution_version not in ("lp1", "target-only-v2"):
            raise ValueError("unknown attribution version")
        self.model: FrozenModel = model if model is not None else load_frozen_model()
        self.model_key: ModelKey = "P"
        self.model_id: str = self.model.model_id
        self.model_version: str = self.model.sha256
        self.measure_memory = measure_memory
        self.attribution_version = attribution_version

    def config_document(self) -> dict[str, Any]:
        m = self.model
        doc: dict[str, Any] = {
            "adapter_version": ADAPTER_VERSION,
            "contract_version": CONTRACT_VERSION,
            "model_key": "P",
            "model_id": self.model_id,
            "model_sha256": m.sha256,
            "frozen_configuration_sha256": FROZEN_CONFIGURATION_SHA256,
            "frozen_model_git_commit": FROZEN_MODEL_GIT_COMMIT,
            "p_testing_closure_commit": P_TESTING_CLOSURE_COMMIT,
            "m": m.m,
            "h": m.h,
            "C": m.C,
            "feature_order": list(m.feature_order),
            "preprocessing_version": m.preprocessing_version,
            "prior": {
                "variant": "GLOBAL_TRAIN_PRIOR",
                "errors": PRIOR_ERRORS,
                "outcomes": PRIOR_OUTCOMES,
                "value": PI_TRAIN,
            },
            "v_fill": {"statistic": "TRAIN_MEAN_OF_AVAILABLE", "value": V_FILL},
            "t_fill": {"statistic": "TRAIN_MEDIAN_OF_AVAILABLE", "value": T_FILL},
            "event_mapping": {
                "version": EVENT_MAPPING_VERSION,
                "days": f"Decimal(t_seconds)/{SECONDS_PER_DAY} at {DAYS_PRECISION} digits",
                "target_subject": "Exposure(y=event.y, duration=event.duration_s)",
                "co_tagged_eligible_subjects": "Exposure(y=None, duration=event.duration_s)",
                "not_assessable": "y=None: updates E* and T only",
                "prediction_instant": "snapshot.prediction_t_seconds (probe exposure)",
            },
            "inference": "sigmoid(intercept + sum_j weights[j] * (x[j]-mean[j])/scale[j])",
            "online_adaptation": "NONE",
            "score_semantics": "PROBABILITY",
        }
        if self.attribution_version == "target-only-v2":
            doc["event_mapping"] = {
                "version": "target-only-v2",
                "days": f"Decimal(t_seconds)/{SECONDS_PER_DAY} at {DAYS_PRECISION} digits",
                "target_subject": "valid binary outcome only",
                "co_tagged_eligible_subjects": "metadata only",
                "not_assessable": "no practice or outcome",
                "prediction_instant": "snapshot.prediction_t_seconds (probe exposure)",
            }
        return doc

    def config_fingerprint(self) -> str:
        return fingerprint(self.config_document())

    # ---------------------------------------------------------------------------------- trace
    def trace(self, snapshot: HistorySnapshot) -> SnapshotTrace:
        """Per-subject raw X, filled X, z, logit and p (same code path as :meth:`predict`)."""
        model = self.model
        states = prediction_instant_states(snapshot, attribution_version=self.attribution_version)
        values = raw_features(states, model)
        subjects = list(snapshot.eligible_subject_ids)
        filled = [fill(values[s]) for s in subjects]
        z = standardize(_matrix([f[0] for f in filled]), model)
        logit, p = infer(z, model)
        last_t = _last_exposure_seconds(snapshot, attribution_version=self.attribution_version)
        rows: list[SubjectTrace] = []
        for i, s in enumerate(subjects):
            st, fv = states[s], values[s]
            exact = (
                float(Fraction(snapshot.prediction_t_seconds - last_t[s], SECONDS_PER_DAY))
                if s in last_t
                else None
            )
            rows.append(
                SubjectTrace(
                    subject_id=s,
                    n_exposures=st.n_exposures,
                    last_exposure_days=(
                        None if st.last_exposure_days is None else str(st.last_exposure_days)
                    ),
                    delta_days=st.delta_days,
                    delta_days_exact=exact,
                    n_outcomes=st.n_outcomes,
                    n_errors=st.n_errors,
                    n_valid_transitions=st.n_valid_transitions,
                    n_alternations=st.n_alternations,
                    n_tie_excluded_boundaries=st.n_tie_excluded_boundaries,
                    n_response_times=st.n_response_times,
                    sum_response_times=str(st.sum_response_times),
                    alpha_status=fv.alpha_status.value,
                    e_status=fv.e_status.value,
                    v_status=fv.v_status.value,
                    t_status=fv.t_status.value,
                    raw_x=(fv.alpha, fv.e_star, fv.v, fv.t),
                    filled_x=filled[i][0],
                    v_imputed=filled[i][1],
                    t_imputed=filled[i][2],
                    z=(float(z[i, 0]), float(z[i, 1]), float(z[i, 2]), float(z[i, 3])),
                    logit=float(logit[i]),
                    p=float(p[i]),
                )
            )
        risk = {r.subject_id: r.p for r in rows}
        return SnapshotTrace(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            prediction_t_seconds=snapshot.prediction_t_seconds,
            model_sha256=model.sha256,
            adapter_config_fingerprint=self.config_fingerprint(),
            prior=PI_TRAIN,
            v_fill=V_FILL,
            t_fill=T_FILL,
            subjects=tuple(rows),
            ordered_subject_ids=order_by_risk(risk),
        )

    # -------------------------------------------------------------------------------- predict
    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        """Score every eligible subject; never raises (failures become a FAILED record)."""
        own_tracing = False
        if self.measure_memory and _TRACEMALLOC_LOCK.acquire(blocking=False):
            if tracemalloc.is_tracing():
                _TRACEMALLOC_LOCK.release()
            else:
                tracemalloc.start()
                own_tracing = True
        phases: dict[str, float] = {}
        cpu0 = time.process_time()
        start = time.perf_counter()
        try:
            try:
                risk = self._score(snapshot, phases)
                tick = time.perf_counter()
                ordered = order_by_risk(risk)
                phases["ranking"] = (time.perf_counter() - tick) * 1e3
                failure: str | None = None
            except Exception as exc:  # explicit FAILED record instead of raising
                risk, ordered, failure = {}, (), f"{type(exc).__name__}: {exc}"
            wall_ms = (time.perf_counter() - start) * 1e3
            cpu_ms = (time.process_time() - cpu0) * 1e3
            phases["end_to_end"] = wall_ms
            peak = tracemalloc.get_traced_memory()[1] if own_tracing else None
        finally:
            if own_tracing:
                tracemalloc.stop()
                _TRACEMALLOC_LOCK.release()
        usage = UsageRecord(
            component="P",
            category="COMPETITOR",
            requests=0,
            primitive_evaluations=len(risk),
            cost_usd_observed=None,
            cost_usd_estimated=None,
            cost_basis=COST_BASIS,
            wall_ms=wall_ms,
            cpu_ms=cpu_ms,
            peak_memory_bytes=peak,
            phases_ms=phases,
        )
        ok = failure is None
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key="P",
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status="OK" if ok else "FAILED",
            ordered_subject_ids=ordered,
            score_semantics="PROBABILITY",
            risk_by_subject=dict(risk) if ok else None,
            raw_scores=dict(risk) if ok else None,
            usage=usage,
            latency_ms=wall_ms,
            failure_detail=failure,
            adapter_config_fingerprint=self.config_fingerprint(),
        )

    def _score(self, snapshot: HistorySnapshot, phases: dict[str, float]) -> dict[str, float]:
        model = self.model
        tick = time.perf_counter()
        states = prediction_instant_states(snapshot, attribution_version=self.attribution_version)
        values = raw_features(states, model)
        phases["feature_reconstruction"] = (time.perf_counter() - tick) * 1e3

        tick = time.perf_counter()
        subjects = list(snapshot.eligible_subject_ids)
        x = _matrix([fill(values[s])[0] for s in subjects])
        z = standardize(x, model)
        phases["preprocessing"] = (time.perf_counter() - tick) * 1e3

        tick = time.perf_counter()
        _, p = infer(z, model)
        risk = {s: float(p[i]) for i, s in enumerate(subjects)}
        phases["inference"] = (time.perf_counter() - tick) * 1e3
        return risk
