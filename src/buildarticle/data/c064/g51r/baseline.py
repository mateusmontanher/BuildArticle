"""Phase 0 — read-only preflight: inventory reconciliation, annotation fingerprints, protected digests, snapshot.

Nothing here writes to the production store. The snapshot is a consistent SQLite ``backup`` copy taken once (refused if
it already exists with different content) so the pre-remediation effective state stays recoverable byte for byte.
"""

import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import baseline as g5b
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g5.dataset import Data
from buildarticle.data.c064.g51r import common as c
from buildarticle.data.c064.scale import common as sc


def subject_set_fingerprint(ann: access.Annotations) -> str:
    """Fingerprint of the effective subject sets (status + sorted subject IDs per prompt key)."""
    return c.fp([[k, ann.status[k], sorted(ann.subjects[k])] for k in sorted(ann.subjects)])


def record_fingerprints(phase: str, store: Path = c.STORE) -> dict[str, str]:
    """prompt_key -> output fingerprint of the effective (cache) record of every VALIDATED primary unit."""
    with access.connect_ro(store) as cx:
        rows = cx.execute(
            "SELECT u.prompt_key, k.output_fingerprint FROM units u JOIN cache k ON k.cache_key = u.cache_key "
            "WHERE u.phase = ? AND u.pass_kind = 'primary' AND u.status = 'VALIDATED' ORDER BY u.prompt_key",
            (phase,),
        ).fetchall()
    return {pk: f for pk, f in rows}


def annotation_state(store: Path = c.STORE) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with access.connect_ro(store) as cx:
        for ph in ("A1", "A2"):
            ann = access.effective_annotations(ph, cx)
            out[ph] = {
                "prompts": len(ann.subjects),
                "subject_set_fingerprint": subject_set_fingerprint(ann),
                "record_fingerprint": c.fp(sorted(record_fingerprints(ph, store).items())),
            }
        out["record_revisions"] = cx.execute("SELECT count(*) FROM record_revisions").fetchone()[0]
    return out


def protected_files() -> list[Path]:
    """Historical artefacts G5.1-R must never modify (G1..G5 outputs, bundles, manifests, frozen taxonomy)."""
    files = list(sc.protected_paths())
    for sub in ("data/processed/m1_1_c064_g5", "src/buildarticle/data/c064/g5", "src/buildarticle/data/c064/scale"):
        d = c.ROOT / sub
        files += [p for p in sorted(d.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    files += sorted((c.ROOT / "data/manifests").glob("c064_*.json"))
    files += [
        c.ROOT / "data/reports" / n
        for n in (
            "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE.zip",
            "m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip",
            "m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip",
        )
    ]
    files += [g5c.G1_OUT / g5c.SLAM_TRAIN_EVENTS, g5c.G1_OUT / g5c.STAPLE_BANK]
    return sorted({p for p in files if p.is_file() and c.OUT not in p.parents and p != c.MANIFEST})


def protected_digests() -> dict[str, str]:
    return {str(p.relative_to(c.ROOT)).replace("\\", "/"): c.sha256_file(p) for p in protected_files()}


def snapshot(store: Path = c.STORE, dest: Path = c.SNAPSHOT) -> dict[str, Any]:
    """Consistent copy of the production store, taken once; an existing snapshot is verified, never replaced."""
    if dest.exists():
        return {"path": str(dest.relative_to(c.ROOT)), "sha256": c.sha256_file(dest), "created": False}
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect("file:" + str(store).replace("\\", "/") + "?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return {"path": str(dest.relative_to(c.ROOT)), "sha256": c.sha256_file(dest), "created": True}


def run(d: Data) -> dict[str, Any]:
    inv = g5b.inventory(d)
    fps = g5b.fingerprints()
    state = annotation_state()
    # The task's reported baseline table (treated as expectations, verified independently here).
    reported = {
        "SLAM_A1": {"unique_prompts": 5098, "canonical_items": 9581, "none_prompts": 55, "training_events": 535638,
                    "training_students": 1815},
        "STAPLE_A2": {"unique_prompts": 5000, "canonical_items": 5000, "none_prompts": 13},
    }  # fmt: skip
    a1, a2 = inv["actual"]["A1"], inv["actual"]["A2"]
    observed = {
        "SLAM_A1": {"unique_prompts": a1["validated_prompts"], "canonical_items": a1["canonical_exercises"],
                    "none_prompts": a1["valid_none"], "training_events": a1["training_events"],
                    "training_students": a1["training_students"]},
        "STAPLE_A2": {"unique_prompts": a2["validated_prompts"], "canonical_items": a2["canonical_exercises"],
                      "none_prompts": a2["valid_none"]},
    }  # fmt: skip
    table = [
        {"corpus": g, "metric": k, "reported": v, "observed": observed[g][k], "match": observed[g][k] == v}
        for g in reported
        for k, v in reported[g].items()
    ]
    g5_artifacts = {
        str(p.relative_to(c.ROOT)).replace("\\", "/"): c.sha256_file(p)
        for p in sorted(c.G5_RESTRICTED.glob("*.json"))
    }
    checks = {
        "reported_baseline_table_matches": all(r["match"] for r in table),
        "g5_inventory_all_match": inv["all_match"],
        "g5_inventory_checks_all_true": all(inv["checks"].values()),
        "taxonomy_sha256_matches": d.tax.sha256 == c.TAXONOMY_SHA256,
        "store_unchanged_since_g5": fps["production_store_sha256"] == c.G5_STORE_SHA256,
        "g5_bundle_sha256_matches": c.G5_BUNDLE.exists() and c.sha256_file(c.G5_BUNDLE) == c.G5_BUNDLE_SHA256,
        "single_prior_revision_g4_alert1": state["record_revisions"] == 1,
    }
    return {
        "schema": "c064-g51r-baseline-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "reported_vs_observed": table,
        "g5_inventory": {k: inv[k] for k in ("expected", "actual", "matches", "checks", "unit_status_counts")},
        "boundary": g5b.boundary_checks(d),
        "fingerprints": fps,
        "annotation_state": state,
        "g5_restricted_artifact_sha256": g5_artifacts,
        "checks": checks,
        "all_ok": all(checks.values()),
    }
