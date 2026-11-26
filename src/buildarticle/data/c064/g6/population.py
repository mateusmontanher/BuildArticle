"""Pattern-level pilot population, routing volumes and evidence-extraction audit.

G6.1 deliverables that prepare (but do not execute) G6.3: the candidate population of
exact error patterns with probability and directed strata, call volumes with and without
routing scenarios, and aggregate statistics of the deterministic neighborhood extraction
on the authorized training projection. No sample size, seed, model or budget is chosen,
no sample is frozen and nothing is sent anywhere. Reports are aggregate only; pattern
fingerprints stay in memory and only a population fingerprint is released.

Thresholds for "rare subject" and "high multiplicity" are PROPOSED planning parameters,
not approved criteria. Strata that need cross-language alignment, the student's actual
production or a semantic judgement are declared not locally derivable rather than guessed.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6 import inventory
from buildarticle.data.c064.g6.evidence import Neighborhood, extract
from buildarticle.data.c064.g6.patterns import PatternIndex
from buildarticle.data.c064.g6.pilot import Candidate
from buildarticle.data.c064.g6.store import STORE, STORE_FINGERPRINT, VerifiedRows

POPULATION_VERSION = "g6-pilot-population-v1"
EVIDENCE_VERSION = "g6-evidence-extraction-audit-v1"
QUANTILES = (0.0, 0.25, 0.5, 0.75, 0.9, 0.99, 1.0)
RARE_SUBJECT_QUANTILE = 0.25
HIGH_MULTIPLICITY_QUANTILE = 0.9
NOT_LOCALLY_DERIVABLE = {
    "cross_language_phenomenon": "requires verified es-en alignment evidence; absent from corpus",
    "lexical_or_orthographic_ambiguity": "requires the student's actual production; not released",
    "insufficient_evidence": "a semantic judgement produced by attribution, not a structure",
}


@dataclass(frozen=True)
class PatternProfile:
    """Structural description of one exact error pattern; no text or identifiers."""

    fingerprint: str
    exercise_format: str
    subjects: tuple[str, ...]
    incorrect_tokens: int
    dependency_interaction: bool
    has_preliminary_candidate: bool
    multiplicity: int
    students: int


def label_band(count: int) -> str:
    return "0" if count == 0 else "1" if count == 1 else "2+"


def error_band(count: int) -> str:
    if count < 1:
        raise ValueError("error pattern requires at least one incorrect token")
    return "1" if count == 1 else "2" if count == 2 else "3+"


def probability_stratum(profile: PatternProfile) -> str:
    """Mutually exclusive stratum: format x label density x incorrect-token band."""
    return (
        f"{profile.exercise_format}|labels={label_band(len(profile.subjects))}"
        f"|errors={error_band(profile.incorrect_tokens)}"
    )


def _quantile(ordered: list[int], q: float) -> int:
    return ordered[int((len(ordered) - 1) * q)]


def proposed_thresholds(profiles: Iterable[PatternProfile]) -> tuple[frozenset[str], int]:
    """Rare subjects (bottom quartile of error-event incidence) and the p90 multiplicity."""
    materialized = list(profiles)
    if not materialized:
        raise ValueError("empty pattern population")
    incidence: Counter[str] = Counter()
    for profile in materialized:
        for subject in profile.subjects:
            incidence[subject] += profile.multiplicity
    rare: frozenset[str] = frozenset()
    if incidence:
        cutoff = _quantile(sorted(incidence.values()), RARE_SUBJECT_QUANTILE)
        rare = frozenset(s for s, n in incidence.items() if n <= cutoff)
    multiplicity = _quantile(
        sorted(p.multiplicity for p in materialized), HIGH_MULTIPLICITY_QUANTILE
    )
    return rare, max(multiplicity, 2)


def directed_strata(
    profile: PatternProfile, *, rare_subjects: frozenset[str], high_multiplicity: int
) -> tuple[str, ...]:
    """Overlapping diagnostic tags; membership carries no inclusion probability."""
    n = len(profile.subjects)
    tags = ["no_labels" if n == 0 else "single_label" if n == 1 else "multilabel"]
    if profile.incorrect_tokens > 1:
        tags.append("multiple_errors")
    if profile.dependency_interaction:
        tags.append("dependency_interaction")
    if rare_subjects.intersection(profile.subjects):
        tags.append("rare_subject")
    if profile.multiplicity >= high_multiplicity:
        tags.append("high_multiplicity")
    if profile.multiplicity == 1:
        tags.append("singleton")
    if n and not profile.has_preliminary_candidate:
        tags.append("only_non_candidates")
    return tuple(tags)


def candidates(
    profiles: Iterable[PatternProfile], *, rare_subjects: frozenset[str], high_multiplicity: int
) -> tuple[Candidate, ...]:
    return tuple(
        Candidate(
            p.fingerprint,
            probability_stratum(p),
            directed_strata(p, rare_subjects=rare_subjects, high_multiplicity=high_multiplicity),
        )
        for p in sorted(profiles, key=lambda x: x.fingerprint)
    )


def population_fingerprint(population: Iterable[Candidate]) -> str:
    payload = sorted(
        [c.pattern_id, c.probability_stratum, sorted(c.diagnostic_strata)] for c in population
    )
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def dependency_interaction(neighborhoods: tuple[Neighborhood, ...], mask: tuple[int, ...]) -> bool:
    """True when an incorrect token's governor or direct dependent is also incorrect."""
    return any(
        (nb.governor is not None and mask[nb.governor.position] == 1)
        or any(mask[d.position] == 1 for d in nb.dependents)
        for nb in neighborhoods
    )


def routing_scenarios(
    profiles: Iterable[PatternProfile],
    *,
    usable_correct_events: int,
    correct_patterns: int,
    quarantined_error_events: int,
) -> dict[str, Any]:
    """Classifier-call volumes under exact caching and simple routing; not validated rules."""
    materialized = list(profiles)

    def scenario(selected: list[PatternProfile], note: str) -> dict[str, Any]:
        return {
            "calls": len(selected),
            "events_covered": sum(p.multiplicity for p in selected),
            "note": note,
        }

    events = sum(p.multiplicity for p in materialized)
    labelled = [p for p in materialized if p.subjects]
    candidate = [p for p in materialized if p.has_preliminary_candidate]
    return {
        "R0_no_cache_one_call_per_usable_error_event": {
            "calls": events,
            "events_covered": events,
            "note": "upper bound without deduplication",
        },
        "R1_exact_pattern_cache": scenario(
            materialized, "one call per exact semantic input; reuse is not validated routing"
        ),
        "R2_exact_cache_labelled_patterns_only": scenario(
            labelled,
            "unlabelled patterns routed to deterministic abstention/diagnostics, not to success",
        ),
        "R3_exact_cache_preliminary_candidates_only": scenario(
            candidate,
            "SENSITIVITY ONLY, NOT RECOMMENDED: filtering by eligibility before attribution "
            "can redirect errors of excluded subjects",
        ),
        "correct_events_assessability": {
            "usable_correct_events": usable_correct_events,
            "exact_correct_patterns": correct_patterns,
            "note": "no error classifier needed, but C_e assessability still requires a "
            "validated rule or evaluation before CORRECT_SUPPORTED can be asserted",
        },
        "excluded_quarantined_error_events": quarantined_error_events,
    }


@dataclass
class _Accumulator:
    exercise_format: str
    subjects: tuple[str, ...]
    incorrect_tokens: int
    dependency_interaction: bool
    has_preliminary_candidate: bool
    multiplicity: int = 0
    students: set[str] = field(default_factory=set)


def _distribution(values: Iterable[int]) -> dict[str, int] | None:
    ordered = sorted(values)
    return {str(q): _quantile(ordered, q) for q in QUANTILES} if ordered else None


def summarize(
    rows: Iterable[tuple[str, str, str]],
    event_to_prompt: Mapping[str, tuple[str, str]],
    annotations: Mapping[str, inventory.SourceAnnotation],
    eligible_subjects: frozenset[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (population report, evidence-extraction report); aggregate values only."""
    index = PatternIndex()
    profiles: dict[str, _Accumulator] = {}
    correct_patterns: set[str] = set()
    counts: Counter[str] = Counter()
    errors_per_student: Counter[str] = Counter()
    events_per_student: Counter[str] = Counter()
    evidence: Counter[str] = Counter()
    siblings: Counter[str] = Counter()
    dependents: Counter[str] = Counter()
    error_pos: Counter[str] = Counter()
    error_relation: Counter[str] = Counter()
    for event_id, student, raw in rows:
        if event_id not in event_to_prompt:
            raise ValueError("event missing approved metadata")
        prompt_key, _ = event_to_prompt[event_id]
        if prompt_key not in annotations:
            raise ValueError("event missing validated source annotation")
        annotation = annotations[prompt_key]
        payload = json.loads(raw)
        mask = tuple(row["outcome"] for row in payload["tokens"])
        if any(x not in (0, 1) for x in mask):
            raise ValueError("invalid training outcome")
        counts["events"] += 1
        events_per_student[student] += 1
        errors_per_student[student] += int(any(mask))
        for token in payload["tokens"]:
            evidence["tokens"] += 1
            evidence["tokens_missing_pos"] += int(not token["pos"])
            evidence["tokens_missing_relation"] += int(not token["dependency"])
            evidence["tokens_empty_morphology"] += int(token["morph"] in ("", "_"))
        try:
            pattern = inventory._pattern(payload, annotation)
        except (ValueError, TypeError, KeyError):
            counts["quarantined_events"] += 1
            counts["quarantined_error_events"] += int(any(mask))
            continue
        fingerprint = index.add(pattern)
        neighborhoods = extract(pattern.request.tokens, mask)
        if not any(mask):
            counts["usable_correct_events"] += 1
            correct_patterns.add(fingerprint)
            continue
        counts["usable_error_events"] += 1
        interaction = dependency_interaction(neighborhoods, mask)
        evidence["error_events"] += 1
        evidence["error_events_with_dependency_interaction"] += int(interaction)
        for nb in neighborhoods:
            evidence["neighborhoods"] += 1
            evidence["incorrect_root_tokens"] += int(nb.governor is None)
            evidence["governor_also_incorrect"] += int(
                nb.governor is not None and mask[nb.governor.position] == 1
            )
            evidence["with_any_dependent"] += int(bool(nb.dependents))
            evidence["any_dependent_incorrect"] += int(
                any(mask[d.position] == 1 for d in nb.dependents)
            )
            evidence["any_sibling_incorrect"] += int(
                any(mask[s.position] == 1 for s in nb.siblings)
            )
            evidence["relational_tokens_total"] += (
                int(nb.governor is not None) + len(nb.dependents) + len(nb.siblings)
            )
            siblings[str(min(len(nb.siblings), 3))] += 1
            dependents[str(min(len(nb.dependents), 3))] += 1
            error_pos[nb.incorrect.pos or "MISSING"] += 1
            error_relation[nb.incorrect.relation or "MISSING"] += 1
        accumulator = profiles.get(fingerprint)
        if accumulator is None:
            accumulator = _Accumulator(
                pattern.exercise_format,
                annotation.subjects,
                sum(mask),
                interaction,
                bool(eligible_subjects.intersection(annotation.subjects)),
            )
            profiles[fingerprint] = accumulator
        accumulator.multiplicity += 1
        accumulator.students.add(student)
    if not profiles:
        raise ValueError("no usable error patterns")
    finished = [
        PatternProfile(
            fp,
            a.exercise_format,
            a.subjects,
            a.incorrect_tokens,
            a.dependency_interaction,
            a.has_preliminary_candidate,
            a.multiplicity,
            len(a.students),
        )
        for fp, a in profiles.items()
    ]
    rare, high = proposed_thresholds(finished)
    population = candidates(finished, rare_subjects=rare, high_multiplicity=high)
    by_id = {p.fingerprint: p for p in finished}
    probability: dict[str, Counter[str]] = defaultdict(Counter)
    directed: dict[str, Counter[str]] = defaultdict(Counter)
    for candidate in population:
        events = by_id[candidate.pattern_id].multiplicity
        probability[candidate.probability_stratum]["patterns"] += 1
        probability[candidate.probability_stratum]["events"] += events
        for tag in candidate.diagnostic_strata:
            directed[tag]["patterns"] += 1
            directed[tag]["events"] += events
    reconciliation = {
        "probability_strata_patterns_sum": sum(c["patterns"] for c in probability.values()),
        "probability_strata_events_sum": sum(c["events"] for c in probability.values()),
        "error_patterns": len(finished),
        "usable_error_events": counts["usable_error_events"],
    }
    if (
        reconciliation["probability_strata_patterns_sum"] != len(finished)
        or reconciliation["probability_strata_events_sum"] != counts["usable_error_events"]
    ):
        raise ValueError("population strata do not reconcile")
    population_report: dict[str, Any] = {
        "schema": POPULATION_VERSION,
        "status": "CANDIDATE_FRAMEWORK_NO_SAMPLE_FROZEN",
        "unit": "exact error pattern (usable dependency graph)",
        "counts": dict(sorted(counts.items())),
        "unique_patterns": len(index.counts),
        "unique_error_patterns": len(finished),
        "unique_correct_patterns": len(correct_patterns),
        "population_fingerprint": population_fingerprint(population),
        "probability_strata": {k: dict(v) for k, v in sorted(probability.items())},
        "directed_strata": {k: dict(v) for k, v in sorted(directed.items())},
        "directed_strata_not_locally_derivable": NOT_LOCALLY_DERIVABLE,
        "proposed_thresholds": {
            "status": "PROPOSED_NOT_APPROVED",
            "rare_subject_rule": f"error-event incidence <= quantile {RARE_SUBJECT_QUANTILE}",
            "rare_subjects": sorted(rare),
            "high_multiplicity_rule": f"multiplicity >= max(2, quantile {HIGH_MULTIPLICITY_QUANTILE})",
            "high_multiplicity_threshold": high,
        },
        "error_pattern_multiplicity_quantiles": _distribution(p.multiplicity for p in finished),
        "students_per_error_pattern_quantiles": _distribution(p.students for p in finished),
        "error_events_per_student_quantiles": _distribution(errors_per_student.values()),
        "events_per_student_quantiles": _distribution(events_per_student.values()),
        "routing_scenarios": routing_scenarios(
            finished,
            usable_correct_events=counts["usable_correct_events"],
            correct_patterns=len(correct_patterns),
            quarantined_error_events=counts["quarantined_error_events"],
        ),
        "reconciliation": reconciliation,
        "not_chosen_here": [
            "seed",
            "audit fraction",
            "sample sizes",
            "model",
            "provider",
            "budget",
            "acceptance thresholds",
            "transmission authorization",
        ],
    }
    evidence_report: dict[str, Any] = {
        "schema": EVIDENCE_VERSION,
        "scope": "usable (structurally valid) authorized training events",
        "counts": dict(sorted(evidence.items())),
        "siblings_per_neighborhood": dict(sorted(siblings.items())),
        "dependents_per_neighborhood": dict(sorted(dependents.items())),
        "incorrect_token_pos": dict(sorted(error_pos.items())),
        "incorrect_token_relation": dict(sorted(error_relation.items())),
        "interpretation": "Neighborhoods are deterministic syntactic context of the "
        "post-response reference; they do not propagate errors or establish causation.",
    }
    return population_report, evidence_report


def run() -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the guarded, fingerprint-verified training projection; aggregate output only."""
    metadata, annotations, eligible = inventory.load_inputs()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        verified = VerifiedRows(cx)
        rows = ((event_id, student, raw) for event_id, student, _, _, raw in verified)
        population_report, evidence_report = summarize(rows, metadata, annotations, eligible)
        verified.check()
    if verified.count != len(metadata):
        raise ValueError("training event reconciliation failure")
    for report in (population_report, evidence_report):
        report["store_content_fingerprint"] = STORE_FINGERPRINT
        report["preliminary_eligibility_fingerprint"] = inventory.ELIGIBILITY_FINGERPRINT
    return population_report, evidence_report
