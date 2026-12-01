"""Create the FSE-2 paid-replay addendum manifest (financial execution fields only).

    python scripts/fse_replay_addendum.py --base <FSE0_FREEZE.json> --base-sha256 HEX --out <ADDENDUM.json>

The generation freeze (FSE0_FREEZE.json) left ``replay_contract.paid.reservation_usd`` as
``NOT_SELECTED`` and ``billing_upper_bounds`` as ``NOT_VERIFIED`` (decision D-30 deferred them).
This script copies the base manifest unchanged and fills ONLY those two fields with per-route
per-request upper bounds derived from the published route limits and tariffs recorded in
``configs/fse/providers_v1.json`` and ``docs/fse/execution_reports/FSE0_3_public_preflight.md``.
Window, anchors, artifact hashes, trajectory bindings, budget caps and the authorization
fingerprint are not changed. The addendum must be written before any trajectory is sealed and
before any replay output exists; it refuses to overwrite an existing file.

Bounds are conservative upper bounds for ledger reservations, not invoices.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

JEV_BOUND = {
    "verified": True,
    "input_tokens_max": 64000,
    "output_tokens_max": 0,
    "input_usd_per_million": "0.042",
    "output_usd_per_million": "0",
    "fees_upper_usd": "0",
    "evidence": (
        "TypeSafe docs (https://docs.typesafe.ai/models, consulted 2026-11-30, recorded in "
        "docs/fse/execution_reports/FSE0_3_public_preflight.md lines 11-18 and "
        "configs/fse/providers_v1.json): jev-1.14.0 at POST /v1/systemone accepts at most 64k "
        "tokens per request (state plus all questions); the long-context header is never sent by "
        "the frozen adapter. Input billed at US$42 per billion tokens (US$0.042/M); output "
        "currently free of charge, so output tokens carry no cost. Smoke cross-check: 8,232 input "
        "tokens -> US$0.000345744 estimated (ledger reconciliation reviewed in "
        "docs/fse/reviews/LEDGER_RECONCILIATION_REVIEW.md). No per-request fee is published. "
        "Upper bound per request = 64000 x 0.042 / 1e6 = US$0.002688."
    ),
}

DEEPSEEK_BOUND = {
    "verified": True,
    "input_tokens_max": 1048576,
    "output_tokens_max": 4096,
    "input_usd_per_million": "0.20",
    "output_usd_per_million": "0.60",
    "fees_upper_usd": "0.005",
    "evidence": (
        "OpenRouter model page https://openrouter.ai/deepseek/deepseek-v4.1-flash-1017 and "
        "endpoints API (consulted 2026-11-17/2026-11-30, recorded in configs/fse/providers_v1.json "
        "and FSE0_3_public_preflight.md): endpoint deepinfra/fp8, context 1,048,576 tokens "
        "covering prompt plus completion; list price US$0.20/M input and US$0.60/M output "
        "(current promotional price US$0.098/0.294 is lower, so list price is the conservative "
        "bound). The frozen request sets max_tokens=4096 and reasoning effort none. Smoke "
        "cross-check: 2,211 in / 499 out reported US$0.000363384 = exact promotional tariff. "
        "OpenRouter platform fees apply at credit purchase, not per request; fees_upper_usd "
        "US$0.005 is an extra margin. Upper bound per request = (1048576 x 0.20 + 4096 x 0.60) "
        "/ 1e6 + 0.005 = US$0.2171728."
    ),
}

RESERVATION_USD = {"typesafe_jev": "0.002688", "openrouter_deepseek": "0.22"}


def _upper(rule: dict) -> Decimal:
    return (
        Decimal(rule["input_tokens_max"]) * Decimal(rule["input_usd_per_million"])
        + Decimal(rule["output_tokens_max"]) * Decimal(rule["output_usd_per_million"])
    ) / Decimal(1_000_000) + Decimal(rule["fees_upper_usd"])


def build(base: dict, base_sha256: str) -> dict:
    if base.get("status") != "FROZEN" or base.get("format") != "fse-replay-freeze-anchor-v1":
        raise SystemExit("base manifest is not a frozen replay anchor")
    paid = base["replay_contract"]["paid"]
    if paid.get("reservation_usd") != "NOT_SELECTED" or paid.get(
        "billing_upper_bounds"
    ) != "NOT_VERIFIED":
        raise SystemExit("base manifest paid fields are not the expected deferred placeholders")
    out = copy.deepcopy(base)
    bounds = {"typesafe_jev": JEV_BOUND, "openrouter_deepseek": DEEPSEEK_BOUND}
    for route, rule in bounds.items():
        if Decimal(RESERVATION_USD[route]) < _upper(rule):
            raise SystemExit(f"{route}: reservation below upper bound")
    out["replay_contract"]["paid"]["billing_upper_bounds"] = bounds
    out["replay_contract"]["paid"]["reservation_usd"] = dict(RESERVATION_USD)
    out["freeze_id"] = "fse-100d-r2-v1-replay-addendum-20261201"
    out["amends"] = {
        "freeze_id": base["freeze_id"],
        "freeze_sha256": base_sha256,
        "changed_fields": [
            "replay_contract.paid.billing_upper_bounds",
            "replay_contract.paid.reservation_usd",
            "freeze_id",
            "amends",
            "addendum_created_at_utc",
            "scope_note",
            "blockers",
        ],
        "decision": "D-32 (docs/fse/DECISION_LOG.md)",
    }
    out["addendum_created_at_utc"] = datetime.now(UTC).isoformat()
    out["blockers"] = [
        "Jev returns no per-request cost: ledger books UNKNOWN_COST at full reservation; "
        "estimates are never invoices",
    ]
    out["scope_note"] = (
        "Financial execution addendum for FSE-2 paid replay. Scientific contract (window, "
        "anchors, artifacts, trajectory bindings, caps, authorization) identical to the base "
        "freeze. Created before any trajectory was sealed and before any replay output."
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--base-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    raw = args.base.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.base_sha256.lower():
        raise SystemExit("base manifest differs from retained hash")
    if args.out.exists():
        raise SystemExit("addendum already exists; refusing to overwrite")
    doc = build(json.loads(raw), args.base_sha256.lower())
    data = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    args.out.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    args.out.with_suffix(".sha256").write_text(f"{digest}  {args.out.name}\n", encoding="ascii")
    print(json.dumps({"addendum": str(args.out), "sha256": digest}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
