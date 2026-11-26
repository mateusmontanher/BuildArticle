"""Synthetic checks of causal ranking behavior."""

import pytest

from buildarticle.data.c064.g6.ranking import Event, History, Token, key, scores


def test_event_atomicity_student_isolation_and_pos() -> None:
    history = History("S1")
    event = Event("a", 1, (Token("é", "N", 0), Token("e\u0301", "N", 1)))
    first = history.evaluate_batch((event,))
    assert [x.probability for x in first[0]] == [0.5, 0.5]
    second = history.evaluate_batch((Event("a", 2, (Token("é", "N", 0),)),))
    assert (second[0][0].correct, second[0][0].incorrect) == (1, 1)
    assert history.evaluate_batch((Event("b", 1, (Token("é", "N", 0),)),))[0][0].correct == 0
    assert history.evaluate_batch((Event("a", 3, (Token("é", None, 0),)),))[0][0].correct == 0
    with pytest.raises(ValueError):
        history.evaluate_batch((event,))


def test_ties_share_snapshot_and_s0_ignores_pos() -> None:
    history = History("S0")
    events = (Event("a", 1, (Token("x", "N", 0),)), Event("a", 1, (Token("x", "V", 1),)))
    assert all(item[0].probability == 0.5 for item in history.evaluate_batch(events))
    estimate = history.evaluate_batch((Event("a", 2, (Token("x", "V", 0),)),))[0][0]
    assert (estimate.correct, estimate.incorrect) == (1, 1)


def test_normalization_and_scores() -> None:
    assert key(Token("é", None, 0), "S0") == key(Token("e\u0301", "N", 0), "S0")
    assert key(Token("É", None, 0), "S0") != key(Token("é", None, 0), "S0")
    assert scores(0.5, 1)[0] == 0.25
    with pytest.raises(ValueError):
        scores(0.0, 0)
