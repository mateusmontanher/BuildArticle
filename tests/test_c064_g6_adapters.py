"""G6.3 adapters on synthetic sentences only (no corpus data, no network, no model)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from buildarticle.data.c064.g6 import adapters as ad
from buildarticle.data.c064.g6 import contract as contract_module
from buildarticle.data.c064.g6.aggregation import attribute_event
from buildarticle.data.c064.g6.contract import (
    PROTOCOL_VERSION,
    Assessability,
    ContractViolation,
    EvidenceKind,
    SubjectDefinition,
    assert_minimized,
    build_payload,
    inference_cache_key,
    payload_fingerprint,
    technical_failure,
    to_attribution_result,
)
from buildarticle.data.c064.g6.evidence import AttributionInput, Token
from buildarticle.data.c064.g6.policies import State

VERB = "verb_morphology.present_tense"
ART = "determiners.indefinite_article"
FORM = "pronouns.formality"
SUBJECTS = (VERB, ART, FORM)

DEFINITIONS = {
    VERB: SubjectDefinition(VERB, "Present tense", "Synthetic: finite present verb form.",
                            "finite present verb", "verbo en presente", "equivalent", "none"),
    ART: SubjectDefinition(ART, "Indefinite article", "Synthetic: indefinite article.",
                           "a/an before a noun", "un/una", "equivalent", "none"),
    FORM: SubjectDefinition(FORM, "Formality", "Synthetic: tú/usted distinction.",
                            "not marked in English", "tú vs usted", "not_preserved",
                            "lost in translation"),
}


def test_contract_accepts_valid_payload_and_rejects_forbidden_keys() -> None:
    # regression: "candidate_subjects" once matched the forbidden fragment "date"
    payload = make_payload(make_request())
    assert_minimized(payload)
    assert [s["subject_id"] for s in payload["candidate_subjects"]] == list(SUBJECTS)
    for extra in ("student_id", "days", "session", "user_history", "event_id"):
        with pytest.raises(ValueError):
            assert_minimized({**payload, extra: "x"})
    nested = json.loads(json.dumps(payload))
    nested["candidate_subjects"][0]["days"] = 3
    with pytest.raises(ValueError):
        assert_minimized(nested)


def tokens() -> tuple[Token, ...]:
    # "She has a book ." with She->has, has=root, a->book, book->has, .->has
    return (
        Token(0, "She", "PRON", (("Person", "3"),), "nsubj", 1),
        Token(1, "has", "VERB", (("Tense", "Pres"),), "ROOT", None),
        Token(2, "a", "DET", (), "det", 3),
        Token(3, "book", "NOUN", (("Number", "Sing"),), "dobj", 1),
        Token(4, ".", "PUNCT", (), "punct", 1),
    )


def make_request(
    mask: tuple[int, ...] = (0, 1, 0, 0, 0), subjects: tuple[str, ...] = SUBJECTS
) -> AttributionInput:
    return AttributionInput(tokens(), mask, "Ella tiene un libro.", subjects, None,
                            PROTOCOL_VERSION)


def make_payload(
    request: AttributionInput, detectors: dict[str, tuple[int, ...]] | None = None
) -> dict[str, Any]:
    return build_payload(
        request,
        exercise_format="reverse_translate",
        definitions=DEFINITIONS,
        correspondence_priors={s: "synthetic-prior" for s in request.candidate_subjects},
        detector_positions=detectors or {},
        taxonomy_version="synthetic-taxonomy-v0",
        taxonomy_sha256="0" * 64,
    )


def judgement(
    subject_id: str,
    state: str,
    *,
    assessability: str = "ASSESSABLE",
    kind: str | None = None,
    direct: list[int] | None = None,
    relational: list[int] | None = None,
    justification: str = "positions cited against the mask",
) -> dict[str, Any]:
    direct = direct or []
    return {
        "subject_id": subject_id,
        "assessability": assessability,
        "state": state,
        "evidence_kind": kind or ("DIRECT" if direct else "NONE"),
        "direct_positions": direct,
        "relational_positions": relational or [],
        "correspondence": "synthetic correspondence",
        "competing_interpretations": [],
        "justification": justification,
    }


def reply(subjects: list[dict[str, Any]], **event: Any) -> str:
    flags: dict[str, Any] = {
        "error_outside_taxonomy": False,
        "unattributable_error": False,
        "insufficient_evidence": False,
        "possible_annotation_defect": False,
        "annotation_defect_note": None,
    }
    flags.update(event)
    return json.dumps(
        {"schema_version": "g6-attribution-output-v1", "subjects": subjects, "event": flags}
    )


def standard_reply() -> str:
    return reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[1]),
        judgement(ART, "CORRECT_SUPPORTED", direct=[2]),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])


# ------------------------------------------------------------------------- Haiku render


def test_haiku_render_has_constraints_and_minimized_payload() -> None:
    payload = make_payload(make_request())
    text = ad.render_haiku_task(payload)
    for needle in (
        ad.HAIKU_PROMPT_VERSION, "g6-attribution-output-v1", "NOT available",
        "closest correct answer chosen AFTER the submission",
        "does not identify the actual error", "do not establish causality",
        "does not prove mastery", "hypothetical student submission", "tú/usted -> you",
        "ser/estar -> be", "Zero, one or several subjects", "unattributable_error",
        "error_outside_taxonomy", "insufficient_evidence", "possible_annotation_defect",
        "Never modify, rename or add subject IDs", "single JSON object",
    ):
        assert needle in text, needle
    for value in [*Assessability, *State]:
        assert value.value in text
    block = text.split("## Input payload\n```json\n", 1)[1].split("\n```", 1)[0]
    embedded = json.loads(block)
    assert embedded == payload
    assert_minimized(embedded)

    def keys(node: Any) -> set[str]:
        if isinstance(node, dict):
            return set(node) | {k for v in node.values() for k in keys(v)}
        if isinstance(node, list):
            return {k for v in node for k in keys(v)}
        return set()

    forbidden = contract_module.FORBIDDEN_KEY_WORDS
    assert not any(set(k.lower().split("_")) & forbidden for k in keys(embedded))
    assert keys(embedded) <= contract_module.ALLOWED_PAYLOAD_KEYS
    assert ad.render_haiku_task(payload) == text  # deterministic


def test_haiku_render_refuses_forbidden_or_unknown_keys() -> None:
    payload = make_payload(make_request())
    for extra in ("student_id", "user", "session_date", "s0_probability", "timestamp"):
        with pytest.raises(ValueError):
            ad.render_haiku_task({**payload, extra: "x"})
    nested = json.loads(json.dumps(payload))
    nested["reference_tokens"][0]["history"] = []
    with pytest.raises(ValueError):
        ad.render_haiku_task(nested)
    with pytest.raises(ValueError):
        ad.jev_request(nested, salt="s")
    with pytest.raises(ValueError):
        ad.render_haiku_task({**payload, "schema": "other"})


# -------------------------------------------------------------------------- Haiku parse


def test_parse_bare_fenced_and_prose_replies() -> None:
    raw = standard_reply()
    bare = ad.parse_haiku_reply(raw)
    fenced = ad.parse_haiku_reply(f"Here is the result:\n```json\n{raw}\n```\nDone.")
    prose = ad.parse_haiku_reply(f"Result follows {raw} end")
    assert bare == fenced == prose
    assert bare.subjects[0].state is State.ERROR_SUPPORTED


def test_parse_rejects_missing_invalid_or_multiple_json() -> None:
    with pytest.raises(ContractViolation) as error:
        ad.parse_haiku_reply("I cannot decide.")
    assert error.value.code == "no_json"
    broken = json.loads(standard_reply())
    broken["schema_version"] = "v0"
    with pytest.raises(ContractViolation) as error:
        ad.parse_haiku_reply(json.dumps(broken))
    assert error.value.code == "invalid_schema"
    extra = json.loads(standard_reply())
    extra["subjects"][0]["confidence"] = 0.9
    with pytest.raises(ContractViolation) as error:
        ad.parse_haiku_reply(json.dumps(extra))
    assert error.value.code == "invalid_schema"
    other = json.loads(standard_reply())
    other["event"]["insufficient_evidence"] = True
    with pytest.raises(ContractViolation) as error:
        ad.parse_haiku_reply(f"{standard_reply()}\n{json.dumps(other)}")
    assert error.value.code == "invalid_schema"


def _accept_code(text: str, request: AttributionInput) -> str:
    with pytest.raises(ContractViolation) as error:
        ad.accept_haiku_reply(text, request)
    return error.value.code


def test_invalid_subject_ids_and_token_references_rejected() -> None:
    request = make_request()
    renamed = reply([
        judgement("verb_morphology.present", "ERROR_SUPPORTED", direct=[1]),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(renamed, request) == "invalid_subject_id"
    added = json.loads(standard_reply())
    added["subjects"].append(judgement("extra.subject", "UNOBSERVED"))
    assert _accept_code(json.dumps(added), request) == "invalid_subject_id"
    out_of_range = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[7]),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(out_of_range, request) == "invalid_token_reference"
    on_correct = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[3]),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(on_correct, request) == "error_evidence_on_correct_token"


def test_fabricated_submission_and_projection_rejected() -> None:
    request = make_request()
    fabricated = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[1],
                  justification="The student wrote 'have' instead of 'has'."),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(fabricated, request) == "fabricated_submission"
    projected = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[1]),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "CORRECT_SUPPORTED", assessability="NOT_PRESERVED", direct=[0]),
    ])
    assert _accept_code(projected, request) == "supported_state_not_assessable"


def test_abstention_is_accepted() -> None:
    request = make_request()
    text = reply(
        [
            judgement(VERB, "AMBIGUOUS"),
            judgement(ART, "UNOBSERVED", assessability="INSUFFICIENT_EVIDENCE"),
            judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
        ],
        insufficient_evidence=True,
    )
    output = ad.accept_haiku_reply(text, request)
    result = to_attribution_result(request, output, model_provenance="synthetic")
    assert result.insufficient_evidence
    unexplained = reply([
        judgement(VERB, "AMBIGUOUS"),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(unexplained, request) == "unexplained_error_without_attribution"


def test_technical_failure_cannot_be_aggregated() -> None:
    request = make_request()
    failure = technical_failure(request, model_provenance="haiku", code="no_json")
    with pytest.raises(ValueError):
        attribute_event("e1", "fp", request, failure)


def test_multiple_incorrect_tokens_and_multiple_error_subjects() -> None:
    request = make_request(mask=(0, 1, 1, 0, 0))
    text = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[1]),
        judgement(ART, "ERROR_SUPPORTED", direct=[2], relational=[3], kind="DIRECT"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    output = ad.accept_haiku_reply(text, request)
    result = to_attribution_result(request, output, model_provenance="synthetic")
    event = attribute_event("e1", "fp", request, result)
    states = {s.subject_id: s.state for s in event.subjects}
    assert states[VERB] is State.ERROR_SUPPORTED
    assert states[ART] is State.ERROR_SUPPORTED
    assert states[FORM] is State.UNOBSERVED


def test_fully_correct_event_with_correct_supported() -> None:
    request = make_request(mask=(0, 0, 0, 0, 0))
    text = reply([
        judgement(VERB, "CORRECT_SUPPORTED", direct=[1]),
        judgement(ART, "CORRECT_SUPPORTED", direct=[2]),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    output = ad.accept_haiku_reply(text, request)
    assert to_attribution_result(request, output, model_provenance="synthetic")
    wrong = reply([
        judgement(VERB, "ERROR_SUPPORTED", direct=[1]),
        judgement(ART, "UNOBSERVED"),
        judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
    ])
    assert _accept_code(wrong, request) == "error_in_fully_correct_event"
    flagged = reply(
        [
            judgement(VERB, "UNOBSERVED"),
            judgement(ART, "UNOBSERVED"),
            judgement(FORM, "UNOBSERVED", assessability="NOT_PRESERVED"),
        ],
        unattributable_error=True,
    )
    assert _accept_code(flagged, request) == "error_flag_in_fully_correct_event"


def test_specs_feed_cache_identity() -> None:
    payload = make_payload(make_request())
    fp = payload_fingerprint(payload)
    keys = {
        inference_cache_key(fp, provider=s.provider, model=s.model,
                            prompt_version=s.prompt_version)
        for s in (ad.HAIKU_SPEC, ad.JEV_SPEC, ad.jev_spec("jev-9.9.9"))
    }
    assert len(keys) == 3
    assert ad.HAIKU_SPEC.billing == "subscription" and ad.JEV_SPEC.billing == "metered"
    assert "self-declaration" in ad.HAIKU_SPEC.verification_limitation
    assert "Gate A" in ad.JEV_SPEC.verification_limitation


# ---------------------------------------------------------------------------------- Jev


def _questions(body: bytes) -> dict[str, Any]:
    questions: dict[str, Any] = json.loads(body)["questions"]
    return questions


def test_jev_request_structure_and_minimized_state() -> None:
    request = make_request()
    payload = make_payload(request)
    body = json.loads(ad.jev_request(payload, salt="salt-a"))
    assert set(body) == {"model", "state", "questions"}
    assert body["model"] == ad.JEV_MODEL
    assert body["state"] == payload
    assert_minimized(body["state"])
    questions = body["questions"]
    for sid in SUBJECTS:
        assert sorted(questions[f"assess__{sid}"]["criteria"]) == sorted(a.value
                                                                        for a in Assessability)
        assert sorted(questions[f"state__{sid}"]["criteria"]) == sorted(s.value for s in State)
        assert sorted(questions[f"errpos__{sid}"]["criteria"]) == ["none", "pos_1"]
    assert {q for q in questions if q.startswith("event__")} == {
        f"event__{f}" for f in ad.EVENT_FLAGS
    }
    correct = json.loads(ad.jev_request(make_payload(make_request(mask=(0,) * 5)), salt="s"))
    assert not any(q.startswith("errpos__") for q in correct["questions"])
    assert "event__unattributable_error" not in correct["questions"]
    assert "event__insufficient_evidence" in correct["questions"]
    with pytest.raises(ValueError):
        ad.jev_request(payload, salt="")


def test_jev_option_order_deterministic_and_salted() -> None:
    payload = make_payload(make_request(mask=(1, 1, 1, 0, 0)))
    first = ad.jev_request(payload, salt="salt-a")
    assert first == ad.jev_request(payload, salt="salt-a")

    def orders(body: bytes) -> list[list[str]]:
        return [list(q["criteria"]) for q in _questions(body).values() if q["type"] == "choice"]

    assert orders(first) != orders(ad.jev_request(payload, salt="salt-b"))
    # option order is part of the wire format: body is not key-sorted
    assert any(o != sorted(o) for o in orders(first))


def _dist(options: list[str], winner: str, p: float) -> dict[str, float]:
    rest = [o for o in options if o != winner]
    return {o: (p if o == winner else (1 - p) / len(rest)) for o in options}


def jev_reply(
    body: bytes,
    choices: dict[str, tuple[str, float]] | None = None,
    nouls: dict[str, float] | None = None,
    *,
    model: str = ad.JEV_MODEL,
) -> bytes:
    defaults = {"assess": "ASSESSABLE", "state": "UNOBSERVED", "errpos": "none"}
    answers: dict[str, Any] = {}
    for qid, spec in _questions(body).items():
        if spec["type"] == "noul":
            answers[qid] = {"type": "noul", "noul": (nouls or {}).get(qid, 0.1)}
            continue
        options = list(spec["criteria"])
        winner, p = (choices or {}).get(qid, (defaults[qid.split("__")[0]], 0.85))
        answers[qid] = {"type": "choice", "choice": winner, "confidence": p,
                        "probabilities": _dist(options, winner, p)}
    return json.dumps({"model": model, "answers": answers,
                       "usage": {"input_tokens": 900, "output_tokens": 0}}).encode()


def test_jev_decode_argmax_to_error_supported() -> None:
    request = make_request()
    body = ad.jev_request(make_payload(request), salt="s")
    raw = jev_reply(body, {f"state__{VERB}": ("ERROR_SUPPORTED", 0.8),
                           f"errpos__{VERB}": ("pos_1", 0.9),
                           f"assess__{FORM}": ("NOT_PRESERVED", 0.9)})
    output = ad.decode_jev(raw, body, request=request)
    verb = output.subjects[0]
    assert verb.state is State.ERROR_SUPPORTED
    assert verb.direct_positions == (1,) and verb.evidence_kind is EvidenceKind.DIRECT
    assert verb.justification.startswith("jev-choice p=0.800")
    assert all(not s.competing_interpretations for s in output.subjects)
    assert not output.event.insufficient_evidence
    assert ad.jev_usage(raw) == (900, 0)
    assert to_attribution_result(request, output, model_provenance="jev")


def test_jev_alias_accepts_only_listed_echoes() -> None:
    request = make_request()
    body = ad.jev_request(make_payload(request), salt="s", model="jev-latest")
    accepted = frozenset({"jev-latest", "jev-1.14.0"})
    for echo in accepted:
        raw = jev_reply(body, model=echo)
        ad.decode_jev(raw, body, request=request, accepted_reply_models=accepted)
    with pytest.raises(ad.AdapterFailure, match="model_mismatch"):
        ad.decode_jev(jev_reply(body, model="jev-1.15.0"), body, request=request,
                      accepted_reply_models=accepted)
    with pytest.raises(ad.AdapterFailure, match="model_mismatch"):
        ad.decode_jev(jev_reply(body, model="jev-1.14.0"), body, request=request)


def test_jev_ambiguity_floor_and_forced_insufficient_evidence() -> None:
    request = make_request()
    body = ad.jev_request(make_payload(request), salt="s")
    raw = jev_reply(body, {f"state__{VERB}": ("ERROR_SUPPORTED", 0.4),
                           f"errpos__{VERB}": ("pos_1", 0.9)})
    output = ad.decode_jev(raw, body, request=request)
    assert output.subjects[0].state is State.AMBIGUOUS
    assert "below ambiguity floor" in output.subjects[0].justification
    assert output.event.insufficient_evidence
    assert all("insufficient_evidence set" in s.justification for s in output.subjects)
    lenient = ad.decode_jev(raw, body, request=request, ambiguity_floor=0.3)
    assert lenient.subjects[0].state is State.ERROR_SUPPORTED


def test_jev_downgrades_inconsistent_combinations() -> None:
    request = make_request()
    body = ad.jev_request(make_payload(request), salt="s")
    raw = jev_reply(body, {
        f"state__{VERB}": ("ERROR_SUPPORTED", 0.9), f"errpos__{VERB}": ("none", 0.9),
        f"state__{FORM}": ("ERROR_SUPPORTED", 0.9), f"errpos__{FORM}": ("pos_1", 0.9),
        f"assess__{FORM}": ("NOT_PRESERVED", 0.9),
        f"state__{ART}": ("CORRECT_SUPPORTED", 0.9),
    }, {"event__unattributable_error": 0.8})
    output = ad.decode_jev(raw, body, request=request)
    verb, art, form = output.subjects
    assert verb.state is State.AMBIGUOUS and "no_error_position_selected" in verb.justification
    assert form.state is State.UNOBSERVED
    assert "supported_state_not_assessable" in form.justification
    assert art.state is State.AMBIGUOUS and "no_correct_detector_position" in art.justification
    assert all(s.evidence_kind is EvidenceKind.NONE and not s.direct_positions
               for s in output.subjects)
    assert output.event.unattributable_error and not output.event.insufficient_evidence


def test_jev_correct_supported_uses_detector_positions() -> None:
    request = make_request(mask=(0, 0, 0, 0, 0))
    payload = make_payload(request, detectors={ART: (2,), VERB: (1,)})
    body = ad.jev_request(payload, salt="s")
    raw = jev_reply(body, {f"state__{ART}": ("CORRECT_SUPPORTED", 0.9),
                           f"state__{VERB}": ("CORRECT_SUPPORTED", 0.9)},
                    {"event__possible_annotation_defect": 0.75})
    output = ad.decode_jev(raw, body, request=request)
    assert output.subjects[1].direct_positions == (2,)
    assert output.subjects[0].direct_positions == (1,)
    assert output.event.possible_annotation_defect
    assert output.event.annotation_defect_note is not None
    assert to_attribution_result(request, output, model_provenance="jev")


def _failure(raw: bytes, body: bytes, request: AttributionInput) -> str:
    with pytest.raises(ad.AdapterFailure) as error:
        ad.decode_jev(raw, body, request=request)
    return error.value.code


def test_jev_malformed_replies_are_adapter_failures() -> None:
    request = make_request()
    body = ad.jev_request(make_payload(request), salt="s")
    assert _failure(b"not json", body, request) == "invalid_response"
    good = json.loads(jev_reply(body))
    extra = json.loads(jev_reply(body))
    extra["answers"]["event__surprise"] = {"type": "noul", "noul": 0.5}
    assert _failure(json.dumps(extra).encode(), body, request) == "unexpected_question_ids"
    assert _failure(jev_reply(body, model="jev-0.0.1"), body, request) == "model_mismatch"
    skewed = json.loads(jev_reply(body))
    skewed["answers"][f"state__{VERB}"]["probabilities"]["AMBIGUOUS"] = 0.9
    assert _failure(json.dumps(skewed).encode(), body, request) == "invalid_choice_distribution"
    swapped = dict(good)
    swapped["answers"] = dict(good["answers"])
    swapped["answers"]["event__insufficient_evidence"] = good["answers"][f"state__{VERB}"]
    assert _failure(json.dumps(swapped).encode(), body, request) == "answer_type_mismatch"
    other = make_request(subjects=(VERB, ART))
    assert _failure(jev_reply(body), body, other) == "request_mismatch"
