"""Freeze the C1 contract: verify historical fingerprints and write the C1 manifest.

Reads only manifests, reports, code and file digests (no outcome rows, no feature values). Every
historical fingerprint must match its recorded value or the script stops without writing.

Usage:
    .venv\\Scripts\\python.exe -B scripts/c1_freeze_contract.py data/manifests/c1_contract_v1.json
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from buildarticle.config import DEFAULT_CONFIG_PATH, load_config
from buildarticle.data.c064.g6.store import STORE, STORE_FINGERPRINT
from buildarticle.data.c064.g52r import partition
from buildarticle.data.c1.contract import (
    CONTRACT_VERSION,
    P_FEATURES,
    REMOVED_FEATURES,
    contract_document,
    contract_fingerprint,
)

# Historical fingerprints recorded by the C1 audit (section 2) and C1.1; verified, never changed.
# The C1-R audit script is the typed revision (a56a9f3 was a82307a9...); its output JSON is
# byte-identical (78b37e11...), which this table also pins.
_HISTORICAL_PAIRS: tuple[tuple[str, str], ...] = (
    (
        "data/manifests/split-v1.csv",
        "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db",
    ),
    (
        "data/manifests/c064_g1_selection_manifest.json",
        "8a6057825d4f3c2c0da9f445918ff22fca6de6cdf7607d856a785e4e866fff87",
    ),
    (
        "data/manifests/c064_g5_subject_eligibility_manifest.json",
        "9189170e4dbab266de8314d8e9f4fd3a286a31ab821d65ae91889e53dd37bfde",
    ),
    (
        "data/manifests/c064_g52r_partition_protocol_v1.json",
        "5ef81adb89638a534374d568fe6b7796fad3a3566464dd2fa4c4357ae95ca056",
    ),
    (
        "data/manifests/c064_g52r_partition_and_eligibility_manifest.json",
        "c1260605e31c663842e2af869dae41d519fb8c2872c7854bb21d1cf3fa87b18b",
    ),
    (
        "data/manifests/c064_g6_phase1_closure_manifest.json",
        "6a9834575aaf8f808efd8f68ba37350df41366be9648b263209709d3f17a26c1",
    ),
    (
        "data/manifests/c064_g67_manifest.json",
        "7ba9d1209f06c9b8ffd36287fd3ae34849e4df2c11c3a8a55f62c8523dc21815",
    ),
    (
        "data/manifests/c064_g68_closure_manifest.json",
        "1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45",
    ),
    (
        "data/manifests/c064_g7_eligibility_policy_v1.json",
        "f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e",
    ),
    (
        "data/manifests/c064_g7_researcher_approval_v1.json",
        "949e2195a5e2606999d03b4a95b699bd3c14098dad73715f79771df2f2b5cb1a",
    ),
    (
        "data/manifests/c064_g7_mask_train_primary_v1.json",
        "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb",
    ),
    (
        "data/processed/m1_1_c1_1/restricted/negative_duration_overlay.csv",
        "7e630705548089422cf14cb472b366b89854b7eae534c66407007523ab7af7a6",
    ),
    (
        "data/processed/m1_1_c1_1/restricted/manifest.json",
        "1458e3d240418cec115c08dd18103b2fdedf872893755d8ebe7700f9ecb38ae1",
    ),
    (
        "data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz",
        "d35feb2f5b94b91b595c98e3bfdc9f88ab208d1ea2cd37d7331beb87ee031ba8",
    ),
    (
        "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3",
        "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df",
    ),
    (
        "data/reports/c1_r_availability_audit_20261129.json",
        "78b37e114e57bec5162cf9020679fef27e6b7a340b2f71e95989b0ca2095ba26",
    ),
    (
        "scripts/c1_r_availability_audit.py",
        "3285185066bbe0fa10756f1a5b8f51a454d0e92cc6b734c7726a3943ccd31959",
    ),
)
HISTORICAL: dict[str, str] = dict(_HISTORICAL_PAIRS)
MEMBERSHIP_SHA = "84f383e59b2d8b5ae7ecd472a18a00a31a4061d80e44af78eddcaac123280b90"
TOKEN_STORE_SHA = "6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938"
PREVIOUS_CONFIG_HASH = "4af1afe3b4c36d371f5dd880ce875c7fe5dacda54509c400a988f9a0004fc668"
C1R_JSON = Path("data/reports/c1_r_availability_audit_20261129.json")

# C1 evidence and closure documents bound to this freeze (hashed as they stand now).
EVIDENCE = (
    "data/reports/c1_temporal_observation_contract_audit_20261129.md",
    "data/reports/c1_1_investigacao_contratual_20261129.md",
    "data/reports/c1_1_fronteiras_r_20261129.md",
    "data/reports/c1_1_v_alternancia_20261129.md",
    "data/reports/c1_r_availability_audit_20261129.md",
    "data/reports/c1_final_closure_approval_20261129.md",
    "docs/adr/ADR-0023-c1-p-feature-vector-without-r.md",
    "src/buildarticle/data/c1/contract.py",
    "configs/default.toml",
)


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    out = Path(sys.argv[1])
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    observed = {name: digest(Path(name)) for name in HISTORICAL}
    bad = {name: sha for name, sha in observed.items() if sha != HISTORICAL[name]}
    if bad:
        raise SystemExit(f"historical fingerprint mismatch: {bad}")
    if digest(partition.RESTRICTED_TABLE) != MEMBERSHIP_SHA:
        raise SystemExit("Policy B membership fingerprint mismatch")
    if not STORE.exists() or STORE_FINGERPRINT != TOKEN_STORE_SHA:
        raise SystemExit("G6 token store record mismatch")
    config = load_config()
    if tuple(config.locked.p_features.vector) != P_FEATURES:
        raise SystemExit("config P vector differs from the contract")
    audit = json.loads(C1R_JSON.read_text("utf-8"))
    a0 = audit["A0_approved_rule"]["global"]
    if (a0["total"], a0["available"], a0["R_COMPUTABLE"]) != (1291189, 0, 0):
        raise SystemExit("C1-R evidence does not support the removal of R")
    manifest = {
        "schema": "c1-closure-manifest-v1",
        "status": "C1_COMPLETE",
        "contract_version": CONTRACT_VERSION,
        "contract_fingerprint": contract_fingerprint(),
        "contract": contract_document(),
        "p_features": list(P_FEATURES),
        "removed_features": list(REMOVED_FEATURES),
        "config": {
            "path": DEFAULT_CONFIG_PATH.relative_to(Path.cwd()).as_posix(),
            "config_hash": config.config_hash(),
            "previous_config_hash": PREVIOUS_CONFIG_HASH,
            "note": "split-v1 records the previous whole-config hash; split validation reports "
            "the designed CONFIG_HASH warning, split parameters (PARAMS) are unchanged",
        },
        "c1_r_evidence": {
            "positions": a0["total"],
            "r_available_under_approved_rule": a0["available"],
            "ceiling_h1_available_pct": audit["counterfactual_ceilings"][
                "H1_lesson_sessions|exposure_identified"
            ]["global"]["available_pct"],
            "ceiling_h2_available_pct": audit["counterfactual_ceilings"][
                "H2_lesson_sessions_visibly_complete|exposure_identified"
            ]["global"]["available_pct"],
        },
        "historical_fingerprints_verified": dict(sorted(observed.items())),
        "policy_b_membership_gzip_sha256": MEMBERSHIP_SHA,
        "g6_token_store_logical_sha256": STORE_FINGERPRINT,
        "evidence_sha256": {name: digest(Path(name)) for name in EVIDENCE},
        "scope_limits": [
            "no feature values computed on real histories",
            "no feature dataset materialized",
            "no model trained",
            "no project validation/test observation accessed",
            "G6/G7 outputs and historical fingerprints unchanged",
        ],
        "c2_authorization": "C1 closure is a prerequisite; C2 starts only on explicit "
        "researcher authorization",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "manifest": str(out),
                "sha256": digest(out),
                "contract_fingerprint": manifest["contract_fingerprint"],
                "config_hash": config.config_hash(),
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
