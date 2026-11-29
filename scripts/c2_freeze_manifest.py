"""Write the aggregate C2 dataset manifest (no identifiers) after QA and reproducibility pass.

.venv\\Scripts\\python.exe -B scripts/c2_freeze_manifest.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from buildarticle.data.c2 import contract as c2
from buildarticle.data.c2.store import C2Store

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/manifests/c2_dataset_manifest_v1.json"
REPORTS = {
    "data/reports/c2_independent_qa.json": "PASS",
    "data/reports/c2_reproducibility.json": "PASS",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    for rel, expected in REPORTS.items():
        if json.loads((ROOT / rel).read_text("utf-8"))["result"] != expected:
            raise SystemExit(f"{rel} is not {expected}")
    with C2Store(verify=True) as store:
        meta = store.meta
        db = store.db
        pre = {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM preprocessing")}
        rows, errors = db.execute("SELECT COUNT(*), SUM(y) FROM model_y y").fetchone()
        pairs = db.execute(
            "SELECT COUNT(*), SUM(n_rows > 0), SUM(n_rows), SUM(n_exposures) FROM pair_manifest"
        ).fetchone()
        students = db.execute("SELECT COUNT(DISTINCT student_id) FROM model_rows").fetchone()[0]
        subjects = db.execute("SELECT COUNT(DISTINCT subject_id) FROM model_rows").fetchone()[0]
        imputed = db.execute(
            "SELECT SUM(v_imputed), SUM(t_imputed) FROM model_imputation"
        ).fetchone()
        pair_digest = hashlib.sha256()
        for (h,) in db.execute(
            "SELECT logical_sha256 FROM pair_manifest ORDER BY student_id, subject_id"
        ):
            pair_digest.update((h + "\n").encode())
        priors = db.execute(
            "SELECT MIN(prior_loso), MAX(prior_loso), COUNT(*) FROM student_prior"
        ).fetchone()
    manifest = {
        "schema": "c2-dataset-manifest-v1",
        "status": "C2_COMPLETE",
        "c2_version": c2.C2_VERSION,
        "feature_contract_version": c2.FEATURE_CONTRACT_VERSION,
        "c1_contract_fingerprint": c2.C1_CONTRACT_FINGERPRINT,
        "model_features": list(c2.MODEL_FEATURES),
        "target": "y (1 = error, 0 = correct), stored in model_y, never in X",
        "store": {
            "path": c2.OUTPUT_DB,
            "access": c2.ACCESS_REGIME,
            "git": "ignored (restricted local data)",
            "logical_sha256": meta["logical_sha256"],
            "factual_logical_sha256": meta["factual_logical_sha256"],
            "model_logical_sha256": meta["model_logical_sha256"],
            "source_fingerprint": meta["source_fingerprint"],
        },
        "inputs": json.loads(meta["pinned_inputs"]),
        "g67_logical_sha256": meta["g67_logical_sha256"],
        "p30_policy_fingerprint": meta["p30_policy_fingerprint"],
        "counts": json.loads(meta["counts"]),
        "dataset": {
            "students": students,
            "subjects": subjects,
            "student_subject_histories": pairs[0],
            "student_subject_datasets_with_rows": pairs[1],
            "supervised_rows": rows,
            "rows_in_pair_datasets": pairs[2],
            "errors_y1": errors,
            "correct_y0": rows - errors,
            "p30_exposures": pairs[3],
            "v_imputed_rows": imputed[0],
            "t_imputed_rows": imputed[1],
            "pair_manifest_chain_sha256": pair_digest.hexdigest(),
        },
        "preprocessing": pre,
        "student_prior_loso": {"min": priors[0], "max": priors[1], "students": priors[2]},
        "decisions_sha256": sha(ROOT / "data/manifests/c2_residual_decisions_v1.json"),
        "evidence_sha256": {rel: sha(ROOT / rel) for rel in REPORTS},
        "training_authorization": c2.TRAINING_AUTHORIZATION,
        "scope_limits": [
            "no model trained, calibrated, scaled or evaluated",
            "no PROJECT_VALIDATION/PROJECT_TEST record accessed",
            "no external inference or transmission",
            "G1-G7 and C1 artifacts unchanged",
        ],
    }
    OUT.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(OUT.name, sha(OUT))


if __name__ == "__main__":
    main()
