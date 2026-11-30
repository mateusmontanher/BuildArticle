"""W6 - scripts/lp_run.py end-to-end on the synthetic fakes (``--providers fake``)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from buildarticle.longitudinal.history import read_jsonl
from buildarticle.longitudinal.mock_providers import FAKE_N_DAYS, fake_subagent_respond

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "lp_run.py"


def _cli() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lp_run_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_fake_pipeline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli = _cli()
    base = ["--run-dir", str(tmp_path), "--providers", "fake"]
    assert cli.main([*base, "schedule", "--trajectories", "lp1-A-r1,lp1-B-r1", "--seed", "5"]) == 0
    assert cli.main([*base, "generate", "--trajectory", "lp1-A-r1", "--simulator", "mock"]) == 0
    # external route: one request per call until all responses exist
    for day in range(1, FAKE_N_DAYS + 1):
        code = cli.main([*base, "generate", "--trajectory", "lp1-B-r1", "--simulator", "external"])
        assert code == cli.EXIT_NEEDS_EXTERNAL
        fake_subagent_respond(tmp_path / "simulator" / "lp1-B-r1" / f"d{day:02d}_request.json")
    assert cli.main([*base, "generate", "--trajectory", "lp1-B-r1", "--simulator", "external"]) == 0
    capsys.readouterr()
    assert (
        cli.main(
            [
                *base,
                "replay",
                "--models",
                "P,JEV,QWEN",
                "--trajectory-workers",
                "2",
                "--concurrency",
                "P=1,JEV=2,QWEN=2",
            ]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["n_associations"] == 2 * FAKE_N_DAYS * 8 * 3
    assert cli.main([*base, "status"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert {t["checkpoint"] for t in status["trajectories"].values()} == {"SEALED"}
    assert status["remaining_budget_usd"]["JEV"] == 0.0  # nothing authorized without --budget
    ledger_ops = {r["op"] for r in read_jsonl(tmp_path / "ledger" / "usage.jsonl")[0]}
    assert "usage" in ledger_ops  # simulator usage recorded (no spend)


def test_cli_rejects_bad_trajectory_and_missing_component(tmp_path: Path) -> None:
    cli = _cli()
    with pytest.raises(SystemExit):
        cli.main(
            [
                "--run-dir",
                str(tmp_path),
                "--providers",
                "fake",
                "schedule",
                "--trajectories",
                "bad id",
                "--seed",
                "1",
            ]
        )
    with pytest.raises(SystemExit, match="not available"):
        cli.main(
            [
                "--run-dir",
                str(tmp_path),
                "--providers",
                "fake",
                "--wire",
                "bank=buildarticle.longitudinal.no_such_module:x",
                "schedule",
                "--trajectories",
                "lp1-A-r1",
                "--seed",
                "1",
            ]
        )
