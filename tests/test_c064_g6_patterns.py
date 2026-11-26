"""Pattern identities preserve semantic inputs and multiplicity."""

from dataclasses import replace

import pytest

from buildarticle.data.c064.g6.evidence import AttributionInput, Token
from buildarticle.data.c064.g6.patterns import Pattern, PatternIndex


def test_mask_identity_and_collision_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    request = AttributionInput((Token(0, "x", None, (), "root", None),), (1,), "p", (), None, "v1")
    first = Pattern(request, "type", "es", "en", "1", "tax")
    second = replace(first, request=replace(request, error_mask=(0,)))
    index = PatternIndex()
    assert index.add(first) == index.add(first)
    assert index.add(second) != first.fingerprint()
    assert index.counts[first.fingerprint()] == 2
    monkeypatch.setattr(Pattern, "fingerprint", lambda self: "collision")
    other = PatternIndex()
    other.add(first)
    with pytest.raises(ValueError, match="collision"):
        other.add(second)
