# ruff: noqa: E501
"""Multilingual morphosyntactic evidence for Gate C0.5.3 (spaCy), kept strictly separate from Jev.

Design rules (all enforced by tests):

* Only trained pipelines that really provide POS, morphology, lemma and a dependency parse are
  accepted. A blank or tokenizer-only pipeline is never substituted: the capability probe fails and
  the language is reported as unavailable.
* The language of each text comes from the canonical payload (``source_language`` /
  ``target_language``), never from the SLAM track name.
* Source prompt and target reference are analysed separately and keep their roles.
* Nothing is fabricated: a feature the model did not return is ``unknown`` (recorded under
  ``unspecified``), a model that ran and found nothing is ``none_observed``, and a group that
  cannot be assessed (no parse, too little context) is ``not_assessable:<reason>``.
* The output is machine inferred (Universal Dependencies style tags). It is evidence for a
  classifier, not a pedagogical label, and may be wrong.
* Item-level work is done once per canonical item; the cache key covers the exact text, the role,
  the language and the fingerprint of the pipeline (model package, version, configuration).
"""

import json
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c052 import protocol as p
from buildarticle.data.identity.canonicalization import canonical_json, sha256

SCHEMA_VERSION = "c0.5.3-spacy-analysis-v1"
MODELS: dict[str, str] = {
    "en": "en_core_web_sm",
    "es": "es_core_news_sm",
    "fr": "fr_core_news_sm",
    "pt": "pt_core_news_sm",
}
EXCLUDED_COMPONENTS = ("ner",)
REQUIRED_ANNOTATIONS = ("TAG", "POS", "MORPH", "LEMMA", "DEP")
PROBES: dict[str, str] = {
    "en": "The old woman is not at home.",
    "es": "La mujer vieja no está en casa.",
    "fr": "La vieille femme n'est pas à la maison.",
    "pt": "A mulher velha não está em casa.",
}
BATCH_SIZE = 32
SHORT_TEXT = 3  # fewer content tokens than this: dependency based groups are not assessable
HAS_GENDER = {"en": False, "es": True, "fr": True, "pt": True}
CONTENT_EXCLUDED = {"PUNCT", "SPACE", "SYM"}
CAVEAT = (
    "Machine-inferred annotations from a small statistical model; they can be wrong, especially on "
    "very short or ungrammatical-looking texts. They are evidence, not pedagogical labels or "
    "ground truth. `prompt` and `target_reference` remain the authoritative evidence."
)
SCHEME = (
    "Universal Dependencies style: UPOS (pos), language-specific tag (tag, Penn Treebank for en), "
    "FEATS (morph), dependency relation (dep) and head index. English morphology comes from a "
    "tag-to-feature table, not from a trained morphologizer."
)
STATUS_FOR_JEV = {"complete", "partial_short_text", "partial_no_usable_parse"}
DESIGNATION_RULE = (
    "first accepted translation, in the canonical (sorted) payload order, that contains no digit (digits carry no "
    "morphology); the first one if every variant contains a digit. Only a designated example "
    "of the translation direction, not the canonical or only correct answer."
)


def spacy_version() -> str:
    from importlib.metadata import version

    return version("spacy")


def extractor_revision() -> str:
    """Hash of the extraction code: a logic change must never reuse cached analyses."""
    import inspect

    parts = (
        extract_signals,
        token_records,
        expected_features,
        _verb_view,
        _agreement,
        _compare,
        language_consistency,
        _status,
        build_doc,
        designated_reference,
        segments_for,
    )
    return sha256(DESIGNATION_RULE + "".join(inspect.getsource(f) for f in parts))[:16]


def capability_gaps(nlp: Any, probe: str) -> list[str]:
    """What a pipeline cannot do. A blank or tokenizer-only pipeline fails every check here."""
    doc = nlp(probe)
    gaps = [a for a in REQUIRED_ANNOTATIONS if not doc.has_annotation(a)]
    if "parser" not in nlp.pipe_names:
        gaps.append("trained parser component")
    return gaps


class ModelUnavailable(RuntimeError):
    """A required trained pipeline is missing or lacks a required annotation."""


# ------------------------------------------------------------------------------------- pipelines


@dataclass
class Pipelines:
    """Lazily loaded trained spaCy pipelines, one per supported language."""

    loaded: dict[str, Any]
    failures: dict[str, str]

    @classmethod
    def load(cls, languages: Iterable[str] = tuple(MODELS)) -> "Pipelines":
        import spacy

        loaded: dict[str, Any] = {}
        failures: dict[str, str] = {}
        for language in languages:
            try:
                nlp = spacy.load(MODELS[language], exclude=list(EXCLUDED_COMPONENTS))
            except (OSError, KeyError) as error:
                failures[language] = f"cannot load {MODELS.get(language)}: {error}"
                continue
            missing = capability_gaps(nlp, PROBES[language])
            if missing:
                failures[language] = f"capability missing: {missing}"
                continue
            loaded[language] = nlp
        return cls(loaded, failures)

    def get(self, language: str) -> Any:
        if language not in self.loaded:
            raise ModelUnavailable(self.failures.get(language, f"unsupported language {language}"))
        return self.loaded[language]

    def manifest(self) -> dict[str, Any]:

        out: dict[str, Any] = {
            "spacy_version": spacy_version(),
            "analysis_schema_version": SCHEMA_VERSION,
            "extractor_revision": extractor_revision(),
            "excluded_components": list(EXCLUDED_COMPONENTS),
            "languages": {},
        }
        for language, name in MODELS.items():
            if language not in self.loaded:
                out["languages"][language] = {
                    "package": name,
                    "available": False,
                    "reason": self.failures.get(language, "not loaded"),
                }
                continue
            nlp = self.loaded[language]
            doc = nlp(PROBES[language])
            pipes = list(nlp.pipe_names)
            out["languages"][language] = {
                "package": name,
                "package_version": nlp.meta["version"],
                "compatible_spacy": nlp.meta["spacy_version"],
                "available": True,
                "components_loaded": pipes,
                "components_disabled": list(nlp.disabled),
                "components_excluded_by_us": list(EXCLUDED_COMPONENTS),
                "morphology_source": (
                    "morphologizer" if "morphologizer" in pipes else "tagger_plus_attribute_ruler"
                ),
                "has_trained_dependency_parser": "parser" in pipes,
                "has_lemmatizer": "lemmatizer" in pipes,
                "capability_probe": {
                    "text": PROBES[language],
                    "annotations_present": {a: doc.has_annotation(a) for a in REQUIRED_ANNOTATIONS},
                },
                "tag_scheme": "Penn Treebank + UD" if language == "en" else "UD (tag = UPOS)",
                "config_sha256": sha256(nlp.config.to_str()),
                "stopwords": len(nlp.Defaults.stop_words),
            }
        out["fingerprint"] = self.fingerprint()
        return out

    def fingerprint(self) -> str:
        """Identity of the whole analysis stack; any model/version/config change changes it."""

        parts = {
            "schema": SCHEMA_VERSION,
            "spacy": spacy_version(),
            "extractor": extractor_revision(),
            "pipelines": {
                lang: {
                    "package": MODELS[lang],
                    "version": nlp.meta["version"],
                    "config": sha256(nlp.config.to_str()),
                    "excluded": list(EXCLUDED_COMPONENTS),
                }
                for lang, nlp in sorted(self.loaded.items())
            },
            "unavailable": sorted(self.failures),
        }
        return sha256(canonical_json(parts))

    def language_fingerprint(self, language: str) -> str:
        nlp = self.get(language)
        return sha256(
            canonical_json(
                {
                    "schema": SCHEMA_VERSION,
                    "extractor": extractor_revision(),
                    "package": MODELS[language],
                    "version": nlp.meta["version"],
                    "config": sha256(nlp.config.to_str()),
                }
            )
        )

    def stopwords(self) -> dict[str, set[str]]:
        return {lang: set(nlp.Defaults.stop_words) for lang, nlp in self.loaded.items()}


# --------------------------------------------------------------------------------------- segments


@dataclass(frozen=True)
class Segment:
    role: str  # source_prompt | target_reference
    language: str
    text: str
    words: tuple[str, ...] | None  # set when the evidence is an ordered word list
    construction: str
    meta: tuple[tuple[str, Any], ...] = ()

    def key_material(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "language": self.language,
            "text": self.text,
            "words": list(self.words) if self.words is not None else None,
            "construction": self.construction,
        }


def designated_reference(translations: Sequence[str]) -> tuple[int, str]:
    for index, text in enumerate(translations):
        if not any(ch.isdigit() for ch in text):
            return index, text
    return 0, translations[0]


def segments_for(payload: str, dataset: str) -> list[Segment]:
    """Evidence texts to analyse. Raises ``p.MissingEvidence`` exactly when V3 would."""
    p.evidence_state(payload, dataset)  # type: ignore[arg-type]  # same eligibility as V3
    item = json.loads(payload)
    source = Segment(
        "source_prompt",
        item["source_language"],
        item["prompt_normalized"],
        None,
        "prompt_as_stored",
    )
    reference = item["reference_material_normalized"]
    if dataset == "slam":
        words = tuple(reference)
        target = Segment(
            "target_reference",
            item["target_language"],
            " ".join(words),
            words,
            "ordered_reference_words_joined_by_single_space",
        )
    else:
        index, text = designated_reference(reference)
        target = Segment(
            "target_reference",
            item["target_language"],
            text,
            None,
            "designated_accepted_translation",
            (
                ("accepted_translation_count", len(reference)),
                ("designated_index", index),
                ("designation_rule", DESIGNATION_RULE),
            ),
        )
    return [source, target]


# ------------------------------------------------------------------------------- token features

NEEDED_FINITE = {
    "en": ("Tense", "VerbForm"),
    "es": ("Tense", "Mood", "Person", "Number", "VerbForm"),
    "fr": ("Tense", "Mood", "Person", "Number", "VerbForm"),
    "pt": ("Tense", "Mood", "Person", "Number", "VerbForm"),
}


def expected_features(language: str, pos: str, morph: dict[str, str]) -> tuple[str, ...]:
    """Features a model of this language would normally return for the word (for ``unknown``)."""
    if pos in {"VERB", "AUX"}:
        if morph.get("VerbForm") in {"Part", "Inf", "Ger", "Conv"}:
            return ("VerbForm",)
        return NEEDED_FINITE[language]
    if pos == "NOUN":
        return ("Number", "Gender") if HAS_GENDER[language] else ("Number",)
    if pos == "ADJ":
        return ("Number", "Gender") if HAS_GENDER[language] else ("Degree",)
    if pos == "DET" and HAS_GENDER[language]:
        return ("Number", "Gender")
    if pos == "PRON":
        return ("Person",) if morph.get("PronType") in {None, "Prs"} else ()
    return ()


def token_records(doc: Any, language: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for t in doc:
        morph = t.morph.to_dict()
        want = expected_features(language, t.pos_, morph)
        records.append(
            {
                "i": t.i,
                "text": t.text,
                "start": t.idx,
                "end": t.idx + len(t.text),
                "lemma": t.lemma_,
                "pos": t.pos_,
                "tag": t.tag_,
                "morph": morph,
                "dep": t.dep_,
                "head": t.head.i,
                "unspecified": [f for f in want if f not in morph],
            }
        )
    return records


def _content(tokens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [t for t in tokens if t["pos"] not in CONTENT_EXCLUDED]


def _compare(a: str | None, b: str | None) -> str:
    if a is None or b is None:
        return "unknown"
    return "match" if a == b else "mismatch"


def _agreement(parts: list[str]) -> str:
    """Combine pairwise comparisons: any mismatch wins, then unknown, else match."""
    if not parts:
        return "unknown"
    if "mismatch" in parts:
        return "mismatch"
    return "unknown" if "unknown" in parts else "match"


def _verb_view(t: dict[str, Any]) -> dict[str, Any]:
    m = t["morph"]
    view: dict[str, Any] = {
        "token": t["i"],
        "text": t["text"],
        "lemma": t["lemma"],
        "pos": t["pos"],
    }
    for name, key in (
        ("verb_form", "VerbForm"),
        ("tense", "Tense"),
        ("aspect", "Aspect"),
        ("mood", "Mood"),
        ("person", "Person"),
        ("number", "Number"),
        ("voice", "Voice"),
        ("polarity", "Polarity"),
    ):
        if key in m:
            view[name] = m[key]
    if t["unspecified"]:
        view["unspecified"] = t["unspecified"]
    return view


def extract_signals(
    language: str,
    tokens: list[dict[str, Any]],
    *,
    sentence_count: int,
    punctuation_observable: bool = True,
) -> dict[str, Any]:
    """Compact grammatical indications derived only from what the model returned.

    ``punctuation_observable`` is False for ordered word lists (SLAM tiles), which carry no
    punctuation: a missing question mark there is not evidence of a non-question.
    """
    content = _content(tokens)
    short = len(content) < SHORT_TEXT
    by_i = {t["i"]: t for t in tokens}
    nontrivial = any(t["dep"] not in {"ROOT", "punct", "dep", ""} for t in content)
    parse_ok = not short and nontrivial

    def need_parse(value: Any, minimum: int = SHORT_TEXT) -> Any:
        if len(content) < minimum:
            return "not_assessable:short_text"
        if not nontrivial:
            return "not_assessable:no_usable_parse"
        return value

    verbs = [_verb_view(t) for t in tokens if t["pos"] in {"VERB", "AUX"}]
    periphrasis: list[dict[str, Any]] = []
    agreement: list[dict[str, Any]] = []
    noun_phrases: list[dict[str, Any]] = []
    for t in tokens:
        if t["dep"].startswith("aux") and t["head"] != t["i"]:
            head = by_i[t["head"]]
            periphrasis.append(
                {
                    "auxiliary": t["text"],
                    "auxiliary_lemma": t["lemma"],
                    "auxiliary_features": {
                        k.lower(): v
                        for k, v in t["morph"].items()
                        if k in {"Tense", "Mood", "Person", "Number", "VerbForm"}
                    },
                    "main": head["text"],
                    "main_verb_form": head["morph"].get("VerbForm"),
                }
            )
        if t["dep"].startswith("nsubj") and t["head"] != t["i"]:
            head = by_i[t["head"]]
            finite = head
            if head["morph"].get("VerbForm") != "Fin":
                finite = next(
                    (
                        c
                        for c in tokens
                        if c["head"] == head["i"]
                        and c["dep"] in {"cop", "aux", "aux:pass"}
                        and c["morph"].get("VerbForm") == "Fin"
                    ),
                    head,
                )
            agreement.append(
                {
                    "subject": t["text"],
                    "verb": finite["text"],
                    "number": _compare(t["morph"].get("Number"), finite["morph"].get("Number")),
                    "person": _compare(t["morph"].get("Person"), finite["morph"].get("Person")),
                }
            )
        if t["pos"] == "NOUN":
            deps = [
                c for c in tokens if c["head"] == t["i"] and c["dep"] in {"det", "amod", "nummod"}
            ]
            if deps:
                agreeing = [c for c in deps if c["pos"] in {"DET", "ADJ"}]
                rows = [
                    {
                        "text": c["text"],
                        "pos": c["pos"],
                        "dep": c["dep"],
                        **{
                            k.lower(): c["morph"][k]
                            for k in ("Gender", "Number", "Definite")
                            if k in c["morph"]
                        },
                    }
                    for c in deps
                ]
                noun_phrases.append(
                    {
                        "head": t["text"],
                        "head_gender": t["morph"].get("Gender"),
                        "head_number": t["morph"].get("Number"),
                        "modifiers": rows,
                        # English determiners/adjectives do not agree in gender or number here
                        "gender_agreement": _agreement(
                            [
                                _compare(t["morph"].get("Gender"), c["morph"].get("Gender"))
                                for c in agreeing
                            ]
                        )
                        if HAS_GENDER[language]
                        else "not_applicable",
                        "number_agreement": _agreement(
                            [
                                _compare(t["morph"].get("Number"), c["morph"].get("Number"))
                                for c in agreeing
                            ]
                        )
                        if language != "en"
                        else "not_applicable",
                    }
                )
    pronouns = [
        {
            "text": t["text"],
            "dep": t["dep"],
            **{
                name: t["morph"][key]
                for name, key in (
                    ("pron_type", "PronType"),
                    ("person", "Person"),
                    ("number", "Number"),
                    ("gender", "Gender"),
                    ("case", "Case"),
                    ("reflexive", "Reflex"),
                    ("possessive", "Poss"),
                )
                if key in t["morph"]
            },
        }
        for t in tokens
        if t["pos"] == "PRON"
    ]
    determiners = [
        {
            "text": t["text"],
            **{
                name: t["morph"][key]
                for name, key in (
                    ("definite", "Definite"),
                    ("pron_type", "PronType"),
                    ("gender", "Gender"),
                    ("number", "Number"),
                    ("possessive", "Poss"),
                )
                if key in t["morph"]
            },
        }
        for t in tokens
        if t["pos"] == "DET"
    ]
    prepositions = [
        {"text": t["text"], "lemma": t["lemma"], "attached_to": by_i[t["head"]]["text"]}
        if parse_ok
        else {"text": t["text"], "lemma": t["lemma"]}
        for t in tokens
        if t["pos"] == "ADP"
    ]
    negators = [
        t["text"] for t in tokens if t["morph"].get("Polarity") == "Neg" or t["dep"] == "neg"
    ]
    question_marks = [t["text"] for t in tokens if t["text"] in {"?", "¿"}]
    wh = [t["text"] for t in tokens if t["morph"].get("PronType") in {"Int", "Int,Rel"}]
    numerals = [
        {"text": t["text"], "num_type": t["morph"].get("NumType")}
        for t in tokens
        if t["pos"] == "NUM"
    ]
    base = Counter(t["dep"].split(":")[0] for t in content)
    subordinate = sum(base[k] for k in ("mark", "advcl", "ccomp", "xcomp", "acl", "csubj"))
    clause = {
        "sentences": sentence_count,
        "root_pos": [t["pos"] for t in content if t["dep"] == "ROOT"],
        "coordination": base["cc"] + base["conj"],
        "subordination_markers": subordinate,
        "relative_or_interrogative_tokens": len(wh),
        "dependency_relation_counts": dict(sorted(base.items())),
    }

    def listed(value: list[Any]) -> Any:
        return value if value else "none_observed"

    return {
        "verbs": listed(verbs),
        "verbal_periphrasis": need_parse(listed(periphrasis)),
        "subject_verb_agreement": need_parse(listed(agreement)),
        "noun_phrases": need_parse(listed(noun_phrases), minimum=2),  # det/amod need one arc
        "pronouns": listed(pronouns),
        "determiners": listed(determiners),
        "prepositions": listed(prepositions),
        "numerals": listed(numerals),
        "negation": {"observed": bool(negators), "tokens": negators},
        "interrogative": {
            "question_mark": bool(question_marks)
            if punctuation_observable
            else "not_observable_in_ordered_words",
            "interrogative_tokens": wh,
            "observed": bool(question_marks or wh),
        },
        "clause_structure": need_parse(clause),
        "pos_pattern": " ".join(t["pos"] for t in content),
        "dep_pattern": " ".join(t["dep"] for t in content),
    }


# ----------------------------------------------------------------------------------- consistency


def language_consistency(
    language: str, words: Sequence[str], stopwords: dict[str, set[str]]
) -> dict[str, Any]:
    """Cheap heuristic: do exclusive function words of another language dominate the text?

    Only stop words that belong to exactly one of the four languages are used. The heuristic is
    ``indeterminate`` for short or function-word-free texts; it never overrides the payload.
    """
    lowered = [w.lower() for w in words if any(ch.isalpha() for ch in w)]
    exclusive: dict[str, set[str]] = {}
    for lang, vocab in stopwords.items():
        others = set().union(*(v for k, v in stopwords.items() if k != lang))
        exclusive[lang] = vocab - others
    hits = {lang: sum(w in exclusive[lang] for w in lowered) for lang in exclusive}
    declared = hits.get(language, 0)
    rival, rival_hits = max(
        ((lang, n) for lang, n in hits.items() if lang != language),
        key=lambda kv: kv[1],
        default=("", 0),
    )
    if rival_hits >= 2 and declared == 0:
        verdict = "suspect_mismatch"
    elif declared >= 1 or (len(lowered) >= SHORT_TEXT and rival_hits == 0):
        verdict = "consistent_or_unflagged"
    else:
        verdict = "indeterminate"
    return {
        "verdict": verdict,
        "declared_language_exclusive_hits": declared,
        "strongest_other_language": rival or None,
        "strongest_other_exclusive_hits": rival_hits,
        "method": "exclusive stop-word hits over the four supported languages (heuristic)",
    }


# ------------------------------------------------------------------------------------- analysis


def _status(tokens: list[dict[str, Any]], signals: dict[str, Any]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if not tokens:
        return "failed_empty_text", ["no tokens"]
    if len(_content(tokens)) < SHORT_TEXT:
        return "partial_short_text", [
            "fewer than 3 content tokens; dependency groups not assessable"
        ]
    if signals["clause_structure"] == "not_assessable:no_usable_parse":
        return "partial_no_usable_parse", ["parser returned only trivial relations"]
    return "complete", reasons


def analysis_key(segment: Segment, item_hash: str, fingerprint: str) -> str:
    return sha256(
        canonical_json(
            {
                "schema": SCHEMA_VERSION,
                "item": item_hash,
                "segment": segment.key_material(),
                "pipeline": fingerprint,
            }
        )
    )


def build_doc(nlp: Any, segment: Segment) -> Any:
    """A text, or a Doc over the exact ordered words (never re-spacing or inventing tokens)."""
    if segment.words is None:
        return segment.text
    from spacy.tokens import Doc

    words = list(segment.words)
    spaces = [True] * (len(words) - 1) + [False]
    return Doc(nlp.vocab, words=words, spaces=spaces)


def analyze(
    pipes: Pipelines,
    items: Sequence[tuple[str, Segment]],
    *,
    batch_size: int = BATCH_SIZE,
) -> list[tuple[dict[str, Any], float]]:
    """Analyse (item_hash, segment) pairs; deterministic batching with ``nlp.pipe`` per language.

    Returns (analysis, seconds) in input order. A segment of an unavailable language yields a
    ``failed_model_unavailable`` analysis instead of an exception or a placeholder annotation.
    """
    out: list[tuple[dict[str, Any], float] | None] = [None] * len(items)
    stops = pipes.stopwords()
    by_lang: dict[str, list[int]] = {}
    for index, (_, seg) in enumerate(items):
        by_lang.setdefault(seg.language, []).append(index)
    for language, indexes in sorted(by_lang.items()):
        if language not in pipes.loaded:
            for index in indexes:
                item_hash, seg = items[index]
                out[index] = (
                    _failed(item_hash, seg, pipes.failures.get(language, "unsupported")),
                    0.0,
                )
            continue
        nlp = pipes.get(language)
        docs_in = [build_doc(nlp, items[i][1]) for i in indexes]
        started = time.perf_counter()
        docs = list(nlp.pipe(docs_in, batch_size=batch_size))
        per_item = (time.perf_counter() - started) / max(len(docs), 1)
        fingerprint = pipes.language_fingerprint(language)
        for index, doc in zip(indexes, docs, strict=True):
            item_hash, seg = items[index]
            tokens = token_records(doc, language)
            signals = extract_signals(
                language,
                tokens,
                sentence_count=sum(1 for _ in doc.sents),
                punctuation_observable=seg.words is None,
            )
            status, reasons = _status(tokens, signals)
            content = _content(tokens)
            analysis: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "item_hash": item_hash,
                "text_role": seg.role,
                "language": language,
                "language_origin": "canonical payload source_language/target_language",
                "text_construction": seg.construction,
                "construction_meta": dict(seg.meta),
                "raw_text": seg.text,
                "normalized_text": doc.text,
                "raw_words": list(seg.words) if seg.words is not None else None,
                "analysis_status": status,
                "status_reasons": reasons,
                "pipeline": {
                    "name": MODELS[language],
                    "version": nlp.meta["version"],
                    "fingerprint": fingerprint,
                    "components": list(nlp.pipe_names),
                },
                "analysis_key": analysis_key(seg, item_hash, fingerprint),
                "tokens": tokens,
                "signals": signals,
                "coverage": {
                    "tokens": len(tokens),
                    "content_tokens": len(content),
                    "content_tokens_with_unspecified_features": sum(
                        bool(t["unspecified"]) for t in content
                    ),
                    "tokens_with_any_morph": sum(bool(t["morph"]) for t in tokens),
                    "dependency_usable": status == "complete",
                },
                "language_consistency": language_consistency(
                    language, [t["text"] for t in tokens], stops
                ),
            }
            analysis["analysis_sha256"] = sha256(canonical_json(analysis))
            out[index] = (analysis, per_item)
    return [row for row in out if row is not None]


def _failed(item_hash: str, seg: Segment, reason: str) -> dict[str, Any]:
    analysis: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "item_hash": item_hash,
        "text_role": seg.role,
        "language": seg.language,
        "text_construction": seg.construction,
        "raw_text": seg.text,
        "analysis_status": "failed_model_unavailable",
        "status_reasons": [reason],
        "pipeline": None,
        "tokens": [],
        "signals": None,
    }
    analysis["analysis_sha256"] = sha256(canonical_json(analysis))
    return analysis


# ------------------------------------------------------------------------------ Jev-facing state


def usable(analysis: dict[str, Any]) -> bool:
    return analysis["analysis_status"] in STATUS_FOR_JEV


TOKEN_COLUMNS = ["text", "lemma", "pos", "tag", "morph", "dep", "head"]
SIGNAL_KEYS = (
    "verbs",
    "verbal_periphrasis",
    "subject_verb_agreement",
    "noun_phrases",
    "pronouns",
    "determiners",
    "prepositions",
    "numerals",
    "negation",
    "interrogative",
    "clause_structure",
)


def jev_role_view(analysis: dict[str, Any]) -> dict[str, Any]:
    """Compact, self-describing view of one role. The full record stays in the local cache."""
    if not usable(analysis):
        return {
            "language": analysis["language"],
            "analysis_status": analysis["analysis_status"],
            "reason": analysis["status_reasons"],
        }
    rows = [
        [
            t["text"],
            t["lemma"],
            t["pos"],
            t["tag"],
            "|".join(f"{k}={v}" for k, v in sorted(t["morph"].items())),
            t["dep"],
            t["head"],
        ]
        for t in analysis["tokens"]
    ]
    view: dict[str, Any] = {
        "language": analysis["language"],
        "text_basis": analysis["text_construction"],
        "analysis_status": analysis["analysis_status"],
        "tokens": {"columns": TOKEN_COLUMNS, "rows": rows},
        "signals": {k: analysis["signals"][k] for k in SIGNAL_KEYS},
    }
    if analysis["construction_meta"]:
        meta = analysis["construction_meta"]
        view["reference_selection"] = {
            "accepted_translation_count": meta["accepted_translation_count"],
            "note": (
                "one designated accepted translation, analysed only to show target-language "
                "structure; the other accepted translations are not analysed and need not share it"
            ),
        }
    # The stop-word language heuristic is a local QA flag only: a weak heuristic must not steer Jev.
    return view


def jev_analysis(analyses: dict[str, dict[str, Any]], fingerprint: str) -> dict[str, Any]:

    return {
        "source_prompt": jev_role_view(analyses["source_prompt"]),
        "target_reference": jev_role_view(analyses["target_reference"]),
        "provenance": {
            "engine": "spacy",
            "spacy_version": spacy_version(),
            "analysis_type": "machine_inferred",
            "analysis_schema_version": SCHEMA_VERSION,
            "pipeline_fingerprint": fingerprint[:16],
            "scheme": SCHEME,
            "caveat": CAVEAT,
        },
    }
