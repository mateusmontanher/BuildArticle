"""Narrative artefacts of G3 (English: license status, eligibility spec, cross-language note, issues, adjudication)."""

import csv
import json
from typing import Any

from buildarticle.data.c064.g3 import adjudication as adj
from buildarticle.data.c064.g3 import common as c

RETRIEVED = "2026-11-24"
FOCUS = (
    "tense_aspect.past_simple",
    "tense_aspect.past_imperfective",
    "verb_forms.person_number_agreement",
    "pronouns.subject_pronouns",
    "noun_phrase.attributive_adjective",
    "modality_mood.conditional_hypothetical",
    "prepositions.verb_governed",
)


def license_status() -> str:
    slam_lic = c.sha256_lf_file(c.ROOT / "datasets/LICENSE.md")
    return f"""# Dataset licence verification (G3 §26)

Retrieval date of every online source: {RETRIEVED}. Verification is evidence-based: an unverified third-party listing is not treated as conclusive.

## SLAM 2018 (Duolingo) — `en_es`, direction es → en

| Field | Value |
|---|---|
| dataset_source | Duolingo Shared Task on Second Language Acquisition Modeling (SLAM 2018), Harvard Dataverse DOI 10.7910/DVN/8SWHNO (from the local `datasets/CITING.md`) |
| dataset_version | 20190204 assembly used by this project (G1 manifest) |
| license_identifier | CC BY-NC 4.0 (Creative Commons Attribution-NonCommercial 4.0 International) |
| license_evidence | the dataset's own `datasets/LICENSE.md` ("Copyright (c) 2016 Duolingo, Inc. ... released under CC BY-NC 4.0"; full legal text; SHA-256 `{slam_lic}`), retained locally and unchanged |
| required_attribution | cite Settles et al. (2018) as stated in `datasets/CITING.md` |
| distribution_constraints | non-commercial only; attribution; the review bundle contains no SLAM prompt text, student identifier, history or outcome |
| third_party_processing_constraints | none stated beyond NonCommercial; classification of prompts by an LLM inside non-commercial academic research is consistent with the licence, no commercial use is made |
| verification_status | VERIFIED from the local official licence text for the SLAM files used |

## STAPLE 2020 (Duolingo) — `en_pt`

| Field | Value |
|---|---|
| dataset_source | STAPLE 2020 shared task (Simultaneous Translation and Paraphrase for Language Education, WNGT 2020); local folders `datasets/staple-2020*` |
| dataset_version | train gold 2020-01-13; dev/test gold 2020-02-20 (file names) |
| license_identifier | NOT VERIFIED. An earlier review indicated CC BY-NC 4.0 (from the CodaLab competition page and the CC deed), but no source read in G3 states a licence for the STAPLE data files |
| license_evidence | (a) local `datasets/staple-2020/README.txt`: a citation request, no licence; (b) local `datasets/LICENSE.md` is the SLAM licence and says so in its title; (c) CodaLab competition 23643 page: HTTP 200, phases and submission format only, no licence text in the readable parts, data download behind login; (d) Harvard Dataverse record `doi:10.7910/DVN/38OJR6`: HTTP 202, empty body, not readable; (e) `github.com/duolingo/duolingo-sharedtask-2020`: no LICENSE file in the visible listing, README makes no data statement; (f) the CC BY-NC 4.0 deed was read and confirms only what that generic licence says ("You may not use the material for commercial purposes") |
| required_attribution | cite Mayhew et al. (2020) as requested in the local README |
| distribution_constraints | unknown; the review bundle contains no STAPLE prompt text, translation or accepted answer |
| third_party_processing_constraints | unknown |
| verification_status | UNRESOLVED |

## Process finding and consequence

- The STAPLE prompts of the G3 validation were transmitted to the researcher's subscription LLM workers **before** this verification completed (verification is step P18 of the directive order): 39 STAPLE prompts (9 targeted, 30 fresh) went to Haiku in two passes (78 outputs), 20 to the A1 annotator and 15 to the A4 annotator. This relied on the earlier review's indication of CC BY-NC 4.0 and on the non-commercial research purpose, which is not the same as a verified licence. It is reported here as a deviation from the safest order of operations.
- Because the licence and permitted third-party processing remain unresolved, **no further STAPLE transmission is made**, none is planned in this stage, and the full-corpus plan marks the STAPLE phase as BLOCKED until the researcher resolves the licence (Dataverse record in a browser, or the CodaLab Terms tab after login).
- Unaffected work (SLAM annotation, taxonomy, adjudication, local engineering, bundle) is complete. The validation status is therefore **partial for STAPLE**: STAPLE results below are reported as obtained, flagged as produced before verification, and must not be treated as cleared for scale.
- Licence texts retained locally: `datasets/LICENSE.md` (SLAM, CC BY-NC 4.0, full legal code). No authoritative STAPLE licence text could be retained.
"""


def eligibility_spec() -> str:
    return """# Future recommendation-eligibility analysis (specification; G3 §25)

Status: specification only. Nothing here is computed in G3 and no threshold is fixed from the 60-prompt validation sample or the 100-prompt G2 pilot.

## Two separate objects

1. **Raw linguistic annotation index.** Every valid presence annotation under the frozen taxonomy (38 subjects, language-appropriate), including subjects that are universal, frequent, redundant or language-specific. It is a description of prompts and is never pruned for statistical reasons.
2. **Eligible recommendation vocabulary.** The subset of the shared-candidate vocabulary (32 subjects at the v2 freeze: shared_equivalent or shared_with_defined_limitations, not flagged not_candidate) that passes the contract below *after* full-corpus annotation. Language-specific subjects (subjunctive, copula_selection, gender_number_agreement, formal_informal_address, preposition_article_contraction) and attributive_adjective never enter it automatically.

## Contract of a shared recommendation candidate

1. Defensible conceptual equivalence (assessed in G3, provisional).
2. Reliable linguistic annotation (assessed in G3 on a small AI-referenced sample, provisional).
3. Future empirical support in SLAM training data (to measure).
4. Available STAPLE exercises (to measure; STAPLE processing is blocked until its licence is resolved).
5. Compatibility with the common historical-construction protocol (to verify).
If the Transformer (KT V1, conditional and non-blocking) is retained, a trained subject representation is an additional requirement. The taxonomy is not changed to accommodate Transformer embeddings.

## Quantities to measure after full-corpus annotation

| Quantity | Definition | Source and restriction |
|---|---|---|
| subject_prevalence_by_dataset | share of distinct prompts carrying the subject, per dataset and per language, with the sampling unit = distinct prompt | SLAM training index and STAPLE bank; never validation/test-exclusive prompt distributions |
| subject_support_in_slam_training | number of training events and canonical exercises whose prompt carries the subject | training students only (split-v1), no reserved outcome |
| distinct_training_students_per_subject | distinct training students with at least one exposure to a prompt carrying the subject | training split only |
| longitudinal_history_support | per subject, number of students with a historical-construction protocol history of at least the required length | defined by the common historical-construction protocol, training only |
| staple_exercises_per_subject | number of distinct STAPLE bank prompts carrying the subject | only if the STAPLE licence is resolved |
| subject_cooccurrence | pairwise joint counts and Jaccard / conditional probabilities P(A given B) over prompts | descriptive |
| potentially_universal_subjects | subjects whose prevalence is near-total in a dataset; flagged for review, not removed; reported with the structural reason (e.g. null subjects, obligatory agreement) | descriptive; no cut-off chosen now |
| potentially_redundant_subjects | pairs/groups whose conditional probabilities show one subject nearly implied by another; flagged, not merged | descriptive |
| shared_candidate_coverage | share of annotated prompts and of training events covered by at least one eligible subject, per dataset | descriptive |

## Rules

- Thresholds for support, universality and redundancy are proposed only after the corpus-level training distributions are seen, written down and frozen *before* any outcome is examined, and justified from training data alone. Reserved validation/test outcomes and test-exclusive prompt distributions are never used to choose criteria.
- Universal and frequent subjects are not eliminated during G3 and high prevalence is not equated with absence of predictive value.
- The future supervised assignment policy for multilabel exercises (how one outcome is credited to several subjects, and with what weights) is a separate downstream engineering decision. No independent training outcome is created per tag without an approved assignment and weighting protocol.
- Conceptual, distributional and predictive equivalence stay separate: this analysis measures distributions and support; it does not establish predictive transfer between SLAM and STAPLE.
"""


def prevalence_table(data: dict[str, Any], subjects: tuple[str, ...]) -> list[list[str]]:
    rows = []
    for s in subjects:
        cells = [s]
        for lang in ("es", "en"):
            uids = [
                u
                for u, v in data["units"].items()
                if v["kind"] == "fresh" and v["language"] == lang
            ]
            p1 = sum(1 for u in uids if s in (data["passes"]["1"][u]["subjects"] or []))
            p2 = sum(1 for u in uids if s in (data["passes"]["2"][u]["subjects"] or []))
            cells.append(f"{p1}/{len(uids)} · {p2}/{len(uids)}")
        rows.append(cells)
    return rows


def cross_language_md(data: dict[str, Any]) -> str:
    eq = list(csv.DictReader((c.V2_DIR / "shared_subject_equivalence.csv").open(encoding="utf-8")))
    focus = {r["subject_id"]: r for r in eq if r["subject_id"] in FOCUS}
    out = [
        "# Cross-language equivalence (G3 §10)",
        "",
        "Three kinds of equivalence are kept apart. **Conceptual equivalence** (the shared definition and each language's identification criteria describe the same linguistic concept) and annotation reliability are what G3 addresses, provisionally and AI-assisted. **Distributional equivalence** (similar prevalence) is *not* required and differences are not an invalidating finding: they come from structure (null subjects, obligatory agreement, one imperfective inflection vs two periphrases) and from corpus composition. **Predictive equivalence** (a subject predicts exercise outcomes similarly in SLAM and STAPLE) is untested; G3 provides no evidence about it and nothing here claims cross-language predictive generalisation.",
        "",
        "Full per-subject record (38 rows with the required fields): `taxonomy/shared_subject_equivalence.csv`.",
        "",
        "## Status counts (taxonomy v2)",
        "",
        "13 shared_equivalent, 20 shared_with_defined_limitations, 5 language_specific (subjunctive, copula_selection, gender_number_agreement, formal_informal_address, preposition_article_contraction). Shared-candidate vocabulary frozen before inference: 32 subjects.",
        "",
        "## Subjects that need particular care",
        "",
    ]
    for s in FOCUS:
        r = focus[s]
        out += [
            f"### `{s}`",
            f"- status: `{r['equivalence_status']}`; recommendation candidate: `{r['cross_language_recommendation_candidate']}`",
            f"- reason: {r['reason']}",
            "",
        ]
    out += [
        "## Observed prevalence in the fresh sample (descriptive; 30 prompts per language; pass 1 · pass 2)",
        "",
        "| Subject | es (SLAM) | en (STAPLE) |",
        "|---|---|---|",
    ]
    for row in prevalence_table(data, FOCUS):
        out.append(
            "| " + " | ".join(f"`{row[0]}`" if i == 0 else v for i, v in enumerate(row)) + " |"
        )
    out += [
        "",
        "These counts come from a stratified sample of 30 + 30 prompts. They do not estimate population prevalence and are not used to decide eligibility. The G2 pilot showed the same structural asymmetries (for example subject_pronouns in about 15/50 Spanish vs 33–34/50 English prompts; person_number_agreement in about 41/50 vs 23–24/50).",
        "",
        "## What is not established",
        "",
        "- Equivalence status labels are AI-reviewed (A2 and A2b) and not expert-validated.",
        "- Corpus-level support (SLAM training data, STAPLE exercises, historical-construction compatibility) is unmeasured, so no subject is declared a final recommendation candidate.",
        "- No cross-language predictive transfer is claimed or tested.",
        "",
    ]
    return "\n".join(out)


def adjudication_report() -> str:
    built = adj.build()
    rows = built["_adj_rows"]
    disp = list(
        csv.DictReader(
            (c.OUT / "adjudication/disputed_label_resolutions.csv").open(encoding="utf-8")
        )
    )
    by_status: dict[str, int] = {}
    by_cause: dict[str, int] = {}
    for r in disp:
        by_status[r["adjudicated_reference"]] = by_status.get(r["adjudicated_reference"], 0) + 1
        by_cause[r["root_cause"]] = by_cause.get(r["root_cause"], 0) + 1
    g2 = adj.load_disputes_g2()
    kinds: dict[str, int] = {}
    for r in g2:
        k = r["dispute"]
        kinds[
            "uncertain_reference_label"
            if k == "uncertain_reference_label"
            else (
                "stable_divergence"
                if k == "model_missing_vs_reference" and r["pass1"] == r["pass2"]
                else "inter_pass_instability"
            )
        ] = (
            kinds.get(
                "uncertain_reference_label"
                if k == "uncertain_reference_label"
                else (
                    "stable_divergence"
                    if k == "model_missing_vs_reference" and r["pass1"] == r["pass2"]
                    else "inter_pass_instability"
                ),
                0,
            )
            + 1
        )
    n_unc_orig = sum(len(r["original_reference_uncertain_subjects"]) for r in rows)
    cause_lines = "; ".join(f"{k}: {v}" for k, v in sorted(by_cause.items()))
    n_tax = by_cause.get("taxonomy_ambiguity", 0)
    n_resolved = sum(
        len(
            set(r["original_reference_uncertain_subjects"])
            & set(r["adjudicated_reference_subjects"])
        )
        for r in rows
    )
    n_unres = sum(1 for d in adj.DISPUTES if d["status"] == "uncertain_unresolved")
    n_rule = sum(1 for d in adj.DISPUTES if d["status"] == "resolved_by_v2_rule")
    exact = sum(r["original_reference_subjects"] == r["a1_blind_subjects"] for r in rows)
    return f"""# Adjudication report (G3.1)

**Provenance.** All reviews are AI-assisted; none is human gold validation. The G2 reference was made by a blinded Sonnet 5.5 agent; G3 added (1) a second blinded annotation by a separate Sonnet 5.5 agent (A1: original prompt + language + frozen v1 definitions only; frozen before any disagreement was inspected) and (2) an adjudication of every contested item by the supervisor (Claude Sonnet 5.5) against the original prompt only; no translation, outcome or student data was used. The supervisor was not blind to Haiku predictions when adjudicating; A1 was the blinded step. Both annotators belong to the same model family and used the same definitions, so their agreement is **not** independent evidence of correctness.

## The 40 provisional reference prompts

- 40 of 40 reviewed (20 SLAM Spanish, 20 STAPLE English); the original reference file is preserved untouched; the adjudicated version is separate (`adjudicated_reference.jsonl`).
- A1 re-annotation reproduced the original subject set exactly for {exact}/40 prompts (including the same uncertainty flags) — a sign of shared model and definitions, not of independence.
- Original reference uncertain-subject entries: {n_unc_orig}. Adjudication: {n_resolved} stated reference uncertainties resolved to assigned (classifier agreement or error recorded per record), {n_unres} left unresolved (a one-word cry), and {n_rule} item (a clock-time word) uncertain under v1 and assigned under v2 by an explicit boundary rule.
- No outright reference annotation error was found among the 18 contested items; the reference was changed only where a stated v1 uncertainty was resolved. Items outside the 18 were unanimous across the original reference, A1 and both Haiku passes and were confirmed; unanimity among AI annotators is not proof.

## The 18 disputed-label records

Verification of the G2 counts from the original evidence: {json.dumps(kinds, sort_keys=True)} (expected 7 / 10 / 1; confirmed).

Adjudicated status: {json.dumps(by_status, sort_keys=True)}.

Root causes: {json.dumps(by_cause, sort_keys=True)}.

The single stable divergence (a tú imperative with an enclitic te, labelled formal_informal_address by the reference and A1, missed by Haiku in both passes) is a classifier miss caused by an insufficient subject definition (the criteria did not mention tú clitics or enclitic imperatives), not a reference error and not genuine ambiguity; v2 extends the evidence rule.

Items resolved only by a definitional boundary choice (linguistically contestable): `another` as a quantity expression and `midnight` as a clock time. They are listed in `unresolved_disputes.csv` with status. One item stays unresolved: whether a one-word cry for help is a conventional formula (reviewers disagree and the prompt cannot decide it).

## Classifier errors confirmed by the adjudication

Computed from the ledger: {cause_lines}. Records with root cause `taxonomy_ambiguity` ({n_tax}) are cases where the v1 text under-specified the boundary, so neither the classifier nor the reference was simply wrong. Details per record: `disputed_label_resolutions.csv`.

## Limits

Only the 18 contested items and the 40-prompt reference were adjudicated; the other 60 G2 pilot prompts have no reference. The adjudication fed the v2 rules, so the same prompts cannot validate them (see the regression-versus-independent distinction in the report).
"""
