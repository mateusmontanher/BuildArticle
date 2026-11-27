"""Derive protocol V3.4: single-message sequential stages (transcript-verified order).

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
V32 = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_3_execution.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_4_execution.json"
V32_FINGERPRINT = "8cef873870e6b947419b2101771a40ae1806da75db6c580cceb7ba04e78d2965"


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v32 = json.loads(V32.read_text(encoding="utf-8"))
    if v32["fingerprint"] != V32_FINGERPRINT or canonical_fp(v32["protocol"]) != V32_FINGERPRINT:
        raise SystemExit("v3.2 protocol changed: refusing to derive v3.4")
    p: dict[str, Any] = copy.deepcopy(v32["protocol"])
    p["protocol_id"] = "g6.3-pilot-protocol-v3.4-execution"
    impl = p["independent_review"]["implementation_v3_3"]
    impl["route"] = impl["route"].replace(
        "stage 2 is sent with SendMessage to the same agent (same conversation)",
        "from S-RETEST onwards both stages are given in ONE message to the same agent: stage 1 "
        "must be written before stage2.md is read and never modified afterwards; the order "
        "is verified from the harness transcript (violation = invalid unit); S-CAL (20 units) "
        "ran under V3.3 with stage 2 sent by SendMessage",
    )
    impl["no_subject_units"] = (
        "audit units whose payload has no candidate subject have no subject decision to rate; "
        "they are recorded as no_subjects without a model call (event flags are not part of "
        "the stage-2 ratings)"
    )
    p["supersedes_adjudication_implementation"] = {"fingerprint": V32_FINGERPRINT}
    out = {"fingerprint": canonical_fp(p), "protocol": p}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["fingerprint"])


if __name__ == "__main__":
    main()
