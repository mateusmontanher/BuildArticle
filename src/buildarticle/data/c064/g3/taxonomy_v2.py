"""Build, freeze and migrate the final taxonomy candidate ``c064-shared-es-en-v2`` (G3.2).

v2 is derived *programmatically* from the frozen v1 JSON plus an explicit, auditable patch list. v1 is never written.
Every patch carries one or more change types (clarification, boundary_rule_correction, evidence_rule_correction,
semantic_change, renamed_subject, eligibility_change), the adjudication evidence that motivated it and its effect on
the set of prompts that qualified under v1. No patch was made after any v2 classifier output existed.
"""

import copy
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx1
from buildarticle.data.c064.g3 import common as c

V2_VERSION = "c064-shared-es-en-v2"
V2_SCHEMA_VERSION = "c064-shared-taxonomy-schema-v2"
CHANGE_TYPES = (
    "clarification",
    "boundary_rule_correction",
    "evidence_rule_correction",
    "semantic_change",
    "renamed_subject",
    "eligibility_change",
)
RECOMMENDATION_VALUES = (
    "candidate",
    "candidate_with_limitations",
    "deferred_pending_corpus_support",
    "not_candidate",
)
SET_EFFECTS = ("none", "narrowed", "broadened", "boundary_adjusted", "renamed_and_redefined")

GLOBAL_RULE_REPLACEMENTS: dict[str, str] = {
    # v1 text -> v2 text (matched by exact v1 string so a changed v1 is detected)
    "Overlap between subjects is legitimate multilabel overlap: do not suppress a valid label because another also applies. The only documented exception is opaque formulas (see formulaic_expressions).": "Overlap between subjects is legitimate multilabel overlap: do not suppress a valid label because another also applies, and never suppress a label because the structure is frequent or pedagogically important. The only suppression exception is the frozen-opaque-formula rule of formulaic_expressions; it applies only to the words of a prompt that is entirely such a formula.",
}
GLOBAL_RULE_ADDITIONS: list[str] = [
    "Form labels (tense, person/number agreement, plural, gender/number concord) are decided from the morphology of words that are in the prompt, never from the likely meaning, the time reading or a translation of the sentence. For noun_phrase.gender_number_agreement the controller and the agreeing modifier must both be in the evidence; verb_forms.person_number_agreement needs only the inflected finite verb (a null subject is acceptable). The sentence-function test for abre/come (a command is imperative) is the one place where function, not form, decides.",
]

# ---------------------------------------------------------------------------------------------------------------------
# Patches. Keys are v1 subject IDs. Scalar fields replace; "es_when/es_not/en_when/en_not" replace the criteria text;
# list fields replace the whole list. "v2_id" renames the subject.
# ---------------------------------------------------------------------------------------------------------------------
PATCHES: dict[str, dict[str, Any]] = {
    "verb_forms.copula_auxiliary_selection": {
        "v2_id": "verb_forms.copula_selection",
        "change_types": ["renamed_subject", "semantic_change", "boundary_rule_correction"],
        "set_effect": "narrowed",
        "evidence": "G3.1/G3.2: PL005, PL007, PL008, PL009, PL023 and PL037 carried this label only through estar+gerund or haber+participle; PL027 and PL040 through copular es/está. The G2 label conflated ser/estar selection, auxiliary presence and verb morphology.",
        "name": "Copula selection (ser/estar)",
        "shared_concept_definition": "A copular verb drawn from a set of competing copulas. The ser/estar contrast exists in Spanish and has no English counterpart (single copula be), so no shared concept is established; in this taxonomy the label exists for Spanish only. It records a copular ser/estar, not the presence of auxiliary verbs and not verb morphology in general.",
        "es_when": "ser or estar functioning as a copula, i.e. as the linking verb of a predicate (adjective, noun, locative or prepositional phrase, resultative participle): es alta, está cansada, son médicos, estamos en casa, está cerrada (state), fue un error.",
        "es_not": "estar + gerundio (estar is an auxiliary: present_progressive); haber + participio (perfect auxiliary: present_perfect); ser + participio as eventive passive (Fue escrita por Ana: passive_voice); existential hay; tener, ir, quedar and every other verb; ser/estar that occurs only inside an opaque formula.",
        "en_when": "Not applicable: this label is never assigned to English prompts.",
        "en_not": "English copular be is never assigned: English has a single copula, so there is no competing set.",
        "es_positive": [
            "Ella está cansada.",
            "Mi hermano es médico.",
            "La puerta está cerrada.",
            "Quiero ser médico.",
        ],
        "es_negative": [
            "Ella está leyendo.",
            "Hemos llegado temprano.",
            "Ella tiene hambre.",
            "Hay pan en la mesa.",
        ],
        "en_positive": [],
        "en_negative": ["She is tired.", "We have arrived early."],
        "boundary_conditions": [
            "The concept is selection between copular constructions (ser/estar). estar + gerundio, haber + participio and ser + participio (eventive passive) are auxiliary constructions; where this taxonomy has a label for them (present_progressive, present_perfect, passive_voice) that label carries the evidence, and they are never assigned here. Progressive or perfect forms outside those labels (estuvo durmiendo) are a documented gap, not a copula.",
            "A copular ser/estar usually co-occurs with a tense, mood or future/conditional label chosen by its form (es, fue, era, será, sería, sea); this is legitimate multilabel overlap. Non-finite copular ser/estar (Quiero ser médico; siendo amable) is a copula and counts.",
            "This is not an auxiliary-presence label and the taxonomy defines no shared auxiliary-presence label.",
        ],
        "recommendation": "not_candidate",
        "rationale": "G3 adjudication: the G2 label mixed copular selection (ser/estar), auxiliary presence (estar progressive, haber perfect, ser passive) and verb morphology. The label is narrowed to the Spanish ser/estar copula and renamed so the ID no longer claims auxiliary selection; no auxiliary-presence label is introduced.",
        "limitations": "Spanish-only and excluded from the shared recommendation vocabulary. Presence of copular ser/estar does not show that the sentence is a pedagogical ser/estar contrast.",
    },
    "noun_phrase.adjective_placement": {
        "v2_id": "noun_phrase.attributive_adjective",
        "change_types": ["renamed_subject", "boundary_rule_correction", "eligibility_change"],
        "set_effect": "boundary_adjusted",
        "evidence": "G2 report and the C0.6.3 presence definition already described presence of an attributive adjective, not adjective placement; only the ID/name (and the C0.6.3 'old definition') claimed placement. PL064 and PL085 carry it through attributive adjectives. A2 review: Spanish adjectival participles and determiner-like modifiers were unspecified.",
        "name": "Attributive adjective (presence; position not evaluated)",
        "es_when": "An adjective, including an adjectival participle, directly modifying a noun, before or after it (casa blanca, un buen amigo, gran ciudad, una ventana rota, la puerta cerrada).",
        "es_not": "A predicate adjective after a copula; a participle in a verb form; an adjective used as a noun (los ricos); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (muchos, otro, mismo, último, primer, mi, ese).",
        "en_not": "A predicate adjective (The house is big); a participle in a verb form; a noun used as a modifier (apple pie); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (many, other, same, last, first, my, this).",
        "boundary_conditions": [
            "The label records the presence of an attributive adjective, not a position difficulty. The historical ID adjective_placement named placement while its C0.6.3 presence definition and the G2 criteria already measured presence; this ID names what is measured and is mapped to the historical ID in the migration matrix.",
        ],
        "recommendation": "not_candidate",
        "rationale": "The shared concept (an attributive adjective inside a noun phrase) is equivalent across the two languages, but the historical learning concept (placement) is not measured and presence alone has no established pedagogical interpretation. Renamed so the ID and the measured concept agree; kept in the raw annotation index and excluded from the shared recommendation set until corpus-level evidence exists.",
        "limitations": "Not evidence of adjective-placement difficulty in either language. Frequent in both languages; excluded from recommendation because of interpretability, not because of frequency.",
    },
    "noun_phrase.gender_number_agreement": {
        "change_types": ["evidence_rule_correction", "boundary_rule_correction"],
        "set_effect": "boundary_adjusted",
        "evidence": "G2 instability: 6/50 vs 15/50 SLAM prompts between passes (11 prompts differ). Adjudication of all 50 SLAM pilot prompts shows the disagreement comes from determiner concord (demonstratives, plural possessives, quantifiers) treated inconsistently and from invariable singular possessives and adjectives (mi, tu, su, grande) treated as agreement.",
        "shared_concept_definition": "Overt gender and/or number concord between a controller (a noun, or a pronoun whose gender/number is overt) and a modifier that inflects to match it. In this taxonomy the label exists for Spanish only.",
        "es_when": "A modifier whose own form overtly marks gender and/or number and agrees with its controller: (1) an attributive adjective or participle with an inflected form (casas blancas, un gato negro, niños cansados; the apocopated masculine buen/mal in buen consejo also marks gender), including the plural of an invariable adjective (casas grandes); (2) a demonstrative, a gender/number-varying possessive (nuestra casa, mis amigos, tus métodos), a quantifier (algunos libros, muchas casas, todos los días) or a numeral that varies in gender (doscientas casas, veintiuna casas) whose form marks the gender or number of its noun; (3) a predicate adjective, participle or stressed possessive after a copular verb (ser, estar, parecer, quedar, ponerse, sentirse) whose inflected form agrees with an overt subject noun or pronoun (La casa es blanca; Ella está sola; Ellas están cansadas; El vestido es mío). The evidence must contain the controller and the agreeing modifier (two evidence items are allowed).",
        "es_not": "An article + noun with no other agreeing modifier (los libros: articles); a modifier with no overt gender/number form in the prompt: singular mi/tu/su, un/una (articles), numerals with no gender variation (cuatro, tres), invariable adjectives in the singular (grande, fácil, verde) and adverbs (demasiado, muy, solo = 'only'); a gendered noun alone (la mesa), a plural noun alone (libros) or a predicate noun (Mi vecina es profesora); subject-verb agreement (person_number_agreement); clitic pronouns.",
        "es_positive": [
            "Mis amigas españolas llegan hoy.",
            "Las casas blancas son bonitas.",
            "La casa es blanca.",
            "Aquel coche rojo es rápido.",
            "Tengo varios amigos en Lima.",
            "Ella está sola.",
        ],
        "es_negative": [
            "Los libros están aquí.",
            "El niño come.",
            "Mi hermano come pan.",
            "El problema es muy fácil.",
            "Ella tiene un coche.",
        ],
        "boundary_conditions": [
            "Article-only concord (los libros) is left to determiners.articles; predicate-adjective and participle concord with an overt controller counts.",
            "The presence of a gendered noun alone never establishes concord, and a plural form alone does not either: a modifier must overtly show the gender or number in the prompt (esta mañana, mis hermanos, todos los lunes count; mi casa, su coche, muy fácil, tres libros do not).",
            "Predicate nouns inflected for the referent's gender (Mi vecina es profesora) are lexical gender choice, not modifier concord: not assigned. Intensifier mismo/misma agreeing with a tonic pronoun whose gender is not overt (Hazlo por ti mismo) is a documented boundary case: do not assign.",
            "Compound-tense participles (habían comido) are invariable parts of the verb form and are not concord evidence.",
        ],
        "rationale": "G3 adjudication: explicit inclusion and exclusion rules replace the G2 wording ('inflecting possessive/demonstrative/quantifier') that left the overt-marking requirement implicit and produced the 6/15 split between passes. Spanish-only; not a shared recommendation subject.",
        "limitations": "Spanish-only. Any remaining instability affects the raw Spanish annotation index only and not the shared recommendation vocabulary. Boundary cases (mismo with a tonic pronoun, apocopated forms) stay uncertain.",
    },
    "pronouns.formal_informal_address": {
        "change_types": ["evidence_rule_correction"],
        "set_effect": "broadened",
        "evidence": "PL034 (enclitic tú imperative): reference (confident) and blinded A1 re-annotation assign it; Haiku missed it in both G2 passes (the only stable divergence).",
        "es_when": "A second-person singular form from the tú/vos vs usted contrast: pronoun, verb ending, addressed possessive, tú-form clitic (te) or prepositional pronoun (ti, contigo), or a command addressed to one person (tienes, usted tiene, tu casa, te levantas, ven, siéntate, dime, venga, siéntese). The tú clitics te/ti/contigo are exclusively second-person singular informal forms, so they are overt evidence on their own. usted/su is assigned only with overt evidence in the prompt (usted, a vocative such as señor, or a formal command form such as venga, siéntese when the prompt is a command); a bare 3sg verb, su or the clitics le/lo/la/se alone are not assigned because they are shared with third-person forms.",
        "es_positive": ["¿Dónde vives?", "¿Dónde vive usted?", "Siéntate aquí.", "Dime la verdad."],
        "boundary_conditions": [
            "Any tú-form verb ending (vives, tienes), tú-form clitic (te, ti) or tú imperative (ven, siéntate, dime) counts as informal address even without an overt tú.",
        ],
        "rationale": "The G2 criteria listed pronouns, verb endings and addressed possessives but not tú clitics or enclitic imperatives, so an unambiguous informal address (an enclitic tú imperative) was missed by the classifier twice. Evidence rule extended; the shared concept is unchanged.",
        "limitations": "Spanish-only.",
    },
    "tense_aspect.future_reference": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "boundary_adjusted",
        "evidence": "A2 review M1: the ES criterion assigned 'ir a + infinitive in any tense' while the infinitive subject now counts Quiero ir a nadar; the two labels must not both claim the pattern.",
        "es_not": "Present tense with a future time word (Mañana viajo); ir a meaning movement to a place (Voy a la tienda); ir as the infinitive complement of another verb or motion + purpose infinitive (Quiero ir a nadar; Voy a la playa a nadar); subjunctive in future contexts.",
        "en_not": "Present or present progressive with a future time word; would; be going to meaning movement (I am going to the shop); go as the infinitive complement of another verb or motion + purpose infinitive (I want to go swimming; I am going to the beach to swim).",
    },
    "determiners.articles": {
        "change_types": ["boundary_rule_correction", "clarification"],
        "set_effect": "narrowed",
        "evidence": "A2 review m3: the English exclusion named only 'a lot of'; a in a few, a little, a bit of and a couple of is the same fixed quantifier pattern (PL056 (a few + plural noun)).",
        "en_not": "Possessives and demonstratives; a in a lot of, a few, a little, a bit of, a couple of (quantity_expressions); zero article.",
        "es_not": "lo/la/los/las as clitic pronouns before or after a verb (Los veo); neuter lo + adjective (lo bueno); possessives and demonstratives; un/una used as the numeral 'one' (numbers_dates_time); un poco de (quantity_expressions); zero article.",
        "recommendation": "deferred_pending_corpus_support",
    },
    "modality_mood.conditional_hypothetical": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "narrowed",
        "evidence": "A2 review M5: would have + participle (conditional perfect) is outside the taxonomy for Spanish (habría ido, global rule on uncovered forms) but 'would + base verb' could be read literally for English.",
        "en_not": "when/while clauses; could/might without would or if; will-future; whether or if introducing an indirect yes/no question (I wonder if he comes; Ask if he is here); would have + participle (conditional perfect: uncovered, like Spanish habría ido), although an if-clause in the same sentence still counts.",
    },
    "clause_structure.infinitive_gerund_complements": {
        "change_types": ["boundary_rule_correction", "clarification"],
        "set_effect": "boundary_adjusted",
        "evidence": "G3.2 decision 8.2: preserve the exclusion of ir a / be going to as future periphrases and distinguish movement constructions and valid complements. A2 review M1: the v1 text excluded 'ir a + infinitive' without saying that ir as the complement of querer counts, so Quiero ir a nadar is a boundary adjustment.",
        "es_positive": ["Quiero comer pizza.", "Ella sigue trabajando.", "Quiero ir a nadar."],
        "es_negative": [
            "Puedo comer pizza.",
            "Voy a comer pizza.",
            "Estoy comiendo pizza.",
            "Voy a la playa a nadar.",
        ],
        "en_positive": ["I want to eat pizza.", "She keeps working.", "I want to go swimming."],
        "en_negative": [
            "I can eat pizza.",
            "I am going to eat pizza.",
            "I am eating pizza.",
            "I am going to the beach to swim.",
        ],
        "boundary_conditions": [
            "ir a / be going to + infinitive as a future periphrasis is an auxiliary periphrasis (like tener que), not a verb that takes a complement: it is assigned to future_reference only (Voy a comer; I am going to eat).",
            "Movement ir/go with an explicit destination or motion reading followed by a purpose infinitive (Voy a la playa a nadar; I am going to the beach to swim) is a purpose adjunct, not a complement: not assigned.",
            "The test is the governing verb, not the word ir/go: when ir/go is itself the infinitive complement of a listed verb (Quiero ir a nadar; I want to go swimming), the pattern is querer/want + infinitive and is assigned.",
        ],
        "rationale": "Closes decision 8.2 without changing which prompts qualify: the exclusion of the future periphrasis is preserved and movement and complement readings are separated with examples.",
        "limitations": "Verb-class membership is a list, not a syntactic test; the ir a decision is closed on conceptual grounds.",
    },
    "tense_aspect.present_simple": {
        "change_types": ["clarification"],
        "set_effect": "none",
        "evidence": "G3.2 decision 8.3: preserve finite copulas in the simple present and separate finite copulas, auxiliaries, modals and periphrases.",
        "boundary_conditions": [
            "Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modals and never to the auxiliary of a periphrasis or compound form. Puedo cantar / I can sing, Tengo que estudiar / Tuvo que estudiar: modal_verbs only.",
            "A finite copula in the present (es, está, soy, is, am, are) is a verb in the simple present and counts: the label does not require a non-copular verb. Distinguish four cases: finite copula (assign: Ella es alta; Él está cansado; She is tall), auxiliary of a progressive, perfect or passive (do not assign: Estoy leyendo; Ha comido; She is being helped), modal (do not assign) and future periphrasis ir a / be going to (do not assign).",
            "The tense is decided by the verb form in the prompt (morphology), never by the meaning of the sentence: Mañana viajo / I leave tomorrow count because the form is a simple present; a sentence whose only be is the auxiliary of a progressive does not.",
            "Querer, saber, tener, gustar and want, like, know are lexical verbs and count. Do-support with a lexical verb (does he work?, we do not know) counts as the simple present of that verb. Possessive have got (I have got a car) receives no tense label: a documented gap.",
        ],
        "recommendation": "deferred_pending_corpus_support",
        "limitations": "Time reading is not distinguished; modal-only prompts get no tense label; near-universal in both languages (expected). Whether this subject is eligible for recommendation is decided only after full-corpus annotation.",
    },
    "lexical_phraseology.formulaic_expressions": {
        "change_types": ["boundary_rule_correction", "clarification"],
        "set_effect": "boundary_adjusted",
        "evidence": "G3.2 decision 8.5; v1 English 'Do NOT assign' list contained Spanish examples (tener hambre, hace frío) copied from the Spanish list; A2 review B2/M9: the v1 frozen-formula wording was untestable and the suppression set must not be widened. PL038 (a one-word cry) remains a genuine ambiguity and is not resolved by a new rule.",
        "en_not": "A compositional sentence with ordinary words; free collocations; fixed light-verb collocations (have a cold, make a mistake); please inside a sentence.",
        "es_positive": ["Buenas noches.", "De nada.", "Hasta luego."],
        "en_positive": ["Good night.", "You're welcome.", "See you later."],
        "boundary_conditions": [
            "Borderline fixed collocations are not assigned.",
            "Opaque-formula exception (the only suppression rule in this taxonomy; it keeps the v1 inventory and widens nothing): a prompt that consists only of frozen formulas receives formulaic_expressions only. A frozen formula cannot be given a different person, tense or number, or have a word replaced, and still mean the same thing; swapping it for another listed formula (Buenos días / Buenas tardes, Hasta luego / Hasta mañana) is not productive variation. Frozen inventory: Por favor, De nada, Hasta luego, Buenos días and its greeting family (Buenas tardes, Buenas noches), Good morning and its greeting family (Good evening, Good night), You're welcome.",
            "Formulas with a person, tense, noun or pronoun slot are analysable: they receive formulaic_expressions where they are conventional formulas and also keep every normal grammar label: Me llamo Ana, Lo siento, Mucho gusto, Feliz cumpleaños, How are you?, I'm sorry, Nice to meet you, See you later, Happy birthday.",
            "A formula inside a larger sentence suppresses nothing: in Dile buenos días a tu madre or Say good morning to her the grammar labels of the whole sentence are assigned. A prompt made only of frozen formulas, with an optional vocative or a coordinating y/and or punctuation (Buenos días, señor; ¡Hola y adiós!), still counts as 'only formulas'; any other word keeps its labels. Suppression is never a pedagogical-importance veto.",
            "Single-word cries and interjections (¡Socorro!, Help!) are a documented boundary case: they may be marked uncertain by a reviewer and are not resolved by a rule.",
        ],
        "rationale": "The concept (conventional formula) is shared; the exception to the no-suppression rule is now an explicit test with a fixed inventory (unchanged from v1) and positive, negative and boundary cases. The English exclusion list no longer contains Spanish examples.",
        "limitations": "Idiom boundary is subjective; the set of formulas differs per language; one-word cries are unresolved.",
    },
    "determiners.quantity_expressions": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "narrowed",
        "evidence": "PL069 (another + singular noun): classifier pass 1 assigned it, reference and blinded re-annotation did not. 'another/other' marks addition or contrast, not an amount; the exclusion is a definitional boundary choice, not a correction of a factual error.",
        "es_not": "Exact numerals (numbers_dates_time); muy; an adverbial mucho/poco/bastante/demasiado modifying a verb or adjective (Trabaja mucho, Come poco); otro/otra (addition or contrast, not quantity).",
        "en_not": "Exact numerals; an adverbial a lot/much modifying a verb (He works a lot); no + noun (negative_polarity_words); another/other (addition or contrast, not quantity).",
        "boundary_conditions": [
            "every/each/cada and todos + a time noun (every Friday, cada lunes, todos los días) are distributive quantifiers and count.",
            "another/other/otro mark an additional or different item, not an amount: not assigned (definitional choice, documented as a boundary rule).",
        ],
    },
    "lexical_phraseology.numbers_dates_time": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "broadened",
        "evidence": "PL054 and PL075 (partitive 'one of', cardinal numeral, missed by Haiku in both passes); PL073 (midnight as a clock time, unstable); PL074 (every + bare weekday in a recurrence, assigned by Haiku pass 1 only).",
        "boundary_conditions": [
            "Singular un/una and a/an are articles unless explicitly contrastive 'one'.",
            "Articles inside clock-time and date expressions are labelled normally.",
            "A partitive one/uno (one of my friends, uno de mis amigos, una de ellas) is the cardinal numeral and counts; the substitute pronoun one (the red one, a new one) does not.",
            "noon, midnight, mediodía and medianoche name exact clock times and count; day parts (tonight, esta noche, esta tarde, morning) do not.",
            "A weekday or month name counts only inside a dated expression (el cinco de mayo, May fifth, el lunes 5 de mayo); a bare weekday (on Friday, el lunes), with or without every/cada, is not a date.",
        ],
    },
    "prepositions.verb_governed": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "broadened",
        "evidence": "PL056 (a noun-governed 'to'): the shared concept already names prepositions governed by a noun, but the v1 criteria listed only verbs and adjectives, so noun-governed prepositions are a broadening of what annotators were told to assign (A2 review M3).",
        "en_when": "A governed preposition: depend on, listen to, look at, wait for, think about, afraid of, interested in; a preposition selected by a noun (a solution to the problem, an answer to the question, an invitation to the party); a recipient to (give it to him).",
        "es_when": "A governed preposition: soñar con, pensar en, depender de, acordarse de, tratar de, ayudar a + infinitive, preocuparse por, cansado de, interesado en; a preposition selected by a noun (miedo a la oscuridad, la respuesta a la pregunta); a recipient a (Doy el libro a María).",
    },
    "prepositions.place_time_direction": {
        "change_types": ["clarification"],
        "set_effect": "none",
        "evidence": "PL052 (among / in + a geographic domain) and PL084 (from marking origin) were marked uncertain by the reference; the criteria already list in and from.",
        "boundary_conditions": [
            "in/en + a geographic place counts even when the phrase restricts a comparison or superlative (the tallest building in the city, the best school in the country).",
            "from/de/desde marking the origin of a motion or origin verb (She comes from Chile, Vengo de Chile) is spatial and counts.",
            "among/entre in the sense of group membership or ranking (among the best schools) is not spatial, temporal or directional by itself.",
        ],
    },
    "pronouns.reflexive_constructions": {
        "change_types": ["boundary_rule_correction"],
        "set_effect": "broadened",
        "evidence": "PL008 (se of a dative-of-interest pronominal verb): the reference marked it uncertain; A2 review M2: v1 covered lexically pronominal verbs but not dative-of-interest clitics co-referent with the subject (se había ganado, me comí), so assigning them is a broadening.",
        "boundary_conditions": [
            "Many Spanish pronominal verbs (levantarse, llamarse) have no reflexive form in English; presence is judged in the source prompt only.",
            "A clitic se/me/te/nos co-referent with the subject counts also when it is a dative-of-interest clitic (Ana no se había comprado nada; Me comí la pizza); such a clitic receives reflexive_constructions only, not object_pronouns. Impersonal and passive se still do not count.",
        ],
    },
}
# Subjects whose only v2 change is the deferral flag (G2 'deferred_pending_g3_evidence' -> corpus-level support).
DEFERRED_RENAME = (
    "verb_forms.person_number_agreement",
    "noun_phrase.plural_formation",
    "determiners.articles",
    "pronouns.subject_pronouns",
)
DEFERRED_EVIDENCE = (
    "G3.2 decision 8.4: universal and frequent subjects keep their raw annotation; the recommendation decision is "
    "deferred to full-corpus annotation, not to G3. The flag value is renamed (deferred_pending_g3_evidence -> "
    "deferred_pending_corpus_support); no eligibility decision is made, so this is a status-label clarification."
)


def load_v1() -> dict[str, Any]:
    return tx1.load_frozen(c.V1_DIR)


def build() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (v2 taxonomy dict, change records, one per v1 subject)."""
    v1 = load_v1()
    v2 = copy.deepcopy(v1)
    v2["taxonomy_version"] = V2_VERSION
    v2["taxonomy_schema_version"] = V2_SCHEMA_VERSION
    v2["derived_from"] = c.V1_VERSION
    v2["validation_status"] = "provisional_ai_reviewed_not_expert_validated"
    rules = []
    for r in v1["global_rules"]:
        rules.append(GLOBAL_RULE_REPLACEMENTS.get(r, r))
    missing = [k for k in GLOBAL_RULE_REPLACEMENTS if k not in v1["global_rules"]]
    if missing:
        raise ValueError(f"v1 global rule to replace not found: {missing}")
    v2["global_rules"] = [*rules, *GLOBAL_RULE_ADDITIONS]
    v2["language_specific_rules"] = [
        r.replace("verb_forms.copula_auxiliary_selection", "verb_forms.copula_selection")
        for r in v1["language_specific_rules"]
    ]
    records: list[dict[str, Any]] = []
    for dom in v2["domains"]:
        for s in dom["subjects"]:
            v1_id = s["subject_id"]
            s["v1_subject_id"] = v1_id
            patch = PATCHES.get(v1_id)
            rec: dict[str, Any] = {
                "v1_subject_id": v1_id,
                "v2_subject_id": v1_id,
                "change_types": [],
                "set_effect": "none",
                "evidence": "",
            }
            if v1_id in DEFERRED_RENAME:
                s["recommendation_candidate"] = "deferred_pending_corpus_support"
                rec.update(
                    change_types=["clarification"],
                    evidence=DEFERRED_EVIDENCE,
                )
            if patch:
                apply_patch(s, patch)
                rec.update(
                    v2_subject_id=patch.get("v2_id", v1_id),
                    change_types=patch["change_types"],
                    set_effect=patch["set_effect"],
                    evidence=patch["evidence"],
                )
            s["v2_change_types"] = rec["change_types"]
            s["v2_set_effect_vs_v1"] = rec["set_effect"]
            records.append(rec)
    for r in records:
        for t in r["change_types"]:
            if t not in CHANGE_TYPES:
                raise ValueError(f"unknown change type {t}")
    for s in tx1.all_subjects(v2):
        if s["recommendation_candidate"] not in RECOMMENDATION_VALUES:
            raise ValueError(f"{s['subject_id']}: {s['recommendation_candidate']}")
    return v2, records


def apply_patch(s: dict[str, Any], patch: dict[str, Any]) -> None:
    if "v2_id" in patch:
        s["subject_id"] = patch["v2_id"]
        s["historical_subject_mapping"] = {
            **s["historical_subject_mapping"],
            "g2_subject_id": s["v1_subject_id"],
        }
    for key, field in (
        ("name", "name"),
        ("shared_concept_definition", "shared_concept_definition"),
        ("spanish_positive_examples", "spanish_positive_examples"),
        ("rationale", "rationale"),
    ):
        if key in patch:
            s[field] = patch[key]
    for key, dst in (
        ("es_positive", "spanish_positive_examples"),
        ("es_negative", "spanish_negative_examples"),
        ("en_positive", "english_positive_examples"),
        ("en_negative", "english_negative_examples"),
        ("boundary_conditions", "boundary_conditions"),
    ):
        if key in patch:
            s[dst] = list(patch[key])
    for key, (crit, part) in {
        "es_when": ("spanish_identification_criteria", "assign_when"),
        "es_not": ("spanish_identification_criteria", "do_not_assign_when"),
        "en_when": ("english_identification_criteria", "assign_when"),
        "en_not": ("english_identification_criteria", "do_not_assign_when"),
    }.items():
        if key in patch:
            s[crit][part] = patch[key]
    if "limitations" in patch:
        s["remaining_limitations"] = patch["limitations"]
    if "recommendation" in patch:
        s["recommendation_candidate"] = patch["recommendation"]


def render_markdown(v2: dict[str, Any]) -> str:
    subs = tx1.all_subjects(v2)
    counts: dict[str, int] = {}
    for s in subs:
        k = s["cross_language_equivalence_status"]
        counts[k] = counts.get(k, 0) + 1
    out = [
        f"# Shared taxonomy `{v2['taxonomy_version']}`",
        "",
        f"Schema `{v2['taxonomy_schema_version']}`; derived from `{v2['derived_from']}` (immutable, unchanged); "
        f"{len(subs)} subjects in {len(v2['domains'])} domains; validation status: `{v2['validation_status']}` "
        "(AI-assisted review, not expert linguistic validation).",
        "",
        f"Equivalence status counts: {json.dumps(counts, sort_keys=True)}.",
        "",
        f"Evidence basis: {v2['evidence_note']}",
        "",
        "## Language-specific rules",
        "",
        *[f"- {r}" for r in v2["language_specific_rules"]],
        "",
        "## Global rules",
        "",
        *[f"- {r}" for r in v2["global_rules"]],
        "",
    ]
    for d in v2["domains"]:
        out += [f"## {d['domain']} - {d['name']}", "", d["definition"], ""]
        for s in d["subjects"]:
            es, en = s["spanish_identification_criteria"], s["english_identification_criteria"]
            out += [
                f"### `{s['subject_id']}` - {s['name']}",
                f"- Status: `{s['cross_language_equivalence_status']}`; recommendation: `{s['recommendation_candidate']}`; "
                f"languages: {', '.join(s['applicable_languages'])}; v1 ID: `{s['v1_subject_id']}`; "
                f"v2 change: {', '.join(s['v2_change_types']) or 'none'} (effect on qualifying set: {s['v2_set_effect_vs_v1']})",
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


MIGRATION_HEADER = [
    "v1_subject_id",
    "v2_subject_id",
    "change_types",
    "effect_on_qualifying_set_vs_v1",
    "v1_recommendation",
    "v2_recommendation",
    "v1_equivalence_status",
    "v2_equivalence_status",
    "label_migration_rule",
    "adjudication_evidence",
]


def label_migration_rule(rec: dict[str, Any]) -> str:
    if rec["v1_subject_id"] == "verb_forms.copula_auxiliary_selection":
        return "map to verb_forms.copula_selection only when the v1 evidence is a copular ser/estar; drop labels whose only evidence is estar+gerundio, haber+participio or ser+participio (passive)"
    if rec["v1_subject_id"] == "noun_phrase.adjective_placement":
        return "rename to noun_phrase.attributive_adjective; the v1 label already meant presence, so assigned sets map one-to-one except items touching the participle / determiner-like boundary (re-adjudicate)"
    if rec["set_effect"] == "none":
        return "identity: v1 label sets are valid v2 label sets"
    return "identity ID; re-adjudicate items touching the changed boundary under the v2 rule (see reference_migration.csv)"


def migration_rows(
    v1: dict[str, Any], v2: dict[str, Any], records: list[dict[str, Any]]
) -> list[list[str]]:
    by_v1 = {s["subject_id"]: s for s in tx1.all_subjects(v1)}
    by_v2 = {s["v1_subject_id"]: s for s in tx1.all_subjects(v2)}
    rows = []
    for rec in records:
        a, b = by_v1[rec["v1_subject_id"]], by_v2[rec["v1_subject_id"]]
        rows.append(
            [
                rec["v1_subject_id"],
                rec["v2_subject_id"],
                "+".join(rec["change_types"]) or "none",
                rec["set_effect"],
                a["recommendation_candidate"],
                b["recommendation_candidate"],
                a["cross_language_equivalence_status"],
                b["cross_language_equivalence_status"],
                label_migration_rule(rec),
                rec["evidence"],
            ]
        )
    return rows


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    return c.sha256_lf_file(path)


def migration_sha256(rows: list[list[str]]) -> str:
    text = json.dumps([MIGRATION_HEADER, *rows], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


FOCUS_REVIEW: dict[str, dict[str, str]] = {
    "tense_aspect.past_simple": {
        "candidate": "yes_with_limitations",
        "reason": "Both languages have a one-word past form and the label is decided by form alone; English simple past is a superset of the Spanish indefinido (it also covers readings Spanish gives to the imperfecto). A2: equivalent with limitations; counts must not be pooled across languages.",
    },
    "tense_aspect.past_imperfective": {
        "candidate": "conditional_on_corpus_support",
        "reason": "Spanish has one obligatory inflection (imperfecto) for background/habitual pasts; English marks the concept only with was/were + V-ing or used to and gives 'She was tired' to past_simple, so the same situation gets different labels. Conceptual equivalence holds at form level only; A2 rates it not equivalent for recommendation, which is kept as an open condition (use per language, do not transfer practice between languages on this ID).",
    },
    "verb_forms.person_number_agreement": {
        "candidate": "conditional_on_corpus_support",
        "reason": "The concept (overt subject-verb marking) is shared, but it is a full near-universal paradigm in Spanish and sporadic in English (-s, be, have, do). Prevalence is typological. A2: not equivalent for recommendation. Eligibility is decided only after full-corpus annotation.",
    },
    "pronouns.subject_pronouns": {
        "candidate": "conditional_on_corpus_support",
        "reason": "Overt subject pronouns are obligatory in English and pragmatically marked in Spanish, so presence has a different diagnostic value; null subjects are invisible. Raw annotation is valid; recommendation eligibility is decided only after full-corpus annotation. A2: not equivalent for recommendation.",
    },
    "noun_phrase.attributive_adjective": {
        "candidate": "no",
        "reason": "The syntactic category is directly shared; position (the historical learning concept) is not evaluated and presence has no established pedagogical interpretation. Excluded from the shared recommendation set on interpretability grounds, not frequency. A2: equivalent with limitations.",
    },
    "modality_mood.conditional_hypothetical": {
        "candidate": "yes_with_limitations",
        "reason": "The if/si clause is directly shared; the conditional form is morphological in Spanish and periphrastic (would) in English; could/podrías is asymmetric by design and politeness conditionals inflate prevalence. A2: equivalent with limitations.",
    },
    "prepositions.verb_governed": {
        "candidate": "yes_with_limitations",
        "reason": "Lexical government exists in both languages but the pairs differ, Spanish also labels the governed linker of verb periphrases and the recipient a, English never labels the infinitive marker to, and the boundary with spatial prepositions is lexical. The weakest shared subject; expected low reliability at the boundary. A2: equivalent with limitations.",
    },
}
CANDIDATE_FROM_RECOMMENDATION = {
    "candidate": "yes",
    "candidate_with_limitations": "yes_with_limitations",
    "deferred_pending_corpus_support": "conditional_on_corpus_support",
    "not_candidate": "no",
}
EQUIVALENCE_HEADER = [
    "subject_id", "conceptual_definition", "spanish_identification_criteria",
    "english_identification_criteria", "equivalence_status", "documented_limitations",
    "cross_language_recommendation_candidate", "reason",
]  # fmt: skip


def equivalence_rows(v2: dict[str, Any]) -> list[list[str]]:
    rows = []
    for s in tx1.all_subjects(v2):
        sid = s["subject_id"]
        focus = FOCUS_REVIEW.get(sid)
        es, en = s["spanish_identification_criteria"], s["english_identification_criteria"]
        cand = (
            focus["candidate"]
            if focus
            else CANDIDATE_FROM_RECOMMENDATION[s["recommendation_candidate"]]
        )
        reason = focus["reason"] if focus else s["rationale"]
        rows.append(
            [
                sid,
                s["shared_concept_definition"],
                es["assign_when"],
                en["assign_when"],
                s["cross_language_equivalence_status"],
                " ".join([*s["boundary_conditions"], s["remaining_limitations"]]).strip(),
                cand,
                reason,
            ]
        )
    return rows


def freeze(
    out_dir: Path = c.V2_DIR,
    *,
    conceptual_decisions: str | None = None,
    gna_review: str | None = None,
) -> dict[str, Any]:
    """Write the v2 bundle once; refuse to overwrite any differing frozen file."""
    v1 = load_v1()
    v2, records = build()
    texts: dict[str, str] = {
        "shared_taxonomy.json": tx1.taxonomy_json_text(v2),
        "shared_taxonomy.md": render_markdown(v2),
        "taxonomy_view_es.md": tx1.render_language_view(v2, "es") + "\n",
        "taxonomy_view_en.md": tx1.render_language_view(v2, "en") + "\n",
    }
    if conceptual_decisions is not None:
        texts["conceptual_decisions.md"] = conceptual_decisions
    if gna_review is not None:
        texts["gender_number_agreement_review.md"] = gna_review
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        p = out_dir / name
        if p.exists() and p.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8"):
            raise FileExistsError(f"{p} is frozen and differs from the regenerated content")
        p.write_bytes(text.encode("utf-8"))
    rows = migration_rows(v1, v2, records)
    for fname, header, body in (
        ("taxonomy_migration.csv", MIGRATION_HEADER, rows),
        ("shared_subject_equivalence.csv", EQUIVALENCE_HEADER, equivalence_rows(v2)),
    ):
        dst = out_dir / fname
        tmp = out_dir / (fname + ".tmp")
        write_csv(tmp, header, body)
        if dst.exists() and dst.read_bytes() != tmp.read_bytes():
            tmp.unlink()
            raise FileExistsError(f"{dst} is frozen and differs from the regenerated content")
        tmp.replace(dst)
    subs = tx1.all_subjects(v2)
    by_status: dict[str, int] = {}
    for s in subs:
        k = s["cross_language_equivalence_status"]
        by_status[k] = by_status.get(k, 0) + 1
    manifest = {
        "taxonomy_version": V2_VERSION,
        "taxonomy_schema_version": V2_SCHEMA_VERSION,
        "taxonomy_sha256": tx1.taxonomy_sha256(v2),
        "taxonomy_migration_sha256": migration_sha256(rows),
        "derived_from": c.V1_VERSION,
        "derived_from_sha256": tx1.taxonomy_sha256(v1),
        "validation_status": v2["validation_status"],
        "subject_count": len(subs),
        "equivalence_status_counts": dict(sorted(by_status.items())),
        "spanish_only_subjects": sorted(
            s["subject_id"] for s in subs if s["applicable_languages"] == ["es"]
        ),
        "changed_subjects": [
            {k: r[k] for k in ("v1_subject_id", "v2_subject_id", "change_types", "set_effect")}
            for r in records
            if r["change_types"]
        ],
        "files_sha256": {
            name: c.sha256_lf_file(out_dir / name)
            for name in sorted([*texts, "taxonomy_migration.csv", "shared_subject_equivalence.csv"])
        },
        "taxonomy_view_sha256": {
            lang: hashlib.sha256(
                (tx1.render_language_view(v2, lang) + "\n").encode("utf-8")
            ).hexdigest()
            for lang in ("es", "en")
        },
        "change_type_definitions": {
            "clarification": "wording or examples only; the set of prompts that qualify is unchanged",
            "boundary_rule_correction": "the boundary with an adjacent subject or a lexical edge case changes the qualifying set at the edge",
            "evidence_rule_correction": "what must be present in the prompt to assign the subject changes",
            "semantic_change": "the concept the ID denotes changes",
            "renamed_subject": "the ID/name changes; the migration matrix maps it to its v1 ID",
            "eligibility_change": "a recommendation-eligibility flag value changes; never inferred from frequency",
        },
        "manifest_fingerprint_note": "taxonomy_sha256 is the SHA-256 of shared_taxonomy.json with CRLF folded to LF (same convention as v1).",
    }
    mpath = out_dir / "taxonomy_manifest.json"
    mtext = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if mpath.exists() and mpath.read_text(encoding="utf-8") != mtext:
        raise FileExistsError(f"{mpath} is frozen and differs from the regenerated manifest")
    mpath.write_text(mtext, encoding="utf-8", newline="\n")
    return manifest


def load_frozen(out_dir: Path = c.V2_DIR) -> dict[str, Any]:
    tax: dict[str, Any] = json.loads((out_dir / "shared_taxonomy.json").read_text(encoding="utf-8"))
    manifest = json.loads((out_dir / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    if c.sha256_lf_file(out_dir / "shared_taxonomy.json") != manifest["taxonomy_sha256"]:
        raise ValueError("frozen v2 taxonomy hash does not match its manifest")
    return tax
