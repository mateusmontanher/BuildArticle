# ruff: noqa: E501
"""Audit tables and metrics for C0.5.3. V4 values are real or explicitly absent, never simulated.

Absent-value vocabulary (never conflated):
  ``not_run``                 no request exists and none is planned for the item
  ``pending_paid_execution``  planned in the paired sample, awaiting financial authorization
  ``abstained``/``needs_review``  a real decision (V3 or V4) that did not classify
  ``not_applicable``          the field cannot exist (e.g. SLAM-only baseline on STAPLE)
"""

import json
import math
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import export as x3
from buildarticle.data.c052 import protocol as p3
from buildarticle.data.c052.sampling import ordered
from buildarticle.data.c053 import executor as ex
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.c053 import state as st
from buildarticle.data.c053 import structural as sx
from buildarticle.data.identity.canonicalization import canonical_json, sha256

NOT_RUN = "not_run"
PENDING = "pending_paid_execution"
INCOMPLETE = "incomplete_not_executed"  # planned and authorized, but no V4 decision exists
NA = "not_applicable"
V3_TERMINAL = ("classified", "out_of_taxonomy", "ambiguous_requires_review")
V3_NAME = {
    "classified": "classified",
    "out_of_taxonomy": "abstained_oot",
    "ambiguous_requires_review": "abstained_ambiguous",
}
BLIND_COLUMNS = (
    "blind_review_id",
    "source_language",
    "target_language",
    "learner_activity",
    "prompt",
    "target_reference",
    "accepted_translation_count",
    "human_domain_ids",
    "human_subdomain_ids",
    "human_out_of_taxonomy_yes_no",
    "human_uncertainty_or_abstention",
    "reviewer_comments",
)


def j(value: Any) -> str:
    return canonical_json(value)


def make_aliases(
    payload_keys: set[str], staple: list[dict[str, Any]]
) -> tuple[dict[str, str], dict[str, str]]:
    """Same alias scheme as the C0.5.2 bundle, so reviewers can join the two bundles."""
    staple_keys = {x["canonical_item_hash"] for x in staple}
    slam = sorted(payload_keys - staple_keys)
    slam_alias = {k: f"slam-{i:03d}" for i, k in enumerate(ordered(slam, "alias-slam"), 1)}
    staple_alias = {k: f"staple-{i:03d}" for i, k in enumerate(sorted(staple_keys), 1)}
    return slam_alias, staple_alias


def has_v4_ledger(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='c053_results'").fetchone())


# ------------------------------------------------------------------------------- comparison


def sets_relation(a: set[str], b: set[str]) -> str:
    if not a and not b:
        return "both_without_tags"
    if not a:
        return "abstention_to_classification"
    if not b:
        return "classification_to_abstention"
    if a == b:
        return "exact"
    return "partial" if a & b else "disjoint"


def decision_sets(decision: dict[str, Any]) -> tuple[set[str], set[str]]:
    if decision["status"] != "classified":
        return set(), set()
    return set(decision.get("domain_tags", [])), set(decision.get("subdomain_tags", []))


def compare(
    v3: dict[str, Any] | None, v4: dict[str, Any] | None, missing: str = "pending"
) -> dict[str, str]:
    if v3 is None or v4 is None:
        return {
            "classification_changed": missing,
            "domain_agreement": missing,
            "subdomain_agreement": missing,
            "abstention_transition": missing,
        }
    d3, s3 = decision_sets(v3)
    d4, s4 = decision_sets(v4)
    changed = v3["status"] != v4["status"] or s3 != s4
    return {
        "classification_changed": str(changed).lower(),
        "domain_agreement": sets_relation(d3, d4),
        "subdomain_agreement": sets_relation(s3, s4),
        "abstention_transition": f"{V3_NAME[v3['status']]}->{V3_NAME[v4['status']]}",
    }


# -------------------------------------------------------------------------------------- rows


def quality_flags(roles: dict[str, dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    for role, a in roles.items():
        if a["analysis_status"] != "complete":
            flags.append(f"{role}:{a['analysis_status']}")
        if a.get("language_consistency", {}).get("verdict") == "suspect_mismatch":
            flags.append(f"{role}:language_suspect_mismatch")
        if a["coverage"]["content_tokens_with_unspecified_features"] if a.get("coverage") else 0:
            flags.append(f"{role}:unspecified_features")
    src, tgt = roles["source_prompt"], roles["target_reference"]
    if src["signals"] and tgt["signals"]:
        if src["signals"]["negation"]["observed"] != tgt["signals"]["negation"]["observed"]:
            flags.append("conflict:negation_differs_between_source_and_reference")
        # ordered word lists carry no punctuation, so a missing "?" proves nothing there
        if tgt["raw_words"] is None and (
            src["signals"]["interrogative"]["observed"]
            != tgt["signals"]["interrogative"]["observed"]
        ):
            flags.append("conflict:interrogative_differs_between_source_and_reference")
    return flags


def pipeline_versions(roles: dict[str, dict[str, Any]]) -> dict[str, str | None]:
    return {
        role: (f"{a['pipeline']['name']} {a['pipeline']['version']}" if a.get("pipeline") else None)
        for role, a in roles.items()
    }


def build_rows(
    db: sqlite3.Connection,
    *,
    items: dict[str, Any],
    analyses: dict[str, dict[str, dict[str, Any]]],
    v3: dict[str, dict[str, Any]],
    sample: dict[str, Any],
    staple: list[dict[str, Any]],
    anchors: dict[str, str],
    cohort: dict[str, Any],
    fingerprint: str,
    old_tax: jev.Taxonomy,
    payloads: dict[str, str],
    executed: bool,
) -> dict[str, Any]:
    slam_alias, staple_alias = make_aliases(set(payloads), staple)
    aliases = {**slam_alias, **staple_alias}
    in_sample = {r["item_hash"]: r for r in sample["items"]}
    events_by_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in cohort["events"]:
        if e["canonical_item_hash"]:
            events_by_item[e["canonical_item_hash"]].append(e)
    staple_meta = {x["canonical_item_hash"]: x for x in staple}
    master: list[dict[str, Any]] = []
    detail: dict[str, dict[str, Any]] = {}
    for key in sorted(items, key=lambda k: aliases[k]):
        rec = items[key]
        payload = json.loads(rec.payload)
        roles = analyses[key]
        v3_row = v3.get(key)
        v3_decision = v3_row["decision"] if v3_row else None
        sampled = in_sample.get(key)
        v4_row = ex.result_row(db, key, fingerprint) if executed and has_v4_ledger(db) else None
        v4_decision = v4_row["decision"] if v4_row else None
        if v4_decision is not None:
            v4_state = v4_decision["status"]
        elif sampled:
            v4_state = INCOMPLETE if executed else PENDING
        else:
            v4_state = NOT_RUN
        d4, s4 = decision_sets(v4_decision) if v4_decision else (None, None)
        v3_status = v3_decision["status"] if v3_decision else NOT_RUN
        if rec.dataset == "slam":
            v1 = x3.baseline(db, key, rec.payload, jev.VERSIONS)
            v2_ = x3.baseline(db, key, rec.payload, v2.V2)
        else:
            v1 = v2_ = {"status": NA, "tags": (), "scores": None, "subject": None}
        cmp_ = compare(
            v3_decision if sampled else None,
            v4_decision,
            "incomplete" if executed and sampled else "pending",
        )
        row = {
            "item_alias": aliases[key],
            "canonical_item_hash": key,
            "dataset": rec.dataset.upper(),
            "track": rec.track,
            "source_language": payload["source_language"],
            "target_language": payload["target_language"],
            "exercise_type": rec.modality,
            "in_paired_sample": bool(sampled),
            "sample_inclusion": sampled["inclusion"] if sampled else NOT_RUN,
            "sample_cell": sampled["cell"] if sampled else None,
            "sample_weight": sampled["weight"] if sampled else None,
            "anchor_c05x": rec.anchor,
            "v1_status": v1["status"],
            "v1_tags": j(list(v1["tags"])),
            "v2_status": v2_["status"],
            "v2_tags": j(list(v2_["tags"])),
            "v3_protocol_version": "c0.5.2-jev-hier-choice-noul-v3",
            "v3_status": v3_status,
            "v3_reason": v3_decision.get("reason") if v3_decision else None,
            "v3_domains": j(v3_decision.get("domain_tags", [])) if v3_decision else None,
            "v3_subdomains": j(v3_decision.get("subdomain_tags", [])) if v3_decision else None,
            "v3_all_tags": j(v3_decision.get("subdomain_tags", [])) if v3_decision else None,
            "v3_scores": j(v3_decision.get("trace")) if v3_decision else None,
            "spacy_analysis_status": j({r: a["analysis_status"] for r, a in roles.items()}),
            "spacy_source_signals": j(roles["source_prompt"]["signals"]),
            "spacy_target_signals": j(roles["target_reference"]["signals"]),
            "spacy_pipeline_versions": j(pipeline_versions(roles)),
            "spacy_quality_flags": j(quality_flags(roles)),
            "v4_protocol_version": st.PROTOCOL_V4,
            "v4_status": v4_state,
            "v4_reason": v4_decision.get("reason") if v4_decision else None,
            "v4_domains": j(sorted(d4)) if d4 is not None else None,
            "v4_subdomains": j(sorted(s4)) if s4 is not None else None,
            "v4_all_tags": j(sorted(s4)) if s4 is not None else None,
            "v4_scores": j(v4_decision.get("trace")) if v4_decision else None,
            **cmp_,
            "review_status": "pending_human_review",
            "blind_review_id": None,
            "slam_occurrences": len(events_by_item.get(key, [])) if rec.dataset == "slam" else None,
            "language_direction": rec.direction,
            "prompt": payload["prompt_normalized"],
            "reference_shown_to_jev": x3.reference_text(
                p3.evidence_state(rec.payload, rec.dataset)
            ),
        }
        master.append(row)
        detail[key] = {
            "row": row,
            "payload": rec.payload,
            "roles": roles,
            "v3": v3_decision,
            "v4": v4_decision,
            "dataset": rec.dataset,
            "staple": staple_meta.get(key),
        }
    return {"master": master, "detail": detail, "aliases": aliases}


def blind_rows(
    built: dict[str, Any], items: dict[str, Any], per_dataset: int = 30
) -> list[dict[str, Any]]:
    """Blind review sample from the paired sample, chosen without labels, scores or outcomes."""
    master = built["master"]
    chosen: list[dict[str, Any]] = []
    for dataset in ("SLAM", "STAPLE"):
        pool = [r for r in master if r["dataset"] == dataset and r["in_paired_sample"]]
        groups: dict[str, list[str]] = defaultdict(list)
        for r in pool:
            short = len(r["prompt"].split()) <= 3
            groups[f"{r['track']}:{r['exercise_type']}:{short}"].append(r["canonical_item_hash"])
        ranked = [ordered(v, f"c053-blind:{k}") for k, v in sorted(groups.items())]
        order: list[str] = []
        for i in range(max(map(len, ranked), default=0)):
            order.extend(g[i] for g in ranked if i < len(g))
        picked = set(order[:per_dataset])
        chosen.extend(r for r in pool if r["canonical_item_hash"] in picked)
    ids = {
        r["canonical_item_hash"]: f"rv-{i:03d}"
        for i, r in enumerate(
            sorted(chosen, key=lambda r: sha256(f"c053-blind-order|{r['canonical_item_hash']}")), 1
        )
    }
    out = []
    for r in sorted(chosen, key=lambda r: ids[r["canonical_item_hash"]]):
        payload = json.loads(items[r["canonical_item_hash"]].payload)
        state = p3.evidence_state(items[r["canonical_item_hash"]].payload, r["dataset"].lower())
        r["blind_review_id"] = ids[r["canonical_item_hash"]]
        out.append(
            {
                "blind_review_id": ids[r["canonical_item_hash"]],
                "source_language": payload["source_language"],
                "target_language": payload["target_language"],
                "learner_activity": state["task"]["learner_activity"],
                "prompt": state["prompt"],
                "target_reference": x3.reference_text(state),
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
    return out


# ------------------------------------------------------------------------------------ tables


def slam_event_rows(built: dict[str, Any], cohort: dict[str, Any]) -> list[dict[str, Any]]:
    by_hash = {r["canonical_item_hash"]: r for r in built["master"] if r["dataset"] == "SLAM"}
    rows = []
    for e in sorted(
        cohort["events"], key=lambda e: (e["student_alias"], e["day_relative"], e["sequence_index"])
    ):
        m = by_hash.get(e["canonical_item_hash"]) if e["canonical_item_hash"] else None
        rows.append(
            {
                "student_alias": e["student_alias"],
                "track": e["track"],
                "day_relative": e["day_relative"],
                "sequence_index": e["sequence_index"],
                "session_index": e["session_index"],
                "event_id_alias": e["event_id_alias"],
                "item_alias": m["item_alias"] if m else None,
                "canonical_item_hash": e["canonical_item_hash"],
                "exercise_type": e["exercise_type"],
                "mapping_status": e["mapping_status"],
                "spacy_analysis_status": m["spacy_analysis_status"]
                if m
                else "insufficient_source_evidence",
                "v3_status": m["v3_status"] if m else "insufficient_source_evidence",
                "v3_all_tags": m["v3_all_tags"] if m else "[]",
                "v4_status": m["v4_status"] if m else "insufficient_source_evidence",
                "v4_all_tags": m["v4_all_tags"] if m else "[]",
                "y_exercise_descriptive_only": e["y_exercise"],
                "response_time": e["response_time"],
            }
        )
    return rows


def staple_rows(built: dict[str, Any], payloads: dict[str, str]) -> list[dict[str, Any]]:
    rows = []
    for key, d in sorted(built["detail"].items(), key=lambda kv: kv[1]["row"]["item_alias"]):
        if d["dataset"] != "staple":
            continue
        x, m = d["staple"], d["row"]
        item = json.loads(payloads[key])
        tgt = d["roles"]["target_reference"]
        rows.append(
            {
                "item_alias": m["item_alias"],
                "exercise_id": f"staple:en_pt:{x['source_native_id']}",
                "canonical_item_hash": key,
                "prompt": m["prompt"],
                "accepted_translation_count": len(item["reference_material_normalized"]),
                "accepted_translations_sha256": sha256(
                    canonical_json(item["reference_material_normalized"])
                ),
                "designated_reference_index": tgt["construction_meta"]["designated_index"],
                "designated_reference_text": tgt["raw_text"],
                "other_accepted_translations_analysed": False,
                "partition": x["partition"],
                "source_file": x["source_file"],
                "source_line": x["source_line"],
                "blind_gold_provenance": x["blind_gold_provenance"],
                "spacy_analysis_status": m["spacy_analysis_status"],
                "v3_status": m["v3_status"],
                "v3_subdomains": m["v3_subdomains"],
                "v4_status": m["v4_status"],
                "v4_subdomains": m["v4_subdomains"],
                "retrievable_by_subdomain_v3": bool(json.loads(m["v3_subdomains"] or "[]")),
                "blind_review_id": m["blind_review_id"],
            }
        )
    return rows


# ------------------------------------------------------------------------------------ metrics


def pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 4) if b else None


def sign_test_p(b: int, c: int) -> float | None:
    """Exact two-sided binomial sign test on discordant pairs (descriptive only)."""
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return float(round(min(1.0, 2 * tail), 6))


def spacy_metrics(
    items: dict[str, Any],
    analyses: dict[str, dict[str, dict[str, Any]]],
    stats: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    by_lang: dict[str, dict[str, Any]] = {}
    for lang in ("en", "es", "fr", "pt"):
        segs = [a for roles in analyses.values() for a in roles.values() if a["language"] == lang]
        content = [t for a in segs for t in a["tokens"] if t["pos"] not in lg.CONTENT_EXCLUDED]
        needing = [t for t in content if lg.expected_features(lang, t["pos"], t["morph"])]
        by_lang[lang] = {
            "model_available": manifest["languages"][lang]["available"],
            "segments": len(segs),
            "status": dict(Counter(a["analysis_status"] for a in segs)),
            "analysed_pct": pct(sum(lg.usable(a) for a in segs), len(segs)),
            "content_tokens": len(content),
            "content_tokens_with_unspecified_expected_features": sum(
                bool(t["unspecified"]) for t in needing
            ),
            "unspecified_feature_pct": pct(
                sum(bool(t["unspecified"]) for t in needing), len(needing)
            ),
            "unusable_dependency_parse_segments": sum(
                a["analysis_status"] == "partial_no_usable_parse" for a in segs
            ),
            "short_text_segments": sum(a["analysis_status"] == "partial_short_text" for a in segs),
            "language_suspect_mismatch": sum(
                a["language_consistency"]["verdict"] == "suspect_mismatch" for a in segs
            ),
            "language_indeterminate": sum(
                a["language_consistency"]["verdict"] == "indeterminate" for a in segs
            ),
        }
    freq: Counter[str] = Counter()
    for roles in analyses.values():
        for role, a in roles.items():
            s = a["signals"]
            if s is None:
                continue
            for name in (
                "verbs",
                "verbal_periphrasis",
                "subject_verb_agreement",
                "noun_phrases",
                "pronouns",
                "determiners",
                "prepositions",
                "numerals",
            ):
                if isinstance(s[name], list):
                    freq[f"{role}:{name}"] += 1
            freq[f"{role}:negation"] += s["negation"]["observed"]
            freq[f"{role}:interrogative"] += s["interrogative"]["observed"]
            for v in s["verbs"] if isinstance(s["verbs"], list) else []:
                freq[f"{role}:tense={v.get('tense', 'unspecified')}"] += 1
            agree = s["subject_verb_agreement"]
            for a_ in agree if isinstance(agree, list) else []:
                freq[f"{role}:subject_verb_agreement={a_['number']}"] += 1
    flags = Counter(f for roles in analyses.values() for f in quality_flags(roles))
    n_items = len(analyses)
    return {
        "items_analysed": n_items,
        "segments": sum(len(r) for r in analyses.values()),
        "pass_statistics": stats,
        "by_language": by_lang,
        "signal_frequency_in_items": dict(sorted(freq.items())),
        "quality_flags": dict(sorted(flags.items())),
        "items_with_evidence_conflict": sum(
            any(f.startswith("conflict:") for f in quality_flags(r)) for r in analyses.values()
        ),
        "items_with_source_reference_language_suspect": sum(
            any(a["language_consistency"]["verdict"] == "suspect_mismatch" for a in r.values())
            for r in analyses.values()
        ),
        "items_failed_or_fallback": sum(
            not all(lg.usable(a) for a in r.values()) for r in analyses.values()
        ),
        "model_availability": {k: v["available"] for k, v in manifest["languages"].items()},
    }


def paired_metrics(
    detail: dict[str, Any], sample: dict[str, Any], executed: bool
) -> dict[str, Any]:
    paired = [d for d in detail.values() if d["row"]["in_paired_sample"]]
    base: dict[str, Any] = {
        "status": "executed" if executed else "PENDING",
        "paired_items_planned": len(paired),
        "note": "Only items with both a cached V3 decision and a real V4 decision are compared; nothing is simulated.",
    }
    done = [d for d in paired if d["v4"] is not None]
    base["paired_items_with_v4"] = len(done)
    if not done:
        base["v3_reference_on_planned_items"] = {
            "classified": sum(d["v3"]["status"] == "classified" for d in paired),
            "ambiguous": sum(d["v3"]["status"] == "ambiguous_requires_review" for d in paired),
            "out_of_taxonomy": sum(d["v3"]["status"] == "out_of_taxonomy" for d in paired),
        }
        return base
    weights = {d["row"]["canonical_item_hash"]: d["row"]["sample_weight"] for d in done}

    def cover(side: str, rows: list[dict[str, Any]]) -> float | None:
        return pct(sum(d[side]["status"] == "classified" for d in rows), len(rows))

    def wcover(side: str) -> float | None:
        total = sum(weights.values())
        got = sum(
            weights[d["row"]["canonical_item_hash"]]
            for d in done
            if d[side]["status"] == "classified"
        )
        return round(100 * got / total, 4) if total else None

    transitions = Counter(f"{d['v3']['status']}->{d['v4']['status']}" for d in done)
    b = sum(d["v3"]["status"] != "classified" and d["v4"]["status"] == "classified" for d in done)
    c = sum(d["v3"]["status"] == "classified" and d["v4"]["status"] != "classified" for d in done)
    jacc: list[float] = []
    for d in done:
        s3, s4 = set(d["v3"].get("subdomain_tags", [])), set(d["v4"].get("subdomain_tags", []))
        if s3 or s4:
            jacc.append(len(s3 & s4) / len(s3 | s4))

    def group(field: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for value in sorted({d["row"][field] for d in done}):
            rows = [d for d in done if d["row"][field] == value]
            out[value] = {
                "items": len(rows),
                "v3_classified_pct": cover("v3", rows),
                "v4_classified_pct": cover("v4", rows),
            }
        return out

    near: dict[str, int] = {
        "v3_within_0.05_of_0.70": 0,
        "v4_within_0.05_of_0.70": 0,
        "v3_within_0.05_of_0.30": 0,
        "v4_within_0.05_of_0.30": 0,
    }
    for d in done:
        for side in ("v3", "v4"):
            tr = d[side].get("trace", {})
            scores = list(tr.get("domain_noul", {}).values()) + list(
                tr.get("sub_noul", {}).values()
            )
            near[f"{side}_within_0.05_of_0.70"] += sum(abs(s - 0.70) < 0.05 for s in scores)
            near[f"{side}_within_0.05_of_0.30"] += sum(abs(s - 0.30) < 0.05 for s in scores)
    regressions = [
        {
            "item_alias": d["row"]["item_alias"],
            "prompt": d["row"]["prompt"],
            "v3": [d["v3"]["status"], d["v3"].get("subdomain_tags")],
            "v4": [d["v4"]["status"], d["v4"].get("reason"), d["v4"].get("subdomain_tags")],
            "kind": "v3_classified_v4_not"
            if d["v3"]["status"] == "classified"
            else "v4_tag_without_v3_support",
        }
        for d in done
        if (d["v3"]["status"] == "classified" and d["v4"]["status"] != "classified")
        or (
            set(d["v4"].get("subdomain_tags", [])) - set(d["v3"].get("subdomain_tags", []))
            and d["v3"]["status"] == "classified"
        )
    ]
    modality: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for d in done:
        if d["dataset"] == "slam":
            r = d["row"]
            modality[(r["language_direction"], r["prompt"], r["reference_shown_to_jev"])].append(d)
    pairs = [g for g in modality.values() if len({d["row"]["exercise_type"] for d in g}) > 1]
    base.update(
        {
            "coverage_v3_pct": cover("v3", done),
            "coverage_v4_pct": cover("v4", done),
            "coverage_v3_weighted_to_population_pct": wcover("v3"),
            "coverage_v4_weighted_to_population_pct": wcover("v4"),
            "status_transitions": dict(transitions),
            "discordant_pairs": {
                "v4_gains_classification": b,
                "v4_loses_classification": c,
                "exact_sign_test_p_descriptive": sign_test_p(b, c),
            },
            "domain_agreement": dict(Counter(d["row"]["domain_agreement"] for d in done)),
            "subdomain_agreement": dict(Counter(d["row"]["subdomain_agreement"] for d in done)),
            "mean_subdomain_jaccard_when_any_tag": round(sum(jacc) / len(jacc), 4)
            if jacc
            else None,
            "multilabel_pct_v3": pct(
                sum(len(d["v3"].get("subdomain_tags", [])) > 1 for d in done), len(done)
            ),
            "multilabel_pct_v4": pct(
                sum(len(d["v4"].get("subdomain_tags", [])) > 1 for d in done), len(done)
            ),
            "out_of_taxonomy_pct_v3": pct(
                sum(d["v3"]["status"] == "out_of_taxonomy" for d in done), len(done)
            ),
            "out_of_taxonomy_pct_v4": pct(
                sum(d["v4"]["status"] == "out_of_taxonomy" for d in done), len(done)
            ),
            "ambiguous_pct_v3": pct(
                sum(d["v3"]["status"] == "ambiguous_requires_review" for d in done), len(done)
            ),
            "ambiguous_pct_v4": pct(
                sum(d["v4"]["status"] == "ambiguous_requires_review" for d in done), len(done)
            ),
            "by_track": group("track"),
            "by_dataset": group("dataset"),
            "by_direction": group("language_direction"),
            "by_modality": group("exercise_type"),
            "scores_near_thresholds": near,
            "possible_regressions": regressions[:25],
            "possible_regression_count": len(regressions),
            "cross_modality_consistency": {
                "pairs": len(pairs),
                "v3_identical_tags": sum(
                    len({j(g_d["v3"].get("subdomain_tags", [])) for g_d in g}) == 1 for g in pairs
                ),
                "v4_identical_tags": sum(
                    len({j(g_d["v4"].get("subdomain_tags", [])) for g_d in g}) == 1 for g in pairs
                ),
            },
            "interpretation_limit": "Coverage and agreement are descriptive; without independent reference annotation they do not measure pedagogical accuracy.",
        }
    )
    return base


def discovery_records(
    detail: dict[str, Any], items: dict[str, Any], pool: str
) -> list[dict[str, Any]]:
    out = []
    for key, d in sorted(detail.items(), key=lambda kv: kv[1]["row"]["item_alias"]):
        v3 = d["v3"]
        if v3 is None:
            continue
        member = (
            v3["status"] == "out_of_taxonomy"
            if pool == "out_of_taxonomy"
            else v3["status"] != "classified"
        )
        if not member:
            continue
        payload = json.loads(items[key].payload)
        state = p3.evidence_state(items[key].payload, d["dataset"])
        out.append(
            {
                "item_alias": d["row"]["item_alias"],
                "dataset": d["row"]["dataset"],
                "source_language": payload["source_language"],
                "target_language": payload["target_language"],
                "exercise_type": d["row"]["exercise_type"],
                "prompt": d["row"]["prompt"],
                "reference_text": x3.reference_text(state),
                "parent_domain": v3.get("parent_domain"),
                "track": d["row"]["track"],
                "direction": d["row"]["language_direction"],
                "analyses": d["roles"],
                "v3_status": v3["status"],
            }
        )
    return out


def discovery_section(detail: dict[str, Any], items: dict[str, Any]) -> dict[str, Any]:
    primary = discovery_records(detail, items, "out_of_taxonomy")
    exploratory = discovery_records(detail, items, "not_classified")
    result: dict[str, Any] = {
        "primary_pool_out_of_taxonomy": sx.discover_structural(primary, "out_of_taxonomy"),
        "exploratory_pool_v3_not_classified": sx.discover_structural(
            exploratory, "v3_not_classified (out_of_taxonomy + ambiguous)"
        ),
    }
    result["by_dataset_primary"] = dict(Counter(r["dataset"] for r in primary))
    result["states_possible"] = list(sx.STATES)
    result["approved_clusters"] = 0
    return result


def discovery_rows(section: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for pool_key in ("primary_pool_out_of_taxonomy", "exploratory_pool_v3_not_classified"):
        pool = section[pool_key]
        owner: dict[str, dict[str, Any]] = {
            a: c for c in pool.get("clusters", []) for a in c["members"]
        }
        lexical = {
            a: c["candidate_id"]
            for c in pool.get("lexical_baseline_same_items", {}).get("clusters", [])
            for a in c["members"]
        }
        for alias in sorted(set(pool.get("assignment", {})) | set(pool.get("noise", []))):
            c = owner.get(alias)
            rows.append(
                {
                    "pool": pool["pool"],
                    "item_alias": alias,
                    "structural_cluster": c["candidate_id"] if c else "noise_or_unclustered",
                    "review_status": c["review_status"] if c else "not_clustered",
                    "cluster_size": c["size"] if c else None,
                    "cluster_stability": c["stability"] if c else None,
                    "target_pos_patterns": j(c["target_pos_patterns"]) if c else None,
                    "existing_construction_hints": j(c["existing_construction_hints"])
                    if c
                    else None,
                    "apparent_topic_only": c["apparent_topic_only"] if c else None,
                    "structural_cohesion": c["structural_cohesion"] if c else None,
                    "definition": c["definition"] if c else None,
                    "lexical_baseline_cluster": lexical.get(alias),
                }
            )
    return rows
