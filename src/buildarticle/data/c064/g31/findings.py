"""P2: recover the original A2b residual findings (N1-N4 and the four definition/evidence inconsistencies) from the
original review artifact and the frozen v2 taxonomy, and render the resolution documents of v2.1."""

import csv
import io
import re
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import taxonomy_v21 as t21

A2B = c.G3_OUT / "reviews/A2b_delta_review.md"
D_SUBJECTS = {
    "D1": "tense_aspect.future_reference",
    "D2": "tense_aspect.present_progressive",
    "D3": "tense_aspect.past_simple",
    "D4": "noun_phrase.attributive_adjective",
}
N_SUBJECTS = {
    "N1": ["lexical_phraseology.formulaic_expressions"],
    "N2": ["lexical_phraseology.formulaic_expressions"],
    "N3": ["pronouns.reflexive_constructions", "pronouns.object_pronouns"],
    "N4": ["tense_aspect.present_simple"],
}
PROBLEM: dict[str, str] = {
    "N1": "The suppression test and its examples contradict the inventory: 'noun slot is analysable' vs the frozen noun-slot family (Buenos días / Buenas noches / Good night); 'Hasta mañana' is cited as a listed formula but is not in the inventory; '¡Hola y adiós!' is given as 'only frozen formulas' although Hola and adiós are not in the inventory.",
    "N2": "'keeps the v1 inventory and widens nothing' is false: v2 added Buenas tardes, Buenas noches, Good evening and Good night to the v1 six-string set (a widening of suppression) and restricted the scope to whole prompts; the matrix labelled it 'boundary_adjusted' and said the suppression set must not be widened.",
    "N3": "The overlap is stated only in a reflexive_constructions boundary sentence; object_pronouns still assigned me/te/se/nos before the verb and excluded only 'reflexive or reciprocal'; global rule 'do-not lists are exhaustive' makes Me comí la pizza receive two incompatible instructions.",
    "N4": "The v2 migration row says 'identity: v1 label sets are valid v2 label sets' while the rationale says 'the historical text excluded copulas here': two different baselines (v1 vs the older C0.6.3 text) were named without saying which.",
    "D1": "Concept: 'refers to a time after the present' (meaning). Criteria and limitations assign by form: conjectural futuro (Serán las tres), volitional will, hortative vamos a.",
    "D2": "Concept: 'presents the action as in progress' (meaning). English criterion assigns 'even with a future time word'; Spanish criterion excludes ongoing readings without estar + gerundio.",
    "D3": "Concept: 'one-word past-tense form'. English criterion assigns two-word did-support (did you see?).",
    "D4": "Concept: 'modifying a noun'. English criterion also assigns an adjective after -thing/-one (something interesting), with no Spanish counterpart.",
}
RESOLUTION: dict[str, str] = {
    "N1": "One closed inventory of ten whole strings applied by exact membership; every other conventional formula (with or without a verb or open slot, including Feliz cumpleaños, Hola, Hasta mañana) is analysable; contradictory examples removed; the v2 'productive-variation test' moved to the rationale as the justification for membership, not an operational test; ¡Hola y adiós! and Buenas tardes, señor given as boundary examples with the right outcome; the one-word cry stays a documented boundary case.",
    "N2": "The false sentence is removed from the model-visible text; the rationale and the migration matrix now state: v2 widened the v1 six-string inventory by four same-family strings and narrowed the scope to whole prompts, v2.1 keeps both G3 decisions. No behaviour is changed to make the old statement true.",
    "N3": "Token-level co-reference criterion stated identically in reflexive_constructions (assign, do-not, boundaries), object_pronouns (assign, do-not, boundaries), English criteria and one global rule; both labels may co-occur when the prompt contains both kinds of token; no mutual exclusivity between labels.",
    "N4": "Documentation correction only: the v2.1 rationale and migration row name both baselines (identity relative to v1 and v2; broadening relative to C0.6.3). The classifier-visible text of present_simple is byte-identical to v2.",
    "D1": "Definition rewritten to name the form (listed future constructions); criteria unchanged; explicit boundary that assignment is by form (conjectural, volitional, hortative) and that equivalence is claimed for the constructions only.",
    "D2": "Definition rewritten to name the construction (estar/be + gerund/-ing); criteria unchanged; boundary says be + V-ing with a future time word counts; equivalence claimed for the construction only.",
    "D3": "Definition says where the past marking sits (the verb, or did in English do-support); criteria unchanged; did-support added to the boundaries; compound/passive/progressive auxiliaries excluded.",
    "D4": "English -thing/-one extension kept and stated in the definition as a documented language-specific extension; Spanish do-not list names algo/alguien/nada/nadie + adjective; no Spanish broadening; asymmetry documented and counts declared non-comparable on that pattern.",
}


def _blocks() -> dict[str, str]:
    """Original A2b text per finding, verbatim from the review file."""
    text = A2B.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for m in re.finditer(r"\*\*(N[1-4])\. .*?(?=\n\*\*N\d+\.|\n### Minor)", text, flags=re.S):
        out[m.group(1)] = m.group(0).strip()
    sec3 = text.split("## 3.", 1)[1]
    for key, token in (
        ("D1", "- future_reference:"),
        ("D2", "- present_progressive:"),
        ("D3", "- past_simple:"),
        ("D4", "- attributive_adjective:"),
    ):
        line = next(ln for ln in sec3.splitlines() if ln.startswith(token))
        out[key] = "Section 3: " + line.lstrip("- ").strip()
    return out


def findings_rows() -> list[dict[str, Any]]:
    v2 = t21.load_v2()
    subs = {s["subject_id"]: s for s in tx.all_subjects(v2)}
    blocks = _blocks()
    rows = []
    for fid in ("N1", "N2", "N3", "N4", "D1", "D2", "D3", "D4"):
        sids = N_SUBJECTS.get(fid) or [D_SUBJECTS[fid]]
        rows.append(
            {
                "finding_id": fid,
                "affected_subject_ids": " ".join(sids),
                "original_review_text": blocks[fid],
                "affected_artifacts": "data/taxonomy/c064-shared-es-en-v2/shared_taxonomy.json|shared_taxonomy.md|taxonomy_migration.csv|conceptual_decisions.md",
                "original_definition": " || ".join(
                    subs[s]["shared_concept_definition"] for s in sids
                ),
                "original_identification_rule": " || ".join(t21._rule_text(subs[s]) for s in sids),
                "demonstrated_problem": PROBLEM[fid],
                "proposed_resolution": RESOLUTION[fid],
                "semantic_impact": "; ".join(
                    sorted({str(t21.PATCHES[s]["semantic_impact"])[:400] for s in sids})
                ),
                "requires_targeted_validation": "no (documentation only)" if fid == "N4" else "yes",
            }
        )
    return rows


def findings_csv() -> str:
    rows = findings_rows()
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def n1_n4_md() -> str:
    rows = {r["finding_id"]: r for r in findings_rows()}
    out = ["# Resolution of N1-N4 (taxonomy v2.1)", ""]
    for fid in ("N1", "N2", "N3", "N4"):
        r = rows[fid]
        out += [
            f"## {fid}",
            "",
            f"- Affected subjects: {r['affected_subject_ids']}",
            f"- Original A2b text: {r['original_review_text']}",
            f"- Demonstrated problem: {r['demonstrated_problem']}",
            f"- Resolution: {r['proposed_resolution']}",
            f"- Requires targeted validation: {r['requires_targeted_validation']}",
            "",
        ]
    return "\n".join(out)


def alignment_md() -> str:
    v2 = t21.load_v2()
    v21, _ = t21.build()
    b2 = {s["subject_id"]: s for s in tx.all_subjects(v2)}
    b21 = {s["subject_id"]: s for s in tx.all_subjects(v21)}
    out = [
        "# Definition / evidence alignment (A2b section 3)",
        "",
        "A2b found four shared concepts written in meaning terms (or with a wording that contradicts a criterion) while the language-specific criteria are observable form rules. The four subjects were identified from the original review text, not guessed. Conceptual equivalence, distributional equivalence and predictive equivalence stay distinct: no predictive claim is made and no equivalence status was changed.",
        "",
    ]
    for fid, sid in D_SUBJECTS.items():
        s2, s21 = b2[sid], b21[sid]
        out += [
            f"## {fid}: `{sid}`",
            "",
            f"- Declared equivalence status (unchanged): `{s21['cross_language_equivalence_status']}`; recommendation flag (unchanged): `{s21['recommendation_candidate']}`.",
            f"- Original shared definition (v2): {s2['shared_concept_definition']}",
            f"- Spanish criteria (v2.1): {s21['spanish_identification_criteria']['assign_when']} / do not: {s21['spanish_identification_criteria']['do_not_assign_when']}",
            f"- English criteria (v2.1): {s21['english_identification_criteria']['assign_when']} / do not: {s21['english_identification_criteria']['do_not_assign_when']}",
            "- Observable evidence required: the words of the prompt that realise the construction named in the definition.",
            f"- Problem: {PROBLEM[fid]}",
            f"- New shared definition (v2.1): {s21['shared_concept_definition']}",
            f"- Resolution: {RESOLUTION[fid]}",
            f"- Limitation kept: {s21['remaining_limitations']}",
            "",
        ]
    return "\n".join(out)


def conceptual_decisions_md() -> str:
    return (
        "# C0.6.4 / G3.1-FC - Conceptual decisions for `c064-shared-es-en-v2.1`\n\n"
        "Status: AI_ASSISTED_ONLY (executor Claude Sonnet 5.5; independent review A2c by a separate Sonnet agent, definitions only). Nothing here is human expert validation.\n"
        "Rules followed: v1 and v2 are immutable; the 38 subject IDs, domains, applicability, equivalence statuses and recommendation flags are unchanged; no category was added, removed or merged; every modification is in `taxonomy_errata_matrix.csv` with its change type and whether it can change model inference; no change was made after any v2.1 classifier output existed.\n\n"
        "## Decisions preserved from G3\n\n"
        "- gender_number_agreement explicit agreement rules; Spanish-only copula_selection; ir a / be going to excluded from infinitive complements; raw multilabel annotation of universal categories; attributive_adjective outside the shared recommendation vocabulary; the narrow opaque-formula exception (inventory of ten strings, whole-prompt scope).\n\n"
        "## Decisions taken in v2.1\n\n"
        "- N1 (boundary_rule_correction): suppression = exact membership in a closed ten-string inventory; all other formulas analysable.\n"
        "- N2 (documentation_correction): the v2 statement 'widens nothing' is replaced by the true description of the v1->v2 widening (+4 strings) and scope narrowing.\n"
        "- N3 (boundary_rule_correction + evidence_rule_correction): token-level co-reference criterion for reflexive_constructions vs object_pronouns, coexistence allowed.\n"
        "- N4 (documentation_correction): present_simple baselines named (identity vs v1/v2, broadening vs C0.6.3).\n"
        "- D1-D3 (limited_semantic_alignment): definitions name the form (future constructions, progressive construction, where the past marking sits).\n"
        "- D4 (definition_clarification + boundary_rule_correction): English -thing/-one extension stated as language-specific; Spanish algo/alguien + adjective excluded explicitly; no equivalence forced.\n\n"
        "## Known limitations carried over (not in scope)\n\n"
        "A2b minor items N5-N14 (e.g. EN 'Please' not in the frozen inventory while ES 'Por favor' is; global tense rule vs English do-support wording) are not corrected here; they are documented as known minor limitations.\n\n"
        "## What G3.1-FC does not decide\n\n"
        "Conceptual equivalence, distributional equivalence and predictive equivalence remain separate; nothing here establishes predictive transfer between SLAM and STAPLE.\n"
    )
