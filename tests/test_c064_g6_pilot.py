"""Synthetic tests: no production patterns or provider calls."""

from fractions import Fraction

import pytest

from buildarticle.data.c064.g6.pilot import Candidate, sample, split_counts


def test_probability_and_directed_samples_are_reproducible_and_disjoint_across_splits() -> None:
    candidates = tuple(Candidate(f"pattern-{i}", "all", ("multi-error",)) for i in range(100))
    kwargs = {"seed": "synthetic", "audit_fraction": Fraction(1, 2),
              "probability_sizes": {("audit", "all"): 3, ("development", "all"): 3},
              "directed_limits": {("audit", "multi-error"): 2, ("development", "multi-error"): 2}}
    a = sample(candidates, **kwargs)  # type: ignore[arg-type]
    assert a == sample(candidates, **kwargs)  # type: ignore[arg-type]
    assert {r.pattern_id for r in a if r.split == "audit"}.isdisjoint(
        {r.pattern_id for r in a if r.split == "development"}
    )
    sizes = split_counts(candidates, "synthetic", Fraction(1, 2))
    assert all(r.inclusion_numerator == 3 and r.inclusion_denominator == sizes[r.split]
               for r in a if r.selection == "probability")
    assert all(r.inclusion_numerator is None for r in a if r.selection == "directed")


def test_duplicate_and_oversized_requests_are_rejected() -> None:
    candidate = Candidate("one", "all", ())
    with pytest.raises(ValueError, match="unique"):
        sample((candidate, candidate), seed="s", audit_fraction=Fraction(1, 2),
               probability_sizes={}, directed_limits={})
    with pytest.raises(ValueError, match="exceeds"):
        sample((candidate,), seed="s", audit_fraction=Fraction(1, 2),
               probability_sizes={("audit", "all"): 2}, directed_limits={})
