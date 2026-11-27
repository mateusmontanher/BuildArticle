"""G6.6 production tooling: outcome-blind tranche ranking and the authorization gate."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import g6_g66_production as g66  # noqa: E402


def test_tranche_rank_is_deterministic_and_outcome_blind() -> None:
    assert g66._rank("student-1") == g66._rank("student-1") != g66._rank("student-2")


def test_dispatch_refuses_without_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(g66, "EXECUTION", tmp_path / "missing.json")
    with pytest.raises(SystemExit, match="REFUSED"):
        g66.dispatch_check()
    incomplete = tmp_path / "auth.json"
    incomplete.write_text('{"researcher_authorization": "yes"}', encoding="utf-8")
    monkeypatch.setattr(g66, "EXECUTION", incomplete)
    with pytest.raises(SystemExit, match="lacks"):
        g66.dispatch_check()


def test_dispatch_scope_refuses_unknown_population() -> None:
    with pytest.raises(SystemExit, match="unknown population"):
        g66.dispatch_scope({"population": "everyone"})


def test_hybrid_scope_requires_matching_route_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import json

    routes = tmp_path / "routes.json"
    text = json.dumps({"semantic_classifications_remaining": ["b", "a"]})
    routes.write_text(text, encoding="utf-8")
    report = tmp_path / "report.json"
    sha = hashlib.sha256(text.encode()).hexdigest()
    report.write_text(
        json.dumps({"a4_population_dry_run": {"restricted_route_table_sha256": sha}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(g66, "ROUTES", routes)
    monkeypatch.setattr(g66, "ROUTES_REPORT", report)
    assert g66.dispatch_scope({"population": "full_training_hybrid_v1"}) == ["a", "b"]
    routes.write_text(text + " ", encoding="utf-8")
    with pytest.raises(SystemExit, match="does not match"):
        g66.dispatch_scope({"population": "full_training_hybrid_v1"})
