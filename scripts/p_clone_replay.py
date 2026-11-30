"Atomic prequential clone replay with an append-only per-batch journal."

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

Vector = NDArray[np.float64]
Outcomes = Callable[[tuple[str, ...]], Mapping[str, int]]


@dataclass(frozen=True)
class Arm:
    name: str
    base: tuple[float, ...]
    intercept: float
    eta: float
    shrinkage: float
    model_version: str


@dataclass(frozen=True)
class Batch:
    student: str
    index: int
    snapshots: tuple[str, ...]
    z: Vector


class Replay:
    """Each database has its own arm contract; a batch commits predictions and state together."""

    def __init__(self, path: Path, arm: Arm) -> None:
        if not arm.base or arm.eta <= 0 or arm.shrinkage < 0:
            raise ValueError("Invalid clone configuration")
        self.arm = arm
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS contract (identity TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS batch_journal (
                student TEXT, batch INTEGER, input_hash TEXT NOT NULL,
                n_inputs INTEGER NOT NULL, n_supervised INTEGER NOT NULL DEFAULT 0,
                pre TEXT NOT NULL, post TEXT, gradient TEXT,
                PRIMARY KEY(student,batch)
            );
            CREATE TABLE IF NOT EXISTS predictions (
                snapshot TEXT PRIMARY KEY, student TEXT NOT NULL, batch INTEGER NOT NULL,
                p REAL NOT NULL, FOREIGN KEY(student,batch) REFERENCES batch_journal
            );
            CREATE INDEX IF NOT EXISTS prediction_batch ON predictions(student,batch);
        """)
        identity = json.dumps(arm.__dict__, sort_keys=True)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            stored = self.db.execute("SELECT identity FROM contract").fetchall()
            if stored and stored != [(identity,)]:
                raise ValueError("Journal belongs to another arm or configuration")
            if not stored:
                self.db.execute("INSERT INTO contract VALUES (?)", (identity,))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            self.db.close()
            raise

    def close(self) -> None:
        self.db.close()

    def step(self, batch: Batch, observe: Outcomes) -> dict[str, float]:
        expected_shape = (len(batch.snapshots), len(self.arm.base))
        if (
            not batch.snapshots
            or len(set(batch.snapshots)) != len(batch.snapshots)
            or batch.z.shape != expected_shape
            or not np.isfinite(batch.z).all()
        ):
            raise ValueError("Invalid batch projection")
        identity = hashlib.sha256(
            json.dumps(batch.snapshots).encode() + batch.z.astype("<f8").tobytes()
        ).hexdigest()
        self.db.execute("SAVEPOINT replay_batch")
        try:
            existing = self.db.execute(
                "SELECT input_hash FROM batch_journal WHERE student=? AND batch=?",
                (batch.student, batch.index),
            ).fetchone()
            if existing is not None:
                if existing[0] != identity:
                    raise ValueError("Previously processed batch has different inputs")
                rows = self.db.execute(
                    "SELECT snapshot,p FROM predictions WHERE student=? AND batch=?",
                    (batch.student, batch.index),
                )
                previous: dict[str, float] = dict(rows)
                self.db.execute("RELEASE replay_batch")
                return previous
            state = self.db.execute(
                "SELECT batch,post FROM batch_journal WHERE student=? ORDER BY batch DESC LIMIT 1",
                (batch.student,),
            ).fetchone()
            if state is not None and state[0] >= batch.index:
                raise ValueError("Out-of-order causal batch")
            base = np.asarray(self.arm.base)
            pre = (
                np.array([*self.arm.base, self.arm.intercept])
                if state is None
                else np.asarray(json.loads(state[1]), dtype=np.float64)
            )
            score = batch.z @ pre[:-1] + pre[-1]
            p = np.exp(-np.logaddexp(0, -score))
            if not np.isfinite(score).all():
                raise ArithmeticError("Non-finite online score")
            result = dict(zip(batch.snapshots, p.tolist(), strict=True))
            self.db.execute(
                "INSERT INTO batch_journal(student,batch,input_hash,n_inputs,pre) "
                "VALUES(?,?,?,?,?)",
                (batch.student, batch.index, identity, len(p), json.dumps(pre.tolist())),
            )
            self.db.executemany(
                "INSERT INTO predictions VALUES(?,?,?,?)",
                ((sid, batch.student, batch.index, prob) for sid, prob in result.items()),
            )
            # The callback is first invoked after every batch prediction is written.
            outcomes = observe(batch.snapshots)
            if set(outcomes) - result.keys() or any(y not in (0, 1) for y in outcomes.values()):
                raise ValueError("Callback returned a foreign snapshot or nonbinary outcome")
            gradient = None
            post = pre
            if outcomes:
                indices = [i for i, sid in enumerate(batch.snapshots) if sid in outcomes]
                y = np.asarray([outcomes[batch.snapshots[i]] for i in indices])
                residual = p[indices] - y
                weight_gradient = (residual[:, None] * batch.z[indices]).mean(
                    axis=0
                ) + self.arm.shrinkage * (pre[:-1] - base)
                gradient = np.append(weight_gradient, residual.mean())
                post = pre - self.arm.eta * gradient
                if not np.isfinite(post).all():
                    raise ArithmeticError("Non-finite online parameters")
            self.db.execute(
                "UPDATE batch_journal SET n_supervised=?,post=?,gradient=? "
                "WHERE student=? AND batch=?",
                (
                    len(outcomes),
                    json.dumps(post.tolist()),
                    None if gradient is None else json.dumps(gradient.tolist()),
                    batch.student,
                    batch.index,
                ),
            )
            self.db.execute("RELEASE replay_batch")
            return result
        except BaseException:
            self.db.execute("ROLLBACK TO replay_batch")
            self.db.execute("RELEASE replay_batch")
            raise


def verify(path: Path) -> dict[str, object]:
    """Scalar synthetic oracle, including rollback and reopening an existing journal."""
    arm = Arm("FULL", (0.5,), -0.25, 0.1, 0.3, "synthetic-v1")
    replay = Replay(path, arm)
    batch = Batch("one", 1, ("a", "b", "exposure"), np.asarray([[2.0], [-1.0], [3.0]]))
    pa = 1 / (1 + math.exp(-0.75))
    pb = 1 / (1 + math.exp(0.75))

    def observe(ids: tuple[str, ...]) -> Mapping[str, int]:
        assert replay.db.execute("SELECT count(*) FROM predictions").fetchone() == (len(ids),)
        return {"a": 1, "b": 0}

    actual = replay.step(batch, observe)
    assert abs(actual["a"] - pa) < 1e-15 and abs(actual["b"] - pb) < 1e-15
    wg = (2 * (pa - 1) - pb) / 2
    bg = (pa - 1 + pb) / 2
    expected = np.array([0.5 - 0.1 * wg, -0.25 - 0.1 * bg])
    stored = replay.db.execute("SELECT post FROM batch_journal").fetchone()[0]
    np.testing.assert_allclose(json.loads(stored), expected, atol=1e-15, rtol=0)
    other = replay.step(Batch("two", 1, ("c",), batch.z[:1]), lambda _: {})
    assert abs(other["c"] - pa) < 1e-15
    replay.step(Batch("one", 2, ("d",), batch.z[:1]), lambda _: {})
    row = replay.db.execute(
        "SELECT pre,post,gradient FROM batch_journal WHERE student='one' AND batch=2"
    ).fetchone()
    assert row[0] == row[1] and row[2] is None
    third = Batch("one", 3, ("e",), batch.z[:1])
    try:
        replay.step(third, lambda _: {"foreign": 1})
    except ValueError:
        assert replay.db.execute(
            "SELECT count(*) FROM predictions WHERE snapshot='e'"
        ).fetchone() == (0,)
    else:
        raise AssertionError("Foreign outcome accepted")
    replay.close()
    replay = Replay(path, arm)

    def denied(_: tuple[str, ...]) -> Mapping[str, int]:
        raise AssertionError("A resumed batch cannot reobserve outcomes")

    assert replay.step(batch, denied) == actual
    third_p = replay.step(third, lambda _: {"e": 1})["e"]
    expected_w = expected[0] - 0.1 * (2 * (third_p - 1) + 0.3 * (expected[0] - 0.5))
    expected_b = expected[1] - 0.1 * (third_p - 1)
    newest = replay.db.execute(
        "SELECT post FROM batch_journal WHERE student='one' AND batch=3"
    ).fetchone()[0]
    np.testing.assert_allclose(json.loads(newest), [expected_w, expected_b], atol=1e-15, rtol=0)
    replay.close()
    return {
        "status": "PASS",
        "cases": [
            "scalar gradient",
            "same-batch pre-update",
            "student isolation",
            "no outcome no update",
            "rollback",
            "reopening and idempotency",
            "base-centered regularization",
        ],
    }
