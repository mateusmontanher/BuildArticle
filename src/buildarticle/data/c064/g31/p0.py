"""P0: verify the immutable baseline and snapshot protected checksums *before* any G3.1 modification."""

import json
from typing import Any

from buildarticle.data.c064.g31 import common as c


def verify_baseline() -> dict[str, Any]:
    checks: dict[str, Any] = {}
    manifest = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    checks["taxonomy_v2_sha256"] = (manifest["taxonomy_sha256"], c.V2_SHA256)
    checks["taxonomy_v2_migration_sha256"] = (
        manifest["taxonomy_migration_sha256"],
        c.V2_MIGRATION_SHA256,
    )
    checks["taxonomy_v2_subject_count"] = (manifest["subject_count"], 38)
    proto = json.loads((c.G3_CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    checks["g3_protocol_sha256"] = (proto["classification_protocol_sha256"], c.G3_PROTOCOL_SHA256)
    checks["g3_bundle_sha256"] = (
        c.sha256_bytes((c.REPORTS / "m1_1_c064_G3_FINAL_VALIDATION_BUNDLE.zip").read_bytes()),
        c.G3_BUNDLE_SHA256,
    )
    g1 = json.loads(
        (c.ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    checks["g1_semantic_fingerprint"] = (g1["semantic_fingerprint"]["value"], c.G1_FINGERPRINT)
    fresh = json.loads((c.G3_OUT / "fresh/fresh_sample_meta.json").read_text(encoding="utf-8"))
    checks["g3_fresh_manifest_sha256"] = (fresh["fresh_manifest_sha256"], c.G3_FRESH_FINGERPRINT)
    out = {
        k: {"observed": v[0], "expected": v[1], "match": v[0] == v[1]} for k, v in checks.items()
    }
    return out


def snapshot() -> dict[str, Any]:
    snap = c.OUT / "protected_before.json"
    if snap.exists():
        raise FileExistsError(f"{snap} exists; the pre-modification snapshot is write-once")
    digests = c.protected_digests()
    c.write_text(snap, json.dumps(digests, indent=1, sort_keys=True) + "\n")
    c.log_event("p0_protected_snapshot", files=len(digests))
    return {"files": len(digests)}


if __name__ == "__main__":
    res = verify_baseline()
    print(json.dumps(res, indent=1))
    if not all(v["match"] for v in res.values()):
        raise SystemExit("baseline mismatch")
    print(snapshot())
    c.write_json(c.OUT / "baseline_verification.json", res)
