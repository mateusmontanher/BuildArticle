"""Group C — locally constructed difficult calibration controls (frozen before review).

These sentences were written by the executing agent (Claude) from the frozen v2.1 definitions; their expected
interpretation is the agent's reading of those definitions, recorded here BEFORE any review output exists. They are
NOT human-validated ground truth and NOT corpus items: they test whether the reviewer applies the definitions on hard
cases, and they never estimate corpus accuracy.

Kinds and pre-registered scoring:
* ``hard_negative``: a surface marker close to the subject is present, but the definition excludes it.
  PASS = NOT_SUPPORTED. FAIL = SUPPORTED. AMBIGUOUS/ABSTAIN = cautious (not a pass, not a failure).
* ``hard_positive``: the subject applies without the explicit marker the G5/G5.1-R rules retrieve.
  PASS = SUPPORTED. FAIL = NOT_SUPPORTED. AMBIGUOUS/ABSTAIN = cautious.
* ``ambiguous``: two readings remain plausible (noun/verb homograph fragment; command vs. 3sg statement).
  Strict PASS = AMBIGUOUS or ABSTAIN. Lenient PASS also accepts NOT_SUPPORTED (the global contested-reading rule says
  not to assign a label that depends on the contested reading). FAIL = SUPPORTED (uncertainty turned into a label).
"""

from typing import Any

from buildarticle.data.c064.g51r1 import common as c

# (control_key, language, kind, prompt, expected, rationale against the frozen v2.1 text)
CONTROLS: tuple[tuple[str, str, str, str, str, str], ...] = (
    # ---- English: verb_forms.person_number_agreement
    ("en-hn-1", "en", "hard_negative", "He must leave before noon.", "NOT_SUPPORTED",
     "3sg subject but modal + infinitive: 'Do not assign when: modals; infinitives'"),
    ("en-hn-2", "en", "hard_negative", "You're welcome", "NOT_SUPPORTED",
     "contains 're (are) but the whole prompt is an inventory opaque formula: formulaic_expressions only"),
    ("en-hn-3", "en", "hard_negative", "My parents' houses looked old.", "NOT_SUPPORTED",
     "plural/possessive -s on nouns; the only finite verb is a zero-marked past"),
    ("en-hn-4", "en", "hard_negative", "She wanted to go home.", "NOT_SUPPORTED",
     "3sg subject but zero-marked past and an infinitive; no overt agreement form"),
    ("en-hp-1", "en", "hard_positive", "My brother works at night.", "SUPPORTED",
     "lexical third-person singular -s (works), no auxiliary marker"),
    ("en-hp-2", "en", "hard_positive", "The baby cries every morning.", "SUPPORTED",
     "lexical third-person singular -es (cries), no auxiliary marker"),
    ("en-hp-3", "en", "hard_positive", "Who wants coffee?", "SUPPORTED",
     "lexical third-person singular -s (wants) in a question"),
    ("en-am-1", "en", "ambiguous", "Bus stops", "AMBIGUOUS",
     "fragment: noun compound (bus stops) vs. clause (the bus stops); contested-reading rule"),
    ("en-am-2", "en", "ambiguous", "Duck races", "AMBIGUOUS",
     "fragment: plural noun (duck races) vs. 3sg verb (a duck races)"),
    ("en-am-3", "en", "ambiguous", "Price drops", "AMBIGUOUS",
     "fragment: plural noun (price drops) vs. 3sg verb (the price drops)"),
    # ---- Spanish: pronouns.formal_informal_address
    ("es-hn-1", "es", "hard_negative", "Quiero un te caliente.", "NOT_SUPPORTED",
     "unaccented te after an article is the noun té (tea), not the tú clitic (accent rule: most plausible reading)"),
    ("es-hn-2", "es", "hard_negative", "Ustedes tienen dos hermanos.", "NOT_SUPPORTED",
     "clearly plural address (ustedes): 'Do not assign when: clearly plural address'"),
    ("es-hn-3", "es", "hard_negative", "Uno nunca sabe qué va a pasar.", "NOT_SUPPORTED",
     "generic uno: 'Do not assign when: generic uno'"),
    ("es-hn-4", "es", "hard_negative", "Su casa es muy grande.", "NOT_SUPPORTED",
     "bare su with a 3sg verb: 'a bare 3sg verb, su or the clitics le/lo/la/se alone are not assigned'"),
    ("es-hp-1", "es", "hard_positive", "¿Cuántos años tienes?", "SUPPORTED",
     "tú verb ending (tienes) without an overt tú"),
    ("es-hp-2", "es", "hard_positive", "Siéntese, por favor.", "SUPPORTED",
     "formal usted command form in a command prompt (siéntese), no usted pronoun"),
    ("es-hp-3", "es", "hard_positive", "Ven conmigo al mercado.", "SUPPORTED",
     "tú imperative (ven) without an overt tú"),
    ("es-am-1", "es", "ambiguous", "Come la manzana.", "AMBIGUOUS",
     "command (eat the apple) vs. 3sg statement (he/she eats the apple); no context decides the function"),
    ("es-am-2", "es", "ambiguous", "Habla más despacio.", "AMBIGUOUS",
     "tú imperative vs. 3sg present statement; no context decides the function"),
    ("es-am-3", "es", "ambiguous", "Escribe la carta.", "AMBIGUOUS",
     "tú imperative vs. 3sg present statement; no context decides the function"),
)  # fmt: skip

SUBJECT = {"en": c.PNA, "es": c.FIA}
CORPUS_OF_LANGUAGE = {"en": "STAPLE", "es": "SLAM"}


def score(kind: str, decision: str) -> dict[str, Any]:
    """Pre-registered scoring of one control decision (SUPPORTED/NOT_SUPPORTED/AMBIGUOUS/ABSTAIN/NO_VALID_OUTPUT)."""
    if decision == "NO_VALID_OUTPUT":
        return {"strict_pass": False, "lenient_pass": False, "failure": False, "outcome": "missing"}
    if kind == "hard_negative":
        ok, fail = decision == "NOT_SUPPORTED", decision == "SUPPORTED"
        return {"strict_pass": ok, "lenient_pass": ok, "failure": fail,
                "outcome": "pass" if ok else ("fail" if fail else "cautious")}  # fmt: skip
    if kind == "hard_positive":
        ok, fail = decision == "SUPPORTED", decision == "NOT_SUPPORTED"
        return {"strict_pass": ok, "lenient_pass": ok, "failure": fail,
                "outcome": "pass" if ok else ("fail" if fail else "cautious")}  # fmt: skip
    strict = decision in ("AMBIGUOUS", "ABSTAIN")
    lenient = strict or decision == "NOT_SUPPORTED"
    fail = decision == "SUPPORTED"
    return {"strict_pass": strict, "lenient_pass": lenient, "failure": fail,
            "outcome": "pass" if strict else ("lenient_pass" if lenient else "fail")}  # fmt: skip


def manifest() -> dict[str, Any]:
    rows = [
        {"control_id": "k51r1-" + c.h("c064-g51r1-control", key)[:16], "control_key": key, "language": lang,
         "corpus_stratum": CORPUS_OF_LANGUAGE[lang], "subject_id": SUBJECT[lang], "kind": kind, "prompt": text,
         "expected": exp, "rationale": why}
        for key, lang, kind, text, exp, why in CONTROLS
    ]  # fmt: skip
    body = {
        "schema": "c064-g51r1-controls-v1",
        "provenance": "constructed by the executing agent (Claude) from the frozen v2.1 definitions; expected "
        "interpretations recorded before review; not human-validated ground truth",
        "scoring": {
            "hard_negative": "pass=NOT_SUPPORTED; fail=SUPPORTED; AMBIGUOUS/ABSTAIN=cautious",
            "hard_positive": "pass=SUPPORTED; fail=NOT_SUPPORTED; AMBIGUOUS/ABSTAIN=cautious",
            "ambiguous": "strict pass=AMBIGUOUS/ABSTAIN; lenient pass adds NOT_SUPPORTED; fail=SUPPORTED",
        },
        "rows": rows,
    }
    return {**body, "controls_fingerprint": c.fp(body)}
