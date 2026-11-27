"""G6.6 Tranche I usage, throughput and scientific summary (aggregates only; no model call).

Token figures come from the Haiku subagent transcripts (harness-reported usage per assistant
message). Subscription percentages were not observable in this host; quota is characterized
only by the observed limit event, its reset time and the work completed in each window.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import g6_g66_tranche as t

from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

OUT = t.PROGRESS.parent / "c064_g66_tranche1_usage_analysis.json"
LIMIT_HIT = "2026-11-27T20:5"  # placeholder prefix never used for logic
RESET_LOCAL = "2026-11-27 18:20 -03:00"
SWITCH_BATCH = "p0125"  # first batch run with the lean g6-batch-classifier agent
REMAINING_AFTER = 16_119
NOT_PRESERVED = {
    "verb_forms.copula_selection", "noun_phrase.gender_number_agreement",
    "pronouns.formal_informal_address", "prepositions.preposition_article_contraction",
    "modality_mood.subjunctive",
}


def _rows(mode: str) -> list[dict[str, Any]]:
    db = t._ledger(mode)
    out = []
    for bid, size, prep, ing, usage, transcript, results in db.execute(
        "SELECT batch_id, size, prepared_at, ingested_at, usage, transcript, results "
        "FROM g66_batches WHERE ingested_at IS NOT NULL ORDER BY prepared_at"
    ):
        out.append({"batch": bid, "size": size, "prepared": prep, "ingested": ing,
                    "usage": json.loads(usage or "{}"),
                    "transcript": json.loads(transcript or "null"),
                    "results": json.loads(results or "{}")})
    return out


def _token_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tok: Counter[str] = Counter()
    per_agent: list[int] = []
    durations: list[int] = []
    valid = 0
    for r in rows:
        tr = r["transcript"] or {}
        u = tr.get("usage") or {}
        tok.update({k: v for k, v in u.items() if k != "assistant_messages"})
        total = sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                          "cache_read_input_tokens", "output_tokens"))
        if total:
            per_agent.append(total)
        if tr.get("duration_ms"):
            durations.append(int(tr["duration_ms"]))
        valid += sum(v for k, v in r["results"].items() if k.endswith(":valid"))
    n = len(rows)
    return {
        "subagents": n,
        "validated_items_incl_canary": valid,
        "items_per_subagent": round(valid / n, 2) if n else None,
        "tokens": dict(tok),
        "tokens_per_subagent_mean": {k: round(v / n) for k, v in tok.items()} if n else None,
        "tokens_per_validated_item": (
            {k: round(v / valid, 1) for k, v in tok.items()} if valid else None
        ),
        "total_tokens_per_subagent": {
            "mean": round(statistics.mean(per_agent)) if per_agent else None,
            "median": statistics.median(per_agent) if per_agent else None,
        },
        "subagent_duration_s": {
            "mean": round(statistics.mean(durations) / 1000, 1) if durations else None,
            "median": round(statistics.median(durations) / 1000, 1) if durations else None,
        },
    }


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> None:
    prod = _rows("production")
    bridge = _rows("bridge")
    general = [r for r in prod if r["batch"] < SWITCH_BATCH]
    lean = [r for r in prod if r["batch"] >= SWITCH_BATCH]
    first = min(r["prepared"] for r in bridge + prod)
    last = max(r["ingested"] for r in prod)
    window1 = [r for r in prod if r["batch"] < SWITCH_BATCH]
    w1_valid = sum(v for r in window1 for k, v in r["results"].items() if k == "production:valid")
    w2_valid = sum(v for r in lean for k, v in r["results"].items() if k == "production:valid")
    w1_end = max(r["ingested"] for r in window1)
    w2_start = min(r["prepared"] for r in lean)
    # scientific summary of the production outputs
    db = t._ledger("production")
    states: Counter[str] = Counter()
    proj: Counter[str] = Counter()
    np_proj: Counter[str] = Counter()
    flags: Counter[str] = Counter()
    for (raw,) in db.execute("SELECT raw_response FROM g6_attempts WHERE status='success'"):
        out = json.loads(bytes(raw))
        for s in out["subjects"]:
            states[f"{s['assessability']}|{s['state']}"] += 1
            y = project(Observation(s["subject_id"], State(s["state"]),
                                    s["assessability"] in ("ASSESSABLE", "PARTIAL")),
                        Policy.ABSTAIN, event_has_errors=True)
            yp = project(Observation(s["subject_id"], State(s["state"]),
                                     s["assessability"] in ("ASSESSABLE", "PARTIAL")),
                         Policy.ABSTAIN_PARTIAL, event_has_errors=True)
            if s["subject_id"] in NOT_PRESERVED:
                np_proj[f"abstain_{y}"] += 1
            else:
                proj[f"abstain_{y}"] += 1
                proj[f"abstain_partial_{yp}"] += 1
        for k, v in out["event"].items():
            if v is True:
                flags[k] += 1
    rows_primary = sum(v for k, v in proj.items() if k.startswith("abstain_") and
                       not k.startswith("abstain_partial"))
    progress = t._read(t.PROGRESS)
    report = {
        "schema": "c064-g66-tranche1-usage-analysis-v1",
        "protocol_fingerprint": t._read(t.PROTOCOL)["fingerprint"],
        "timeline_utc": {
            "first_bridge_prepare": _iso(first),
            "window1_last_ingest": _iso(w1_end),
            "subscription_limit_reset_local": RESET_LOCAL,
            "window2_first_prepare": _iso(w2_start),
            "last_ingest": _iso(last),
            "elapsed_hours_total": round((last - first) / 3600, 2),
        },
        "quota_events": progress.get("quota_events", []),
        "usage_observations": progress.get("usage_observations", []),
        "subscription_percentages": "NOT OBSERVABLE in this host; researcher chose to proceed "
        "without a baseline. No percentage is inferred from tokens.",
        "window1": {
            "description": "5-hour window ending at the 18:20 reset; includes this session's "
            "earlier Sonnet orchestration and any unrelated account usage since its start "
            "(start time not observable)",
            "bridge_subagents": len(bridge),
            "production_subagents": len(window1),
            "production_patterns_validated": w1_val if (w1_val := w1_valid) else 0,
            "limit_reached": True,
        },
        "window2": {
            "description": "after the reset, lean agent configuration; limit NOT reached",
            "production_subagents": len(lean),
            "production_patterns_validated": w2_valid,
            "limit_reached": False,
        },
        "tokens_general_purpose_agent": _token_block(general),
        "tokens_lean_agent": _token_block(lean),
        "tokens_bridge": _token_block(bridge),
        "orchestrator_sonnet_usage_since_first_batch": t._orchestrator_usage(first),
        "outputs": {
            "subject_rows_by_state": dict(states.most_common()),
            "primary_subject_projection": dict(proj),
            "primary_abstain_coverage": round(
                (proj["abstain_1"] + proj["abstain_0"]) / rows_primary, 4),
            "not_preserved_subject_projection_raw_kept_excluded_from_primary": dict(np_proj),
            "event_flags_true": dict(flags),
        },
        "remaining_after_tranche": REMAINING_AFTER,
    }
    t._write(OUT, report)
    print(json.dumps({k: report[k] for k in ("timeline_utc", "window1", "window2")}, indent=1))
    for k in ("tokens_general_purpose_agent", "tokens_lean_agent"):
        b = report[k]
        print(k, b["subagents"], b["items_per_subagent"], b["tokens_per_subagent_mean"],
              b["tokens_per_validated_item"], b["subagent_duration_s"])
    print(json.dumps(report["outputs"], indent=1))
    print(json.dumps(report["orchestrator_sonnet_usage_since_first_batch"]))


if __name__ == "__main__":
    main()
