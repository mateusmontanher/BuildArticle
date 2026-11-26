"""Synthetic tests for exact pattern multiplicity and aggregate-only output."""

import json
from typing import Any, cast

from buildarticle.data.c064.g6.inventory import SourceAnnotation, summarize


def test_inventory_reuses_exact_payload_but_never_merges_distinct_masks() -> None:
    token = {
        "token_id": "synthetic001",
        "surface": "synthetic",
        "pos": "N",
        "morph": "_",
        "dependency": "root",
        "head": "0",
    }

    def payload(label: int) -> str:
        return json.dumps(
            {
                "tokens": [{**token, "outcome": label}],
                "prompt": "synthetic prompt",
                "header": {"format": "reverse_translate"},
            }
        )

    records = [
        ("a", "s1", "train", payload(1)),
        ("b", "s2", "dev", payload(1)),
        ("c", "s1", "test", payload(0)),
    ]
    report = summarize(
        records,
        dict.fromkeys(("a", "b", "c"), ("p", "i")),
        {"p": SourceAnnotation(("subject",), "revision")},
    )
    assert report["unique_patterns"] == 2
    assert report["unique_error_patterns"] == 1
    assert report["potential_error_cache_reuse"] == 1
    assert "synthetic prompt" not in json.dumps(report)
    assert "s1" not in json.dumps(report)


def test_event_strata_reconcile_and_preliminary_eligibility_is_distinct() -> None:
    token = {
        "token_id": "synthetic001",
        "surface": "x",
        "pos": "N",
        "morph": "_",
        "dependency": "root",
        "head": "0",
        "outcome": 1,
    }
    raw = json.dumps({"tokens": [token], "prompt": "synthetic", "header": {"format": "tap"}})
    records = [
        ("a", "student_a", "dev", raw),
        ("b", "student_b", "test", raw),
        ("c", "student_b", "test", raw),
    ]
    annotations = {
        "p": SourceAnnotation(("candidate", "other"), "r"),
        "q": SourceAnnotation(("other",), "r"),
        "z": SourceAnnotation((), "r"),
    }
    report = summarize(
        records,
        {"a": ("p", "i"), "b": ("q", "j"), "c": ("z", "k")},
        annotations,
        frozenset({"candidate"}),
    )
    strata = cast(dict[str, Any], report["event_strata"])
    assert strata["preliminary_candidate_presence"]["contains_preliminary_candidate"]["events"] == 1
    assert strata["preliminary_candidate_presence"]["only_non_candidates"]["events"] == 1
    assert strata["preliminary_candidate_presence"]["no_source_subjects"]["events"] == 1
    assert strata["provider_partition"]["test"]["events"] == 2
    assert sum(v["events"] for v in strata["subject_density"].values()) == 3
    assert "student_a" not in json.dumps(report)
