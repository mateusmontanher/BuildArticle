"""Write the tracked V0 manifest (aggregates, fingerprints and evidence hashes; no identifiers).

Usage: ``uv run python scripts/v0_freeze_manifest.py REVISION``
Requires the published revision, the reproduction output (``v1_materialize_run2.json``) and the
QA / report / equivalence / attribution evidence files.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.materialize import stored_fingerprints

ROOT = Path(__file__).resolve().parents[1]
RESTRICTED = ROOT / v0.OUTPUT_ROOT
EVIDENCE = (
    "data/reports/v0_independent_qa.json",
    "data/reports/v0_validation_report.json",
    "data/reports/v0_engine_equivalence.json",
    "data/reports/v0_attribution_progress.json",
    "data/manifests/v0_decision_register_v1.json",
    "data/manifests/v0_validation_authorization_v1.json",
    "data/manifests/v0_g66_execution_protocol.json",
    "docs/adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md",
)


def sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def a1_logical(path: Path) -> dict[str, Any]:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        digest = hashlib.sha256()
        rows = db.execute(
            "SELECT u.prompt_key, u.status, k.record FROM units u LEFT JOIN cache k "
            "ON k.cache_key = u.cache_key WHERE u.phase = 'A1' ORDER BY u.prompt_key"
        ).fetchall()
        for row in rows:
            digest.update((json.dumps(list(row), ensure_ascii=False) + "\n").encode())
        status = dict(db.execute("SELECT status, COUNT(*) FROM units GROUP BY 1"))
        attempts = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    finally:
        db.close()
    return {"logical_sha256": digest.hexdigest(), "units": status, "attempts": attempts}


def main(argv: list[str]) -> int:
    revision = argv[0]
    directory = RESTRICTED / revision
    db = sqlite3.connect((directory / v0.INPUTS_DB).resolve().as_uri() + "?mode=ro", uri=True)
    meta = dict(db.execute("SELECT key, value FROM metadata"))
    db.close()
    prints = stored_fingerprints(directory)
    if prints != json.loads(meta["layer_fingerprints"]):
        raise SystemExit("stored layer fingerprints differ from the recomputed ones")
    run2 = json.loads((RESTRICTED / f"{revision}_materialize_run2.json").read_text("utf-8-sig"))
    qa = json.loads((ROOT / "data/reports/v0_independent_qa.json").read_text("utf-8"))
    equivalence = json.loads((ROOT / "data/reports/v0_engine_equivalence.json").read_text("utf-8"))
    attribution = json.loads(
        (ROOT / "data/reports/v0_attribution_progress.json").read_text("utf-8")
    )
    report = json.loads((ROOT / "data/reports/v0_validation_report.json").read_text("utf-8"))
    counts = json.loads(meta["counts"])
    attr_root = RESTRICTED / "attribution"
    reproduced = run2["reproduced_existing_revision"] and run2["fingerprints"] == prints
    complete = (
        meta["status"] == "COMPLETE"
        and qa["status"] == "PASS"
        and equivalence["status"] == "PASS"
        and reproduced
    )
    manifest = {
        "schema": "v0-validation-manifest-v1",
        "status": "V0_COMPLETE" if complete else "V0_INCOMPLETE",
        "revision": revision,
        "store_status": meta["status"],
        "versions": {
            "v0": v0.V0_VERSION,
            "snapshot_contract": v0.SNAPSHOT_CONTRACT_VERSION,
            "evaluation_index": v0.EVALUATION_INDEX_VERSION,
            "feature_contract": v0.FEATURE_CONTRACT_VERSION,
            "horizon_rule_primary": v0.HORIZON_RULE,
            "horizon_rule_sensitivity": v0.HORIZON_RULE_SENSITIVITY,
            "horizon_rule_status": v0.HORIZON_RULE_STATUS,
        },
        "model_features": list(v0.MODEL_FEATURES),
        "logical_fingerprints": prints,
        "reproducibility": {
            "method": "second full construction of the same revision in staging; logical "
            "fingerprints compared with the published stores (nothing rewritten)",
            "reproduced": reproduced,
            "seconds_second_build": run2["seconds"],
        },
        "frozen_parameters": json.loads(json.dumps(report["feature_quality"]["global_prior_check"]))
        | {
            "t_fill": v0.T_FILL,
            "v_fill": v0.V_FILL,
            "m": v0.DEFAULT_M,
            "h": v0.DEFAULT_H,
            "negative_duration_fill": v0.NEGATIVE_DURATION_FILL,
        },  # fmt: skip
        "pinned_inputs_sha256": json.loads(meta["pinned_inputs"]),
        "training_baseline": {
            "c2_commit": v0.C2_COMMIT,
            "c2_logical": v0.C2_LOGICAL,
            "g67_logical_sha256": v0.G67_LOGICAL_SHA256,
            "p30_policy_fingerprint": v0.P30_POLICY_FINGERPRINT,
            "split_sha256": v0.SPLIT_SHA256,
            "engine_equivalence_rows": equivalence["feature_rows_compared"],
        },
        "population": {
            k: report["population"][k]
            for k in (
                "students",
                "attempts",
                "causal_batches",
                "p30_subjects",
                "observations_event_subject",
                "p30_confirmed_exposures",
                "p30_supervised_outcomes",
                "p30_correct_y0",
                "p30_error_y1",
                "p30_exposure_only",
                "student_subject_histories",
                "histories_with_supervised_rows",
                "histories_exposure_only",
                "routes",
                "duration_status",
            )
        },  # fmt: skip
        "snapshots": {
            "input_snapshots": counts["input_snapshots"],
            "h1_targets": counts.get("target:H1_ELIGIBLE", 0),
            "no_primary_outcome": counts.get("target:NO_PRIMARY_OUTCOME", 0),
            "attribution_pending": counts.get("target:ATTRIBUTION_PENDING", 0),
        },
        "attribution": {
            "sources": json.loads(meta["attribution_sources"]),
            "a1_v0_store": a1_logical(attr_root / "a1/store.sqlite"),
            "g66_v0_ledger_sha256": sha(attr_root / "g66/ledger_production.sqlite3"),
            "g66_v0_patterns_sha256": sha(attr_root / "g66/patterns.pkl"),
            "g66_v0_selection_sha256": sha(attr_root / "g66/selection.json"),
            "g66_progress": {
                k: attribution[k]
                for k in (
                    "validated",
                    "quarantined",
                    "pending",
                    "batches_ingested",
                    "observed_models",
                    "api_spend_usd",
                    "canary",
                )
            },  # fmt: skip
            "namespace": "data/processed/m2_validation/restricted/attribution (never a "
            "training cache)",
        },
        "qa": {"status": qa["status"], "passed": qa["passed"], "total": qa["total"]},
        "evidence_sha256": {p: sha(ROOT / p) for p in EVIDENCE},
        "isolation": {
            "project_test": "no PROJECT_TEST attempt decoded or stored; G1 test index never "
            "opened; QA: 0 test students in input/evaluation stores",
            "project_train": "frozen G6.7/C2 artifacts read-only; physical and logical "
            "fingerprints re-verified by QA; nothing promoted",
        },
        "authorizations": {
            "local_processing": "AUTHORIZED (D0)",
            "external_attribution": "AUTHORIZED_CONDITIONAL (D1), executed at USD 0",
            "training_of_P": v0.TRAINING_AUTHORIZATION,
            "haiku_labels_for_training_blk1": "UNRESOLVED",
        },
    }
    out = ROOT / v0.V0_MANIFEST
    out.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps({"status": manifest["status"], "integrated": prints["integrated_v0"]}))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
