"""Phase 1 — deterministic, corpus-specific candidate discovery for D1 and D2 (retrieval and triage only).

A *candidate* is a validated prompt of the defect's corpus whose effective annotation lacks the investigated subject
and whose source text matches the defect's retrieval rule. Membership never assigns a subject: every candidate needs an
explicit semantic disposition (``adjudicate``). Triage flags mark superficially similar constructions that the frozen
v2.1 definitions exclude (counterexamples); a *hard* counterexample means every marker match is explained by an
exclusion, and it can only downgrade a positive review to AMBIGUOUS, never create or remove a label.

The retrieval regexes are byte-identical to the G5 heuristics (``g5.semantic.PATTERNS``; the D2 rule is G5's strict
marker arm), so the populations reproduce G5's reported 108 and 26. Scope-extension diagnostics (constructions that
the definitions cover but the G5 rules do not retrieve) are reported separately as counts and never enter the
remediation scope.
"""

import re
from collections import Counter
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import semantic as g5s
from buildarticle.data.c064.g5.dataset import Data
from buildarticle.data.c064.g51r import common as c

D1_REGEX = g5s.PATTERNS["STAPLE_person_number_agreement_auxiliary_omission"]["regex"]
D2_REGEX = r"\b(t[uú]|tus|te|ti|contigo)\b"
RULES: dict[str, dict[str, Any]] = {
    "D1": {
        "rule_id": "d1-en-overt-agreement-auxiliary",
        "rule_version": "v1",
        "regex": D1_REGEX,
        "flags": "IGNORECASE",
        "population": "A2 (STAPLE, en) VALIDATED primary prompts whose effective annotation lacks "
        "verb_forms.person_number_agreement",
        "source": "g5.semantic.PATTERNS['STAPLE_person_number_agreement_auxiliary_omission'] (identical regex)",
    },
    "D2": {
        "rule_id": "d2-es-tu-explicit-marker",
        "rule_version": "v1",
        "regex": D2_REGEX,
        "flags": "IGNORECASE",
        "population": "A1 (SLAM, es) VALIDATED primary prompts whose effective annotation lacks "
        "pronouns.formal_informal_address",
        "source": "g5.semantic.pattern_exposure strict-marker arm (identical regex)",
    },
}
# Reconciliation arm: a G5-adjudicated production omission of the investigated subject that the regex does not
# retrieve (G5 attributed it to the same systematic defect) is a candidate too, so no confirmed G5 case is dropped.
G5_ARM: dict[str, Any] = {
    "rule_id": "g5-adjudicated-omission",
    "rule_version": "v1",
    "population": "G5 adjudication category production_omission for the defect subject, any surface form",
    "source": "data/processed/m1_1_c064_g5/restricted/adjudication.json (G5, read only)",
}
# Closed opaque-formula inventory of the frozen v2.1 formulaic_expressions boundary rule (English part). A prompt
# consisting only of one of these strings receives formulaic_expressions and no other label.
EN_OPAQUE_FORMULAS = ("Good morning", "Good evening", "Good night", "You're welcome")
TEA_CONTEXT = r"\b(el|un|del|al|este|ese|aquel|mi|tu|su|nuestro|vuestro|mucho|poco|más|de|con|sin)\s+te\b"
D1_CLASSES = {
    "is": "be_3sg_present",
    "am": "be_1sg_present",
    "are": "be_are_present",
    "was": "be_sg_past",
    "were": "be_were_past",
    "has": "have_3sg",
    "does": "do_3sg",
    "'re": "contraction_re",
    "'m": "contraction_m",
}
D2_CLASSES = {
    "tú": "subject_pronoun_tu",
    "tu": "possessive_tu",
    "tus": "possessive_tus",
    "te": "clitic_te",
    "ti": "prepositional_ti",
    "contigo": "prepositional_contigo",
}


def _norm_formula(text: str) -> str:
    t = text.replace("’", "'").casefold()
    t = re.sub(r"[^\w' ]+", " ", t)
    return " ".join(t.split())


def marker_class(defect: str, token: str) -> str:
    t = token.replace("’", "'").casefold()
    if defect == "D1":
        if t.endswith("'s"):
            return "contraction_s"
        return D1_CLASSES.get(t, "other")
    return D2_CLASSES.get(t, "other")


def markers(defect: str, text: str) -> list[dict[str, Any]]:
    rx = D1_REGEX if defect == "D1" else D2_REGEX
    return [
        {"text": m.group(0), "start": m.start(), "end": m.end(), "class": marker_class(defect, m.group(0))}
        for m in re.finditer(rx, text, re.IGNORECASE)
    ]


def triage(defect: str, text: str, found: list[dict[str, Any]], status: str) -> dict[str, Any]:
    """Counterexample flags. ``hard`` is True only when every marker match is explained by a v2.1 exclusion."""
    flags: list[str] = []
    explained: set[int] = set()
    if defect == "D1":
        if _norm_formula(text) in {_norm_formula(f) for f in EN_OPAQUE_FORMULAS}:
            flags.append("opaque_formula_inventory")
            explained |= set(range(len(found)))
        for i, mk in enumerate(found):
            if mk["class"] == "be_1sg_present" and re.search(r"\d\s*$", text[: mk["start"]]):
                flags.append("am_time_expression")
                explained.add(i)
        if any(mk["class"] == "contraction_s" for mk in found):
            flags.append("contraction_s_is_or_has")  # both readings are overt agreement forms: informational
        if all(mk["class"] == "be_are_present" for mk in found):
            flags.append("only_are")  # listed in the en criteria (am/are): informational
    else:
        tea = [m.end() for m in re.finditer(TEA_CONTEXT, text, re.IGNORECASE)]
        for i, mk in enumerate(found):
            if mk["class"] == "clitic_te" and mk["end"] in tea:
                flags.append("te_possible_tea_noun")
                explained.add(i)
        if re.search(r"\b(ustedes|vosotros|vosotras|usted)\b", text, re.IGNORECASE):
            flags.append("plural_or_formal_address_cooccurs")  # informational
    if status == "none":
        flags.append("production_status_none")  # informational
    return {"flags": sorted(set(flags)), "hard_counterexample": bool(found) and len(explained) == len(found)}


def g5_context() -> dict[str, Any]:
    """G5 review evidence keyed by phase:prompt_key (restricted G5 artefacts, read only)."""
    pairs = c.read_json(c.G5_RESTRICTED / "review_pairs.json")
    adj = c.read_json(c.G5_RESTRICTED / "adjudication.json")
    return {"pairs": {r["request"]: r for r in pairs}, "adj": adj}


def g5_reference(ctx: dict[str, Any], phase: str, key: str, subject: str) -> dict[str, Any]:
    rq = f"{phase}:{key}"
    p = ctx["pairs"].get(rq)
    a = ctx["adj"].get(f"{rq}|{subject}")
    return {
        "in_g5_review": p is not None,
        "g5_request": rq if p is not None else None,
        "g5_membership": p["membership"] if p else None,
        "g5_reviewer_supported": (subject in p["reviewer"]) if p else None,
        "g5_reviewer_ambiguous": (subject in p["ambiguous"]) if p else None,
        "g5_adjudication": a["category"] if a else None,
        "g5_adjudication_ref": f"{rq}|{subject}" if a else None,
    }


def _rank(*parts: str) -> str:
    return c.h(c.SEED, *parts)


def _select(pool: list[str], defect: str, kind: str, n: int) -> list[str]:
    """First n keys by ascending SHA-256('<seed>|<defect>|<kind>|<prompt_key>') (input-order independent)."""
    return sorted(pool, key=lambda k: _rank(defect, kind, k))[:n]


def discover(d: Data, texts: dict[str, dict[str, str]], ctx: dict[str, Any]) -> dict[str, Any]:
    cands: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    items_per_prompt = Counter(d.slam.item_to_prompt.values())
    for defect, spec in c.DEFECTS.items():
        ph, subj, rule = spec["phase"], spec["subject"], RULES[defect]
        ann: access.Annotations = d.ann[ph]
        pos_pool, neg_pool = [], []
        for key in sorted(ann.subjects):
            text = texts[ph][key]
            found = markers(defect, text)
            has = subj in ann.subjects[key]
            ref = g5_reference(ctx, ph, key, subj)
            g5_arm = ref["g5_adjudication"] == "production_omission"
            if (found or g5_arm) and not has:
                arm = rule if found else G5_ARM
                rec = {
                    "defect": defect,
                    "corpus": spec["corpus"],
                    "phase": ph,
                    "prompt_key": key,
                    "subject_under_investigation": subj,
                    "existing_status": ann.status[key],
                    "existing_subjects": sorted(ann.subjects[key]),
                    "canonical_items": items_per_prompt.get(key, 0) if ph == "A1" else 1,
                    "training_events": d.slam.prompt_events.get(key, 0) if ph == "A1" else None,
                    "rule_id": arm["rule_id"],
                    "rule_version": arm["rule_version"],
                    "retrieved_by": sorted(
                        ([rule["rule_id"]] if found else []) + ([G5_ARM["rule_id"]] if g5_arm else [])
                    ),
                    "evidence_markers": found,
                    "marker_classes": sorted({m["class"] for m in found}),
                    "triage": triage(defect, text, found, ann.status[key]),
                    "g5": ref,
                }
                rec["candidate_id"] = "c51r-" + c.h("c064-g51r-candidate", defect, key)[:16]
                rec["candidate_fingerprint"] = c.fp(rec)
                cands.append(rec)
            elif found and has:
                if ref["in_g5_review"] is False or ref["g5_reviewer_supported"]:
                    pos_pool.append(key)
            elif (
                not found
                and not has
                and ref["in_g5_review"]
                and ref["g5_reviewer_supported"] is False
                and ref["g5_reviewer_ambiguous"] is False
            ):
                neg_pool.append(key)
        n = c.REVIEW_BUDGET["controls_per_defect"]
        for kind, pool in (("positive", pos_pool), ("negative", neg_pool)):
            chosen = _select(pool, defect, kind, n[kind])
            for key in sorted(chosen):
                controls.append(
                    {
                        "defect": defect,
                        "phase": ph,
                        "prompt_key": key,
                        "control_kind": kind,
                        "subject_under_investigation": subj,
                        "control_id": "k51r-" + c.h("c064-g51r-control", defect, kind, key)[:16],
                        "selection": f"pool={len(pool)}; ascending SHA-256('{c.SEED}|{defect}|{kind}|<prompt_key>')",
                    }
                )
    return {"candidates": cands, "controls": controls}


def reconcile_g5(cands: list[dict[str, Any]], ctx: dict[str, Any]) -> dict[str, Any]:
    """Every G5 adjudication of the two investigated subjects, and whether it falls inside the candidate population."""
    in_pop = {(x["phase"], x["prompt_key"]) for x in cands}
    out: dict[str, Any] = {}
    for defect, spec in c.DEFECTS.items():
        rows = []
        for k, a in sorted(ctx["adj"].items()):
            rq, sid = k.split("|")
            if sid != spec["subject"]:
                continue
            ph, key = rq.split(":", 1)
            rows.append({"g5_adjudication_ref": k, "category": a["category"], "side": a["side"],
                         "in_candidate_population": (ph, key) in in_pop})  # fmt: skip
        out[defect] = {
            "g5_adjudications_for_subject": len(rows),
            "by_category": dict(Counter(r["category"] for r in rows)),
            "inside_population": sum(r["in_candidate_population"] for r in rows),
            "outside_population": [r["g5_adjudication_ref"] for r in rows if not r["in_candidate_population"]],
            "rows": rows,
        }
    return out


def manifest(found: dict[str, Any], recon: dict[str, Any], base_fp: dict[str, str]) -> dict[str, Any]:
    cands = sorted(found["candidates"], key=lambda r: (r["defect"], r["prompt_key"]))
    ctrls = sorted(found["controls"], key=lambda r: (r["defect"], r["control_kind"], r["prompt_key"]))
    counts = {
        dfc: {
            "candidates": sum(1 for x in cands if x["defect"] == dfc),
            "regex_retrieved": sum(1 for x in cands if x["defect"] == dfc and x["evidence_markers"]),
            "g5_arm_only": sum(1 for x in cands if x["defect"] == dfc and not x["evidence_markers"]),
            "g5_reported_candidates": spec["g5_reported_candidates"],
            "reproduces_g5": sum(1 for x in cands if x["defect"] == dfc and x["evidence_markers"])
            == spec["g5_reported_candidates"],
            "hard_counterexamples": sum(1 for x in cands if x["defect"] == dfc and x["triage"]["hard_counterexample"]),
            "with_g5_adjudication": sum(1 for x in cands if x["defect"] == dfc and x["g5"]["g5_adjudication"]),
            "in_g5_review": sum(1 for x in cands if x["defect"] == dfc and x["g5"]["in_g5_review"]),
            "flags": dict(sorted(Counter(f for x in cands if x["defect"] == dfc for f in x["triage"]["flags"]).items())),
            "marker_classes": dict(
                sorted(Counter(m for x in cands if x["defect"] == dfc for m in x["marker_classes"]).items())
            ),
            "controls": dict(Counter(k["control_kind"] for k in ctrls if k["defect"] == dfc)),
        }
        for dfc, spec in c.DEFECTS.items()
    }
    body = {
        "schema": "c064-g51r-candidate-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "taxonomy_version": c.TAXONOMY_VERSION,
        "taxonomy_sha256": c.TAXONOMY_SHA256,
        "baseline_subject_set_fingerprints": base_fp,
        "rules": {**RULES, "G5_ARM": G5_ARM},
        "en_opaque_formulas": list(EN_OPAQUE_FORMULAS),
        "tea_context_regex": TEA_CONTEXT,
        "counts": counts,
        "g5_reconciliation": recon,
        "candidates": cands,
        "controls": ctrls,
    }
    return {**body, "manifest_fingerprint": c.fp(body)}


def freeze(doc: dict[str, Any]) -> dict[str, Any]:
    """Write the restricted candidate manifest once; an identical re-run is a no-op, a different one is refused."""
    path = c.RESTRICTED / "candidate_manifest.json"
    if path.exists():
        old = c.read_json(path)
        if old["manifest_fingerprint"] != doc["manifest_fingerprint"]:
            raise FileExistsError("candidate manifest is frozen with a different fingerprint; refusing replacement")
        return {"status": "already_frozen", "manifest_fingerprint": old["manifest_fingerprint"]}
    c.write_json(path, {**doc, "frozen_at": c.utc_now()})
    return {"status": "frozen", "manifest_fingerprint": doc["manifest_fingerprint"]}


def sanitized(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Candidate rows without prompt keys, text or marker tokens (opaque IDs, classes and flags only)."""
    return [
        {
            "candidate_id": x["candidate_id"],
            "defect": x["defect"],
            "corpus": x["corpus"],
            "opaque_prompt": c.opaque(x["prompt_key"]),
            "subject_under_investigation": x["subject_under_investigation"],
            "rule": f"{x['rule_id']}@{x['rule_version']}",
            "existing_status": x["existing_status"],
            "existing_subject_count": len(x["existing_subjects"]),
            "canonical_items": x["canonical_items"],
            "training_events": x["training_events"],
            "marker_classes": x["marker_classes"],
            "triage_flags": x["triage"]["flags"],
            "hard_counterexample": x["triage"]["hard_counterexample"],
            "in_g5_review": x["g5"]["in_g5_review"],
            "g5_adjudication": x["g5"]["g5_adjudication"],
            "candidate_fingerprint": x["candidate_fingerprint"],
        }
        for x in doc["candidates"]
    ]


def scope_extension(d: Data, texts: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Counts only: prompts lacking the subject that a spaCy-sm morphological reading flags but the G5 rule does not
    retrieve (lexical 3sg -s verbs, curly-apostrophe contractions; Spanish 2sg verb forms without an explicit tú
    marker). Documented as a separate potential defect population; NOT part of the G5.1-R remediation scope."""
    try:
        import spacy
    except ImportError:  # pragma: no cover - environment dependent
        return {"status": "spacy_unavailable"}
    out: dict[str, Any] = {"status": "computed", "tool": f"spaCy {getattr(spacy, '__version__', '?')}", "scope": "outside G5.1-R"}
    specs = {"D1": ("en_core_web_sm", "A2"), "D2": ("es_core_news_sm", "A1")}
    for defect, (model, ph) in specs.items():
        try:
            nlp = spacy.load(model, disable=["ner", "parser", "lemmatizer"])
        except OSError:  # pragma: no cover
            out[defect] = {"status": f"{model} unavailable"}
            continue
        subj = c.DEFECTS[defect]["subject"]
        ann = d.ann[ph]
        keys = [k for k in sorted(ann.subjects) if subj not in ann.subjects[k] and not markers(defect, texts[ph][k])]
        hits: Counter[str] = Counter()
        flagged = 0
        for doc in nlp.pipe(texts[ph][k] for k in keys):
            kinds = set()
            for t in doc:
                morph = t.morph.to_dict()
                if defect == "D1":
                    if t.tag_ == "VBZ":
                        kinds.add("vbz_3sg_present")
                    if "’" in t.text and t.lower_ in ("’s", "’re", "’m"):
                        kinds.add("curly_apostrophe_contraction")
                elif morph.get("Person") == "2" and morph.get("Number") == "Sing" and t.pos_ in ("VERB", "AUX"):
                    kinds.add("verb_2sg")
            if kinds:
                flagged += 1
                hits.update(kinds)
        out[defect] = {"model": model, "prompts_without_subject_and_without_rule_match": len(keys),
                       "flagged_prompts": flagged, "by_kind": dict(sorted(hits.items())), "key_hash": c.fp(keys)}  # fmt: skip
    return out
