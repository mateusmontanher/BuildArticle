"""C2 materialization: Student -> Subject -> dataset, plus the global union for P.

Layers written to one restricted SQLite revision (``contract.OUTPUT_DB``):

* ``event_ledger``     one row per real attempt (535,638), temporal position and the effective
                       attempt duration after the C1.1 overlay;
* ``subject_history``  one row per (student, event, subject) observation (all 1,635,321),
                       with P30/exposure/primary masks and which states the row updates;
                       its P30 rows are the exposure histories, its supervised rows the
                       supervised histories;
* ``feature_rows``     the factual feature dataset D(u, c): one pre-batch snapshot per
                       supervised P30 observation, unavailable values kept as NULL + reason;
* ``pair_manifest``    one row per student x subject history, with counts and a logical hash;
* ``model_*``          the model-ready projection (exactly four finite features in the C1
                       order, target stored separately), built only from approved residual
                       decisions (:mod:`buildarticle.data.c2.decisions`).

The global training matrix is the disjoint union of the D(u, c) rows, enumerated in the
canonical order (student, subject, causal batch, event).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from buildarticle.data.c2 import contract as c2
from buildarticle.data.c2.access import PROJECT_TRAIN, ROOT, VerifiedInputs, open_inputs
from buildarticle.data.c2.contract import DurationStatus, TemporalStatus
from buildarticle.data.c2.decisions import Decisions, Fallback, PriorVariant
from buildarticle.data.c2.engine import Exposure, Snapshot, replay_student
from buildarticle.data.c2.preprocessing import PriorTotals, fit_mean, fit_median
from buildarticle.data.slam.ids import decode_native

SCHEMA = "c2-student-subject-features-v1"
EVENT_PREFIX = "slam.en_es.a."

DDL = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE subjects (subject_id TEXT PRIMARY KEY, p30 INTEGER NOT NULL CHECK(p30 IN (0,1)));
CREATE TABLE event_ledger (
    event_id TEXT PRIMARY KEY, student_id TEXT NOT NULL, exercise_id TEXT NOT NULL,
    session_id TEXT NOT NULL, exercise_index INTEGER NOT NULL,
    source_partition TEXT NOT NULL, project_partition TEXT NOT NULL,
    replay_order INTEGER NOT NULL, source_order INTEGER NOT NULL,
    days REAL, days_original TEXT NOT NULL, tied_with_previous INTEGER NOT NULL,
    causal_batch_index INTEGER NOT NULL, temporal_status TEXT NOT NULL,
    session_type TEXT NOT NULL, format TEXT NOT NULL, route TEXT NOT NULL,
    terminal_status TEXT NOT NULL, raw_response_seconds REAL, response_time_original TEXT,
    effective_duration REAL, duration_status TEXT NOT NULL,
    n_candidate_subjects INTEGER NOT NULL, n_p30_exposures INTEGER NOT NULL,
    n_supervised_targets INTEGER NOT NULL,
    UNIQUE(student_id, replay_order)
);
CREATE INDEX ledger_student_batch ON event_ledger(student_id, causal_batch_index);
CREATE TABLE subject_history (
    student_id TEXT NOT NULL,
    subject_id TEXT NOT NULL REFERENCES subjects DEFERRABLE INITIALLY DEFERRED,
    causal_batch_index INTEGER NOT NULL,
    event_id TEXT NOT NULL REFERENCES event_ledger DEFERRABLE INITIALLY DEFERRED,
    p30_mask INTEGER NOT NULL, exposure_confirmed INTEGER NOT NULL,
    primary_mask INTEGER NOT NULL, supervised INTEGER NOT NULL, y INTEGER,
    np5 INTEGER NOT NULL, raw_state TEXT, unavailable_reason TEXT,
    attribution_policy TEXT NOT NULL, attribution_model TEXT,
    updates_recency INTEGER NOT NULL, updates_duration INTEGER NOT NULL,
    updates_outcome INTEGER NOT NULL,
    PRIMARY KEY(student_id, subject_id, causal_batch_index, event_id)
) WITHOUT ROWID;
CREATE UNIQUE INDEX subject_history_key ON subject_history(student_id, event_id, subject_id);
CREATE TABLE feature_rows (
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL, causal_batch_index INTEGER NOT NULL,
    event_id TEXT NOT NULL, exercise_id TEXT NOT NULL, session_id TEXT NOT NULL,
    exercise_index INTEGER NOT NULL, days REAL NOT NULL, days_original TEXT NOT NULL,
    source_order INTEGER NOT NULL, source_partition TEXT NOT NULL,
    project_partition TEXT NOT NULL, primary_mask INTEGER NOT NULL, p30_mask INTEGER NOT NULL,
    exposure_confirmed INTEGER NOT NULL, label_provenance TEXT NOT NULL, raw_state TEXT,
    attribution_model TEXT, y INTEGER NOT NULL CHECK(y IN (0,1)),
    alpha REAL NOT NULL, alpha_loso REAL NOT NULL, alpha_status TEXT NOT NULL,
    e_star REAL NOT NULL, e_status TEXT NOT NULL,
    v_raw REAL, v_availability_reason TEXT NOT NULL, v_corrected REAL,
    t_raw REAL, t_availability_reason TEXT NOT NULL,
    n_outcomes INTEGER NOT NULL, n_errors INTEGER NOT NULL, n_exposures INTEGER NOT NULL,
    last_exposure_days REAL, delta_days REAL, n_outcome_groups INTEGER NOT NULL,
    n_valid_transitions INTEGER NOT NULL, n_alternations INTEGER NOT NULL,
    n_tie_excluded_boundaries INTEGER NOT NULL, n_internal_tied_outcomes INTEGER NOT NULL,
    n_response_times INTEGER NOT NULL, sum_response_times REAL NOT NULL,
    n_imputed_response_times INTEGER NOT NULL, cold_start_outcome INTEGER NOT NULL,
    PRIMARY KEY(student_id, subject_id, causal_batch_index, event_id),
    FOREIGN KEY(student_id, event_id, subject_id)
        REFERENCES subject_history(student_id, event_id, subject_id)
        DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;
CREATE UNIQUE INDEX feature_key ON feature_rows(student_id, event_id, subject_id);
CREATE VIEW features AS
SELECT f.*,
       (SELECT value FROM metadata WHERE key='feature_contract_version')
           AS feature_contract_version,
       (SELECT value FROM metadata WHERE key='source_fingerprint')
           AS source_fingerprint
FROM feature_rows f;
CREATE VIEW exposure_history AS
SELECT * FROM subject_history WHERE exposure_confirmed = 1;
CREATE VIEW supervised_history AS
SELECT * FROM subject_history WHERE supervised = 1;
CREATE TABLE student_prior (
    student_id TEXT PRIMARY KEY, n_outcomes INTEGER NOT NULL, n_errors INTEGER NOT NULL,
    prior_loso REAL NOT NULL
);
CREATE TABLE pair_manifest (
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL, n_exposures INTEGER NOT NULL,
    n_exposure_only INTEGER NOT NULL, n_rows INTEGER NOT NULL, n_errors INTEGER NOT NULL,
    n_correct INTEGER NOT NULL, n_cold_start_rows INTEGER NOT NULL,
    n_v_available INTEGER NOT NULL, n_v_unavailable INTEGER NOT NULL,
    n_t_available INTEGER NOT NULL, n_exposure_batches INTEGER NOT NULL,
    first_batch INTEGER NOT NULL, last_batch INTEGER NOT NULL,
    first_days REAL NOT NULL, last_days REAL NOT NULL,
    first_supervised_days REAL, last_supervised_days REAL,
    supervised_coverage REAL NOT NULL, logical_sha256 TEXT NOT NULL,
    PRIMARY KEY(student_id, subject_id)
) WITHOUT ROWID;
CREATE TABLE preprocessing (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE model_rows (
    row_id INTEGER PRIMARY KEY, student_id TEXT NOT NULL, subject_id TEXT NOT NULL,
    causal_batch_index INTEGER NOT NULL, event_id TEXT NOT NULL,
    UNIQUE(student_id, event_id, subject_id),
    FOREIGN KEY(student_id, event_id, subject_id)
        REFERENCES feature_rows(student_id, event_id, subject_id)
);
CREATE TABLE model_x (
    row_id INTEGER PRIMARY KEY REFERENCES model_rows,
    alpha REAL NOT NULL, e_star REAL NOT NULL, v REAL NOT NULL, t REAL NOT NULL
);
CREATE TABLE model_y (
    row_id INTEGER PRIMARY KEY REFERENCES model_rows, y INTEGER NOT NULL CHECK(y IN (0,1))
);
CREATE TABLE model_imputation (
    row_id INTEGER PRIMARY KEY REFERENCES model_rows,
    v_imputed INTEGER NOT NULL, t_imputed INTEGER NOT NULL
);
"""

FACTUAL_TABLES: tuple[tuple[str, str], ...] = (
    ("subjects", "subject_id"),
    ("event_ledger", "event_id"),
    ("subject_history", "student_id, subject_id, causal_batch_index, event_id"),
    ("feature_rows", "student_id, subject_id, causal_batch_index, event_id"),
    ("student_prior", "student_id"),
    ("pair_manifest", "student_id, subject_id"),
)
MODEL_TABLES: tuple[tuple[str, str], ...] = (
    ("preprocessing", "key"),
    ("model_rows", "row_id"),
    ("model_x", "row_id"),
    ("model_y", "row_id"),
    ("model_imputation", "row_id"),
)
FINGERPRINT_KEYS = ("factual_logical_sha256", "model_logical_sha256", "logical_sha256", "status")


def canonical_row(row: tuple[Any, ...] | list[Any]) -> str:
    return json.dumps(list(row), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def table_digest(db: sqlite3.Connection, tables: tuple[tuple[str, str], ...]) -> str:
    digest = hashlib.sha256()
    for table, order in tables:
        query = f"SELECT * FROM {table} ORDER BY {order}"
        digest.update((query + "\n").encode())
        for row in db.execute(query):
            digest.update((canonical_row(row) + "\n").encode())
    return digest.hexdigest()


def logical_fingerprints(db: sqlite3.Connection) -> dict[str, str]:
    meta = hashlib.sha256()
    for key, value in db.execute("SELECT key, value FROM metadata ORDER BY key"):
        if key not in FINGERPRINT_KEYS:
            meta.update((canonical_row([key, value]) + "\n").encode())
    factual = table_digest(db, FACTUAL_TABLES)
    model = table_digest(db, MODEL_TABLES)
    overall = hashlib.sha256(f"{meta.hexdigest()}\n{factual}\n{model}\n".encode()).hexdigest()
    return {
        "factual_logical_sha256": factual,
        "model_logical_sha256": model,
        "logical_sha256": overall,
    }


# --------------------------------------------------------------------------- ledger


@dataclass(frozen=True, slots=True)
class LedgerEvent:
    event_id: str
    student_id: str
    exercise_id: str
    session_id: str
    exercise_index: int
    source_partition: str
    replay_order: int
    source_order: int
    days: float | None
    days_original: str
    clock: Decimal | None
    tied_with_previous: int
    session_type: str
    format: str
    route: str
    terminal_status: str
    raw_seconds: float | None
    raw_time_text: str | None
    duration: float | None
    duration_status: DurationStatus


def _clock(text: str) -> Decimal | None:
    try:
        value = Decimal(text)
    except ArithmeticError:
        return None
    return value if value.is_finite() and value >= 0 else None


def load_ledger(inp: VerifiedInputs) -> dict[str, LedgerEvent]:
    ledger: dict[str, LedgerEvent] = {}
    overlay = inp.overlay.values
    used: set[str] = set()
    query = (
        "SELECT event_id, student_ref, item, provider_split, replay_order, source_order, days, "
        "days_original, days_tie, session_type, format, route, terminal_status, "
        "response_seconds, response_time_original FROM events"
    )
    for row in inp.db.execute(query):
        (event, student, item, provider, replay, source, days, text, tie, stype, fmt, route) = row[
            :12
        ]
        terminal, seconds, raw_text = row[12:]
        if not event.startswith(EVENT_PREFIX):
            raise ValueError("unexpected attempt id namespace")
        native = decode_native(event[len(EVENT_PREFIX) :])
        if len(native) != 10 or not native[8:].isdigit():
            raise ValueError("attempt id does not encode session and exercise index")
        if event in overlay:
            if seconds is None or seconds >= 0:
                raise ValueError("overlay key is not a negative source duration")
            duration: float | None = overlay[event]
            status = DurationStatus.IMPUTED_NEGATIVE
            used.add(event)
        elif seconds is None:
            duration, status = None, DurationStatus.MISSING_ORIGINAL
        elif seconds < 0 or not math.isfinite(seconds):
            raise ValueError("negative source duration outside the approved overlay")
        else:
            duration, status = float(seconds), DurationStatus.VALID
        clock = _clock(text)
        if clock is not None and float(clock) != days:
            raise ValueError("numeric days differ from the original text")
        ledger[event] = LedgerEvent(
            event,
            student,
            item,
            native[:8],
            int(native[8:]),
            provider,
            replay,
            source,
            None if clock is None else days,
            text,
            clock,
            int(tie),
            stype,
            fmt,
            route,
            terminal,
            seconds,
            raw_text,
            duration,
            status,
        )
    if used != overlay.keys():
        raise ValueError("overlay keys outside the G6.7 training ledger")
    return ledger


def batch_indices(ledger: dict[str, LedgerEvent]) -> dict[str, dict[Decimal, int]]:
    """Per student, rank of each distinct exact ``days`` coordinate (1-based)."""
    clocks: dict[str, set[Decimal]] = defaultdict(set)
    for event in ledger.values():
        if event.clock is not None:
            clocks[event.student_id].add(event.clock)
    return {s: {d: i for i, d in enumerate(sorted(c), start=1)} for s, c in clocks.items()}


# --------------------------------------------------------------------------- observations


OBSERVATION_QUERY = """
SELECT e.student_ref, o.event_id, o.subject_id, ps.raw_state, ps.np5, ps.primary_y, ps.reason,
       e.route, p.model
FROM observations o
JOIN events e USING(event_id, pattern_fp)
JOIN pattern_subjects ps USING(pattern_fp, subject_id)
JOIN patterns p USING(pattern_fp)
ORDER BY e.student_ref, o.event_id, o.subject_id
"""


def attribution_policy(route: str) -> str:
    if route == "ERROR_SEMANTIC":
        return "ABSTAIN"
    if route == "FULLY_CORRECT_DETERMINISTIC":
        return "OPTIMISTIC_DETERMINISTIC_CORRECT"
    raise ValueError(f"observation on an event without candidate attribution ({route})")


def prior_totals(inp: VerifiedInputs) -> tuple[PriorTotals, dict[str, tuple[int, int]]]:
    marks = ",".join("?" * len(inp.p30))
    per_student: dict[str, tuple[int, int]] = {}
    for student, n, e in inp.db.execute(
        "SELECT e.student_ref, COUNT(ps.primary_y), SUM(ps.primary_y) FROM observations o "
        "JOIN events e USING(event_id, pattern_fp) "
        "JOIN pattern_subjects ps USING(pattern_fp, subject_id) "
        f"WHERE o.subject_id IN ({marks}) AND ps.primary_y IS NOT NULL GROUP BY e.student_ref",
        inp.p30,
    ):
        per_student[student] = (int(n), int(e))
    totals = PriorTotals(
        errors=sum(e for _, e in per_student.values()),
        outcomes=sum(n for n, _ in per_student.values()),
    )
    if (totals.outcomes, totals.errors) != (
        c2.BASELINE["p30_primary"],
        c2.BASELINE["p30_primary_error"],
    ):
        raise ValueError("P30 primary population differs from the frozen baseline")
    return totals, per_student


@dataclass
class Summary:
    counts: Counter[str]
    fingerprints: dict[str, str]
    preprocessing: dict[str, Any]


def _pair_rows(
    student: str,
    snapshots: list[Snapshot],
    meta: dict[tuple[str, str], tuple[str, str | None, str | None]],
    ledger: dict[str, LedgerEvent],
    prior: float,
    prior_loso: float,
    m: float,
    h: float,
) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    for s in snapshots:
        event = ledger[s.event_id]
        f_glob = s.features(prior=prior, m=m, h=h)
        f_loso = s.features(prior=prior_loso, m=m, h=h)
        policy, raw_state, model = meta[(s.event_id, s.subject_id)]
        rows.append(
            (
                student,
                s.subject_id,
                s.batch_index,
                s.event_id,
                event.exercise_id,
                event.session_id,
                event.exercise_index,
                event.days,
                event.days_original,
                event.source_order,
                event.source_partition,
                PROJECT_TRAIN,
                1,
                1,
                1,
                policy,
                raw_state,
                model,
                s.y,
                f_glob.alpha,
                f_loso.alpha,
                f_glob.alpha_status.value,
                f_glob.e_star,
                f_glob.e_status.value,
                f_glob.v,
                f_glob.v_status.value,
                f_glob.v_corrected,
                f_glob.t,
                f_glob.t_status.value,
                s.n_outcomes,
                s.n_errors,
                s.n_exposures,
                None if s.last_exposure_days is None else float(s.last_exposure_days),
                s.delta_days,
                s.n_outcome_groups,
                s.n_valid_transitions,
                s.n_alternations,
                s.n_tie_excluded_boundaries,
                s.n_internal_tied_outcomes,
                s.n_response_times,
                float(s.sum_response_times),
                s.n_imputed_response_times,
                int(s.n_outcomes == 0),
            )
        )
    rows.sort(key=lambda r: (r[1], r[2], r[3]))
    return rows


def _write_parents(
    out: sqlite3.Connection,
    inp: VerifiedInputs,
    ledger: dict[str, LedgerEvent],
    batches: dict[str, dict[Decimal, int]],
    p30: set[str],
) -> dict[str, tuple[int, int, int]]:
    """Insert ``subjects`` and ``event_ledger``; return per-event observation counters."""
    counters: dict[str, tuple[int, int, int]] = {}
    subjects: set[str] = set()
    for event_id, subject, y in inp.db.execute(
        "SELECT o.event_id, o.subject_id, ps.primary_y FROM observations o "
        "JOIN pattern_subjects ps USING(pattern_fp, subject_id)"
    ):
        subjects.add(subject)
        n, n30, sup = counters.get(event_id, (0, 0, 0))
        in_p30 = subject in p30
        placed = ledger[event_id].clock is not None
        counters[event_id] = (n + 1, n30 + in_p30, sup + (in_p30 and placed and y is not None))
    out.executemany(
        "INSERT INTO subjects VALUES (?,?)", ((s, int(s in p30)) for s in sorted(subjects))
    )
    ledger_sql = "INSERT INTO event_ledger VALUES (" + ",".join("?" * 25) + ")"
    out.executemany(
        ledger_sql,
        (
            (
                e.event_id,
                e.student_id,
                e.exercise_id,
                e.session_id,
                e.exercise_index,
                e.source_partition,
                PROJECT_TRAIN,
                e.replay_order,
                e.source_order,
                e.days,
                e.days_original,
                e.tied_with_previous,
                0 if e.clock is None else batches[e.student_id][e.clock],
                (TemporalStatus.UNPLACED if e.clock is None else TemporalStatus.PLACED).value,
                e.session_type,
                e.format,
                e.route,
                e.terminal_status,
                e.raw_seconds,
                e.raw_time_text,
                e.duration,
                e.duration_status.value,
                *counters.get(e.event_id, (0, 0, 0)),
            )
            for e in sorted(ledger.values(), key=lambda x: x.event_id)
        ),
    )
    return counters


def build_factual(out: sqlite3.Connection, inp: VerifiedInputs, m: float, h: float) -> Summary:
    ledger = load_ledger(inp)
    batches = batch_indices(ledger)
    totals, per_student = prior_totals(inp)
    prior = totals.global_prior()
    p30 = set(inp.p30)
    counts: Counter[str] = Counter()
    # Parents first (subjects, ledger) so every child insert resolves its FK by primary key.
    expected_counts = _write_parents(out, inp, ledger, batches, p30)
    event_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    pair_manifest: list[tuple[Any, ...]] = []
    rows_iter = inp.db.execute(OBSERVATION_QUERY)
    history_sql = "INSERT INTO subject_history VALUES (" + ",".join("?" * 17) + ")"
    feature_sql = "INSERT INTO feature_rows VALUES (" + ",".join("?" * 43) + ")"
    for student, group in groupby(rows_iter, key=lambda r: r[0]):
        ranks = batches.get(student, {})
        exposures: list[Exposure] = []
        history: list[tuple[Any, ...]] = []
        meta: dict[tuple[str, str], tuple[str, str | None, str | None]] = {}
        for _, event_id, subject, raw_state, np5, y, reason, route, model in group:
            event = ledger[event_id]
            if event.student_id != student:
                raise ValueError("observation student differs from the ledger")
            policy = attribution_policy(route)
            in_p30 = subject in p30
            primary = y is not None
            if primary and np5:
                raise ValueError("NP5 observation carries a primary outcome")
            batch = 0 if event.clock is None else ranks[event.clock]
            exposure = in_p30 and event.clock is not None
            supervised = exposure and primary
            history.append(
                (
                    student,
                    subject,
                    batch,
                    event_id,
                    int(in_p30),
                    int(in_p30),
                    int(primary),
                    int(supervised),
                    y,
                    int(np5),
                    raw_state,
                    reason,
                    policy,
                    model,
                    int(exposure),
                    int(exposure and event.duration is not None),
                    int(supervised),
                )
            )
            ec = event_counts[event_id]
            ec[0] += 1
            counts["observations"] += 1
            counts["primary_observations"] += primary
            if not in_p30:
                counts["outside_p30"] += 1
                counts["primary_outside_p30"] += primary
                continue
            ec[1] += 1
            ec[2] += supervised
            counts["p30_exposures"] += 1
            counts["p30_exposures_unplaced"] += event.clock is None
            counts["p30_primary"] += primary
            if not primary:
                counts[f"p30_exposure_only:{raw_state or 'NONE'}"] += 1
            meta[(event_id, subject)] = (policy, raw_state, model)
            exposures.append(
                Exposure(
                    event_id,
                    subject,
                    event.clock,
                    event.duration,
                    event.duration_status is DurationStatus.IMPUTED_NEGATIVE,
                    y,
                )
            )
        replay = replay_student(exposures, ranks)
        counts["unplaced_supervised"] += sum(1 for e in replay.unplaced if e.y is not None)
        n_u, e_u = per_student.get(student, (0, 0))
        loso = totals.loso_prior(e_u, n_u)
        rows = _pair_rows(student, replay.snapshots, meta, ledger, prior, loso, m, h)
        out.executemany(history_sql, history)
        out.executemany(feature_sql, rows)
        out.execute("INSERT INTO student_prior VALUES (?,?,?,?)", (student, n_u, e_u, loso))
        counts["feature_rows"] += len(rows)
        counts["students_with_rows"] += bool(rows)
        pair_manifest.extend(_manifests(student, exposures, rows, ranks))
    out.executemany("INSERT INTO pair_manifest VALUES (" + ",".join("?" * 20) + ")", pair_manifest)
    counts["pairs"] = len(pair_manifest)
    counts["pairs_with_rows"] = sum(1 for p in pair_manifest if p[4] > 0)
    if {k: tuple(v) for k, v in event_counts.items()} != expected_counts:
        raise ValueError("observation stream disagrees with the event-level pre-pass")
    counts["events"] = len(ledger)
    counts["students"] = len({e.student_id for e in ledger.values()})
    counts["batches"] = sum(len(b) for b in batches.values())
    counts["events_unplaced"] = sum(1 for e in ledger.values() if e.clock is None)
    for e in ledger.values():
        counts[f"duration:{e.duration_status.value}"] += 1
        counts[f"route:{e.route}"] += 1
    return Summary(
        counts,
        {},
        {
            "pi_train_errors": totals.errors,
            "pi_train_outcomes": totals.outcomes,
            "pi_train": prior,
            "prior_strength_m": m,
            "half_life_days": h,
        },
    )


def _manifests(
    student: str,
    exposures: list[Exposure],
    rows: list[tuple[Any, ...]],
    ranks: dict[Decimal, int],
) -> Iterator[tuple[Any, ...]]:
    """One manifest row per student x subject history with a confirmed placed exposure."""
    by_subject_rows: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    for r in rows:
        by_subject_rows[r[1]].append(r)
    by_subject_exp: dict[str, list[Exposure]] = defaultdict(list)
    for e in exposures:
        if e.days is not None:
            by_subject_exp[e.subject_id].append(e)
    for subject in sorted(by_subject_exp):
        exp = by_subject_exp[subject]
        pr = by_subject_rows.get(subject, [])
        digest = hashlib.sha256()
        for r in pr:
            digest.update((canonical_row(r) + "\n").encode())
        clocks = sorted({e.days for e in exp if e.days is not None})
        n_rows = len(pr)
        errors = sum(r[18] for r in pr)
        yield (
            student,
            subject,
            len(exp),
            sum(1 for e in exp if e.y is None),
            n_rows,
            errors,
            n_rows - errors,
            sum(r[42] for r in pr),
            sum(1 for r in pr if r[25] == "AVAILABLE"),
            sum(1 for r in pr if r[24] is None),
            sum(1 for r in pr if r[27] is not None),
            len(clocks),
            ranks[clocks[0]],
            ranks[clocks[-1]],
            float(clocks[0]),
            float(clocks[-1]),
            pr[0][7] if pr else None,
            pr[-1][7] if pr else None,
            n_rows / len(exp),
            digest.hexdigest(),
        )


# --------------------------------------------------------------------------- model projection


def build_model(
    out: sqlite3.Connection, decisions: Decisions, base: dict[str, Any]
) -> dict[str, Any]:
    """Model-ready projection from approved decisions; train-only fitted imputations."""
    include = "1=1" if decisions.include_first_observation else "cold_start_outcome = 0"
    alpha_col = "alpha_loso" if decisions.prior is PriorVariant.LOSO else "alpha"
    t_values = [
        v
        for (v,) in out.execute(
            f"SELECT t_raw FROM feature_rows WHERE {include} AND t_raw IS NOT NULL"
        )
    ]
    v_values = [
        v
        for (v,) in out.execute(
            f"SELECT v_raw FROM feature_rows WHERE {include} "
            "AND v_availability_reason = 'AVAILABLE'"
        )
    ]
    t_fit = (fit_mean if decisions.t_fallback is Fallback.TRAIN_MEAN else fit_median)(t_values)
    v_fit = (fit_mean if decisions.v_fallback is Fallback.TRAIN_MEAN else fit_median)(v_values)
    out.execute(
        "INSERT INTO model_rows SELECT ROW_NUMBER() OVER (ORDER BY student_id, subject_id, "
        "causal_batch_index, event_id), student_id, subject_id, causal_batch_index, event_id "
        f"FROM feature_rows WHERE {include} "
        "ORDER BY student_id, subject_id, causal_batch_index, event_id"
    )
    join = (
        "FROM model_rows r JOIN feature_rows f "
        "ON f.student_id = r.student_id AND f.subject_id = r.subject_id "
        "AND f.causal_batch_index = r.causal_batch_index AND f.event_id = r.event_id "
        "ORDER BY r.row_id"
    )
    out.execute(
        f"INSERT INTO model_x SELECT r.row_id, f.{alpha_col}, f.e_star, "
        "COALESCE(f.v_raw, ?), COALESCE(f.t_raw, ?) " + join,
        (v_fit.mean, t_fit.mean),
    )
    out.execute("INSERT INTO model_y SELECT r.row_id, f.y " + join)
    out.execute(
        "INSERT INTO model_imputation SELECT r.row_id, f.v_raw IS NULL, f.t_raw IS NULL " + join
    )
    params = {
        **base,
        "decisions": decisions.document(),
        "alpha_column": alpha_col,
        "model_features": list(c2.MODEL_FEATURES),
        "t_imputation": t_fit.document(),
        "v_imputation": v_fit.document(),
        "scaling": "NONE (natural units; scaling belongs to the training stage, fit on train)",
    }
    out.executemany(
        "INSERT INTO preprocessing VALUES (?,?)",
        ((k, json.dumps(v, sort_keys=True, ensure_ascii=False)) for k, v in params.items()),
    )
    return params


# --------------------------------------------------------------------------- publish


def publish(target: Path, build: Callable[[sqlite3.Connection], dict[str, str]]) -> dict[str, str]:
    """Build in an isolated staging file, then publish without replacing a revision.

    A first publication compacts the staging build with ``VACUUM INTO`` (no rollback journal,
    no temporary copy) and hard-links it to ``target``. When ``target`` already exists the run
    is a reproduction: the fresh staging build is compared with the published revision by
    logical fingerprint and nothing is written. Compaction never changes logical content.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".c2-staging-", dir=target.parent) as staging:
        raw = Path(staging) / ("raw-" + target.name)
        candidate = Path(staging) / target.name
        with closing(sqlite3.connect(raw)) as db:
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA cache_size=-262144")
                db.executescript(DDL)
                extra = build(db)
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise ValueError("broken references in the C2 store")
                prints = logical_fingerprints(db)
                db.executemany(
                    "INSERT INTO metadata VALUES (?,?)",
                    [*prints.items(), ("status", extra.pop("status"))],
                )
            if target.exists():
                with closing(
                    sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)
                ) as pub:
                    meta = dict(pub.execute("SELECT key, value FROM metadata"))
                    if (
                        meta.get("logical_sha256") != prints["logical_sha256"]
                        or logical_fingerprints(pub) != prints
                    ):
                        raise ValueError("existing C2 revision differs; choose a new revision")
                prints["reproduced_existing_revision"] = "true"
                return prints
            db.execute("VACUUM INTO ?", (str(candidate),))
        raw.unlink()
        with closing(sqlite3.connect(candidate.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if logical_fingerprints(db) != prints:
                raise ValueError("compaction changed the logical content")
        os.link(candidate, target)
    return prints


def materialize(
    target: Path | None = None,
    decisions: Decisions | None = None,
    *,
    root: Path = ROOT,
    recompute_logical: bool = True,
) -> Summary:
    from buildarticle.config import load_config
    from buildarticle.data.c064 import outcome_guard

    config = load_config()
    classical = config.tunable_hyperparameters.classical
    m_value, h_value = classical.prior_strength_m.value, classical.half_life_days.value
    if m_value is None or h_value is None:
        raise ValueError("prior_strength_m and half_life_days need initial values")
    m, h = float(m_value), float(h_value)
    target = target or root / c2.OUTPUT_DB
    inp = open_inputs(root, recompute_logical=recompute_logical)
    source_fp = hashlib.sha256(canonical_row(sorted(inp.pinned.items())).encode()).hexdigest()
    result: dict[str, Summary] = {}

    def build(db: sqlite3.Connection) -> dict[str, str]:
        summary = build_factual(db, inp, m, h)
        status = "FACTUAL_ONLY_PENDING_DECISIONS"
        if decisions is not None:
            summary.preprocessing = build_model(db, decisions, summary.preprocessing)
            status = "COMPLETE"
        meta = {
            "schema": SCHEMA,
            "c2_version": c2.C2_VERSION,
            "feature_contract_version": c2.FEATURE_CONTRACT_VERSION,
            "c1_contract_fingerprint": c2.C1_CONTRACT_FINGERPRINT,
            "source_fingerprint": source_fp,
            "pinned_inputs": json.dumps(inp.pinned, sort_keys=True),
            "g67_logical_sha256": c2.G67_LOGICAL_SHA256,
            "p30_policy_fingerprint": c2.P30_POLICY_FINGERPRINT,
            "access": c2.ACCESS_REGIME,
            "project_partition": PROJECT_TRAIN,
            "training_authorization": c2.TRAINING_AUTHORIZATION,
            "model_features": json.dumps(list(c2.MODEL_FEATURES)),
            "prior_strength_m": repr(m),
            "half_life_days": repr(h),
            "duration_overlay_mean_text": inp.overlay.mean_text,
            "counts": json.dumps(dict(sorted(summary.counts.items()))),
        }
        db.executemany("INSERT INTO metadata VALUES (?,?)", meta.items())
        result["summary"] = summary
        return {"status": status}

    try:
        with outcome_guard.outcome_audit():
            prints = publish(target, build)
    finally:
        inp.db.close()
    summary = result["summary"]
    summary.fingerprints = prints
    return summary
