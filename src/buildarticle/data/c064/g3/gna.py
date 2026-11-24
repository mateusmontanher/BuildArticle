"""gender_number_agreement review (G3.2 §9): G2 evidence against the adjudicated overt-marking rule."""

from typing import Any

from buildarticle.data.c064.g3 import adjudication as adj
from buildarticle.data.c064.g3 import common as c

GNA = "noun_phrase.gender_number_agreement"


def g2_passes() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    p1 = {
        r["unit_id"]: set(r["subjects"])
        for r in c.jl_read(c.G2_OUT / "analysis/pass_1_export.jsonl")
    }
    p2 = {
        r["unit_id"]: set(r["subjects"])
        for r in c.jl_read(c.G2_OUT / "analysis/pass_2_export.jsonl")
    }
    return p1, p2


def g2_table() -> list[dict[str, Any]]:
    p1, p2 = g2_passes()
    prompts = adj.prompts()
    rows = []
    for pid, (dec, ev, why) in sorted(adj.GNA_ADJUDICATION.items()):
        rows.append(
            {
                "pilot_id": pid,
                "prompt": prompts[pid]["original_prompt"],
                "adjudicated": dec,
                "evidence": ev,
                "reason": why,
                "g2_pass1": GNA in p1[pid],
                "g2_pass2": GNA in p2[pid],
            }
        )
    return rows


def confusion(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    tp = fp = fn = tn = 0
    for r in rows:
        if r["adjudicated"] == "U":
            continue
        truth = r["adjudicated"] == "Y"
        pred = r[key]
        tp += truth and pred
        fp += (not truth) and pred
        fn += truth and not pred
        tn += (not truth) and not pred
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn}


def review_text() -> str:
    rows = g2_table()
    n1 = sum(r["g2_pass1"] for r in rows)
    n2 = sum(r["g2_pass2"] for r in rows)
    differ = [r for r in rows if r["g2_pass1"] != r["g2_pass2"]]
    c1, c2 = confusion(rows, "g2_pass1"), confusion(rows, "g2_pass2")
    n_yes = sum(r["adjudicated"] == "Y" for r in rows)
    n_u = sum(r["adjudicated"] == "U" for r in rows)
    out = [
        "# `noun_phrase.gender_number_agreement` — review (G3.2 §9)",
        "",
        "Provenance: AI-assisted adjudication of all 50 SLAM G2 pilot prompts by the supervisor against the original prompt and the v2 overt-marking rule; not human gold. The G2 prompts are development evidence for this rule and are not independent evidence for evaluating it.",
        "",
        "## Evidence from G2",
        "",
        f"- Predicted by Haiku: pass 1 {n1}/50, pass 2 {n2}/50; {len(differ)} prompts differ between passes (pass-level disagreement).",
        f"- Adjudicated under the v2 rule: {n_yes} assigned, {n_u} uncertain, {50 - n_yes - n_u} not assigned.",
        f"- Pass 1 vs adjudicated (uncertain excluded): TP {c1['tp']}, FP {c1['fp']}, FN {c1['fn']}, TN {c1['tn']}.",
        f"- Pass 2 vs adjudicated (uncertain excluded): TP {c2['tp']}, FP {c2['fp']}, FN {c2['fn']}, TN {c2['tn']}.",
        "- Neither pass was uniformly right: pass 1 was too narrow, pass 2 too broad. Lower or higher frequency is therefore not evidence of correction; only agreement with the adjudicated linguistic evidence is.",
        "",
        "## Where the instability came from",
        "",
        "| Source | Examples (pilot id) | Pass 1 | Pass 2 | Adjudicated |",
        "|---|---|---|---|---|",
    ]
    cats = [
        (
            "Demonstrative / plural possessive / quantifier concord (determiner agreement)",
            ["PL001", "PL006", "PL012", "PL015", "PL018", "PL021"],
        ),
        ("Apocopated adjective form (buen)", ["PL020"]),
        ("Predicate adjective with a pronoun controller", ["PL040"]),
        ("Invariable singular possessive (mi, tu, su)", ["PL016", "PL044", "PL045", "PL046"]),
        ("Invariable singular adjective (grande)", ["PL027"]),
        ("Predicate noun (doctora)", ["PL048"]),
    ]
    by = {r["pilot_id"]: r for r in rows}
    for name, ids in cats:
        p1s = ", ".join(i for i in ids if by[i]["g2_pass1"]) or "-"
        p2s = ", ".join(i for i in ids if by[i]["g2_pass2"]) or "-"
        ad = ", ".join(f"{i}={by[i]['adjudicated']}" for i in ids)
        out.append(f"| {name} | {', '.join(ids)} | {p1s} | {p2s} | {ad} |")
    out += [
        "",
        "Diagnosis: the cause is an **inconsistent evidence requirement** (the v1 text did not say that the modifier's own form must overtly mark gender or number) combined with **overly broad category boundaries** for determiners. It is not noun gender or plural morphology alone: neither a gendered noun nor a plural form was ever a sufficient reason. Attributive adjectives (casas blancas) were stable.",
        "",
        "## v2 rules (frozen in the taxonomy)",
        "",
        "Assign when a modifier's form overtly marks gender and/or number and agrees with a controller present in the prompt: inflected attributive adjective/participle (including the plural of invariable adjectives and the apocopated buen/mal), demonstrative, gender/number-varying possessive (mis, tus, nuestra), quantifier (algunos, todos) or gender-varying numeral, and a predicate adjective/participle/stressed possessive after a copular verb with an overt noun or pronoun controller. Do not assign for article + noun only, singular mi/tu/su, singular invariable adjectives, numerals without gender variation, adverbs, a gendered noun alone, a plural noun alone, predicate nouns, compound-tense participles, subject-verb agreement or clitics. Boundary: mismo with a tonic pronoun of unmarked gender is not assigned.",
        "",
        "## Targeted positive, negative and boundary examples (all from the v2 taxonomy or the G2 adjudication)",
        "",
        "- Positive: Mis amigas españolas llegan hoy; Aquel coche rojo es rápido; Tengo varios amigos en Lima; Ella está sola; Esta mañana llueve; Viene todos los lunes.",
        "- Negative: Mi hermano come pan; El problema es muy fácil; Amo a mi hermana; Tu coche es nuevo (singular tu, invariable); Ellos habían comido (compound-tense participle).",
        "- Boundary (not assigned): Hazlo por ti mismo (mismo with a tonic pronoun of unmarked gender); Mi vecina es profesora (predicate noun).",
        "",
        "## Scope and management",
        "",
        "The category stays Spanish-only and outside the shared recommendation vocabulary. Any instability that remains after the v2 rule is documented as a limitation of the raw Spanish annotation index and does not block the shared recommendation architecture.",
        "",
        "## Item-level adjudication of the 50 SLAM G2 prompts",
        "",
        "| Pilot id | Adjudicated | G2 pass 1 | G2 pass 2 | Reason (no corpus text) |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| {r['pilot_id']} | {r['adjudicated']} | {'Y' if r['g2_pass1'] else 'N'} | {'Y' if r['g2_pass2'] else 'N'} | "
            f"{r['reason']} |"
        )
    out.append("")
    return "\n".join(out)
