"""Check G6.3 checkpoint integrity and print only aggregate operational results."""

import json
import sqlite3
from collections import Counter
from pathlib import Path

from g6_phase2_codex_audit import APPROVED, read, validate
from g6_phase2_g63_adjudication import ADJ, DB, ROOT, R
from g6_phase2_protocol_v3_4 import canonical_fp

from buildarticle.data.c064.g6.contract import assert_minimized


def readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def main() -> None:
    protocol = read(ROOT / "data/manifests/c064_g6_phase2_protocol_v3_5_execution.json")
    roster = read(ADJ / "v3_5_roster.json")
    if canonical_fp(protocol["protocol"]) != APPROVED:
        raise ValueError("Invalid frozen protocol")
    if canonical_fp(roster) != protocol["protocol"]["restricted_roster_sha256"]:
        raise ValueError("Invalid frozen roster")
    with readonly(DB) as previous:
        if previous.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Historical ledger integrity check failed")
        historical = {
            row[0]: row[1:]
            for row in previous.execute(
                "SELECT unit_id,segment,status,effort,payload_fp,a_is FROM units"
            )
        }
    planned = {
        uid: (segment, status, effort) for uid, segment, status, effort in roster["remaining"]
    }
    if any(historical[uid][:3] != record for uid, record in planned.items()):
        raise ValueError("Historical ledger no longer matches the frozen plan")
    with readonly(ADJ / "v3_5_audit.sqlite3") as audit:
        audit.execute("BEGIN")
        if audit.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("GPT audit ledger integrity check failed")
        attempts = audit.execute(
            "SELECT protocol,unit,effort,stage,attempt,model,answer,usage FROM attempts"
        ).fetchall()
        outcomes = audit.execute(
            "SELECT protocol,unit,segment,a_is,status FROM outcomes"
        ).fetchall()
    validated = {}
    usage: Counter[str] = Counter()
    for fp, uid, effort, stage, attempt, model, answer, raw_usage in attempts:
        if fp != APPROVED or uid not in planned or model != "gpt-6.2-sol":
            raise ValueError("Attempt provenance or scope mismatch")
        if effort not in ("low", "medium") or stage not in (1, 2) or not 1 <= attempt <= 2:
            raise ValueError("Unexpected attempt configuration")
        if answer is None:
            continue
        payload = read(R / "payloads" / f"{historical[uid][3]}.json")
        assert_minimized(payload)
        key = (uid, effort, stage)
        result = json.loads(answer)
        if not validate(result, stage, payload) or key in validated:
            raise ValueError("Invalid or duplicate successful stage")
        validated[key] = result
        if raw_usage and (meter := json.loads(raw_usage)):
            usage.update(meter["last"])
    for uid, effort, stage in validated:
        if stage == 2 and (uid, effort, 1) not in validated:
            raise ValueError("Rating without frozen first stage")
        if (
            effort == "medium"
            and planned[uid][2] == "low"
            and not validated.get((uid, "low", 1), {}).get("escalate")
        ):
            raise ValueError("Medium effort lacks an approved escalation")
    counts = Counter((segment, "pending") for segment, *_ in planned.values())
    for fp, uid, segment, a_is, status in outcomes:
        if fp != APPROVED or segment != planned[uid][0] or a_is != historical[uid][4]:
            raise ValueError("Outcome provenance or scope mismatch")
        if status == "done" and not any(
            (uid, effort, 2) in validated for effort in ("low", "medium")
        ):
            raise ValueError("Completed outcome without both stages")
        counts[segment, "pending"] -= 1
        counts[segment, status] += 1
    print(
        json.dumps(
            {
                "protocol_fingerprint": APPROVED,
                "historical_opus_probability_completed": sum(
                    segment == "S-AUD-P" and status == "done"
                    for segment, status, *_ in historical.values()
                ),
                "gpt_audit_counts": {
                    f"{segment}:{status}": n for (segment, status), n in sorted(counts.items())
                },
                "attempts_recorded": len(attempts),
                "validated_stages": len(validated),
                "recorded_turn_tokens": usage,
                "integrity_checks": "PASS",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
