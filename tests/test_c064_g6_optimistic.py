"""G6.6 optimistic deterministic correctness (synthetic inputs only; no corpus, no network)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from buildarticle.data.c064.g6 import optimistic as opt

SUBJECTS = ("determiners.articles", "verb_forms.copula_selection", "tense_aspect.present_simple")
NP = opt.SemanticContext(
    correspondence_prior="NOT_PRESERVED: ser/estar contrast collapses into be",
    detector_found=False,
    raw_state="UNOBSERVED",
    raw_assessability="NOT_PRESERVED",
    raw_source="adjudicator:gpt",
)


def test_fully_correct_event_detection() -> None:
    assert opt.route_event([0, 0, 0], SUBJECTS) is opt.Route.FULLY_CORRECT_DETERMINISTIC
    assert opt.route_event([0, 1, 0], SUBJECTS) is opt.Route.ERROR_SEMANTIC
    assert opt.route_event([0, 0], ()) is opt.Route.NO_CANDIDATES
    assert opt.route_event([1], ()) is opt.Route.NO_CANDIDATES


@pytest.mark.parametrize(
    "labels", [[], [0, None], [0, 2], [0, -1], [0, 0.0], [True, False], ["0"], [0, "1"]]
)
def test_missing_or_invalid_labels_are_quarantined(labels: list[object]) -> None:
    assert opt.route_event(labels, SUBJECTS) is opt.Route.QUARANTINED_INVALID_LABELS
    with pytest.raises(ValueError):
        opt.optimistic_correct_labels(labels, SUBJECTS)


def test_deterministic_subject_expansion_and_provenance() -> None:
    labels = opt.optimistic_correct_labels([0, 0, 0], SUBJECTS, {SUBJECTS[1]: NP})
    assert [x.subject_id for x in labels] == list(SUBJECTS)
    assert all(x.y == 0 for x in labels)
    assert all(x.label_source is opt.LabelSource.OPTIMISTIC_DETERMINISTIC_CORRECT for x in labels)
    assert all(x.policy_version == opt.POLICY_VERSION for x in labels)
    # never represented as a semantic CORRECT_SUPPORTED judgement
    assert all(x.semantic.raw_state != "CORRECT_SUPPORTED" for x in labels)


def test_raw_semantic_states_preserved_with_caveats() -> None:
    labels = opt.optimistic_correct_labels([0, 0], SUBJECTS, {SUBJECTS[1]: NP})
    copula = labels[1]
    assert copula.semantic == NP  # unchanged raw metadata
    assert set(copula.caveats) == {
        opt.Caveat.PRIOR_NOT_PRESERVED,
        opt.Caveat.CONSTRUCTION_NOT_DETECTED,
        opt.Caveat.RAW_NOT_PRESERVED,
        opt.Caveat.RAW_UNOBSERVED,
    }
    ambiguous = opt.SemanticContext(raw_state="AMBIGUOUS", raw_assessability="PARTIAL",
                                    correspondence_prior="PARTIAL_CANDIDATE: lossy")
    (label,) = opt.optimistic_correct_labels([0], SUBJECTS[:1], {SUBJECTS[0]: ambiguous})
    assert set(label.caveats) == {
        opt.Caveat.RAW_AMBIGUOUS, opt.Caveat.RAW_PARTIAL, opt.Caveat.PRIOR_PARTIAL
    }
    assert labels[0].caveats == ()  # no metadata -> no invented caveat


def test_erroneous_events_never_get_optimistic_labels() -> None:
    with pytest.raises(ValueError, match="fully correct"):
        opt.optimistic_correct_labels([0, 1], SUBJECTS)
    with pytest.raises(ValueError):
        opt.optimistic_correct_labels([0, 0], ())
    with pytest.raises(ValueError, match="duplicate"):
        opt.optimistic_correct_labels([0], (SUBJECTS[0], SUBJECTS[0]))


def test_abstain_projection_for_erroneous_events() -> None:
    judgements = {
        SUBJECTS[0]: ("ERROR_SUPPORTED", "ASSESSABLE"),
        SUBJECTS[1]: ("UNOBSERVED", "NOT_PRESERVED"),
        SUBJECTS[2]: ("AMBIGUOUS", "ASSESSABLE"),
    }
    labels = opt.semantic_abstain_labels([1, 0], SUBJECTS, judgements)
    assert [x.y for x in labels] == [1, None, None]  # non-error subjects are not made correct
    correct = {**judgements, SUBJECTS[2]: ("CORRECT_SUPPORTED", "ASSESSABLE")}
    assert [x.y for x in opt.semantic_abstain_labels([1, 0], SUBJECTS, correct)] == [1, None, 0]
    assert all(
        x.label_source is opt.LabelSource.SEMANTIC_ABSTAIN_PROJECTION for x in labels
    )
    with pytest.raises(ValueError):
        opt.semantic_abstain_labels([0, 0], SUBJECTS, judgements)
    with pytest.raises(ValueError):
        opt.semantic_abstain_labels([1, 0], SUBJECTS, {SUBJECTS[0]: judgements[SUBJECTS[0]]})


def test_idempotent_and_order_independent() -> None:
    context = {SUBJECTS[1]: NP}
    first = opt.optimistic_correct_labels([0, 0], SUBJECTS, context)
    again = opt.optimistic_correct_labels([0, 0], SUBJECTS, context)
    reordered = opt.optimistic_correct_labels([0, 0], tuple(reversed(SUBJECTS)), context)
    assert first == again
    assert opt.labels_fingerprint(first) == opt.labels_fingerprint(reordered)


def test_module_has_no_reserved_outcome_or_io_access() -> None:
    source = Path(opt.__file__).read_text(encoding="utf-8")
    imports = {
        node.module or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ImportFrom)
    } | {
        alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert not any(
        bad in name
        for name in imports
        for bad in ("outcome_guard", "store", "sqlite3", "split", "reader", "pathlib")
    )
    assert "open(" not in source
