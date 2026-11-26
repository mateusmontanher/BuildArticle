"""Synthetic aggregate audit checks; no protected data."""

from buildarticle.data.c064.g6.audit import summarize


def test_graph_and_outcome_counts_are_aggregate_only() -> None:
    def token(identifier: str, head: str, outcome: int) -> dict[str, object]:
        return {"token_id": identifier, "surface": "secret", "pos": "N", "morph": "_",
                "dependency": "dep", "head": head, "outcome": outcome}

    report = summarize([
        {"tokens": [token("event0000001", "0", 0), token("event0000002", "1", 1)]},
        {"tokens": [token("event0000001", "2", 0), token("event0000002", "1", 0)]},
        {"tokens": [token("event0000001", "9", 0)]},
    ])
    assert report["counts"]["events"] == 3
    assert report["counts"]["tokens"] == 5
    assert report["counts"]["valid_tree_events"] == 1
    assert report["counts"]["cycle_events"] == 1
    assert report["counts"]["out_of_range_head_events"] == 1
    assert report["counts"]["incorrect_tokens"] == 1
    assert "secret" not in str(report)
