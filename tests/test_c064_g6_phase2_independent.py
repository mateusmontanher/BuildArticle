"""Unit tests for the Agent Q independent-check helpers (synthetic inputs only)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/g6_phase2_independent_check.py"
REPORTS = SCRIPT.parents[1] / "data/reports"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("agent_q_independent_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


q = _load()


def test_key_words_and_forbidden_keys() -> None:
    assert q.key_words("candidate_subjects") == {"candidate", "subjects"}
    assert q.key_words("studentRef") == {"student", "ref"}
    for key in (
        "student_id",
        "days",
        "userHistory",
        "event",
        "s0_rank",
        "countries",
        "test-split",
        "timestamp_time",
        "Frequency",
    ):
        assert q.is_forbidden_key(key), key
    for key in (
        "candidate_subjects",
        "update",
        "detector_positions",
        "incorrect_positions",
        "reference_tokens",
        "dependents",
        "taxonomy_sha256",
        "limitations",
    ):
        assert not q.is_forbidden_key(key), key


def test_forbidden_key_paths_walks_nested_lists() -> None:
    payload = {"a": [{"b": 1}, {"user_id": 2}], "c": {"d": {"days": 3}}}
    assert q.forbidden_key_paths(payload) == ["a.user_id", "c.d.days"]
    assert q.forbidden_key_paths({"candidate": [{"form": "x"}]}) == []


def _payload() -> dict[str, Any]:
    return {
        "schema": "s",
        "protocol_version": "p",
        "taxonomy_version": "t",
        "taxonomy_sha256": "h",
        "task": "k",
        "source_language": "es",
        "reference_language": "en",
        "exercise_format": "reverse_translate",
        "source_prompt": "Ella tiene un libro.",
        "reference_tokens": [
            {"i": 0, "form": "She", "pos": "PRON", "morph": "", "rel": "nsubj", "head": 1},
            {"i": 1, "form": "has", "pos": "VERB", "morph": "", "rel": "ROOT", "head": None},
        ],
        "error_mask": [0, 1],
        "incorrect_positions": [1],
        "neighbourhoods": [{"incorrect": 1, "governor": None, "dependents": [0], "siblings": []}],
        "candidate_subjects": [
            {
                "subject_id": "x.y",
                "name": "n",
                "definition": "d",
                "english_criteria": "e",
                "spanish_criteria": "s",
                "equivalence_status": "q",
                "limitations": "l",
                "correspondence_prior": "c",
                "detector_positions": [1],
            }
        ],
    }


def test_payload_shape_accepts_conforming_and_rejects_violations() -> None:
    assert q.payload_shape_errors(_payload()) == []
    extra = {**_payload(), "student_ref": "s1"}
    assert "top_level_keys" in q.payload_shape_errors(extra)
    assert "forbidden_key_word" in q.payload_shape_errors(extra)
    floaty = _payload()
    floaty["candidate_subjects"][0]["detector_positions"] = [0.5]
    assert "float_value" in q.payload_shape_errors(floaty)
    wrong = _payload()
    wrong["incorrect_positions"] = [0]
    assert q.payload_shape_errors(wrong) == ["incorrect_positions"]
    out_of_range = _payload()
    out_of_range["candidate_subjects"][0]["detector_positions"] = [7]
    assert q.payload_shape_errors(out_of_range) == ["detector_position_range"]


def test_id_value_hits_exact_and_token_level() -> None:
    needles = {"STU-1", "evt_9"}
    node = {"a": "STU-1", "b": ["see 'evt_9' here", "STU-10"], "c": {"d": 3}}
    assert q.id_value_hits(node, needles) == 2
    assert q.id_value_hits({"a": "xSTU-1x"}, needles) == 0
    assert q.text_token_hits("ref (STU-1), done", needles) == 1


def test_bounded_and_sentence_hits_respect_word_boundaries() -> None:
    grouped = q.group_by_length({"abc12", "zz"})
    assert sorted(q.bounded_hits("id abc12 here", grouped)) == [5]
    assert q.bounded_hits("xabc12 abc123 zzz", grouped) == []
    index = q.first_word_index({"She has a book .", "I am"})
    text = "quoted: She has a book . and I am here; Iam not; I amused"
    assert sorted(q.sentence_hits(text, index)) == [4, 16]
    assert q.sentence_hits("She has a books", index) == []


def test_affirmative_claims_ignore_negated_statements() -> None:
    text = (
        "Nada foi enviado ao provedor.\n"
        "O protocolo foi congelado no Gate A.\n"
        "The methodology was not validated.\n"
        "External inference was executed yesterday.\n"
        "Nenhuma evidência restrita\nfoi transmitida; chamadas concluídas não se repetem.\n"
        "Then we ran the pilot.\n"
    )
    assert q.affirmative_claims(text) == [2, 4, 7]


def test_final_status_requires_unqualified_final_word() -> None:
    assert q.final_status("FROZEN")
    assert q.final_status("EXECUTED_COMPLETE")
    for value in (
        "PROPOSAL_NOT_FROZEN",
        "PRELIMINARY_FROZEN",
        "NO_SPEND_AUTHORIZED",
        "MEASURED_LOCALLY_NOT_TRANSMITTED",
        "PASS",
        "SCENARIO",
    ):
        assert not q.final_status(value), value


def test_my_allocate_respects_total_floors_and_caps() -> None:
    sizes = {"a": (100, 10000), "b": (3, 4), "c": (50, 400), "d": (0, 0)}
    alloc = q.my_allocate(sizes, 40, 4)
    assert sum(alloc.values()) == 40
    assert alloc["b"] == 3 and alloc["d"] == 0
    assert alloc["a"] > alloc["c"] >= 4
    assert q.my_allocate({"a": (2, 5)}, 10, 4) == {"a": 2}


def test_plan_numbers_and_usd_string() -> None:
    from fractions import Fraction

    assert q.plan_numbers(431, Fraction(1, 10), Fraction(1, 20)) == (44, 453, 475, 430)
    assert q.usd_string(58447872) == "0.058447872"
    assert q.usd_string(1_307_443_200) == "1.307443200"


def test_own_decision_and_class_definitions() -> None:
    assert q.own_class(()) == "NO_SOURCE_SUBJECTS"
    assert q.own_class(("CORRECT_SUPPORTED_CANDIDATE",) * 2) == "ALL_SUBJECTS_CANDIDATE"
    assert q.own_class(("CORRECT_SUPPORTED_CANDIDATE", "NOT_PRESERVED")) == "PARTIALLY_CANDIDATE"
    assert q.own_class(("NOT_PRESERVED", "NOT_PRESERVED")) == "SOURCE_ONLY_PROPERTIES_ONLY"
    assert q.own_class(("NOT_PRESERVED", "REQUIRES_SEMANTIC")) == "NO_DEFENSIBLE_SUBJECT"
    request = q.synthetic_request()
    tokens, mask = request.tokens, request.error_mask
    assert q.own_decision("verb_forms.copula_selection", tokens, mask) == "NOT_PRESERVED"
    assert q.own_decision("prepositions.verb_governed", tokens, mask) == "REQUIRES_SEMANTIC"
    assert q.own_decision("tense_aspect.present_simple", tokens, mask) == "CONSTRUCTION_HAS_ERROR"
    assert q.own_decision("determiners.articles", tokens, mask) == "CORRECT_SUPPORTED_CANDIDATE"
    assert q.own_decision("questions.wh_questions", tokens, mask) == "NO_CONSTRUCTION_IN_REFERENCE"
    assert q.own_decision("not.a_subject", tokens, mask) == "UNKNOWN_SUBJECT"


def test_contract_positive_control_and_one_rejection() -> None:
    accepted, code = q.try_accept(q.synthetic_request(), q.base_output())
    assert accepted and code == "accepted"
    names = {name for name, _, _ in q.adversarial_cases()}
    assert {"missing_subject", "fabricated_justification", "silent_unexplained_error"} <= names


@pytest.mark.skipif(
    not (REPORTS / "c064_g6_phase2_assessability_local.json").is_file(),
    reason="public Phase II reports absent",
)
def test_restricted_checks_pass_on_a_context_mirroring_the_reports() -> None:
    assess = json.loads((REPORTS / "c064_g6_phase2_assessability_local.json").read_text("utf-8"))
    strata = json.loads((REPORTS / "c064_g6_phase2_correct_strata.json").read_text("utf-8"))
    incidence: dict[str, dict[str, int]] = {}
    incidence_events: dict[str, dict[str, int]] = {}
    for kind in ("correct", "error"):
        table = assess[f"subject_decisions_{kind}"]
        incidence[kind] = {
            s: sum(v for k, v in c.items() if k.startswith("patterns:")) for s, c in table.items()
        }
        incidence_events[kind] = {
            s: sum(v for k, v in c.items() if k.startswith("events:")) for s, c in table.items()
        }
    from collections import Counter

    ctx = {
        "counts": Counter(
            {
                "events": 535638,
                "quarantined_events": 12904,
                "usable_error_events": 134980,
                "usable_correct_events": 387754,
                "unique_error_patterns": 22079,
                "unique_correct_patterns": 7434,
                "store_digest_matches": 1,
            }
        ),
        "students": 1815,
        "population_fp": assess["correct_population_fingerprint"],
        "strata": strata["strata"],
        "classes": assess["correct_event_classes"],
        "partial": assess["correct_patterns_with_partial_prior_candidate"],
        "workload": assess["correct_semantic_workload"],
        "tables": {k: assess[f"subject_decisions_{k}"] for k in ("correct", "error")},
        "incidence": incidence,
        "incidence_events": incidence_events,
        "payload_stats": {"built": 29513},
        "patterns_total": 29513,
        "scan": {
            "student_ref": [],
            "event_id": [],
            "reference_sentence": [],
            "source_prompt_advisory": [],
        },
        "texts_scanned": 3,
    }
    results = q.restricted_checks(ctx)
    assert [name for name, (ok, _), _ in results if not ok] == []
    ctx["scan"]["event_id"] = [12]
    ctx["payload_stats"] = {"built": 29512, "build_failure:ValueError": 1}
    failed = {name for name, (ok, _), _ in q.restricted_checks(ctx) if not ok}
    assert failed == {
        "restricted_docs_reports_exact_value_scan",
        "restricted_all_payloads_minimized_and_id_free",
    }
