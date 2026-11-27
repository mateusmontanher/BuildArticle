"""G6.6 batched Haiku packaging and per-item validation (synthetic data only)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from buildarticle.data.c064.g6 import batch as bt
from buildarticle.data.c064.g6.contract import (
    PROTOCOL_VERSION,
    SubjectDefinition,
    build_payload,
)
from buildarticle.data.c064.g6.evidence import AttributionInput, Token

VERB = "verb_morphology.present_tense"
ART = "determiners.indefinite_article"
DEFS = {s: SubjectDefinition(s, s, f"Synthetic {s}.", "en", "es", "synthetic", "none")
        for s in (VERB, ART)}


def request(mask: tuple[int, ...], subjects: tuple[str, ...] = (VERB, ART)) -> AttributionInput:
    tokens = (
        Token(0, "Zorb", "PRON", (), "nsubj", 1),
        Token(1, "blats", "VERB", (("Tense", "Pres"),), "ROOT", None),
        Token(2, "a", "DET", (), "det", 3),
        Token(3, "qux", "NOUN", (), "dobj", 1),
    )
    return AttributionInput(tokens, mask, "Zorb sintetico qux.", subjects, None, PROTOCOL_VERSION)


def payload(req: AttributionInput) -> dict[str, Any]:
    p: dict[str, Any] = build_payload(
        req, exercise_format="reverse_translate", definitions=DEFS,
        correspondence_priors={s: "PRESERVED_CANDIDATE: synthetic" for s in req.candidate_subjects},
        detector_positions={VERB: (1,), ART: (2,)}, taxonomy_version="t0", taxonomy_sha256="0" * 64,
    )
    return p


def output(item_id: str, *, verb_state: str = "ERROR_SUPPORTED", extra: str | None = None) -> str:
    subjects = [
        {"subject_id": VERB, "assessability": "ASSESSABLE", "state": verb_state,
         "evidence_kind": "DIRECT", "direct_positions": [1], "relational_positions": [],
         "correspondence": "c", "competing_interpretations": [], "justification": "pos 1 mask 1"},
        {"subject_id": ART, "assessability": "ASSESSABLE", "state": "CORRECT_SUPPORTED",
         "evidence_kind": "DIRECT", "direct_positions": [2], "relational_positions": [],
         "correspondence": "c", "competing_interpretations": [], "justification": "pos 2 mask 0"},
    ]
    if extra:
        subjects.append({**subjects[1], "subject_id": extra})
    return json.dumps({"item_id": item_id, "schema_version": "g6-attribution-output-v1",
                       "subjects": subjects,
                       "event": {"error_outside_taxonomy": False, "unattributable_error": False,
                                 "insufficient_evidence": False,
                                 "possible_annotation_defect": False,
                                 "annotation_defect_note": None}})


def test_item_keeps_evidence_and_references_definitions_by_id() -> None:
    p = payload(request((0, 1, 0, 0)))
    item = bt.item_line("i01", p)
    assert item["error_mask"] == [0, 1, 0, 0] and item["reference_tokens"] == p["reference_tokens"]
    assert item["neighbourhoods"] == p["neighbourhoods"]
    assert item["candidate_subjects"][0] == {"subject_id": VERB,
                                             "correspondence_prior": p["candidate_subjects"][0][
                                                 "correspondence_prior"],
                                             "detector_positions": [1]}
    text = bt.render_instructions([p, payload(request((1, 0, 0, 0)))])
    assert text.count(f"Synthetic {VERB}.") == 1  # shared definitions written once per batch
    with pytest.raises(ValueError):
        bt.item_line("i01", {**p, "student_id": "x"})


def test_parse_lines_validates_each_item_independently() -> None:
    reqs = {"i01": request((0, 1, 0, 0)), "i02": request((0, 1, 0, 0))}
    lines = [output("i01"), output("i02", extra="pronouns.subject_pronouns")]
    results, counters = bt.parse_lines(lines, reqs)
    assert results["i01"].ok and results["i01"].raw == lines[0]
    assert not results["i02"].ok and results["i02"].code == "invalid_subject_id"
    assert counters == {"lines": 2, "unparsable": 0, "unknown_item": 0, "duplicate_item": 0}


def test_contamination_and_missing_items_are_detected() -> None:
    reqs = {"i01": request((0, 1, 0, 0)), "i02": request((0, 1, 0, 0))}
    lines = [output("i01"), output("i01", verb_state="AMBIGUOUS"), output("i99"), "{not json"]
    results, counters = bt.parse_lines(lines, reqs)
    assert results["i01"].ok  # first answer wins, never overwritten
    assert results["i02"].code == "missing_item"
    assert counters["duplicate_item"] == 1 and counters["unknown_item"] == 1
    assert counters["unparsable"] == 1


def test_error_in_correct_token_rejected() -> None:
    reqs = {"i01": request((0, 0, 0, 0))}
    results, _ = bt.parse_lines([output("i01")], reqs)
    assert not results["i01"].ok and results["i01"].code == "error_in_fully_correct_event"
