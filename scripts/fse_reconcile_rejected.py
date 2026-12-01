"""D-37/D-39: settle or estimate the at-risk hold of provider-rejected paid calls.

    python scripts/fse_reconcile_rejected.py --ledger PATH --cache DIR \
        --authorization PATH [--apply]

A DeepSeek call that OpenRouter answers with an error (e.g. HTTP 429 ``engine_overloaded`` from
the upstream shared pool) returns no usage, so the frozen settle path books UNKNOWN_COST at the
full per-call reservation (US$0.22). For each UNKNOWN_COST ledger row whose cached call record is
an HTTP error with a REJECTED verdict and no reported usage, this records the frozen
``reconcile_unknown_estimate`` with US$0.001 (above every observed DeepSeek per-call cost). Status
stays UNKNOWN_COST; it is never presented as an invoice. Dry-run unless ``--apply``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from buildarticle.fse.ledger.authorization import load_authorization
from buildarticle.fse.replay.runner import open_ledger, reconcile_reported_cost

ESTIMATE_USD = "0.001"
EVIDENCE = (
    "D-37: OpenRouter returned HTTP {status} for this request ({reason}); reply body reports "
    "provider error '{code}' from '{source}' and carries no usage. A provider-rejected request is "
    "not expected to be billed; booked as a conservative tariff estimate of US$0.001 (above every "
    "observed DeepSeek per-call cost), status kept UNKNOWN_COST, not an invoice."
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--authorization", type=Path, required=True)
    p.add_argument("--run-id", default="fse-100d-r2-v1")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args(argv)
    record = load_authorization(args.authorization)
    if record is None:
        raise SystemExit("authorization file does not exist")
    ledger = open_ledger(args.ledger, record, args.run_id)
    done = []
    for call in sorted((args.cache / "calls").glob("*.json")):
        doc = json.loads(call.read_text(encoding="utf-8"))
        validation = doc.get("validation") or {}
        status = doc.get("http_status")
        if validation.get("verdict") != "REJECTED" or not isinstance(status, int):
            continue
        if (doc.get("usage") or {}).get("cost_usd") is not None:
            # D-39: billed but content-invalid reply (e.g. CONTENT_COVERAGE): settle at the
            # provider-reported cost (rounded up to 1e-9) instead of an estimate.
            if args.apply:
                settled = reconcile_reported_cost(ledger, doc["request_key"])
            else:
                row = ledger.lookup(doc["request_key"])
                settled = "pending" if row and row.get("status") == "UNKNOWN_COST" else None
            if settled is not None:
                done.append(
                    {
                        "request_key": doc["request_key"],
                        "route": doc["route"],
                        "http": status,
                        "settled_reported_usd": settled,
                    }
                )
            continue
        row = ledger.lookup(doc["request_key"])
        if row is None or row.get("status") != "UNKNOWN_COST":
            continue
        if float(row.get("reserved_usd") or 0) <= float(ESTIMATE_USD):
            continue  # already reduced
        reply = (args.cache / "replies" / f"{doc['reply_sha256']}.bin").read_text(encoding="utf-8")
        meta = (json.loads(reply).get("error") or {}).get("metadata") or {}
        evidence = EVIDENCE.format(
            status=status,
            reason=validation.get("reason"),
            code=meta.get("provider_error_code"),
            source=meta.get("limit_source"),
        )
        if args.apply:
            ledger.reconcile_unknown_estimate(
                doc["request_key"], estimated_usd=ESTIMATE_USD, evidence=evidence
            )
        done.append({"request_key": doc["request_key"], "route": doc["route"], "http": status})
    print(json.dumps({"applied": args.apply, "rows": done, "chain_ok": ledger.verify_chain().ok}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
