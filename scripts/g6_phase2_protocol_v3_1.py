"""Derive protocol V3.1: the development-stage refinement of the fabrication filter.

Allowed by the preregistered development/audit rule (refinements only from development
results, new fingerprint, earlier results preserved). Development under V3 (35 Haiku outputs,
ledger ``restricted/g63/ledger.sqlite3``) showed 6 rejections as ``fabricated_submission``, all
explicit statements that the production is unknown ("does not identify what the learner
actually produced"). Filter v2 exempts matches in a negated clause; all 35 V3 outputs are valid
under it. Nothing else changes; V3 stays on disk unchanged.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6.contract import FABRICATION_FILTER_VERSION

ROOT = Path(__file__).resolve().parents[1]
V3 = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_execution.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_1_execution.json"
V3_FINGERPRINT = "e754b3b41a36e8f2d9fef551dc1d59093dad2d073677b4e8fdb3651da7229f39"


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v3 = json.loads(V3.read_text(encoding="utf-8"))
    if v3["fingerprint"] != V3_FINGERPRINT or canonical_fp(v3["protocol"]) != V3_FINGERPRINT:
        raise SystemExit("v3 protocol changed: refusing to derive v3.1")
    p: dict[str, Any] = copy.deepcopy(v3["protocol"])
    p["protocol_id"] = "g6.3-pilot-protocol-v3.1-execution"
    p["supersedes_execution"] = {
        "protocol_id": "g6.3-pilot-protocol-v3-execution", "fingerprint": V3_FINGERPRINT,
        "sample": "frozen sample of V3 reused unchanged (sample fingerprint e6fe41b4...)",
        "v3_ledger": "restricted/g63/ledger.sqlite3, closed: 35 development requests "
        "(29 success, 6 fabricated_submission false positives), 20 reservations never "
        "dispatched; preserved as the development evidence for this refinement",
    }
    p["development_refinements"] = [{
        "id": "DR-1",
        "component": "contract.validate_output fabrication filter",
        "from": "g6-fabrication-filter-v1",
        "to": FABRICATION_FILTER_VERSION,
        "evidence": "6/35 V3 development outputs rejected; every match was a negated statement "
        "of unobservability; 35/35 valid under v2",
        "guard": "a match outside a negated clause is still rejected (tests cover 'the student "
        "did not write X' and negation in a previous sentence)",
        "audit_data_used": False,
    }]
    out = {"fingerprint": canonical_fp(p), "protocol": p}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["fingerprint"])


if __name__ == "__main__":
    main()
