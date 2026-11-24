"""Bilingual diagnostic suite: 12 Spanish/English pairs with expectations declared before any classification.

These are authored test fixtures, not corpus data and not training data. The expectations are conservative: the
"core" sets list only subjects that a careful reader must find, the "absent" sets list subjects that must not be
assigned. They are NOT exhaustive label sets, and equality of the full label sets is deliberately not required.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]

T = "tense_aspect."
M = "modality_mood."
V = "verb_forms."
N = "noun_phrase."
D = "determiners."
P = "pronouns."
PR = "prepositions."
NG = "negation."
Q = "questions."
C = "clause_structure."

PAIRS: list[dict[str, Any]] = [
    {
        "pair_id": "D01",
        "spanish_prompt": "Ayer compré un libro.",
        "english_prompt": "Yesterday I bought a book.",
        "concept": "simple past (perfective past) with a structural difference in subject expression",
        "shared": [T + "past_simple", D + "articles"],
        "es_only": [V + "person_number_agreement"],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [T + "past_imperfective", T + "present_perfect", T + "present_simple"],
        "absent_es": [P + "subject_pronouns"],
        "absent_en": [V + "person_number_agreement"],
        "justification": "Both sentences contain a simple past and an indefinite article. English needs the overt pronoun I; the Spanish subject is null and 'compré' carries overt person marking, while English 'bought' carries none.",
    },
    {
        "pair_id": "D02",
        "spanish_prompt": "No tengo dinero.",
        "english_prompt": "I do not have money.",
        "concept": "sentential negation realised by preverbal no versus do-support + not",
        "shared": [NG + "sentential_negation", T + "present_simple"],
        "es_only": [V + "person_number_agreement"],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [NG + "negative_polarity_words", T + "past_simple"],
        "absent_es": [P + "subject_pronouns"],
        "absent_en": [V + "person_number_agreement"],
        "justification": "Same concept (clause negation) through different mechanisms. There is no negative word such as nadie/nobody in either sentence. Only Spanish marks person on the verb; only English has an overt subject pronoun.",
    },
    {
        "pair_id": "D03",
        "spanish_prompt": "Mi madre trabaja en un banco.",
        "english_prompt": "My mother works in a bank.",
        "concept": "possessive determiner, present simple and agreement with a noun subject",
        "shared": [
            D + "possessives",
            T + "present_simple",
            V + "person_number_agreement",
            D + "articles",
            PR + "place_time_direction",
        ],
        "es_only": [],
        "en_only": [],
        "absent_both": [P + "subject_pronouns", T + "past_simple"],
        "absent_es": [],
        "absent_en": [],
        "justification": "A near-isomorphic pair: noun subject (no pronoun in either), overt third-person agreement (trabaja / works), possessive, article and locative preposition.",
    },
    {
        "pair_id": "D04",
        "spanish_prompt": "¿Tienes un coche?",
        "english_prompt": "Do you have a car?",
        "concept": "yes/no question; second-person address contrast exists only in Spanish",
        "shared": [Q + "yes_no_questions", T + "present_simple", D + "articles"],
        "es_only": [P + "formal_informal_address", V + "person_number_agreement"],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [Q + "wh_questions", T + "past_simple"],
        "absent_es": [P + "subject_pronouns"],
        "absent_en": [P + "formal_informal_address"],
        "justification": "Both are direct yes/no questions. 'tienes' is a tú form, an informal-address marker that English you does not encode (legitimate non-equivalence). English has the overt pronoun you.",
    },
    {
        "pair_id": "D05",
        "spanish_prompt": "¿Dónde vive tu hermana?",
        "english_prompt": "Where does your sister live?",
        "concept": "wh- question with a possessive determiner",
        "shared": [
            Q + "wh_questions",
            D + "possessives",
            T + "present_simple",
            V + "person_number_agreement",
        ],
        "es_only": [P + "formal_informal_address"],
        "en_only": [],
        "absent_both": [Q + "yes_no_questions"],
        "absent_es": [],
        "absent_en": [P + "formal_informal_address"],
        "justification": "Same interrogative-word question. 'tu' addresses the listener informally; English your has no such contrast. Agreement is overt in vive and in does.",
    },
    {
        "pair_id": "D06",
        "spanish_prompt": "Puedes sentarte aquí.",
        "english_prompt": "You can sit here.",
        "concept": "modal construction: ability/permission; modal periphrasis is not an infinitive complement",
        "shared": [M + "modal_verbs"],
        "es_only": [
            P + "formal_informal_address",
            V + "person_number_agreement",
            P + "reflexive_constructions",
        ],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [
            T + "present_simple",
            C + "infinitive_gerund_complements",
            T + "future_reference",
        ],
        "absent_es": [P + "subject_pronouns"],
        "absent_en": [P + "reflexive_constructions", P + "formal_informal_address"],
        "justification": "Both express permission with a modal. The modal rule excludes present_simple and infinitive complements in both languages. 'sentarte' is a pronominal verb (no English counterpart) and 'puedes' is a tú form.",
    },
    {
        "pair_id": "D07",
        "spanish_prompt": "Ella me da el libro.",
        "english_prompt": "She gives me the book.",
        "concept": "object pronoun (clitic versus free pronoun) with overt subject pronouns in both languages",
        "shared": [
            P + "subject_pronouns",
            P + "object_pronouns",
            T + "present_simple",
            V + "person_number_agreement",
            D + "articles",
        ],
        "es_only": [],
        "en_only": [],
        "absent_both": [P + "reflexive_constructions", T + "past_simple"],
        "absent_es": [],
        "absent_en": [],
        "justification": "The same concepts are expressed with a preverbal clitic (me) in Spanish and a postverbal pronoun in English; here both sentences also contain an overt subject pronoun.",
    },
    {
        "pair_id": "D08",
        "spanish_prompt": "Las casas blancas son bonitas.",
        "english_prompt": "The white houses are pretty.",
        "concept": "articles, plural nouns, attributive adjective; gender/number concord exists only in Spanish",
        "shared": [
            D + "articles",
            N + "plural_formation",
            N + "adjective_placement",
            V + "person_number_agreement",
        ],
        "es_only": [N + "gender_number_agreement"],
        "en_only": [],
        "absent_both": [P + "subject_pronouns", T + "past_simple"],
        "absent_es": [],
        "absent_en": [N + "gender_number_agreement"],
        "justification": "Both have a plural noun with article and an attributive adjective (blancas/white; the predicate adjective bonitas/pretty is not attributive). Concord of the adjective with the noun is a Spanish-only phenomenon. The only finite verb is a copula, which counts for the simple tenses (it is neither a modal nor an auxiliary).",
    },
    {
        "pair_id": "D09",
        "spanish_prompt": "Quiero que vengas a mi casa.",
        "english_prompt": "I want you to come to my house.",
        "concept": "mood: Spanish subjunctive in a governed clause has no English counterpart label",
        "shared": [T + "present_simple", D + "possessives", PR + "place_time_direction"],
        "es_only": [
            M + "subjunctive",
            P + "formal_informal_address",
            V + "person_number_agreement",
        ],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [M + "imperative", C + "connectors", C + "relative_clauses"],
        "absent_es": [],
        "absent_en": [M + "subjunctive", P + "formal_informal_address"],
        "justification": "Both sentences express a wish about the listener. Spanish uses a subjunctive clause with the complementizer que (not a connector, not a relative); the subjunctive form is not an imperative. English expresses it with want + object + infinitive, and the subjunctive label must never apply to English.",
    },
    {
        "pair_id": "D10",
        "spanish_prompt": "Cuando era niño, jugaba en el parque.",
        "english_prompt": "When I was a child, I used to play in the park.",
        "concept": "imperfective past: Spanish imperfecto versus English used to (and plain was)",
        "shared": [
            T + "past_imperfective",
            C + "connectors",
            D + "articles",
            PR + "place_time_direction",
        ],
        "es_only": [V + "person_number_agreement"],
        "en_only": [P + "subject_pronouns", T + "past_simple"],
        "absent_both": [T + "present_simple", T + "present_perfect"],
        "absent_es": [T + "past_simple", P + "subject_pronouns"],
        "absent_en": [],
        "justification": "The imperfective reading is carried by two imperfecto verbs in Spanish and by used to in English. English 'was' is a simple past form (labelled past_simple by form), whereas Spanish 'era' is imperfecto: a deliberate, documented difference in label sets.",
    },
    {
        "pair_id": "D11",
        "spanish_prompt": "Ella nunca ha visitado Roma.",
        "english_prompt": "She has never visited Rome.",
        "concept": "present perfect with a negative word but no clause negation operator",
        "shared": [
            T + "present_perfect",
            NG + "negative_polarity_words",
            P + "subject_pronouns",
            V + "person_number_agreement",
        ],
        "es_only": [],
        "en_only": [],
        "absent_both": [NG + "sentential_negation", T + "past_simple"],
        "absent_es": [],
        "absent_en": [],
        "justification": "A negative adverb (nunca/never) without no/not is negative_polarity_words only; the auxiliary haber/have + participle is a present perfect in both languages.",
    },
    {
        "pair_id": "D12",
        "spanish_prompt": "Me levanto temprano todos los días.",
        "english_prompt": "I get up early every day.",
        "concept": "legitimate non-equivalence: pronominal (reflexive) verb in Spanish only",
        "shared": [T + "present_simple"],
        "es_only": [P + "reflexive_constructions", V + "person_number_agreement"],
        "en_only": [P + "subject_pronouns"],
        "absent_both": [T + "past_simple", M + "modal_verbs"],
        "absent_es": [P + "subject_pronouns"],
        "absent_en": [P + "reflexive_constructions"],
        "justification": "Levantarse is a pronominal verb, so 'me levanto' is reflexive, while English get up is not a reflexive construction. The same meaning therefore legitimately yields different label sets.",
    },
]


def suite_rows() -> list[dict[str, Any]]:
    rows = []
    for p in PAIRS:
        for lang, key in (("es", "spanish_prompt"), ("en", "english_prompt")):
            rows.append(
                {
                    "diagnostic_id": f"{p['pair_id']}-{lang}",
                    "pair_id": p["pair_id"],
                    "prompt_language": lang,
                    "original_prompt": p[key],
                }
            )
    return rows


def expected_rows() -> list[dict[str, Any]]:
    rows = []
    for p in PAIRS:
        for lang in ("es", "en"):
            only = p[f"{lang}_only"]
            rows.append(
                {
                    "diagnostic_id": f"{p['pair_id']}-{lang}",
                    "pair_id": p["pair_id"],
                    "prompt_language": lang,
                    "expected_core": sorted({*p["shared"], *only}),
                    "expected_absent": sorted({*p["absent_both"], *p[f"absent_{lang}"]}),
                }
            )
    return rows


def pairs_rows() -> list[dict[str, Any]]:
    return [
        {
            "pair_id": p["pair_id"],
            "spanish_prompt": p["spanish_prompt"],
            "english_prompt": p["english_prompt"],
            "shared_concept_under_test": p["concept"],
            "expected_shared_subjects": sorted(p["shared"]),
            "expected_language_specific_differences": {
                "spanish_only": sorted(p["es_only"]),
                "english_only": sorted(p["en_only"]),
                "absent_in_both": sorted(p["absent_both"]),
                "absent_in_spanish": sorted(p["absent_es"]),
                "absent_in_english": sorted(p["absent_en"]),
            },
            "justification": p["justification"],
        }
        for p in PAIRS
    ]


def _jsonl(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def freeze(out: Path) -> dict[str, str]:
    """Write the three diagnostic files once; refuse to overwrite differing frozen content."""
    texts = {
        "diagnostic_suite.jsonl": _jsonl(suite_rows()),
        "diagnostic_expected_labels.jsonl": _jsonl(expected_rows()),
        "diagnostic_pairs.jsonl": _jsonl(pairs_rows()),
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        p = out / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        p.write_text(text, encoding="utf-8", newline="\n")
    return {name: hashlib.sha256(t.encode("utf-8")).hexdigest() for name, t in texts.items()}
