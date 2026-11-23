# ruff: noqa: E501
"""Write every C0.6.2 data artefact (inputs, strategies, comparisons, analysis, financial audit).

The narrative reports are written by :mod:`buildarticle.data.c062.reports` from the metrics produced
here. Nothing in this module contacts Haiku or Jev.
"""

import csv
import hashlib
import json
import shutil
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c06.cli import IDENTITY, ROOT, TAXONOMY
from buildarticle.data.c061 import evaluate as ev
from buildarticle.data.c061 import routing as c061routing
from buildarticle.data.c062 import analysis as A
from buildarticle.data.c062 import execute as ex
from buildarticle.data.c062 import master as M
from buildarticle.data.c062 import strategies as S

OUT62 = ex.OUT62
BUNDLE_SRC = OUT62 / "bundle_src"
RELATIONS = ROOT / "configs/c062/compatibility_relations_v1.json"
BLIND_PRESERVED = {
    "m1_1_c051_blind_human_review.csv": ROOT / "data/reports/m1_1_c051_blind_human_review.csv",
}
ADJUDICATIONS = ROOT / "data/reports/m1_1_c062_ai_adjudications.jsonl"
DIRS = ("financial", "inputs", "comparisons", "strategies", "analysis", "review", "audit", "code")


def jdump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )


def write_jsonl(path: Path, rows: list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(jdump(r) + "\n" for r in rows), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = columns or (list(rows[0]) if rows else [])
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([_cell(r.get(c)) for c in cols])


def _cell(v: Any) -> Any:
    if isinstance(v, (list, tuple, set, frozenset)):
        return "|".join(str(x) for x in v)
    if isinstance(v, dict):
        return jdump(v)
    if v is None:
        return ""
    return v


def load_relations() -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    doc = json.loads(RELATIONS.read_text(encoding="utf-8"))
    rel = {S.relation_key(r["a"], r["b"]): r for r in doc["relations"]}
    if len(rel) != len(doc["relations"]):
        raise ValueError("duplicate relation pair")
    return rel, doc


# ----------------------------------------------------------------------------------------------
def master_csv_rows(
    rows: list[dict[str, Any]], outs: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    by = {sid: {r["content_key"]: r for r in recs} for sid, recs in outs.items()}
    out = []
    for r in rows:
        ck = r["content_key"]

        def ev_list(rec: dict[str, Any]) -> list[dict[str, Any]]:
            return [
                {
                    k: t[k]
                    for k in (
                        "subject_id",
                        "evidence_role",
                        "evidence_strength",
                        "evidence_text",
                        "pedagogical_justification",
                    )
                }
                for t in rec["all_tags"]
            ]

        out.append(
            {
                "content_key": ck,
                "item_id": r["item_id"],
                "canonical_item_hash": r["canonical_item_hash"],
                "dataset": r["dataset"],
                "source_language": r["source_language"],
                "target_language": r["target_language"],
                "direction_source_to_target": r["direction"],
                "exercise_type": r["exercise_type"],
                "prompt": r["prompt"],
                "target_reference": r["target_reference"],
                "haiku_pass1_status": r["haiku_pass1_status"],
                "haiku_pass1_tags": r["haiku_pass1_tags"],
                "haiku_pass1_evidence": ev_list(r["haiku_pass1"]),
                "haiku_pass2_status": r["haiku_pass2_status"],
                "haiku_pass2_tags": r["haiku_pass2_tags"],
                "haiku_pass2_evidence": ev_list(r["haiku_pass2"]),
                "jev_v3_status": r["jev_v3_status"],
                "jev_v3_tags": r["jev_v3_tags"],
                "jev_v3_evidence": r["jev_v3_evidence"],
                "jev_missingness": "present" if r["jev_v3_status"] != "missing" else "missing",
                "jev_cache_hit": r["jev_cache_hit"],
                "jev_new_request_count": r["jev_new_request_count"],
                "jev_observed_cost_usd": r["jev_observed_cost_nano_usd"] / 1e9,
                "routing_risk_level": r["routing_risk_level"],
                "routing_selection_reason": r["routing_selection_reason"],
                "routing_flags": r["routing_flags"],
                "interpass_exact": r["haiku_pass1_tags"] == r["haiku_pass2_tags"]
                and r["haiku_pass1_status"] == r["haiku_pass2_status"],
                "s1_final": by["S1"][ck]["final_tags"],
                "s2_final": by["S2"][ck]["final_tags"],
                "s3_final_2of3": by["S3"][ck]["final_tags"],
                "s4_final": by["S4"][ck]["final_tags"],
                "s4_provisional": by["S4"][ck]["provisional_tags"],
                "s4_disputed": by["S4"][ck]["disputed_tags"],
                "s4_unresolved": by["S4"][ck]["unresolved_tags"],
                "s5a_final": by["S5a"][ck]["final_tags"],
                "s5b_final": by["S5b"][ck]["final_tags"],
                "s6_final": by["S6"][ck]["final_tags"],
                "s7_final": by["S7"][ck]["final_tags"],
            }
        )
    return out


def request_records(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sanitised provider exchange: item state, request digest/size, validated answers, billing."""
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    by_hash = {r["canonical_item_hash"]: r for r in rows}
    out: list[dict[str, Any]] = []

    def one(source: str, req: sqlite3.Row, h: str) -> dict[str, Any]:
        r = by_hash[h]
        payload = ident.execute(
            "SELECT payload FROM canonical_items WHERE item_hash=?", (h,)
        ).fetchone()[0]
        state = p.evidence_state(payload, r["dataset"])
        resp = json.loads(req["response_json"])
        return {
            "source": source,
            "content_key": r["content_key"],
            "item_id": r["item_id"],
            "canonical_item_hash": h,
            "protocol": req["protocol"],
            "stage": req["stage"],
            "request_sha256": req["request_sha256"],
            "request_bytes": req["request_bytes"],
            "request_state": state,
            "request_question_ids": sorted(resp["answers"]),
            "response_model": resp["model"],
            "response_answers": resp["answers"],
            "usage": resp["usage"],
            "billed_nano_usd": req["billed_nano_usd"],
            "provider_request_id": req["provider_request_id"],
            "response_sha256": req["response_sha256"],
        }

    ldb = sqlite3.connect(f"file:{ex.LEDGER_DB.as_posix()}?mode=ro", uri=True)
    ldb.row_factory = sqlite3.Row
    for req in ldb.execute(
        "SELECT * FROM c062_requests WHERE status='success' ORDER BY plan_order, stage"
    ):
        out.append(one("c062_census_new_request", req, req["item_hash"]))
    ident.row_factory = sqlite3.Row
    cached = [r["canonical_item_hash"] for r in rows if r["jev_cache_hit"]]
    for h in cached:
        for req in ident.execute(
            "SELECT * FROM c052_requests WHERE item_hash=? AND status='success' AND protocol=? ORDER BY stage",
            (h, p.PROTOCOL_V3),
        ):
            out.append(one("c052_cache_reuse_not_billed_in_c062", req, h))
    ident.row_factory = None
    return out


def financial_audit(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Independent re-derivation of the spend from raw responses (not from the stored billed column)."""
    ldb = sqlite3.connect(f"file:{ex.LEDGER_DB.as_posix()}?mode=ro", uri=True)
    ldb.row_factory = sqlite3.Row
    reqs = [dict(r) for r in ldb.execute("SELECT * FROM c062_requests ORDER BY rowid")]
    ok = [r for r in reqs if r["status"] == "success"]
    tok = 0
    out_tok = 0
    mismatches = []
    for r in ok:
        resp = json.loads(r["response_json"])
        tok += resp["usage"]["input_tokens"]
        out_tok += resp["usage"]["output_tokens"]
        if (
            resp["usage"]["input_tokens"] != r["input_tokens"]
            or r["billed_nano_usd"] != r["input_tokens"] * p.PRICE_NANO_USD_PER_INPUT_TOKEN
        ):
            mismatches.append(r["request_key"])
        if hashlib.sha256(r["response_json"].encode("utf-8")).hexdigest() != r["response_sha256"]:
            mismatches.append("response_sha:" + r["request_key"])
    dup = [k for k, n in Counter(r["request_key"] for r in reqs).items() if n > 1]
    per_item = Counter(r["item_hash"] for r in ok)
    over = [r["request_key"] for r in ok if r["error_code"]]
    cum = 0
    ledger_rows: list[dict[str, Any]] = []
    for r in reqs:
        cum += r["billed_nano_usd"] or 0
        ledger_rows.append(
            {
                "seq": len(ledger_rows) + 1,
                "plan_order": r["plan_order"],
                "stage": r["stage"],
                "item_hash": r["item_hash"],
                "request_sha256": r["request_sha256"],
                "request_bytes": r["request_bytes"],
                "reserved_nano_usd": r["reserved_nano_usd"],
                "status": r["status"],
                "input_tokens": r["input_tokens"],
                "output_tokens": r["output_tokens"],
                "billed_nano_usd": r["billed_nano_usd"],
                "cumulative_billed_nano_usd": cum,
                "provider_request_id": r["provider_request_id"],
                "sent_at_utc": r["sent_at_utc"],
                "error_code": r["error_code"],
            }
        )
    billed = sum(r["billed_nano_usd"] or 0 for r in ok)
    scope = ldb.execute("SELECT * FROM c062_scope").fetchone()
    return {
        "ledger_rows": ledger_rows,
        "summary": {
            "requests_total": len(reqs),
            "requests_success": len(ok),
            "requests_failed_or_uncertain": len(reqs) - len(ok),
            "duplicate_request_keys": len(dup),
            "items_with_requests": len(per_item),
            "max_requests_per_item": max(per_item.values()),
            "input_tokens_from_raw_responses": tok,
            "output_tokens_from_raw_responses": out_tok,
            "recomputed_nano_usd": tok * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
            "ledger_billed_nano_usd": billed,
            "billed_usd": billed / 1e9,
            "recomputation_matches_ledger": tok * p.PRICE_NANO_USD_PER_INPUT_TOKEN == billed
            and not mismatches,
            "mismatched_rows": mismatches,
            "reservation_exceeded_rows": over,
            "hard_ceiling_usd": ex.AUTHORIZED_LIMIT_NANO_USD / 1e9,
            "authorized_max_requests": ex.AUTHORIZED_MAX_REQUESTS,
            "within_ceiling": billed <= ex.AUTHORIZED_LIMIT_NANO_USD,
            "within_request_limit": len(reqs) <= ex.AUTHORIZED_MAX_REQUESTS,
            "retries": 0,
            "ledger_scope_fingerprint": scope["fingerprint"],
            "cache_hits_reused": sum(r["jev_cache_hit"] for r in rows),
        },
    }


# ----------------------------------------------------------------------------------------------
def build_all() -> dict[str, Any]:
    if BUNDLE_SRC.exists():
        shutil.rmtree(BUNDLE_SRC)
    for d in DIRS:
        (BUNDLE_SRC / d).mkdir(parents=True)
    inputs = ex.load_frozen_inputs()
    tax = c052cmd.load_catalogues(ROOT / "data")[0]
    rows = M.build(inputs, tax)
    assert len(rows) == 200 and len({r["content_key"] for r in rows}) == 200
    assert len({r["canonical_item_hash"] for r in rows}) == 200
    relations, rel_doc = load_relations()
    outs, obs = A.run_strategies(rows, relations)
    # ---------------- inputs
    write_csv(
        BUNDLE_SRC / "inputs/production_200_items.csv",
        [
            {
                "content_key": r["content_key"],
                "item_id": r["item_id"],
                "dataset": r["dataset"],
                "source_language": r["source_language"],
                "target_language": r["target_language"],
                "exercise_type": r["exercise_type"],
                "prompt": r["prompt"],
                "target_reference": r["target_reference"],
                "canonical_item_hash": r["canonical_item_hash"],
                "all_canonical_hashes": r["all_canonical_hashes"],
                "routing_risk_level": r["routing_risk_level"],
                "routing_selection_reason": r["routing_selection_reason"],
                "routing_selected_for_review": r["routing_selected_for_review"],
                "routing_inclusion_probability": r["routing_inclusion_probability"],
                "routing_flags": r["routing_flags"],
            }
            for r in rows
        ],
    )
    write_jsonl(
        BUNDLE_SRC / "inputs/haiku_pass1.jsonl",
        [
            {
                "content_key": r["content_key"],
                "item_id": r["item_id"],
                "protocol": M.HAIKU_PROTOCOL,
                "record": r["haiku_pass1"],
            }
            for r in rows
        ],
    )
    write_jsonl(
        BUNDLE_SRC / "inputs/haiku_pass2.jsonl",
        [
            {
                "content_key": r["content_key"],
                "item_id": r["item_id"],
                "protocol": M.HAIKU_PROTOCOL,
                "record": r["haiku_pass2"],
            }
            for r in rows
        ],
    )
    write_jsonl(
        BUNDLE_SRC / "inputs/jev_v3_classifications.jsonl",
        [
            {
                "content_key": r["content_key"],
                "item_id": r["item_id"],
                "canonical_item_hash": r["canonical_item_hash"],
                "result_source": r["jev_result_source"],
                "status": r["jev_v3_status"],
                "tags": r["jev_v3_tags"],
                "evidence": r["jev_v3_evidence"],
                "subject_states": r["jev_subject_states"],
                "model": p.MODEL,
                "protocol": p.PROTOCOL_V3,
            }
            for r in rows
        ],
    )
    write_jsonl(BUNDLE_SRC / "inputs/jev_request_response_sanitized.jsonl", request_records(rows))
    shutil.copyfile(TAXONOMY, BUNDLE_SRC / "inputs/taxonomy_frozen.json")
    shutil.copyfile(
        ROOT / "data/processed/m1_1_c061/routing_policy.json",
        BUNDLE_SRC / "inputs/original_routing_policy.json",
    )
    shutil.copyfile(RELATIONS, BUNDLE_SRC / "inputs/compatibility_relations_v1.json")
    # ---------------- strategies
    write_jsonl(
        BUNDLE_SRC / "strategies/s0_baselines.jsonl",
        [r for sid in ("S0a_haiku_pass1", "S0b_haiku_pass2", "S0c_jev_v3") for r in outs[sid]],
    )
    for fname, sids in (
        ("s1_haiku_intersection", ("S1",)),
        ("s2_haiku_union", ("S2",)),
        ("s3_frequency_ranking", ("S3",)),
        ("s4_balanced_consensus", ("S4",)),
        ("s5_jev_first_fallback", ("S5a", "S5b", "S5c")),
        ("s6_selective_routing", ("S6",)),
        ("s7_compatibility_review", ("S7",)),
    ):
        write_jsonl(
            BUNDLE_SRC / f"strategies/{fname}.jsonl", [r for sid in sids for r in outs[sid]]
        )
    # ---------------- comparisons
    mcsv = master_csv_rows(rows, outs)
    write_csv(BUNDLE_SRC / "comparisons/master_item_comparison.csv", mcsv)
    psub = A.per_subject(rows, tax)
    write_csv(BUNDLE_SRC / "comparisons/per_subject_agreement.csv", psub)
    dis = A.disagreement_rows(rows)
    write_csv(BUNDLE_SRC / "comparisons/cross_model_disagreements.csv", dis)
    sm = A.strategy_metrics(rows, outs)
    # per language/dataset long table (classifiers + strategies)
    long_rows = []
    for gtype in ("direction", "dataset"):
        labels = sorted({r[gtype] if gtype == "direction" else r["dataset"] for r in rows})
        for g in labels:
            sub = [
                r for r in rows if (r["direction"] if gtype == "direction" else r["dataset"]) == g
            ]
            for name, st, tg in (
                ("haiku_pass1", "haiku_pass1_status", "haiku_pass1_tags"),
                ("haiku_pass2", "haiku_pass2_status", "haiku_pass2_tags"),
                ("jev_v3", "jev_v3_status", "jev_v3_tags"),
            ):
                cl = [r for r in sub if r[st] == "classified"]
                long_rows.append(
                    {
                        "group_type": gtype if gtype == "dataset" else "direction_source_to_target",
                        "group": g,
                        "n_items": len(sub),
                        "entity": name,
                        "items_with_tags": len(cl),
                        "total_tags": sum(len(r[tg]) for r in cl),
                        "mean_tags_per_classified": round(sum(len(r[tg]) for r in cl) / len(cl), 3)
                        if cl
                        else None,
                    }
                )
            for vid, m in sm.items():
                c = m["coverage_by_group"][gtype][g]
                long_rows.append(
                    {
                        "group_type": gtype if gtype == "dataset" else "direction_source_to_target",
                        "group": g,
                        "n_items": c["n"],
                        "entity": vid,
                        "items_with_tags": c["items_with_tag"],
                        "total_tags": c["total_tags"],
                        "mean_tags_per_classified": round(c["total_tags"] / c["items_with_tag"], 3)
                        if c["items_with_tag"]
                        else None,
                    }
                )
    write_csv(BUNDLE_SRC / "comparisons/per_language_comparison.csv", long_rows)
    # compatibility candidates with observed counts and real example items
    comp = []
    for key, rel in sorted(relations.items()):
        a, b = key
        co = [
            r
            for r in rows
            if {a, b}
            <= (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]) | set(r["jev_v3_tags"]))
        ]
        cross = [
            r
            for r in rows
            if (
                a in (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]))
                and b in r["jev_v3_tags"]
                and a not in r["jev_v3_tags"]
                and b not in (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]))
            )
            or (
                b in (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]))
                and a in r["jev_v3_tags"]
                and b not in r["jev_v3_tags"]
                and a not in (set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]))
            )
        ]
        comp.append(
            {
                "subject_a": a,
                "subject_b": b,
                "relation": rel["relation"],
                "conditional": rel["conditional"],
                "items_with_both_proposed_by_any_source": len(co),
                "items_haiku_only_vs_jev_only_cross": len(cross),
                "example_items_co_proposed": [r["item_id"] for r in co[:4]],
                "example_items_cross_disagreement": [r["item_id"] for r in cross[:4]],
                "taxonomy_basis": rel["basis"],
                "rationale": rel["rationale"],
                "status": "EXPLORATORY_IN_SAMPLE",
            }
        )
    write_csv(BUNDLE_SRC / "comparisons/compatibility_candidates.csv", comp)
    # ---------------- analysis
    flat = []
    for vid, m in sm.items():
        row = {"view_id": vid, **{k: v for k, v in m.items() if not isinstance(v, dict)}}
        for who in ("haiku_pass1", "haiku_pass2", "jev_v3"):
            for k, v in m[f"agreement_vs_{who}"].items():
                row[f"vs_{who}__{k}"] = v
        row["review_status_counts"] = m["review_status_counts"]
        flat.append(row)
    write_csv(BUNDLE_SRC / "analysis/strategy_comparison.csv", flat)
    write_csv(BUNDLE_SRC / "analysis/status_transition_matrices.csv", A.transitions(rows))
    sens = A.sensitivity(rows, obs, relations, outs)
    write_csv(BUNDLE_SRC / "analysis/stability_sensitivity.csv", sens)
    costs = A.cost_table(rows, outs)
    write_csv(BUNDLE_SRC / "analysis/cost_comparison.csv", costs)
    kappa = A.cell_agreement(rows)
    per_item_nano = [r["jev_observed_cost_nano_usd"] for r in rows]
    # C0.6.1-compatible routing predicates (pass 1 vs Jev, as originally defined)
    v3dict = {
        h: {"status": d["decision"]["status"], "tags": sorted(d["decision"]["subdomain_tags"])}
        for h, d in M.jev_decisions().items()
    }
    paired = ev.compare_with_jev(
        inputs["prod"], inputs["decisions"], v3dict, ROOT / "data/processed/m1_1_c061"
    )
    routing61 = ev.effectiveness(paired)
    routing = A.routing_eval(rows, per_item_nano)
    # Jev state breakdown of Haiku tags that Jev did not validate
    breakdown: dict[str, Counter[str]] = {
        "haiku_stable_2of2": Counter(),
        "haiku_single_pass_1of2": Counter(),
    }
    for r in rows:
        h1 = set(r["haiku_pass1_tags"]) if r["haiku_pass1_status"] == "classified" else set()
        h2 = set(r["haiku_pass2_tags"]) if r["haiku_pass2_status"] == "classified" else set()
        for t in h1 | h2:
            stt = r["jev_subject_states"][t]
            bucket = "haiku_stable_2of2" if (t in h1 and t in h2) else "haiku_single_pass_1of2"
            if stt["state"] == "positive":
                breakdown[bucket]["jev_positive"] += 1
            else:
                breakdown[bucket][f"{stt['state']}|{stt['level']}|{stt['detail']}"] += 1
    tier_counts: Counter[str] = Counter()
    for rec in outs["S4"]:
        for info in rec["evidence_provenance"].values():
            tier_counts[info["tier"]] += 1
    role: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        for k in ("haiku_pass1", "haiku_pass2"):
            for t in r[k]["all_tags"]:
                jst = r["jev_subject_states"][t["subject_id"]]["state"]
                role[t["evidence_role"]][jst] += 1
    langs: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        h1 = set(r["haiku_pass1_tags"])
        h2 = set(r["haiku_pass2_tags"])
        for t in h1 | h2:
            langs[r["target_language"]]["haiku_union_tags"] += 1
            langs[r["target_language"]]["both_haiku_pass"] += t in h1 and t in h2
            langs[r["target_language"]]["jev_positive"] += t in r["jev_v3_tags"]
        langs[r["target_language"]]["jev_tags"] += len(r["jev_v3_tags"])
        langs[r["target_language"]]["items"] += 1
        langs[r["target_language"]]["jev_not_classified"] += r["jev_v3_status"] != "classified"
    metrics = {
        "experiment": "C0.6.2",
        "n_items": len(rows),
        "classifier_summary": {
            "haiku_pass1": {
                "classified": sum(r["haiku_pass1_status"] == "classified" for r in rows),
                "tags": sum(len(r["haiku_pass1_tags"]) for r in rows),
                "status_counts": dict(Counter(r["haiku_pass1_status"] for r in rows)),
            },
            "haiku_pass2": {
                "classified": sum(r["haiku_pass2_status"] == "classified" for r in rows),
                "tags": sum(len(r["haiku_pass2_tags"]) for r in rows),
                "status_counts": dict(Counter(r["haiku_pass2_status"] for r in rows)),
            },
            "jev_v3": {
                "classified": sum(r["jev_v3_status"] == "classified" for r in rows),
                "tags": sum(len(r["jev_v3_tags"]) for r in rows),
                "status_counts": dict(Counter(r["jev_v3_status"] for r in rows)),
                "reasons_when_not_classified": dict(
                    Counter(
                        r["jev_v3_evidence"].get("reason")
                        for r in rows
                        if r["jev_v3_status"] != "classified"
                    )
                ),
                "result_source": dict(Counter(r["jev_result_source"] for r in rows)),
            },
        },
        "jev_by_target_language": {k: dict(v) for k, v in sorted(langs.items())},
        "jev_by_direction": {
            d: {
                "items": sum(r["direction"] == d for r in rows),
                "classified": sum(
                    r["direction"] == d and r["jev_v3_status"] == "classified" for r in rows
                ),
                "tags": sum(len(r["jev_v3_tags"]) for r in rows if r["direction"] == d),
            }
            for d in sorted({r["direction"] for r in rows})
        },
        "jev_by_dataset": {
            d: {
                "items": sum(r["dataset"] == d for r in rows),
                "classified": sum(
                    r["dataset"] == d and r["jev_v3_status"] == "classified" for r in rows
                ),
                "tags": sum(len(r["jev_v3_tags"]) for r in rows if r["dataset"] == d),
            }
            for d in sorted({r["dataset"] for r in rows})
        },
        "jev_tag_distribution": dict(
            Counter(t for r in rows for t in r["jev_v3_tags"]).most_common()
        ),
        "haiku_pass_to_pass": sm["S0a_haiku_pass1"]["agreement_vs_haiku_pass2"],
        "strategies": sm,
        "cell_agreement": kappa,
        "routing_c062_census_eval": routing,
        "routing_c061_predicates_pass1_vs_jev": routing61,
        "jev_state_of_haiku_tags": {k: dict(v) for k, v in breakdown.items()},
        "s4_tier_counts": dict(sorted(tier_counts.items())),
        "haiku_evidence_role_vs_jev_state": {k: dict(v) for k, v in role.items()},
        "relations_summary": dict(Counter(v["relation"] for v in relations.values())),
        "cost": costs,
        "routing_config_sha256": c061routing.CONFIG_SHA256,
    }
    write_json(BUNDLE_SRC / "analysis/strategy_metrics.json", metrics)
    # ---------------- financial
    fin = financial_audit(rows)
    write_jsonl(BUNDLE_SRC / "financial/request_ledger.jsonl", fin["ledger_rows"])
    write_json(BUNDLE_SRC / "financial/ledger_audit.json", fin["summary"])
    original = json.loads((ROOT / "data/processed/m1_1_c061/budget_plan.json").read_text("utf-8"))
    ldb = sqlite3.connect(f"file:{ex.LEDGER_DB.as_posix()}?mode=ro", uri=True)
    write_json(
        BUNDLE_SRC / "financial/approved_plan.json",
        {
            "note": "Historical C0.6.1 planning artefact, preserved UNCHANGED (authorized=false there); the execution authorization is the separate record below.",
            "historical_planning_record": {
                **{k: v for k, v in original.items() if k != "plans"},
                "plan": original["plans"][ex.PLAN_KIND],
            },
            "c062_execution_authorization": json.loads(
                ldb.execute("SELECT authorization_json FROM c062_scope").fetchone()[0]
            ),
            "preflight": json.loads((OUT62 / "preflight.json").read_text("utf-8")),
            "run_summary": json.loads((OUT62 / "run-summary.json").read_text("utf-8")),
        },
    )
    return {
        "rows": rows,
        "outs": outs,
        "metrics": metrics,
        "financial": fin,
        "disagreements": dis,
        "relations": relations,
        "psub": psub,
        "comp": comp,
        "obs": obs,
    }


if __name__ == "__main__":
    res = build_all()
    m = res["metrics"]
    print(
        json.dumps(
            {"n": m["n_items"], "financial": res["financial"]["summary"]}, indent=1, default=str
        )
    )
