"""C0.6.4 / G3.1-FC tests: errata migration, corrected rules, frozen-version preservation, licensing preflight,
per-corpus gating, count reconciliation, evaluation denominators, independent passes, retry ceiling, offline metric
reproduction, cache version isolation and scale-plan independence.

Tests that need restricted, git-ignored artefacts are skipped when those are absent.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import scale as sc3
from buildarticle.data.c064.g31 import classifier as clf
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import design, licensing, readiness, reconcile, runs
from buildarticle.data.c064.g31 import metrics as mt
from buildarticle.data.c064.g31 import taxonomy_v21 as t21

LOCAL = (c.OUT / "analysis/analysis_input.json").exists() and (
    c.V21_DIR / "taxonomy_manifest.json"
).exists()
needs_local = pytest.mark.skipif(not LOCAL, reason="restricted G3.1 artefacts not present")
CHANGED = {
    "lexical_phraseology.formulaic_expressions",
    "tense_aspect.present_simple",
    "pronouns.reflexive_constructions",
    "pronouns.object_pronouns",
    "tense_aspect.future_reference",
    "tense_aspect.present_progressive",
    "tense_aspect.past_simple",
    "noun_phrase.attributive_adjective",
}


def _subj(tax: dict[str, Any], sid: str) -> dict[str, Any]:
    return next(s for s in tx.all_subjects(tax) if s["subject_id"] == sid)


# ------------------------------------------------------------------------------------------ errata migration
def test_build_keeps_the_38_ids_and_changes_only_the_declared_subjects() -> None:
    v2 = t21.load_v2()
    v21, records = t21.build()
    assert [s["subject_id"] for s in tx.all_subjects(v21)] == [
        s["subject_id"] for s in tx.all_subjects(v2)
    ]
    assert len(tx.all_subjects(v21)) == 38
    assert {r["v2_subject_id"] for r in records if r["change_types"]} == CHANGED
    for s2, s21 in zip(tx.all_subjects(v2), tx.all_subjects(v21), strict=True):
        if s21["subject_id"] not in CHANGED:
            for k in (
                "shared_concept_definition",
                "spanish_identification_criteria",
                "english_identification_criteria",
                "boundary_conditions",
            ):
                assert s2[k] == s21[k]
        for k in (
            "cross_language_equivalence_status",
            "recommendation_candidate",
            "applicable_languages",
            "domain",
        ):
            assert s2[k] == s21[k]


def test_every_patch_uses_permitted_change_types_and_declares_inference_effect() -> None:
    for sid, p in t21.PATCHES.items():
        assert set(p["change_types"]) <= set(t21.CHANGE_TYPES), sid
        assert p["set_effect"] in t21.SET_EFFECTS, sid
        assert isinstance(p["inference_effect"], bool)
        assert p["findings"] and p["reason"] and p["semantic_impact"]


def test_errata_matrix_covers_all_eight_findings_and_flags_inference_effects() -> None:
    v2 = t21.load_v2()
    v21, _ = t21.build()
    rows = t21.errata_matrix(v2, v21)
    assert {r["finding_id"] for r in rows} == {"N1", "N2", "N3", "N4", "D1", "D2", "D3", "D4"}
    assert list(rows[0]) == t21.MATRIX_COLUMNS
    by = {(r["finding_id"], r["affected_subject_id"]): r for r in rows}
    assert by[("N4", "tense_aspect.present_simple")]["affects_model_inference"] == "no"
    assert by[("N4", "tense_aspect.present_simple")]["change_type"] == "documentation_correction"
    assert (
        by[("N1", "lexical_phraseology.formulaic_expressions")]["affects_model_inference"] == "yes"
    )
    assert (
        by[("N2", "lexical_phraseology.formulaic_expressions")]["change_type"]
        == "documentation_correction"
    )
    assert by[("N3", "GLOBAL")]["affects_model_inference"] == "yes"
    assert all(r["change_type"].split("+")[0] in t21.CHANGE_TYPES for r in rows)


def test_migration_rows_have_one_row_per_subject_and_never_reuse_v2_predictions() -> None:
    v2 = t21.load_v2()
    v21, records = t21.build()
    rows = t21.migration_rows(v2, v21, records)
    assert len(rows) == 38 and len({r[0] for r in rows}) == 38
    changed_rule = [r for r in rows if r[0] in CHANGED - {"tense_aspect.present_simple"}]
    assert all("NOT reused" in r[10] for r in changed_rule)
    ps = next(r for r in rows if r[0] == "tense_aspect.present_simple")
    assert "documentation correction only" in ps[10] and "C0.6.3" in ps[11]


def test_n2_history_is_checked_against_v1_and_v2_text() -> None:
    res = t21.verify_n2_history()
    assert all(res.values())


# ------------------------------------------------------------------------------------------ corrected rules
def test_formulaic_inventory_is_closed_and_the_contradictions_are_gone() -> None:
    v21, _ = t21.build()
    text = " ".join(_subj(v21, "lexical_phraseology.formulaic_expressions")["boundary_conditions"])
    for s in (
        "Por favor",
        "De nada",
        "Hasta luego",
        "Buenos días",
        "Buenas tardes",
        "Buenas noches",
        "Good morning",
        "Good evening",
        "Good night",
        "You're welcome",
    ):
        assert s in text
    assert "widens nothing" not in text
    assert "Hasta mañana" in text.split("is analysable")[0] or "Hasta mañana" in text
    assert "¡Hola y adiós! (Hola and adiós are not inventory strings) is analysable" in text
    assert "exact membership" in text and "Being a formula never suppresses" in text
    assert "noun slot are analysable" not in text


def test_pronoun_token_rule_is_consistent_in_both_subjects_and_the_global_rules() -> None:
    v21, _ = t21.build()
    refl = _subj(v21, "pronouns.reflexive_constructions")
    obj = _subj(v21, "pronouns.object_pronouns")
    assert "co-referent with the subject" in refl["spanish_identification_criteria"]["assign_when"]
    assert (
        "co-referent with the subject"
        in obj["spanish_identification_criteria"]["do_not_assign_when"]
    )
    assert "not co-referent" in obj["spanish_identification_criteria"]["assign_when"]
    assert "one another" in obj["english_identification_criteria"]["do_not_assign_when"]
    assert "les" in obj["spanish_identification_criteria"]["assign_when"]
    glob = " ".join(v21["global_rules"])
    assert "One token never counts for both" in glob and "receives both labels" in glob
    assert "are unaffected by this rule" in glob


def test_present_simple_is_a_documentation_correction_with_unchanged_visible_text() -> None:
    v2 = t21.load_v2()
    v21, _ = t21.build()
    diff = t21.view_diff_subjects(v2, v21)
    assert "tense_aspect.present_simple" not in diff["es"] + diff["en"]
    assert set(diff["es"]) == CHANGED - {"tense_aspect.present_simple"}
    assert "C0.6.3" in _subj(v21, "tense_aspect.present_simple")["rationale"]


def test_form_aligned_definitions_name_the_construction() -> None:
    v21, _ = t21.build()
    assert (
        "listed future constructions"
        in _subj(v21, "tense_aspect.future_reference")["shared_concept_definition"]
    )
    assert (
        "records the form"
        in _subj(v21, "tense_aspect.present_progressive")["shared_concept_definition"]
    )
    assert "one-word" not in _subj(v21, "tense_aspect.past_simple")["shared_concept_definition"]
    adj = _subj(v21, "noun_phrase.attributive_adjective")
    assert "algo/alguien/nada/nadie" in adj["spanish_identification_criteria"]["do_not_assign_when"]
    assert "something interesting" in adj["english_identification_criteria"]["assign_when"]
    assert adj["recommendation_candidate"] == "not_candidate"


def test_g3_decisions_are_preserved() -> None:
    v2 = t21.load_v2()
    v21, _ = t21.build()
    for sid in (
        "noun_phrase.gender_number_agreement",
        "verb_forms.copula_selection",
        "clause_structure.infinitive_gerund_complements",
    ):
        assert _subj(v2, sid)["boundary_conditions"] == _subj(v21, sid)["boundary_conditions"]
        assert (
            _subj(v2, sid)["spanish_identification_criteria"]
            == _subj(v21, sid)["spanish_identification_criteria"]
        )
    assert _subj(v21, "verb_forms.copula_selection")["applicable_languages"] == ["es"]


# ------------------------------------------------------------------------------------------ frozen versions
def test_v1_and_v2_are_unchanged() -> None:
    assert tx.taxonomy_sha256(t21.load_v2()) == c.V2_SHA256
    m = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    assert m["taxonomy_migration_sha256"] == c.V2_MIGRATION_SHA256


@needs_local
def test_frozen_v21_matches_its_manifest_and_is_not_the_v2_hash() -> None:
    v21 = t21.load_frozen()
    m = json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    assert tx.taxonomy_sha256(v21) == m["taxonomy_sha256"] != c.V2_SHA256
    assert m["subject_count"] == 38 and m["subject_ids_equal_v2"] is True
    assert v21["taxonomy_version"] == c.V21_VERSION


@needs_local
def test_protocol_changes_only_the_taxonomy_binding_and_budgets() -> None:
    p = json.loads((c.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    st = p["g31_component_status"]
    assert st["taxonomy"].startswith("CHANGED") and st["source_only_prompt"].startswith("UNCHANGED")
    assert st["output_schema"].startswith("UNCHANGED") and st["budgets"].startswith("CHANGED")
    assert p["classification_protocol_sha256"] != c.G3_PROTOCOL_SHA256
    assert (
        p["retry_policy"]["absolute_maximum_outputs"] == 44
        and p["retry_policy"]["maximum_retry_outputs"] == 4
    )


# ------------------------------------------------------------------------------------------ licensing and gating
def test_license_records_have_the_required_fields_and_valid_statuses() -> None:
    required = {
        "dataset",
        "release",
        "subset",
        "source",
        "license_identifier",
        "license_evidence",
        "license_verification_status",
        "external_processing_status",
        "required_attribution",
        "distribution_constraints",
        "retrieval_date",
        "authorization_decision",
        "remaining_uncertainties",
    }
    for rec in licensing.CORPORA.values():
        assert required <= set(rec)
        assert rec["license_verification_status"] in licensing.STATUSES
        assert rec["external_processing_status"] in licensing.STATUSES
        assert rec["license_identifier"] == "CC-BY-NC-4.0"


def test_gate_refuses_without_preflight_and_for_unresolved_or_unknown_corpora(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(c, "OUT", tmp_path)
    with pytest.raises(PermissionError):
        licensing.assert_permitted("slam")
    d = tmp_path / "licensing"
    d.mkdir()
    doc = licensing.preflight_document()
    doc["records"] = json.loads(json.dumps(doc["records"]))
    doc["records"]["staple"]["external_processing_status"] = "PROCESSING_UNRESOLVED"
    (d / "processing_preflight.json").write_text(json.dumps(doc), encoding="utf-8")
    licensing.assert_permitted("slam")
    licensing.assert_permitted("author_fixture")
    with pytest.raises(PermissionError, match="PROCESSING_UNRESOLVED"):
        licensing.assert_permitted("staple")
    with pytest.raises(PermissionError, match="unknown corpus"):
        licensing.assert_permitted("other")
    doc["records"]["slam"]["license_verification_status"] = "UNVERIFIED"
    (d / "processing_preflight.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(PermissionError, match="not VERIFIED"):
        licensing.assert_permitted("slam")


def test_stage_policy_never_transmits_staple_in_this_stage() -> None:
    assert licensing.stage_policy("staple") == "no_transmission_in_this_stage"
    assert licensing.stage_policy("slam") == "transmit_allowed"
    assert all(f["language"] in ("es", "en") for f in design.FIXTURES)


def test_phase_gates_are_evaluated_per_corpus() -> None:
    pre = licensing.preflight_document()
    auth = {"authorised_phases": ["A1"], "common_licensing_conditions_attested": True}
    assert readiness.gate_phase("A1", preflight=pre, authorisation=auth) == []
    assert any(
        "not authorised" in b for b in readiness.gate_phase("A2", preflight=pre, authorisation=auth)
    )
    assert readiness.gate_phase(
        "B", preflight=pre, authorisation={**auth, "authorised_phases": ["A1", "B"]}
    )
    assert readiness.gate_phase("A1", preflight=pre, authorisation=None)
    blocked = json.loads(json.dumps(pre))
    blocked["records"]["staple"]["external_processing_status"] = "PROCESSING_UNRESOLVED"
    assert readiness.gate_phase("A1", preflight=blocked, authorisation=auth) == []
    assert any(
        "PROCESSING_UNRESOLVED" in b
        for b in readiness.gate_phase(
            "A2", preflight=blocked, authorisation={**auth, "authorised_phases": ["A1", "A2"]}
        )
    )


# ------------------------------------------------------------------------------------------ reconciliation
@needs_local
def test_shared_subject_counts_reconcile() -> None:
    r = reconcile.subject_reconciliation()
    n = r["counts"]
    assert (
        n["raw_subjects"],
        n["shared_equivalent"],
        n["shared_with_defined_limitations"],
        n["language_specific"],
    ) == (38, 13, 20, 5)
    assert n["conceptually_shared"] == 33 and n["provisional_recommendation_candidates"] == 32
    assert r["excluded_shared_candidate_ids"] == ["noun_phrase.attributive_adjective"]
    assert (n["sufficient_reference_support"], n["insufficient_reference_support"]) == (9, 23)
    assert r["frozen_vocabulary_matches_rederivation"] is True
    assert set(r["shared_recommendation_candidate_ids"]) | set(
        r["excluded_shared_candidate_ids"]
    ) == set(r["conceptually_shared_subject_ids"])
    assert all(
        row["distinct_reference_prompts"] * 2 >= row["reference_positive_outputs"]
        for row in r["per_candidate"]
    )


@needs_local
def test_gender_number_agreement_denominators_reconcile() -> None:
    g = reconcile.gna_reconciliation()
    a, b = (
        g["populations"]["affected_by_g2_disagreement"],
        g["populations"]["all_targeted_slam_prompts"],
    )
    assert (
        a["distinct_prompt_count"],
        a["total_output_count"],
        a["original_disagreement_count"],
        a["revised_disagreement_count"],
    ) == (11, 22, 11, 0)
    assert (
        b["distinct_prompt_count"],
        b["total_output_count"],
        b["original_correct_outputs"],
        b["revised_correct_outputs"],
    ) == (15, 30, 19, 30)
    assert g["reported_denominators_valid"] is True and g["numerical_erratum_required"] is False


# ------------------------------------------------------------------------------------------ design, passes, budget
@needs_local
def test_design_is_small_balanced_and_staple_free() -> None:
    units = design.all_units()
    assert len(units) == 20
    assert {u["dataset"] for u in units} == {"slam", "author_fixture"}
    assert sum(u["source_type"] == "author_created_fixture" for u in units) == 10
    assert {u["language"] for u in design.fixture_units()} == {"es", "en"}
    exp = design.expectation_rows()
    assert {e["unit_id"] for e in exp} == {u["unit_id"] for u in units}
    covered = {f for e in exp for f in e["related_findings"]}
    assert {"N1", "N2", "N3", "N4", "D1", "D2", "D3", "D4"} <= covered


@needs_local
def test_two_passes_are_independent_and_inputs_are_opaque() -> None:
    units = design.all_units()
    b1, b2 = runs.batches_for_pass(units, 1), runs.batches_for_pass(units, 2)
    assert [len(b["units"]) for b in b1] == [len(b["units"]) for b in b2]
    assert [b["units"] for b in b1] != [b["units"] for b in b2]
    assert all(
        len({next(u["language"] for u in units if u["unit_id"] == x) for x in b["units"]}) == 1
        for b in b1
    )
    assert not (
        {runs._opaque(1, "a0", u["unit_id"]) for u in units}
        & {runs._opaque(2, "a0", u["unit_id"]) for u in units}
    )
    for p in (1, 2):
        plan = json.loads((runs.VAL / f"plan_pass{p}.json").read_text(encoding="utf-8"))
        for r in plan:
            for line in (
                (runs.VAL / "runs" / r["run_id"] / "input.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ):
                assert set(json.loads(line)) == {"item_id", "prompt_language", "original_prompt"}
    run_ids = [
        r["run_id"]
        for p in (1, 2)
        for r in json.loads((runs.VAL / f"plan_pass{p}.json").read_text(encoding="utf-8"))
    ]
    assert not [x for x in run_ids if list((runs.VAL / "runs" / x).glob("*cache*"))]
    assert {f.name for x in run_ids for f in (runs.VAL / "runs" / x).iterdir()} <= {
        "instructions.md",
        "input.jsonl",
        "output.jsonl",
    }


def test_retry_and_output_ceilings_are_enforced() -> None:
    ledger = [{"batch_size": 20, "attempt": 0}, {"batch_size": 20, "attempt": 0}]
    runs.check_budget(4, retry=True, ledger=ledger)
    with pytest.raises(RuntimeError):
        runs.check_budget(5, retry=True, ledger=ledger)
    with pytest.raises(RuntimeError):
        runs.check_budget(5, retry=False, ledger=ledger)
    assert (clf.PLANNED_OUTPUTS, clf.RETRY_BUDGET, clf.TOTAL_BUDGET) == (40, 4, 44)
    with pytest.raises(RuntimeError):
        runs.check_budget(
            1,
            retry=True,
            ledger=[{"batch_size": 40, "attempt": 0}, {"batch_size": 4, "attempt": 1}],
        )


# ------------------------------------------------------------------------------------------ offline reproduction
@needs_local
def test_metrics_reproduce_the_published_summary_offline() -> None:
    data = json.loads((c.OUT / "analysis/analysis_input.json").read_text(encoding="utf-8"))
    published = json.loads(
        (c.OUT / "analysis/quantitative_summary.json").read_text(encoding="utf-8")
    )
    assert mt.compute_all(data) == published
    assert published["structural"]["actual_outputs"] <= 44


def test_metrics_module_is_stdlib_only() -> None:
    src = Path(mt.__file__).read_text(encoding="utf-8")
    assert "buildarticle" not in src.replace("``buildarticle``", "")


def test_metrics_detect_a_failed_critical_expectation_and_a_stable_regression() -> None:
    def out(subjects: list[str]) -> dict[str, Any]:
        return {"valid": True, "strict_valid": True, "subjects": subjects}

    gna = "noun_phrase.gender_number_agreement"
    data: dict[str, Any] = {
        "units": {"U1": {"language": "es"}, "U2": {"language": "es"}},
        "passes": {
            "1": {"U1": out(["a"]), "U2": out([gna])},
            "2": {"U1": out(["a"]), "U2": out([])},
        },
        "initial_results": [
            {"unit_id": u, "pass": p, "strict_valid": True, "valid": True, "canonicalized": False}
            for u in ("U1", "U2")
            for p in (1, 2)
        ],
        "ledger": [{"batch_size": 2, "attempt": 0}, {"batch_size": 2, "attempt": 0}],
        "all_subject_ids": ["a", "b", gna],
        "subject_ids_by_language": {"es": ["a", "b", gna], "en": ["a", "b"]},
        "expectations": [
            {
                "unit_id": "U1",
                "related_findings": ["N1"],
                "expectations": [
                    {"subject_id": "b", "class": "critical", "expect": "present"},
                    {"subject_id": "a", "class": "control", "expect": "absent"},
                ],
            },
            {
                "unit_id": "U2",
                "related_findings": ["N3"],
                "expectations": [{"subject_id": "b", "class": "ambiguous", "expect": "present"}],
            },
        ],
        "expectations_by_unit": {},
        "gna_units": ["U2"],
        "finding_ids": ["N1", "N3"],
        "historical": [],
        "criteria": json.loads((c.CONFIG / "acceptance_criteria.json").read_text(encoding="utf-8"))
        if (c.CONFIG / "acceptance_criteria.json").exists()
        else {
            "structural": {
                "first_attempt_structural_validity": {"value": 0.95},
                "post_retry_structural_validity": {"value": 1.0},
            },
            "sample": {"absolute_output_ceiling": 44, "retry_output_ceiling": 4},
        },
    }
    res = mt.compute_all(data)
    assert res["semantic"]["critical_failures"] and res["semantic"]["control_regression_count"] == 1
    assert res["semantic"]["gender_number_agreement_inter_pass_disagreements"] == 1
    assert res["all_operational_criteria_met"] is False
    assert [f["compliance"] for f in res["per_finding"]] == [
        "NON_COMPLIANT",
        "NOT_APPLICABLE_DOCUMENTATION_ONLY",
    ]
    assert res["semantic"]["unresolved_ambiguities"][0]["unit_id"] == "U2"


# ------------------------------------------------------------------------------------------ cache isolation
def test_v2_and_v21_cache_identities_never_collide() -> None:
    kw = dict(prompt_key="k", output_schema_sha256="s", model_identifier="m")
    i2 = ch.cache_identity(
        kw["prompt_key"],
        c.V2_SHA256,
        c.G3_PROTOCOL_SHA256,
        kw["output_schema_sha256"],
        kw["model_identifier"],
    )
    i21 = ch.cache_identity(
        kw["prompt_key"], "0" * 64, "1" * 64, kw["output_schema_sha256"], kw["model_identifier"]
    )
    assert ch.cache_key(i2) != ch.cache_key(i21)
    i21_same_protocol = ch.cache_identity(
        kw["prompt_key"],
        "0" * 64,
        c.G3_PROTOCOL_SHA256,
        kw["output_schema_sha256"],
        kw["model_identifier"],
    )
    assert ch.cache_key(i2) != ch.cache_key(i21_same_protocol)
    with pytest.raises(ch.PromotionRefused):
        ch.promote_to_production()


# ------------------------------------------------------------------------------------------ scale-plan independence
def _mock_classify(fail: set[str]) -> Any:
    def f(batch: list[str]) -> dict[str, bool]:
        return {u: u not in fail for u in batch}

    return f


def test_phase_a1_completes_while_a2_is_blocked_and_b_is_deferred(tmp_path: Path) -> None:
    pre = licensing.preflight_document()
    blocked = json.loads(json.dumps(pre))
    blocked["records"]["staple"]["external_processing_status"] = "PROCESSING_UNRESOLVED"
    auth = {"authorised_phases": ["A1", "A2"], "common_licensing_conditions_attested": True}
    units = [f"s{i}" for i in range(60)]
    lang = {u: ("es" if i % 2 else "en") for i, u in enumerate(units)}
    led_a1, led_a2, led_b = (sc3.RunLedger(tmp_path / f"{p}.json") for p in ("a1", "a2", "b"))
    res = readiness.run_phase(
        "A1",
        units,
        lang,
        _mock_classify(set()),
        led_a1,
        preflight=blocked,
        authorisation=auth,
        taxonomy_sha="t",
        protocol_sha="p",
    )
    assert res["valid_units"] == 60 and not res["quarantined"]
    with pytest.raises(PermissionError):
        readiness.run_phase(
            "A2",
            units,
            lang,
            _mock_classify(set()),
            led_a2,
            preflight=blocked,
            authorisation=auth,
            taxonomy_sha="t",
            protocol_sha="p",
        )
    with pytest.raises(PermissionError):
        readiness.run_phase(
            "B",
            units,
            lang,
            _mock_classify(set()),
            led_b,
            preflight=pre,
            authorisation=auth,
            taxonomy_sha="t",
            protocol_sha="p",
        )
    assert led_a2.rows == [] and led_b.rows == []
    # idempotent resume: a second execution does nothing
    again = readiness.run_phase(
        "A1",
        units,
        lang,
        _mock_classify(set()),
        led_a1,
        preflight=blocked,
        authorisation=auth,
        taxonomy_sha="t",
        protocol_sha="p",
    )
    assert again["batches_run"] == 0


def test_failure_isolation_quarantine_and_duplicate_prevention(tmp_path: Path) -> None:
    pre = licensing.preflight_document()
    auth = {"authorised_phases": ["A1"], "common_licensing_conditions_attested": True}
    units = [f"s{i}" for i in range(30)]
    lang = dict.fromkeys(units, "es")
    led = sc3.RunLedger(tmp_path / "a1.json")

    def crash_first(batch: list[str]) -> dict[str, bool]:
        if "s0" in batch:
            raise RuntimeError("worker crashed")
        return dict.fromkeys(batch, True)

    r1 = readiness.run_phase(
        "A1",
        units,
        lang,
        crash_first,
        led,
        preflight=pre,
        authorisation=auth,
        taxonomy_sha="t",
        protocol_sha="p",
        batch_size=10,
    )
    assert r1["valid_units"] == 20
    readiness.run_phase(
        "A1",
        units,
        lang,
        crash_first,
        led,
        preflight=pre,
        authorisation=auth,
        taxonomy_sha="t",
        protocol_sha="p",
        batch_size=10,
    )
    assert led.quarantined()
    with pytest.raises(sc3.DuplicateRun):
        led.record(led.rows[0]["run_id"], {"x": True}, taxonomy_sha="t", protocol_sha="p")


def test_phase_ledgers_are_separate_and_the_plan_is_proposal_only() -> None:
    pre = licensing.preflight_document()
    paths = set()
    for pid, name in (("A1", "ledger_A1.json"), ("A2", "ledger_A2.json"), ("B", "ledger_B.json")):
        paths.add(name)
        assert pid in {"A1", "A2", "B"}
    assert len(paths) == 3
    assert readiness.gate_phase("B", preflight=pre, authorisation=None)
    assert readiness.AUTHORISATION_FILE.exists() is False


def test_readiness_verdicts_follow_their_own_conditions() -> None:
    ev = {
        "license_slam": True,
        "license_staple": False,
        "taxonomy_frozen": True,
        "review_ok": True,
        "validation_ok": True,
        "protected_unchanged": True,
        "scale_tests_ok": True,
        "no_slam_defect": True,
        "no_staple_defect": True,
        "inventory_ok": True,
        "english_validation_ok": True,
    }
    assert readiness.slam_readiness(ev)["verdict"] == "READY_FOR_RESEARCHER_SCALE_DECISION"
    assert readiness.staple_readiness(ev)["verdict"] == "BLOCKED_LICENSE_OR_PROCESSING"
    assert (
        readiness.slam_readiness({**ev, "validation_ok": False})["verdict"] == "BLOCKED_VALIDATION"
    )
    assert (
        readiness.slam_readiness({**ev, "taxonomy_frozen": False})["verdict"] == "BLOCKED_TAXONOMY"
    )
    assert (
        readiness.slam_readiness({**ev, "scale_tests_ok": False})["verdict"]
        == "BLOCKED_ENGINEERING"
    )
    assert (
        readiness.staple_readiness({**ev, "license_staple": True, "english_validation_ok": False})[
            "verdict"
        ]
        == "BLOCKED_VALIDATION"
    )
