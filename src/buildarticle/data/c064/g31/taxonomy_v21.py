"""Build, review-pack and freeze the minimal errata taxonomy ``c064-shared-es-en-v2.1`` (G3.1-FC, phases B/C).

v2.1 is derived *programmatically* from the frozen v2 JSON by an explicit, auditable patch list; v1 and v2 are never
written. The 38 subject IDs, their domains, applicability and equivalence statuses are not touched. Every patch states
the finding(s) it resolves, one permitted change type, whether it can change model inference and the effect on the set
of prompts that qualified under v2. The errata matrix is generated from the actual v2/v2.1 text diff, so it cannot
misreport what changed.
"""

import copy
import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import taxonomy_v2 as tv2
from buildarticle.data.c064.g31 import common as c

V21_SCHEMA_VERSION = "c064-shared-taxonomy-schema-v2.1"
CHANGE_TYPES = (
    "documentation_correction",
    "definition_clarification",
    "boundary_rule_correction",
    "evidence_rule_correction",
    "limited_semantic_alignment",
)
SET_EFFECTS = (
    "none",
    "boundary_adjusted",
    "form_definition_aligned",
    "documentation_only",
)

# ---------------------------------------------------------------------------------------------------------------------
# Global rule addition (N3). The overlap rule already says overlap is legitimate; this rule adds the token-level
# co-reference criterion that follows from the two definitions and states that both labels may co-occur in one prompt.
# ---------------------------------------------------------------------------------------------------------------------
GLOBAL_RULE_ADDITIONS: list[str] = [
    "Pronoun tokens are judged one at a time and in the prompt's own language: a me/te/se/nos/os or -self/each other token that is co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest) counts only for pronouns.reflexive_constructions, and a pronoun token that meets the object_pronouns criteria and is not co-referent with the subject counts only for pronouns.object_pronouns (subject pronouns, prepositional pronouns, articles, passive se and impersonal se are unaffected by this rule). One token never counts for both, but one prompt may contain both kinds of token and then receives both labels (Se lo comió todo: dative-of-interest se plus object lo; She hurt herself and called him). This is not suppression between labels: the overlap rule above still applies to every other pair. The translation of a clitic into the other language is never evidence.",
]

# ---------------------------------------------------------------------------------------------------------------------
# Patches. Keys are v2 subject IDs (identical to v2.1 IDs). Scalar fields replace; es_when/es_not/en_when/en_not replace
# criteria text; list fields replace the whole list. "findings" lists the finding IDs resolved.
# ---------------------------------------------------------------------------------------------------------------------
PATCHES: dict[str, dict[str, Any]] = {
    "lexical_phraseology.formulaic_expressions": {
        "findings": ["N1", "N2"],
        "change_types": ["boundary_rule_correction", "documentation_correction"],
        "inference_effect": True,
        "set_effect": "boundary_adjusted",
        "semantic_impact": "N1: the suppression decision is now by exact membership in one closed inventory of ten whole strings, and the v2 'productive-variation' test is demoted from operational test to rationale. Formulas with a noun slot that are not in the inventory (Feliz cumpleaños), and formulas the v2 text had called 'listed' without listing them (Hasta mañana, Hola, adiós), are explicitly analysable: formulaic_expressions plus every normal grammar label. The inventory itself and the whole-prompt scope are unchanged from v2. N2: the v2 statement 'keeps the v1 inventory and widens nothing' was false; v2 widened the v1 six-string inventory by four same-family variants (Buenas tardes, Buenas noches, Good evening, Good night) and narrowed the previously unspecified scope to whole prompts. The widening is kept (G3 decision, not reopened) and now correctly described.",
        "reason": "A2b N1 (the test and its examples contradicted the inventory: noun-slot family vs 'noun slot is analysable'; Hasta mañana and Hola/adiós not in the inventory) and N2 ('widens nothing' misdescribed a widening of the suppression set).",
        "boundary_conditions": [
            "Borderline fixed collocations are not assigned.",
            "Opaque-formula exception (the only suppression rule in this taxonomy): a prompt whose words all belong to the closed inventory below receives formulaic_expressions and no other label. The inventory is a closed list of whole strings, applied by exact membership and never extended by analogy. Spanish: Por favor, De nada, Hasta luego, Buenos días, Buenas tardes, Buenas noches. English: Good morning, Good evening, Good night, You're welcome.",
            "Every other conventional formula is analysable: it receives formulaic_expressions and also keeps every normal grammar label. This holds for formulas with a verb, a person or tense slot or an open slot (Me llamo Ana, Lo siento, Mucho gusto, How are you?, I'm sorry, Nice to meet you, See you later) and equally for formulas without a verb that are not in the inventory (Feliz cumpleaños, Hola, Gracias, Hasta mañana, Happy birthday, Hello, Thank you). Being a formula never suppresses; only membership in the inventory does.",
            "A formula inside a larger sentence suppresses nothing: in Dile buenos días a tu madre or Say good morning to her the grammar labels of the whole sentence are assigned. A prompt made only of inventory strings, with an optional vocative (a name or a title such as señor or Ana), a coordinating y/and and punctuation (Buenos días, señor; Buenas noches y hasta luego; Good morning, and good night), is still 'only formulas' and receives formulaic_expressions only, so the vocative does not yield formal_informal_address; any other word keeps its labels, so ¡Hola y adiós! (Hola and adiós are not inventory strings) is analysable. Suppression is never a pedagogical-importance veto.",
            "Single-word cries and interjections (¡Socorro!, Help!) are a documented boundary case: they may be marked uncertain by a reviewer and are not resolved by a rule.",
        ],
        "rationale": "The concept (conventional formula) is shared; the exception to the no-suppression rule is a closed inventory applied by exact membership. Why these strings are frozen (justification, not an operational test): a learner cannot give them a different person, tense or number, or replace a word, and keep the meaning, so grammar labels would record structure that is not computed. History (errata N2, checked against the frozen v1 JSON, boundary_conditions of this subject): v1 names six fully opaque formulas (Por favor, De nada, Hasta luego, Buenos días, Good morning, You're welcome) without restricting the rule to whole prompts; v2 widened that inventory by four same-family greeting variants (Buenas tardes, Buenas noches, Good evening, Good night) and restricted the suppression to prompts that consist only of inventory strings; v2.1 keeps both decisions. The English exclusion list contains no Spanish examples.",
        "matrix_examples": {
            "positive": [
                "Buenas noches.",
                "De nada.",
                "Hasta luego.",
                "Good night.",
                "You're welcome.",
            ],
            "negative": ["La sopa está caliente."],
            "boundary": [
                "Buenas tardes, señor. (inventory + vocative: suppressed)",
                "Good evening, and good night. (inventory + connector: suppressed)",
                "¡Hola y adiós! (not inventory strings: analysable)",
                "Dile buenos días a tu madre. (formula inside a sentence: nothing suppressed)",
                "Feliz cumpleaños, Ana. / Hasta mañana. (formulas outside the inventory: analysable, not suppressed)",
                "¡Socorro! (one-word cry: unresolved by rule)",
            ],
        },
        "diagnostic_cases": ["G31-R01", "G31-R02", "G31-F01", "G31-F02"],
    },
    "tense_aspect.present_simple": {
        "findings": ["N4"],
        "change_types": ["documentation_correction"],
        "inference_effect": False,
        "set_effect": "documentation_only",
        "semantic_impact": "None for model inference and for the qualifying set: the classifier-visible text is unchanged. The v2 migration row ('identity: v1 label sets are valid v2 label sets') was correct relative to v1, which already counted finite copulas; the rationale sentence 'the historical text excluded copulas' referred to the older C0.6.3 presence text. Relative to C0.6.3 the label is a broadening; relative to v1 and v2 it is an identity.",
        "reason": "A2b N4: the migration matrix said 'none/identity' while the rationale said 'the historical text excluded copulas'; the two referred to different baselines (C0.6.3 vs v1) without saying so.",
        "rationale": "Form-based in both languages. Spanish presente also covers ongoing and near-future readings that English expresses with other forms, so the label records the verb form only. Copulas: the historical C0.6.3 presence text excluded copulas here but included be in past_simple; review A2 required one uniform rule, so copulas count in all three simple tenses and modals in none. The G2 taxonomy v1, v2 and v2.1 all count finite copulas (v1 already did, via 'be/ser/estar included'): relative to v1 and v2 this subject is an identity, relative to C0.6.3 it is a broadening.",
        "matrix_examples": {
            "positive": ["Ella es alta.", "She is tall.", "Mi hermana trabaja en un banco."],
            "negative": ["Estoy leyendo un libro.", "I am reading a book.", "Tienes que estudiar."],
            "boundary": [
                "Él está cansado. (finite copula: assigned)",
                "Estoy leyendo. (auxiliary of a progressive: not assigned)",
            ],
        },
        "diagnostic_cases": ["G31-R05", "G31-R06", "G31-F10"],
    },
    "pronouns.reflexive_constructions": {
        "findings": ["N3"],
        "change_types": ["boundary_rule_correction", "evidence_rule_correction"],
        "inference_effect": True,
        "set_effect": "boundary_adjusted",
        "semantic_impact": "The Spanish assign/do-not lists now say what the v2 boundary text already said (dative-of-interest clitics co-referent with the subject count here), and the interaction with object_pronouns is stated once, token by token, in this subject, in object_pronouns and in a global rule. The qualifying set intended by v2 for reflexive_constructions is unchanged, but the classifier-visible assign/do-not lists now say it explicitly, which can change annotation at the dative-of-interest edge; the object_pronouns side narrows at the same edge (see that row).",
        "reason": "A2b N3: the overlap with object_pronouns was stated only in a boundary sentence of reflexive_constructions; object_pronouns still listed me/te/se/nos before the verb and excluded only 'reflexive or reciprocal', so Me comí la pizza received two incompatible instructions.",
        "es_when": "A verb with a reflexive, reciprocal, pronominal or dative-of-interest clitic me/te/se/nos/os that is co-referent with the subject (me llamo, se levanta, nos vemos, lavarse, se arrepiente, Ana no se había comprado nada, Me comí la pizza).",
        "es_not": "Passive se (Se venden casas: passive_voice); impersonal se with no patient (Se vive bien aquí: no label); any object clitic that is not co-referent with the subject (le, lo, la, and me/te/nos in Ella me da el libro: object_pronouns).",
        "boundary_conditions": [
            "Many Spanish pronominal verbs (levantarse, llamarse) have no reflexive form in English; presence is judged in the source prompt only.",
            "Judge each clitic token on its own. A clitic me/te/se/nos/os co-referent with the subject counts here, also when it is a dative-of-interest clitic (Ana no se había comprado nada; Me comí la pizza), and then it is not counted as an object pronoun. A different token of the same prompt that is not co-referent with the subject (lo in Se lo comió todo) is judged under object_pronouns, so one prompt can receive both labels. Impersonal and passive se still do not count.",
            "English has no dative-of-interest clitic; judge -self/-selves and each other in the English prompt only. A prompt that contains both a reflexive and a non-co-referent object pronoun receives both labels (She hurt herself and called him).",
        ],
        "es_positive": ["Me llamo Ana.", "Ellos se ven cada día.", "Se lo comió todo."],
        "matrix_examples": {
            "positive": [
                "Me llamo Ana.",
                "Me comí la pizza.",
                "Se lo comió todo.",
                "He hurt himself.",
            ],
            "negative": ["Se venden casas.", "Ella me da el libro.", "I did it myself."],
            "boundary": [
                "Se lo comió todo. (se: reflexive; lo: object; both labels)",
                "She hurt herself and called him. (both labels)",
                "Siéntate aquí. (reflexive clitic only)",
            ],
        },
        "diagnostic_cases": ["G31-R03", "G31-R04", "G31-R10", "G31-F03", "G31-F04"],
    },
    "pronouns.object_pronouns": {
        "findings": ["N3"],
        "change_types": ["boundary_rule_correction", "evidence_rule_correction"],
        "inference_effect": True,
        "set_effect": "boundary_adjusted",
        "semantic_impact": "Narrows the Spanish qualifying set at one edge: a me/te/se/nos/os token that is co-referent with the subject, including a dative-of-interest clitic (Me comí la pizza), no longer counts as an object pronoun; the v2 text left this edge to an unrelated 'reflexive or reciprocal' exclusion. Clitics that are not co-referent with the subject (Ella me da el libro, No lo veo, Se lo dije) still count. English criteria are unchanged in effect.",
        "reason": "A2b N3: object_pronouns assigned me/te/se/nos 'before the verb' and excluded only 'reflexive or reciprocal', while reflexive_constructions said dative-of-interest clitics receive 'reflexive_constructions only'; global rule 19 says do-not lists are exhaustive, so the edge was undecidable.",
        "es_when_append": " that are not co-referent with the subject",
        "es_not": "A me/te/se/nos/os token co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest: reflexive_constructions); lo/la/los/las as articles; subject pronouns; prepositional pronouns (a mí, para ti).",
        "en_not": "Reflexive -self forms and reciprocal each other / one another (reflexive_constructions); subject pronouns; pronouns after a preposition (for him).",
        "boundary_conditions": [
            "The object pronoun of a preposition is excluded in both languages for symmetry.",
            "Judge each pronoun token on its own and in the prompt's language only. A token co-referent with the subject belongs to reflexive_constructions and is not counted here; a token that is not co-referent counts here and not as a reflexive (me in Ella me da el libro, lo in No lo veo, se standing for le/les in Se lo dije, him in She called him). One prompt may contain both kinds of token and then receives both labels (Se lo comió todo; She hurt herself and called him).",
        ],
        "es_positive": ["Ella me da el libro.", "No lo veo.", "Se lo comió todo."],
        "es_negative": ["Me lavo las manos.", "Es para ti.", "Me comí la pizza."],
        "en_positive": [
            "She gives me the book.",
            "I do not see him.",
            "She hurt herself and called him.",
        ],
        "matrix_examples": {
            "positive": [
                "Ella me da el libro.",
                "No lo veo.",
                "Se lo comió todo.",
                "She called him.",
            ],
            "negative": [
                "Me lavo las manos.",
                "Me comí la pizza.",
                "I wash myself.",
                "It is for him.",
            ],
            "boundary": [
                "Se lo comió todo. (lo: object; se: reflexive; both labels)",
                "Ana no se había comprado nada. (se: reflexive only)",
                "Se lo dije. (se = le: object only)",
            ],
        },
        "diagnostic_cases": ["G31-R04", "G31-R03", "G31-R10", "G31-F03", "G31-F04"],
    },
    "tense_aspect.future_reference": {
        "findings": ["D1"],
        "change_types": ["limited_semantic_alignment"],
        "inference_effect": True,
        "set_effect": "form_definition_aligned",
        "semantic_impact": "The shared definition ('refers to a time after the present') described a meaning, while the criteria and the documented limitations already assigned by form (conjectural futuro Serán las tres, volitional will Will you help?, hortative vamos a). The definition now names the form. The criteria are unchanged, so the qualifying set under the criteria is unchanged; the classifier-visible concept no longer invites withholding the label from a future form with a non-future reading. Cross-language equivalence is claimed only for the listed future constructions (futuro simple/will and ir a/be going to) and not for time reference or usage.",
        "reason": "A2b section 3: shared concept written in meaning terms, language rules form-only.",
        "shared_concept_definition": "A verb form built with one of the listed future constructions: the Spanish futuro simple, English will/shall + base verb, or a future periphrasis (ir a + infinitive; be going to + infinitive). The label is assigned by this construction: it records the form, not whether the sentence refers to a time after the present.",
        "boundary_conditions": [
            "will is excluded from modal_verbs by a scoping decision (that label covers ability, permission, obligation, advice and possibility), not because will is not a modal auxiliary.",
            "ir a / be going to + infinitive is an auxiliary periphrasis, not a main verb that takes a complement.",
            "Assignment is by form: a futuro simple, will/shall or ir a / be going to + infinitive is assigned whatever its reading (conjectural Serán las tres, volitional or request will in Will you help me?, hortative vamos a); a present form with a future time word is not assigned.",
        ],
        "matrix_examples": {
            "positive": [
                "Mañana viajaré a Lima.",
                "Van a venir el lunes.",
                "Serán las tres.",
                "Will you help me?",
            ],
            "negative": [
                "Mañana viajo a Lima.",
                "I travel to Lima tomorrow.",
                "I am leaving tomorrow.",
            ],
            "boundary": ["Serán las tres. (conjectural futuro: assigned by form)"],
        },
        "diagnostic_cases": ["G31-R09", "G31-R04", "G31-F05", "G31-F06"],
    },
    "tense_aspect.present_progressive": {
        "findings": ["D2"],
        "change_types": ["limited_semantic_alignment"],
        "inference_effect": True,
        "set_effect": "form_definition_aligned",
        "semantic_impact": "The shared definition ('presents the action as in progress') described a meaning, while the English criterion assigns be + V-ing 'even with a future time word' and the Spanish criterion excludes ongoing readings without estar + gerundio. The definition now names the construction. Criteria unchanged; equivalence status unchanged (shared_equivalent), claimed for the construction only, not for the in-progress reading or for usage.",
        "reason": "A2b section 3: shared concept written in meaning terms, language rules form-only.",
        "shared_concept_definition": "A present-tense form of the auxiliary estar/be followed by a gerund/-ing form of a lexical verb (the progressive construction). The label is assigned by this construction: it records the form, not whether the action is in progress.",
        "boundary_conditions": [
            "Spanish present-tense sentences with an ongoing reading are not progressive; only the overt estar + gerundio construction counts.",
            "English be + V-ing counts even with a future time word (I am leaving tomorrow): the construction, not the in-progress reading, is the evidence.",
        ],
        "matrix_examples": {
            "positive": [
                "Estamos esperando el autobús.",
                "We are waiting for the bus.",
                "I am leaving tomorrow.",
            ],
            "negative": ["Espero el autobús ahora.", "I wait for the bus.", "He was sleeping."],
            "boundary": ["I am leaving tomorrow. (construction counts; future_reference does not)"],
        },
        "diagnostic_cases": ["G31-R07", "G31-F06", "G31-F10"],
    },
    "tense_aspect.past_simple": {
        "findings": ["D3"],
        "change_types": ["limited_semantic_alignment"],
        "inference_effect": True,
        "set_effect": "form_definition_aligned",
        "semantic_impact": "The shared definition said 'one-word past-tense form' while the English criterion assigns two-word did-support (did you see?, I did not go). The definition now says where the past marking sits (the verb itself, or did in English do-support). Criteria unchanged; qualifying set unchanged. Counts remain non-comparable across languages (documented limitation).",
        "reason": "A2b section 3: shared definition contradicted an English criterion. The exclusion of the auxiliary of a compound, passive or progressive form restates global rule 23 and the v2 progressive/passive boundaries; it is not a new exclusion.",
        "shared_concept_definition": "A finite lexical or copular verb in a simple past-tense form that is not itself marked as imperfective: the past marking sits on the verb itself or, in English do-support, on did. Spanish: pretérito indefinido. English: simple past, whatever its reading (completed event, state or habit). Modals and the auxiliary of a compound, passive or progressive form (have/had/haber, be) are excluded. Decided by the form in the source prompt only, never by how the sentence would be translated.",
        "boundary_conditions": [
            "English simple past is aspectually unmarked: 'When I was young I lived in Madrid' receives past_simple only, because the form, not the habitual reading, is the evidence.",
            "Spanish indefinido of ser/estar (fue, estuve) counts; imperfecto (era, estaba) does not.",
            "English did-support (Did you see the film? I did not go) counts: the past marking sits on did, which is a separate word but the only past form of that verb group.",
        ],
        "matrix_examples": {
            "positive": [
                "Ayer compré un libro.",
                "Yesterday I bought a book.",
                "Did you see the film?",
            ],
            "negative": [
                "Yo compraba libros cada semana.",
                "I have bought a book.",
                "I used to buy books.",
            ],
            "boundary": ["Did you see the film? (did-support counts)"],
        },
        "diagnostic_cases": ["G31-R08", "G31-F07"],
    },
    "noun_phrase.attributive_adjective": {
        "findings": ["D4"],
        "change_types": ["definition_clarification", "boundary_rule_correction"],
        "inference_effect": True,
        "set_effect": "boundary_adjusted",
        "semantic_impact": "The shared definition said 'modifying a noun' while the English criterion also assigns an adjective after -thing/-one (something interesting). The extension is kept (as in v2) and now stated in the definition as English-specific; the Spanish criteria are not broadened and now name algo/alguien/nada/nadie + adjective in the do-not list (an explicit exclusion that makes the documented v2 intent operational), so the cross-language difference is documented instead of removed. No equivalence is forced; counts of this subject are not comparable across languages on that pattern. The subject stays outside the shared recommendation vocabulary.",
        "reason": "A2b section 3: the English rule assigned a pattern outside the shared definition and with no Spanish counterpart; A2c M2: the justification must be the documented v2 decision, not a claim that the head differs.",
        "shared_concept_definition": "An attributive adjective modifying a noun inside a noun phrase. English additionally assigns, as a documented language-specific extension kept from v2, an adjective that follows an indefinite pronoun in -thing/-one (something interesting, someone special). Spanish does not assign the corresponding pattern with algo/alguien/nada/nadie (algo interesante): the asymmetry is kept as in v2 instead of being removed by broadening the Spanish criteria, which would force an equivalence the definitions do not support.",
        "es_not": "A predicate adjective after a copula; a participle in a verb form; an adjective used as a noun (los ricos); an adjective after algo/alguien/nada/nadie (algo interesante: documented asymmetry with English something interesting); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (muchos, otro, mismo, último, primer, mi, ese).",
        "es_negative": ["La casa es blanca.", "Quiero algo interesante."],
        "boundary_conditions": [
            "The label records the presence of an attributive adjective, not a position difficulty. The historical ID adjective_placement named placement while its C0.6.3 presence definition and the G2 criteria already measured presence; this ID names what is measured and is mapped to the historical ID in the migration matrix.",
            "Asymmetry kept as in v2: English something interesting is assigned, Spanish algo interesante is not. The difference is documented, not removed, because broadening the Spanish criteria would force an equivalence that the definitions do not support. Counts of this subject are not comparable across languages on that pattern.",
        ],
        "matrix_examples": {
            "positive": [
                "Tengo una casa blanca.",
                "I have a white house.",
                "I want something interesting.",
            ],
            "negative": ["La casa es blanca.", "The house is white.", "Quiero algo interesante."],
            "boundary": [
                "I want something interesting. (English extension: assigned)",
                "Quiero algo interesante. (Spanish: not assigned, documented v2 asymmetry)",
            ],
        },
        "diagnostic_cases": ["G31-F08", "G31-F09", "G31-F02"],
    },
}


def load_v2() -> dict[str, Any]:
    return tv2.load_frozen(c.V2_DIR)


def apply_patch(s: dict[str, Any], patch: dict[str, Any]) -> None:
    for key, field in (
        ("shared_concept_definition", "shared_concept_definition"),
        ("rationale", "rationale"),
        ("es_positive", "spanish_positive_examples"),
        ("es_negative", "spanish_negative_examples"),
        ("en_positive", "english_positive_examples"),
        ("en_negative", "english_negative_examples"),
    ):
        if key in patch:
            s[field] = patch[key] if isinstance(patch[key], str) else list(patch[key])
    if "es_when_append" in patch:
        crit = s["spanish_identification_criteria"]
        crit["assign_when"] = crit["assign_when"].rstrip(".") + patch["es_when_append"] + "."
    if "boundary_conditions" in patch:
        s["boundary_conditions"] = list(patch["boundary_conditions"])
    for key, (crit, part) in {
        "es_when": ("spanish_identification_criteria", "assign_when"),
        "es_not": ("spanish_identification_criteria", "do_not_assign_when"),
        "en_when": ("english_identification_criteria", "assign_when"),
        "en_not": ("english_identification_criteria", "do_not_assign_when"),
    }.items():
        if key in patch:
            s[crit][part] = patch[key]


def build() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (v2.1 taxonomy dict, one change record per subject)."""
    v2 = load_v2()
    v21 = copy.deepcopy(v2)
    v21["taxonomy_version"] = c.V21_VERSION
    v21["taxonomy_schema_version"] = V21_SCHEMA_VERSION
    v21["derived_from"] = c.V2_VERSION
    v21["validation_status"] = "provisional_ai_reviewed_not_expert_validated"
    v21["global_rules"] = [*v2["global_rules"], *GLOBAL_RULE_ADDITIONS]
    ids_before = [s["subject_id"] for s in tx.all_subjects(v2)]
    records: list[dict[str, Any]] = []
    for dom in v21["domains"]:
        for s in dom["subjects"]:
            sid = s["subject_id"]
            s["v2_subject_id"] = sid
            patch = PATCHES.get(sid)
            if patch:
                apply_patch(s, patch)
            ct = list(patch["change_types"]) if patch else []
            s["v21_change_types"] = ct
            s["v21_set_effect_vs_v2"] = patch["set_effect"] if patch else "none"
            records.append(
                {
                    "v2_subject_id": sid,
                    "v21_subject_id": sid,
                    "findings": list(patch["findings"]) if patch else [],
                    "change_types": ct,
                    "set_effect": s["v21_set_effect_vs_v2"],
                    "inference_effect": bool(patch["inference_effect"]) if patch else False,
                }
            )
    # Global rule N3 touches every pronoun classification; it is recorded as a GLOBAL change row in the matrix.
    ids_after = [s["subject_id"] for s in tx.all_subjects(v21)]
    if ids_after != ids_before or len(ids_after) != 38:
        raise ValueError("subject IDs changed or count != 38")
    for r in records:
        for t in r["change_types"]:
            if t not in CHANGE_TYPES:
                raise ValueError(f"unknown change type {t}")
    return v21, records


# ----------------------------------------------------------------------------------------------------- errata matrix
MATRIX_COLUMNS = [
    "finding_id", "affected_subject_id", "old_definition", "new_definition", "old_rule", "new_rule",
    "change_type", "affects_model_inference", "semantic_impact", "reason", "positive_examples",
    "negative_examples", "boundary_examples", "affected_diagnostic_cases",
]  # fmt: skip


def _rule_text(s: dict[str, Any]) -> str:
    es, en = s["spanish_identification_criteria"], s["english_identification_criteria"]
    return " || ".join(
        [
            f"ES assign: {es['assign_when']}",
            f"ES do-not: {es['do_not_assign_when']}",
            f"EN assign: {en['assign_when']}",
            f"EN do-not: {en['do_not_assign_when']}",
            "Boundaries: " + " ".join(s["boundary_conditions"]),
        ]
    )


FINDING_TEXT: dict[str, dict[str, str]] = {
    "N1": {
        "type": "boundary_rule_correction",
        "summary": "Opaque-formula test and examples contradicted the inventory",
    },
    "N2": {
        "type": "documentation_correction",
        "summary": "'keeps the v1 inventory and widens nothing' misdescribed a widening",
    },
    "N3": {
        "type": "boundary_rule_correction",
        "summary": "Overlap of reflexive_constructions and object_pronouns stated in one place only",
    },
    "N4": {
        "type": "documentation_correction",
        "summary": "present_simple migration/rationale referred to two baselines without saying so",
    },
    "D1": {"type": "limited_semantic_alignment", "summary": "future_reference: meaning definition vs form criteria"},
    "D2": {"type": "limited_semantic_alignment", "summary": "present_progressive: meaning definition vs form criteria"},
    "D3": {"type": "limited_semantic_alignment", "summary": "past_simple: 'one-word' definition vs did-support criterion"},
    "D4": {"type": "definition_clarification", "summary": "attributive_adjective: English -thing/-one extension outside the shared definition"},
}  # fmt: skip

N_ROW_TYPES: dict[tuple[str, str], str] = {
    ("N1", "lexical_phraseology.formulaic_expressions"): "boundary_rule_correction",
    ("N2", "lexical_phraseology.formulaic_expressions"): "documentation_correction",
    ("N3", "pronouns.reflexive_constructions"): "boundary_rule_correction",
    ("N3", "pronouns.object_pronouns"): "boundary_rule_correction",
}


def errata_matrix(v2: dict[str, Any], v21: dict[str, Any]) -> list[dict[str, Any]]:
    b2 = {s["subject_id"]: s for s in tx.all_subjects(v2)}
    b21 = {s["subject_id"]: s for s in tx.all_subjects(v21)}
    rows: list[dict[str, Any]] = []
    for sid, patch in PATCHES.items():
        ex = patch["matrix_examples"]
        for fid in patch["findings"]:
            ctype = N_ROW_TYPES.get((fid, sid)) or "+".join(patch["change_types"])
            if fid == "N2":
                inference = False
                impact = "Statement correction, no inference effect of its own. The v2 sentence 'keeps the v1 inventory and widens nothing' is replaced by the true description: relative to v1 (six named strings, scope not restricted to whole prompts), v2 widened the suppression inventory by four same-family strings (Buenas tardes, Buenas noches, Good evening, Good night) and restricted suppression to prompts that consist only of inventory strings; v2.1 keeps both G3 decisions. Prompts consisting only of those four strings lose their grammar labels in v2 and v2.1."
            elif fid == "N1":
                inference = True
                impact = "The inventory itself (the ten strings listed in the v2 text) is unchanged. What changes is the operational rule and the v2 examples: suppression is now exact membership in that closed list, so the v2 examples that treated Hola/adiós as frozen ('¡Hola y adiós!') and Hasta mañana as a listed formula are narrowed: they are analysable in v2.1 (formulaic_expressions plus every normal grammar label). Feliz cumpleaños stays analysable. This changes annotation at the edge and is a boundary correction, not a wording fix."
            else:
                inference = bool(patch["inference_effect"])
                impact = patch["semantic_impact"]
            rows.append(
                {
                    "finding_id": fid,
                    "affected_subject_id": sid,
                    "old_definition": b2[sid]["shared_concept_definition"],
                    "new_definition": b21[sid]["shared_concept_definition"],
                    "old_rule": _rule_text(b2[sid]),
                    "new_rule": _rule_text(b21[sid]),
                    "change_type": ctype,
                    "affects_model_inference": "yes" if inference else "no",
                    "semantic_impact": impact,
                    "reason": patch["reason"],
                    "positive_examples": " | ".join(ex["positive"]),
                    "negative_examples": " | ".join(ex["negative"]),
                    "boundary_examples": " | ".join(ex["boundary"]),
                    "affected_diagnostic_cases": " ".join(patch["diagnostic_cases"]),
                }
            )
    rows.append(
        {
            "finding_id": "N3",
            "affected_subject_id": "GLOBAL",
            "old_definition": "(no global rule on pronoun-token co-reference)",
            "new_definition": "(unchanged)",
            "old_rule": "Overlap between subjects is legitimate multilabel overlap ... (global rule on overlap)",
            "new_rule": GLOBAL_RULE_ADDITIONS[0],
            "change_type": "boundary_rule_correction",
            "affects_model_inference": "yes",
            "semantic_impact": "Adds one global rule that states the token-level co-reference criterion shared by reflexive_constructions and object_pronouns and says that both labels may co-occur in one prompt. It is not an exclusivity rule between labels and it does not touch any other pair of subjects.",
            "reason": "A2b N3: the interaction must be consistent across both subject definitions and the global multilabel rules.",
            "positive_examples": "Se lo comió todo. | She hurt herself and called him.",
            "negative_examples": "Ella me da el libro. (reflexive absent) | Me lavo las manos. (object absent)",
            "boundary_examples": "Se lo dije. (se = le: object only)",
            "affected_diagnostic_cases": "G31-R03 G31-R04 G31-R10 G31-F03 G31-F04",
        }
    )
    order = {k: i for i, k in enumerate(FINDING_TEXT)}
    rows.sort(key=lambda r: (order[r["finding_id"]], r["affected_subject_id"]))
    return rows


def matrix_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=MATRIX_COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


# ----------------------------------------------------------------------------------------------------- migration
MIGRATION_HEADER = [
    "v2_subject_id", "v21_subject_id", "findings", "change_types", "effect_on_qualifying_set_vs_v2",
    "affects_model_inference", "v2_recommendation", "v21_recommendation", "v2_equivalence_status",
    "v21_equivalence_status", "label_migration_rule", "baseline_note", "v1_subject_id",
]  # fmt: skip

BASELINE_NOTES: dict[str, str] = {
    "tense_aspect.present_simple": "Relative to v1 and v2: identity (finite copulas already counted in v1). Relative to the historical C0.6.3 presence text: broadening (copulas were excluded there). v2 migration row said 'none' for the v1->v2 step, which is correct.",
    "lexical_phraseology.formulaic_expressions": "v1->v2 restated: suppression inventory widened by four same-family variants (Buenas tardes, Buenas noches, Good evening, Good night) and suppression scope narrowed from unspecified to whole prompts; v2->v2.1: inventory and scope unchanged, rule made coherent.",
}


def migration_rows(
    v2: dict[str, Any], v21: dict[str, Any], records: list[dict[str, Any]]
) -> list[list[str]]:
    b2 = {s["subject_id"]: s for s in tx.all_subjects(v2)}
    b21 = {s["subject_id"]: s for s in tx.all_subjects(v21)}
    rows = []
    for r in records:
        sid = r["v2_subject_id"]
        if r["set_effect"] == "none":
            rule = "identity: v2 label sets are valid v2.1 label sets (v2 predictions stay historical evidence; they are not v2.1 cache entries)"
        elif r["set_effect"] == "documentation_only":
            rule = "identity: documentation correction only; classifier-visible text unchanged; v2 label sets are valid"
        else:
            rule = "identity ID; v2 predictions are NOT reused as v2.1 annotations (taxonomy hash is part of the cache identity); re-annotate under the v2.1 text; items at the changed boundary are expected to be the only ones that differ"
        rows.append(
            [
                sid,
                r["v21_subject_id"],
                "+".join(r["findings"]) or "none",
                "+".join(r["change_types"]) or "none",
                r["set_effect"],
                "yes" if r["inference_effect"] else "no",
                b2[sid]["recommendation_candidate"],
                b21[sid]["recommendation_candidate"],
                b2[sid]["cross_language_equivalence_status"],
                b21[sid]["cross_language_equivalence_status"],
                rule,
                BASELINE_NOTES.get(sid, ""),
                b21[sid]["v1_subject_id"],
            ]
        )
    return rows


def migration_sha256(rows: list[list[str]]) -> str:
    text = json.dumps([MIGRATION_HEADER, *rows], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    return c.sha256_lf_file(path)


# ----------------------------------------------------------------------------------------------------- rendering
def render_markdown(v21: dict[str, Any]) -> str:
    subs = tx.all_subjects(v21)
    counts: dict[str, int] = {}
    for s in subs:
        k = s["cross_language_equivalence_status"]
        counts[k] = counts.get(k, 0) + 1
    out = [
        f"# Shared taxonomy `{v21['taxonomy_version']}`",
        "",
        f"Schema `{v21['taxonomy_schema_version']}`; derived from `{v21['derived_from']}` (immutable, unchanged); "
        f"{len(subs)} subjects in {len(v21['domains'])} domains; validation status: `{v21['validation_status']}` "
        "(AI-assisted review, not expert linguistic validation).",
        "",
        f"Equivalence status counts: {json.dumps(counts, sort_keys=True)}.",
        "",
        f"Evidence basis: {v21['evidence_note']}",
        "",
        "## Language-specific rules",
        "",
        *[f"- {r}" for r in v21["language_specific_rules"]],
        "",
        "## Global rules",
        "",
        *[f"- {r}" for r in v21["global_rules"]],
        "",
    ]
    for d in v21["domains"]:
        out += [f"## {d['domain']} - {d['name']}", "", d["definition"], ""]
        for s in d["subjects"]:
            es, en = s["spanish_identification_criteria"], s["english_identification_criteria"]
            out += [
                f"### `{s['subject_id']}` - {s['name']}",
                f"- Status: `{s['cross_language_equivalence_status']}`; recommendation: `{s['recommendation_candidate']}`; "
                f"languages: {', '.join(s['applicable_languages'])}; v1 ID: `{s['v1_subject_id']}`; v2.1 change: {', '.join(s['v21_change_types']) or 'none'} "
                f"(effect on qualifying set vs v2: {s['v21_set_effect_vs_v2']})",
                f"- Shared concept: {s['shared_concept_definition']}",
                f"- ES assign when: {es['assign_when']}",
                f"- ES do not assign when: {es['do_not_assign_when']}",
                f"- EN assign when: {en['assign_when']}",
                f"- EN do not assign when: {en['do_not_assign_when']}",
                f"- ES examples +: {' | '.join(s['spanish_positive_examples']) or '-'}; -: {' | '.join(s['spanish_negative_examples']) or '-'}",
                f"- EN examples +: {' | '.join(s['english_positive_examples']) or '-'}; -: {' | '.join(s['english_negative_examples']) or '-'}",
                f"- Boundaries: {' '.join(s['boundary_conditions']) or '-'}",
                f"- Rationale: {s['rationale']}",
                f"- Limitations: {s['remaining_limitations'] or '-'}",
                "",
            ]
    return "\n".join(out)


def render_all(v21: dict[str, Any]) -> dict[str, str]:
    return {
        "shared_taxonomy.json": tx.taxonomy_json_text(v21),
        "shared_taxonomy.md": render_markdown(v21),
        "taxonomy_view_es.md": tx.render_language_view(v21, "es") + "\n",
        "taxonomy_view_en.md": tx.render_language_view(v21, "en") + "\n",
    }


def view_diff_subjects(v2: dict[str, Any], v21: dict[str, Any]) -> dict[str, list[str]]:
    """Subjects whose classifier-visible text (per language view) differs between v2 and v2.1."""
    out: dict[str, list[str]] = {"es": [], "en": []}
    for lang in ("es", "en"):
        crit = "spanish" if lang == "es" else "english"
        for s2, s21 in zip(tx.all_subjects(v2), tx.all_subjects(v21), strict=True):
            if lang not in s21["applicable_languages"]:
                continue
            keys = (
                "shared_concept_definition",
                f"{crit}_identification_criteria",
                f"{crit}_positive_examples",
                f"{crit}_negative_examples",
                "boundary_conditions",
            )
            if any(s2[k] != s21[k] for k in keys):
                out[lang].append(s21["subject_id"])
    return out


def build_draft(dest: Path) -> dict[str, Any]:
    """Write the review draft (unfrozen) under ``dest``; used for the independent pre-freeze review."""
    v2 = load_v2()
    v21, records = build()
    texts = render_all(v21)
    for name, text in texts.items():
        c.write_text(dest / name, text)
    c.write_text(dest / "taxonomy_errata_matrix.csv", matrix_csv(errata_matrix(v2, v21)))
    rows = migration_rows(v2, v21, records)
    write_csv(dest / "taxonomy_migration.csv", MIGRATION_HEADER, rows)
    return {
        "taxonomy_sha256": tx.taxonomy_sha256(v21),
        "migration_sha256": migration_sha256(rows),
        "view_diff": view_diff_subjects(v2, v21),
    }


V1_INVENTORY = (
    "Por favor",
    "De nada",
    "Hasta luego",
    "Buenos días",
    "Good morning",
    "You're welcome",
)
V2_ADDED = ("Buenas tardes", "Buenas noches", "Good evening", "Good night")


def verify_n2_history() -> dict[str, Any]:
    """Check the N2 statement against the frozen v1 and v2 JSON (v1 names six strings; v2 adds exactly four)."""
    sid = "lexical_phraseology.formulaic_expressions"
    v1 = tx.load_frozen(tx.TAXONOMY_DIR.parent / "c064-shared-es-en-v1")
    v2 = load_v2()
    t1 = " ".join(
        next(s for s in tx.all_subjects(v1) if s["subject_id"] == sid)["boundary_conditions"]
    )
    t2 = " ".join(
        next(s for s in tx.all_subjects(v2) if s["subject_id"] == sid)["boundary_conditions"]
    )
    v1_opaque = t1.split("Fully opaque formulas (", 1)[1].split(")", 1)[0]
    res = {
        "v1_names_six_strings": all(x in v1_opaque for x in V1_INVENTORY),
        "v1_lacks_added_four": not any(x in v1_opaque for x in V2_ADDED),
        "v2_contains_added_four": all(x in t2 for x in V2_ADDED),
        "v2_says_widens_nothing": "widens nothing" in t2,
    }
    if not all(res.values()):
        raise ValueError(f"N2 history check failed: {res}")
    return res


def freeze(review_md: str, out_dir: Path = c.V21_DIR) -> dict[str, Any]:
    """Write the v2.1 bundle once (write-once; refuses to overwrite a differing frozen file)."""
    from buildarticle.data.c064.g31 import findings as fd

    history = verify_n2_history()
    v2 = load_v2()
    v21, records = build()
    texts = render_all(v21)
    texts["conceptual_decisions.md"] = fd.conceptual_decisions_md()
    texts["n1_n4_resolutions.md"] = fd.n1_n4_md()
    texts["definition_evidence_alignment.md"] = fd.alignment_md()
    texts["findings_recovery.csv"] = fd.findings_csv()
    texts["taxonomy_errata_matrix.csv"] = matrix_csv(errata_matrix(v2, v21))
    texts["independent_review.md"] = review_md
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        p = out_dir / name
        if p.exists() and p.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8"):
            raise FileExistsError(f"{p} is frozen and differs from the regenerated content")
        p.write_bytes(text.encode("utf-8"))
    rows = migration_rows(v2, v21, records)
    mig = out_dir / "taxonomy_migration.csv"
    tmp = out_dir / "taxonomy_migration.csv.tmp"
    write_csv(tmp, MIGRATION_HEADER, rows)
    if mig.exists() and mig.read_bytes() != tmp.read_bytes():
        tmp.unlink()
        raise FileExistsError(f"{mig} is frozen and differs")
    tmp.replace(mig)
    eq = tv2.equivalence_rows(v21)
    eqp = out_dir / "shared_subject_equivalence.csv"
    tmp = out_dir / "shared_subject_equivalence.csv.tmp"
    write_csv(tmp, tv2.EQUIVALENCE_HEADER, eq)
    if eqp.exists() and eqp.read_bytes() != tmp.read_bytes():
        tmp.unlink()
        raise FileExistsError(f"{eqp} is frozen and differs")
    tmp.replace(eqp)
    subs = tx.all_subjects(v21)
    by_status: dict[str, int] = {}
    for s in subs:
        by_status[s["cross_language_equivalence_status"]] = (
            by_status.get(s["cross_language_equivalence_status"], 0) + 1
        )
    v2m = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    manifest = {
        "taxonomy_version": c.V21_VERSION,
        "taxonomy_schema_version": V21_SCHEMA_VERSION,
        "taxonomy_sha256": tx.taxonomy_sha256(v21),
        "taxonomy_migration_sha256": migration_sha256(rows),
        "derived_from": c.V2_VERSION,
        "derived_from_sha256": v2m["taxonomy_sha256"],
        "validation_status": v21["validation_status"],
        "subject_count": len(subs),
        "subject_ids_equal_v2": [s["subject_id"] for s in subs]
        == [s["subject_id"] for s in tx.all_subjects(v2)],
        "equivalence_status_counts": dict(sorted(by_status.items())),
        "changed_subjects": [
            {
                k: r[k]
                for k in (
                    "v2_subject_id",
                    "findings",
                    "change_types",
                    "set_effect",
                    "inference_effect",
                )
            }
            for r in records
            if r["change_types"]
        ],
        "classifier_visible_diff_vs_v2": view_diff_subjects(v2, v21),
        "n2_history_check": history,
        "files_sha256": {
            n: c.sha256_lf_file(out_dir / n)
            for n in sorted([*texts, "taxonomy_migration.csv", "shared_subject_equivalence.csv"])
        },
        "taxonomy_view_sha256": {
            lang: hashlib.sha256(
                (tx.render_language_view(v21, lang) + "\n").encode("utf-8")
            ).hexdigest()
            for lang in ("es", "en")
        },
        "change_type_definitions": {
            "documentation_correction": "a statement about the taxonomy or its migration is corrected; classifier-visible text unchanged or unchanged in effect",
            "definition_clarification": "wording clarified; the qualifying set under the criteria is not intended to change",
            "boundary_rule_correction": "the edge with an adjacent subject or a lexical edge case changes or is made explicit; can change model inference at the edge",
            "evidence_rule_correction": "what must be present in the prompt to assign the subject changes or is made explicit",
            "limited_semantic_alignment": "the central definition is rewritten to match the observable criteria (criteria unchanged); can change model inference",
        },
        "set_effect_definitions": {
            "none": "no change",
            "documentation_only": "classifier-visible text unchanged",
            "boundary_adjusted": "edge cases may qualify or not qualify differently",
            "form_definition_aligned": "criteria unchanged; qualifying set under the criteria unchanged; classifier-visible concept changed",
        },
        "manifest_fingerprint_note": "taxonomy_sha256 is the SHA-256 of shared_taxonomy.json with CRLF folded to LF (same convention as v1 and v2).",
    }
    mpath = out_dir / "taxonomy_manifest.json"
    mtext = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if mpath.exists() and mpath.read_text(encoding="utf-8") != mtext:
        raise FileExistsError(f"{mpath} is frozen and differs from the regenerated manifest")
    mpath.write_text(mtext, encoding="utf-8", newline="\n")
    return manifest


def load_frozen(out_dir: Path = c.V21_DIR) -> dict[str, Any]:
    tax: dict[str, Any] = json.loads((out_dir / "shared_taxonomy.json").read_text(encoding="utf-8"))
    manifest = json.loads((out_dir / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    if c.sha256_lf_file(out_dir / "shared_taxonomy.json") != manifest["taxonomy_sha256"]:
        raise ValueError("frozen v2.1 taxonomy hash does not match its manifest")
    return tax


if __name__ == "__main__":
    print(json.dumps(build_draft(c.OUT / "draft_v21"), indent=1))
