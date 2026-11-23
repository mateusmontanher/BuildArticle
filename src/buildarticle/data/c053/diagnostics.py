# ruff: noqa: E501
"""Stage B diagnostics over REAL paired V3/V4 results (nothing is simulated or inferred).

Everything here is descriptive. Without independent reference annotation none of it measures
pedagogical accuracy; a status change is not an improvement and abstaining is not an error.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

STATUSES = ("classified", "ambiguous_requires_review", "out_of_taxonomy")
SHORT = {
    "classified": "classified",
    "ambiguous_requires_review": "ambiguous",
    "out_of_taxonomy": "out_of_taxonomy",
}
COLUMNS = ("classified", "ambiguous", "out_of_taxonomy", "incomplete")


def tags(decision: dict[str, Any] | None) -> set[str]:
    return set(decision.get("subdomain_tags", [])) if decision else set()


def domains(decision: dict[str, Any] | None) -> set[str]:
    return set(decision.get("domain_tags", [])) if decision else set()


def planned(detail: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in detail.values() if d["row"]["in_paired_sample"]]


def transition_matrix(detail: dict[str, Any]) -> dict[str, Any]:
    """Every planned item exactly once: V3 status (rows) x V4 status or incomplete (columns)."""
    matrix = {SHORT[s]: dict.fromkeys(COLUMNS, 0) for s in STATUSES}
    for d in planned(detail):
        column = SHORT[d["v4"]["status"]] if d["v4"] else "incomplete"
        matrix[SHORT[d["v3"]["status"]]][column] += 1
    total = sum(sum(r.values()) for r in matrix.values())
    return {
        "matrix": matrix,
        "total_items": total,
        "row_totals": {k: sum(v.values()) for k, v in matrix.items()},
    }


def tag_set_changes(detail: dict[str, Any]) -> dict[str, Any]:
    """Among items that stay classified: exact/partial/disjoint tag sets; plus new/removed tag frequency."""
    both = [
        d
        for d in planned(detail)
        if d["v4"] and d["v3"]["status"] == "classified" and d["v4"]["status"] == "classified"
    ]
    relation: Counter[str] = Counter()
    for d in both:
        a, b = tags(d["v3"]), tags(d["v4"])
        relation[
            "exact"
            if a == b
            else "superset_added_only"
            if a < b
            else "subset_removed_only"
            if b < a
            else "partial_overlap"
            if a & b
            else "disjoint"
        ] += 1
    added: Counter[str] = Counter()
    removed: Counter[str] = Counter()
    for d in planned(detail):
        if not d["v4"]:
            continue
        for t in tags(d["v4"]) - tags(d["v3"]):
            added[t] += 1
        for t in tags(d["v3"]) - tags(d["v4"]):
            removed[t] += 1
    dom_rel: Counter[str] = Counter()
    for d in both:
        a, b = domains(d["v3"]), domains(d["v4"])
        dom_rel["exact" if a == b else "partial" if a & b else "disjoint"] += 1
    done = [d for d in planned(detail) if d["v4"]]
    return {
        "items_classified_in_both": len(both),
        "subdomain_tag_set_relation": dict(relation),
        "domain_set_relation": dict(dom_rel),
        "tags_added_by_v4_total_occurrences": sum(added.values()),
        "tags_removed_by_v4_total_occurrences": sum(removed.values()),
        "most_added": added.most_common(8),
        "most_removed": removed.most_common(8),
        "multilabel_items_v3": sum(len(tags(d["v3"])) > 1 for d in done),
        "multilabel_items_v4": sum(len(tags(d["v4"])) > 1 for d in done),
        "mean_tags_per_classified_v3": round(
            sum(len(tags(d["v3"])) for d in done if d["v3"]["status"] == "classified")
            / max(1, sum(d["v3"]["status"] == "classified" for d in done)),
            3,
        ),
        "mean_tags_per_classified_v4": round(
            sum(len(tags(d["v4"])) for d in done if d["v4"]["status"] == "classified")
            / max(1, sum(d["v4"]["status"] == "classified" for d in done)),
            3,
        ),
    }


def pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 2) if b else None


def group_table(detail: dict[str, Any], key: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in planned(detail):
        groups[key(d)].append(d)
    for name, rows in sorted(groups.items()):
        done = [d for d in rows if d["v4"]]
        out[name] = {
            "planned": len(rows),
            "completed": len(done),
            "v3_classified": sum(d["v3"]["status"] == "classified" for d in done),
            "v4_classified": sum(d["v4"]["status"] == "classified" for d in done),
            "v3_ambiguous": sum(d["v3"]["status"] == "ambiguous_requires_review" for d in done),
            "v4_ambiguous": sum(d["v4"]["status"] == "ambiguous_requires_review" for d in done),
            "v3_oot": sum(d["v3"]["status"] == "out_of_taxonomy" for d in done),
            "v4_oot": sum(d["v4"]["status"] == "out_of_taxonomy" for d in done),
            "v3_classified_pct": pct(
                sum(d["v3"]["status"] == "classified" for d in done), len(done)
            ),
            "v4_classified_pct": pct(
                sum(d["v4"]["status"] == "classified" for d in done), len(done)
            ),
            "status_changed": sum(d["v3"]["status"] != d["v4"]["status"] for d in done),
            "tag_set_changed": sum(tags(d["v3"]) != tags(d["v4"]) for d in done),
            "exact_tag_agreement": sum(tags(d["v3"]) == tags(d["v4"]) for d in done),
        }
    return out


def language_tables(detail: dict[str, Any]) -> dict[str, Any]:
    return {
        "by_track": group_table(detail, lambda d: d["row"]["track"]),
        "by_direction_source_to_target": group_table(
            detail, lambda d: d["row"]["language_direction"]
        ),
        "by_target_language": group_table(
            detail, lambda d: d["row"]["language_direction"].split(">")[1]
        ),
        "by_source_language": group_table(
            detail, lambda d: d["row"]["language_direction"].split(">")[0]
        ),
        "by_dataset": group_table(detail, lambda d: d["row"]["dataset"]),
        "by_modality": group_table(detail, lambda d: d["row"]["exercise_type"]),
    }


def spacy_facts(d: dict[str, Any]) -> dict[str, Any]:
    """Facts about the spaCy evidence of one item (no interpretation)."""
    out: dict[str, Any] = {}
    for role, a in d["roles"].items():
        s = a["signals"]
        verbs = s["verbs"] if isinstance(s["verbs"], list) else []
        out[role] = {
            "language": a["language"],
            "status": a["analysis_status"],
            "pos_pattern": s["pos_pattern"],
            "verbs": [
                "/".join(
                    str(v.get(k))
                    for k in ("lemma", "verb_form", "tense", "mood", "person", "number")
                    if v.get(k)
                )
                for v in verbs
            ],
            "negation": s["negation"]["observed"],
            "interrogative": s["interrogative"]["observed"],
            "agreement": s["subject_verb_agreement"]
            if not isinstance(s["subject_verb_agreement"], list)
            else [
                f"{x['subject']}-{x['verb']}:{x['number']}/{x['person']}"
                for x in s["subject_verb_agreement"]
            ],
            "noun_phrases": s["noun_phrases"]
            if not isinstance(s["noun_phrases"], list)
            else [
                f"{x['head']}:gender={x['gender_agreement']},number={x['number_agreement']}"
                for x in s["noun_phrases"]
            ],
            "unspecified_feature_tokens": [t["text"] for t in a["tokens"] if t["unspecified"]],
            "dep_pattern": s["dep_pattern"],
        }
    return out


def key_scores(decision: dict[str, Any] | None) -> dict[str, Any]:
    """Relevant stored scores (>= 0.30 Noul and the leading Choice options). Never invented."""
    if not decision:
        return {}
    trace = decision.get("trace", {})
    out: dict[str, Any] = {}
    dn = {k: round(v, 2) for k, v in trace.get("domain_noul", {}).items() if v >= 0.30}
    sn = {k: round(v, 2) for k, v in trace.get("sub_noul", {}).items() if v >= 0.30}
    if dn:
        out["domain_noul>=0.30"] = dn
    if sn:
        out["subdomain_noul>=0.30"] = sn
    dc = trace.get("domain_choice", {})
    if dc:
        out["domain_choice_top"] = {
            k: round(v, 2) for k, v in sorted(dc.items(), key=lambda kv: -kv[1])[:2]
        }
    if "any" in trace:
        out["any_competency"] = round(trace["any"], 2)
    return out


def classified_regressions(detail: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for d in planned(detail):
        if not d["v4"] or d["v3"]["status"] != "classified":
            continue
        a, b = tags(d["v3"]), tags(d["v4"])
        if d["v4"]["status"] != "classified":
            kind = f"v4_{SHORT[d['v4']['status']]}"
        elif a - b and not (b - a):
            kind = "tags_removed"
        elif b - a and not (a - b):
            kind = "tags_added"
        elif a != b:
            kind = "tags_replaced"
        else:
            continue
        facts = spacy_facts(d)
        rows.append(
            {
                "item_alias": d["row"]["item_alias"],
                "dataset": d["row"]["dataset"],
                "track": d["row"]["track"],
                "kind": kind,
                "v3_tags": sorted(a),
                "v4_tags": sorted(b),
                "v4_status": d["v4"]["status"],
                "short_text_flag": any(f["status"] != "complete" for f in facts.values()),
                "unspecified_tokens": sum(
                    len(f["unspecified_feature_tokens"]) for f in facts.values()
                ),
                "in_blind_review": bool(d["row"]["blind_review_id"]),
            }
        )
    return rows


def v4_label(d: dict[str, Any]) -> str:
    """V4 status, or why there is none (outside the authorized sample vs. planned but incomplete)."""
    if d["v4"]:
        return SHORT[d["v4"]["status"]]
    return "incomplete" if d["row"]["in_paired_sample"] else "not_in_paired_sample"


def open_set_overlay(detail: dict[str, Any], discovery: dict[str, Any]) -> dict[str, Any]:
    """What V4 actually did with the V3 out_of_taxonomy items and with each discovery cluster."""
    by_alias = {d["row"]["item_alias"]: d for d in detail.values()}
    prim = [d for d in planned(detail) if d["v3"]["status"] == "out_of_taxonomy"]
    fate = Counter(SHORT[d["v4"]["status"]] if d["v4"] else "incomplete" for d in prim)
    recovered_tags = Counter(
        t for d in prim if d["v4"] and d["v4"]["status"] == "classified" for t in tags(d["v4"])
    )
    out: dict[str, Any] = {
        "v3_oot_items": len(prim),
        "v4_status_of_v3_oot": dict(fate),
        "v4_tags_assigned_to_v3_oot": recovered_tags.most_common(),
        "still_out_of_taxonomy": sorted(
            d["row"]["item_alias"]
            for d in prim
            if d["v4"] and d["v4"]["status"] == "out_of_taxonomy"
        ),
    }
    clusters: dict[str, Any] = {}
    for pool_key in ("primary_pool_out_of_taxonomy", "exploratory_pool_v3_not_classified"):
        pool = discovery[pool_key]
        if pool.get("status") != "clustered":
            continue
        rows = []
        for family, items in (
            ("structural", pool["clusters"]),
            ("lexical_v3", pool["lexical_baseline_same_items"]["clusters"]),
        ):
            for c in items:
                st = Counter(v4_label(by_alias[a]) for a in c["members"])
                tg = Counter(
                    t for a in c["members"] if by_alias[a]["v4"] for t in tags(by_alias[a]["v4"])
                )
                rows.append(
                    {
                        "family": family,
                        "candidate_id": c["candidate_id"],
                        "members": c["members"],
                        "size": c["size"],
                        "v4_status": dict(st),
                        "top_v4_tags": tg.most_common(3),
                        "review_status": c["review_status"],
                        "apparent_topic_only": c.get(
                            "apparent_topic_only", c.get("topical_cluster_risk")
                        ),
                    }
                )
        noise = pool["noise"]
        clusters[pool_key] = {
            "clusters": rows,
            "noise_items": len(noise),
            "noise_v4_status": dict(Counter(v4_label(by_alias[a]) for a in noise)),
        }
    out["clusters_with_v4_outcome"] = clusters
    return out


def ledger_report(
    db: Any, ceiling_nano_usd: int, planned_items: int, max_requests: int
) -> dict[str, Any]:
    """Reconcile the C0.5.3 ledger: requests, tokens, billing, duplicates, uncertain charges."""
    rows = db.execute("SELECT * FROM c053_requests ORDER BY request_key").fetchall()
    ok = [r for r in rows if r["status"] == "success"]
    keys = Counter((r["item_hash"], r["protocol"], r["stage"]) for r in rows)
    from_responses = 0
    out_from_responses = 0
    for r in ok:
        usage = json.loads(r["response_json"])["usage"]
        from_responses += usage["input_tokens"]
        out_from_responses += usage["output_tokens"]
    billed = sum(r["billed_nano_usd"] or 0 for r in ok)
    uncertain = [r for r in rows if r["status"] == "reserved"]
    failed = [r for r in rows if r["status"] == "failed"]
    items_done = {r["item_hash"] for r in ok}
    return {
        "authorized_ceiling_usd": ceiling_nano_usd / 1e9,
        "requests_recorded": len(rows),
        "successful_requests": len(ok),
        "failed_requests": len(failed),
        "uncertain_charges": len(uncertain),
        "max_requests_authorized": max_requests,
        "input_tokens": sum(r["input_tokens"] or 0 for r in ok),
        "output_tokens": sum(r["output_tokens"] or 0 for r in ok),
        "tokens_reconcile_with_responses": from_responses == sum(r["input_tokens"] or 0 for r in ok)
        and out_from_responses == sum(r["output_tokens"] or 0 for r in ok),
        "billed_usd": billed / 1e9,
        "billed_equals_tokens_x_price": billed == sum((r["input_tokens"] or 0) * 42 for r in ok),
        "remaining_budget_usd": (
            ceiling_nano_usd - billed - sum(r["reserved_nano_usd"] for r in uncertain)
        )
        / 1e9,
        "duplicate_item_stage_requests": sum(v > 1 for v in keys.values()),
        "items_with_at_least_one_request": len(items_done),
        "planned_items": planned_items,
        "reservation_overruns": sum(r["error_code"] == "reservation_exceeded" for r in ok),
        "stage_counts": dict(Counter(r["stage"] for r in ok)),
        "retries": 0,
    }


SELECTION: tuple[tuple[str, str, int, Callable[[dict[str, Any]], bool]], ...] = (
    (
        "oot_to_classified",
        "V3 out_of_taxonomy → V4 classified",
        3,
        lambda d: d["v3"]["status"] == "out_of_taxonomy" and d["v4"]["status"] == "classified",
    ),
    (
        "ambiguous_to_classified",
        "V3 ambiguous → V4 classified",
        3,
        lambda d: (
            d["v3"]["status"] == "ambiguous_requires_review" and d["v4"]["status"] == "classified"
        ),
    ),
    (
        "classified_to_abstention",
        "V3 classified → V4 abstention",
        3,
        lambda d: d["v3"]["status"] == "classified" and d["v4"]["status"] != "classified",
    ),
    (
        "oot_not_recovered",
        "V3 out_of_taxonomy → V4 ainda não classificado (ambiguous ou out_of_taxonomy)",
        2,
        lambda d: d["v3"]["status"] == "out_of_taxonomy" and d["v4"]["status"] != "classified",
    ),
    (
        "tags_differ",
        "classified in both, different tag sets",
        2,
        lambda d: (
            d["v3"]["status"] == "classified"
            and d["v4"]["status"] == "classified"
            and tags(d["v3"]) != tags(d["v4"])
        ),
    ),
    (
        "unchanged_control",
        "unchanged control (classified, same tags)",
        2,
        lambda d: (
            d["v3"]["status"] == "classified"
            and d["v4"]["status"] == "classified"
            and tags(d["v3"]) == tags(d["v4"])
        ),
    ),
    (
        "staple_edge",
        "STAPLE edge case (tags changed or abstained)",
        2,
        lambda d: d["dataset"] == "staple" and tags(d["v3"]) != tags(d["v4"]),
    ),
    (
        "cross_language",
        "source/target spaCy conflict or short-text limitation",
        2,
        lambda d: any(
            f.startswith("conflict:") for f in json.loads(d["row"]["spacy_quality_flags"])
        ),
    ),
)


def select_samples(detail: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deterministic diagnostic selection among COMPLETED items, preferring items outside the blind set."""
    from buildarticle.data.identity.canonicalization import sha256

    pool = [d for d in planned(detail) if d["v4"]]
    chosen: list[dict[str, Any]] = []
    used: set[str] = set()
    report: dict[str, Any] = {}
    for key, title, target, predicate in SELECTION:
        candidates = sorted(
            (d for d in pool if predicate(d) and d["row"]["canonical_item_hash"] not in used),
            key=lambda d: (
                bool(d["row"]["blind_review_id"]),
                sha256(f"c053-sample|{key}|{d['row']['canonical_item_hash']}"),
            ),
        )
        picked = candidates[:target]
        for d in picked:
            used.add(d["row"]["canonical_item_hash"])
            chosen.append({"category": key, "title": title, "detail": d})
        report[key] = {
            "available_unique": len(candidates),
            "selected": len(picked),
            "blind_overlap": sum(bool(d["row"]["blind_review_id"]) for d in picked),
            "observed": bool(candidates),
        }
    return chosen, report


def render_sample(n: int, entry: dict[str, Any]) -> str:
    d = entry["detail"]
    r = d["row"]
    f = spacy_facts(d)
    src, tgt = r["language_direction"].split(">")

    def role(name: str, lang: str) -> str:
        x = f[name]
        bits = [f"status={x['status']}", f"POS={x['pos_pattern']}", f"dep={x['dep_pattern']}"]
        if x["verbs"]:
            bits.append("verbos=" + "; ".join(x["verbs"]))
        bits.append(f"negação={x['negation']}")
        bits.append(f"interrogativa={x['interrogative']}")
        if not isinstance(x["agreement"], str) or x["agreement"] != "none_observed":
            bits.append(f"conc.suj-verbo={x['agreement']}")
        if x["noun_phrases"] not in ("none_observed",):
            bits.append(f"SN={x['noun_phrases']}")
        if x["unspecified_feature_tokens"]:
            bits.append(f"features ausentes em={x['unspecified_feature_tokens']}")
        return f"[{lang}] " + ", ".join(bits)

    def dec(decision: dict[str, Any]) -> str:
        return (
            f"Status: {decision['status']}"
            + (f" ({decision.get('reason')})" if decision.get("reason") else "")
            + f"\n    Domínios: {sorted(domains(decision)) or '—'}"
            + f"\n    Subdomínios: {sorted(tags(decision)) or '—'}"
            + f"\n    Scores relevantes: {json.dumps(key_scores(decision), ensure_ascii=False)}"
        )

    blind = " (ATENÇÃO: item do conjunto de revisão cega)" if r["blind_review_id"] else ""
    return (
        f"**Amostra {n:02d} — {entry['title']}**{blind}\n"
        f"- Item: {r['item_alias']} · Dataset/trilha: {r['dataset']}/{r['track']} · Direção: {src}→{tgt} · Modalidade: {r['exercise_type']}\n"
        f"- Prompt ({src}): {r['prompt']}\n"
        f"- Referência mostrada ao Jev ({tgt}): {r['reference_shown_to_jev']}\n"
        f"- V3: {dec(d['v3'])}\n"
        f"- V4: {dec(d['v4'])}\n"
        f"- Evidência spaCy: {role('source_prompt', src)} | {role('target_reference', tgt)}"
    )
