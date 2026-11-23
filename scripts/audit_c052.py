"""Independent offline audit of the C0.5.2 run: replay decisions, ledger, baselines, cohort.

Reads the identity cache read-only and re-derives every stored V3 / ablation decision from the
stored provider responses, then checks spend, duplicates, baseline immutability and disjointness.
"""

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.commands import context, readonly
from buildarticle.data.c052.sampling import chronology_ok
from buildarticle.data.label_cache import Versions

BASELINE_ROWS = {("c0.5-jev-noul-v1", 318), ("c0.5.1-jev-noul-v2", 68)}
BASELINE_LEDGERS = {"c05_usage": 297, "c051_usage": 89}


def replay(db: sqlite3.Connection, ctx: Any) -> dict[str, Any]:
    mismatches: list[str] = []
    checked: Counter[str] = Counter()
    for block in ctx.plan["blocks"]:
        key = block["item_hash"]
        payload = ctx.payloads[key]
        state = p.evidence_state(payload, block["dataset"])
        language = p.target_language(state)
        for protocol, versions in (("v3", p.V3), ("flat", p.FLAT)):
            if protocol == "flat" and not block["flat"]:
                continue
            stored = ex.result_row(db, key, protocol)
            if stored is None:
                continue  # the run stopped before this block
            rows = {
                r["stage"]: r
                for r in db.execute(
                    "SELECT * FROM c052_requests "
                    "WHERE item_hash=? AND protocol=? AND status='success'",
                    (key, versions.protocol),
                )
            }
            if protocol == "flat":
                body = p.flat_request(state, ctx.tax, key)
                answers = p.parse_response(rows["flat"]["response_json"].encode(), body).answers
                decision = p.flat(ctx.tax, language, answers)
            else:
                body = p.domain_request(state, ctx.tax, key)
                first = p.parse_response(rows["domain"]["response_json"].encode(), body).answers
                early, affirmed = p.stage1(ctx.tax, language, first)
                if early is None:
                    body2 = p.subdomain_request(state, ctx.tax, key, affirmed)
                    second = p.parse_response(rows["subdomain"]["response_json"].encode(), body2)
                    decision = p.stage2(ctx.tax, language, first, second.answers, affirmed)
                else:
                    if "subdomain" in rows:
                        mismatches.append(f"{key[:10]} stage 2 sent although stage 1 was terminal")
                    decision = early
            expected = p.encode(decision)
            expected["operational"] = {
                "p1_conservative_leaf": p.operational_p1(decision),
                "p2_domain_level": p.operational_p2(decision),
            }
            if json.loads(json.dumps(expected)) != stored["decision"]:
                mismatches.append(f"{protocol} {key[:10]}")
            if not set(decision.subdomain_tags) <= ctx.tax.subject_ids:
                mismatches.append(f"unknown tag {key[:10]}")
            checked[protocol] += 1
    return {"replayed": dict(checked), "mismatches": mismatches}


def ledger(db: sqlite3.Connection, ctx: Any) -> dict[str, Any]:
    rows = db.execute("SELECT * FROM c052_requests").fetchall()
    dup = Counter((r["protocol"], r["stage"], r["item_hash"]) for r in rows)
    spend = sum(
        r["input_tokens"] * p.PRICE_NANO_USD_PER_INPUT_TOKEN
        for r in rows
        if r["status"] == "success"
    )
    totals = ex.totals(db)
    return {
        "requests": len(rows),
        "duplicate_requests": sum(v > 1 for v in dup.values()),
        "non_success": sum(r["status"] != "success" for r in rows),
        "metered_matches_tokens": spend == totals["metered_nano_usd"],
        "metered_usd": totals["metered_nano_usd"] / 1e9,
        "within_ceiling": totals["accounted_nano_usd"] <= ctx.plan["ceiling_nano_usd"],
        "reservation_overruns": sum(r["error_code"] == "reservation_exceeded" for r in rows),
        "scope_fingerprint_matches": db.execute("SELECT fingerprint FROM c052_scope").fetchone()[0]
        == ctx.fingerprint,
    }


def baselines(db: sqlite3.Connection) -> dict[str, Any]:
    cache = {
        (v, n)
        for v, n in db.execute(
            "SELECT annotation_protocol_version, count(*) FROM label_cache "
            "WHERE annotation_protocol_version "
            "IN ('c0.5-jev-noul-v1','c0.5.1-jev-noul-v2') GROUP BY 1"
        )
    }
    ledgers = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in BASELINE_LEDGERS}
    return {
        "v1_v2_label_rows_unchanged": cache == BASELINE_ROWS,
        "cache_rows": sorted(cache),
        "old_ledgers_unchanged": ledgers == BASELINE_LEDGERS,
        "version_keys_distinct": len(
            {Versions(p.V3.taxonomy, p.V3.protocol).key("x"), p.FLAT.key("x")}
        )
        == 2,
    }


def cohort(ctx: Any) -> dict[str, Any]:
    events = ctx.cohort["events"]
    aliases = {e["student_alias"] for e in events}
    return {
        "students": len(aliases),
        "events_per_track": dict(Counter(e["track"] for e in events)),
        "chronology_ok": chronology_ok(events),
        "alias_pattern_ok": all(a.startswith("c052-") for a in aliases),
    }


def main() -> int:
    ctx = context(Path("data"), create=False)
    db = readonly(Path("data"))
    try:
        report: dict[str, Any] = {
            "replay": replay(db, ctx),
            "ledger": ledger(db, ctx),
            "baselines": baselines(db),
            "cohort": cohort(ctx),
        }
    finally:
        db.close()
    ok = (
        not report["replay"]["mismatches"]
        and report["ledger"]["duplicate_requests"] == 0
        and report["ledger"]["non_success"] == 0
        and report["ledger"]["metered_matches_tokens"]
        and report["ledger"]["within_ceiling"]
        and report["baselines"]["v1_v2_label_rows_unchanged"]
        and report["baselines"]["old_ledgers_unchanged"]
        and report["cohort"]["chronology_ok"]
    )
    report["audit_passed"] = bool(ok)
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
