"""Derive protocol V3.2: the researcher-approved Jev amendment (alias pin with echo check).

Researcher decisions of 2026-11-26 (after Gate B): option B for the Jev model (request the
``jev-latest`` alias and verify the model string echoed by every reply), TypeSafe credit use
approved, automatic recharge reported OFF, query sharing reported OFF (default), no ZDR
setting in the dashboard (default retention accepted). Only the Jev section, the Jev cap and
the provider evidence change; the Haiku arm and everything else are copied from V3.1 (its
ledger, bound to V3.1, continues unchanged).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
V31 = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_1_execution.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_2_execution.json"
V31_FINGERPRINT = "d9ae0ed3fdf1dbcca9014a990f45712d3a096d8ec2765ca0db3970b500dc5b57"
ACCEPTED_ECHOES = ["jev-1.14.0", "jev-latest"]


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v31 = json.loads(V31.read_text(encoding="utf-8"))
    if v31["fingerprint"] != V31_FINGERPRINT or canonical_fp(v31["protocol"]) != V31_FINGERPRINT:
        raise SystemExit("v3.1 protocol changed: refusing to derive v3.2")
    p: dict[str, Any] = copy.deepcopy(v31["protocol"])
    seed = p["sampling"]["seed"]
    p["protocol_id"] = "g6.3-pilot-protocol-v3.2-execution"
    p["supersedes_jev_section"] = {
        "protocol_id": "g6.3-pilot-protocol-v3.1-execution",
        "fingerprint": V31_FINGERPRINT,
        "haiku_arm": "unchanged; continues in the V3.1-bound ledger (ledger_v3_1.sqlite3)",
    }
    jev = p["classifiers"]["jev"]
    jev["model"] = (
        "request model 'jev-latest' (alias; researcher decision 2026-11-26, option B); every "
        f"reply must echo one of {ACCEPTED_ECHOES}; the first echo is recorded and the run "
        "halts if a later reply echoes a different string or any other model"
    )
    jev["request_model"] = "jev-latest"
    jev["accepted_reply_models"] = ACCEPTED_ECHOES
    jev["option_order_salt"] = f"{seed}|jev-option-order-v1"
    jev["identity_limitation"] = (
        "if replies echo only 'jev-latest', the concrete version is not provable per request; "
        "public docs on 2026-11-26 list jev-latest as an alias of jev-1.14.0"
    )
    jev["precondition_check_2026_11_26"]["status"] = (
        "RESOLVED BY AMENDMENT (option B); jev-1.14.0 explicit pin not used"
    )
    budget = p["budget_and_halts"]
    budget["authorized_caps_usd"]["jev_typesafe_credits"] = 1.0
    budget["halts"] = [
        *budget["halts"],
        "Jev reply echoes a model outside accepted_reply_models, or a model "
        "different from the first recorded echo",
    ]
    p["provider_conditions"]["typesafe_researcher_attestation_2026_11_26"] = {
        "query_sharing_for_model_improvement": "OFF (default; only data-use setting)",
        "zero_data_retention": "no dashboard setting; default retention accepted by researcher",
        "automatic_recharge": "OFF",
        "credits_use": "approved; cap US$1",
        "record": "data/manifests/c064_g6_phase2_researcher_attestations.json",
    }
    p["contractual_assessment"]["resolution_2026_11_26"]["BLK-2"] = (
        "RESOLVED BY RESEARCHER ATTESTATION + AMENDMENT: sharing OFF, recharge OFF, default "
        "retention accepted, alias pin with echo check"
    )
    out = {"fingerprint": canonical_fp(p), "protocol": p}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["fingerprint"])


if __name__ == "__main__":
    main()
