"""C0.6.4 / G3 tests: refined taxonomy, migration, cache identity, baseline preservation, sampling exclusion,
blinded-reference isolation, retry limits, readiness calculations, offline metrics and checkpoint/resume (mocks only).

No test performs inference and none needs restricted dataset text; tests that read local restricted artefacts are
skipped when those (git-ignored) files are absent.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g2 import taxonomy as tx1
from buildarticle.data.c064.g3 import blind
from buildarticle.data.c064.g3 import classifier as clf
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import metrics as mt
from buildarticle.data.c064.g3 import protocol as pr
from buildarticle.data.c064.g3 import readiness as rd
from buildarticle.data.c064.g3 import reproduce_offline as ro
from buildarticle.data.c064.g3 import runs as rn
from buildarticle.data.c064.g3 import sampling as sm
from buildarticle.data.c064.g3 import scale as sc
from buildarticle.data.c064.g3 import taxonomy_v2 as t2

LOCAL = (c.OUT / "validation/ledger.json").exists()
needs_local = pytest.mark.skipif(not LOCAL, reason="restricted G3 artefacts not present")


# ---------------------------------------------------------------- taxonomy v2
def test_v2_build_is_deterministic_and_keeps_38_subjects() -> None:
    a, recs_a = t2.build()
    b, _ = t2.build()
    assert tx1.taxonomy_sha256(a) == tx1.taxonomy_sha256(b)
    assert len(tx1.all_subjects(a)) == 38 and len(recs_a) == 38


def test_v1_is_untouched_and_hash_is_the_g2_hash() -> None:
    v1 = t2.load_v1()
    assert tx1.taxonomy_sha256(v1) == c.V1_SHA256
    assert c.sha256_lf_file(c.V1_DIR / "shared_taxonomy.json") == c.V1_SHA256


def test_copula_is_renamed_spanish_only_and_outside_shared_vocabulary() -> None:
    v2, _ = t2.build()
    by_id = {s["subject_id"]: s for s in tx1.all_subjects(v2)}
    assert "verb_forms.copula_auxiliary_selection" not in by_id
    s = by_id["verb_forms.copula_selection"]
    assert s["applicable_languages"] == ["es"] and s["recommendation_candidate"] == "not_candidate"
    assert "estar + gerundio" in s["spanish_identification_criteria"]["do_not_assign_when"]
    assert "haber + participio" in s["spanish_identification_criteria"]["do_not_assign_when"]
    vocab = rd.vocabularies(v2)
    assert "verb_forms.copula_selection" not in vocab["shared_candidate_vocabulary"]
    assert "noun_phrase.gender_number_agreement" not in vocab["shared_candidate_vocabulary"]
    assert "noun_phrase.attributive_adjective" not in vocab["shared_candidate_vocabulary"]
    assert len(vocab["shared_candidate_vocabulary"]) == 32


def test_adjective_placement_renamed_with_historical_mapping() -> None:
    v2, recs = t2.build()
    by_id = {s["subject_id"]: s for s in tx1.all_subjects(v2)}
    s = by_id["noun_phrase.attributive_adjective"]
    assert s["v1_subject_id"] == "noun_phrase.adjective_placement"
    assert (
        "renamed_subject" in s["v2_change_types"] and "eligibility_change" in s["v2_change_types"]
    )
    assert [r for r in recs if r["v2_subject_id"] == "noun_phrase.attributive_adjective"]


def test_gender_number_agreement_requires_overt_marking() -> None:
    v2, _ = t2.build()
    s = {x["subject_id"]: x for x in tx1.all_subjects(v2)}["noun_phrase.gender_number_agreement"]
    txt = json.dumps(s, ensure_ascii=False)
    assert s["applicable_languages"] == ["es"]
    assert "singular mi/tu/su" in txt and "overt" in txt
    assert "a gendered noun alone" in txt and "a plural noun alone" in txt


def test_every_change_has_valid_type_effect_and_evidence() -> None:
    _, recs = t2.build()
    for r in recs:
        assert set(r["change_types"]) <= set(t2.CHANGE_TYPES)
        assert r["set_effect"] in t2.SET_EFFECTS
        if r["change_types"]:
            assert r["evidence"]


def test_recommendation_flags_use_the_frozen_value_set() -> None:
    v2, _ = t2.build()
    assert {s["recommendation_candidate"] for s in tx1.all_subjects(v2)} <= set(
        t2.RECOMMENDATION_VALUES
    )
    deferred = {
        s["subject_id"]
        for s in tx1.all_subjects(v2)
        if s["recommendation_candidate"] == "deferred_pending_corpus_support"
    }
    assert {
        "tense_aspect.present_simple",
        "verb_forms.person_number_agreement",
        "determiners.articles",
        "pronouns.subject_pronouns",
        "noun_phrase.plural_formation",
    } == deferred


def test_migration_matrix_covers_all_v1_ids_once() -> None:
    v1 = t2.load_v1()
    v2, recs = t2.build()
    rows = t2.migration_rows(v1, v2, recs)
    assert len(rows) == 38 and len({r[0] for r in rows}) == 38
    ids = {r[0]: r for r in rows}
    assert ids["verb_forms.copula_auxiliary_selection"][1] == "verb_forms.copula_selection"
    assert ids["noun_phrase.adjective_placement"][1] == "noun_phrase.attributive_adjective"


def test_frozen_v2_matches_its_manifest_when_present() -> None:
    if not (c.V2_DIR / "taxonomy_manifest.json").exists():
        pytest.skip("v2 not frozen in this checkout")
    tax = t2.load_frozen()
    manifest = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    assert tx1.taxonomy_sha256(tax) == manifest["taxonomy_sha256"]
    v2, _ = t2.build()
    assert tx1.taxonomy_sha256(v2) == manifest["taxonomy_sha256"]


def test_formulaic_suppression_set_is_not_widened_beyond_documented_families() -> None:
    v2, _ = t2.build()
    s = {x["subject_id"]: x for x in tx1.all_subjects(v2)}[
        "lexical_phraseology.formulaic_expressions"
    ]
    text = " ".join(s["boundary_conditions"])
    assert "only suppression rule" in text and "never a pedagogical-importance veto" in text
    assert "tener hambre" not in s["english_identification_criteria"]["do_not_assign_when"]


# ---------------------------------------------------------------- cache identity
def test_cache_key_changes_with_taxonomy_protocol_schema_and_model() -> None:
    base = ch.cache_identity("k", "tax1", "proto1", "schema1", "haiku")
    keys = {ch.cache_key(base)}
    for i, field in enumerate(("tax", "proto", "schema", "model")):
        args = ["tax1", "proto1", "schema1", "haiku"]
        args[i] = args[i] + "x"
        keys.add(ch.cache_key(ch.cache_identity("k", *args)))
        assert field
    assert len(keys) == 5
    assert ch.cache_key(base) == ch.cache_key(dict(base))


@pytest.mark.skipif(not (c.V2_DIR / "taxonomy_manifest.json").exists(), reason="v2 not frozen")
def test_v1_and_v2_identities_never_collide() -> None:
    m2 = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    proto = json.loads((c.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    k1 = ch.cache_key(
        ch.cache_identity("p", c.V1_SHA256, c.G2_PROTOCOL_SHA256, "s", "haiku-alias-native-agent")
    )
    k2 = ch.cache_key(
        ch.cache_identity(
            "p",
            m2["taxonomy_sha256"],
            proto["classification_protocol_sha256"],
            "s",
            "haiku-alias-native-agent",
        )
    )
    assert k1 != k2


def test_schema_is_byte_identical_to_g2_and_protocol_version_is_new() -> None:
    assert pr.schema_text() == (c.G2_CONFIG / "output_schema.json").read_text(
        encoding="utf-8"
    ).replace("\r\n", "\n")
    assert (
        pr.PROTOCOL_VERSION == "c064-source-only-haiku-v2"
        and pr.PROTOCOL_VERSION != "c064-source-only-haiku-v1"
    )
    assert clf.TOTAL_BUDGET == 228 and clf.RETRY_BUDGET == 12


# ---------------------------------------------------------------- protocol: duplicates
ALL = frozenset(
    {"determiners.articles", "tense_aspect.present_simple", "prepositions.place_time_direction"}
)


def _item(prompt: str = "La niña come una uva") -> dict[str, str]:
    return pr.worker_item("x1", "es", prompt)


def test_duplicate_subject_entries_are_canonicalized_not_discarded() -> None:
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "determiners.articles", "evidence": [{"text": "La"}]},
            {"subject_id": "determiners.articles", "evidence": [{"text": "una"}]},
            {"subject_id": "determiners.articles", "evidence": [{"text": "La"}]},
        ],
    }
    v = pr.validate_item(raw, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h")
    assert (
        not v.strict_ok
        and v.ok
        and v.canonicalized
        and v.merged_subjects == ("determiners.articles",)
    )
    assert v.record is not None
    ev = v.record["subjects"][0]["evidence"]
    assert [e["text"] for e in ev] == ["La", "una"]
    assert v.record["protocol_version"] == pr.PROTOCOL_VERSION
    assert v.strict_kind == "invalid_schema"


def test_canonicalization_does_not_repair_other_defects() -> None:
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "determiners.articles", "evidence": [{"text": "La"}]},
            {"subject_id": "determiners.articles", "evidence": [{"text": "NOT IN PROMPT"}]},
        ],
    }
    v = pr.validate_item(raw, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h")
    assert not v.ok and v.kind == "invalid_evidence"
    raw2 = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "made.up", "evidence": [{"text": "La"}]},
            {"subject_id": "made.up", "evidence": [{"text": "una"}]},
        ],
    }
    assert not pr.validate_item(
        raw2, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h"
    ).ok


def test_valid_output_is_untouched_by_canonicalization() -> None:
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "determiners.articles", "evidence": [{"text": "La"}, {"text": "una"}]}
        ],
    }
    v = pr.validate_item(raw, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h")
    assert v.ok and v.strict_ok and not v.canonicalized
    raw_none = {"item_id": "x1", "status": "none", "subjects": []}
    assert pr.validate_item(
        raw_none, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h"
    ).ok


def test_canonicalization_can_be_switched_off() -> None:
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "determiners.articles", "evidence": [{"text": "La"}]},
            {"subject_id": "determiners.articles", "evidence": [{"text": "una"}]},
        ],
    }
    v = pr.validate_item(
        raw, _item(), ALL, ALL, taxonomy_version="t", taxonomy_sha256="h", canonicalize=False
    )
    assert not v.ok and not v.strict_ok


# ---------------------------------------------------------------- sampling
def test_normalisation_for_exclusion_ignores_case_punctuation_and_accents_form() -> None:
    assert sm.norm_text("¡Hola,  Mundo!") == sm.norm_text("hola mundo")
    assert sm.norm_text("Ella está sola.") == sm.norm_text("ella está sola")


def test_targeted_sample_is_capped_and_deduplicated() -> None:
    if not (c.G2_OUT / "analysis/disputed_labels.csv").exists():
        pytest.skip("G2 restricted artefacts not present")
    rows = sm.build_targeted()
    ids = [r["pilot_id"] for r in rows]
    assert len(ids) == len(set(ids)) <= sm.MAX_TARGETED
    assert all(r["rationale"] for r in rows)


@needs_local
def test_fresh_sample_is_disjoint_from_g2_and_has_expected_shape() -> None:
    fresh = c.jl_read(c.OUT / "fresh/fresh_prompts.restricted.jsonl")
    pilot_keys = {u["prompt_key"] for u in sm.g2_units()}
    assert len(fresh) == 60 and not ({u["prompt_key"] for u in fresh} & pilot_keys)
    assert (
        sum(u["dataset"] == "slam" for u in fresh) == 30
        and sum(u["dataset"] == "staple" for u in fresh) == 30
    )
    assert {u["prompt_language"] for u in fresh if u["dataset"] == "slam"} == {"es"}
    meta = json.loads((c.OUT / "fresh/fresh_sample_meta.json").read_text(encoding="utf-8"))
    assert meta["sampling_seed"] == sm.SEED and meta["uses_student_outcomes"] is False


# ---------------------------------------------------------------- blinded reference isolation
def test_blind_round_inputs_contain_only_the_contract_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(c, "OUT", tmp_path)
    tax = tx1.load_frozen(c.V1_DIR)
    units = [
        {"unit_id": "u1", "language": "es", "original_prompt": "La niña come."},
        {"unit_id": "u2", "language": "en", "original_prompt": "The girl eats."},
    ]
    plan = blind.prepare("round", units, tax)
    assert len(plan) == 2
    for run in plan:
        d = tmp_path / "blind/round" / run["run_id"]
        lines = [
            json.loads(x) for x in (d / "input.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert all(set(x) == {"item_id", "prompt_language", "original_prompt"} for x in lines)
        instr = (d / "instructions.md").read_text(encoding="utf-8")
        assert "prediction" not in instr.lower().replace("never told", "") or "Haiku" not in instr
        assert "u1" not in json.dumps(lines) and "u2" not in json.dumps(lines)
    with pytest.raises(FileExistsError):
        blind.prepare("round", units, tax)


def test_forbidden_fields_are_rejected_for_every_stage_input() -> None:
    for field in ("reference_answer", "student_id", "outcome", "dataset", "prompt_key", "split"):
        with pytest.raises(ValueError):
            pr.assert_clean_input(
                {"item_id": "x", "prompt_language": "es", "original_prompt": "a", field: "z"}
            )


# ---------------------------------------------------------------- retry limits
def test_retry_budget_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = {f"u{i}": {"valid": False} for i in range(13)}
    monkeypatch.setattr(rn, "final_results", lambda _p: failed)
    monkeypatch.setattr(rn, "retries_used", lambda: 0)
    monkeypatch.setattr(rn, "outputs_used", lambda: 100)
    with pytest.raises(RuntimeError, match="retry budget exceeded"):
        rn.plan_retries(1, {})
    monkeypatch.setattr(rn, "final_results", lambda _p: {"u": {"valid": False}})
    monkeypatch.setattr(rn, "retries_used", lambda: 12)
    with pytest.raises(RuntimeError, match="retry budget exceeded"):
        rn.plan_retries(1, {})
    monkeypatch.setattr(rn, "retries_used", lambda: 0)
    monkeypatch.setattr(rn, "outputs_used", lambda: 228)
    with pytest.raises(RuntimeError, match="retry budget exceeded"):
        rn.plan_retries(1, {})


def test_no_retry_planned_when_every_unit_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rn, "final_results", lambda _p: {"u": {"valid": True}})
    assert rn.plan_retries(1, {}) == []


# ---------------------------------------------------------------- metrics + readiness (synthetic data)
def _row(
    subjects: list[str] | None, *, valid: bool = True, strict: bool = True, attempt: int = 0
) -> dict[str, Any]:
    return {
        "valid": valid,
        "strict_valid": strict,
        "outcome": ("classified" if subjects else "none") if valid else "invalid_schema",
        "attempt": attempt,
        "canonicalized": not strict and valid,
        "subjects": subjects,
        "initial_strict_valid": strict,
        "initial_valid": valid and attempt == 0,
        "initial_strict_kind": None if strict else "invalid_schema",
        "initial_duplicate_subject": not strict,
    }


def _data(
    p1: dict[str, list[str] | None],
    p2: dict[str, list[str] | None],
    ref: dict[str, list[tuple[str, str]]],
) -> dict[str, Any]:
    units = {
        u: {"kind": "fresh", "dataset": "slam", "language": "es", "source_id": u, "prompt_key": u}
        for u in p1
    }
    return {
        "units": units,
        "passes": {
            "1": {u: _row(s) for u, s in p1.items()},
            "2": {u: _row(s) for u, s in p2.items()},
        },
        "fresh_reference": {
            u: {
                "language": "es",
                "valid": True,
                "status": "classified",
                "subjects": [{"id": i, "certainty": k} for i, k in s],
            }
            for u, s in ref.items()
        },
        "vocab": {
            "full": {"es": ["a", "b", "c"], "en": ["a", "b", "c"]},
            "shared_candidate": ["a", "b"],
        },
        "diagnostics_expected": {},
        "targeted_truth": {},
        "g2": {},
        "gna_subject": "c",
        "migration": {"renamed": {}, "not_comparable_v1_ids": [], "semantic_pairs": {}},
    }


def test_jaccard_conventions_and_percentiles() -> None:
    assert mt.jaccard(frozenset(), frozenset()) == 1.0
    assert mt.jaccard(frozenset("ab"), frozenset("bc")) == pytest.approx(1 / 3)
    assert mt.median([1.0, 3.0]) == 2.0 and mt.percentile([1.0], 0.9) == 1.0


def test_stability_full_versus_shared_vocabulary_is_fixed_not_retrospective() -> None:
    d = _data({"u1": ["a", "c"], "u2": ["a"]}, {"u1": ["a"], "u2": ["a"]}, {})
    full = mt.stability(d, ["u1", "u2"], None)
    shared = mt.stability(d, ["u1", "u2"], frozenset(d["vocab"]["shared_candidate"]))
    assert full["exact_subject_set_agreement"]["numerator"] == 1
    assert (
        shared["exact_subject_set_agreement"]["numerator"] == 2
    )  # the disagreement is on subject c, outside the shared vocabulary


def test_reference_strict_versus_uncertainty_aware() -> None:
    d = _data(
        {"u1": ["a", "b"]}, {"u1": ["a", "b"]}, {"u1": [("a", "confident"), ("b", "uncertain")]}
    )
    strict = mt.reference_agreement(d, ["u1"], "strict")
    aware = mt.reference_agreement(d, ["u1"], "aware")
    assert strict["fp"] == 2 and strict["tp"] == 2 and strict["micro_precision"] == 0.5
    assert aware["fp"] == 0 and aware["micro_f1"] == 1.0 and aware["uncertain_reference_count"] == 1


def test_bootstrap_is_deterministic_and_uses_prompts() -> None:
    vals = [(1.0, 1.0), (0.5, 0.0), (1.0, 1.0), (0.75, 0.0)]
    a = mt.bootstrap_ci(vals, lambda xs: mt.mean([x[0] for x in xs]), 1)
    b = mt.bootstrap_ci(vals, lambda xs: mt.mean([x[0] for x in xs]), 1)
    assert a == b and a["unit"] == "prompt" and a["ci95"][0] <= a["point"] <= a["ci95"][1]


def test_issue_and_item_status_classification() -> None:
    assert mt.issue_status(0, 2, "Y") == "resolved" and mt.issue_status(1, 2, "Y") == "resolved"
    assert mt.issue_status(0, 1, "Y") == "improved" and mt.issue_status(2, 1, "Y") == "regressed"
    assert mt.issue_status(1, 1, "Y") == "unchanged" and mt.issue_status(0, 0, "U") == "unresolved"
    assert (
        mt.item_status(2, 2, "Y") == "stable_correct" and mt.item_status(1, 2, "Y") == "corrected"
    )
    assert (
        mt.item_status(2, 1, "N") == "new_error" and mt.item_status(0, 1, "N") == "persistent_error"
    )
    assert mt.item_status(2, 2, "U") == "ambiguous"


def test_material_systematic_error_flag_rule() -> None:
    rows = [
        {
            "subject_id": "a",
            "recall": 0.4,
            "precision": 1.0,
            "reference_positive_outputs": 6,
            "predicted_positive_outputs": 3,
        },
        {
            "subject_id": "b",
            "recall": 0.4,
            "precision": 1.0,
            "reference_positive_outputs": 4,
            "predicted_positive_outputs": 2,
        },
        {
            "subject_id": "z",
            "recall": 0.0,
            "precision": 1.0,
            "reference_positive_outputs": 10,
            "predicted_positive_outputs": 0,
        },
    ]
    flagged = mt.flagged_subjects(rows, frozenset({"a", "b"}))
    assert [f["subject_id"] for f in flagged] == ["a"]


def _summary(**over: float) -> dict[str, Any]:
    v = {
        "post": 1.0,
        "first": 1.0,
        "canon": 1.0,
        "exact": 0.9,
        "jac": 0.97,
        "jac_es": 0.97,
        "jac_en": 0.97,
        "f1": 0.95,
        "shared": 1.0,
        "proh": 0.01,
    }
    v.update(over)

    def st(x: float) -> dict[str, Any]:
        return {"numerator": 0, "denominator": 0, "value": x}

    return {
        "metrics": {
            "structural": {
                "fresh:combined": {
                    "post_retry_validity": st(v["post"]),
                    "first_attempt_validity_strict": st(v["first"]),
                    "first_attempt_validity_canonical": st(v["canon"]),
                }
            },
            "stability": {
                "fresh:combined": {
                    "full_raw_taxonomy": {
                        "exact_subject_set_agreement": st(v["exact"]),
                        "mean_jaccard": v["jac"],
                    }
                },
                "fresh:slam_es": {"full_raw_taxonomy": {"mean_jaccard": v["jac_es"]}},
                "fresh:staple_en": {"full_raw_taxonomy": {"mean_jaccard": v["jac_en"]}},
            },
            "reference": {"combined": {"strict": {"micro_f1": v["f1"]}}},
            "diagnostics": {
                "pooled": {
                    "expected_shared_concepts_recovered": st(v["shared"]),
                    "prohibited_subject_assignment_rate": st(v["proh"]),
                }
            },
        }
    }


def _evaluate(summary: dict[str, Any], **kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "integrity": {"x": True},
        "shared_taxonomy_checks": {"y": True},
        "flagged": [],
        "testable_shared_subjects": 32,
        "shared_vocabulary_size": 32,
    }
    args.update(kw)
    return rd.evaluate(summary, **args)


def test_readiness_all_criteria_met() -> None:
    v = _evaluate(_summary())
    assert (
        v["engineering_readiness"] == "PASS"
        and v["linguistic_annotation_readiness"] == "SUFFICIENT_FOR_PROVISIONAL_SCALE"
    )
    assert v["shared_recommendation_readiness"] == "CONCEPTUAL_CONTRACT_READY"
    assert (
        v["final_gate_verdict"] == "G3 COMPLETE — READY FOR RESEARCHER SCALE DECISION"
        and v["scientific_validation_status"] == "AI_ASSISTED_ONLY"
    )


def test_readiness_external_blocker_changes_gate_not_criteria() -> None:
    v = _evaluate(_summary(), external_blockers=["licence unresolved"])
    assert v["engineering_readiness"] == "PASS_WITH_NOTES"
    assert v["gate_verdict_by_frozen_rules"] == "G3 COMPLETE — READY FOR RESEARCHER SCALE DECISION"
    assert v["final_gate_verdict"] == "G3 COMPLETE WITH BLOCKING FINDINGS"


def test_readiness_strict_first_attempt_shortfall_with_canonical_ok_is_pass_with_notes() -> None:
    v = _evaluate(_summary(first=0.90, canon=1.0))
    assert v["engineering_readiness"] == "PASS_WITH_NOTES"
    assert not next(
        r
        for r in v["criteria_results"]
        if r["criterion"] == "first_attempt_structural_validity_strict"
    )["passed"]
    assert v["linguistic_annotation_readiness"] == "CONDITIONAL"


def test_readiness_small_and_large_shortfalls() -> None:
    assert _evaluate(_summary(f1=0.87))["linguistic_annotation_readiness"] == "CONDITIONAL"
    assert _evaluate(_summary(f1=0.80))["linguistic_annotation_readiness"] == "INSUFFICIENT"
    assert _evaluate(_summary(post=0.99))["engineering_readiness"] == "FAIL"
    assert _evaluate(_summary(post=0.99))["linguistic_annotation_readiness"] == "INSUFFICIENT"


def test_readiness_shared_verdicts() -> None:
    assert (
        _evaluate(_summary(), shared_taxonomy_checks={"y": False})[
            "shared_recommendation_readiness"
        ]
        == "BLOCKED"
    )
    assert (
        _evaluate(_summary(), testable_shared_subjects=10)["shared_recommendation_readiness"]
        == "CONDITIONAL_ON_CORPUS_SUPPORT"
    )
    flagged = [{"subject_id": "a", "reason": "r"}]
    assert (
        _evaluate(_summary(), flagged=flagged)["linguistic_annotation_readiness"] == "CONDITIONAL"
    )


def test_readiness_integrity_failure_is_fail() -> None:
    assert _evaluate(_summary(), integrity={"x": False})["engineering_readiness"] == "FAIL"


def test_acceptance_criteria_file_is_the_only_threshold_source() -> None:
    crit = rd.load_criteria()
    cc = crit["classifier_criteria_fresh_sample"]
    assert (
        cc["first_attempt_structural_validity"]["value"] == 0.95
        and cc["combined_exact_set_agreement_between_passes"]["value"] == 0.75
    )
    assert (
        cc["combined_mean_jaccard_between_passes"]["value"] == 0.90
        and cc["mean_jaccard_per_language"]["value"] == 0.85
    )
    assert crit["diagnostic_criteria"]["expected_shared_concept_recovery"]["value"] == 0.95
    assert crit["diagnostic_criteria"]["prohibited_subject_assignment_rate"]["value"] == 0.05
    assert crit["budget"]["absolute_maximum_outputs"] == 228


# ---------------------------------------------------------------- offline reproduction
def test_offline_comparison_helper_detects_differences() -> None:
    diffs: list[str] = []
    ro._same({"a": [1.0, 2], "b": {"c": "x"}}, {"a": [1.0 + 1e-12, 2], "b": {"c": "x"}}, "r", diffs)
    assert diffs == []
    ro._same({"a": [1.0, 2]}, {"a": [1.5, 2]}, "r", diffs)
    assert diffs and "r/a[0]" in diffs[0]


def test_compute_all_is_reproducible_on_synthetic_data() -> None:
    p1: dict[str, list[str] | None] = {f"u{i}": ["a"] for i in range(6)}
    p2: dict[str, list[str] | None] = {**p1, "u0": ["a", "b"]}
    ref = {f"u{i}": [("a", "confident")] for i in range(6)}
    d = _data(p1, p2, ref)
    d["units"] = {u: {**v, "kind": "fresh"} for u, v in d["units"].items()}
    d["diagnostics_expected"] = {}
    a = json.loads(json.dumps(mt.compute_all(d)))
    b = json.loads(json.dumps(mt.compute_all(copy.deepcopy(d))))
    assert a == b
    assert (
        a["stability"]["fresh:combined"]["full_raw_taxonomy"]["exact_subject_set_agreement"][
            "numerator"
        ]
        == 5
    )


# ---------------------------------------------------------------- checkpoint / resume (mocks only)
def test_ledger_refuses_duplicate_runs_and_duplicate_valid_units(tmp_path: Path) -> None:
    led = sc.RunLedger(tmp_path / "ledger.json")
    led.record("r1", {"a": True, "b": False}, taxonomy_sha="t", protocol_sha="p")
    with pytest.raises(sc.DuplicateRun):
        led.record("r1", {"c": True}, taxonomy_sha="t", protocol_sha="p")
    with pytest.raises(sc.DuplicateRun):
        led.record("r2", {"a": True}, taxonomy_sha="t", protocol_sha="p")
    assert led.valid_units() == {"a"} and led.attempts("b") == 1


def test_resume_after_interruption_replans_only_unfinished_units(tmp_path: Path) -> None:
    units = [f"u{i:02d}" for i in range(10)]
    lang = {u: ("es" if i % 2 else "en") for i, u in enumerate(units)}
    led = sc.RunLedger(tmp_path / "ledger.json")
    first = sc.plan_batches(units, set(), 4, "seed", language_of=lang)
    assert sorted(u for b in first for u in b) == units and all(
        len({lang[u] for u in b}) == 1 for b in first
    )
    led.record("run-a", dict.fromkeys(first[0], True), taxonomy_sha="t", protocol_sha="p")
    reloaded = sc.RunLedger(tmp_path / "ledger.json")  # simulated restart
    plan = sc.resume_plan(reloaded, units, 4, "seed", language_of=lang)
    planned = sorted(u for b in plan["new_batches"] for u in b)
    assert planned == sorted(set(units) - set(first[0])) and plan["valid_units"] == len(first[0])


def test_failed_units_are_retried_then_quarantined_and_progress_is_reported(tmp_path: Path) -> None:
    led = sc.RunLedger(tmp_path / "ledger.json")
    led.record("r1", {"a": True, "b": False}, taxonomy_sha="t", protocol_sha="p")
    plan = sc.resume_plan(led, ["a", "b", "c"], 2, "s")
    assert [u for b in plan["retry_batches"] for u in b] == ["b"] and plan["quarantined"] == []
    led.record("r2", {"b": False}, taxonomy_sha="t", protocol_sha="p")
    plan2 = sc.resume_plan(led, ["a", "b", "c"], 2, "s")
    assert plan2["quarantined"] == ["b"] and not plan2["retry_batches"]
    assert sc.progress_by_language(led, {"a": "es", "b": "es", "c": "en"}) == {
        "es": {"units": 2, "valid": 1},
        "en": {"units": 1, "valid": 0},
    }


def test_halt_rule_triggers_when_validity_drops(tmp_path: Path) -> None:
    led = sc.RunLedger(tmp_path / "ledger.json")
    for i in range(10):
        led.record(f"r{i}", {f"u{i}a": i < 2, f"u{i}b": False}, taxonomy_sha="t", protocol_sha="p")
    assert led.should_halt()


def test_preflight_detects_a_changed_frozen_file(tmp_path: Path) -> None:
    f = tmp_path / "frozen.json"
    f.write_text("{}\n", encoding="utf-8")
    sha = c.sha256_lf_file(f)
    assert sc.preflight({"frozen.json": sha}, tmp_path) == []
    f.write_text('{"x": 1}\n', encoding="utf-8")
    assert sc.preflight({"frozen.json": sha, "missing.json": sha}, tmp_path) == [
        "frozen.json",
        "missing.json",
    ]


# ---------------------------------------------------------------- local-artefact integration (skipped if absent)
@needs_local
def test_every_g3_output_is_valid_and_budget_is_respected() -> None:
    ledger = rn.load_ledger()
    assert rn.outputs_used() <= clf.TOTAL_BUDGET and rn.retries_used() <= clf.RETRY_BUDGET
    assert all(r["incremental_api_cost_usd"] == 0.0 for r in ledger)
    for p in (1, 2):
        rows = rn.assemble_pass(p)
        assert len(rows) == 108 and all(r["valid"] for r in rows)


@needs_local
def test_adjudication_ledger_has_18_disputes_and_40_prompts() -> None:
    from buildarticle.data.c064.g3 import adjudication as adj

    built = adj.build()
    assert len(adj.DISPUTES) == 18 and len(adj.RULE_APPLIED) == 18 and len(built["_adj_rows"]) == 40
    assert all(d["root_cause"] in adj.ROOT_CAUSES for d in adj.DISPUTES)
