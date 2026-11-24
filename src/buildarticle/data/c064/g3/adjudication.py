"""G3.1 adjudication ledger: provisional reference review, the 18 disputed-label records and the GNA review.

Provenance (stated in every output): the G2 reference was produced by a blinded Sonnet 5.5 agent (A4, G2). G3 adds a
second blinded AI annotation (A1, same model family and same definitions) and a supervisor adjudication of every
contested item against the original prompt only (no translation, outcome or student data). All of it is AI-assisted;
none is human gold. The supervisor was not blind to Haiku predictions when adjudicating disagreements (the A1
re-annotation, frozen before any disagreement was inspected, is the blinded step).
"""

import csv
import io
import json
from typing import Any

from buildarticle.data.c064.g3 import blind
from buildarticle.data.c064.g3 import common as c

REVIEWER = "supervisor adjudicator (Claude Sonnet 5.5 via Claude Code); AI-assisted, not human gold"
ORIGINAL_REVIEWER = (
    "G2 blinded reference annotator (native Agent subagent, Sonnet 5.5, self-reported)"
)
A1_REVIEWER = "A1 blinded re-annotator (native Agent subagent, Sonnet 5.5, self-reported)"
METHOD = (
    "A1 blinded re-annotation frozen before inspecting disagreements; supervisor adjudication of every contested item "
    "against the original prompt and the frozen v1 definitions; AI-assisted, not human gold validation"
)

ROOT_CAUSES = (
    "reference_annotation_error",
    "classifier_false_positive",
    "classifier_false_negative",
    "taxonomy_ambiguity",
    "legitimate_linguistic_ambiguity",
    "reference_uncertainty_resolved",
    "unresolved_disagreement",
)

# fmt: off
# dispute rows follow data/processed/m1_1_c064_g2/analysis/disputed_labels.csv order (D01..D18).
# status: confirmed_assigned | confirmed_not_assigned | uncertain_unresolved | resolved_by_v2_rule
DISPUTES: list[dict[str, Any]] = [
    dict(pilot_id="PL008", subject="pronouns.reflexive_constructions", status="confirmed_assigned",
         evidence="",
         root_cause="reference_uncertainty_resolved", resolution="",
         tax=False, clf=False, follow=False),
    dict(pilot_id="PL027", subject="noun_phrase.gender_number_agreement", status="confirmed_not_assigned",
         evidence="",
         root_cause="classifier_false_positive", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL034", subject="pronouns.formal_informal_address", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL038", subject="lexical_phraseology.formulaic_expressions", status="uncertain_unresolved",
         evidence="",
         root_cause="legitimate_linguistic_ambiguity", resolution="",
         tax=False, clf=False, follow=False),
    dict(pilot_id="PL038", subject="modality_mood.imperative", status="confirmed_not_assigned",
         evidence="",
         root_cause="classifier_false_positive", resolution="",
         tax=False, clf=False, follow=True),
    dict(pilot_id="PL040", subject="noun_phrase.gender_number_agreement", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL046", subject="noun_phrase.gender_number_agreement", status="confirmed_not_assigned",
         evidence="",
         root_cause="classifier_false_positive", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL052", subject="prepositions.place_time_direction", status="confirmed_assigned",
         evidence="",
         root_cause="reference_uncertainty_resolved", resolution="",
         tax=True, clf=False, follow=False),
    dict(pilot_id="PL054", subject="lexical_phraseology.numbers_dates_time", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL056", subject="noun_phrase.plural_formation", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=False, clf=False, follow=True),
    dict(pilot_id="PL056", subject="prepositions.verb_governed", status="confirmed_assigned",
         evidence="",
         root_cause="taxonomy_ambiguity", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL069", subject="determiners.quantity_expressions", status="confirmed_not_assigned",
         evidence="",
         root_cause="taxonomy_ambiguity", resolution="",
         tax=True, clf=False, follow=True),
    dict(pilot_id="PL071", subject="noun_phrase.plural_formation", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=False, clf=False, follow=True),
    dict(pilot_id="PL073", subject="lexical_phraseology.numbers_dates_time", status="resolved_by_v2_rule",
         evidence="",
         root_cause="taxonomy_ambiguity", resolution="",
         tax=True, clf=False, follow=True),
    dict(pilot_id="PL074", subject="determiners.quantity_expressions", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=True, clf=False, follow=True),
    dict(pilot_id="PL074", subject="lexical_phraseology.numbers_dates_time", status="confirmed_not_assigned",
         evidence="",
         root_cause="classifier_false_positive", resolution="",
         tax=True, clf=False, follow=True),
    dict(pilot_id="PL075", subject="lexical_phraseology.numbers_dates_time", status="confirmed_assigned",
         evidence="",
         root_cause="classifier_false_negative", resolution="",
         tax=True, clf=True, follow=True),
    dict(pilot_id="PL084", subject="prepositions.place_time_direction", status="confirmed_assigned",
         evidence="",
         root_cause="reference_uncertainty_resolved", resolution="",
         tax=True, clf=False, follow=False),
]


# Corpus-text-free statement of the linguistic rule applied to each dispute (safe for the review bundle).
RULE_APPLIED: list[str] = [
    "Pronominal/dative-of-interest se co-referent with the subject is a reflexive-type clitic; v1 lists pronominal se and excludes only passive and impersonal se.",
    "Gender/number concord needs a modifier whose own form overtly marks gender or number; an invariable singular adjective and an adverb do not.",
    "A tú imperative with an enclitic te is an overt informal address form; the formal counterpart would need overt usted evidence.",
    "A one-word conventional cry is not clearly a social formula; reviewers disagree and the prompt cannot decide it: left unresolved.",
    "A one-word fragment that is most plausibly a noun/interjection does not receive the imperative label (global rule: do not assign a label that depends on a contested reading).",
    "Predicate-adjective concord with an overt pronoun controller counts as gender/number agreement (v1 counts predicate concord).",
    "Gender/number concord needs overt marking: a singular possessive mi/tu/su is invariable and shows no concord.",
    "A locative in + a geographic domain is a preposition of place even inside a superlative phrase; among as group membership is not spatial.",
    "A partitive 'one of' is the cardinal numeral; the v1 exclusion covers only the substitute pronoun one.",
    "An unambiguous plural noun in -s is a plural-formation case.",
    "The shared concept of verb-governed prepositions names nouns; a preposition selected by a noun without spatial or temporal meaning counts.",
    "another/other/otro mark addition or contrast, not an amount: not a quantity expression (definitional boundary choice).",
    "An unambiguous plural noun in -s is a plural-formation case.",
    "noon/midnight name exact clock times (definitional boundary rule adopted in v2; uncertain under v1).",
    "every/each + a noun is a distributive quantifier and is listed in v1.",
    "A weekday in a recurrence is not a dated expression; v1 allows weekday names only inside a dated expression.",
    "A partitive 'one of' is the cardinal numeral; the v1 exclusion covers only the substitute pronoun one.",
    "from with an origin/motion verb is spatial (origin) and from is listed in the v1 criteria.",
]

# Adjudicated GNA (v2 overt-marking rule) for the 50 SLAM G2 pilot prompts: (decision, evidence, reason)
# Y = assigned, N = not assigned, U = uncertain.
GNA_ADJUDICATION: dict[str, tuple[str, str, str]] = {
    "PL001": ("Y", "", "demonstrative esta marks feminine singular"),
    "PL002": ("N", "", "articles only"),
    "PL003": ("N", "", "articles only"),
    "PL004": ("N", "", "no modifier"),
    "PL005": ("N", "", "articles only"),
    "PL006": ("Y", "", "demonstrative ese marks masculine singular"),
    "PL007": ("N", "", "mi is invariable in the singular"),
    "PL008": ("N", "", "no modifier"),
    "PL009": ("N", "", "articles only"),
    "PL010": ("N", "", "articles only"),
    "PL011": ("N", "", "articles and invariable numeral cuatro"),
    "PL012": ("Y", "", "demonstrative esta marks feminine singular"),
    "PL013": ("N", "", "articles only"),
    "PL014": ("N", "", "articles only"),
    "PL015": ("Y", "", "possessive mis marks plural"),
    "PL016": ("N", "", "su is invariable in the singular"),
    "PL017": ("N", "", "articles only"),
    "PL018": ("Y", "", "quantifier todos marks masculine plural"),
    "PL019": ("Y", "", "attributive pequeño and predicate possessive mío mark masculine singular"),
    "PL020": ("Y", "", "apocopated masculine buen marks gender (contrast buena)"),
    "PL021": ("Y", "", "possessive tus marks plural"),
    "PL022": ("U", "", "mismo agrees with the referent of the tonic pronoun ti, whose gender is not overt: boundary case"),
    "PL023": ("N", "", "articles only"),
    "PL024": ("N", "", "articles only"),
    "PL025": ("N", "", "no modifier"),
    "PL026": ("Y", "", "quantifier algunos marks masculine plural"),
    "PL027": ("N", "", "grande is invariable in the singular; demasiado is an adverb"),
    "PL028": ("Y", "", "demonstrative, attributive rojo and predicate corto mark masculine singular"),
    "PL029": ("N", "", "no agreeing modifier"),
    "PL030": ("N", "", "articles only"),
    "PL031": ("N", "", "compound-tense participle is part of the verb form"),
    "PL032": ("Y", "", "tus marks plural and rojos agrees in number"),
    "PL033": ("N", "", "articles only"),
    "PL034": ("N", "", "no noun phrase"),
    "PL035": ("N", "", "no noun phrase"),
    "PL036": ("N", "", "articles only"),
    "PL037": ("N", "", "no agreeing modifier"),
    "PL038": ("N", "", "no noun phrase"),
    "PL039": ("N", "", "articles only"),
    "PL040": ("Y", "", "predicate adjective solo agrees with masculine singular subject pronoun"),
    "PL041": ("N", "", "articles only"),
    "PL042": ("N", "", "no modifier"),
    "PL043": ("N", "", "demonstrative pronoun and article: no noun-modifier concord"),
    "PL044": ("N", "", "mi is invariable in the singular"),
    "PL045": ("N", "", "tu is invariable in the singular"),
    "PL046": ("N", "", "mi is invariable in the singular"),
    "PL047": ("N", "", "articles only"),
    "PL048": ("N", "", "doctora is a predicate noun (lexical gender), not modifier concord"),
    "PL049": ("N", "", "no noun phrase"),
    "PL050": ("N", "", "no noun phrase"),
}
# fmt: on


def _load_restricted_evidence() -> None:
    """Restore the corpus-quoting evidence strings from the git-ignored local ledger (absent in a clean clone)."""
    p = c.OUT / "adjudication/restricted_evidence.json"
    if not p.exists():
        return
    store = json.loads(p.read_text(encoding="utf-8"))
    for d, s in zip(DISPUTES, store["disputes"], strict=True):
        d["evidence"], d["resolution"] = s["evidence"], s["resolution"]
    for k, ev in store["gna"].items():
        dec, _, why = GNA_ADJUDICATION[k]
        GNA_ADJUDICATION[k] = (dec, ev, why)


_load_restricted_evidence()

# v1 -> v2 reference migration at the label level
COPULA_V1 = "verb_forms.copula_auxiliary_selection"
COPULA_V2 = "verb_forms.copula_selection"
ADJ_V1 = "noun_phrase.adjective_placement"
ADJ_V2 = "noun_phrase.attributive_adjective"
COPULAR_EVIDENCE_PROMPTS = {
    "PL027",
    "PL040",
}  # copular es/está; every other G2 copula label was auxiliary-only

PASS_FLAGS: dict[str, dict[str, bool]] = {}


def _csv_text(header: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def load_disputes_g2() -> list[dict[str, str]]:
    with (c.G2_OUT / "analysis/disputed_labels.csv").open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def prompts() -> dict[str, dict[str, Any]]:
    return {
        u["pilot_id"]: u for u in c.jl_read(c.G2_PILOT / "sample/pilot_prompts.restricted.jsonl")
    }


def original_reference() -> dict[str, dict[str, Any]]:
    return {
        r["pilot_id"]: r
        for r in c.jl_read(c.G2_PILOT / "reference/blinded_reference_annotations.jsonl")
    }


def adjudicated_decisions() -> dict[str, dict[str, str]]:
    """Per (pilot_id) -> {subject: status} for the subjects touched by a dispute."""
    out: dict[str, dict[str, str]] = {}
    for d in DISPUTES:
        out.setdefault(d["pilot_id"], {})[d["subject"]] = d["status"]
    return out


def build() -> dict[str, Any]:
    """Return all adjudication artefacts as text, plus structured data for the metrics."""
    g2d = load_disputes_g2()
    if len(g2d) != len(DISPUTES):
        raise ValueError("dispute ledger does not match the 18 G2 disputed-label records")
    for row, d in zip(g2d, DISPUTES, strict=True):
        if row["pilot_id"] != d["pilot_id"] or row["subject_id"] != d["subject"]:
            raise ValueError(f"dispute order mismatch at {row['pilot_id']} {row['subject_id']}")
    orig = original_reference()
    a1 = blind.load("a1_blind_v1")
    units = prompts()
    decisions = adjudicated_decisions()
    adj_rows: list[dict[str, Any]] = []
    mig_rows: list[list[Any]] = []
    for pid in sorted(orig):
        o = orig[pid]
        o_subj = {s["subject_id"]: s for s in o["candidate_reference_subjects"]}
        a1_subj = {s["subject_id"]: s for s in a1[pid]["reference_subjects"]}
        original_set = sorted(o_subj)
        assigned = {s for s in o_subj}
        uncertain: set[str] = set()
        confirmed: set[str] = set()
        removed: set[str] = set()
        added: set[str] = set()
        for subj, st in decisions.get(pid, {}).items():
            if st == "confirmed_not_assigned":
                if subj in assigned:
                    removed.add(subj)
                    assigned.discard(subj)
            elif st == "confirmed_assigned":
                assigned.add(subj)
                if subj not in o_subj:
                    added.add(subj)
            elif st in ("uncertain_unresolved", "resolved_by_v2_rule"):
                assigned.discard(subj)
                uncertain.add(subj)
        for subj in assigned:
            confirmed.add(subj)
        evidence = {
            s: sorted(
                {e["text"] for e in o_subj.get(s, {}).get("supporting_evidence", [])}
                | {e["text"] for e in a1_subj.get(s, {}).get("supporting_evidence", [])}
            )
            for s in sorted(assigned | uncertain)
        }
        disputed_here = [f"D{i + 1:02d}" for i, d in enumerate(DISPUTES) if d["pilot_id"] == pid]
        a1_equal = set(a1_subj) == set(o_subj)
        rationale = (
            f"original reference and blinded A1 re-annotation {'agree exactly' if a1_equal else 'differ'}; "
            + (
                f"disputes adjudicated: {', '.join(disputed_here)}"
                if disputed_here
                else "no disputed label; all subjects confirmed"
            )
        )
        adj_rows.append(
            {
                "prompt_key": units[pid]["prompt_key"],
                "pilot_id": pid,
                "language": units[pid]["prompt_language"],
                "original_reference_subjects": original_set,
                "adjudicated_reference_subjects": sorted(assigned),
                "confirmed_subjects": sorted(confirmed),
                "removed_subjects": sorted(removed),
                "added_subjects": sorted(added),
                "uncertain_subjects": sorted(uncertain),
                "original_reference_uncertain_subjects": sorted(
                    s for s, v in o_subj.items() if v["certainty"] == "uncertain"
                ),
                "a1_blind_subjects": sorted(a1_subj),
                "supporting_source_evidence": evidence,
                "decision_rationale": rationale,
                "reviewer_identity": REVIEWER,
                "review_method": METHOD,
                "reference_status": "provisional AI-assisted adjudication under frozen taxonomy c064-shared-es-en-v1; not human gold",
            }
        )
        # v2 migration of this prompt
        v2_set = set()
        notes: list[str] = []
        for s in assigned:
            if s == COPULA_V1:
                if pid in COPULAR_EVIDENCE_PROMPTS:
                    v2_set.add(COPULA_V2)
                    notes.append(f"{COPULA_V1} -> {COPULA_V2} (copular es/está)")
                else:
                    notes.append(f"{COPULA_V1} dropped (auxiliary-only evidence)")
            elif s == ADJ_V1:
                v2_set.add(ADJ_V2)
                notes.append(f"{ADJ_V1} -> {ADJ_V2} (rename)")
            else:
                v2_set.add(s)
        v2_uncertain = set(uncertain)
        for s in list(v2_uncertain):
            if decisions.get(pid, {}).get(s) == "resolved_by_v2_rule":
                v2_uncertain.discard(s)
                v2_set.add(s)
                notes.append(f"{s} uncertain -> assigned by v2 boundary rule")
        mig_rows.append(
            [
                units[pid]["prompt_key"],
                pid,
                units[pid]["prompt_language"],
                ";".join(sorted(assigned)),
                ";".join(sorted(v2_set)),
                ";".join(sorted(v2_uncertain)),
                " | ".join(notes) or "identity",
            ]
        )
    adj_rows_v2 = {r[1]: r for r in mig_rows}
    disp_header = [
        "dispute_id", "prompt_key", "pilot_id", "subject_id", "g2_dispute_type", "pass_1_prediction",
        "pass_2_prediction", "original_reference", "adjudicated_reference", "linguistic_evidence",
        "root_cause", "resolution", "requires_taxonomy_change", "requires_classifier_change",
        "requires_followup_validation",
    ]  # fmt: skip
    disp_rows = []
    for i, (row, d) in enumerate(zip(g2d, DISPUTES, strict=True), 1):
        disp_rows.append(
            [
                f"D{i:02d}",
                units[d["pilot_id"]]["prompt_key"],
                d["pilot_id"],
                d["subject"],
                row["dispute"],
                row["pass1"],
                row["pass2"],
                f"{row['reference_label']}({row['reference_certainty'] or '-'})",
                d["status"],
                d["evidence"],
                d["root_cause"],
                d["resolution"],
                str(d["tax"]).lower(),
                str(d["clf"]).lower(),
                str(d["follow"]).lower(),
            ]
        )
    unresolved = [
        r
        for r, d in zip(disp_rows, DISPUTES, strict=True)
        if d["status"] in ("uncertain_unresolved", "resolved_by_v2_rule")
    ]
    return {
        "adjudicated_reference.jsonl": c.jl_text(adj_rows),
        "disputed_label_resolutions.csv": _csv_text(disp_header, disp_rows),
        "reference_migration.csv": _csv_text(
            [
                "prompt_key",
                "pilot_id",
                "language",
                "v1_adjudicated_subjects",
                "v2_migrated_subjects",
                "v2_uncertain_subjects",
                "migration_notes",
            ],
            mig_rows,
        ),
        "unresolved_disputes.csv": _csv_text(disp_header, unresolved),
        "gna_adjudication.csv": _csv_text(
            ["pilot_id", "prompt_key", "gna_adjudicated", "evidence", "reason"],
            [
                [pid, units[pid]["prompt_key"], v[0], v[1], v[2]]
                for pid, v in sorted(GNA_ADJUDICATION.items())
            ],
        ),
        "_adj_rows": adj_rows,
        "_mig_rows": mig_rows,
        "_adj_rows_v2": adj_rows_v2,
    }


def write(out_dir: Any = None) -> dict[str, str]:
    from pathlib import Path

    d = Path(out_dir) if out_dir else c.OUT / "adjudication"
    built = build()
    shas = {}
    for name, text in built.items():
        if name.startswith("_"):
            continue
        p = d / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
        shas[name] = c.sha256_text(text)
    return shas
