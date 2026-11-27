"""Write the PROPOSED revised G6.6 production protocol (hybrid policy) and its fingerprint.

Not an authorization: dispatch still requires data/manifests/c064_g66_execution_authorization.json
created by the researcher. The fingerprint is sha256 of the canonical JSON of ``protocol``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/manifests/c064_g66_production_protocol_v2_proposed.json"
A = json.loads((ROOT / "data/reports/c064_g66_optimistic_correct.json").read_text("utf-8"))
B = json.loads((ROOT / "data/reports/c064_g66_jev_micropilot.json").read_text("utf-8"))


def main() -> None:
    a4 = A["a4_population_dry_run"]
    protocol = {
        "name": "G6.6 production attribution, hybrid optimistic-correct policy",
        "version": "g6.6-production-protocol-v2-PROPOSED",
        "population": "full_training_hybrid_v1 (project-train students only; 1,815)",
        "attribution_policy": A["policy_version"],
        "route_table_sha256": a4["restricted_route_table_sha256"],
        "routes": {
            "fully_correct_with_candidates": "deterministic y=0, provenance "
            "OPTIMISTIC_DETERMINISTIC_CORRECT, raw semantic context and caveats preserved; "
            "no external call",
            "erroneous_with_candidates": "semantic classifier, ABSTAIN projection "
            "(ABSTAIN_PARTIAL sensitivity); 385 pilot outputs reused",
            "no_candidates": "event preserved, no subject observation",
            "invalid_or_unbuildable": "quarantined, nothing inferred",
        },
        "external_classifications": a4["reconciliation"]["error_remaining"],
        "eliminated_classifications": a4["reconciliation"]["eliminated"],
        "recommended_classifier": {
            "model": "claude-haiku-5-5",
            "channel": "Anthropic Message Batches API (requires API credential and an "
            "amended channel; not yet authorized)",
            "prompt": "g6.3-haiku-attribution-prompt-v1 (task.md V3.1), contract "
            "g6-attribution-output-v1, fabrication filter v2, 1 retry then quarantine",
            "bridge_validation": "~40 already adjudicated audit patterns via the API channel "
            "before the full batch; compare with pilot Haiku outputs and AI reference",
        },
        "rejected_alternative": {
            "classifier": "Jev specialized contract g6.6-jev-specialized-evidence-v1",
            "micropilot_eval_fingerprint": B.get("protocol"),
            "verdict": "UNFAVORABLE under frozen screening criteria (error F1/recall -5.71 pp "
            "vs Haiku); BLK-1 downstream-use reservation remains open",
        },
        "spend_cap_usd_proposed": 30.0,
        "halts": [
            "budget reservation would exceed the cap",
            "schema/contract violations > 20% after >= 30 requests",
            "technical failures > 20% after >= 30 requests",
            "model identity mismatch",
            "any payload failing minimization",
            "any fully correct pattern reaching the classifier scope",
        ],
        "outputs": "experimental semantic records with provenance; promotion to training "
        "labels requires the researcher's downstream-use confirmation (G6.7)",
    }
    fingerprint = hashlib.sha256(
        json.dumps(protocol, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    doc = {"status": "PROPOSED_NOT_AUTHORIZED", "fingerprint": fingerprint, "protocol": protocol}
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(fingerprint)


if __name__ == "__main__":
    main()
