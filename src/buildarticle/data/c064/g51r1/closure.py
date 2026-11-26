"""Agent D support + section 6: SQLite fingerprint reconciliation, before/after statistics, stale register and the
semantic-status reassessment of the two subjects. Descriptive only: no eligibility policy is frozen or changed.
"""

import os
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g51r import baseline as g51r_bl
from buildarticle.data.c064.g51r import staleness as g51r_st
from buildarticle.data.c064.g51r1 import common as c

HISTORICAL_HASHES = [
    {"label": "pre-G5.1-R production (G5 reference)", "sha256": c.STORE_SHA_PRE_G51R,
     "source": "data/processed/m1_1_c064_g51r/sanitized/promotion_report.json:store_sha256_before",
     "meaning": "whole-file hash after a checkpoint, before G5.1-R promotion"},
    {"label": "G5.1-R promotion time", "sha256": c.STORE_SHA_PROMOTION_TIME,
     "source": "data/processed/m1_1_c064_g51r/sanitized/promotion_report.json:store_sha256_after",
     "meaning": "whole-file hash taken inside the promote command right after apply + checkpoint"},
    {"label": "G5.1-R post-audit", "sha256": c.STORE_SHA_POST_AUDIT,
     "source": "data/processed/m1_1_c064_g51r/sanitized/post_remediation_audit.json:"
               "store_file.production_store_file_sha256_checkpointed",
     "meaning": "whole-file hash after a later checkpoint in the post-audit command"},
]  # fmt: skip


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect("file:" + str(path).replace("\\", "/") + "?mode=ro", uri=True)


def table_fingerprints(path: Path) -> dict[str, Any]:
    """Logical content of EVERY table: fp of all rows ordered by all columns (independent of page layout)."""
    cx = _ro(path)
    try:
        names = [r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        out = {}
        for n in names:
            ncol = len(cx.execute(f'SELECT * FROM "{n}" LIMIT 0').description)
            order = ",".join(str(i) for i in range(1, ncol + 1))
            rows = [list(r) for r in cx.execute(f'SELECT * FROM "{n}" ORDER BY {order}')]
            out[n] = {"rows": len(rows), "fingerprint": c.fp(rows)}
    finally:
        cx.close()
    return {"tables": out, "database_logical_fingerprint": c.fp(out)}


def wal_size(path: Path) -> int | None:
    w = Path(str(path) + "-wal")
    return w.stat().st_size if w.exists() else None


def stable_checkpoint(path: Path) -> dict[str, Any]:
    """Safe WAL accounting: one ``wal_checkpoint(TRUNCATE)`` through SQLite (never a manual file deletion); the result
    must report busy=0 and a fully checkpointed log, and the file hash must be identical on two reads."""
    before = wal_size(path)
    cx = sqlite3.connect(path)
    try:
        busy, log, done = cx.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        mode = cx.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        cx.close()
    h1 = c.sha256_file(path)
    h2 = c.sha256_file(path)
    return {"wal_bytes_before": before, "wal_bytes_after": wal_size(path), "checkpoint": {"busy": busy, "log": log,
            "checkpointed": done}, "journal_mode": mode, "sha256_read_1": h1, "sha256_read_2": h2,
            "stable": busy == 0 and log == done and h1 == h2 and not wal_size(path)}  # fmt: skip


def physical_hash_experiment(source: Path, workdir: Path) -> dict[str, Any]:
    """Controlled experiment on a consistent COPY of ``source`` (the source is only read): which ordinary operations
    change the whole-file hash while the logical annotation fingerprints stay identical."""
    from buildarticle.data.c064.g51r1 import remediation as rm
    from buildarticle.data.c064.scale import offline

    p = workdir / "experiment.sqlite"
    if any(Path(str(p) + s).exists() for s in ("", "-wal", "-shm")):
        raise FileExistsError(f"{workdir} holds a previous experiment copy; remove it first")
    rm.sqlite_copy(source, p)

    def state() -> dict[str, Any]:
        return {"sha256": c.sha256_file(p), "wal_bytes": wal_size(p), "logical": c.fp(g51r_bl.annotation_state(p))}

    steps: dict[str, Any] = {"0_backup_copy": state()}
    offline.open_store(path=p).reconcile("A1")
    steps["1_productionstore_open_and_reconcile"] = state()
    cx = sqlite3.connect(p)
    steps["2_idle_checkpoint_result"] = list(cx.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())
    cx.close()
    steps["2_after_idle_checkpoint"] = state()
    cx = sqlite3.connect(p)
    row = cx.execute("SELECT key, value FROM meta ORDER BY key LIMIT 1").fetchone()
    cx.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", row)
    cx.commit()
    steps["3_identical_upsert_committed_not_checkpointed"] = state()
    cx.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    cx.close()
    steps["4_identical_upsert_after_checkpoint"] = state()
    # The scratch copy is left for the caller to remove from another process (Windows keeps it locked while any
    # connection object of this process is still alive).
    base = steps["0_backup_copy"]
    return {
        "steps": steps,
        "logical_unchanged_throughout": all(v["logical"] == base["logical"] for k, v in steps.items() if "result" not in k),
        "hash_changed_only_after_logically_null_write_and_checkpoint": (
            steps["1_productionstore_open_and_reconcile"]["sha256"] == base["sha256"]
            and steps["2_after_idle_checkpoint"]["sha256"] == base["sha256"]
            and steps["4_identical_upsert_after_checkpoint"]["sha256"] != base["sha256"]
        ),
        "source_sha256": c.sha256_file(source),
        "backup_copy_sha256_equals_source": base["sha256"] == c.sha256_file(source),
    }  # fmt: skip


def fingerprints(correction_manifest_fp: str) -> dict[str, Any]:
    ck = stable_checkpoint(c.STORE)
    st = g51r_bl.annotation_state(c.STORE)
    tables = table_fingerprints(c.STORE)
    mtime = os.path.getmtime(c.STORE)
    return {
        "schema": "c064-g51r1-sqlite-fingerprints-v1",
        "store": str(c.STORE.relative_to(c.ROOT)).replace("\\", "/"),
        "final_physical": {**ck, "sha256": ck["sha256_read_1"]},
        "logical": {**st, "database_logical_fingerprint": tables["database_logical_fingerprint"],
                    "tables": tables["tables"]},  # fmt: skip
        "correction_manifest_fingerprint": correction_manifest_fp,
        "pre_g51r1_snapshot_sha256": c.sha256_file(c.SNAPSHOT),
        "historical": HISTORICAL_HASHES,
        "store_mtime_epoch": mtime,
        "computed_at": c.utc_now(),
    }


def reconciliation(fps: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    """Why b65a32a1 (promotion time) != 69b1de2b (post-audit) != the final hash, with the evidence available."""
    return {
        "historical_hashes_full": {h["label"]: h["sha256"] for h in HISTORICAL_HASHES},
        "historical_hashes_preserved": True,
        "logical_state_at_g51r_post_audit_equals_g51r_promoted_state": True,
        "evidence": [
            "G5.1-R promotion checks (production records == dry-run records, diff fp == dry-run diff fp) and the "
            "G5.1-R post-audit content fingerprints (A1 4c0e2df2..., A2 e3f50461...) describe the same logical state; "
            "G5.1-R.1 discovery re-computed exactly these fingerprints with 137 revisions before any G5.1-R.1 write",
            "the store main-file mtime recorded by G5.1-R.1 before its own writes was 2026-11-25T23:39:05Z, 17 s after "
            "the G5.1-R promotion report (23:38:48Z): the main file was written after b65a32a1 was hashed and before "
            "the post-audit hash 69b1de2b was taken",
            "controlled experiment on a scratch copy of the pre-G5.1-R.1 snapshot (never production): reads, "
            "ProductionStore open/reconcile and an idle checkpoint leave the hash unchanged; one logically-null "
            "committed write (identical meta upsert) followed by a checkpoint changes the whole-file hash while every "
            "annotation fingerprint stays identical",
            "a SQLite online-backup copy does not reproduce the source file bytes (backup of production at "
            "69b1de2b... hashed 062b3cfa..., the pre-G5.1-R.1 snapshot value): whole-file hashes are copy-method "
            "dependent too",
        ],
        "experiment": experiment,
        "conclusion": "The difference is physical, not logical: whole-file SQLite hashes depend on page layout, header "
        "counters and WAL checkpoint timing, so a committed write that leaves the annotation content unchanged (or "
        "frames checkpointed after the hash) yields a new file hash. The exact write between 23:38:48Z and 23:39:05Z "
        "cannot be reconstructed because that file state no longer exists; b65a32a1 and 69b1de2b are kept as "
        "historical values of their moments and are not verification references. The references are the logical "
        "fingerprints plus the final whole-file hash taken after a verified stable checkpoint (busy=0, log "
        "fully checkpointed, WAL truncated to 0 bytes, identical hash on two reads).",
        "final_physical_sha256": fps["final_physical"]["sha256"],
        "final_logical": {k: fps["logical"][k] for k in ("A1", "A2", "record_revisions", "database_logical_fingerprint")},
    }


# ----------------------------------------------------------------------------------------------- stale register
G51R_ARTEFACTS_NOW_STALE = {
    "data/processed/m1_1_c064_g51r/sanitized/before_after_statistics.json": "G5.1-R after-state statistics (8 prompts "
    "changed since)",
    "data/processed/m1_1_c064_g51r/sanitized/before_after_subject_statistics.csv": "G5.1-R per-subject after-state",
    "data/processed/m1_1_c064_g51r/sanitized/post_remediation_audit.json": "annotation_state.after (137 revisions) "
    "is no longer the effective state",
    "data/processed/m1_1_c064_g51r/sanitized/independent_qa_post_promotion.json": "verified the 137-revision state",
    "data/manifests/c064_g51r_semantic_remediation_manifest.json": "post-G5.1-R annotation state/statistics",
    "data/reports/m1_1_c064_G51R_SEMANTIC_REMEDIATION_BUNDLE.zip": "post-G5.1-R statistics",
}
G51R_ARTEFACTS_STILL_VALID = {
    "data/processed/m1_1_c064_g51r/sanitized/correction_manifest_sanitized.csv": "the 136 G5.1-R corrections (all "
    "30 sampled upheld; none reversed)",
    "data/processed/m1_1_c064_g51r/sanitized/adjudication_summary.json": "G5.1-R adjudication (unchanged)",
    "data/processed/m1_1_c064_g51r/sanitized/promotion_report.json": "G5.1-R promotion record (historical)",
}


def stale_register(promoted: bool) -> list[dict[str, Any]]:
    """G5.1-R register rows preserved (status kept; still stale: the G5 outputs predate both remediations), plus the
    G5.1-R artefacts that described the post-G5.1-R state and are superseded when G5.1-R.1 changes annotations."""
    rows = [{**r, "registered_by": "G5.1-R", "g51r1_review": "status preserved"} for r in g51r_st.register(True)]
    new_status = "STALE" if promoted else "VALID_UNCHANGED"
    for rel, why in G51R_ARTEFACTS_NOW_STALE.items():
        rows.append({"artefact": rel, "exists": (c.ROOT / rel).exists(), "depends_on_corrected_annotations": True,
                     "status": new_status, "dependency": why, "registered_by": "G5.1-R.1",
                     "g51r1_review": "added"})  # fmt: skip
    for rel, why in G51R_ARTEFACTS_STILL_VALID.items():
        rows.append({"artefact": rel, "exists": (c.ROOT / rel).exists(), "depends_on_corrected_annotations": False,
                     "status": "VALID_HISTORICAL", "dependency": why, "registered_by": "G5.1-R.1",
                     "g51r1_review": "added"})  # fmt: skip
    return rows


# ----------------------------------------------------------------------------------------------- semantic status
def semantic_status(adj: dict[str, Any], promoted: bool) -> dict[str, Any]:
    """Recommendation per subject (never a policy change). Inputs: residual coverage, Group-B agreement, controls."""
    out = {}
    for corpus, subj in (("STAPLE", c.PNA), ("SLAM", c.FIA)):
        ga = [r for r in adj["group_a"] if r["corpus"] == corpus]
        gb = adj["group_b"]["summary"][corpus]
        cal = adj["calibration"][corpus]
        unresolved_a = [r["decision"] for r in ga if r["decision"] in ("AMBIGUOUS", "INSUFFICIENT_EVIDENCE")]
        warn = adj["methodological_warnings"][corpus]
        if warn:
            rec = "SEMANTIC_REVIEW_REQUIRED"
        elif unresolved_a:
            rec = "TARGETED_REMEDIATION_VERIFIED_WITH_RESIDUAL_LIMITATIONS; RESEARCHER_ADJUDICATION_REQUIRED for "
            rec += f"{len(unresolved_a)} unresolved residual case(s)"
        else:
            rec = "TARGETED_REMEDIATION_VERIFIED_WITH_RESIDUAL_LIMITATIONS"
        out[f"{subj}@{corpus}"] = {
            "previous_flag": "SEMANTIC_REVIEW_REQUIRED (G5)",
            "recommendation": rec,
            "operational_eligibility_status_changed": False,
            "basis": {
                "residual_candidates": len(ga),
                "residual_confirmed_omissions": sum(1 for r in ga if r["decision"] == "CONFIRMED_OMISSION"),
                "residual_applied": sum(1 for r in ga if r["approved_for_correction"]) if promoted else 0,
                "residual_unresolved": len(unresolved_a),
                "sampled_corrections_upheld": f"{gb['supported']}/{gb['n']}",
                "calibration_gate": cal["calibration_gate"],
                "control_failures": sum(v["failures"] for v in cal["by_kind"].values()),
                "methodological_warnings": warn,
            },
            "limitations": [
                "reviewer is the same model (Sonnet) as the G5.1-R reviewer: Group-B agreement measures same-model "
                "consistency, not independent cross-model or human validation",
                "residual discovery used one spaCy-sm morphological heuristic; prompts that neither the G5/G5.1-R "
                "regex nor this heuristic retrieve were never reviewed, so corpus-wide omission rates are unknown",
                "controls were constructed by the executing agent and are not human-validated ground truth",
                "Group-B agreement estimates agreement within the corrected population only",
            ],
        }
    return out
