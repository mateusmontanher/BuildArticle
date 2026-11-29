"""SQLite schemas and logical fingerprints of the three V0 stores.

The stores are physically separate files so that the prediction-facing layer can be opened
without the evaluation layer ever being attached. Every table has a canonical ``ORDER BY`` used
by the logical fingerprints (identical content -> identical hash, whatever the physical layout).
"""

from __future__ import annotations

import hashlib
import sqlite3

from buildarticle.data.c2.materialize import canonical_row

OBSERVATIONS_DDL = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE subjects (subject_id TEXT PRIMARY KEY, p30 INTEGER NOT NULL CHECK(p30 IN (0,1)));
CREATE TABLE annotations (
    prompt_key TEXT PRIMARY KEY, subjects TEXT NOT NULL, annotation_revision TEXT NOT NULL
);
CREATE TABLE event_ledger (
    event_id TEXT PRIMARY KEY, student_id TEXT NOT NULL, exercise_id TEXT NOT NULL,
    prompt_key TEXT NOT NULL, session_id TEXT NOT NULL, exercise_index INTEGER NOT NULL,
    source_partition TEXT NOT NULL, project_partition TEXT NOT NULL,
    replay_order INTEGER NOT NULL, source_order INTEGER NOT NULL,
    days REAL, days_original TEXT NOT NULL, tied_with_previous INTEGER NOT NULL,
    causal_batch_index INTEGER NOT NULL, temporal_status TEXT NOT NULL,
    session_type TEXT NOT NULL, format TEXT NOT NULL, n_tokens INTEGER NOT NULL,
    route TEXT NOT NULL, pattern_fp TEXT, quarantine_reason TEXT,
    raw_response_seconds REAL, response_time_original TEXT,
    effective_duration REAL, duration_status TEXT NOT NULL,
    n_candidate_subjects INTEGER NOT NULL, n_p30_exposures INTEGER NOT NULL,
    n_supervised_targets INTEGER NOT NULL, n_pending_targets INTEGER NOT NULL,
    UNIQUE(student_id, replay_order)
);
CREATE INDEX ledger_student_batch ON event_ledger(student_id, causal_batch_index);
CREATE TABLE subject_history (
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL REFERENCES subjects,
    causal_batch_index INTEGER NOT NULL, event_id TEXT NOT NULL REFERENCES event_ledger,
    p30_mask INTEGER NOT NULL, exposure_confirmed INTEGER NOT NULL,
    primary_mask INTEGER NOT NULL, supervised INTEGER NOT NULL, y INTEGER CHECK(y IN (0,1)),
    np5 INTEGER NOT NULL, raw_state TEXT, raw_assessability TEXT, unavailable_reason TEXT,
    attribution_policy TEXT NOT NULL, attribution_origin TEXT NOT NULL, attribution_model TEXT,
    pattern_fp TEXT NOT NULL, attribution_pending INTEGER NOT NULL,
    updates_recency INTEGER NOT NULL, updates_duration INTEGER NOT NULL,
    updates_outcome INTEGER NOT NULL,
    PRIMARY KEY(student_id, subject_id, causal_batch_index, event_id)
) WITHOUT ROWID;
CREATE UNIQUE INDEX subject_history_key ON subject_history(student_id, event_id, subject_id);
CREATE VIEW exposure_history AS SELECT * FROM subject_history WHERE exposure_confirmed = 1;
CREATE VIEW supervised_history AS SELECT * FROM subject_history WHERE supervised = 1;
CREATE TABLE pair_manifest (
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL, n_exposures INTEGER NOT NULL,
    n_exposure_only INTEGER NOT NULL, n_supervised INTEGER NOT NULL, n_errors INTEGER NOT NULL,
    n_correct INTEGER NOT NULL, n_pending INTEGER NOT NULL, n_exposure_batches INTEGER NOT NULL,
    first_batch INTEGER NOT NULL, last_batch INTEGER NOT NULL,
    first_days REAL NOT NULL, last_days REAL NOT NULL, logical_sha256 TEXT NOT NULL,
    PRIMARY KEY(student_id, subject_id)
) WITHOUT ROWID;
CREATE TABLE pending_patterns (
    pattern_fp TEXT PRIMARY KEY, n_events INTEGER NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE pending_prompts (prompt_key TEXT PRIMARY KEY, n_events INTEGER NOT NULL);
CREATE TABLE session_order_audit (
    session_id TEXT PRIMARY KEY, student_id TEXT NOT NULL, trusted INTEGER NOT NULL,
    reason TEXT NOT NULL, n_events INTEGER NOT NULL, n_tied_pairs INTEGER NOT NULL,
    n_clock_ordered_pairs INTEGER NOT NULL
) WITHOUT ROWID;
"""

INPUT_COLUMNS: tuple[str, ...] = (
    "snapshot_key", "snapshot_id", "student_id", "subject_id", "causal_batch_index", "event_id",
    "exercise_id", "session_id", "exercise_index", "days", "days_original", "source_order",
    "source_partition", "session_type", "format",
    "alpha", "alpha_status", "e_star", "e_status", "v_raw", "v_availability_reason",
    "v_corrected", "t_raw", "t_availability_reason",
    "n_outcomes", "n_errors", "n_exposures", "last_exposure_days", "delta_days",
    "n_outcome_groups", "n_valid_transitions", "n_alternations", "n_tie_excluded_boundaries",
    "n_internal_tied_outcomes", "n_response_times", "sum_response_times",
    "sum_response_times_exact", "n_imputed_response_times", "cold_start_outcome",
    "history_pending_outcomes", "history_pending_source_events", "history_status",
)  # fmt: skip

INPUTS_DDL = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE parameters (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE input_snapshots (
    snapshot_key INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL UNIQUE,
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL, causal_batch_index INTEGER NOT NULL,
    event_id TEXT NOT NULL, exercise_id TEXT NOT NULL, session_id TEXT NOT NULL,
    exercise_index INTEGER NOT NULL, days REAL NOT NULL, days_original TEXT NOT NULL,
    source_order INTEGER NOT NULL, source_partition TEXT NOT NULL, session_type TEXT NOT NULL,
    format TEXT NOT NULL,
    alpha REAL NOT NULL, alpha_status TEXT NOT NULL, e_star REAL NOT NULL, e_status TEXT NOT NULL,
    v_raw REAL, v_availability_reason TEXT NOT NULL, v_corrected REAL,
    t_raw REAL, t_availability_reason TEXT NOT NULL,
    n_outcomes INTEGER NOT NULL, n_errors INTEGER NOT NULL, n_exposures INTEGER NOT NULL,
    last_exposure_days REAL, delta_days REAL, n_outcome_groups INTEGER NOT NULL,
    n_valid_transitions INTEGER NOT NULL, n_alternations INTEGER NOT NULL,
    n_tie_excluded_boundaries INTEGER NOT NULL, n_internal_tied_outcomes INTEGER NOT NULL,
    n_response_times INTEGER NOT NULL, sum_response_times REAL NOT NULL,
    sum_response_times_exact TEXT NOT NULL, n_imputed_response_times INTEGER NOT NULL,
    cold_start_outcome INTEGER NOT NULL, history_pending_outcomes INTEGER NOT NULL,
    history_pending_source_events INTEGER NOT NULL, history_status TEXT NOT NULL,
    UNIQUE(student_id, event_id, subject_id)
);
CREATE INDEX input_pair ON input_snapshots(student_id, subject_id, causal_batch_index);
CREATE TABLE numeric_snapshots (
    snapshot_key INTEGER PRIMARY KEY REFERENCES input_snapshots,
    alpha REAL NOT NULL, e_star REAL NOT NULL, v REAL NOT NULL, t REAL NOT NULL,
    v_imputed INTEGER NOT NULL, t_imputed INTEGER NOT NULL
);
"""

EVALUATION_DDL = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE anchor_targets (
    snapshot_key INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL UNIQUE,
    student_id TEXT NOT NULL, subject_id TEXT NOT NULL, event_id TEXT NOT NULL,
    causal_batch_index INTEGER NOT NULL, session_id TEXT NOT NULL,
    exercise_index INTEGER NOT NULL, order_chain TEXT NOT NULL, target_status TEXT NOT NULL,
    y INTEGER CHECK(y IN (0,1)), raw_state TEXT, unavailable_reason TEXT,
    attribution_policy TEXT NOT NULL, attribution_origin TEXT NOT NULL, attribution_model TEXT,
    pattern_fp TEXT NOT NULL,
    CHECK((target_status = 'H1_ELIGIBLE') = (y IS NOT NULL))
);
CREATE INDEX target_pair ON anchor_targets(student_id, subject_id, causal_batch_index);
CREATE TABLE window_members (
    snapshot_key INTEGER NOT NULL REFERENCES anchor_targets, rule TEXT NOT NULL,
    member_key INTEGER NOT NULL REFERENCES anchor_targets,
    role TEXT NOT NULL, batch_index INTEGER NOT NULL, batch_rank INTEGER,
    pos_lo INTEGER, pos_hi INTEGER,
    PRIMARY KEY(snapshot_key, rule, member_key)
) WITHOUT ROWID;
CREATE TABLE horizon_status (
    snapshot_key INTEGER NOT NULL REFERENCES anchor_targets, rule TEXT NOT NULL,
    h1 TEXT NOT NULL, h2 TEXT NOT NULL, h3 TEXT NOT NULL, h4 TEXT NOT NULL, h5 TEXT NOT NULL,
    h6 TEXT NOT NULL, h7 TEXT NOT NULL, h8 TEXT NOT NULL, h9 TEXT NOT NULL, h10 TEXT NOT NULL,
    n_anchor_batch_unordered INTEGER NOT NULL, n_anchor_batch_pending INTEGER NOT NULL,
    n_subsequent_outcomes INTEGER NOT NULL, n_subsequent_outcome_batches INTEGER NOT NULL,
    n_subsequent_pending INTEGER NOT NULL,
    PRIMARY KEY(snapshot_key, rule)
) WITHOUT ROWID;
"""

OBSERVATION_TABLES: tuple[tuple[str, str], ...] = (
    ("subjects", "subject_id"),
    ("annotations", "prompt_key"),
    ("event_ledger", "event_id"),
    ("subject_history", "student_id, subject_id, causal_batch_index, event_id"),
    ("pair_manifest", "student_id, subject_id"),
    ("pending_patterns", "pattern_fp"),
    ("pending_prompts", "prompt_key"),
    ("session_order_audit", "session_id"),
)
LAYERS: dict[str, tuple[str, tuple[tuple[str, str], ...]]] = {
    "validation_event_ledger": ("observations", (("event_ledger", "event_id"),)),
    "student_subject_histories": (
        "observations",
        (
            ("subject_history", "student_id, subject_id, causal_batch_index, event_id"),
            ("pair_manifest", "student_id, subject_id"),
        ),
    ),
    "observation_store": ("observations", OBSERVATION_TABLES),
    "factual_input_snapshots": ("inputs", (("input_snapshots", "snapshot_key"),)),
    "numerical_input_snapshots": (
        "inputs",
        (("parameters", "key"), ("numeric_snapshots", "snapshot_key")),
    ),
    "h1_target_index": ("evaluation", (("anchor_targets", "snapshot_key"),)),
    "evaluation_outcome_index": (
        "evaluation",
        (
            ("anchor_targets", "snapshot_key"),
            ("window_members", "snapshot_key, rule, member_key"),
            ("horizon_status", "snapshot_key, rule"),
        ),
    ),
}


def table_digest(db: sqlite3.Connection, tables: tuple[tuple[str, str], ...]) -> str:
    digest = hashlib.sha256()
    for table, order in tables:
        query = f"SELECT * FROM {table} ORDER BY {order}"
        digest.update((query + "\n").encode())
        for row in db.execute(query):
            digest.update((canonical_row(row) + "\n").encode())
    return digest.hexdigest()


def layer_fingerprints(dbs: dict[str, sqlite3.Connection]) -> dict[str, str]:
    prints = {name: table_digest(dbs[store], tables) for name, (store, tables) in LAYERS.items()}
    integrated = hashlib.sha256()
    for name in sorted(prints):
        integrated.update(f"{name}={prints[name]}\n".encode())
    prints["integrated_v0"] = integrated.hexdigest()
    return prints
