import pytest

from buildarticle.data.c064.g6.evidence import Token, extract


def test_neighborhoods_keep_multiple_errors_separate() -> None:
    tokens = (Token(0, "a", None, (), "dep", 1), Token(1, "b", None, (), "root", None),
              Token(2, "c", None, (), "dep", 1))
    first, second = extract(tokens, (1, 0, 1))
    assert first.governor == tokens[1]
    assert first.siblings == (tokens[2],)
    assert second.siblings == (tokens[0],)


def test_invalid_graphs_rejected() -> None:
    tokens = (Token(0, "a", None, (), None, None), Token(1, "b", None, (), None, 1))
    with pytest.raises(ValueError):
        extract(tokens, (1, 0))
    with pytest.raises(ValueError):
        extract(tokens, (2, 0))
