"""Reproducible local sampling framework; no sample size or provider is selected here.

Inputs and outputs are restricted pattern identifiers, not public reports. The
caller defines sampling strata and split allocation before any model evaluation.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class Candidate:
    pattern_id: str
    probability_stratum: str
    diagnostic_strata: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SampledPattern:
    pattern_id: str
    split: str
    stratum: str
    selection: str
    inclusion_numerator: int | None
    inclusion_denominator: int | None


def _rank(seed: str, namespace: str, value: str) -> int:
    payload = f"{len(seed)}:{seed}{len(namespace)}:{namespace}{len(value)}:{value}"
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest(), "big")


def sample(
    candidates: tuple[Candidate, ...],
    *,
    seed: str,
    audit_fraction: Fraction,
    probability_sizes: dict[tuple[str, str], int],
    directed_limits: dict[tuple[str, str], int],
) -> tuple[SampledPattern, ...]:
    """Split first by pattern ID, then select separately in each split and stratum.

    Probability ranks represent equal-probability sampling without replacement,
    under a uniformly random pre-registered seed. ``n/N`` is conditional on the
    split. Directed records are identified separately and may overlap probability
    records; no inclusion probability is asserted for directed records.
    """
    if not seed or not 0 < audit_fraction < 1:
        raise ValueError("a seed and a nontrivial split fraction are required")
    ids = [c.pattern_id for c in candidates]
    if len(ids) != len(set(ids)) or any(not x for x in ids):
        raise ValueError("candidate pattern identities must be unique and nonempty")
    if any(not c.probability_stratum for c in candidates):
        raise ValueError("probability stratum is required")
    cutoff = (1 << 256) * audit_fraction.numerator // audit_fraction.denominator
    groups: dict[tuple[str, str], list[Candidate]] = {}
    diagnostic: dict[tuple[str, str], list[Candidate]] = {}
    for candidate in candidates:
        split = "audit" if _rank(seed, "split", candidate.pattern_id) < cutoff else "development"
        groups.setdefault((split, candidate.probability_stratum), []).append(candidate)
        for tag in set(candidate.diagnostic_strata):
            diagnostic.setdefault((split, tag), []).append(candidate)
    result: list[SampledPattern] = []
    for sizes, available, kind in ((probability_sizes, groups, "probability"),
                                   (directed_limits, diagnostic, "directed")):
        for (split, stratum), requested in sorted(sizes.items()):
            if split not in ("audit", "development") or requested < 0:
                raise ValueError("invalid sample configuration")
            population = available.get((split, stratum), [])
            if requested > len(population):
                raise ValueError("requested sample exceeds stratum population")
            selected = sorted(population, key=lambda x: (
                _rank(seed, f"{kind}:{split}:{stratum}", x.pattern_id), x.pattern_id
            ))[:requested]
            result.extend(SampledPattern(c.pattern_id, split, stratum, kind,
                                         requested if kind == "probability" else None,
                                         len(population) if kind == "probability" else None)
                          for c in selected)
    return tuple(result)


def split_counts(candidates: tuple[Candidate, ...], seed: str, audit_fraction: Fraction) -> Counter[str]:
    """Expose aggregate split sizes for planning; does not choose sample sizes."""
    if not seed or not 0 < audit_fraction < 1:
        raise ValueError("invalid split configuration")
    cutoff = (1 << 256) * audit_fraction.numerator // audit_fraction.denominator
    return Counter("audit" if _rank(seed, "split", c.pattern_id) < cutoff else "development"
                   for c in candidates)
