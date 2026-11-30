"""V0 materialization: one versioned pipeline, three isolated restricted stores.

Phase 1 (V0.1) decodes the authorized validation attempts and builds the observation ledger.
Phase 2 (V0.2 + V0.3) replays each student ONCE through the frozen C2 engine and writes, from
the same snapshots and identities, the input store and the evaluation store. Everything is
written to a staging directory and published atomically as a new revision; an existing revision
is never replaced (a rebuild is a reproduction check by logical fingerprints).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c2.materialize import canonical_row
from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0 import schema
from buildarticle.data.v0.access import (
    ROOT,
    A1Annotation,
    VerifiedInputs,
    iter_validation_events,
    load_a1_annotations,
    load_pattern_cache,
    load_v0_a1_quarantined,
    load_v0_attributions,
    open_g67,
    open_inputs,
)
from buildarticle.data.v0.contract import TargetStatus
from buildarticle.data.v0.observations import (
    LedgerEvent,
    ObservationSet,
    SubjectObservation,
    batch_indices,
    build_observations,
)
from buildarticle.data.v0.ordering import SessionAudit, audit_sessions
from buildarticle.data.v0.snapshots import (
    HISTORY_COMPLETE,
    HISTORY_PROVISIONAL,
    AnchorRef,
    ExposureInput,
    build_window,
    input_values,
    replay,
)

STORE_FILES = (v0.OBSERVATIONS_DB, v0.INPUTS_DB, v0.EVALUATION_DB)


def _placeholders(n: int) -> str:
    return "(" + ",".join("?" * n) + ")"


# --------------------------------------------------------------------------- observation store


def write_observation_store(
    db: sqlite3.Connection,
    obs: ObservationSet,
    ranks: dict[str, dict[Decimal, int]],
    annotations: dict[str, A1Annotation],
    p30: frozenset[str],
    *,
    partition: str = v0.PROJECT_VALIDATION,
) -> Counter[str]:
    counts: Counter[str] = Counter()
    per_event: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    subjects: set[str] = set()
    for o in obs.observations:
        subjects.add(o.subject_id)
        placed = obs.ledger[o.event_id].clock is not None
        c = per_event[o.event_id]
        c[0] += 1
        c[1] += o.p30
        c[2] += o.p30 and placed and o.y is not None
        c[3] += o.p30 and placed and o.pending
    db.executemany(
        "INSERT INTO subjects VALUES (?,?)", ((s, int(s in p30)) for s in sorted(subjects | p30))
    )
    used = sorted({e.prompt_key for e in obs.ledger.values() if e.prompt_key in annotations})
    db.executemany(
        "INSERT INTO annotations VALUES (?,?,?)",
        ((k, json.dumps(list(annotations[k].subjects)), annotations[k].revision) for k in used),
    )
    db.executemany(
        "INSERT INTO event_ledger VALUES " + _placeholders(29),
        (
            (
                e.event_id, e.student_id, e.exercise_id, e.prompt_key, e.session_id,
                e.exercise_index, e.source_partition, partition, e.replay_order,
                e.source_order, e.days, e.days_original, e.tied_with_previous,
                0 if e.clock is None else ranks[e.student_id][e.clock],
                "TEMPORALLY_UNPLACED" if e.clock is None else "PLACED",
                e.session_type, e.format, e.n_tokens, e.route, e.pattern_fp,
                e.quarantine_reason, e.raw_seconds, e.raw_time_text, e.duration,
                e.duration_status.value, *per_event.get(e.event_id, (0, 0, 0, 0)),
            )
            for e in sorted(obs.ledger.values(), key=lambda x: x.event_id)
        ),
    )  # fmt: skip
    rows = []
    for o in obs.observations:
        event = obs.ledger[o.event_id]
        placed = event.clock is not None
        exposure = o.p30 and placed
        supervised = exposure and o.y is not None
        batch = 0 if event.clock is None else ranks[o.student_id][event.clock]
        rows.append(
            (
                o.student_id, o.subject_id, batch, o.event_id, int(o.p30), int(exposure),
                int(o.y is not None), int(supervised), o.y, int(o.np5), o.raw_state,
                o.raw_assessability, o.reason, o.attribution_policy, o.attribution_origin.value,
                o.attribution_model, o.pattern_fp, int(o.pending), int(exposure),
                int(exposure and event.duration is not None), int(supervised),
            )
        )  # fmt: skip
        counts["observations"] += 1
        counts["observations_p30"] += o.p30
        counts["p30_exposures"] += exposure
        counts["p30_supervised"] += supervised
        counts["p30_pending"] += exposure and o.pending
        counts["p30_unplaced"] += o.p30 and not placed
        counts["primary_outside_p30"] += (not o.p30) and o.y is not None
        if exposure and o.y is None and not o.pending:
            counts[f"p30_exposure_only:{o.raw_state or o.reason or 'NONE'}"] += 1
        if supervised:
            counts[f"p30_y{o.y}"] += 1
            counts[f"p30_origin:{o.attribution_origin.value}"] += 1
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
    db.executemany("INSERT INTO subject_history VALUES " + _placeholders(21), rows)
    db.executemany(
        "INSERT INTO pair_manifest VALUES " + _placeholders(14),
        _pair_manifest(rows, {e.event_id: e.days for e in obs.ledger.values()}),
    )
    db.executemany(
        "INSERT INTO pending_patterns VALUES (?,?,?)",
        ((fp, n, body) for fp, (n, body) in sorted(obs.pending_patterns.items())),
    )
    db.executemany("INSERT INTO pending_prompts VALUES (?,?)", sorted(obs.pending_prompts.items()))
    return counts


def _pair_manifest(
    rows: list[tuple[Any, ...]], days: dict[str, float | None]
) -> Iterable[tuple[Any, ...]]:
    groups: dict[tuple[str, str], list[tuple[Any, ...]]] = defaultdict(list)
    for r in rows:
        if r[5]:  # exposure_confirmed
            groups[(r[0], r[1])].append(r)
    for (student, subject), exp in sorted(groups.items()):
        digest = hashlib.sha256()
        for r in exp:
            digest.update((canonical_row(r) + "\n").encode())
        sup = [r for r in exp if r[7]]
        errors = sum(r[8] for r in sup)
        batches = sorted({r[2] for r in exp})
        clocks = sorted(d for r in exp if (d := days[r[3]]) is not None)
        yield (
            student, subject, len(exp), sum(1 for r in exp if not r[7] and not r[17]), len(sup),
            errors, len(sup) - errors, sum(r[17] for r in exp), len(batches), batches[0],
            batches[-1], clocks[0], clocks[-1], digest.hexdigest(),
        )  # fmt: skip


# --------------------------------------------------------------------------- snapshots


@dataclass
class SnapshotSummary:
    counts: Counter[str] = field(default_factory=Counter)


def _target_status(o: SubjectObservation) -> TargetStatus:
    if o.y is not None:
        return TargetStatus.ELIGIBLE
    if o.pending:
        return TargetStatus.ATTRIBUTION_PENDING
    return TargetStatus.NO_PRIMARY_OUTCOME


def write_snapshot_stores(
    inputs_db: sqlite3.Connection,
    eval_db: sqlite3.Connection,
    obs: ObservationSet,
    ranks: dict[str, dict[Decimal, int]],
    inp: VerifiedInputs,
    audit: SessionAudit,
) -> Counter[str]:
    params = inp.parameters
    counts: Counter[str] = Counter()
    by_student: dict[str, list[SubjectObservation]] = defaultdict(list)
    for o in obs.observations:
        if o.p30:
            by_student[o.student_id].append(o)
    source_pending: dict[str, list[int]] = defaultdict(list)
    for e in obs.ledger.values():
        if e.route == v0.EventRoute.PENDING_SOURCE_ANNOTATION and e.clock is not None:
            source_pending[e.student_id].append(ranks[e.student_id][e.clock])
    key = 0
    input_sql = "INSERT INTO input_snapshots VALUES " + _placeholders(len(schema.INPUT_COLUMNS))
    for student in sorted(inp.population.students):
        observations = by_student.get(student, [])
        lookup = {(o.event_id, o.subject_id): o for o in observations}
        exposures = [
            ExposureInput(
                o.event_id,
                o.subject_id,
                obs.ledger[o.event_id].clock,
                obs.ledger[o.event_id].duration,
                obs.ledger[o.event_id].duration_status,
                o.y,
                o.pending,
            )
            for o in observations
        ]
        products = replay(exposures, ranks.get(student, {}))
        counts["unplaced_p30_exposures"] += products.unplaced
        keys: list[int] = []
        refs: dict[str, list[AnchorRef]] = defaultdict(list)
        plain: dict[str, list[AnchorRef]] = defaultdict(list)
        chains: dict[tuple[str, str], tuple[str, int]] = {}
        statuses: list[TargetStatus] = []
        input_rows: list[tuple[Any, ...]] = []
        numeric_rows: list[tuple[Any, ...]] = []
        pending_src = source_pending.get(student, [])
        for snap, pend in zip(products.snapshots, products.history_pending, strict=True):
            key += 1
            keys.append(key)
            o = lookup[(snap.event_id, snap.subject_id)]
            status = _target_status(o)
            statuses.append(status)
            event = obs.ledger[snap.event_id]
            chain, pos = audit.chain(event)
            chains[(snap.event_id, snap.subject_id)] = (chain, pos)
            refs[snap.subject_id].append(AnchorRef(key, snap.batch_index, status, chain, pos))
            plain[snap.subject_id].append(AnchorRef(key, snap.batch_index, status))
            factual, numeric = input_values(
                snap, params.pi_train, params.m, params.h, params.v_fill, params.t_fill
            )
            src = sum(1 for b in pending_src if b < snap.batch_index)
            sid = v0.snapshot_id(student, snap.event_id, snap.subject_id)
            input_rows.append(
                (
                    key, sid, student, snap.subject_id, snap.batch_index, snap.event_id,
                    event.exercise_id, event.session_id, event.exercise_index, event.days,
                    event.days_original, event.source_order, event.source_partition,
                    event.session_type, event.format, factual["alpha"], factual["alpha_status"],
                    factual["e_star"], factual["e_status"], factual["v_raw"],
                    factual["v_availability_reason"], factual["v_corrected"], factual["t_raw"],
                    factual["t_availability_reason"], snap.n_outcomes, snap.n_errors,
                    snap.n_exposures,
                    None if snap.last_exposure_days is None else float(snap.last_exposure_days),
                    snap.delta_days, snap.n_outcome_groups, snap.n_valid_transitions,
                    snap.n_alternations, snap.n_tie_excluded_boundaries,
                    snap.n_internal_tied_outcomes, snap.n_response_times,
                    float(snap.sum_response_times), str(snap.sum_response_times),
                    snap.n_imputed_response_times, int(snap.n_outcomes == 0), pend, src,
                    HISTORY_PROVISIONAL if pend or src else HISTORY_COMPLETE,
                )
            )  # fmt: skip
            numeric_rows.append((key, *numeric))
            counts[f"target:{status.value}"] += 1
            counts["input_snapshots"] += 1
            counts["history_provisional"] += bool(pend or src)
        inputs_db.executemany(input_sql, input_rows)
        inputs_db.executemany("INSERT INTO numeric_snapshots VALUES (?,?,?,?,?,?,?)", numeric_rows)
        target_rows: list[tuple[Any, ...]] = []
        member_rows: list[tuple[Any, ...]] = []
        horizon_rows: list[tuple[Any, ...]] = []
        for snap, k, status in zip(products.snapshots, keys, statuses, strict=True):
            o = lookup[(snap.event_id, snap.subject_id)]
            event = obs.ledger[snap.event_id]
            chain = chains[(snap.event_id, snap.subject_id)][0]
            target_rows.append(
                (
                    k, v0.snapshot_id(student, snap.event_id, snap.subject_id), student,
                    snap.subject_id, snap.event_id, snap.batch_index, event.session_id,
                    event.exercise_index, chain, status.value, o.y, o.raw_state, o.reason,
                    o.attribution_policy, o.attribution_origin.value, o.attribution_model,
                    o.pattern_fp,
                )
            )  # fmt: skip
            for rule, rule_refs in (
                (v0.HORIZON_RULE, refs[snap.subject_id]),
                (v0.HORIZON_RULE_SENSITIVITY, plain[snap.subject_id]),
            ):
                anchor = next(r for r in rule_refs if r.key == k)
                window = build_window(anchor, rule_refs)
                member_rows.extend(
                    (k, rule, m.member_key, m.role.value, m.batch_index, m.batch_rank,
                     m.pos_lo, m.pos_hi)
                    for m in window.members
                )  # fmt: skip
                horizon_rows.append(
                    (
                        k, rule, *(s.value for s in window.statuses), window.n_anchor_batch_ties,
                        window.n_anchor_batch_pending, window.n_subsequent_outcomes,
                        window.n_subsequent_batches, window.n_subsequent_pending,
                    )
                )  # fmt: skip
                tag = "" if rule == v0.HORIZON_RULE else "conservative:"
                for h, s in enumerate(window.statuses, start=1):
                    counts[f"{tag}h{h}:{s.value}"] += 1
                counts[f"{tag}window_members"] += len(window.members)
        eval_db.executemany("INSERT INTO anchor_targets VALUES " + _placeholders(17), target_rows)
        eval_db.executemany("INSERT INTO window_members VALUES " + _placeholders(8), member_rows)
        eval_db.executemany("INSERT INTO horizon_status VALUES " + _placeholders(17), horizon_rows)
        counts["students_with_snapshots"] += bool(keys)
    return counts


# --------------------------------------------------------------------------- publish


def _metadata(
    inp: VerifiedInputs, status: str, layer: str, partition: str = v0.PROJECT_VALIDATION
) -> dict[str, str]:
    return {
        "schema": f"{v0.V0_VERSION}:{layer}",
        "v0_version": v0.V0_VERSION,
        "snapshot_contract_version": v0.SNAPSHOT_CONTRACT_VERSION,
        "evaluation_index_version": v0.EVALUATION_INDEX_VERSION,
        "feature_contract_version": v0.FEATURE_CONTRACT_VERSION,
        "c1_contract_fingerprint": v0.C1_CONTRACT_FINGERPRINT,
        "p30_policy_fingerprint": v0.P30_POLICY_FINGERPRINT,
        "g67_logical_sha256": v0.G67_LOGICAL_SHA256,
        "c2_logical_sha256": v0.C2_LOGICAL["logical_sha256"],
        "authorization_fingerprint": inp.authorization.fingerprint,
        "pinned_inputs": json.dumps(inp.pinned, sort_keys=True),
        "project_partition": partition,
        "access": v0.ACCESS_REGIME,
        "training_authorization": v0.TRAINING_AUTHORIZATION,
        "model_features": json.dumps(list(v0.MODEL_FEATURES)),
        "horizon_rule": v0.HORIZON_RULE,
        "horizon_rule_sensitivity": v0.HORIZON_RULE_SENSITIVITY,
        "horizon_rule_status": v0.HORIZON_RULE_STATUS,
        "status": status,
    }


@dataclass
class Result:
    revision: str
    status: str
    counts: dict[str, int]
    fingerprints: dict[str, str]
    parameters: dict[str, Any]
    reproduced: bool


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("PRAGMA synchronous=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA cache_size=-131072")
    return db


def build(
    staging: Path,
    inp: VerifiedInputs,
    obs: ObservationSet,
    annotations: dict[str, A1Annotation],
    sources: dict[str, Any] | None = None,
    *,
    partition: str = v0.PROJECT_VALIDATION,
) -> Result:
    ledger: dict[str, LedgerEvent] = obs.ledger
    ranks = batch_indices(ledger)
    dbs = {name: _connect(staging / f) for name, f in zip(
        ("observations", "inputs", "evaluation"), STORE_FILES, strict=True)}  # fmt: skip
    try:
        dbs["observations"].executescript(schema.OBSERVATIONS_DDL)
        dbs["inputs"].executescript(schema.INPUTS_DDL)
        dbs["evaluation"].executescript(schema.EVALUATION_DDL)
        p30 = frozenset(inp.p30)
        with dbs["observations"]:
            counts = write_observation_store(
                dbs["observations"], obs, ranks, annotations, p30, partition=partition
            )
        with dbs["inputs"], dbs["evaluation"]:
            audit = audit_sessions(ledger)
            dbs["observations"].executemany(
                "INSERT INTO session_order_audit VALUES (?,?,?,?,?,?,?)",
                (
                    (v.session_id, v.student_id, int(v.trusted), v.reason, v.n_events,
                     v.n_tied_pairs, v.n_clock_ordered_pairs)
                    for v in audit.verdicts.values()
                ),
            )  # fmt: skip
            dbs["observations"].commit()
            counts.update({f"session_audit:{k}": v for k, v in audit.counts.items()})
            counts += write_snapshot_stores(
                dbs["inputs"], dbs["evaluation"], obs, ranks, inp, audit
            )
            dbs["inputs"].executemany(
                "INSERT INTO parameters VALUES (?,?)",
                ((k, json.dumps(v, sort_keys=True)) for k, v in inp.parameters.document().items()),
            )
        counts.update(obs.counts)
        counts["events"] = len(ledger)
        counts["students"] = len({e.student_id for e in ledger.values()})
        counts["batches"] = sum(len(b) for b in ranks.values())
        counts["events_unplaced"] = sum(1 for e in ledger.values() if e.clock is None)
        for db in dbs.values():
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("broken references in a V0 store")
        prints = schema.layer_fingerprints(dbs)
        pending = counts["pending_semantic_events"] + counts["pending_source_events"]
        status = "COMPLETE" if pending == 0 else "PARTIAL_PENDING_ATTRIBUTION"
        for name, db in dbs.items():
            with db:
                meta = _metadata(inp, status, name, partition)
                meta["counts"] = json.dumps(dict(sorted(counts.items())), sort_keys=True)
                meta["layer_fingerprints"] = json.dumps(prints, sort_keys=True)
                meta["attribution_sources"] = json.dumps(sources or {}, sort_keys=True)
                db.executemany("INSERT INTO metadata VALUES (?,?)", meta.items())
    finally:
        for db in dbs.values():
            db.close()
    return Result("", status, dict(sorted(counts.items())), prints,
                  inp.parameters.document(), False)  # fmt: skip


def stored_fingerprints(directory: Path) -> dict[str, str]:
    dbs = {
        name: sqlite3.connect((directory / f).resolve().as_uri() + "?mode=ro", uri=True)
        for name, f in zip(("observations", "inputs", "evaluation"), STORE_FILES, strict=True)
    }
    try:
        return schema.layer_fingerprints(dbs)
    finally:
        for db in dbs.values():
            db.close()


def publish(target: Path, make: Any) -> Result:
    """Build all three stores in staging, then hard-link them into a new revision directory."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v0-staging-", dir=target.parent) as tmp:
        staging = Path(tmp)
        result: Result = make(staging)
        result.revision = target.name
        if target.exists():
            existing = stored_fingerprints(target)
            if existing != result.fingerprints:
                raise ValueError("existing V0 revision differs; choose a new revision")
            result.reproduced = True
            return result
        partial = target.with_name(target.name + ".publishing")
        partial.mkdir()
        for name in STORE_FILES:
            os.link(staging / name, partial / name)
        os.replace(partial, target)
    return result


def materialize(revision: str = "v1", *, root: Path = ROOT) -> Result:
    inp = open_inputs(root)
    g67db = open_g67(root)
    try:
        cache = load_pattern_cache(g67db)
    finally:
        g67db.close()
    annotations = load_a1_annotations(root, include_validation=True)
    attributions = load_v0_attributions(root)
    a1_quarantined = load_v0_a1_quarantined(root)
    sources = {
        "v0_a1_annotations": sum(a.source == "V0_A1_VALIDATION" for a in annotations.values()),
        "v0_a1_quarantined_prompts": len(a1_quarantined),
        "v0_attributions": len(attributions.outputs),
        "v0_quarantined_patterns": len(attributions.quarantined),
        "v0_patterns_sha256": attributions.patterns_sha256,
        "v0_ledger_sha256": attributions.ledger_sha256,
    }
    target = root / v0.OUTPUT_ROOT / revision

    def make(staging: Path) -> Result:
        with outcome_guard.outcome_audit():
            obs = build_observations(
                iter_validation_events(inp.population, root),
                inp.population.events,
                annotations,
                cache,
                frozenset(inp.p30),
                inp.np5,
                inp.parameters.negative_duration_fill,
                attributions=attributions.outputs,
                quarantined=attributions.quarantined,
                a1_quarantined=a1_quarantined,
            )
            return build(staging, inp, obs, annotations, sources)

    return publish(target, make)
