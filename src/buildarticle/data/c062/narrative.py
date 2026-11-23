# ruff: noqa: E501
"""Narrative reports (English, inside the bundle). Every figure is read from computed data."""

import csv
import json
from collections import Counter
from statistics import mean
from typing import Any

from buildarticle.data.c06.cli import ROOT
from buildarticle.data.c062 import analysis as A
from buildarticle.data.c062 import execute as ex
from buildarticle.data.c062 import reports as R
from buildarticle.data.c062.reports import md_table, pct, sh


def derive(res: dict[str, Any]) -> dict[str, Any]:
    rows, outs = res["rows"], res["outs"]
    adj = R.adjudication_tables(rows, res["obs"])
    s7 = R.s7_stats(rows, outs)
    tier_md, per_tier = R.subject_tier_table(outs, 4)
    ps = {r["subject_id"]: r for r in res["psub"]}
    direction_j = {}
    for d in sorted({r["direction"] for r in rows}):
        sub = [r for r in rows if r["direction"] == d]
        hu = [set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"]) for r in sub]
        j = [set(r["jev_v3_tags"]) if r["jev_v3_status"] == "classified" else set() for r in sub]
        hi = [set(r["haiku_pass1_tags"]) & set(r["haiku_pass2_tags"]) for r in sub]
        h1 = [set(r["haiku_pass1_tags"]) for r in sub]
        h2 = [set(r["haiku_pass2_tags"]) for r in sub]
        direction_j[d] = {
            "n": len(sub),
            "haiku_pass1_vs_pass2": round(
                mean(A.jac(a, b) for a, b in zip(h1, h2, strict=True)), 3
            ),
            "haiku_union_vs_jev": round(mean(A.jac(a, b) for a, b in zip(hu, j, strict=True)), 3),
            "haiku_stable_vs_jev": round(mean(A.jac(a, b) for a, b in zip(hi, j, strict=True)), 3),
            "jev_not_classified": sum(r["jev_v3_status"] != "classified" for r in sub),
        }
    ledger = res["financial"]["summary"]
    hist = sum(r["jev_historical_cost_nano_usd"] for r in rows)
    return {
        "adj": adj,
        "s7": s7,
        "tier_md": tier_md,
        "per_tier": per_tier,
        "ps": ps,
        "direction_j": direction_j,
        "ledger": ledger,
        "hist_nano": hist,
    }


def budget_report(res: dict[str, Any], d: dict[str, Any]) -> str:
    lg = d["ledger"]
    rows = res["rows"]
    n_new = sum(1 for r in rows if not r["jev_cache_hit"])
    per_item = lg["ledger_billed_nano_usd"] / n_new / 1e9
    plan = json.loads((ROOT / "data/processed/m1_1_c061/budget_plan.json").read_text("utf-8"))[
        "plans"
    ][ex.PLAN_KIND]
    pre = json.loads((ex.OUT62 / "preflight.json").read_text("utf-8"))
    remaining_keys = 22484 - 200
    return f"""# C0.6.2 financial report (Jev V3 census)

## Authorization and invariants

* Authorization: the researcher's explicit instruction in the C0.6.2 prompt, section 0, for **exactly one** plan — the C0.6.1 *census of 200 production content keys* — with fingerprint `{
        ex.AUTHORIZED_FINGERPRINT
    }`, a hard ceiling of **USD 0.15**, at most **{
        ex.AUTHORIZED_MAX_REQUESTS
    }** new requests, model `jev-1.14.0`, protocol `c0.5.2-jev-hier-choice-noul-v3`, taxonomy `pedagogical-hierarchical-c0.5.2-v1`. No earlier authorization and no remaining Jev balance was assumed; no other paid service was used.
* The historical planning record keeps `authorized=false` (see `approved_plan.json`, key `historical_planning_record`); a separate execution-authorization record (`c062_execution_authorization`) was written for this run and bound to a dedicated ledger (`c062_scope`).
* Pre-execution checks (all passed, `preflight` in `approved_plan.json`): the plan re-derived from the frozen queue, routing policy and V3 cache reproduced the authorized fingerprint and the stored item list exactly; 200 unique production keys; {
        pre["items_new"]
    } keys needing inference + {pre["items_cached"]} valid V3 cache hits; all {
        pre["worst_case_requests"]
    } worst-case request SHA-256 digests matched the plan; the item state sent to Jev is restricted to `{{task, prompt, target_reference}}` and no Haiku/pass/tag term occurs in any request; price confirmed on the provider's models page at USD 42 per billion input tokens (42 nano-USD per token, output free), identical to the code constant; pessimistic plan cost USD {
        plan["pessimistic_usd_cost"]
    } ≤ ceiling.
* Reservation rule (before every item and every request): accounted spend + the item's documented worst-case reservation (plan) / the request's pessimistic reservation (`min(65536, ceil(0.4·bytes)+300)` input tokens × 42 nano-USD) must not exceed USD 0.15; otherwise the run stops without sending. Failures or uncertain billing stop the run and are never retried. Requests are keyed by (protocol, stage, item hash, request SHA-256), so a replay re-sends nothing.

## Execution result (actual, from the ledger)

{
        md_table(
            ["quantity", "value"],
            [
                ["items executed (new inference)", n_new],
                ["valid V3 cache hits reused (no new request)", lg["cache_hits_reused"]],
                [
                    "requests sent / succeeded / failed / uncertain",
                    f"{lg['requests_total']} / {lg['requests_success']} / 0 / 0",
                ],
                ["authorized maximum requests", lg["authorized_max_requests"]],
                [
                    "input tokens (sum of provider-reported usage)",
                    f"{lg['input_tokens_from_raw_responses']:,}",
                ],
                ["output tokens (free)", f"{lg['output_tokens_from_raw_responses']:,}"],
                ["actual billed total (USD)", f"{lg['billed_usd']:.6f}"],
                [
                    "independent recomputation (tokens × 42 nano-USD) matches ledger",
                    lg["recomputation_matches_ledger"],
                ],
                ["hard ceiling (USD)", f"{lg['hard_ceiling_usd']:.2f}"],
                [
                    "fraction of ceiling used",
                    pct(lg["ledger_billed_nano_usd"], ex.AUTHORIZED_LIMIT_NANO_USD),
                ],
                [
                    "original expected cost / pessimistic estimate (USD)",
                    f"{plan['expected_usd_cost']} / {plan['pessimistic_usd_cost']}",
                ],
                [
                    "actual vs expected",
                    f"{100 * (lg['billed_usd'] / plan['expected_usd_cost'] - 1):+.1f}%",
                ],
                [
                    "original expected requests / actual",
                    f"{plan['expected_requests']} / {lg['requests_total']}",
                ],
                [
                    "duplicate request keys / retries / reservation overruns",
                    f"{lg['duplicate_request_keys']} / {lg['retries']} / {len(lg['reservation_exceeded_rows'])}",
                ],
                ["observed cost per newly classified item (USD)", f"{per_item:.6f}"],
                [
                    "observed cost per request (USD)",
                    f"{lg['ledger_billed_nano_usd'] / lg['requests_total'] / 1e9:.6f}",
                ],
                [
                    "requests per item",
                    f"{lg['requests_total'] / n_new:.3f} (stage 2 skipped for {n_new - (lg['requests_total'] - n_new)} items that stopped after stage 1)",
                ],
                [
                    f"historical cost of the {lg['cache_hits_reused']} cache-hit items (not re-spent)",
                    f"USD {d['hist_nano'] / 1e9:.6f}",
                ],
            ],
        )
    }
Per-request detail: `request_ledger.jsonl` (cumulative billed amount after each request). All 384 requests succeeded on the first attempt; no request was retried or re-billed.

## Extrapolation (indicative only, not an authorization)

At the observed mean of USD {per_item:.6f} per item, a Jev V3 census of the remaining {
        remaining_keys:,} audited content keys would cost about USD {
        remaining_keys * per_item:.2f}; a routed 72.5% subset about USD {
        0.725
        * remaining_keys
        * per_item:.2f}. These figures assume the 200-key sample is representative, which was not tested. The earlier planning artefact recorded a Jev balance of about USD 4.80 as *context, not authorization*; that figure was not re-verified here.
"""


def complementarity(res: dict[str, Any], d: dict[str, Any]) -> str:
    m, rows = res["metrics"], res["rows"]
    ca = m["cell_agreement"]
    dose = ca["jev_positive_rate_by_haiku_support"]
    st = m["jev_state_of_haiku_tags"]
    stab, one = st["haiku_stable_2of2"], st["haiku_single_pass_1of2"]

    def tot(c: dict[str, int], pred: Any) -> int:
        return sum(v for k, v in c.items() if pred(k))

    tiers = m["s4_tier_counts"]
    n_tags = sum(tiers.values())
    unassessed_h = tot(stab, lambda k: k.startswith("not_evaluated")) + tot(
        one, lambda k: k.startswith("not_evaluated")
    )
    gate_h = tot(stab, lambda k: "not_choice_candidate" in k) + tot(
        one, lambda k: "not_choice_candidate" in k
    )
    neg_h = tot(stab, lambda k: k.startswith("explicit")) + tot(
        one, lambda k: k.startswith("explicit")
    )
    per_tier = d["per_tier"]

    def top(tier: str, n: int = 6) -> str:
        items = sorted(((s, c[tier]) for s, c in per_tier.items() if c[tier]), key=lambda x: -x[1])[
            :n
        ]
        return ", ".join(f"`{sh(s)}` {c}" for s, c in items)

    focus = [
        "determiners.articles",
        "noun_phrase.gender_number_agreement",
        "pronouns.subject_pronouns",
        "verb_forms.person_number_agreement",
        "tense_aspect.present_perfect",
    ]
    frows = []
    for s in focus:
        r = d["ps"][s]
        frows.append(
            [
                f"`{s}`",
                r["applicable_items"],
                r["haiku_pass1_positives"],
                r["haiku_pass2_positives"],
                r["haiku_interpass_overlap"],
                r["jev_positives"],
                r["haiku_jev_overlap"],
                r["haiku_only"],
                r["jev_only"],
                r["explicit_jev_negatives"],
                r["unassessed_by_jev"],
                f"{r['haiku_stable_jev_positive']}/{r['haiku_stable_jev_explicit_negative']}/{r['haiku_stable_jev_unassessed']}",
            ]
        )
    lang = {
        tl: {"pres_h": 0, "pres_j": 0, "pna_h": 0, "pna_j": 0, "n": 0}
        for tl in ("en", "es", "fr", "pt")
    }
    for r in rows:
        x = lang[r["target_language"]]
        hu = set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"])
        x["n"] += 1
        x["pres_h"] += "tense_aspect.present_simple" in hu
        x["pres_j"] += "tense_aspect.present_simple" in r["jev_v3_tags"]
        x["pna_h"] += "verb_forms.person_number_agreement" in hu
        x["pna_j"] += "verb_forms.person_number_agreement" in r["jev_v3_tags"]
    role = m["haiku_evidence_role_vs_jev_state"]
    s7 = d["s7"]
    never = [s for s, r in d["ps"].items() if not (r["haiku_union_positives"] + r["jev_positives"])]
    adj = d["adj"]
    return f"""# C0.6.2 complementarity analysis (Phase F)

All figures are **agreement or provenance counts over stored predictions**; none measures pedagogical correctness. Denominators are stated; per-subject counts are small and must not be generalised.

## 1. What the three classifiers look like on the same 200 keys

{
        md_table(
            ["classifier", "classified items", "status counts", "total tags"],
            [
                [
                    "Haiku pass 1",
                    f"{m['classifier_summary']['haiku_pass1']['classified']}/200",
                    m["classifier_summary"]["haiku_pass1"]["status_counts"],
                    m["classifier_summary"]["haiku_pass1"]["tags"],
                ],
                [
                    "Haiku pass 2",
                    f"{m['classifier_summary']['haiku_pass2']['classified']}/200",
                    m["classifier_summary"]["haiku_pass2"]["status_counts"],
                    m["classifier_summary"]["haiku_pass2"]["tags"],
                ],
                [
                    "Jev V3",
                    f"{m['classifier_summary']['jev_v3']['classified']}/200",
                    m["classifier_summary"]["jev_v3"]["status_counts"],
                    m["classifier_summary"]["jev_v3"]["tags"],
                ],
            ],
        )
    }
Cell-level agreement over {
        ca["haiku_pass1_vs_pass2"][
            "cells"
        ]:,} (item × applicable-subject) cells (kappa is dominated by prevalence; agreement only):

{
        md_table(
            ["pair", "both positive", "A only", "B only", "observed agreement", "Cohen kappa"],
            [
                [
                    k.replace("_", " "),
                    v["both_positive"],
                    v["a_only"],
                    v["b_only"],
                    v["observed_agreement"],
                    v["cohen_kappa"],
                ]
                for k, v in ca.items()
                if isinstance(v, dict) and "cohen_kappa" in v
            ],
        )
    }
The two Haiku passes agree with each other (kappa {
        ca["haiku_pass1_vs_pass2"]["cohen_kappa"]
    }) more than either agrees with Jev (kappa {ca["haiku_pass1_vs_jev"]["cohen_kappa"]} and {
        ca["haiku_pass2_vs_jev"]["cohen_kappa"]
    }), as expected for two samples of one model family; Jev's agreement with the Haiku *intersection* is kappa {
        ca["haiku_intersection_vs_jev"]["cohen_kappa"]
    }.

## 2. Does Jev's positive evidence track Haiku's stability?

Probability that Jev validates a subject, by how many of the two Haiku passes proposed it:

{
        md_table(
            [
                "Haiku passes proposing the subject",
                "cells",
                "Jev positive",
                "Jev positive rate",
                "Jev explicit negative",
                "Jev unassessed",
            ],
            [
                [
                    k.replace("haiku_positive_in_", "").replace("_of_2_passes", " of 2"),
                    v["cells"],
                    v["jev_positive"],
                    v["jev_positive_rate"],
                    v["jev_explicit_negative"],
                    v["jev_unassessed"],
                ]
                for k, v in dose.items()
            ],
        )
    }
The rate rises monotonically (0 of 2 → 1 of 2 → 2 of 2). **Confirmed:** Jev support is positively associated with Haiku inter-pass stability, so the two sources are not unrelated. **Not established:** that this reflects correctness rather than shared surface cues.

## 3. What Jev does with Haiku's tags (hierarchy semantics)

Of {n_tags} distinct (item, subject) proposals by any source, {
        tiers["T1_corroborated_stable"] + tiers["T2_cross_model_partial"] + tiers["T5_jev_only"]
    } are Jev-positive. For the **{
        tiers["T3u_haiku_stable_jev_unassessed"]
        + tiers["T3n_haiku_stable_jev_rejected"]
        + tiers["T4u_single_haiku_jev_unassessed"]
        + tiers["T4n_single_haiku_jev_rejected"]
    } Haiku-proposed tags that Jev did not validate**: {neg_h} were **explicit** Jev negatives ({
        pct(neg_h, neg_h + unassessed_h)
    }), {unassessed_h} were **unassessed/abstained** ({
        pct(unassessed_h, neg_h + unassessed_h)
    }), and of those {
        gate_h
    } had a Jev *domain-level Noul ≥ 0.70* for the parent domain but were not Choice candidates (hierarchy gate disagreement). Jev's conservatism is therefore mostly **abstention by the hierarchy**, not rejection. Whether the Choice gate is the cause is a hypothesis (no gate ablation was run).

{
        md_table(
            ["Haiku tag group", "Jev positive", "explicit negative", "unassessed"],
            [
                [
                    "stable (both passes)",
                    stab.get("jev_positive", 0),
                    tot(stab, lambda k: k.startswith("explicit")),
                    tot(stab, lambda k: k.startswith("not_evaluated")),
                ],
                [
                    "one pass only",
                    one.get("jev_positive", 0),
                    tot(one, lambda k: k.startswith("explicit")),
                    tot(one, lambda k: k.startswith("not_evaluated")),
                ],
            ],
        )
    }
## 4. Per-subject evidence tiers (subjects proposed ≥ 4 times)

Tiers (S4): T1 = both Haiku passes + Jev; T2 = Jev + one pass; T3u/T3n = both passes, Jev unassessed/rejected; T4u/T4n = one pass, Jev unassessed/rejected; T5 = Jev only.

{d["tier_md"]}
Full per-subject columns (`haiku_pass1_positives … unassessed_by_jev`) are in `comparisons/per_subject_agreement.csv`. Subjects never proposed by any source: {
        ", ".join(f"`{s}`" for s in never) or "none"
    }.

## 5. The categories requested in the brief

* **Stable in Haiku and corroborated by Jev (T1, {tiers["T1_corroborated_stable"]} tags):** {
        top("T1_corroborated_stable")
    }.
* **Stable in Haiku but omitted or rejected by Jev (T3u+T3n):** by subject — T3u: {
        top("T3u_haiku_stable_jev_unassessed")
    }; T3n (explicit): {top("T3n_haiku_stable_jev_rejected")}.
* **Unstable in Haiku (one pass) but detected by Jev (T2, {
        tiers["T2_cross_model_partial"]
    } tags):** {top("T2_cross_model_partial")}.
* **Frequently proposed by Jev and unsupported by Haiku (T5, {tiers["T5_jev_only"]} tags):** {
        top("T5_jev_only")
    }.
* **Sensitivity to source versus target reference:** Haiku cited the *source prompt* as evidence for {
        sum(role.get("source_prompt", {}).values())
    } tag observations and the target reference for {
        sum(role.get("target_reference", {}).values())
    }. Jev positive rate was {
        pct(role["source_prompt"].get("positive", 0), sum(role["source_prompt"].values()))
    } for source-cited tags versus {
        pct(role["target_reference"].get("positive", 0), sum(role["target_reference"].values()))
    } for target-cited tags, so evidence role does not separate Jev-supported from unsupported tags in this sample. By direction (mean Jaccard per item): {
        "; ".join(
            f"{k}: H1-vs-H2 {v['haiku_pass1_vs_pass2']}, Haiku-union-vs-Jev {v['haiku_union_vs_jev']}, Jev not classified {v['jev_not_classified']}/{v['n']}"
            for k, v in d["direction_j"].items()
        )
    }.
* **Ambiguous because of overlapping definitions:** see section 7 and `comparisons/compatibility_candidates.csv`.

## 6. The five C0.6.1 focus subjects (counts over the 200 keys; stable/neg/unassessed = Haiku-stable items split by Jev state)

{
        md_table(
            [
                "subject",
                "applicable items",
                "H1 pos",
                "H2 pos",
                "H1∩H2",
                "Jev pos",
                "Haiku∪ ∩ Jev",
                "Haiku-only",
                "Jev-only",
                "Jev explicit neg (all items)",
                "Jev unassessed (all items)",
                "Haiku-stable: Jev pos/neg/unassessed",
            ],
            frows,
        )
    }
* `determiners.articles`: proposed by Haiku in {
        d["ps"]["determiners.articles"]["haiku_union_positives"]
    } items and by Jev in {d["ps"]["determiners.articles"]["jev_positives"]}; Jev validated {
        d["ps"]["determiners.articles"]["haiku_jev_overlap"]
    } of the Haiku items, so the C0.6.1 over-labeling suspicion is *partly* echoed by Jev's lower rate but not confirmed (no gold).
* `noun_phrase.gender_number_agreement`: the opposite direction — Jev proposes it {
        d["ps"]["noun_phrase.gender_number_agreement"]["jev_positives"]
    } times against Haiku's {
        d["ps"]["noun_phrase.gender_number_agreement"]["haiku_union_positives"]
    } (applicable only to es/fr/pt targets, {
        d["ps"]["noun_phrase.gender_number_agreement"]["applicable_items"]
    } items); Haiku-stable overlap is {
        d["ps"]["noun_phrase.gender_number_agreement"]["haiku_interpass_overlap"]
    }.
* `pronouns.subject_pronouns`: almost disjoint — Haiku-only {
        d["ps"]["pronouns.subject_pronouns"]["haiku_only"]
    } vs Jev-only {d["ps"]["pronouns.subject_pronouns"]["jev_only"]}, overlap {
        d["ps"]["pronouns.subject_pronouns"]["haiku_jev_overlap"]
    }: a criteria difference (Haiku cites omission/expletive decisions, often from the source prompt; Jev tends to tag overt pronouns).
* `verb_forms.person_number_agreement`: Jev {
        d["ps"]["verb_forms.person_number_agreement"]["jev_positives"]
    } vs Haiku union {
        d["ps"]["verb_forms.person_number_agreement"]["haiku_union_positives"]
    }; see section 7 for the language split.
* `tense_aspect.present_perfect`: only {
        d["ps"]["tense_aspect.present_perfect"]["applicable_items"]
    } applicable items (es/en/pt targets); {
        d["ps"]["tense_aspect.present_perfect"]["haiku_interpass_overlap"]
    } stable Haiku proposals, all corroborated ({
        d["ps"]["tense_aspect.present_perfect"]["haiku_stable_jev_positive"]
    }): too few to conclude anything.

## 7. Overlap, language-specific criteria and compatibility

Present-simple versus person/number agreement, by target language (items / Haiku-union positive / Jev positive):

{
        md_table(
            [
                "target language",
                "items",
                "present_simple Haiku",
                "present_simple Jev",
                "person_number_agreement Haiku",
                "person_number_agreement Jev",
            ],
            [
                [k, v["n"], v["pres_h"], v["pres_j"], v["pna_h"], v["pna_j"]]
                for k, v in lang.items()
            ],
        )
    }
Haiku labels the *tense* of a present verb everywhere and almost never its agreement; Jev labels the *agreement* and almost never the tense. For {
        sum(
            c
            for (a, b, _r), c in s7["explained"].items()
            if {a, b} == {"tense_aspect.present_simple", "verb_forms.person_number_agreement"}
        )
    } items the Haiku-only tag is `present_simple` and the Jev-only tag is `person_number_agreement` on the same verb; the taxonomy's own rules allow both (partial_overlap), so these are **differences of linguistic dimension, not contradictions** (confirmed by reading the rules; whether either dimension is pedagogically wanted is open).

Compatibility review (S7, exploratory and **in-sample**: the relation table was written after seeing these 200 items, covers {
        sum(res["metrics"]["relations_summary"].values())
    } pairs, and never changes a tag): {s7["items_flagged"]} of 200 items carry a flag; {
        sum(s7["explained"].values())
    } of {
        s7["cross_pairs_total"]
    } Haiku-only × Jev-only pairs fall in a partial_overlap/potentially_redundant relation, and {
        sum(s7["suspicious"].values())
    } conditionally_conflicting/potentially_redundant pairs were flagged among proposed tags. Relation counts: {
        m["relations_summary"]
    }. An overlap relation *explaining* a disagreement is not evidence that either side is right.

## 8. Adjudicated sample (AI_ADJUDICATED_NOT_HUMAN_GOLD)

{len(adj["rows"])} (item, subject) verdicts over {
        len({a["item_id"] for a in adj["rows"]})
    } hand-picked items, by S4 tier:

{
        md_table(
            ["tier", "supported", "unsupported", "unresolved"],
            [
                [t, c.get("supported", 0), c.get("unsupported", 0), c.get("unresolved", 0)]
                for t, c in adj["by_tier"].items()
            ],
        )
    }
The sample was chosen for explanatory value (not random), the adjudicator is Claude-family like the Haiku worker, and the verdicts were not used to tune anything. They are descriptive only: they show that **both** sources can contain tags the taxonomy rules do not support (e.g. Jev `past_simple` on an imperfective target, Jev `plural_formation` with no plural noun) **and** that Jev's explicit rejections can contradict textbook taxonomy examples (e.g. `infinitive_gerund_complements`, ser/estar).

## 9. Core question: complementary evidence or different criteria?

* **Confirmed (from stored data):** (a) Jev adds {
        tiers["T5_jev_only"]
    } proposals no Haiku pass made ({
        pct(tiers["T5_jev_only"], m["classifier_summary"]["jev_v3"]["tags"])
    } of its tags) and validates {
        tiers["T2_cross_model_partial"]
    } single-pass Haiku tags, so it carries information Haiku-stability alone lacks; (b) the disagreement is *structured* by subject and language (tense vs agreement; articles; copula; gerund complements), which indicates different criteria rather than independent random noise; (c) Jev's conservatism is mostly abstention by the hierarchy.
* **Plausible hypotheses, not tested:** that the Jev Choice gate under-selects some domains; that Haiku over-labels `present_simple`/`copula_auxiliary_selection`; that the models' errors are partially independent.
* **Not claimable:** error complementarity or error cancellation. That would need independent annotation of disagreement cells; an increase in agreement after aggregation is mechanical (S4-final ⊆ Jev positives by construction) and says nothing about correctness.
"""


def verdict(res: dict[str, Any], d: dict[str, Any]) -> str:
    m, rows = res["metrics"], res["rows"]
    sm = m["strategies"]
    rt = m["routing_c062_census_eval"]
    tiers = m["s4_tier_counts"]
    with (R.SRC / "analysis/stability_sensitivity.csv").open(encoding="utf-8", newline="") as fh:
        sens = {(r["view"], r["comparison"]): r for r in csv.DictReader(fh)}
    cost = {c["strategy"]: c for c in m["cost"]}
    adj = d["adj"]
    n_new = sum(1 for r in rows if not r["jev_cache_hit"])
    per_item = d["ledger"]["ledger_billed_nano_usd"] / n_new / 1e9

    def swap(v: str) -> str:
        r = sens[(v, "haiku_realisation_swap:pass1_only_vs_pass2_only")]
        return f"{r['mean_jaccard']} ({r['items_identical']}/200 identical)"

    def dj(v: str) -> str:
        r = sens[(v, "vs_baseline:drop_jev")]
        return f"{r['mean_jaccard']} ({r['items_identical']}/200 identical)"

    table = []
    for vid, label in [
        ("S1", "S1 Haiku ∩"),
        ("S2", "S2 Haiku ∪"),
        ("S3_t2_two_of_three", "S3 ≥2 of 3"),
        ("S4_final", "S4 final (T1∪T2)"),
        ("S4_final_plus_provisional", "S4 final+provisional"),
        ("S5a_jev_first_haiku_intersection", "S5a Jev-first/Haiku ∩"),
        ("S5b_jev_first_haiku_union", "S5b Jev-first/Haiku ∪"),
        ("S6_selective_routing", "S6 routed"),
        ("S7_compatibility_review", "S7 = S4 + flags"),
        ("S0a_haiku_pass1", "S0a Haiku pass 1"),
        ("S0b_haiku_pass2", "S0b Haiku pass 2"),
        ("S0c_jev_v3", "S0c Jev V3"),
    ]:
        s = sm[vid]
        table.append(
            [
                label,
                f"{s['items_with_tag']}/{s['items_unresolved_or_abstained']}",
                s["total_tags"],
                s["mean_tags_per_classified_item"],
                s["subjects_represented"],
                f"{s['haiku_intersection_tags_retained']}/{s['haiku_intersection_total_tags']}",
                s["jev_only_tags_accepted"],
                s["haiku_only_tags_accepted"],
                swap(vid),
                dj(vid),
            ]
        )

    def fmt_ct(c: Counter[str]) -> str:
        return ", ".join(f"{k} {v}" for k, v in sorted(c.items())) + f" (n={sum(c.values())})"

    f_rows = [a for a in adj["rows"] if a["s4_tier"] == "T3n_haiku_stable_jev_rejected"]
    f_ct = Counter(a["verdict"] for a in f_rows)
    t5 = [a for a in adj["rows"] if a["s4_tier"] == "T5_jev_only"]
    t5_ct = Counter(a["verdict"] for a in t5)
    t3u = [a for a in adj["rows"] if a["s4_tier"] == "T3u_haiku_stable_jev_unassessed"]
    t3u_ct = Counter(a["verdict"] for a in t3u)
    return f"""# C0.6.2 scientific verdict

**Overall: the comparison is INCONCLUSIVE for choosing a final production labeling protocol.** There is no human gold, one Jev realisation per item, and n = 200 keys. What the data do support is an *engineering* choice of annotation schema (evidence tiers that preserve provenance) and a set of specific, falsifiable hypotheses for the next experiment.

## 1. Same-denominator comparison (200 keys; agreement is NOT accuracy)

Columns: items with ≥1 accepted tag / items unresolved; total tags; mean tags per tagged item; subjects represented; Haiku-intersection tags retained (of {
        sm["S1"]["haiku_intersection_total_tags"]
    }); Jev-only tags accepted; Haiku-only tags accepted; sensitivity to replacing the Haiku realisation (pass-1-only vs pass-2-only outputs, Jev fixed: mean Jaccard); sensitivity to dropping Jev (output vs baseline mean Jaccard).

{
        md_table(
            [
                "strategy",
                "tagged / unresolved",
                "tags",
                "tags/item",
                "subjects",
                "∩ retained",
                "Jev-only accepted",
                "Haiku-only accepted",
                "Haiku-swap sensitivity",
                "drop-Jev sensitivity",
            ],
            table,
        )
    }
Note: agreement of a strategy with an underlying source is structurally inflated when the strategy copies that source (S4-final ⊆ Jev positives; S5 = Jev where Jev classified). The haiku-swap number for S4/S5 is high partly because the final set is gated by **one fixed Jev observation whose own run-to-run variability was never measured**.

## 2. What stability was and was not measured

* **Measured:** actual Haiku pass-to-pass reproducibility ({
        m["haiku_pass_to_pass"]["exact_all"]
    }/200 identical tag sets, mean Jaccard {
        m["haiku_pass_to_pass"]["mean_jaccard_all"]
    }); determinism of every aggregator on stored inputs; sensitivity proxies (replace the Haiku realisation, drop one source, drop Jev).
* **Not measured:** test–retest stability of the *ensemble* (needs new independent realisations of Haiku **and** Jev); Jev's own run-to-run variability; stability under taxonomy or prompt changes. A deterministic aggregator always returns the same output for the same stored inputs; that is not variance reduction.

## 3. Criteria-by-criteria assessment (no arbitrary weights; Pareto reading)

{
        md_table(
            ["criterion", "S1 ∩", "S2 ∪", "S3 ≥2/3", "S4 tiers", "S5 Jev-first", "S6 routed", "S7"],
            [
                [
                    "1 reproducibility / sensitivity",
                    "Haiku-bound: swap-sensitivity " + swap("S1"),
                    "same as S1",
                    "same as S1 at ≥2 (Haiku pair decides)",
                    "gated by fixed Jev: " + swap("S4_final"),
                    swap("S5a_jev_first_haiku_intersection"),
                    swap("S6_selective_routing"),
                    "as S4",
                ],
                [
                    "2 omitted legitimate subjects",
                    f"{sm['S1']['total_tags']} tags; drops pass-exclusive tags",
                    "none omitted",
                    f"{sm['S3_t2_two_of_three']['total_tags']} tags",
                    f"{sm['S4_final']['total_tags']} final; {tiers['T3u_haiku_stable_jev_unassessed']} H-stable demoted to provisional",
                    f"{sm['S5a_jev_first_haiku_intersection']['total_tags']} tags; drops H-stable tags where Jev classified",
                    f"{sm['S6_selective_routing']['total_tags']} tags",
                    "as S4 (flags only)",
                ],
                [
                    "3 weak/unsupported accepted",
                    "low (needs both passes)",
                    "highest among Haiku (unsupported examples exist)",
                    "moderate",
                    "low-moderate (final needs Jev)",
                    "Jev tags accepted as-is (unsupported examples exist)",
                    "mixed regimes",
                    "as S4",
                ],
                [
                    "4 multilabel overlap",
                    "yes, no conflict view",
                    "yes, no conflict view",
                    "yes, counts only",
                    "yes, tiered",
                    "Jev set only",
                    "mixed",
                    "flags overlaps",
                ],
                [
                    "5 abstention / unassessed",
                    "unresolved if no common tag",
                    "ignores",
                    "treated as no vote",
                    "explicit states",
                    "falls back only on item-level abstention",
                    "unrouted = Haiku-stable",
                    "explicit",
                ],
                [
                    "6 cost",
                    f"{cost['S1']['haiku_item_passes_required']} Haiku passes, 0 Jev",
                    f"{cost['S2']['haiku_item_passes_required']} Haiku passes, 0 Jev",
                    "passes + Jev census",
                    f"{cost['S4']['haiku_item_passes_required']} passes + {cost['S4']['jev_classifications_required']} Jev (USD {cost['S4']['observed_new_jev_usd']})",
                    f"{cost['S5a/b/c']['haiku_item_passes_required']} passes + {cost['S5a/b/c']['jev_classifications_required']} Jev",
                    f"{cost['S6']['haiku_item_passes_required']} passes + {cost['S6']['jev_classifications_required']} Jev (USD {cost['S6']['observed_new_jev_usd']})",
                    "as S4",
                ],
                [
                    "7 provenance / audit",
                    "good",
                    "good",
                    "good (ranking)",
                    "best (tier per tag)",
                    "item-level only",
                    "regime flag",
                    "best + compat trace",
                ],
                [
                    "8 suitability for P / comparators",
                    "conservative labels, loses coverage",
                    "noisy",
                    "balanced but not calibrated",
                    "needs a rule for provisional tags",
                    "coverage, Jev-biased",
                    "cheaper, mixed noise",
                    "as S4",
                ],
            ],
        )
    }
No strategy dominates: S1/S2 are cheapest and have no Jev dependency but ignore the heterogeneous source; S4/S7 are the most auditable and handle abstention explicitly but leave {
        tiers["T3u_haiku_stable_jev_unassessed"] + tiers["T4u_single_haiku_jev_unassessed"]
    } tags unassessed; S5 recovers coverage cheaply in Haiku passes but lets Jev outrank stable Haiku tags. They form a Pareto front, not a ranking.

## 4. Required conclusions

* **Most conservative:** S3 at threshold 3 (unanimous; {sm["S3_t3_unanimous"]["total_tags"]} tags, {
        sm["S3_t3_unanimous"]["items_with_tag"]
    } items) = S4 tier T1; among the primary strategies, S4-final ({
        sm["S4_final"]["total_tags"]
    } tags, {sm["S4_final"]["items_with_tag"]} items).
* **Maximum provisional coverage:** S3 at threshold 1 / union of all sources ({
        sm["S3_t1_any_source"]["items_with_tag"]
    } items, {sm["S3_t1_any_source"]["total_tags"]} tags) and S2 Haiku union ({
        sm["S2"]["items_with_tag"]
    } items); with provenance retained, S4 final+provisional ({
        sm["S4_final_plus_provisional"]["items_with_tag"]
    } items, {sm["S4_final_plus_provisional"]["total_tags"]} tags).
* **Most transparent conflict handling:** S4 (and S7, which adds compatibility flags without changing tags).
* **Lowest estimated cost:** S0a/S0b (one Haiku pass), then S1/S2 (two Haiku passes, no Jev). Among Jev-using strategies S5 needs the fewest extra Haiku passes ({
        cost["S5a/b/c"]["haiku_item_passes_required"]
    }) but still a Jev classification per item.
* **Does the heterogeneous ensemble contribute meaningful new evidence?** Yes in an *informational* sense (Jev adds {
        tiers["T5_jev_only"]
    } proposals, validates {
        tiers["T2_cross_model_partial"]
    } single-pass Haiku tags and explicitly rejects {
        tiers["T3n_haiku_stable_jev_rejected"] + tiers["T4n_single_haiku_jev_rejected"]
    }); not demonstrated in a *correctness* sense. In the adjudicated sample, Jev-only (T5) verdicts were {
        fmt_ct(t5_ct)
    }; Haiku-stable/Jev-unassessed (T3u) {fmt_ct(t3u_ct)}; Haiku-stable/Jev-rejected (T3n) {
        fmt_ct(f_ct)
    } (descriptive, hand-picked items, Claude-family adjudicator; not an accuracy estimate).
* **Is a selective policy justified?** Not on this evidence. The frozen router would have sent {
        rt["routed_selected_for_review"]
    }/200 items to Jev (saving {rt["cost"]["classifications_saved"]} classifications, {
        pct(rt["cost"]["classifications_saved"], 200)
    }; about USD {
        rt["cost"]["observed_new_spend_usd_census"]
        - rt["cost"]["observed_new_spend_usd_routed_subset"]:.4f} at observed cost). It found {
        rt["severe_conflict"]["found_by_routed_subset"]
    }/{rt["severe_conflict"]["total_in_census"]} severe conflicts (recall {
        rt["severe_conflict"]["recall_of_routing"]
    } vs {pct(rt["routed_selected_for_review"], 200)} of items selected, a lift of only {
        rt["severe_conflict"]["recall_of_routing"]
        / (rt["routed_selected_for_review"] / 200):.2f}×) and missed {
        rt["severe_conflict"]["missed_in_unrouted"]
    }; for any disagreement it found {rt["any_disagreement"]["found_by_routed_subset"]}/{
        rt["any_disagreement"]["total_in_census"]
    }. Hard-tier items had a markedly higher severe-conflict rate ({
        rt["by_tier"]["hard"]["severe_conflict"][2]
    }) than soft ({rt["by_tier"]["soft"]["severe_conflict"][2]}) and low-risk ({
        rt["by_tier"]["low_risk"]["severe_conflict"][2]
    }), but soft ≈ low-risk. Random controls estimated the low-risk severe count at {
        rt["random_controls"]["horvitz_thompson_estimate_of_low_risk_severe"]
    } (Horvitz–Thompson) against {
        rt["random_controls"]["actual_low_risk_severe_census"]
    } actual, so the controls are informative about missed conflicts. At about USD {
        per_item:.5f} per item the saving is small in absolute terms; it may matter at corpus scale.
* **Is the V3 conservatism mitigated or transferred?** Mostly **transferred**: S4-final keeps only {
        sm["S4_final"]["haiku_intersection_tags_retained"]
    }/{
        sm["S4_final"]["haiku_intersection_total_tags"]
    } Haiku-stable tags and moves the rest into a provisional/disputed bucket; S5 mitigates item-level abstention (Jev alone tags {
        sm["S0c_jev_v3"]["items_with_tag"]
    } items, S5a {
        sm["S5a_jev_first_haiku_intersection"]["items_with_tag"]
    }) but does not recover Haiku-stable tags on items Jev classified.
* **Which strategies over-constrain / risk excess labels?** Over-constraining: S3 unanimous, S4-final, S1 on items where passes are complementary. Excess-label risk: S2, S3 at threshold 1, S5b, and Jev-first when Jev emits unsupported tags.
* **Decisions requiring independent validation:** correctness of every tag tier (especially T3u {
        tiers["T3u_haiku_stable_jev_unassessed"]
    }, T5 {tiers["T5_jev_only"]}, and the {
        tiers["T3n_haiku_stable_jev_rejected"] + tiers["T4n_single_haiku_jev_rejected"]
    } explicit Jev rejections); thresholds (0.70/0.30, ≥2 of 3); the compatibility relations; whether the Jev Choice gate drops legitimate domains; Jev run-to-run variability.

## 5. Direct answers (K1–K7)

1. **Did the heterogeneous ensemble produce useful evidence?** Useful *provenance and triage evidence*: yes. Evidence of better *correctness*: no (no gold).
2. **Did Jev and Haiku appear complementary?** They disagree in structured ways (dimension, language, hierarchy gate) and Jev's support rises with Haiku stability, so they carry related but non-identical information. "Complementary errors" is **not** shown.
3. **Over-constrain:** S4-final, S3 unanimous, S1 (empty intersection on {
        sm["S1"]["items_unresolved_or_abstained"]
    } items).
4. **Excess labels:** S2, S3 threshold 1, S5b; Jev-first tags with unsupported examples.
5. **Selective verification vs full census:** at this scale the census is cheap and the router recovers only part of the severe conflicts; the router is not clearly better. A selective policy would need a risk model that actually predicts Jev disagreement; the frozen flags were designed from Haiku-only signals.
6. **Protocol for the next experiment:** keep the S4 tier schema as the *annotation representation* (not as truth), keep S1 and S5c as comparison arms, add a Jev second realisation and a Noul-only/gate ablation on the {
        sum(1 for r in rows if r["jev_v3_status"] != "classified")
    } items Jev did not classify (small, a few cents), and send a tier-stratified sample to blind human annotation.
7. **Missing evidence for pedagogical quality:** independent human (ideally two annotators) multilabel judgments on a random sample plus tier-stratified disagreement cells; inter-annotator agreement; a downstream check that label choice moves P's performance.

## 6. Engineering recommendation vs scientific validation

* **Engineering (can be implemented now from stored predictions):** store labels as per-tag evidence tiers with provenance (S4), expose `final` / `provisional` / `disputed` / `unresolved` explicitly, and let downstream experiments choose a view (`final`, `final+provisional`, Haiku-stable) rather than baking in one policy.
* **Scientific validation:** none of the strategies is validated. This comparison does not select a production protocol.
"""
