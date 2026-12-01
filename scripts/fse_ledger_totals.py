"""Combined read-only cost summary over the main FSE ledger and the D-38 retry ledgers.

    python scripts/fse_ledger_totals.py --ledger MAIN.sqlite3 [--ledger RETRY.sqlite3 ...] --out JSON

Per ledger and combined, per route: final reservation status counts, provider-reported settled
amounts (SETTLED via settle/reconcile), UNKNOWN_COST amounts held at reservation, UNKNOWN_COST
amounts replaced by tariff estimates (estimate_reconcile), and token sums from stored usage.
Classifies each amount by nature; nothing here is an invoice. Opens databases read-only.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

CAPS = {"typesafe_jev": Decimal("2.00"), "openrouter_deepseek": Decimal("2.00")}
GLOBAL_CAP = Decimal("4.00")


def summarize(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    estimated = {
        r["request_key"]
        for r in con.execute("SELECT request_key FROM events WHERE kind='estimate_reconcile'")
    }
    routes: dict = defaultdict(
        lambda: {
            "calls": 0,
            "status_counts": defaultdict(int),
            "provider_reported_settled_usd": Decimal(0),
            "unknown_cost_held_at_reservation_usd": Decimal(0),
            "unknown_cost_tariff_estimate_usd": Decimal(0),
            "input_tokens": 0,
            "output_tokens": 0,
        }
    )
    for r in con.execute("SELECT * FROM reservations"):
        d = routes[r["route"]]
        d["calls"] += 1
        d["status_counts"][r["status"]] += 1
        usage = json.loads(r["usage_json"]) if r["usage_json"] else {}
        d["input_tokens"] += int(usage.get("input_tokens") or 0)
        d["output_tokens"] += int(usage.get("output_tokens") or 0)
        if r["status"] == "SETTLED":
            d["provider_reported_settled_usd"] += Decimal(r["settled_usd"] or "0")
        elif r["status"] == "UNKNOWN_COST":
            amount = Decimal(r["reserved_usd"] or "0")
            if r["request_key"] in estimated:
                d["unknown_cost_tariff_estimate_usd"] += amount
            else:
                d["unknown_cost_held_at_reservation_usd"] += amount
    out = {}
    for route, d in routes.items():
        d["status_counts"] = dict(d["status_counts"])
        d["committed_usd"] = (
            d["provider_reported_settled_usd"]
            + d["unknown_cost_held_at_reservation_usd"]
            + d["unknown_cost_tariff_estimate_usd"]
        )
        out[route] = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()}
    con.close()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ledger", type=Path, action="append", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    per_ledger = {str(p): summarize(p) for p in args.ledger}
    combined: dict = defaultdict(lambda: defaultdict(Decimal))
    for routes in per_ledger.values():
        for route, d in routes.items():
            for key in (
                "provider_reported_settled_usd",
                "unknown_cost_held_at_reservation_usd",
                "unknown_cost_tariff_estimate_usd",
                "committed_usd",
            ):
                combined[route][key] += Decimal(d[key])
            for key in ("calls", "input_tokens", "output_tokens"):
                combined[route][key] += d[key]
    total = sum((c["committed_usd"] for c in combined.values()), Decimal(0))
    doc = {
        "classification": "provider-reported settlements + reservations held for unknown cost "
        "+ tariff estimates; not invoices",
        "per_ledger": per_ledger,
        "combined": {
            r: {k: str(v) for k, v in c.items()}
            | {"route_cap_usd": str(CAPS.get(r)), "within_cap": c["committed_usd"] <= CAPS[r]}
            for r, c in combined.items()
        },
        "combined_committed_usd": str(total),
        "global_cap_usd": str(GLOBAL_CAP),
        "within_global_cap": total <= GLOBAL_CAP,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(doc["combined"], indent=1))
    print("combined_committed_usd", doc["combined_committed_usd"], "within_global_cap", doc["within_global_cap"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
