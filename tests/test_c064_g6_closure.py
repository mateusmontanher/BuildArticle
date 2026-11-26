"""Synthetic Phase I closure tests: attribution glue, policy comparison, pilot population.

No real student data, references or provider calls are used.
"""

from __future__ import annotations

import json
import sqlite3
from fractions import Fraction
from pathlib import Path

import pytest

from buildarticle.data.c064.g6 import population
from buildarticle.data.c064.g6.aggregation import (
    EventSubject,
    attribute_event,
    occurrences_from_result,
)
from buildarticle.data.c064.g6.evidence import (
    AttributionInput,
    AttributionResult,
    Outcome,
    SubjectEvidence,
    Token,
)
from buildarticle.data.c064.g6.inventory import SourceAnnotation
from buildarticle.data.c064.g6.pilot import sample
from buildarticle.data.c064.g6.policies import Policy, State
from buildarticle.data.c064.g6.policy_comparison import PolicyRow, summarize
from buildarticle.data.c064.g6.store import VerifiedRows

TOKENS = (
    Token(0, "a", "DET", (), "det", 1),
    Token(1, "b", "NOUN", (), "root", None),
    Token(2, "c", "ADJ", (), "amod", 1),
)
REQUEST = AttributionInput(TOKENS, (1, 0, 0), "p", ("s1", "s2", "s3"), None, "v1")


def _result(*evidence: SubjectEvidence, **flags: bool) -> AttributionResult:
    return AttributionResult(
        Outcome.SUCCESS,
        evidence,
        ("alt",) if flags.get("competing") else (),
        flags.get("insufficient", False),
        flags.get("outside", False),
        flags.get("unattributable", False),
        flags.get("defect", False),
        "synthetic-model",
        "v1",
    )


def test_cached_pattern_result_aggregates_per_event_with_flags() -> None:
    result = _result(
        SubjectEvidence("s1", (0,), (1,), True, "agreement", State.ERROR_SUPPORTED),
        SubjectEvidence("s2", (2,), (), True, "adjective", State.CORRECT_SUPPORTED),
        SubjectEvidence("s2", (), (1,), None, "competing", State.AMBIGUOUS),
        outside=True,
        defect=True,
    )
    first = attribute_event("e1", "pattern", REQUEST, result)
    second = attribute_event("e2", "pattern", REQUEST, result)
    assert [s.state for s in first.subjects] == [
        State.ERROR_SUPPORTED,
        State.AMBIGUOUS,
        State.UNOBSERVED,
    ]
    assert first.subjects[1].has_conflicting_states
    assert first.outside_taxonomy and first.possible_annotation_defect
    assert first.model_provenance == "synthetic-model" and first.protocol_version == "v1"
    assert {s.event_id for s in second.subjects} == {"e2"}
    assert all(o.provenance == "synthetic-model|v1" for o in occurrences_from_result(result))


def test_attribution_glue_rejects_failures_and_invalid_evidence() -> None:
    failure = AttributionResult(
        Outcome.TECHNICAL_FAILURE, (), (), False, False, False, False, "m", "v1", "timeout"
    )
    with pytest.raises(ValueError, match="technical"):
        attribute_event("e", "pattern", REQUEST, failure)
    with pytest.raises(ValueError, match="technical"):
        occurrences_from_result(failure)
    wrong = _result(SubjectEvidence("s1", (1,), (), True, "", State.ERROR_SUPPORTED))
    with pytest.raises(ValueError, match="incorrect token"):
        attribute_event("e", "pattern", REQUEST, wrong)
    outside = _result(SubjectEvidence("zz", (0,), (), True, "", State.ERROR_SUPPORTED))
    with pytest.raises(ValueError, match="candidate"):
        attribute_event("e", "pattern", REQUEST, outside)
    with pytest.raises(ValueError, match="fingerprint"):
        attribute_event("e", "", REQUEST, _result())


def _row(i: int, state: State, *, errors: bool = True, cluster: str = "c") -> PolicyRow:
    subject = EventSubject(f"e{i}", "s", True, state, state is not State.UNOBSERVED, (), False)
    return PolicyRow(subject, errors, cluster, (("format", "f"),))


def test_policy_comparison_reproduces_specified_worked_example() -> None:
    rows = (
        [_row(i, State.CORRECT_SUPPORTED, errors=False) for i in range(60)]
        + [_row(60 + i, State.ERROR_SUPPORTED) for i in range(25)]
        + [_row(85 + i, State.AMBIGUOUS) for i in range(15)]
    )
    report = summarize(rows)
    rates = {k: v["overall"]["error_rate"] for k, v in report["policies"].items()}
    assert rates["O_FULL"] == pytest.approx(0.25)
    assert rates["ABSTAIN"] == pytest.approx(25 / 85)
    assert rates["PESSIMISTIC"] == pytest.approx(0.40)
    assert rates["O_EVAL"] == pytest.approx(0.25)
    assert report["policies"]["ABSTAIN"]["overall"]["coverage"] == pytest.approx(0.85)
    assert report["policies"]["ABSTAIN"]["censored_raw_states"] == {"AMBIGUOUS": 15}
    assert report["policies"]["ABSTAIN_PARTIAL"]["overall"]["observed"] == 85
    assert report["policies"]["PESSIMISTIC"]["by_stratum"]["format"]["f"]["errors"] == 40
    assert "e1" not in json.dumps(report)


def test_policy_comparison_censoring_by_cluster_and_duplicates() -> None:
    rows = [_row(0, State.UNOBSERVED, cluster="a"), _row(1, State.ERROR_SUPPORTED, cluster="b")]
    report = summarize(rows, (Policy.O_FULL, Policy.ABSTAIN))
    assert report["policies"]["O_FULL"]["overall"]["coverage"] == 1
    assert report["policies"]["ABSTAIN"]["cluster_coverage_quantiles"]["0.0"] == 0
    assert report["policies"]["ABSTAIN"]["cluster_coverage_quantiles"]["1.0"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        summarize([rows[0], rows[0]])


def _profile(fp: str, **kw: object) -> population.PatternProfile:
    values: dict[str, object] = {
        "exercise_format": "reverse_translate",
        "subjects": ("s",),
        "incorrect_tokens": 1,
        "dependency_interaction": False,
        "has_preliminary_candidate": True,
        "multiplicity": 1,
        "students": 1,
    }
    values.update(kw)
    return population.PatternProfile(fp, **values)  # type: ignore[arg-type]


def test_population_strata_thresholds_and_routing() -> None:
    profiles = [
        _profile("a", subjects=(), multiplicity=5, students=3, has_preliminary_candidate=False),
        _profile("b", subjects=("s", "t"), incorrect_tokens=2, dependency_interaction=True),
        _profile("c", subjects=("rare",), has_preliminary_candidate=False),
        _profile("d", multiplicity=9, students=4),
    ]
    rare, high = population.proposed_thresholds(profiles)
    assert "rare" in rare and high >= 2
    pool = population.candidates(profiles, rare_subjects=rare, high_multiplicity=high)
    tags = {c.pattern_id: set(c.diagnostic_strata) for c in pool}
    assert tags["a"] >= {"no_labels"} and "only_non_candidates" not in tags["a"]
    assert tags["b"] >= {"multilabel", "multiple_errors", "dependency_interaction", "singleton"}
    assert tags["c"] >= {"single_label", "rare_subject", "only_non_candidates"}
    assert "high_multiplicity" in tags["d"]
    assert {c.probability_stratum for c in pool} >= {
        "reverse_translate|labels=0|errors=1",
        "reverse_translate|labels=2+|errors=2",
    }
    assert population.population_fingerprint(pool) == population.population_fingerprint(
        tuple(reversed(pool))
    )
    routes = population.routing_scenarios(
        profiles, usable_correct_events=10, correct_patterns=3, quarantined_error_events=1
    )
    assert routes["R0_no_cache_one_call_per_usable_error_event"]["calls"] == 16
    assert routes["R1_exact_pattern_cache"]["calls"] == 4
    assert routes["R2_exact_cache_labelled_patterns_only"]["events_covered"] == 11
    assert routes["R3_exact_cache_preliminary_candidates_only"]["calls"] == 2
    split = sample(
        pool,
        seed="synthetic",
        audit_fraction=Fraction(1, 2),
        probability_sizes={},
        directed_limits={},
    )
    assert split == ()


def _raw(outcomes: tuple[int, ...], heads: tuple[str, ...], rels: tuple[str, ...]) -> str:
    tokens = [
        {
            "token_id": f"synthetic0{i + 1}",
            "surface": f"w{i}",
            "pos": "NOUN",
            "morph": "_",
            "dependency": rel,
            "head": head,
            "outcome": label,
        }
        for i, (label, head, rel) in enumerate(zip(outcomes, heads, rels, strict=True))
    ]
    return json.dumps({"tokens": tokens, "prompt": "synthetic", "header": {"format": "tap"}})


def test_population_summary_reconciles_and_quarantines_without_repair() -> None:
    valid = _raw((1, 1), ("2", "0"), ("nsubj", "root"))
    correct = _raw((0, 0), ("2", "0"), ("nsubj", "root"))
    broken = _raw((1, 0), ("1", "0"), ("nsubj", "root"))
    rows = [
        ("evq1", "stq1", valid),
        ("evq2", "stq2", valid),
        ("evq3", "stq1", correct),
        ("evq4", "stq2", broken),
    ]
    meta = {e: ("p", "i") for e in ("evq1", "evq2", "evq3", "evq4")}
    report, evidence = population.summarize(
        rows, meta, {"p": SourceAnnotation(("s",), "r")}, frozenset({"s"})
    )
    assert report["unique_error_patterns"] == 1 and report["unique_correct_patterns"] == 1
    assert report["counts"]["quarantined_error_events"] == 1
    assert report["directed_strata"]["dependency_interaction"] == {"patterns": 1, "events": 2}
    assert evidence["counts"]["neighborhoods"] == 4
    assert evidence["counts"]["governor_also_incorrect"] == 2
    assert evidence["counts"]["incorrect_root_tokens"] == 2
    text = json.dumps([report, evidence])
    assert "stq1" not in text and "synthetic" not in text and "evq1" not in text
    with pytest.raises(ValueError, match="metadata"):
        population.summarize(
            [("x", "u", valid)], meta, {"p": SourceAnnotation((), "r")}, frozenset()
        )


def test_verified_rows_detects_content_drift(tmp_path: Path) -> None:
    path = tmp_path / "s.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
        db.execute(
            "CREATE TABLE events (event_id TEXT, student_ref TEXT, provider TEXT, "
            "replay_order INTEGER, payload TEXT)"
        )
        db.execute("INSERT INTO events VALUES ('e', 'u', 'train', 0, '{}')")
        import hashlib

        row = json.dumps(["e", "u", "train", 0, "{}"], separators=(",", ":")) + "\n"
        expected = hashlib.sha256(row.encode()).hexdigest()
        db.executemany(
            "INSERT INTO metadata VALUES (?, ?)",
            [("schema", "c064-g6-training-token-store-v1"), ("content_sha256", expected)],
        )
    with sqlite3.connect(path) as db:
        verified = VerifiedRows(db, expected)
        assert list(verified) == [("e", "u", "train", 0, "{}")]
        verified.check()
        db.execute("UPDATE events SET payload = '{ }'")
        drifted = VerifiedRows(db, expected)
        with pytest.raises(ValueError, match="fingerprint"):
            drifted.check()
        list(drifted)
        with pytest.raises(ValueError, match="fingerprint"):
            drifted.check()
        with pytest.raises(ValueError, match="metadata"):
            VerifiedRows(db, "0" * 64)
