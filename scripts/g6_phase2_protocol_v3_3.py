"""Derive protocol V3.3: implementation details of the V2 adjudication on the plan route.

Researcher decision (2026-11-26): Opus 5.5 LOW through the subscription; the Anthropic API only
as a fallback if the weekly quota is exhausted (a dollar cap must be confirmed first). This
version records how the preregistered two-stage blinded procedure is executed; the scientific
content (segments, effort rules, escalation reasons and cap, quota rule) is unchanged from V2.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
V32 = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_2_execution.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_3_execution.json"
V32_FINGERPRINT = "a3770ca4cd72c4fe697f353fc88dfb0064656f1142de0b1713cae6662d28e4f9"


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v32 = json.loads(V32.read_text(encoding="utf-8"))
    if v32["fingerprint"] != V32_FINGERPRINT or canonical_fp(v32["protocol"]) != V32_FINGERPRINT:
        raise SystemExit("v3.2 protocol changed: refusing to derive v3.3")
    p: dict[str, Any] = copy.deepcopy(v32["protocol"])
    p["protocol_id"] = "g6.3-pilot-protocol-v3.3-execution"
    p["supersedes_adjudication_implementation"] = {"fingerprint": V32_FINGERPRINT}
    p["independent_review"]["implementation_v3_3"] = {
        "route": "PLAN: native Agent tool, subagent_type general-purpose, model=opus, effort=low "
        "(medium for escalated units, re-run from stage 1 in a fresh conversation); stage 2 is "
        "sent with SendMessage to the same agent (same conversation); API fallback only after "
        "weekly-quota exhaustion and a researcher-confirmed dollar cap",
        "stage1_schema": "g6-adjudication-stage1-v1: per subject assessability, state, positions; "
        "escalate + one of the 4 preregistered reasons; note <=200 chars",
        "stage2_schema": "g6-adjudication-stage2-v1: per subject and output one rating from "
        "SUPPORTED, UNSUPPORTED_ATTRIBUTION, UNSUPPORTED_CORRECTNESS, "
        "MISSED_SUPPORTED_ATTRIBUTION, INCORRECT_CROSS_LANGUAGE_PROJECTION, "
        "UNRECOGNIZED_AMBIGUITY, OTHER_UNSUPPORTED",
        "blinding": "A/B order by SHA-256(seed|adj-ab|unit) parity; only structured fields are "
        "shown (assessability, state, evidence kind, positions, event flags); free text is "
        "withheld because Jev's synthetic strings would reveal the provider",
        "fabricated_explanation": "NOT rated by the adjudicator under this blinding; measured "
        "for Haiku only by the contract filter and the human-review subset (limitation)",
        "segments_realized": {"S-CAL": 20, "S-RETEST": 5, "S-AUD-P": 240, "S-AUD-D": 42,
                              "S-S0": "deferred until the S0 reconciliation selects the rows"},
        "identity": "model id read from the harness transcript (must start with claude-opus)",
    }
    out = {"fingerprint": canonical_fp(p), "protocol": p}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["fingerprint"])


if __name__ == "__main__":
    main()
