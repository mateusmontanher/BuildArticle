"""Agent A — deterministic reproduction of the G5.1-R residual (scope-extension) populations.

The rule is G5.1-R's ``discovery.scope_extension`` made row-level: among VALIDATED primary prompts of the defect's
corpus whose effective annotation lacks the investigated subject AND that the G5.1-R retrieval regex does not match,
flag the prompts where spaCy-sm (same models and pipeline settings) reads

* D1 / STAPLE en: a token tagged ``VBZ`` (lexical third-person singular present) or a curly-apostrophe contraction;
* D2 / SLAM es: a VERB/AUX token with ``Person=2|Number=Sing`` (second-person verb form without an explicit tú marker).

Heuristic membership is retrieval only: it never assigns a subject. The population is computed on the pre-G5.1-R
snapshot (to reproduce G5.1-R's recorded key hash and counts) and on the current production state (the population
G5.1-R.1 actually reviews).
"""

from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g51r import discovery as g51r_dv
from buildarticle.data.c064.g51r1 import common as c

SPACY_MODELS = {"D1": ("en_core_web_sm", "A2"), "D2": ("es_core_news_sm", "A1")}
RULE = {
    "rule_id": "g51r1-residual-spacy-morph",
    "rule_version": "v1",
    "source": "g51r.discovery.scope_extension (identical population definition, models and pipeline settings)",
    "D1": "STAPLE en prompts lacking verb_forms.person_number_agreement, no G5.1-R D1 regex match, >=1 token with "
    "tag VBZ or a curly-apostrophe 's/'re/'m contraction",
    "D2": "SLAM es prompts lacking pronouns.formal_informal_address, no G5.1-R D2 regex match, >=1 VERB/AUX token "
    "with Person=2 and Number=Sing",
}


def annotations(store: Path, phase: str) -> access.Annotations:
    with access.connect_ro(store) as cx:
        return access.effective_annotations(phase, cx)


def flags(defect: str, doc: Any) -> list[dict[str, Any]]:
    out = []
    for t in doc:
        morph = t.morph.to_dict()
        kind = None
        if defect == "D1":
            if t.tag_ == "VBZ":
                kind = "vbz_3sg_present"
            elif "’" in t.text and t.lower_ in ("’s", "’re", "’m"):
                kind = "curly_apostrophe_contraction"
        elif morph.get("Person") == "2" and morph.get("Number") == "Sing" and t.pos_ in ("VERB", "AUX"):
            kind = "verb_2sg"
        if kind:
            out.append({"kind": kind, "text": t.text, "start": t.idx, "end": t.idx + len(t.text), "tag": t.tag_,
                        "pos": t.pos_, "morph": str(t.morph)})  # fmt: skip
    return out


def residual(store: Path, texts: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """Row-level residual population for both defects on ``store`` (RESTRICTED: keys, text spans)."""
    import spacy

    out: dict[str, Any] = {"tool": f"spaCy {getattr(spacy, '__version__', '?')}"}
    for defect, (model, ph) in SPACY_MODELS.items():
        nlp = spacy.load(model, disable=["ner", "parser", "lemmatizer"])
        subj = c.DEFECTS[defect]["subject"]
        ann = annotations(store, ph)
        tx = texts[ph] if texts else access.prompt_texts(ph, set(ann.subjects))
        keys = [k for k in sorted(ann.subjects) if subj not in ann.subjects[k] and not g51r_dv.markers(defect, tx[k])]
        rows = []
        for k, doc in zip(keys, nlp.pipe(tx[k] for k in keys), strict=True):
            f = flags(defect, doc)
            if f:
                rows.append({"defect": defect, "corpus": c.CORPUS[ph], "phase": ph, "prompt_key": k,
                             "subject_under_investigation": subj, "existing_status": ann.status[k],
                             "existing_subjects": sorted(ann.subjects[k]), "flags": f,
                             "flag_kinds": sorted({x["kind"] for x in f})})  # fmt: skip
        out[defect] = {"model": model, "model_version": nlp.meta.get("version"), "pool": len(keys),
                       "pool_key_hash": c.fp(keys), "rows": rows}  # fmt: skip
    return out


def manifest(
    pre: dict[str, Any], post: dict[str, Any], state: dict[str, Any], g51r_corrected: set[tuple[str, str]]
) -> dict[str, Any]:
    """Frozen Group-A candidate manifest (current production state) + reproduction against G5.1-R.
    ``g51r_corrected``: (phase, prompt_key) of every G5.1-R correction, to explain prompts that left the population."""
    cands = []
    for defect in c.DEFECTS:
        for r in post[defect]["rows"]:
            rec = {**r, "candidate_id": "a51r1-" + c.h("c064-g51r1-candidate", defect, r["prompt_key"])[:16],
                   "rule_id": RULE["rule_id"], "rule_version": RULE["rule_version"]}  # fmt: skip
            rec["candidate_fingerprint"] = c.fp(rec)
            cands.append(rec)
    pre_keys = {d: {r["prompt_key"] for r in pre[d]["rows"]} for d in c.DEFECTS}
    post_keys = {d: {r["prompt_key"] for r in post[d]["rows"]} for d in c.DEFECTS}
    repro = {
        d: {
            "reported_by_g51r": c.G51R_REPORTED_RESIDUAL[d],
            "pre_g51r_state_flagged": len(pre_keys[d]),
            "pre_g51r_pool_key_hash_matches_g51r": pre[d]["pool_key_hash"] == c.G51R_SCOPE_KEY_HASH[d],
            "current_state_flagged": len(post_keys[d]),
            "dropped_since_g51r": len(pre_keys[d] - post_keys[d]),
            "dropped_explained_by_g51r_correction": sum(
                1 for k in pre_keys[d] - post_keys[d] if (c.DEFECTS[d]["phase"], k) in g51r_corrected),
            "added_since_g51r": len(post_keys[d] - pre_keys[d]),
            "reproduces_reported_count": len(post_keys[d]) == c.G51R_REPORTED_RESIDUAL[d],
            "by_kind": {k: sum(1 for r in post[d]["rows"] if k in r["flag_kinds"])
                        for k in sorted({k for r in post[d]["rows"] for k in r["flag_kinds"]})},
        }
        for d in c.DEFECTS
    }  # fmt: skip
    body = {
        "schema": "c064-g51r1-candidate-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "taxonomy_version": c.TAXONOMY_VERSION,
        "taxonomy_sha256": c.TAXONOMY_SHA256,
        "rule": RULE,
        "tool": post["tool"],
        "models": {d: {"model": post[d]["model"], "version": post[d]["model_version"]} for d in c.DEFECTS},
        "annotation_state": state,
        "reproduction": repro,
        "candidates": sorted(cands, key=lambda x: (x["defect"], x["prompt_key"])),
    }
    return {**body, "manifest_fingerprint": c.fp(body)}


def sanitized(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"candidate_id": x["candidate_id"], "defect": x["defect"], "corpus": x["corpus"],
         "opaque_prompt": c.opaque(x["prompt_key"]), "subject_under_investigation": x["subject_under_investigation"],
         "flag_kinds": x["flag_kinds"], "flagged_tokens": len(x["flags"]), "existing_status": x["existing_status"],
         "existing_subject_count": len(x["existing_subjects"]), "candidate_fingerprint": x["candidate_fingerprint"]}
        for x in doc["candidates"]
    ]  # fmt: skip
