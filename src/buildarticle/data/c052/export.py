"""Assemble the C0.5.2 audit tables, metrics and request/response evidence.

Nothing here invents results: a protocol without a stored decision is reported as
``pending_paid_execution`` (planned but not yet authorized/executed), ``not_in_plan_budget``
(outside the predetermined budget cut) or ``not_applicable``.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from buildarticle.data import c051_commands as c051
from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import discovery as disc
from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.retrieval import QuestionIndex
from buildarticle.data.c052.sampling import ordered
from buildarticle.data.c052.taxonomy import Crosswalk, Taxonomy
from buildarticle.data.identity.canonicalization import canonical_json

PENDING = "pending_paid_execution"
OUTSIDE = "not_in_plan_budget"
NA = "not_applicable"
TERMINAL_V3 = ("classified", "out_of_taxonomy", "ambiguous_requires_review")


def j(value: Any) -> str:
    return canonical_json(value)


def has_ledger(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='c052_results'").fetchone())


def reference_text(state: dict[str, Any]) -> str:
    ref = state["target_reference"]
    if ref["form"] == "ordered_words":
        return " ".join(ref["ordered_words"])
    return " / ".join(ref["examples"][:3])


def baseline(db: sqlite3.Connection, key: str, payload: str, versions: Any) -> dict[str, Any]:
    try:
        value = c051.label(db, key, payload, versions)
    except ValueError:
        return {"status": "cache_inconsistent", "tags": (), "scores": None, "subject": None}
    if value["status"] == "pending":
        value["status"] = "missing_not_requested"
    return value


def new_protocol(
    db: sqlite3.Connection, key: str, protocol: str, in_plan: bool, executed: bool, ok: bool = True
) -> dict[str, Any]:
    if not ok:
        return {"status": NA}
    row = ex.result_row(db, key, protocol) if executed else None
    if row is None:
        return {"status": PENDING if in_plan else OUTSIDE}
    d = row["decision"]
    return {"status": d["status"], **d}


def operational(v3: dict[str, Any]) -> dict[str, str | None]:
    """Recompute the three offline policies from the stored scores and cross-check P1/P2."""
    if v3.get("status") not in TERMINAL_V3:
        return {"p1": None, "p2": None, "p3": None}
    decision = p.decision_from_json(v3)
    p1, p2 = p.operational_p1(decision), p.operational_p2(decision)
    stored = v3.get("operational") or {}
    if stored and (stored.get("p1_conservative_leaf") != p1 or stored.get("p2_domain_level") != p2):
        raise ValueError("stored operational subject differs from its recomputation")
    return {"p1": p1, "p2": p2, "p3": p.operational_p3(decision)}


def agreement(old_domains: set[str] | None, new: dict[str, Any], crosswalk: Crosswalk) -> str:
    if old_domains is None or new["status"] not in TERMINAL_V3:
        return "pending"
    comparable = crosswalk.comparable_domains()
    mine = {d for d in new.get("domain_tags", []) if d in comparable}
    if new["status"] != "classified":
        return "both_without_tags" if not old_domains else "classification_to_abstention"
    if not old_domains:
        return "abstention_to_classification"
    if not mine:
        return "v3_only_noncomparable_domains"
    if mine == old_domains:
        return "exact_domains"
    return "partial_domains" if mine & old_domains else "disjoint_domains"


def old_projection(value: dict[str, Any], crosswalk: Crosswalk) -> tuple[set[str] | None, set[str]]:
    if value["status"] not in c051.TERMINAL:
        return None, set()
    tags = value["tags"]
    domains = crosswalk.old_to_domain(tags) if value["status"] == "classified" else set()
    sub, _ = crosswalk.old_to_subdomain(tags) if value["status"] == "classified" else (set(), set())
    return domains, sub


def build_rows(
    db: sqlite3.Connection,
    tax: Taxonomy,
    crosswalk: Crosswalk,
    *,
    cohort: dict[str, Any],
    staple: list[dict[str, Any]],
    anchors: dict[str, str],
    payloads: dict[str, str],
    plan: dict[str, Any],
    executed: bool,
) -> dict[str, Any]:
    planned = {b["item_hash"]: b for b in plan["blocks"]}
    events_by_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in cohort["events"]:
        events_by_item[e["evidence_hash"]].append(e)
    slam_hashes = sorted(
        {e["canonical_item_hash"] for e in cohort["events"] if e["canonical_item_hash"]}
        | set(anchors)
    )
    aliases = {k: f"slam-{i:03d}" for i, k in enumerate(ordered(slam_hashes, "alias-slam"), 1)}
    staple_aliases = {
        x["canonical_item_hash"]: f"staple-{i:03d}"
        for i, x in enumerate(
            sorted(staple, key=lambda s: ordered([s["canonical_item_hash"]], "a")[0]), 1
        )
    }
    master: list[dict[str, Any]] = []
    results: dict[str, dict[str, Any]] = {}
    for dataset, keys in (
        ("slam", slam_hashes),
        ("staple", [x["canonical_item_hash"] for x in staple]),
    ):
        for key in keys:
            payload = payloads[key]
            state = p.evidence_state(payload, dataset)  # type: ignore[arg-type]
            item = json.loads(payload)
            alias = aliases[key] if dataset == "slam" else staple_aliases[key]
            events = events_by_item.get(key, [])
            in_plan = key in planned
            block = planned.get(key)
            if dataset == "slam":
                v1 = baseline(db, key, payload, jev.VERSIONS)
                v2_ = baseline(db, key, payload, v2.V2)
            else:
                v1 = v2_ = {"status": NA, "tags": (), "scores": None, "subject": None}
            v3 = new_protocol(db, key, "v3", in_plan, executed)
            ops = operational(v3)
            if not in_plan:
                fl = {"status": OUTSIDE}
            elif block is not None and block["flat"] is None:
                fl = {"status": NA}
            else:
                fl = new_protocol(db, key, "flat", True, executed)
            d1, s1 = old_projection(v1, crosswalk) if dataset == "slam" else (None, set())
            d2, s2 = old_projection(v2_, crosswalk) if dataset == "slam" else (None, set())
            paired = (
                dataset == "slam"
                and v1["status"] in c051.TERMINAL
                and v2_["status"] in c051.TERMINAL
                and v3["status"] in TERMINAL_V3
            )
            noncomparable = (
                sorted(set(v3.get("domain_tags", [])) - crosswalk.comparable_domains())
                if v3["status"] == "classified"
                else []
            )
            abstention = (
                v3["reason"]
                if v3["status"] in ("out_of_taxonomy", "ambiguous_requires_review")
                else None
            )
            row = {
                "dataset": dataset.upper(),
                "track": (
                    events[0]["track"]
                    if events
                    else ("en_es" if item["target_language"] == "en" else "fr_en")
                )
                if dataset == "slam"
                else "en_pt",
                "language_direction": f"{item['source_language']}>{item['target_language']}",
                "item_alias": alias,
                "canonical_item_hash": key,
                "exercise_type": item["exercise_type"],
                "prompt": item["prompt_normalized"],
                "reference_shown_to_jev": reference_text(state),
                "linguistic_evidence_sent_to_jev": j(state),
                "cohort_member": bool(events),
                "anchor_c05x": key in anchors,
                "plan_selected": in_plan,
                "flat_ablation_selected": bool(block and block["flat"]),
                "paired_evaluation_v1_v2_v3": paired,
                "v1_protocol_version": jev.PROTOCOL,
                "v1_status": v1["status"],
                "v1_tags": j(list(v1["tags"])),
                "v1_scores": j(v1["scores"]),
                "v1_reason": v1.get("reason"),
                "v1_operational_subject": v1["subject"],
                "v2_protocol_version": v2.V2.protocol,
                "v2_status": v2_["status"],
                "v2_tags": j(list(v2_["tags"])),
                "v2_scores": j(v2_["scores"]),
                "v2_reason": v2_.get("reason"),
                "v2_operational_subject": v2_["subject"],
                "v3_protocol_version": p.PROTOCOL_V3,
                "v3_status": v3["status"],
                "v3_domains": j(v3.get("domain_tags", [])),
                "v3_subdomains": j(v3.get("subdomain_tags", [])),
                "v3_scores": j(v3.get("trace")),
                "v3_reason": v3.get("reason"),
                "v3_out_of_taxonomy_level": v3.get("out_of_taxonomy_level"),
                "v3_parent_domain_for_discovery": v3.get("parent_domain"),
                "v3_operational_p1_leaf": ops["p1"],
                "v3_operational_p2_domain": ops["p2"],
                "v3_operational_p3_domain_dominance": ops["p3"],
                "flat_ablation_protocol_version": p.PROTOCOL_FLAT,
                "flat_ablation_status": fl["status"],
                "flat_ablation_subdomains": j(fl.get("subdomain_tags", [])),
                "flat_ablation_scores": j(fl.get("trace")),
                "crosswalk_v1_domains": j(sorted(d1)) if d1 is not None else None,
                "crosswalk_v2_domains": j(sorted(d2)) if d2 is not None else None,
                "crosswalk_v1_exact_subdomains": j(sorted(s1)),
                "crosswalk_v2_exact_subdomains": j(sorted(s2)),
                "v1_vs_v3_domain_agreement": agreement(d1, v3, crosswalk),
                "v2_vs_v3_domain_agreement": agreement(d2, v3, crosswalk),
                "v3_noncomparable_domains": j(noncomparable),
                "abstention_reason": abstention,
                "operational_subject_available_v1": bool(v1["subject"]),
                "operational_subject_available_v2": bool(v2_["subject"]),
                "operational_subject_available_v3_p1": bool(ops["p1"]),
                "operational_subject_available_v3_p2": bool(ops["p2"]),
                "operational_subject_available_v3_p3": bool(ops["p3"]),
                "slam_occurrences": len(events) if dataset == "slam" else None,
                "slam_distinct_students": len({e["student_alias"] for e in events})
                if dataset == "slam"
                else None,
                "source_provenance": j(
                    {
                        "dataset": dataset,
                        "cohort": "c052" if events else None,
                        "anchor_from": "C0.5/C0.5.1" if key in anchors else None,
                    }
                    if dataset == "slam"
                    else {
                        k: next(x for x in staple if x["canonical_item_hash"] == key)[k]
                        for k in (
                            "partition",
                            "source_file",
                            "source_digest",
                            "source_line",
                            "evidence_used",
                            "blind_gold_provenance",
                        )
                    }
                ),
                "human_review_status": "pending",
                "blind_review_id": None,
            }
            master.append(row)
            results[key] = {
                "v1": v1,
                "v2": v2_,
                "v3": v3,
                "flat": fl,
                "alias": alias,
                "dataset": dataset,
                "state": state,
                "events": events,
            }
    return {
        "master": master,
        "results": results,
        "aliases": aliases,
        "staple_aliases": staple_aliases,
    }


def blind_sample(master: list[dict[str, Any]], per_dataset: int = 30) -> list[dict[str, Any]]:
    """Stratified blind-review sample chosen BEFORE and independently of any label."""
    chosen: list[dict[str, Any]] = []
    for dataset in ("SLAM", "STAPLE"):
        pool = [r for r in master if r["dataset"] == dataset and r["plan_selected"]]
        groups: dict[str, list[str]] = defaultdict(list)
        for r in pool:
            short = len(r["prompt"].split()) <= 3
            groups[f"{r['track']}:{r['exercise_type']}:{short}"].append(r["canonical_item_hash"])
        order: list[str] = []
        ranked = [ordered(v, f"blind:{k}") for k, v in sorted(groups.items())]
        for i in range(max(map(len, ranked), default=0)):
            order.extend(g[i] for g in ranked if i < len(g))
        chosen.extend(
            r for key in order[:per_dataset] for r in pool if r["canonical_item_hash"] == key
        )
    ids = {
        r["canonical_item_hash"]: f"rv-{i:03d}"
        for i, r in enumerate(
            sorted(chosen, key=lambda r: ordered([r["canonical_item_hash"]], "blind-order")[0]), 1
        )
    }
    rows = []
    for r in sorted(chosen, key=lambda r: ids[r["canonical_item_hash"]]):
        state = json.loads(r["linguistic_evidence_sent_to_jev"])
        r["blind_review_id"] = ids[r["canonical_item_hash"]]
        rows.append(
            {
                "blind_review_id": ids[r["canonical_item_hash"]],
                "source_language": state["task"]["source_language"],
                "target_language": state["task"]["target_language"],
                "learner_activity": state["task"]["learner_activity"],
                "prompt": state["prompt"],
                "target_reference": reference_text(state),
                "accepted_translation_count": state["target_reference"].get(
                    "accepted_translation_count", ""
                ),
                "human_domain_ids": "",
                "human_subdomain_ids": "",
                "human_out_of_taxonomy_yes_no": "",
                "human_uncertainty_or_abstention": "",
                "reviewer_comments": "",
            }
        )
    return rows


def metrics_for(
    db: sqlite3.Connection,
    tax: Taxonomy,
    crosswalk: Crosswalk,
    built: dict[str, Any],
    cohort: dict[str, Any],
    plan: dict[str, Any],
    executed: bool,
    cohort_summary: dict[str, Any],
    staple_meta: list[dict[str, Any]],
) -> dict[str, Any]:
    master = built["master"]

    def pct(a: int, b: int) -> float | None:
        return round(100 * a / b, 4) if b else None

    out: dict[str, Any] = {"execution_status": "executed" if executed else PENDING}
    # ---- A. semantic classification
    sem: dict[str, Any] = {}
    for dataset in ("SLAM", "STAPLE"):
        rows = [r for r in master if r["dataset"] == dataset]
        done = [r for r in rows if r["v3_status"] in TERMINAL_V3]
        n = len(done)
        sem[dataset] = {
            "items_total": len(rows),
            "items_in_plan": sum(r["plan_selected"] for r in rows),
            "items_with_v3": n,
            "v3_status": dict(Counter(r["v3_status"] for r in rows)),
            "item_coverage_pct": pct(sum(r["v3_status"] == "classified" for r in done), n),
            "domain_coverage_pct": pct(sum(json.loads(r["v3_domains"]) != [] for r in done), n),
            "subdomain_coverage_pct": pct(
                sum(json.loads(r["v3_subdomains"]) != [] for r in done), n
            ),
            "multilabel_subdomain_pct": pct(
                sum(len(json.loads(r["v3_subdomains"])) > 1 for r in done), n
            ),
            "multidomain_pct": pct(sum(len(json.loads(r["v3_domains"])) > 1 for r in done), n),
            "abstention_by_reason": dict(
                Counter(r["abstention_reason"] for r in done if r["abstention_reason"])
            ),
            "out_of_taxonomy_pct": pct(sum(r["v3_status"] == "out_of_taxonomy" for r in done), n),
            "subdomain_counts": dict(
                Counter(s for r in done for s in json.loads(r["v3_subdomains"]))
            ),
            "domain_counts": dict(Counter(d for r in done for d in json.loads(r["v3_domains"]))),
        }
    paired = [r for r in master if r["paired_evaluation_v1_v2_v3"]]
    comp: dict[str, Any] = {"paired_items": len(paired)}
    for name in ("v1", "v2"):
        comp[f"{name}_vs_v3_agreement"] = dict(
            Counter(r[f"{name}_vs_v3_domain_agreement"] for r in paired)
        )
        comp[f"{name}_classified"] = sum(r[f"{name}_status"] == "classified" for r in paired)
    comp["v3_classified"] = sum(r["v3_status"] == "classified" for r in paired)
    comp["v1_v3_agreement_all_items_with_both"] = dict(
        Counter(
            r["v1_vs_v3_domain_agreement"]
            for r in master
            if r["dataset"] == "SLAM"
            and r["v3_status"] in TERMINAL_V3
            and r["v1_status"] in c051.TERMINAL
        )
    )
    comp["v3_noncomparable_domain_tags"] = sum(
        json.loads(r["v3_noncomparable_domains"]) != [] for r in paired
    )
    flat_rows = [r for r in paired if r["flat_ablation_status"] in TERMINAL_V3]
    comp["flat_ablation_items"] = len(flat_rows)
    comp["flat_vs_v3_subdomain_tag_equal"] = sum(
        r["flat_ablation_subdomains"] == r["v3_subdomains"] for r in flat_rows
    )
    comp["flat_vs_v3_status_equal"] = sum(
        r["flat_ablation_status"] == r["v3_status"] for r in flat_rows
    )
    changes = ("disjoint_domains", "classification_to_abstention")
    comp["consequential_disagreements"] = [
        {
            "item_alias": r["item_alias"],
            "prompt": r["prompt"],
            "v1": [r["v1_status"], json.loads(r["v1_tags"])],
            "v2": [r["v2_status"], json.loads(r["v2_tags"])],
            "v3": [r["v3_status"], json.loads(r["v3_domains"]), json.loads(r["v3_subdomains"])],
            "v1_vs_v3": r["v1_vs_v3_domain_agreement"],
            "v2_vs_v3": r["v2_vs_v3_domain_agreement"],
        }
        for r in paired
        if r["v1_vs_v3_domain_agreement"] in changes or r["v2_vs_v3_domain_agreement"] in changes
    ][:15]
    out["A_semantic"] = {"v3": sem, "paired": comp, "modality_consistency": _modality(master)}
    # ---- B. operational usefulness (SLAM events)
    events = cohort["events"]
    by_item = {r["canonical_item_hash"]: r for r in master if r["dataset"] == "SLAM"}
    op: dict[str, Any] = {"events_total": len(events)}
    labeled = [
        e
        for e in events
        if e["canonical_item_hash"] in by_item
        and by_item[e["canonical_item_hash"]]["v3_status"] in TERMINAL_V3
    ]
    op["events_with_v3_label"] = len(labeled)
    for policy, field in (
        ("v3_p1_conservative_leaf", "v3_operational_p1_leaf"),
        ("v3_p2_domain_level", "v3_operational_p2_domain"),
        ("v3_p3_domain_dominance", "v3_operational_p3_domain_dominance"),
    ):
        cov = [e for e in labeled if by_item[e["canonical_item_hash"]][field]]
        unc = [e for e in labeled if not by_item[e["canonical_item_hash"]][field]]
        op[policy] = {
            "events_covered": len(cov),
            "pct_of_labeled_events": pct(len(cov), len(labeled)),
            "pct_of_all_cohort_events": pct(len(cov), len(events)),
            "by_track": {
                t: pct(sum(e["track"] == t for e in cov), sum(e["track"] == t for e in labeled))
                for t in ("en_es", "fr_en")
            },
            "descriptive_error_rate_covered": _rate(cov),
            "descriptive_error_rate_uncovered": _rate(unc),
        }
    op["tags_vs_operational"] = {
        "events_with_any_domain_tag": sum(
            json.loads(by_item[e["canonical_item_hash"]]["v3_domains"]) != [] for e in labeled
        ),
        "events_with_subdomain_tag": sum(
            json.loads(by_item[e["canonical_item_hash"]]["v3_subdomains"]) != [] for e in labeled
        ),
        "events_with_p1_subject": sum(
            bool(by_item[e["canonical_item_hash"]]["v3_operational_p1_leaf"]) for e in labeled
        ),
        "events_with_p2_subject": sum(
            bool(by_item[e["canonical_item_hash"]]["v3_operational_p2_domain"]) for e in labeled
        ),
        "events_with_p3_subject": sum(
            bool(by_item[e["canonical_item_hash"]]["v3_operational_p3_domain_dominance"])
            for e in labeled
        ),
    }
    paired_hashes = {r["canonical_item_hash"] for r in paired}
    pe = [e for e in events if e["canonical_item_hash"] in paired_hashes]
    op["paired_events"] = len(pe)
    for name, field in (
        ("v1", "v1_operational_subject"),
        ("v2", "v2_operational_subject"),
        ("v3_p1", "v3_operational_p1_leaf"),
        ("v3_p2", "v3_operational_p2_domain"),
        ("v3_p3", "v3_operational_p3_domain_dominance"),
    ):
        op[f"paired_operational_event_coverage_{name}_pct"] = pct(
            sum(bool(by_item[e["canonical_item_hash"]][field]) for e in pe), len(pe)
        )
        op[f"paired_operational_item_coverage_{name}_pct"] = pct(
            sum(bool(r[field]) for r in paired), len(paired)
        )
    op["unclassifiable_listening_events"] = sum(not e["canonical_item_hash"] for e in events)
    # STAPLE retrieval
    staple_rows = [r for r in master if r["dataset"] == "STAPLE"]
    tags = {
        f"staple:en_pt:{x['source_native_id']}": json.loads(
            next(r for r in staple_rows if r["canonical_item_hash"] == x["canonical_item_hash"])[
                "v3_subdomains"
            ]
        )
        for x in staple_meta
    }
    index = QuestionIndex(tax, tags)
    retrieval: dict[str, Any] = {"index": index.coverage() if index.by_exercise else None}
    if index.by_exercise:
        targets = sorted(index.by_subdomain)
        lookups = {s: index.lookup(s, 3).availability for s in targets}
        missing = sorted(set(tax.subject_ids) - set(index.by_subdomain))
        applicable_missing = sorted(
            s
            for s in missing
            if "pt" in next(x for x in tax.subdomains if x.subject_id == s).applicable_languages
        )
        retrieval.update(
            {
                "lookup_availability": dict(Counter(lookups.values())),
                "pt_applicable_subdomains_without_items": applicable_missing,
                "missing_subdomain_handling": index.lookup(applicable_missing[0], 3).availability
                if applicable_missing
                else None,
                "fallback_example": (
                    index.lookup(applicable_missing[0], 3, allow_parent_fallback=True).availability
                    if applicable_missing
                    else None
                ),
                "lesson_duplicate_check": _lesson_check(index),
            }
        )
    else:
        retrieval["status"] = PENDING
    op["staple_retrieval"] = retrieval
    out["B_operational"] = op
    # ---- C. discovery
    items = []
    for r in master:
        if r["v3_status"] == "out_of_taxonomy":
            state = json.loads(r["linguistic_evidence_sent_to_jev"])
            items.append(
                {
                    "item_alias": r["item_alias"],
                    "dataset": r["dataset"],
                    "source_language": state["task"]["source_language"],
                    "target_language": state["task"]["target_language"],
                    "exercise_type": r["exercise_type"],
                    "prompt": r["prompt"],
                    "reference_text": r["reference_shown_to_jev"],
                    "parent_domain": r["v3_parent_domain_for_discovery"],
                    "track": r["track"],
                }
            )
    subs_by_domain = {d.domain_id: [s.subject_id for s in d.subdomains] for d in tax.domains}
    discovery = disc.discover(items, subs_by_domain)
    events_per_item = {
        r["item_alias"]: r["slam_occurrences"] or 0 for r in master if r["dataset"] == "SLAM"
    }
    discovery["coverage_gain_if_all_approved"] = disc.estimated_coverage_gain(
        discovery, events_per_item, len(master), len(events)
    )
    discovery["out_of_taxonomy_by_dataset"] = dict(Counter(i["dataset"] for i in items))
    discovery["out_of_taxonomy_by_level"] = dict(
        Counter(
            r["v3_out_of_taxonomy_level"] for r in master if r["v3_status"] == "out_of_taxonomy"
        )
    )
    out["C_discovery"] = discovery
    out["_discovery_items"] = items
    out["cohort"] = cohort_summary
    return out


def _modality(master: list[dict[str, Any]]) -> dict[str, Any]:
    """Consistency between the same task in two modalities (same prompt, same reference)."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in master:
        if r["dataset"] == "SLAM" and r["v3_status"] in TERMINAL_V3:
            groups[(r["language_direction"], r["prompt"], r["reference_shown_to_jev"])].append(r)
    pairs = [g for g in groups.values() if len({r["exercise_type"] for r in g}) > 1]
    return {
        "modality_pairs": len(pairs),
        "identical_subdomain_tags": sum(len({r["v3_subdomains"] for r in g}) == 1 for g in pairs),
        "identical_status": sum(len({r["v3_status"] for r in g}) == 1 for g in pairs),
        "note": "Same prompt and reference in two modalities; V3 saw identical evidence.",
    }


def _rate(events: list[dict[str, Any]]) -> float | None:
    vals = [e["y_exercise"] for e in events if e["y_exercise"] is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _lesson_check(index: QuestionIndex) -> dict[str, Any]:
    multi = [e for e, s in index.by_exercise.items() if len(s) > 1]
    if not multi:
        return {"multilabel_questions": 0, "duplicates_in_lesson": 0}
    targets = list(index.by_exercise[multi[0]])
    results, used = index.lesson(targets, 5)
    return {
        "multilabel_questions": len(multi),
        "lesson_targets": targets,
        "exercise_ids_used": len(used),
        "duplicates_in_lesson": len(used) - len(set(used)),
    }
