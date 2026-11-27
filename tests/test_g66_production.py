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
