"""Phase C: one master record per production content key, built only from STORED predictions.

Original per-model observations are kept verbatim (Haiku pass 1/2 and Jev V3 decision, plus the
per-subject three-state Jev recovery) before any ensemble aggregation. Missing Jev results get an
explicit ``missing`` state: nothing is inferred from absence.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c052 import executor as ex52
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c06.cli import IDENTITY, ROOT
from buildarticle.data.c062 import execute as ex
from buildarticle.data.c062 import states as st
from buildarticle.data.c062 import strategies as S

HAIKU_PROTOCOL = "c0.6-haiku-direct-v2"


def jev_decisions(ledger: Path = ex.LEDGER_DB) -> dict[str, dict[str, Any]]:
    """item_hash -> {source, status, tags, decision}. Valid cached V3 rows + the C0.6.2 census."""
    out: dict[str, dict[str, Any]] = {}
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    for key, h, proto, dec in ident.execute(
        "SELECT classification_key,item_hash,protocol,decision_json FROM c052_results"
    ):
        if proto == "v3" and ex52.VERSIONS["v3"].key(h) == key:
            out[h] = {"source": "c052_cache", "decision": json.loads(dec)}
    if ledger.exists():
        ldb = sqlite3.connect(f"file:{ledger.as_posix()}?mode=ro", uri=True)
        for h, dec in ldb.execute("SELECT item_hash,decision_json FROM c062_results"):
            if h in out:
                raise ValueError(f"duplicate V3 result for {h}")  # never overwrite a cache row
            out[h] = {"source": "c062_census", "decision": json.loads(dec)}
    return out


def ledger_costs(ledger: Path = ex.LEDGER_DB) -> dict[str, dict[str, Any]]:
    if not ledger.exists():
        return {}
    ldb = sqlite3.connect(f"file:{ledger.as_posix()}?mode=ro", uri=True)
    return {
        h: {"requests": n, "nano_usd": int(c), "input_tokens": int(i), "output_tokens": int(o)}
        for h, n, c, i, o in ldb.execute(
            "SELECT item_hash,count(*),coalesce(sum(billed_nano_usd),0),"
            "coalesce(sum(input_tokens),0),"
            "coalesce(sum(output_tokens),0) FROM c062_requests WHERE status='success' "
            "GROUP BY item_hash"
        )
    }


def historical_costs() -> dict[str, int]:
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    return {
        h: int(c)
        for h, c in ident.execute(
            "SELECT item_hash,sum(billed_nano_usd) FROM c052_requests WHERE status='success' "
            "AND protocol='c0.5.2-jev-hier-choice-noul-v3' GROUP BY item_hash"
        )
    }


def haiku_source(name: str, rec: dict[str, Any]) -> S.Source:
    tags = frozenset(t["subject_id"] for t in rec["all_tags"])
    unc = frozenset(rec.get("candidate_subject_ids") or [])
    return S.Source(name, rec["classification_status"], tags, {}, unc)


def jev_source(decision: dict[str, Any] | None, states: dict[str, dict[str, Any]]) -> S.Source:
    if decision is None:
        return S.missing("JEV")
    return S.Source(
        "JEV",
        decision["status"],
        frozenset(decision["subdomain_tags"]),
        {s: v["state"] for s, v in states.items()},
        frozenset(decision.get("uncertain", [])),
    )


def build(
    inputs: dict[str, Any], tax: Taxonomy | None = None, ledger: Path = ex.LEDGER_DB
) -> list[dict[str, Any]]:
    tax = tax or c052cmd.load_catalogues(ROOT / "data")[0]
    jevs = jev_decisions(ledger)
    costs = ledger_costs(ledger)
    hist = historical_costs()
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    routing = {d["content_key"]: d for d in inputs["decisions"]}
    rows: list[dict[str, Any]] = []
    for u in sorted(inputs["prod"], key=lambda x: x["item"]["item_id"]):
        item = u["item"]
        have = [h for h in sorted(u["hashes"]) if h in jevs]
        h = have[0] if have else sorted(u["hashes"])[0]
        j = jevs.get(h)
        decision = j["decision"] if j else None
        language = item["target_language"]
        states = st.jev_subject_states(decision, tax, language)
        payload = json.loads(
            ident.execute("SELECT payload FROM canonical_items WHERE item_hash=?", (h,)).fetchone()[
                0
            ]
        )
        cache_hit = bool(j and j["source"] == "c052_cache")
        c = costs.get(h, {"requests": 0, "nano_usd": 0, "input_tokens": 0, "output_tokens": 0})
        d = routing[u["content_key"]]
        rows.append(
            {
                "content_key": u["content_key"],
                "item_id": item["item_id"],
                "canonical_item_hash": h,
                "all_canonical_hashes": sorted(u["hashes"]),
                "dataset": u["dataset"],
                "track": u["track"],
                "source_language": item["source_language"],
                "target_language": language,
                "direction": f"{item['source_language']}>{language}",
                "exercise_type": payload["exercise_type"],
                "prompt": item["prompt"],
                "target_reference": item["target_reference"]["text"],
                "haiku_pass1": u["rec1"],
                "haiku_pass2": u["rec2"],
                "haiku_pass1_status": u["rec1"]["classification_status"],
                "haiku_pass2_status": u["rec2"]["classification_status"],
                "haiku_pass1_tags": sorted(t["subject_id"] for t in u["rec1"]["all_tags"]),
                "haiku_pass2_tags": sorted(t["subject_id"] for t in u["rec2"]["all_tags"]),
                "jev_v3_status": decision["status"] if decision else "missing",
                "jev_v3_tags": sorted(decision["subdomain_tags"]) if decision else [],
                "jev_v3_evidence": st.jev_summary_evidence(decision),
                "jev_subject_states": states,
                "jev_result_source": j["source"] if j else "missing",
                "jev_cache_hit": cache_hit,
                "jev_new_request_count": c["requests"],
                "jev_observed_cost_nano_usd": c["nano_usd"],
                "jev_observed_input_tokens": c["input_tokens"],
                "jev_historical_cost_nano_usd": hist.get(h, 0) if cache_hit else 0,
                "routing_risk_level": d["tier"],
                "routing_selection_reason": d["selection_reason"],
                "routing_selected_for_review": d["selected_for_review"],
                "routing_inclusion_probability": d["inclusion_probability"],
                "routing_flags": d["flags"],
                "routing_priority_score": d["priority_score"],
            }
        )
    return rows


def to_obs(row: dict[str, Any], tax: Taxonomy | None = None) -> S.Obs:
    dec = None
    if row["jev_v3_status"] != "missing":
        dec = {
            "status": row["jev_v3_status"],
            "subdomain_tags": row["jev_v3_tags"],
            "uncertain": row["jev_v3_evidence"].get("uncertain", []),
        }
    jev = (
        S.Source(
            "JEV",
            dec["status"],
            frozenset(dec["subdomain_tags"]),
            {s: v["state"] for s, v in row["jev_subject_states"].items()},
            frozenset(dec["uncertain"]),
        )
        if dec
        else S.missing("JEV")
    )
    return S.Obs(
        row["content_key"],
        haiku_source("H1", row["haiku_pass1"]),
        haiku_source("H2", row["haiku_pass2"]),
        jev,
        {
            "selected_for_review": row["routing_selected_for_review"],
            "tier": row["routing_risk_level"],
            "selection_reason": row["routing_selection_reason"],
            "inclusion_probability": row["routing_inclusion_probability"],
        },
    )
