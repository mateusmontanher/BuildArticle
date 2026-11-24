"""C0.6.4 G2 tests: shared taxonomy, source-only classifier contract, validation, cache and retry control.

Everything runs on fixtures and mocked classifier outputs; no test performs model inference.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g2 import diagnostics as dg
from buildarticle.data.c064.g2 import metrics as mt
from buildarticle.data.c064.g2 import protocol as pr
from buildarticle.data.c064.g2 import runs as rn
from buildarticle.data.c064.g2 import subjects as sj
from buildarticle.data.c064.g2 import taxonomy as tx

TAX = tx.build()
TAX_SHA = tx.taxonomy_sha256(TAX)
ALL_IDS = frozenset(s["subject_id"] for s in tx.all_subjects(TAX))
ES_IDS = tx.subject_ids_for(TAX, "es")
EN_IDS = tx.subject_ids_for(TAX, "en")


def validate(raw: Any, prompt: str, lang: str = "es", item_id: str = "x1") -> pr.Validated:
    item = pr.worker_item(item_id, lang, prompt)
    return pr.validate_item(
        raw,
        item,
        ES_IDS if lang == "es" else EN_IDS,
        ALL_IDS,
        taxonomy_version=sj.VERSION,
        taxonomy_sha256=TAX_SHA,
    )


# ----------------------------------------------------------------------------------------- taxonomy
def test_shared_taxonomy_preserves_the_38_historical_ids() -> None:
    assert len(ALL_IDS) == 38
    assert frozenset(tx.load_historical()) == ALL_IDS


def test_shared_vocabulary_language_views() -> None:
    assert ES_IDS == ALL_IDS
    spanish_only = {
        s["subject_id"] for s in tx.all_subjects(TAX) if s["applicable_languages"] == ["es"]
    }
    assert spanish_only and not spanish_only & EN_IDS
    assert ALL_IDS - spanish_only == EN_IDS
    assert "modality_mood.subjunctive" not in tx.render_language_view(TAX, "en")
    assert "modality_mood.subjunctive" in tx.render_language_view(TAX, "es")


def test_status_rules_and_recommendation_consistency() -> None:
    for s in tx.all_subjects(TAX):
        assert s["cross_language_equivalence_status"] in sj.STATUSES
        if s["cross_language_equivalence_status"] in ("language_specific", "requires_revision"):
            assert s["recommendation_candidate"] == "not_candidate"
        assert s["historical_subject_mapping"]["change_type"] in sj.CHANGE_TYPES
        if s["applicable_languages"] == ["es"]:
            assert s["cross_language_equivalence_status"] == "language_specific"
    summary = tx.migration_summary(TAX)
    total = sum(
        summary[k]
        for k in (
            "shared_equivalent",
            "shared_with_defined_limitations",
            "language_specific",
            "requires_revision",
        )
    )
    assert total == summary["new_subject_count"] == 38


def test_taxonomy_hash_is_deterministic_and_lf_normalised() -> None:
    assert tx.taxonomy_sha256(tx.build()) == TAX_SHA
    text = tx.taxonomy_json_text(TAX)
    assert tx.sha256_lf(text.replace("\n", "\r\n").encode()) == tx.sha256_lf(text.encode())


def test_building_taxonomy_leaves_historical_taxonomy_untouched() -> None:
    before = tx.HISTORICAL_PATH.read_bytes()
    tx.build()
    assert tx.HISTORICAL_PATH.read_bytes() == before


def test_diagnostic_expectations_reference_valid_applicable_subjects() -> None:
    assert len(dg.PAIRS) == 12 and len(dg.suite_rows()) == 24
    for e in dg.expected_rows():
        ids = ES_IDS if e["prompt_language"] == "es" else EN_IDS
        assert set(e["expected_core"]) <= ids, e["diagnostic_id"]
        assert not set(e["expected_core"]) & set(e["expected_absent"]), e["diagnostic_id"]


# ----------------------------------------------------------------------------------- input contract
def test_input_contract_spanish_and_english() -> None:
    es = pr.build_input("es", "No tengo dinero.")
    assert es == {"prompt_language": "es", "original_prompt": "No tengo dinero."}
    en = pr.worker_item("a1", "en", "I do not have money.")
    pr.assert_clean_input(en)
    assert set(en) == pr.INPUT_KEYS


@pytest.mark.parametrize("field", sorted(pr.FORBIDDEN_INPUT_KEYS))
def test_target_reference_outcome_history_and_identity_fields_are_rejected(field: str) -> None:
    rec = {**pr.worker_item("a1", "es", "Hola."), field: "leak"}
    with pytest.raises(ValueError):
        pr.assert_clean_input(rec)


def test_missing_input_and_unsupported_language_are_distinct_failures() -> None:
    assert pr.input_problem("es", "") == "missing_input"
    assert pr.input_problem("es", None) == "missing_input"
    assert pr.input_problem("fr", "Bonjour.") == "unsupported_language"
    assert pr.input_problem("en", "Hello.") is None


def test_classification_prompt_contains_core_directive_and_no_forbidden_inputs() -> None:
    text = (rn.CONFIG / "source_only_prompt.txt").read_text(encoding="utf-8")
    assert text.startswith("Identify all taxonomy contents present in the exercise prompt.")
    assert "Use only the original prompt as linguistic evidence." in text
    assert "If none of the taxonomy contents are present, return none." in text
    for word in ("reference_answer", "student_answer", "accepted_translations", "outcome"):
        assert word not in text


# ------------------------------------------------------------------------------------- validation
def test_valid_multilabel_output_gets_derived_offsets() -> None:
    prompt = "Yo no tengo dinero."
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "negation.sentential_negation", "evidence": [{"text": "no"}]},
            {"subject_id": "pronouns.subject_pronouns", "evidence": [{"text": "Yo"}]},
            {"subject_id": "tense_aspect.present_simple", "evidence": [{"text": "tengo"}]},
        ],
    }
    v = validate(raw, prompt)
    assert v.ok and v.record
    spans = {s["subject_id"]: s["evidence"][0] for s in v.record["subjects"]}
    for sid, e in spans.items():
        assert prompt[e["start"] : e["end"]] == e["text"], sid
    assert spans["pronouns.subject_pronouns"]["start"] == 0
    assert pr.subject_set(v.record) == frozenset(
        {
            "negation.sentential_negation",
            "pronouns.subject_pronouns",
            "tense_aspect.present_simple",
        }
    )


def test_valid_empty_classification_and_none_semantics() -> None:
    v = validate({"item_id": "x1", "status": "none", "subjects": []}, "Hola.")
    assert v.ok and pr.subject_set(v.record) == frozenset()
    assert not validate(
        {
            "item_id": "x1",
            "status": "none",
            "subjects": [
                {"subject_id": "negation.sentential_negation", "evidence": [{"text": "no"}]}
            ],
        },
        "no",
    ).ok
    assert not validate({"item_id": "x1", "status": "classified", "subjects": []}, "Hola.").ok
    assert pr.subject_set(None) is None  # a missing output is never a valid empty set


def test_unknown_duplicate_and_inapplicable_subjects_are_rejected() -> None:
    ev = [{"text": "no"}]
    unknown = validate(
        {
            "item_id": "x1",
            "status": "classified",
            "subjects": [{"subject_id": "made.up", "evidence": ev}],
        },
        "No voy.",
    )
    assert not unknown.ok and unknown.kind == "invalid_schema"
    dup = validate(
        {
            "item_id": "x1",
            "status": "classified",
            "subjects": [{"subject_id": "negation.sentential_negation", "evidence": ev}] * 2,
        },
        "No voy.",
    )
    assert not dup.ok
    inapplicable = validate(
        {
            "item_id": "x1",
            "status": "classified",
            "subjects": [{"subject_id": "modality_mood.subjunctive", "evidence": [{"text": "go"}]}],
        },
        "I go.",
        "en",
    )
    assert not inapplicable.ok and "not applicable" in inapplicable.errors[0]


def test_unsupported_fields_and_wrong_item_id_are_rejected() -> None:
    base = {"item_id": "x1", "status": "none", "subjects": []}
    assert not validate({**base, "notes": "x"}, "Hola.").ok
    assert not validate({**base, "item_id": "other"}, "Hola.").ok
    bad_ev = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "negation.sentential_negation", "evidence": [{"text": "no", "start": 0}]}
        ],
    }
    assert not validate(bad_ev, "no").ok


def test_invalid_evidence_span_is_rejected_and_typed() -> None:
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {"subject_id": "negation.sentential_negation", "evidence": [{"text": "nunca"}]}
        ],
    }
    v = validate(raw, "No tengo dinero.")
    assert not v.ok and v.kind == "invalid_evidence"
    # case-sensitive verbatim rule: 'no' is not the prompt's 'No'
    raw["subjects"][0]["evidence"] = [{"text": "no"}]  # type: ignore[index]
    assert validate(raw, "No tengo dinero.").kind == "invalid_evidence"


def test_unicode_and_accented_text_is_handled_with_nfc() -> None:
    prompt = "¿Qué quieres, niño?"
    decomposed = "Qué"  # 'Qué' with a combining acute accent
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [{"subject_id": "questions.wh_questions", "evidence": [{"text": decomposed}]}],
    }
    v = validate(raw, prompt)
    assert v.ok and v.record
    e = v.record["subjects"][0]["evidence"][0]
    assert prompt[e["start"] : e["end"]] == "Qué"


def test_noncontiguous_evidence_and_repeated_text_use_distinct_spans() -> None:
    prompt = "No quiero ni café ni té."
    raw = {
        "item_id": "x1",
        "status": "classified",
        "subjects": [
            {
                "subject_id": "negation.negative_polarity_words",
                "evidence": [{"text": "ni"}, {"text": "ni"}],
            }
        ],
    }
    v = validate(raw, prompt)
    assert v.ok and v.record
    spans = [(e["start"], e["end"]) for e in v.record["subjects"][0]["evidence"]]
    assert len(set(spans)) == 2 and all(prompt[a:b] == "ni" for a, b in spans)
    assert v.record["subjects"][0]["evidence"][0]["occurrences_in_prompt"] == 2


def test_prompt_identity_is_preserved_by_opaque_item_id() -> None:
    raw = {"item_id": "x2", "status": "none", "subjects": []}
    assert not validate(raw, "Hola.", item_id="x1").ok  # an output for another item is not accepted


# ----------------------------------------------------------------------------------------- cache
IDENT = dict(
    prompt_key="pk",
    taxonomy_sha256="t",
    classification_protocol_sha256="p",
    output_schema_sha256="s",
    model_identifier="m",
)


def test_cache_key_isolates_every_version_component() -> None:
    base = ch.cache_key(ch.cache_identity(**IDENT))
    assert base == ch.cache_key(ch.cache_identity(**IDENT))
    for field in IDENT:
        changed = {**IDENT, field: IDENT[field] + "x"}
        assert ch.cache_key(ch.cache_identity(**changed)) != base, field
    with pytest.raises(ValueError):
        ch.cache_key({"prompt_key": "pk"})


def test_cache_roundtrip_conflict_and_protected_roots(tmp_path: Path) -> None:
    cache = ch.ClassificationCache(tmp_path / "m1_1_c064_g2" / "cache")
    ident = ch.cache_identity(**IDENT)
    assert cache.get(ident) is None
    cache.put(ident, {"status": "none"})
    assert cache.get(ident)["record"] == {"status": "none"}  # type: ignore[index]
    cache.put(ident, {"status": "none"})  # idempotent
    with pytest.raises(FileExistsError):
        cache.put(ident, {"status": "classified"})
    with pytest.raises(ValueError):
        ch.ClassificationCache(tmp_path / "m1_1_c063" / "cache")


def test_independent_repetitions_bypass_the_cache(tmp_path: Path) -> None:
    cache = ch.ClassificationCache(tmp_path / "m1_1_c064_g2" / "cache")

    def ident(pk: str) -> dict[str, str]:
        return ch.cache_identity(**{**IDENT, "prompt_key": pk})

    cache.put(ident("a"), {"status": "none"})
    hits, misses = ch.plan_inference(["a", "b", "a"], ident, cache, bypass_cache=False)
    assert set(hits) == {"a"} and misses == ["b"]
    hits, misses = ch.plan_inference(["a", "b"], ident, cache, bypass_cache=True)
    assert hits == {} and misses == ["a", "b"]  # a first pass can never feed a second pass


def test_items_sharing_a_prompt_reuse_one_classification_and_remain_distinct() -> None:
    mapping = {"item1": "pk1", "item2": "pk1", "item3": "pk2"}
    assoc = ch.associate_items(mapping, {"pk1": {"status": "none"}})
    assert assoc["item1"] is assoc["item2"] and assoc["item3"] is None and len(assoc) == 3


def test_promotion_to_production_is_refused() -> None:
    with pytest.raises(ch.PromotionRefused):
        ch.promote_to_production({"anything": 1})


# --------------------------------------------------------------- run orchestration, retries, replay
@pytest.fixture()
def pilot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "pilot"
    (root / "sample").mkdir(parents=True)
    (root / "diagnostics").mkdir()
    prompts = [
        {
            "pilot_id": f"PL{i:03d}",
            "dataset": "slam" if i < 3 else "staple",
            "prompt_key": f"pk{i}",
            "prompt_language": "es" if i < 3 else "en",
            "original_prompt": p,
        }
        for i, p in enumerate(
            [
                "No tengo dinero.",
                "¿Dónde vives?",
                "Ella estaba cansada.",
                "I do not have money.",
                "Where do you live?",
            ]
        )
    ]
    (root / "sample/pilot_prompts.restricted.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in prompts), encoding="utf-8"
    )
    suite = [
        {
            "diagnostic_id": "D01-es",
            "pair_id": "D01",
            "prompt_language": "es",
            "original_prompt": "Ayer compré un libro.",
        },
        {
            "diagnostic_id": "D01-en",
            "pair_id": "D01",
            "prompt_language": "en",
            "original_prompt": "Yesterday I bought a book.",
        },
    ]
    (root / "diagnostics/diagnostic_suite.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in suite), encoding="utf-8"
    )
    monkeypatch.setattr(rn, "PILOT", root)
    monkeypatch.setattr(tx, "load_frozen", lambda *a, **k: TAX)
    return root


def _answer(root: Path, run_id: str, fn: Any) -> None:
    d = root / "runs" / run_id
    lines = []
    for ln in (d / "input.jsonl").read_text(encoding="utf-8").splitlines():
        item = json.loads(ln)
        out = fn(item)
        if out is not None:
            lines.append(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
    (d / "output.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _none(item: dict[str, Any]) -> dict[str, Any]:
    return {"item_id": item["item_id"], "status": "none", "subjects": []}


def test_worker_input_files_contain_only_contract_fields(pilot: Path) -> None:
    plan = rn.prepare_pass(1)
    assert plan
    for r in plan:
        for ln in (
            (pilot / "runs" / r["run_id"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
        ):
            rec = json.loads(ln)
            pr.assert_clean_input(rec)
            assert (
                rec["item_id"].startswith("x")
                and "PL" not in rec["item_id"]
                and "pk" not in rec["item_id"]
            )
        instr = (pilot / "runs" / r["run_id"] / "instructions.md").read_text(encoding="utf-8")
        assert "slam" not in instr.lower() and "staple" not in instr.lower()
    with pytest.raises(FileExistsError):
        rn.prepare_pass(1)


def test_passes_use_different_orderings_and_opaque_ids(pilot: Path) -> None:
    p1, p2 = rn.prepare_pass(1), rn.prepare_pass(2)
    ids1 = {oid for r in p1 for oid in r["item_map"]}
    ids2 = {oid for r in p2 for oid in r["item_map"]}
    assert not ids1 & ids2  # no shared handles between independent passes
    assert {r["run_id"] for r in p1}.isdisjoint({r["run_id"] for r in p2})


def test_ingest_validates_records_keeps_invalid_and_flags_missing(pilot: Path) -> None:
    plan = rn.prepare_pass(1)
    run = next(r for r in plan if r["kind"] == "real" and r["language"] == "es")
    first = {"n": 0}

    def fn(item: dict[str, Any]) -> Any:
        first["n"] += 1
        if first["n"] == 1:
            return None  # missing item output
        if first["n"] == 2:
            return "not json"  # unparsable line
        return {
            "item_id": item["item_id"],
            "status": "classified",
            "subjects": [
                {"subject_id": "negation.sentential_negation", "evidence": [{"text": "zzz"}]}
            ],
        }

    _answer(pilot, run["run_id"], fn)
    row = rn.ingest(run["run_id"], observable_model="claude-haiku-test", usage={"duration_ms": 1})
    assert (
        row["outputs_expected"] == 3 and row["outputs_valid"] == 0 and row["unparsable_lines"] == 1
    )
    results = [
        json.loads(x)
        for x in (pilot / "results_initial.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    outcomes = sorted(r["outcome"] for r in results)
    assert outcomes.count("execution_failure") == 2 and outcomes.count("invalid_evidence") == 1
    assert all(r["raw"] is not None for r in results if r["outcome"] == "invalid_evidence")
    with pytest.raises(FileExistsError):
        rn.ingest(run["run_id"], observable_model="x", usage={})


def test_controlled_retry_only_for_technical_failures_and_budget(
    pilot: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = rn.prepare_pass(1)
    for r in (
        plan
    ):  # every item valid, but one valid prediction that is linguistically odd must NOT be retried
        _answer(pilot, r["run_id"], _none)
    victim = plan[0]
    _answer(pilot, victim["run_id"], lambda it: None)  # first run produced nothing
    for r in plan:
        rn.ingest(r["run_id"], observable_model="m", usage={})
    retry_plan = rn.plan_retries(1)
    assert retry_plan and rn.retries_used() == 0
    assert sum(r["batch_size"] for r in retry_plan) == victim["batch_size"]
    assert all(r["attempt"] == 1 for r in retry_plan)
    for r in retry_plan:
        _answer(pilot, r["run_id"], _none)
        rn.ingest(r["run_id"], observable_model="m", usage={})
    assert rn.retries_used() == victim["batch_size"]
    final = rn.final_results(1)
    assert all(r["valid"] for r in final.values())
    assert any(r["attempt"] == 1 for r in final.values())
    assert rn.plan_retries(1) == []  # nothing left to retry
    monkeypatch.setattr(rn, "RETRY_BUDGET", 0)
    plan2 = rn.prepare_pass(2)
    for r in plan2:
        _answer(pilot, r["run_id"], lambda it: None)
        rn.ingest(r["run_id"], observable_model="m", usage={})
    with pytest.raises(RuntimeError, match="retry budget exceeded"):
        rn.plan_retries(2)


def test_offline_replay_is_deterministic(pilot: Path) -> None:
    plan = rn.prepare_pass(1)
    for r in plan:
        _answer(pilot, r["run_id"], _none)
        rn.ingest(r["run_id"], observable_model="m", usage={})
    a = rn.assemble_pass(1)
    b = rn.assemble_pass(1)
    assert a == b and all(x["valid"] and x["outcome"] == "none" for x in a)


# ------------------------------------------------------------------------------------------ metrics
def _unit(kind: str = "real", dataset: str = "slam", lang: str = "es") -> dict[str, Any]:
    return {
        "kind": kind,
        "dataset": dataset,
        "language": lang,
        "prompt_key": "k",
        "prompt_length": 10,
    }


def _rec(subjects: list[str] | None, outcome: str | None = None) -> dict[str, Any]:
    valid = subjects is not None
    return {
        "outcome": outcome
        or ("none" if valid and not subjects else "classified" if valid else "execution_failure"),
        "valid": valid,
        "attempt": None,
        "subjects": subjects,
        "evidence": [],
        "invalid_evidence_strings": 0,
    }


def _data(p1: dict[str, Any], p2: dict[str, Any]) -> dict[str, Any]:
    uids = list(p1)
    return {
        "units": {u: _unit() for u in uids},
        "passes": {"1": p1, "2": p2},
        "initial_valid": {
            "1": {u: p1[u]["valid"] for u in uids},
            "2": {u: p2[u]["valid"] for u in uids},
        },
        "initial_outcome": {
            "1": {u: p1[u]["outcome"] for u in uids},
            "2": {u: p2[u]["outcome"] for u in uids},
        },
        "reference": {},
        "diagnostics_expected": {},
        "taxonomy_status": {
            "a": "shared_equivalent",
            "b": "language_specific",
            "c": "shared_equivalent",
        },
        "subject_languages": {"a": ["es", "en"], "b": ["es"], "c": ["es", "en"]},
    }


def test_agreement_metrics_have_exact_numerators_and_empty_convention() -> None:
    p1 = {"u1": _rec(["a", "b"]), "u2": _rec([]), "u3": _rec(["a"]), "u4": _rec(None)}
    p2 = {"u1": _rec(["a"]), "u2": _rec([]), "u3": _rec(["a"]), "u4": _rec([])}
    row = next(r for r in mt.agreement_by_group(_data(p1, p2)) if r["group"] == "slam_es")
    assert (
        row["valid_paired_outputs"] == 3
    )  # u4 has an invalid pass-1 output: never a valid empty set
    assert row["jointly_empty_pairs"] == 1
    assert (
        row["exact_agreement_incl_empty"]["numerator"] == 2
        and row["exact_agreement_incl_empty"]["denominator"] == 3
    )
    assert (
        row["exact_agreement_excl_empty"]["numerator"] == 1
        and row["exact_agreement_excl_empty"]["denominator"] == 2
    )
    assert row["mean_jaccard_incl_empty"] == round((0.5 + 1.0 + 1.0) / 3, 6)
    assert row["mean_jaccard_excl_empty"] == round((0.5 + 1.0) / 2, 6)
    assert row["first_pass_structural_validity_pass1"]["numerator"] == 3


def test_percentile_linear_interpolation() -> None:
    assert mt.percentile([1, 2, 3, 4], 0.5) == 2.5
    assert mt.percentile([1, 2, 3, 4], 0.9) == pytest.approx(3.7)
    assert mt.percentile([], 0.5) is None
    assert mt.jaccard(frozenset(), frozenset()) == 1.0


def test_coverage_distinguishes_invalid_missing_and_valid_none() -> None:
    p1 = {
        "u1": _rec(["a"]),
        "u2": _rec([]),
        "u3": _rec(None, "invalid_schema"),
        "u4": _rec(None, "execution_failure"),
    }
    row = next(
        r for r in mt.coverage(_data(p1, p1)) if r["group"] == "slam_es" and r["pass"] == "1"
    )
    assert (
        row["classified_count"],
        row["valid_none_count"],
        row["invalid_count"],
        row["missing_count"],
    ) == (1, 1, 1, 1)
    assert (
        row["coverage_rate_structural"]["numerator"] == 2
        and row["shared_subject_coverage"]["numerator"] == 1
    )
