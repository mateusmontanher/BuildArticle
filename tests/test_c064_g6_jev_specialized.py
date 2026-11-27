"""G6.6 specialized Jev contract on synthetic payloads (no corpus data, no network)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from buildarticle.data.c064.g6 import jev_specialized as spec
from buildarticle.data.c064.g6.adapters import AdapterFailure
from buildarticle.data.c064.g6.contract import (
    PROTOCOL_VERSION,
    Assessability,
    SubjectDefinition,
    build_payload,
)
from buildarticle.data.c064.g6.evidence import AttributionInput, Token
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

SALT = "synthetic-salt"
MODEL = "jev-latest"
ACCEPTED = frozenset({"jev-latest", "jev-1.14.0"})
VERB = "verb_morphology.present_tense"
ART = "determiners.indefinite_article"
FORM = "pronouns.formality"
DEFINITIONS = {
    sid: SubjectDefinition(sid, sid, f"Synthetic {sid}.", "en criteria", "es criteria",
                           "synthetic", "none")
    for sid in (VERB, ART, FORM)
}


def make_request(mask: tuple[int, ...]) -> AttributionInput:
    tokens = (
        Token(0, "She", "PRON", (("Person", "3"),), "nsubj", 1),
        Token(1, "has", "VERB", (("Tense", "Pres"),), "ROOT", None),
        Token(2, "a", "DET", (), "det", 3),
        Token(3, "book", "NOUN", (("Number", "Sing"),), "dobj", 1),
        Token(4, ".", "PUNCT", (), "punct", 1),
    )
    return AttributionInput(tokens, mask, "Zorblat sintetico qux.", (VERB, ART, FORM), None,
                            PROTOCOL_VERSION)


def payload(mask: tuple[int, ...] = (0, 1, 0, 0, 0)) -> dict[str, Any]:
    p: dict[str, Any] = build_payload(
        make_request(mask),
        exercise_format="reverse_translate",
        definitions=DEFINITIONS,
        correspondence_priors={s: "synthetic" for s in (VERB, ART, FORM)},
        detector_positions={VERB: (1,), ART: (2,)},
        taxonomy_version="synthetic-taxonomy-v0",
        taxonomy_sha256="0" * 64,
    )
    for s in p["candidate_subjects"]:
        s["correspondence_prior"] = (
            "NOT_PRESERVED: lost" if s["subject_id"] == FORM else "PRESERVED_CANDIDATE: kept"
        )
    return p


def reply(p: dict[str, Any], values: dict[str, float], corrpos: str = "none") -> bytes:
    questions = spec.questions_for(p, salt=SALT)
    answers: dict[str, Any] = {}
    for qid, q in questions.items():
        if q["type"] == "noul":
            answers[qid] = {"type": "noul", "noul": values.get(qid, 0.05)}
        else:
            options = list(q["criteria"])
            probs = {o: (1.0 if o == corrpos else 0.0) for o in options}
            answers[qid] = {"type": "choice", "choice": corrpos, "confidence": 1.0,
                            "probabilities": probs}
    return json.dumps({"model": "jev-1.14.0", "answers": answers,
                       "usage": {"input_tokens": 100, "output_tokens": 10}}).encode()


def decode(p: dict[str, Any], body: bytes | None, mask: tuple[int, ...] = (0, 1, 0, 0, 0)) -> Any:
    return spec.decode(body, p, make_request(mask), salt=SALT, model=MODEL,
                       accepted_models=ACCEPTED)


def test_state_is_minimized_and_drops_not_preserved_subjects() -> None:
    p = payload()
    body = json.loads(spec.request_body(p, salt=SALT, model=MODEL))
    state = body["state"]
    assert [s["subject_id"] for s in state["candidate_subjects"]] == [VERB, ART]
    assert [t["error"] for t in state["reference_tokens"]] == [0, 1, 0, 0, 0]
    assert not any(FORM in q for q in body["questions"])
    text = json.dumps(body)
    for forbidden in ("student", "timestamp", "event_id", "history", "rank", "CORRECT_SUPPORTED"):
        assert forbidden not in text
    with pytest.raises(ValueError):
        spec._check_state({**state, "student_id": "x"})
    with pytest.raises(ValueError):
        spec._check_state({**state, "adjudication": {}})


def test_question_set_is_token_level() -> None:
    q = spec.questions_for(payload((0, 1, 0, 1, 0)), salt=SALT)
    assert {k for k in q if k.startswith("errtok__")} == {
        f"errtok__{s}__{i}" for s in (VERB, ART) for i in (1, 3)
    }
    assert q[f"corrpos__{VERB}"]["type"] == "choice"


def test_error_and_multilabel_attribution() -> None:
    p = payload((0, 1, 1, 0, 0))
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.95,
                     f"realised__{ART}": 0.9, f"errtok__{ART}__2": 0.9})
    out, stats = decode(p, body, (0, 1, 1, 0, 0))
    states = {s.subject_id: s for s in out.subjects}
    assert states[VERB].state is State.ERROR_SUPPORTED and states[VERB].direct_positions == (1,)
    assert states[ART].state is State.ERROR_SUPPORTED  # several erroneous subjects allowed
    assert states[FORM].assessability is Assessability.NOT_PRESERVED
    assert states[FORM].state is State.UNOBSERVED
    assert stats.deterministic_not_preserved == 1


def test_no_default_correctness_for_unaffected_subject() -> None:
    p = payload()
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.95,
                     f"realised__{ART}": 0.9})  # ART: correct question stays low
    out, _ = decode(p, body)
    art = next(s for s in out.subjects if s.subject_id == ART)
    assert art.state is State.AMBIGUOUS
    assert project(Observation(ART, art.state, True), Policy.ABSTAIN, event_has_errors=True) is None


def test_explicit_correct_attribution_uses_correct_tokens_only() -> None:
    p = payload()
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.95,
                     f"realised__{ART}": 0.9, f"correct__{ART}": 0.9})
    out, _ = decode(p, body)
    art = next(s for s in out.subjects if s.subject_id == ART)
    assert art.state is State.CORRECT_SUPPORTED and art.direct_positions == (2,)


def test_conflicting_answers_resolve_to_ambiguous() -> None:
    p = payload()
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.95,
                     f"correct__{VERB}": 0.9})
    out, stats = decode(p, body)
    verb = next(s for s in out.subjects if s.subject_id == VERB)
    assert verb.state is State.AMBIGUOUS and stats.conflicts == [VERB]
    assert out.event.insufficient_evidence  # no error attributed -> explicit flag


def test_uncertain_band_and_unrealised() -> None:
    p = payload()
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.5,
                     f"correct__{VERB}": 0.9, f"realised__{ART}": 0.1})
    out, _ = decode(p, body)
    states = {s.subject_id: s for s in out.subjects}
    assert states[VERB].state is State.AMBIGUOUS
    assert states[ART].state is State.UNOBSERVED
    assert states[ART].assessability is Assessability.NOT_PRESERVED


def test_malformed_or_foreign_replies_are_failures() -> None:
    p = payload()
    good = json.loads(reply(p, {}))
    with pytest.raises(AdapterFailure):
        decode(p, b"not json")
    with pytest.raises(AdapterFailure):
        decode(p, json.dumps({**good, "model": "other-model"}).encode())
    missing = {**good, "answers": dict(list(good["answers"].items())[1:])}
    with pytest.raises(AdapterFailure):
        decode(p, json.dumps(missing).encode())
    with pytest.raises(AdapterFailure):
        decode(p, None)


def test_decode_is_idempotent() -> None:
    p = payload()
    body = reply(p, {f"realised__{VERB}": 0.9, f"errtok__{VERB}__1": 0.95})
    assert decode(p, body)[0] == decode(p, body)[0]
    assert spec.request_body(p, salt=SALT, model=MODEL) == spec.request_body(
        p, salt=SALT, model=MODEL
    )
