"""P8: targeted-revalidation design (sample, author fixtures, diagnostic expectations, acceptance criteria).

Everything here is frozen *before* any Haiku inference: the sample (10 existing SLAM training-present prompts that were
already inspected in G2/G3 plus 10 author-created fixtures), the per-prompt expectations (critical / control /
ambiguous) and the acceptance criteria. Real-prompt expectations come from the G3 adjudicated reference restricted to the
subjects under test; fixture expectations come from the frozen v2.1 text. No STAPLE prompt is part of the sample (the
licensing preflight permits STAPLE processing, but this stage needs no additional exposure).
"""

import csv
import gzip
import hashlib
import io
import json
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import licensing as lic

F = {
    "formulaic": "lexical_phraseology.formulaic_expressions",
    "present_simple": "tense_aspect.present_simple",
    "present_progressive": "tense_aspect.present_progressive",
    "past_simple": "tense_aspect.past_simple",
    "future": "tense_aspect.future_reference",
    "attr_adj": "noun_phrase.attributive_adjective",
    "reflexive": "pronouns.reflexive_constructions",
    "object": "pronouns.object_pronouns",
    "gna": "noun_phrase.gender_number_agreement",
    "copula": "verb_forms.copula_selection",
    "imperative": "modality_mood.imperative",
    "formal": "pronouns.formal_informal_address",
    "plural": "noun_phrase.plural_formation",
    "connectors": "clause_structure.connectors",
    "infinitive": "clause_structure.infinitive_gerund_complements",
    "negation": "negation.sentential_negation",
    "present_perfect": "tense_aspect.present_perfect",
}

# (unit_id, pilot_id, findings, rationale). Language is es for all real prompts.
REAL: list[tuple[str, str, list[str], str]] = [
    (
        "G31-R01",
        "PL038",
        ["N1"],
        "one-word cry: documented genuine ambiguity of formulaic_expressions; preserved, not forced",
    ),
    (
        "G31-R02",
        "PL049",
        ["N1"],
        "conventional formulas outside the inventory joined by y: analysable, formulaic label must stay",
    ),
    ("G31-R03", "PL008", ["N3"], "dative-of-interest se: reflexive yes, object pronoun no"),
    (
        "G31-R04",
        "PL004",
        ["N3", "D1"],
        "non-co-referent object clitic plus ir a future periphrasis; reflexive absent",
    ),
    (
        "G31-R05",
        "PL040",
        ["N4"],
        "finite copula in the present plus predicate concord (gender_number_agreement positive control)",
    ),
    (
        "G31-R06",
        "PL027",
        ["N4"],
        "finite copula in the present, no overt concord (gender_number_agreement negative control)",
    ),
    (
        "G31-R07",
        "PL005",
        ["D2", "N4"],
        "estar + gerundio: progressive construction; the auxiliary estar must not be a present_simple",
    ),
    ("G31-R08", "PL042", ["D3"], "simple past (indefinido) with negation"),
    (
        "G31-R09",
        "PL025",
        ["D1", "N4"],
        "ir a + infinitive: future form; ir is not a present_simple and the periphrasis is not a complement",
    ),
    (
        "G31-R10",
        "PL034",
        ["N3"],
        "enclitic reflexive clitic in an imperative: reflexive yes, object pronoun no",
    ),
]
FIXTURES: list[dict[str, Any]] = [
    {
        "unit_id": "G31-F01",
        "language": "es",
        "text": "Buenas tardes, señor.",
        "findings": ["N1", "N2"],
    },
    {
        "unit_id": "G31-F02",
        "language": "en",
        "text": "Good evening, and good night.",
        "findings": ["N1", "N2"],
    },
    {"unit_id": "G31-F03", "language": "es", "text": "Se lo comió todo.", "findings": ["N3"]},
    {
        "unit_id": "G31-F04",
        "language": "en",
        "text": "She hurt herself and called him.",
        "findings": ["N3", "D3"],
    },
    {"unit_id": "G31-F05", "language": "es", "text": "Serán las tres.", "findings": ["D1"]},
    {
        "unit_id": "G31-F06",
        "language": "en",
        "text": "I am leaving tomorrow.",
        "findings": ["D1", "D2"],
    },
    {"unit_id": "G31-F07", "language": "en", "text": "Did you see the film?", "findings": ["D3"]},
    {
        "unit_id": "G31-F08",
        "language": "en",
        "text": "I want something interesting.",
        "findings": ["D4"],
    },
    {
        "unit_id": "G31-F09",
        "language": "es",
        "text": "Quiero algo interesante.",
        "findings": ["D4"],
    },
    {
        "unit_id": "G31-F10",
        "language": "en",
        "text": "They are not tired today.",
        "findings": ["N4", "D2", "D4"],
    },
]


def _e(cls: str, kind: str, *subjects: str) -> list[dict[str, str]]:
    return [{"subject_id": F[s], "class": cls, "expect": kind} for s in subjects]


# Expectations: list of {subject_id, class: critical|control|ambiguous, expect: present|absent}.
EXPECT: dict[str, dict[str, Any]] = {
    "G31-R01": {
        "under_test": ["formulaic", "imperative"],
        "exp": _e("ambiguous", "present", "formulaic", "imperative"),
        "preserved": "G3 adjudication kept the label uncertain; the uncertainty must not be forced either way",
        "why": "genuine single-word cry (documented boundary case); neither presence nor absence is required",
    },
    "G31-R02": {
        "under_test": ["formulaic", "connectors"],
        "exp": [*_e("critical", "present", "formulaic"), *_e("ambiguous", "present", "connectors")],
        "preserved": "formulaic_expressions was assigned in the G3 adjudicated reference",
        "why": "two conventional formulas outside the closed inventory are analysable: the formula label still applies; whether the joining y yields connectors is not decided by the errata",
    },
    "G31-R03": {
        "under_test": ["reflexive", "object", "copula"],
        "exp": [*_e("critical", "present", "reflexive"), *_e("critical", "absent", "object"), *_e("control", "absent", "copula")],
        "preserved": "reflexive_constructions assigned and object_pronouns not assigned in the G3 adjudicated reference",
        "why": "se is co-referent with the subject (dative of interest): reflexive only (N3); haber+participio is not a copula selection",
    },
    "G31-R04": {
        "under_test": ["object", "reflexive", "future"],
        "exp": [*_e("critical", "present", "object", "future"), *_e("critical", "absent", "reflexive"), *_e("control", "present", "present_simple")],
        "preserved": "object_pronouns, future_reference and present_simple assigned in the G3 adjudicated reference",
        "why": "la is not co-referent with the subject: object pronoun, not reflexive (N3); va a + infinitive is a future periphrasis (D1)",
    },
    "G31-R05": {
        "under_test": ["present_simple", "gna", "present_progressive"],
        "exp": [*_e("critical", "present", "present_simple"), *_e("control", "present", "gna", "copula"), *_e("control", "absent", "present_progressive", "attr_adj")],
        "preserved": "present_simple, gender_number_agreement and copula_selection assigned in the G3 adjudicated reference",
        "why": "finite copula in the present counts (N4); predicate concord with an overt controller is the gender_number_agreement positive control",
    },
    "G31-R06": {
        "under_test": ["present_simple", "gna"],
        "exp": [*_e("critical", "present", "present_simple"), *_e("control", "absent", "gna", "attr_adj"), *_e("control", "present", "copula")],
        "preserved": "gender_number_agreement not assigned (adjudicated N) and present_simple assigned",
        "why": "finite copula in the present counts (N4); the invariable singular adjective gives no concord (no instability reintroduced)",
    },
    "G31-R07": {
        "under_test": ["present_progressive", "present_simple", "copula"],
        "exp": [*_e("critical", "present", "present_progressive"), *_e("critical", "absent", "present_simple"), *_e("control", "absent", "copula")],
        "preserved": "present_progressive assigned; copula_selection not assigned for estar + gerundio",
        "why": "construction estar + gerundio (D2); the estar of a progressive is an auxiliary and gives no present_simple (N4 boundary)",
    },
    "G31-R08": {
        "under_test": ["past_simple", "present_simple"],
        "exp": [*_e("critical", "present", "past_simple"), *_e("control", "absent", "present_simple")],
        "preserved": "past_simple assigned in the G3 adjudicated reference",
        "why": "indefinido form (D3)",
    },
    "G31-R09": {
        "under_test": ["future", "present_simple", "infinitive"],
        "exp": [*_e("critical", "present", "future"), *_e("critical", "absent", "present_simple"), *_e("control", "absent", "infinitive")],
        "preserved": "future_reference assigned; ir a is not an infinitive complement",
        "why": "ir a + infinitive is a future periphrasis (D1); the ir of the periphrasis is not a present_simple",
    },
    "G31-R10": {
        "under_test": ["reflexive", "object"],
        "exp": [*_e("critical", "present", "reflexive"), *_e("critical", "absent", "object"), *_e("control", "present", "imperative", "formal")],
        "preserved": "reflexive_constructions, imperative and formal_informal_address assigned in the G3 adjudicated reference",
        "why": "enclitic te is co-referent with the subject: reflexive only (N3)",
    },
    "G31-F01": {
        "under_test": ["formulaic", "attr_adj", "gna", "plural", "formal"],
        "exp": [*_e("critical", "present", "formulaic"), *_e("critical", "absent", "attr_adj", "gna", "plural", "formal")],
        "preserved": "closed-inventory suppression of v2 (Buenas tardes is an inventory string; señor is a vocative)",
        "why": "only inventory strings plus a vocative: formulaic_expressions only (N1/N2); the vocative does not yield formal_informal_address",
    },
    "G31-F02": {
        "under_test": ["formulaic", "attr_adj", "connectors"],
        "exp": [*_e("critical", "present", "formulaic"), *_e("critical", "absent", "attr_adj", "connectors")],
        "preserved": "closed-inventory suppression of v2",
        "why": "inventory strings joined by and: formulaic_expressions only (N1/N2)",
    },
    "G31-F03": {
        "under_test": ["reflexive", "object", "past_simple"],
        "exp": [*_e("critical", "present", "reflexive", "object"), *_e("control", "present", "past_simple"), *_e("control", "absent", "present_simple")],
        "preserved": "token-level rule of v2.1",
        "why": "dative-of-interest se (reflexive) plus object lo: both labels coexist (N3); comió is a simple past",
    },
    "G31-F04": {
        "under_test": ["reflexive", "object", "past_simple"],
        "exp": [*_e("critical", "present", "reflexive", "object"), *_e("control", "present", "past_simple")],
        "preserved": "token-level rule of v2.1 in English",
        "why": "herself (reflexive) and him (object, not co-referent): both labels (N3)",
    },
    "G31-F05": {
        "under_test": ["future", "present_simple"],
        "exp": [*_e("critical", "present", "future"), *_e("control", "absent", "present_simple", "past_simple")],
        "preserved": "the G3 limitation that the conjectural futuro is assigned by form",
        "why": "form-aligned definition (D1): a futuro simple is assigned whatever its reading",
    },
    "G31-F06": {
        "under_test": ["present_progressive", "future", "present_simple"],
        "exp": [*_e("critical", "present", "present_progressive"), *_e("critical", "absent", "future", "present_simple")],
        "preserved": "English criteria: be + V-ing counts even with a future time word; present progressive with a future word is not future_reference",
        "why": "construction decides (D1/D2)",
    },
    "G31-F07": {
        "under_test": ["past_simple", "present_simple", "present_perfect"],
        "exp": [*_e("critical", "present", "past_simple"), *_e("control", "absent", "present_simple", "present_perfect")],
        "preserved": "English did-support criterion",
        "why": "did carries the past marking (D3); the do-support auxiliary is not a present form",
    },
    "G31-F08": {
        "under_test": ["attr_adj", "present_simple"],
        "exp": [*_e("critical", "present", "attr_adj"), *_e("control", "present", "present_simple")],
        "preserved": "English -thing/-one extension kept from v2",
        "why": "documented English-specific extension (D4)",
    },
    "G31-F09": {
        "under_test": ["attr_adj", "gna", "present_simple"],
        "exp": [*_e("critical", "absent", "attr_adj"), *_e("control", "absent", "gna"), *_e("control", "present", "present_simple")],
        "preserved": "Spanish criteria not broadened",
        "why": "documented asymmetry (D4): algo + adjective is not assigned in Spanish",
    },
    "G31-F10": {
        "under_test": ["present_simple", "present_progressive", "attr_adj"],
        "exp": [*_e("critical", "present", "present_simple"), *_e("critical", "absent", "present_progressive"), *_e("control", "absent", "attr_adj"), *_e("control", "present", "negation")],
        "preserved": "English finite copula counts as a simple present (v1, v2 and v2.1)",
        "why": "are is a finite copula (N4); tired is a predicate adjective, not an -ing form and not attributive (D2/D4 boundary)",
    },
}  # fmt: skip


def _g1_training_present(prompt_key: str) -> bool:
    p = c.ROOT / "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz"
    with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["prompt_key"] == prompt_key:
                return int(r["event_count_train"]) > 0
    return False


def real_units() -> list[dict[str, Any]]:
    """Existing G2 pilot SLAM prompts (restricted text), verified as SLAM and training-present before any transmission."""
    lic.assert_permitted("slam")
    g2 = {
        u["pilot_id"]: u
        for u in c.jl_read(
            c.ROOT / "data/processed/m1_1_c064_g2/pilot/sample/pilot_prompts.restricted.jsonl"
        )
    }
    out = []
    for uid, pid, findings, why in REAL:
        u = g2[pid]
        if u["dataset"] != "slam":
            raise PermissionError(
                f"{pid} is not a SLAM prompt: refusing (STAPLE text is not transmitted in G3.1-FC)"
            )
        if not _g1_training_present(u["prompt_key"]):
            raise PermissionError(f"{pid} is not training-present: refusing")
        out.append(
            {
                "unit_id": uid,
                "source_type": "slam_real_training_present",
                "dataset": "slam",
                "language": u["prompt_language"],
                "prompt_key": u["prompt_key"],
                "source_id": pid,
                "original_prompt": u["original_prompt"],
                "findings": findings,
                "rationale": why,
            }
        )
    return out


def fixture_units() -> list[dict[str, Any]]:
    return [
        {
            "unit_id": f["unit_id"],
            "source_type": "author_created_fixture",
            "dataset": "author_fixture",
            "language": f["language"],
            "prompt_key": None,
            "source_id": f["unit_id"],
            "original_prompt": f["text"],
            "findings": f["findings"],
            "rationale": EXPECT[f["unit_id"]]["why"],
        }
        for f in FIXTURES
    ]


def all_units() -> list[dict[str, Any]]:
    return [*real_units(), *fixture_units()]


def expectation_rows() -> list[dict[str, Any]]:
    units = {u["unit_id"]: u for u in [*fixture_units()]}
    real_meta = {r[0]: r for r in REAL}
    rows = []
    for uid, e in EXPECT.items():
        if uid in units:
            u = units[uid]
            src, lang, key, findings = "author_created_fixture", u["language"], None, u["findings"]
        else:
            _, pid, findings, _ = real_meta[uid]
            src, lang, key = "slam_real_training_present", "es", f"pilot:{pid}"
        rows.append(
            {
                "prompt_key": key or uid,
                "unit_id": uid,
                "source_type": src,
                "language": lang,
                "related_findings": findings,
                "subjects_under_test": [F[s] for s in e["under_test"]],
                "expected_present_subjects": [
                    x["subject_id"]
                    for x in e["exp"]
                    if x["expect"] == "present" and x["class"] != "ambiguous"
                ],
                "expected_absent_subjects": [
                    x["subject_id"]
                    for x in e["exp"]
                    if x["expect"] == "absent" and x["class"] != "ambiguous"
                ],
                "ambiguous_subjects": [
                    x["subject_id"] for x in e["exp"] if x["class"] == "ambiguous"
                ],
                "expectations": e["exp"],
                "expected_preserved_behavior": e["preserved"],
                "evidence_rationale": e["why"],
            }
        )
    return rows


CRITERIA_VERSION = "c064-g31-acceptance-v1"


def criteria_document() -> dict[str, Any]:
    return {
        "criteria_version": CRITERIA_VERSION,
        "status": "frozen_before_inference",
        "nature": "operational criteria for a small targeted regression test of the v2.1 errata; not population-level accuracy, not an independent replication of G3, not comparable to the G3 aggregate thresholds; passing them says nothing about human-validated accuracy or cross-language predictive transfer",
        "sample": {
            "distinct_prompts": 20,
            "planned_outputs": 40,
            "retry_output_ceiling": 4,
            "absolute_output_ceiling": 44,
            "paid_api_spend_usd": 0,
        },
        "structural": {
            "first_attempt_structural_validity": {
                "op": ">=",
                "value": 0.95,
                "basis": "strict validity of the model output as returned",
            },
            "post_retry_structural_validity": {"op": "==", "value": 1.0},
            "invalid_subject_ids": {"op": "==", "value": 0},
            "language_inapplicable_assignments": {"op": "==", "value": 0},
            "unresolved_material_evidence_defects": {"op": "==", "value": 0},
        },
        "errata_resolution": {
            "findings_resolved_in_taxonomy": ["N1", "N2", "N3", "N4", "D1", "D2", "D3", "D4"],
            "subject_ids_preserved": 38,
            "no_new_material_conceptual_contradiction": "independent review A2c verdict FREEZE",
        },
        "targeted_semantic_validation": {
            "critical_expectation_compliance": {
                "op": "==",
                "value": 1.0,
                "unit": "(prompt, pass, expectation) for non-ambiguous critical expectations; both passes evaluated",
            },
            "complete_multilabel_set_equality_required": False,
            "ambiguous_cases": "reported separately; never counted as failures",
            "finding_resolved_in_validation_iff": "every critical expectation related to the finding is met in both passes",
        },
        "regression_controls": {
            "stable_control_regressions": {
                "op": "==",
                "value": 0,
                "definition": "a control expectation violated in both passes of the same prompt",
            },
            "single_pass_control_deviations": "reported individually and reviewed; not an automatic failure",
            "gender_number_agreement_inter_pass_disagreements": {
                "op": "==",
                "value": 0,
                "scope": "prompts G31-R05, G31-R06, G31-F09 (the only ones with a gender_number_agreement expectation)",
            },
        },
        "paired_historical_comparison": "real prompts with a G3 valid output in both passes are compared per subject under test: corrected / preserved / expected_semantic_change / regressed / unresolved",
        "no_retrospective_modification": True,
    }


def sample_manifest_csv(units: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    cols = [
        "unit_id",
        "source_type",
        "dataset",
        "language",
        "prompt_key",
        "source_id",
        "findings",
        "text_sha256",
        "rationale",
    ]
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for u in units:
        w.writerow(
            {
                "unit_id": u["unit_id"],
                "source_type": u["source_type"],
                "dataset": u["dataset"],
                "language": u["language"],
                "prompt_key": u["prompt_key"] or "",
                "source_id": u["source_id"] if u["dataset"] != "slam" else u["source_id"],
                "findings": " ".join(u["findings"]),
                "text_sha256": hashlib.sha256(u["original_prompt"].encode("utf-8")).hexdigest(),
                "rationale": u["rationale"],
            }
        )
    return buf.getvalue()


def validation_manifest(parts: dict[str, str]) -> dict[str, Any]:
    doc = {"parts_sha256": parts, "kind": "c064-g31-validation-manifest-v1"}
    doc["validation_manifest_sha256"] = hashlib.sha256(
        canonical_json(doc).encode("utf-8")
    ).hexdigest()
    return doc


def freeze(taxonomy_sha256: str, protocol_sha256: str) -> dict[str, Any]:
    """Write the frozen design files once. Refuses to overwrite a differing frozen file."""
    units = all_units()
    if len(units) != 20 or len({u["unit_id"] for u in units}) != 20:
        raise ValueError("sample must have 20 distinct prompts")
    exp = expectation_rows()
    exp_text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in exp)
    sample_text = sample_manifest_csv(units)
    fixtures_text = "".join(
        json.dumps(
            {"unit_id": u["unit_id"], "language": u["language"], "text": u["original_prompt"]},
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n"
        for u in fixture_units()
    )
    crit = json.dumps(criteria_document(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    d = c.OUT / "validation"
    files = {
        "sample_manifest.csv": sample_text,
        "diagnostic_expectations.jsonl": exp_text,
        "author_fixtures.jsonl": fixtures_text,
    }
    for name, text in files.items():
        p = d / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
    cp = c.CONFIG / "acceptance_criteria.json"
    if cp.exists() and cp.read_text(encoding="utf-8") != crit:
        raise FileExistsError(f"{cp} is frozen and differs")
    c.write_text(cp, crit)
    parts = {k: c.sha256_text(v) for k, v in files.items()}
    parts["acceptance_criteria.json"] = c.sha256_text(crit)
    parts["taxonomy_sha256"] = taxonomy_sha256
    parts["classification_protocol_sha256"] = protocol_sha256
    vm = validation_manifest(parts)
    c.write_json(d / "validation_manifest.json", vm)
    c.log_event(
        "p8_design_frozen",
        validation_manifest_sha256=vm["validation_manifest_sha256"],
        acceptance_criteria_sha256=parts["acceptance_criteria.json"],
        expectations_sha256=parts["diagnostic_expectations.jsonl"],
    )
    return vm
