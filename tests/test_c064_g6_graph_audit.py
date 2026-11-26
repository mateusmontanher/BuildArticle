"""Synthetic provider-position validation and overlapping anomaly checks."""

from buildarticle.data.c064.g6.graph_audit import graph_status, summarize


def token(position: int, head: str, relation: str = "dep") -> dict[str, object]:
    return {"token_id": f"synthetic0{position:02d}", "head": head,
            "dependency": relation, "outcome": 0}


def test_overlapping_anomalies_and_explicit_positions() -> None:
    tokens = [token(1, "0", "ROOT"), token(2, "2"), token(3, "9")]
    status = graph_status(tokens)
    assert status == {"self_head", "cycle", "head_references_absent_position"}
    reordered = [token(2, "0", "ROOT"), token(1, "2")]
    assert graph_status(reordered) == {"noncontiguous_or_unordered_positions"}
    report = summarize([{"tokens": tokens, "header": {"format": "reverse_tap"}}])
    assert report["totals"]["quarantined_events"] == 1
    assert report["overlapping_reasons"]["cycle"] == 1
