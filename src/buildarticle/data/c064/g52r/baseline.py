"""G5.2-R Phase 0 (Agent A): independent baseline and data-lineage audit of the post-G5.1-R.1 state.

    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.baseline

Read-only with respect to production state. The annotation store is opened only through a ``mode=ro`` URI (no
checkpoint, no vacuum, no write); its whole-file SHA-256 and the ``-wal``/``-shm`` sizes are recorded before and
after every read. SLAM training events are read only through the G5 allowlist projection
(``access.iter_train_events``), the STAPLE bank only through ``access.staple_item_prompt``. No outcome, label,
answer, reference translation, prompt text, validation/test history or population-B unit is opened: a Python audit
hook records every file the process opens under the repository ``data/`` tree and the run fails if a forbidden one
appears. No model call, no network.

Outputs (git-ignored): ``data/processed/m1_1_c064_g52r/phase0/sanitized/baseline_audit.json`` (frozen once by its
``baseline_fingerprint``) and ``baseline_subject_counts.csv`` (aggregates only; no student IDs, no prompt keys).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5.common import SLAM_TRAIN_EVENTS as G5_TRAIN_EVENTS
from buildarticle.data.c064.g5.common import STAPLE_BANK as G5_STAPLE_BANK
from buildarticle.data.c064.g52r import common as c

PHASE0 = c.PHASE_DIRS["phase0"]
SANITIZED = PHASE0 / "sanitized"
AUDIT_PATH = SANITIZED / "baseline_audit.json"
SUBJECT_CSV = SANITIZED / "baseline_subject_counts.csv"
STALE_REGISTER = c.ROOT / "data/processed/m1_1_c064_g51r1/sanitized/downstream_stale_register.csv"
G51R1_FP_JSON = c.ROOT / "data/processed/m1_1_c064_g51r1/sanitized/sqlite_fingerprints.json"
SCHEMA = "c064-g52r-phase0-baseline-audit-v1"

# Expected values not carried by ``common.EXPECTED_BASELINE`` (prefixes / full values from the specification and the
# committed G5.1-R.1 artefacts). Full values are re-read from the committed artefacts at run time.
EXPECTED_PREFIXES = {
    "A1_record_fingerprint": "ae0485ab",
    "A2_record_fingerprint": "0fb13b65",
    "database_logical_fingerprint": "38bc173b",
    "physical_sha256": "c9af18ea",
    "taxonomy_sha256": "0f33b8ec",
    "split_v1_csv_sha256": "6f86705c",
    "split_v1_json_sha256": "429e318e",
    "g1_semantic_fingerprint": "5942a942",
}
EXPECTED_SUFFIXES = {
    "taxonomy_sha256": "5081",
    "split_v1_csv_sha256": "91db",
    "split_v1_json_sha256": "0388",
}
EXPECTED_REVISIONS_BY_PREFIX = {"G4": 1, "G5.1-R": 136, "G5.1-R.1": 8}
EXPECTED_SESSION_TYPES = {"lesson": 427742, "practice": 99974, "test": 7922}

# Forbidden material (in addition to the G5 guard's FORBIDDEN_FILES markers). Matching is on the lower-cased path.
FORBIDDEN_PATH_MARKERS = (*access.FORBIDDEN_FILES, "outcome", ".key", "phase_b", "population_b")
RAW_SLAM_MARKERS = ("data/raw", "data_es_en", "data_en_es", "dataverse")


# ---------------------------------------------------------------------------------------------- file-open audit
OPENED: list[str] = []


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    if event not in ("open", "sqlite3.connect") or not args:
        return
    target = args[0]
    if isinstance(target, int):
        return
    try:
        p = os.fsdecode(target).replace("\\", "/")
    except TypeError:
        return
    if p.startswith("file:"):
        p = p[len("file:") :].split("?", 1)[0]
    root = str(c.ROOT).replace("\\", "/").lower()
    low = p.lower()
    if low.startswith(root + "/data/"):
        rel = p[len(root) + 1 :]
        if rel not in OPENED:
            OPENED.append(rel)


def forbidden(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    return (
        any(m in low for m in access.FORBIDDEN_FILES)
        or "outcome" in name
        or name.endswith(".key")
        or "phase_b" in low
        or "population_b" in low
        or any(m in low for m in RAW_SLAM_MARKERS)
    )


# ---------------------------------------------------------------------------------------------- helpers
def rel(p: Path) -> str:
    return str(p.relative_to(c.ROOT)).replace("\\", "/")


def fp(obj: Any) -> str:
    return c.sha256_text(c.canonical(obj))


def match(expected: Any, actual: Any) -> dict[str, Any]:
    return {"expected": expected, "actual": actual, "match": expected == actual}


def prefix_match(name: str, full: str, reference_full: str | None = None) -> dict[str, Any]:
    pre = EXPECTED_PREFIXES[name]
    suf = EXPECTED_SUFFIXES.get(name, "")
    ok = full.startswith(pre) and full.endswith(suf)
    out: dict[str, Any] = {"expected_prefix": pre, "actual": full, "match": ok}
    if suf:
        out["expected_suffix"] = suf
    if reference_full is not None:
        out["reference_full"] = reference_full
        out["match"] = ok and full == reference_full
    return out


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=c.ROOT, capture_output=True, text=True, check=False)
    return r.stdout.rstrip("\n") if r.returncode == 0 else f"<git error {r.returncode}>"


def physical_state() -> dict[str, Any]:
    store = c.STORE
    out: dict[str, Any] = {"sha256": c.sha256_file(store), "bytes": store.stat().st_size}
    for suf in ("-wal", "-shm"):
        p = Path(str(store) + suf)
        out[f"{suf[1:]}_exists"] = p.exists()
        out[f"{suf[1:]}_bytes"] = p.stat().st_size if p.exists() else None
    return out


@contextmanager
def ro() -> Iterator[sqlite3.Connection]:
    cx = access.connect_ro(c.STORE)
    try:
        cx.execute("PRAGMA query_only = ON")
        yield cx
    finally:
        cx.close()


# ---------------------------------------------------------------------------------------------- 1. store integrity
def revision_prefix(reason: str) -> str:
    if reason.startswith("G5.1-R.1"):
        return "G5.1-R.1"
    if reason.startswith("G5.1-R"):
        return "G5.1-R"
    return "G4"


def store_integrity(cx: sqlite3.Connection) -> dict[str, Any]:
    from buildarticle.data.c064.scale import store as st

    integrity = [r[0] for r in cx.execute("PRAGMA integrity_check")]
    units = access.unit_status_counts(cx)
    phases = sorted({r[0] for r in cx.execute("SELECT DISTINCT phase FROM units")})
    batch_phases = sorted({r[0] for r in cx.execute("SELECT DISTINCT phase FROM batches")})
    revs = cx.execute(
        "SELECT r.prompt_key, r.phase, r.revision_no, r.previous_record, r.previous_fingerprint, r.new_record, "
        "r.new_fingerprint, r.original_subjects, r.corrected_subjects, r.reason, k.record, k.output_fingerprint, "
        "u.output_fingerprint, u.status FROM record_revisions r "
        "LEFT JOIN units u ON u.unit_id = r.phase || ':primary:' || r.prompt_key "
        "LEFT JOIN cache k ON k.cache_key = u.cache_key ORDER BY r.revision_id"
    ).fetchall()
    by_prefix: Counter[str] = Counter()
    by_prefix_phase: Counter[str] = Counter()
    added_by_prefix: Counter[str] = Counter()
    removed_by_prefix: Counter[str] = Counter()
    added_subjects: Counter[str] = Counter()
    checks = Counter[str]()
    keys: Counter[str] = Counter()
    for (
        pk,
        ph,
        no,
        prev,
        prev_fp,
        new,
        new_fp,
        orig,
        corr,
        reason,
        cache_rec,
        cache_fp,
        unit_fp,
        ustat,
    ) in revs:
        pre = revision_prefix(reason)
        by_prefix[pre] += 1
        by_prefix_phase[f"{pre}:{ph}"] += 1
        keys[pk] += 1
        o, nw = set(json.loads(orig)), set(json.loads(corr))
        added_by_prefix[pre] += len(nw - o)
        removed_by_prefix[pre] += len(o - nw)
        if pre != "G4":
            for s in sorted(nw - o):
                added_subjects[f"{pre}:{s}"] += 1
        new_obj = json.loads(new)
        prev_obj = json.loads(prev)
        checks["new_fingerprint_recomputes"] += st.fingerprint(new_obj) == new_fp
        checks["previous_fingerprint_recomputes"] += st.fingerprint(prev_obj) == prev_fp
        checks["corrected_subjects_equal_new_record"] += sorted(nw) == sorted(
            s["subject_id"] for s in new_obj["subjects"]
        )
        checks["original_subjects_equal_previous_record"] += sorted(o) == sorted(
            s["subject_id"] for s in prev_obj["subjects"]
        )
        checks["cache_fingerprint_equals_latest_revision"] += cache_fp == new_fp
        checks["unit_fingerprint_equals_latest_revision"] += unit_fp == new_fp
        checks["cache_record_equals_new_record"] += (
            cache_rec is not None and json.loads(cache_rec) == new_obj
        )
        checks["unit_validated"] += ustat == "VALIDATED"
        checks["revision_no_is_1"] += no == 1
    n = len(revs)
    remediated = added_by_prefix["G5.1-R"] + added_by_prefix["G5.1-R.1"]
    unit_cache_mismatch = cx.execute(
        "SELECT count(*) FROM units u JOIN cache k ON k.cache_key = u.cache_key "
        "WHERE u.pass_kind = 'primary' AND u.status = 'VALIDATED' AND u.output_fingerprint != k.output_fingerprint"
    ).fetchone()[0]
    meta = dict(cx.execute("SELECT key, value FROM meta ORDER BY key").fetchall())
    unit_tax = sorted({r[0] for r in cx.execute("SELECT DISTINCT taxonomy_fingerprint FROM units")})
    return {
        "integrity_check": integrity,
        "integrity_ok": integrity == ["ok"],
        "journal_mode": cx.execute("PRAGMA journal_mode").fetchone()[0],
        "unit_status_counts": units,
        "unit_phases": phases,
        "batch_phases": batch_phases,
        "no_population_b_units_or_batches": not any(
            p.startswith("B") for p in phases + batch_phases
        ),
        "no_pending_or_inflight_units": not any(
            k.endswith((":PENDING", ":INFLIGHT")) for k in units
        ),
        "validated_primary_unit_vs_cache_fingerprint_mismatches": unit_cache_mismatch,
        "meta": meta,
        "units_taxonomy_fingerprint_distinct": unit_tax,
        "record_revisions": {
            "rows": match(c.EXPECTED_BASELINE["record_revisions"], n),
            "distinct_prompt_keys": len(keys),
            "by_reason_prefix": match(
                EXPECTED_REVISIONS_BY_PREFIX, dict(sorted(by_prefix.items()))
            ),
            "by_reason_prefix_and_phase": dict(sorted(by_prefix_phase.items())),
            "subjects_added_by_prefix": dict(sorted(added_by_prefix.items())),
            "subjects_removed_by_prefix": dict(sorted(removed_by_prefix.items())),
            "remediation_additions_by_prefix_subject": dict(sorted(added_subjects.items())),
            "cumulative_remediated_omissions": match(
                c.EXPECTED_BASELINE["cumulative_remediated_omissions"], remediated
            ),
            "history_integrity": {k: f"{checks[k]}/{n}" for k in sorted(checks)},
            "history_intact": all(checks[k] == n for k in checks) and len(keys) == n,
        },
    }


# ---------------------------------------------------------------------------------------------- 2. fingerprints
def logical_fingerprints(cx: sqlite3.Connection) -> dict[str, Any]:
    """Independent re-implementation of ``g51r.baseline.annotation_state`` + ``g51r1.closure.table_fingerprints``."""
    out: dict[str, Any] = {}
    for ph in ("A1", "A2"):
        rows = cx.execute(
            "SELECT u.prompt_key, k.record, k.output_fingerprint FROM units u JOIN cache k ON k.cache_key = u.cache_key "
            "WHERE u.phase = ? AND u.pass_kind = 'primary' AND u.status = 'VALIDATED' ORDER BY u.prompt_key",
            (ph,),
        ).fetchall()
        subj = []
        recfp = []
        for pk, rec_text, ofp in rows:
            rec = json.loads(rec_text)
            subj.append([pk, rec["status"], sorted(s["subject_id"] for s in rec["subjects"])])
            recfp.append([pk, ofp])
        out[ph] = {
            "prompts": len(rows),
            "subject_set_fingerprint": fp(sorted(subj)),
            "record_fingerprint": fp(sorted(recfp)),
        }
    out["record_revisions"] = cx.execute("SELECT count(*) FROM record_revisions").fetchone()[0]
    names = [
        r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    ]
    tables: dict[str, Any] = {}
    for name in names:
        cur = cx.execute(f'SELECT * FROM "{name}" LIMIT 0')
        ncol = len(cur.description)
        order = ",".join(str(i) for i in range(1, ncol + 1))
        rws = [list(r) for r in cx.execute(f'SELECT * FROM "{name}" ORDER BY {order}')]
        tables[name] = {"rows": len(rws), "fingerprint": fp(rws)}
    out["tables"] = tables
    out["database_logical_fingerprint"] = fp(tables)
    return out


def reference_fingerprints() -> dict[str, Any]:
    man = c.read_json(c.G51R1_MANIFEST)
    sq = c.read_json(G51R1_FP_JSON)
    return {
        "manifest": {
            "A1": man["sqlite"]["logical"]["A1"],
            "A2": man["sqlite"]["logical"]["A2"],
            "database_logical_fingerprint": man["sqlite"]["logical"][
                "database_logical_fingerprint"
            ],
            "record_revisions": man["sqlite"]["logical"]["record_revisions"],
            "final_physical_sha256": man["sqlite"]["final_physical_sha256"],
        },
        "sqlite_fingerprints_json": {
            "A1": sq["logical"]["A1"],
            "A2": sq["logical"]["A2"],
            "database_logical_fingerprint": sq["logical"]["database_logical_fingerprint"],
            "record_revisions": sq["logical"]["record_revisions"],
            "tables": sq["logical"]["tables"],
            "final_physical_sha256": sq["final_physical"]["sha256"],
        },
    }


def compare_fingerprints(mine: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
    m, s = ref["manifest"], ref["sqlite_fingerprints_json"]
    out: dict[str, Any] = {}
    for ph in ("A1", "A2"):
        for k in ("prompts", "record_fingerprint", "subject_set_fingerprint"):
            out[f"{ph}.{k}"] = {
                "recomputed": mine[ph][k],
                "manifest": m[ph][k],
                "sqlite_fingerprints_json": s[ph][k],
                "match": mine[ph][k] == m[ph][k] == s[ph][k],
            }
    for k in ("database_logical_fingerprint", "record_revisions"):
        out[k] = {"recomputed": mine[k], "manifest": m[k], "sqlite_fingerprints_json": s[k],
                  "match": mine[k] == m[k] == s[k]}  # fmt: skip
    out["tables"] = {
        t: {
            "recomputed": mine["tables"].get(t),
            "reference": s["tables"][t],
            "match": mine["tables"].get(t) == s["tables"][t],
        }  # fmt: skip
        for t in sorted(set(s["tables"]) | set(mine["tables"]))
        if t in s["tables"]
    }
    out["tables_extra_in_store"] = sorted(set(mine["tables"]) - set(s["tables"]))
    out["prefix_checks"] = {
        "A1_record_fingerprint": prefix_match(
            "A1_record_fingerprint", mine["A1"]["record_fingerprint"]
        ),
        "A2_record_fingerprint": prefix_match(
            "A2_record_fingerprint", mine["A2"]["record_fingerprint"]
        ),
        "database_logical_fingerprint": prefix_match(
            "database_logical_fingerprint", mine["database_logical_fingerprint"]
        ),
    }
    return out


def cross_check_with_original_code() -> dict[str, Any]:
    """Run the original (read-only) G5.1-R / G5.1-R.1 fingerprint functions as a second implementation."""
    from buildarticle.data.c064.g51r import baseline as g51r_bl
    from buildarticle.data.c064.g51r1 import closure

    st = g51r_bl.annotation_state(c.STORE)
    tf = closure.table_fingerprints(c.STORE)
    return {
        "annotation_state": st,
        "database_logical_fingerprint": tf["database_logical_fingerprint"],
    }


# ---------------------------------------------------------------------------------------------- 3. taxonomy
def taxonomy() -> dict[str, Any]:
    from buildarticle.data.c064.g2 import taxonomy as tx
    from buildarticle.data.c064.g31 import common as c31
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21

    raw = t21.load_frozen()  # verifies the file hash against its own manifest
    path = c31.V21_DIR / "shared_taxonomy.json"
    file_lf = c31.sha256_lf_file(path)
    obj_hash = tx.taxonomy_sha256(raw)
    tman = c.read_json(c31.V21_DIR / "taxonomy_manifest.json")
    subjects = tx.all_subjects(raw)
    ids = sorted(s["subject_id"] for s in subjects)
    applicable = {lang: sorted(tx.subject_ids_for(raw, lang)) for lang in ("es", "en")}
    return {
        "path": rel(path),
        "version": c.TAXONOMY_VERSION,
        "sha256_lf_file": prefix_match("taxonomy_sha256", file_lf, c.TAXONOMY_SHA256),
        "sha256_of_loaded_object": obj_hash,
        "sha256_raw_bytes": c.sha256_file(path),
        "taxonomy_manifest_sha256": tman["taxonomy_sha256"],
        "all_equal_common_TAXONOMY_SHA256": file_lf
        == obj_hash
        == tman["taxonomy_sha256"]
        == c.TAXONOMY_SHA256,
        "subjects_total": match(38, len(ids)),
        "subject_ids": ids,
        "applicable": applicable,
    }


# ---------------------------------------------------------------------------------------------- 4. partitions
def partition_manifests() -> dict[str, Any]:
    from buildarticle.data.c064.g1 import run as g1run

    csv_sha = c.sha256_file(c.SPLIT_V1_CSV)
    json_sha = c.sha256_file(c.SPLIT_V1_JSON)
    split_json = c.read_json(c.SPLIT_V1_JSON)
    g1 = c.read_json(c.G1_MANIFEST)
    excluded = g1run.SEMANTIC_EXCLUDED
    body = {k: v for k, v in g1.items() if k not in excluded}
    local = c.sha256_text(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    )
    via_g1 = g1run.semantic_fingerprint(g1)
    recorded = g1["semantic_fingerprint"]["value"]
    return {
        "split_v1_csv": {"path": rel(c.SPLIT_V1_CSV), **prefix_match("split_v1_csv_sha256", csv_sha),
                         "equals_split_v1_json_csv_sha256": csv_sha == split_json["csv_sha256"],
                         "equals_g1_split_fingerprint_csv_sha256": csv_sha == g1["split_fingerprint"]["csv_sha256"]},
        "split_v1_json": {"path": rel(c.SPLIT_V1_JSON), **prefix_match("split_v1_json_sha256", json_sha)},
        "split_v1_json_fields": {k: split_json[k] for k in ("assignment_table_sha256", "config_hash",
                                                            "parameters_sha256", "seed", "split_version", "unit")},
        "g1_manifest": {
            "path": rel(c.G1_MANIFEST),
            "file_sha256": c.sha256_file(c.G1_MANIFEST),
            "semantic_fingerprint_recorded": recorded,
            "semantic_fingerprint_recomputed_local": local,
            "semantic_fingerprint_recomputed_g1_code": via_g1,
            "semantic_excluded_keys": list(excluded),
            **{"match": local == via_g1 == recorded and recorded.startswith(EXPECTED_PREFIXES[
                "g1_semantic_fingerprint"])},
            "split_fingerprint": g1["split_fingerprint"],
            "counts_by_split": g1["counts_by_split"],
            "provider_partition_correspondence": g1["provider_partition_correspondence"],
            "cross_split_overlap": g1["cross_split_overlap"],
            "students_in_multiple_splits": g1["students_in_multiple_splits"],
        },
    }  # fmt: skip


# ---------------------------------------------------------------------------------------------- 5/6. identity
def identity_and_subjects(
    cx: sqlite3.Connection, tax_ids: list[str], g1_train: dict[str, Any]
) -> dict[str, Any]:
    ann = {ph: access.effective_annotations(ph, cx) for ph in ("A1", "A2")}
    a1, a2 = ann["A1"], ann["A2"]
    unit_rows = cx.execute(
        "SELECT phase, prompt_key, count(*) FROM units WHERE pass_kind = 'primary' AND status = 'VALIDATED' "
        "GROUP BY phase, prompt_key"
    ).fetchall()
    validated_keys: dict[str, set[str]] = defaultdict(set)
    dup_units = 0
    for ph, pk, n in unit_rows:
        validated_keys[ph].add(pk)
        dup_units += n > 1

    # Stream the allowlisted training events once; per-subject accumulators keyed by subject ID.
    event_ids: set[str] = set()
    dup_event_ids = 0
    students: set[str] = set()
    item_prompt: dict[str, str] = {}
    item_conflicts = 0
    prompts: set[str] = set()
    by_split: Counter[str] = Counter()
    by_session: Counter[str] = Counter()
    s_items: dict[str, set[str]] = defaultdict(set)
    s_events: Counter[str] = Counter()
    s_students: dict[str, set[str]] = defaultdict(set)
    unannotated_events = 0
    n_events = 0
    for e in access.iter_train_events():
        n_events += 1
        if e.event_id in event_ids:
            dup_event_ids += 1
        event_ids.add(e.event_id)
        students.add(e.student_id)
        prompts.add(e.prompt_key)
        if item_prompt.setdefault(e.item, e.prompt_key) != e.prompt_key:
            item_conflicts += 1
        by_split[e.original_split] += 1
        by_session[e.session_type] += 1
        subs = a1.subjects.get(e.prompt_key)
        if subs is None:
            unannotated_events += 1
            continue
        for s in subs:
            s_items[s].add(e.item)
            s_events[s] += 1
            s_students[s].add(e.student_id)
    del event_ids

    staple = access.staple_item_prompt()
    staple_prompts = set(staple.values())
    a2_items: dict[str, int] = Counter(staple.values())

    observed = {s for ph in ("A1", "A2") for v in ann[ph].subjects.values() for s in v}
    rows: list[dict[str, Any]] = []
    for sid in tax_ids:
        slam_p = sum(1 for v in a1.subjects.values() if sid in v)
        rows.append({"subject_id": sid, "corpus": "SLAM", "prompts": slam_p, "items": len(s_items.get(sid, ())),
                     "events": s_events.get(sid, 0), "students": len(s_students.get(sid, ()))})  # fmt: skip
    for sid in tax_ids:
        keys = [k for k, v in a2.subjects.items() if sid in v]
        rows.append({"subject_id": sid, "corpus": "STAPLE", "prompts": len(keys),
                     "items": sum(a2_items.get(k, 0) for k in keys), "events": None, "students": None})  # fmt: skip
    by = {(r["subject_id"], r["corpus"]): r for r in rows}
    from buildarticle.data.c064.g51r import common as g51r

    pna = by[(g51r.PNA, "STAPLE")]
    fia = by[(g51r.FIA, "SLAM")]
    exp_fia = cast(dict[str, int], c.EXPECTED_BASELINE["slam_formal_informal_address"])
    exp_split = c.EXPECTED_BASELINE["provider_partition_of_training_events"]
    a1_status = Counter(a1.status.values())
    a2_status = Counter(a2.status.values())
    identity = {
        "slam_prompts": match(c.EXPECTED_BASELINE["slam_prompts"], len(a1.subjects)),
        "staple_prompts": match(c.EXPECTED_BASELINE["staple_prompts"], len(a2.subjects)),
        "total_prompts": match(
            c.EXPECTED_BASELINE["total_prompts"], len(a1.subjects) + len(a2.subjects)
        ),
        "slam_canonical_items": match(
            c.EXPECTED_BASELINE["slam_canonical_items"], len(item_prompt)
        ),
        "slam_training_prompts_from_events": match(
            c.EXPECTED_BASELINE["slam_prompts"], len(prompts)
        ),
        "slam_training_events": match(c.EXPECTED_BASELINE["slam_training_events"], n_events),
        "slam_training_event_ids_unique": dup_event_ids == 0,
        "slam_training_students": match(
            c.EXPECTED_BASELINE["slam_training_students"], len(students)
        ),
        "provider_partition_of_training_events": match(
            exp_split, {k: by_split[k] for k in sorted(by_split)}
        ),
        "session_type_counts": match(
            EXPECTED_SESSION_TYPES, {k: by_session[k] for k in sorted(by_session)}
        ),
        "item_to_prompt_is_function": item_conflicts == 0,
        "item_to_prompt_conflicting_events": item_conflicts,
        "training_events_without_a1_annotation": unannotated_events,
        "training_prompts_equal_validated_A1_primary_units": prompts == validated_keys["A1"],
        "effective_A1_keys_equal_training_prompts": set(a1.subjects) == prompts,
        "validated_primary_units_with_duplicate_prompt_key": dup_units,
        "staple_bank_items": match(5000, len(staple)),
        "staple_bank_prompts": match(5000, len(staple_prompts)),
        "staple_item_prompt_bijective": len(staple) == len(staple_prompts),
        "staple_prompts_equal_validated_A2_primary_units": staple_prompts == validated_keys["A2"],
        "effective_A2_keys_equal_bank_prompts": set(a2.subjects) == staple_prompts,
        "annotation_status_counts": {
            "A1": dict(sorted(a1_status.items())),
            "A2": dict(sorted(a2_status.items())),
        },
        "status_none_iff_empty_subjects": all(
            (a.status[k] == "none") == (not a.subjects[k]) for a in (a1, a2) for k in a.status
        ),
        "observed_subjects_subset_of_taxonomy": observed <= set(tax_ids),
        "observed_subjects_outside_taxonomy": sorted(observed - set(tax_ids)),
        "g1_counts_by_split_train_reconciles": {
            "canonical_exercises": g1_train["canonical_exercises"] == len(item_prompt),
            "metadata_eligible_events": g1_train["metadata_eligible_events"] == n_events,
            "students": g1_train["students"] == len(students),
            "unique_prompts": g1_train["unique_prompts"] == len(prompts),
            "session_lesson_events": g1_train["session_lesson_events"] == by_session["lesson"],
            "session_practice_events": g1_train["session_practice_events"]
            == by_session["practice"],
            "session_test_events": g1_train["session_test_events"] == by_session["test"],
        },
    }
    remediated = {
        "staple_person_number_agreement": {
            "subject_id": g51r.PNA,
            "prompts": match(
                c.EXPECTED_BASELINE["staple_person_number_agreement_prompts"], pna["prompts"]
            ),
            "items": pna["items"],
        },
        "slam_formal_informal_address": {
            "subject_id": g51r.FIA,
            **{k: match(exp_fia[k], fia[k]) for k in ("prompts", "items", "events", "students")},
        },
    }
    return {"identity": identity, "remediated_subjects": remediated, "subject_rows": rows}


# ---------------------------------------------------------------------------------------------- 7. boundaries
def g1_file_classification() -> list[dict[str, Any]]:
    out = []
    for p in sorted(c.G1_OUT.rglob("*")):
        if not p.is_file():
            continue
        r = rel(p)
        if forbidden(r):
            cls = "FORBIDDEN"
        elif p in (c.G1_OUT / G5_TRAIN_EVENTS, c.G1_OUT / G5_STAPLE_BANK):
            cls = "ALLOWED_VIA_G5_ALLOWLIST_READER"
        elif "prompt_inventory" in r:
            cls = "RESTRICTED_PROMPT_TEXT_NOT_NEEDED"
        else:
            cls = "ALLOWED_NOT_NEEDED"
        out.append({"file": r, "class": cls})  # fmt: skip
    return out


def guard_refuses() -> dict[str, bool]:
    out = {}
    for name in ("slam/outcomes/slam_train_outcomes.csv.gz", "slam/events/slam_events_validation.csv.gz",
                 "slam/events/slam_events_test.csv.gz"):  # fmt: skip
        try:
            access.guard_path(c.G1_OUT / name)
            out[name] = False
        except access.BoundaryViolation:
            out[name] = True
    return out


# ---------------------------------------------------------------------------------------------- 8. stale register
def gate_of(path: str) -> str:
    low = path.lower()
    for pat, gate in (
        (r"g51r1", "G5.1-R.1"),
        (r"g51r", "G5.1-R"),
        (r"(?<![0-9a-z])g5(?![0-9])|_g5_|c064_g5", "G5"),
        (r"_g4_|c064_scale", "G4/scale"),
    ):
        if re.search(pat, low):
            return gate
    return "other"


def stale_register() -> dict[str, Any]:
    import csv

    with STALE_REGISTER.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    cols = list(rows[0]) if rows else []
    status = Counter(r["status"] for r in rows)
    return {
        "path": rel(STALE_REGISTER),
        "sha256": c.sha256_file(STALE_REGISTER),
        "columns": cols,
        "rows": match(c.EXPECTED_BASELINE["stale_register_rows"], len(rows)),
        "stale": match(c.EXPECTED_BASELINE["stale_register_stale"], status["STALE"]),
        "by_status": dict(sorted(status.items())),
        "by_registered_by": dict(sorted(Counter(r["registered_by"] for r in rows).items())),
        "by_registered_by_and_status": dict(
            sorted(Counter(f"{r['registered_by']}|{r['status']}" for r in rows).items())
        ),
        "by_artefact_gate_and_status": dict(
            sorted(Counter(f"{gate_of(r['artefact'])}|{r['status']}" for r in rows).items())
        ),
        "artefacts_existing_now": sum(1 for r in rows if (c.ROOT / r["artefact"]).exists()),
        "recorded_exists_true": sum(1 for r in rows if r["exists"] == "true"),
    }


# ---------------------------------------------------------------------------------------------- 9. git
def git_state() -> dict[str, Any]:
    status = git("status", "--short").splitlines()
    head_files = git("show", "--name-only", "--format=", "HEAD").splitlines()
    untracked = sorted(s[3:] for s in status if s.startswith("??"))
    modified = sorted(s for s in status if not s.startswith("??"))
    return {
        "head": git("rev-parse", "HEAD"),
        "head_subject": git("log", "-1", "--format=%s"),
        "status_short": status,
        "tracked_modifications": modified,
        "untracked": untracked,
        "head_commit_files": head_files,
        "head_commit_touches_processed_data_or_sqlite": any(
            f.startswith("data/processed") or f.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm"))
            for f in head_files
        ),
        "production_store_tracked": bool(git("ls-files", rel(c.STORE))),
        "data_processed_tracked_files": len(git("ls-files", "data/processed").splitlines()),
    }


# ---------------------------------------------------------------------------------------------- run
def run() -> dict[str, Any]:
    sys.addaudithook(_audit_hook)
    started = c.utc_now()
    phys_before = physical_state()
    ref = reference_fingerprints()
    tax = taxonomy()
    parts = partition_manifests()
    with ro() as cx:
        integ = store_integrity(cx)
        logical = logical_fingerprints(cx)
        ident = identity_and_subjects(
            cx, tax["subject_ids"], parts["g1_manifest"]["counts_by_split"]["train"]
        )
    original = cross_check_with_original_code()
    phys_after = physical_state()
    cmp = compare_fingerprints(logical, ref)
    cmp["second_implementation_g51r_code"] = {
        "annotation_state_equal": original["annotation_state"]
        == {k: logical[k] for k in ("A1", "A2", "record_revisions")},
        "database_logical_fingerprint_equal": original["database_logical_fingerprint"]
        == logical["database_logical_fingerprint"],
    }
    physical = {
        "before": phys_before,
        "after": phys_after,
        "unchanged": phys_before == phys_after,
        "expected": prefix_match(
            "physical_sha256", phys_before["sha256"], ref["manifest"]["final_physical_sha256"]
        ),
    }
    opened = list(OPENED)
    boundaries = {
        "g5_guard_refuses": guard_refuses(),
        "event_projection_columns": list(access.EVENT_ALLOWLIST),
        "files_opened_under_data": opened,
        "forbidden_files_opened": [p for p in opened if forbidden(p)],
        "no_forbidden_file_opened": not any(forbidden(p) for p in opened),
        "g1_processed_files": g1_file_classification(),
        "population_b_accessed": False,
        "population_b_units_in_store": not integ["no_population_b_units_or_batches"],
        "model_calls": 0,
        "network": False,
        "prompt_text_read": any("prompt_inventory" in p for p in opened),
    }
    if not boundaries["no_forbidden_file_opened"]:
        raise access.BoundaryViolation(
            f"forbidden files opened: {boundaries['forbidden_files_opened']}"
        )
    stale = stale_register()
    gitst = git_state()
    subject_rows = ident.pop("subject_rows")
    verified: dict[str, Any] = {
        "schema": SCHEMA,
        "expected_baseline": c.EXPECTED_BASELINE,
        "physical_store": {k: physical[k] for k in ("before", "after", "unchanged", "expected")},
        "store_integrity": integ,
        "logical_fingerprints": {
            "recomputed": {
                k: logical[k]
                for k in ("A1", "A2", "record_revisions", "database_logical_fingerprint")
            },
            "tables": logical["tables"],
            "comparison": cmp,
        },
        "taxonomy": tax,
        "partition_manifests": parts,
        **ident,
        "subject_counts_fingerprint": fp(subject_rows),
        "boundaries": boundaries,
        "stale_register": stale,
        # Untracked files are environmental (other agents add them); they are reported under ``run``, not fingerprinted.
        "git": {k: v for k, v in gitst.items() if k not in ("status_short", "untracked")},
    }
    flags = collect_flags(verified)
    verified["match_summary"] = {"all_match": all(flags.values()), "flags": flags,
                                 "mismatches": sorted(k for k, v in flags.items() if not v)}  # fmt: skip
    doc = {
        "baseline_fingerprint": fp(verified),
        "baseline_fingerprint_definition": "sha256 of common.canonical(verified) (timestamps excluded)",
        "verified": verified,
        "run": {
            "started_at": started,
            "finished_at": c.utc_now(),
            "git_status_short": gitst["status_short"],
            "git_untracked": gitst["untracked"],
            "python": sys.version.split()[0],
        },  # fmt: skip
    }
    c.write_csv(
        SUBJECT_CSV,
        subject_rows,
        ["subject_id", "corpus", "prompts", "items", "events", "students"],
    )
    status = c.freeze_json(AUDIT_PATH, doc, "baseline_fingerprint")
    doc["freeze_status"] = status
    return doc


def collect_flags(v: dict[str, Any]) -> dict[str, bool]:
    """Flatten every ``match`` flag and every boolean check that must hold into one table."""
    flags: dict[str, bool] = {}

    def walk(o: Any, path: str) -> None:
        if isinstance(o, dict):
            for k, x in o.items():
                if k == "match" and isinstance(x, bool):
                    flags[path] = x
                else:
                    walk(x, f"{path}.{k}" if path else k)

    for sec in ("physical_store", "store_integrity", "logical_fingerprints", "taxonomy", "partition_manifests",
                "identity", "remediated_subjects", "stale_register"):  # fmt: skip
        walk(v[sec], sec)
    si, idn, b = v["store_integrity"], v["identity"], v["boundaries"]
    flags.update({
        "physical_store.unchanged": v["physical_store"]["unchanged"],
        "store_integrity.integrity_ok": si["integrity_ok"],
        "store_integrity.no_population_b_units_or_batches": si["no_population_b_units_or_batches"],
        "store_integrity.no_pending_or_inflight_units": si["no_pending_or_inflight_units"],
        "store_integrity.unit_cache_fingerprints_consistent":
            si["validated_primary_unit_vs_cache_fingerprint_mismatches"] == 0,
        "store_integrity.record_revisions.history_intact": si["record_revisions"]["history_intact"],
        "store_integrity.meta_taxonomy_sha256": si["meta"].get("taxonomy_sha256") == c.TAXONOMY_SHA256,
        "logical.second_implementation.annotation_state_equal":
            v["logical_fingerprints"]["comparison"]["second_implementation_g51r_code"]["annotation_state_equal"],
        "logical.second_implementation.database_fp_equal": v["logical_fingerprints"]["comparison"][
            "second_implementation_g51r_code"]["database_logical_fingerprint_equal"],
        "taxonomy.all_equal_common_TAXONOMY_SHA256": v["taxonomy"]["all_equal_common_TAXONOMY_SHA256"],
        "partition.split_v1_csv_sha_in_json": v["partition_manifests"]["split_v1_csv"][
            "equals_split_v1_json_csv_sha256"],
        "partition.split_v1_csv_sha_in_g1": v["partition_manifests"]["split_v1_csv"][
            "equals_g1_split_fingerprint_csv_sha256"],
        "boundaries.no_forbidden_file_opened": b["no_forbidden_file_opened"],
        "boundaries.guard_refuses_all": all(b["g5_guard_refuses"].values()),
        "boundaries.no_prompt_text_read": not b["prompt_text_read"],
        "git.head_commit_touches_no_processed_data": not v["git"]["head_commit_touches_processed_data_or_sqlite"],
        "git.production_store_untracked": not v["git"]["production_store_tracked"],
        "git.no_tracked_modifications": not v["git"]["tracked_modifications"],
    })  # fmt: skip
    for k, x in idn.items():
        if isinstance(x, bool):
            flags[f"identity.{k}"] = x
    flags["identity.no_training_events_without_a1_annotation"] = (
        idn["training_events_without_a1_annotation"] == 0
    )
    flags["identity.no_duplicate_validated_primary_units"] = (
        idn["validated_primary_units_with_duplicate_prompt_key"] == 0
    )
    for k, x in idn["g1_counts_by_split_train_reconciles"].items():
        flags[f"identity.g1_counts_by_split_train_reconciles.{k}"] = x
    return dict(sorted(flags.items()))


def main(argv: list[str] | None = None) -> int:
    doc = run()
    v = doc["verified"]
    lf = v["logical_fingerprints"]["recomputed"]
    print(json.dumps({
        "baseline_fingerprint": doc["baseline_fingerprint"],
        "freeze_status": doc["freeze_status"],
        "all_match": v["match_summary"]["all_match"],
        "mismatches": v["match_summary"]["mismatches"],
        "A1": lf["A1"], "A2": lf["A2"], "database_logical_fingerprint": lf["database_logical_fingerprint"],
        "physical_before": v["physical_store"]["before"], "physical_after": v["physical_store"]["after"],
        "outputs": [rel(AUDIT_PATH), rel(SUBJECT_CSV)],
    }, indent=1))  # fmt: skip
    return 0 if v["match_summary"]["all_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
