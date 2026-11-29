"""Isolated read-only interfaces over a published V0 revision.

* :class:`PredictionInputs`  - the ONLY interface for a future prediction adapter. It opens the
  input store alone, behind an SQLite authorizer that refuses ``ATTACH`` and any table other than
  the input tables, so no target, future outcome, current duration, post-response attribution
  state or horizon information is reachable through it.
* :class:`ObservableHistory` - the causal prefix (strictly earlier batches) of a snapshot, for
  comparators that build their own representation of the same history.
* :class:`ValidationEvaluation` - the evaluation harness side: H = 1 targets, window members,
  horizon status, coverage, and the association of future prediction snapshots with outcomes.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.c2 import features as fx
from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.access import ROOT
from buildarticle.data.v0.contract import HorizonStatus

INPUT_TABLES = frozenset({"input_snapshots", "numeric_snapshots", "parameters", "metadata"})
Matrix = list[tuple[float, float, float, float]]


def revision_dir(revision: str = "v1", root: Path = ROOT) -> Path:
    return root / v0.OUTPUT_ROOT / revision


def _ro(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(path)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db


def _input_authorizer(
    action: int, arg1: str | None, _arg2: str | None, _db: str | None, _src: str | None
) -> int:
    if action == sqlite3.SQLITE_ATTACH:
        return sqlite3.SQLITE_DENY
    if (
        action == sqlite3.SQLITE_READ
        and arg1 is not None
        and arg1 not in INPUT_TABLES
        and not arg1.startswith("sqlite_")
    ):
        return sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _dicts(db: sqlite3.Connection, query: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = db.execute(query, args)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur]


class _Base:
    db: sqlite3.Connection

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> _Base:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class PredictionInputs(_Base):
    """Prediction-facing input snapshots: no target or future information is reachable."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or revision_dir()
        self.db = _ro(self.directory / v0.INPUTS_DB)
        self.db.set_authorizer(_input_authorizer)
        self.meta = dict(self.db.execute("SELECT key, value FROM metadata"))
        if json.loads(self.meta["model_features"]) != list(v0.MODEL_FEATURES):
            raise ValueError("input store feature order differs from the C1 contract")
        self.parameters = {
            k: json.loads(v) for k, v in self.db.execute("SELECT key, value FROM parameters")
        }

    def __enter__(self) -> PredictionInputs:
        return self

    @property
    def status(self) -> str:
        return str(self.meta["status"])

    def pairs(self) -> list[tuple[str, str]]:
        return list(
            self.db.execute(
                "SELECT DISTINCT student_id, subject_id FROM input_snapshots "
                "ORDER BY student_id, subject_id"
            )
        )

    def snapshot(self, snapshot_id: str) -> dict[str, Any]:
        rows = _dicts(
            self.db, "SELECT * FROM input_snapshots WHERE snapshot_id = ?", (snapshot_id,)
        )
        if not rows:
            raise KeyError("unknown snapshot")
        return rows[0]

    def pair_snapshots(self, student: str, subject: str) -> list[dict[str, Any]]:
        """Immutable input snapshots of one student x subject, in causal order."""
        return _dicts(
            self.db,
            "SELECT * FROM input_snapshots WHERE student_id = ? AND subject_id = ? "
            "ORDER BY causal_batch_index, event_id",
            (student, subject),
        )

    def iter_numeric(
        self, m: float = v0.DEFAULT_M, h: float = v0.DEFAULT_H, chunk: int = 100_000
    ) -> Iterator[tuple[list[str], Matrix]]:
        """(snapshot ids, X in C1 order) in canonical order for an authorized (m, h)."""
        if m not in v0.AUTHORIZED_M or h not in v0.AUTHORIZED_H:
            raise ValueError("only m in {2,5,10} and h in {1,7,30} are authorized")
        default = (m, h) == (v0.DEFAULT_M, v0.DEFAULT_H)
        prior = float(self.parameters["pi_train"])
        cur = self.db.execute(
            "SELECT s.snapshot_id, n.alpha, n.e_star, n.v, n.t, s.n_errors, s.n_outcomes, "
            "s.delta_days FROM numeric_snapshots n JOIN input_snapshots s USING(snapshot_key) "
            "ORDER BY n.snapshot_key"
        )
        while batch := cur.fetchmany(chunk):
            ids: list[str] = []
            xs: Matrix = []
            for sid, alpha, e_star, v, t, n_err, n_out, delta in batch:
                if not default:
                    alpha = fx.alpha(n_err, n_out, prior, m)
                    e_star = fx.e_star(delta, h)
                ids.append(sid)
                xs.append((alpha, e_star, v, t))
            yield ids, xs

    def numeric_matrix(
        self, m: float = v0.DEFAULT_M, h: float = v0.DEFAULT_H
    ) -> tuple[list[str], Matrix]:
        ids: list[str] = []
        xs: Matrix = []
        for i, x in self.iter_numeric(m, h):
            ids.extend(i)
            xs.extend(x)
        return ids, xs


class ObservableHistory(_Base):
    """Causal prefix of a snapshot: exposures of strictly earlier batches of the student."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or revision_dir()
        self.db = _ro(self.directory / v0.OBSERVATIONS_DB)
        self._inputs = PredictionInputs(self.directory)

    def __enter__(self) -> ObservableHistory:
        return self

    def close(self) -> None:
        self._inputs.close()
        super().close()

    def prefix(self, snapshot_id: str, *, all_subjects: bool = False) -> list[dict[str, Any]]:
        snap = self._inputs.snapshot(snapshot_id)
        subject = "" if all_subjects else "AND h.subject_id = ? "
        args: tuple[Any, ...] = (snap["student_id"], snap["causal_batch_index"])
        if not all_subjects:
            args += (snap["subject_id"],)
        return _dicts(
            self.db,
            "SELECT h.student_id, h.subject_id, h.causal_batch_index, h.event_id, h.y, "
            "h.supervised, h.attribution_pending, l.days, l.days_original, "
            "l.effective_duration, l.duration_status, l.exercise_id "
            "FROM exposure_history h JOIN event_ledger l USING(event_id) "
            f"WHERE h.student_id = ? AND h.causal_batch_index < ? {subject}"
            "ORDER BY h.causal_batch_index, h.subject_id, h.event_id",
            args,
        )

    def student_subject_history(self, student: str, subject: str) -> list[dict[str, Any]]:
        """Whole exposure history of a pair (restricted; evaluation and audit use only)."""
        return _dicts(
            self.db,
            "SELECT * FROM exposure_history WHERE student_id = ? AND subject_id = ? "
            "ORDER BY causal_batch_index, event_id",
            (student, subject),
        )


@dataclass(frozen=True, slots=True)
class PredictionSnapshot:
    """Future (post-training) prediction record; V0 never creates one."""

    snapshot_id: str
    model_version: str
    preprocessing_version: str
    x_transformed: tuple[float, ...]
    p: float
    parameter_provenance: str

    def validate(self) -> None:
        if not (math.isfinite(self.p) and 0.0 <= self.p <= 1.0):
            raise ValueError("prediction probability outside [0, 1]")
        if len(self.x_transformed) != len(v0.MODEL_FEATURES):
            raise ValueError("transformed vector must follow the C1 four-feature order")
        if not self.model_version or not self.preprocessing_version:
            raise ValueError("prediction snapshot needs model and preprocessing versions")


HORIZON_COLUMNS = tuple(f"h{h}" for h in v0.INDEXED_HORIZONS)


class ValidationEvaluation(_Base):
    """Evaluation-only access to targets, future outcome windows and censoring."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or revision_dir()
        self.db = _ro(self.directory / v0.EVALUATION_DB)
        self.meta = dict(self.db.execute("SELECT key, value FROM metadata"))

    def __enter__(self) -> ValidationEvaluation:
        return self

    def target(self, snapshot_id: str) -> dict[str, Any]:
        rows = _dicts(self.db, "SELECT * FROM anchor_targets WHERE snapshot_id = ?", (snapshot_id,))
        if not rows:
            raise KeyError("unknown snapshot")
        return rows[0]

    def h1_targets(self) -> dict[str, int]:
        return {
            sid: int(y)
            for sid, y in self.db.execute(
                "SELECT snapshot_id, y FROM anchor_targets WHERE target_status = 'H1_ELIGIBLE' "
                "ORDER BY snapshot_key"
            )
        }

    def horizon_status(
        self, snapshot_id: str, rule: str = v0.HORIZON_RULE
    ) -> dict[int, HorizonStatus]:
        if rule not in v0.HORIZON_RULES:
            raise ValueError("unknown horizon rule")
        row = self.db.execute(
            "SELECT " + ", ".join(HORIZON_COLUMNS) + " FROM horizon_status h "
            "JOIN anchor_targets t USING(snapshot_key) WHERE t.snapshot_id = ? AND h.rule = ?",
            (snapshot_id, rule),
        ).fetchone()
        if row is None:
            raise KeyError("unknown snapshot")
        return {h: HorizonStatus(s) for h, s in zip(v0.INDEXED_HORIZONS, row, strict=True)}

    def window(
        self, snapshot_id: str, horizon: int, rule: str = v0.HORIZON_RULE
    ) -> tuple[HorizonStatus, list[dict[str, Any]]]:
        """Status and members of one horizon under a stored rule (primary by default).

        COMPLETE windows return exactly ``horizon`` outcome members (anchor first). Other
        statuses return the candidate members needed to inspect the censoring or ambiguity.
        """
        if horizon not in v0.INDEXED_HORIZONS:
            raise ValueError("horizon outside 1..10")
        status = self.horizon_status(snapshot_id, rule)[horizon]
        members = _dicts(
            self.db,
            "SELECT m.role, m.batch_index, m.batch_rank, m.pos_lo, m.pos_hi, "
            "t.snapshot_id AS member_snapshot_id, t.event_id, t.target_status, t.y "
            "FROM window_members m JOIN anchor_targets a ON a.snapshot_key = m.snapshot_key "
            "JOIN anchor_targets t ON t.snapshot_key = m.member_key "
            "WHERE a.snapshot_id = ? AND m.rule = ? "
            "ORDER BY m.batch_index, m.pos_lo, m.member_key",
            (snapshot_id, rule),
        )
        if status is HorizonStatus.COMPLETE:
            members = [
                r
                for r in members
                if r["role"] in ("ANCHOR", "ANCHOR_BATCH_SUCCESSOR", "SUBSEQUENT")
                and r["pos_hi"] <= horizon
            ]
            if len(members) != horizon:
                raise ValueError("complete window does not hold exactly H outcomes")
        return status, members

    def coverage(self, horizon: int, rule: str = v0.HORIZON_RULE) -> dict[str, int]:
        if horizon not in v0.INDEXED_HORIZONS or rule not in v0.HORIZON_RULES:
            raise ValueError("horizon outside 1..10 or unknown rule")
        query = f"SELECT h{horizon} FROM horizon_status WHERE rule = ?"  # noqa: S608
        return dict(Counter(s for (s,) in self.db.execute(query, (rule,))))

    def associate(
        self,
        predictions: Iterable[PredictionSnapshot],
        horizon: int = 1,
        rule: str = v0.HORIZON_RULE,
    ) -> Iterator[tuple[PredictionSnapshot, HorizonStatus, list[int]]]:
        """Join future prediction snapshots with their prepared outcomes (never the reverse)."""
        for prediction in predictions:
            prediction.validate()
            status, members = self.window(prediction.snapshot_id, horizon, rule)
            outcomes = [int(r["y"]) for r in members] if status is HorizonStatus.COMPLETE else []
            yield prediction, status, outcomes

    def adaptive_window(
        self, prediction: PredictionSnapshot, rule: str = v0.HORIZON_RULE
    ) -> tuple[int, HorizonStatus, list[int]]:
        """H(P) window of a prediction (protocol B); computed only after inference."""
        prediction.validate()
        horizon = v0.adaptive_horizon(prediction.p)
        _, status, outcomes = next(self.associate([prediction], horizon, rule))
        return horizon, status, outcomes
