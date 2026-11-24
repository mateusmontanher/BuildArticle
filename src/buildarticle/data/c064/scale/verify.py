"""P0: verify the immutable baseline (G1 fingerprint, taxonomy v2.1, G3.1 protocol, validation manifest, bundle)."""

import json
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import common as c

FRAME_FILES = {
    "taxonomy_shared_taxonomy": "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json",
    "taxonomy_manifest": "data/taxonomy/c064-shared-es-en-v2.1/taxonomy_manifest.json",
    "g31_protocol": "configs/c064/g31/classification_protocol.json",
    "g31_output_schema": "configs/c064/g31/output_schema.json",
    "g31_prompt": "configs/c064/g31/source_only_prompt.txt",
    "g31_cache_contract": "configs/c064/g31/cache_contract.json",
}


def load_taxonomy() -> dict[str, Any]:
    return t21.load_frozen()


def baseline() -> dict[str, Any]:
    """Return the verification record; every check is a boolean computed from the actual files."""
    g1 = json.loads(
        (c.ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    tax = load_taxonomy()
    manifest = json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    proto = json.loads((c.G31_CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    vman = json.loads(
        (c.ROOT / "data/manifests/c064_g31_validation_manifest.json").read_text(encoding="utf-8")
    )
    bundle = c.REPORTS / "m1_1_c064_G3_1_FINAL_CLOSURE_BUNDLE.zip"
    subjects = tx.all_subjects(tax)
    vfp = vman["fingerprints"]["validation_manifest_sha256"]
    checks = {
        "g1_fingerprint": g1["semantic_fingerprint"]["value"] == c.G1_FINGERPRINT,
        "taxonomy_version": tax["taxonomy_version"] == c.V21_VERSION,
        "taxonomy_sha256_computed": tx.taxonomy_sha256(tax) == c.V21_SHA256,
        "taxonomy_sha256_manifest": manifest["taxonomy_sha256"] == c.V21_SHA256,
        "subjects_38": len(subjects) == 38,
        "g31_protocol_sha256_declared": proto["classification_protocol_sha256"]
        == c.G31_PROTOCOL_SHA256,
        "validation_manifest_fingerprint": vfp == c.G31_VALIDATION_MANIFEST_FP,
        "g31_bundle_sha256": c.sha256_bytes(bundle.read_bytes()) == c.G31_BUNDLE_SHA256,
    }
    return {
        "checks": checks,
        "all_ok": all(checks.values()),
        "frame_file_digests": {
            k: c.sha256_lf_file(c.ROOT / v) for k, v in sorted(FRAME_FILES.items())
        },
        "validation_manifest_fingerprint_found": vfp,
        "g1_fingerprint_found": g1["semantic_fingerprint"]["value"],
        "taxonomy_sha256_found": manifest["taxonomy_sha256"],
        "subject_count": len(subjects),
    }


if __name__ == "__main__":
    print(json.dumps(baseline(), indent=1))
