"""Provisional exact-pattern inventory over an authorized G6 training projection.

The source-to-evidence mapping must be audited before conclusions are promoted. All
payloads and identifiers remain in memory; the returned report contains counts only.
"""

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access, common
from buildarticle.data.c064.g6.evidence import AttributionInput, Token, extract
from buildarticle.data.c064.g6.graph_audit import graph_status
from buildarticle.data.c064.g6.patterns import Pattern, PatternIndex
from buildarticle.data.c064.g6.store import STORE, STORE_FINGERPRINT, VerifiedRows
from buildarticle.data.c064.g52r.eligibility import semantic_fingerprint


@dataclass(frozen=True)
class SourceAnnotation:
    subjects: tuple[str, ...]
    revision: str


def _load_annotations() -> dict[str, SourceAnnotation]:
    result: dict[str, SourceAnnotation] = {}
    with access.connect_ro() as cx:
        for key, record in cx.execute(
            "SELECT u.prompt_key,k.record FROM units u JOIN cache k ON k.cache_key=u.cache_key "
            "WHERE u.phase='A1' AND u.pass_kind='primary' AND u.status='VALIDATED'"
        ):
            if key in result:
                raise ValueError("duplicate annotation key")
            content = json.loads(record)
            subjects = tuple(sorted(s["subject_id"] for s in content["subjects"]))
            result[key] = SourceAnnotation(
                subjects, hashlib.sha256(record.encode("utf-8")).hexdigest()
            )
    return result


def _pattern(payload: Mapping[str, Any], annotation: SourceAnnotation) -> Pattern:
    rows = payload["tokens"]
    if graph_status(rows):
        raise ValueError("invalid provider dependency graph")
    provider_to_offset = {int(row["token_id"][-2:]): i for i, row in enumerate(rows)}
    tokens: list[Token] = []
    for i, row in enumerate(rows):
        head = int(row["head"])
        tokens.append(
            Token(
                i,
                row["surface"],
                row["pos"],
                (("provider_raw", row["morph"]),),
                row["dependency"],
                None if head == 0 else provider_to_offset[head],
            )
        )
    mask = tuple(row["outcome"] for row in rows)
    # Invalid trees remain quarantined, rather than inventing a semantic payload.
    extract(tuple(tokens), mask)
    if payload["prompt"] is None:
        raise ValueError("missing source prompt")
    request = AttributionInput(
        tuple(tokens),
        mask,
        payload["prompt"],
        annotation.subjects,
        None,
        "g6-attribution-provisional-v1",
    )
    return Pattern(
        request,
        payload["header"].get("format", ""),
        "es",
        "en",
        annotation.revision,
        common.TAXONOMY_VERSION,
    )


def summarize(
    records: Iterable[tuple[str, str, str, str]],
    event_to_prompt: Mapping[str, tuple[str, str]],
    annotations: Mapping[str, SourceAnnotation],
    eligible_subjects: frozenset[str] | None = None,
) -> dict[str, object]:
    """Return aggregate-only diagnostics, or fail closed on an unreconciled event."""
    index = PatternIndex()
    counts: Counter[str] = Counter()
    masks_by_item: dict[str, set[tuple[int, ...]]] = defaultdict(set)
    subjects: Counter[str] = Counter()
    strata: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    per_student: Counter[str] = Counter()
    pattern_students: dict[str, set[str]] = defaultdict(set)
    for event_id, student, provider, raw in records:
        if event_id not in event_to_prompt:
            raise ValueError("event missing approved metadata")
        prompt_key, item = event_to_prompt[event_id]
        if prompt_key not in annotations:
            raise ValueError("event missing validated source annotation")
        annotation = annotations[prompt_key]
        payload = json.loads(raw)
        rows = payload["tokens"]
        mask = tuple(row["outcome"] for row in rows)
        if any(x not in (0, 1) for x in mask):
            raise ValueError("invalid training outcome")
        counts["events"] += 1
        counts["tokens"] += len(rows)
        counts["error_tokens"] += sum(mask)
        counts["events_with_errors" if any(mask) else "fully_correct_events"] += 1
        counts[f"label_density_{min(len(annotation.subjects), 2)}"] += 1
        counts[f"incorrect_tokens_{min(sum(mask), 3)}"] += 1
        per_student[student] += 1
        subject_set = set(annotation.subjects)
        if not subject_set:
            candidate_category = "no_source_subjects"
        elif eligible_subjects is None:
            candidate_category = "eligibility_not_supplied"
        elif subject_set & eligible_subjects:
            candidate_category = "contains_preliminary_candidate"
        else:
            candidate_category = "only_non_candidates"
        graph_issues = graph_status(rows)
        dimensions = {
            "provider_partition": provider,
            "exercise_format": str(payload["header"].get("format", "missing")),
            "subject_density": str(len(annotation.subjects)),
            "sentence_length": str(len(rows)),
            "incorrect_tokens": str(sum(mask)),
            "preliminary_candidate_presence": candidate_category,
            "alignment_quality": "cross_language_not_established",
            "graph_quality": "quarantined" if graph_issues else "valid",
        }
        for dimension, value in dimensions.items():
            metrics = strata[dimension][value]
            metrics["events"] += 1
            metrics["token_observations"] += len(rows)
            metrics["error_events"] += bool(sum(mask))
            metrics["incorrect_tokens"] += sum(mask)
        for subject in annotation.subjects:
            subjects[subject] += 1
            metrics = strata["subject_event_incidences"][subject]
            metrics["events"] += 1
            metrics["token_observations"] += len(rows)
            metrics["error_events"] += bool(sum(mask))
            metrics["incorrect_tokens"] += sum(mask)
        masks_by_item[item].add(mask)
        try:
            pattern = _pattern(payload, annotation)
        except (ValueError, TypeError, KeyError):
            counts["quarantined_structure"] += 1
            continue
        fingerprint = index.add(pattern)
        pattern_students[fingerprint].add(student)
        counts["usable_events"] += 1
        if any(mask):
            counts["usable_error_events"] += 1
    unique_errors = sum(
        1 for value in index.payloads.values() if any(json.loads(value)["request"]["error_mask"])
    )
    grouping_fingerprint = hashlib.sha256(
        json.dumps(sorted(index.counts.items()), separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "status": "PROVISIONAL_MAPPING_NOT_AUDITED",
        "counts": dict(sorted(counts.items())),
        "unique_patterns": len(index.counts),
        "unique_error_patterns": unique_errors,
        "potential_error_cache_reuse": counts["usable_error_events"] - unique_errors,
        "grouping_fingerprint": grouping_fingerprint,
        "multiplicity_distribution": dict(sorted(Counter(index.counts.values()).items())),
        "distinct_masks_per_item_distribution": dict(
            sorted(Counter(map(len, masks_by_item.values())).items())
        ),
        "event_subject_incidences": dict(sorted(subjects.items())),
        "event_strata": {
            dimension: {
                value: dict(sorted(metrics.items())) for value, metrics in sorted(values.items())
            }
            for dimension, values in sorted(strata.items())
        },
        "events_per_student_distribution": dict(sorted(Counter(per_student.values()).items())),
        "students_per_pattern_distribution": dict(
            sorted(Counter(map(len, pattern_students.values())).items())
        ),
        "strata_note": "Subject event incidences overlap; other dimensions partition events. "
        "No student identifiers or individual masks are reported. Eligibility is preliminary.",
        "caveat": "Exact provisional payload equality only; no routing or attribution has been validated.",
    }


ELIGIBILITY_FINGERPRINT = "d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1"


def load_eligible() -> frozenset[str]:
    """Preliminary G5.2-R candidates; used only for strata, never to filter L_e."""
    policy_path = Path("data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json")
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    expected = ELIGIBILITY_FINGERPRINT
    if (
        policy.get("status") != "PRELIMINARY_FROZEN"
        or semantic_fingerprint(policy) != expected
        or policy.get("semantic_fingerprint", {}).get("value") != expected
    ):
        raise ValueError("preliminary eligibility fingerprint mismatch")
    eligible = frozenset(
        subject
        for subject, disposition in policy["dispositions"].items()
        if disposition["training"] == "CANDIDATE"
    )
    if len(eligible) != 27:
        raise ValueError("unexpected preliminary candidate count")
    return eligible


def load_inputs() -> tuple[
    dict[str, tuple[str, str]], dict[str, SourceAnnotation], frozenset[str]
]:
    """Approved event metadata, effective source-only annotations and candidates."""
    metadata = {e.event_id: (e.prompt_key, e.item) for e in access.iter_train_events()}
    return metadata, _load_annotations(), load_eligible()


def run() -> dict[str, object]:
    """Read restricted train data locally and return no row-level fields."""
    metadata, annotations, eligible = load_inputs()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        verified = VerifiedRows(cx)
        rows = ((e, s, p, raw) for e, s, p, _, raw in verified)
        report = summarize(rows, metadata, annotations, eligible)
        verified.check()
    report["preliminary_eligibility_fingerprint"] = ELIGIBILITY_FINGERPRINT
    report["store_content_fingerprint"] = STORE_FINGERPRINT
    counts = report["counts"]
    if not isinstance(counts, dict) or counts.get("events") != len(metadata):
        raise ValueError("training event reconciliation failure")
    return report
