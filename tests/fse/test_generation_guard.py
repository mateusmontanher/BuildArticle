"""The production round boundary must fail closed before opening or creating requests."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.generation.driver import run_round
from buildarticle.fse.generation.freeze import (
    REPO_ROOT,
    required_generation_artifacts,
    verify_freeze,
    verify_spec,
)
from tests.fse.test_t2_support import (
    daily_days,
    fixture_agenda,
    frozen_profiles,
    make_bank,
    make_engine,
)

DESIGN = REPO_ROOT / "configs/fse/design_100day_v1.json"


def manifest(tmp_path: Path) -> tuple[Path, str]:
    design_bytes = DESIGN.read_bytes()
    design = json.loads(design_bytes)
    data = {
        "format": "fse-replay-freeze-anchor-v1",
        "status": "FROZEN",
        "design_file_sha256": hashlib.sha256(design_bytes).hexdigest(),
        "trajectory_specs": {tid: "a" * 64 for tid in design["trajectories"]},
        "generation_artifact_sha256": {
            p: hashlib.sha256((REPO_ROOT / p).read_bytes()).hexdigest()
            for p in required_generation_artifacts()
        },
    }
    path = tmp_path / "freeze.json"
    path.write_text(json.dumps(data), encoding="utf8")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_freeze_refuses_missing_bad_hash_and_modified_artifact(tmp_path: Path) -> None:
    p, digest = manifest(tmp_path)
    assert verify_freeze(p, digest, DESIGN)["design"]["totals"]["lessons"] == 594
    with pytest.raises(FseIntegrityError):
        verify_freeze(p, "", DESIGN)
    with pytest.raises(FseIntegrityError):
        verify_freeze(p, "0" * 64, DESIGN)
    data = json.loads(p.read_bytes())
    data["generation_artifact_sha256"]["src/buildarticle/fse/contracts.py"] = "0" * 64
    p.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(FseIntegrityError):
        verify_freeze(p, hashlib.sha256(p.read_bytes()).hexdigest(), DESIGN)


def test_unfrozen_or_legacy_spec_is_rejected(tmp_path: Path) -> None:
    p, digest = manifest(tmp_path)
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(2),
        agenda=fixture_agenda(bank, 2),
        bank_dir=tmp_path / "bank",
    )
    with pytest.raises(FseIntegrityError):
        verify_spec(
            TrajectoryLayout(tmp_path / "run", spec.trajectory_id), verify_freeze(p, digest, DESIGN)
        )
    frozen = verify_freeze(p, digest, DESIGN)
    frozen["manifest"]["trajectory_specs"][spec.trajectory_id] = json.loads(
        engine.layout.spec_path.read_bytes()
    )["spec_sha256"]
    with pytest.raises(FseIntegrityError, match="calendar, seed or bank"):
        verify_spec(engine.layout, frozen)
    assert not list((tmp_path / "run").rglob("*request*.json"))


def test_production_cli_has_no_init_bypass() -> None:
    spec = importlib.util.spec_from_file_location(
        "generation_cli_guard", REPO_ROOT / "scripts/fse_gen_step.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(SystemExit):
        module.build_parser().parse_args(
            [
                "--run-dir",
                "not-created",
                "--trajectories",
                "A1-R1",
                "--round",
                "1",
                "--freeze-manifest",
                "missing",
                "--freeze-sha256",
                "0" * 64,
                "--design-path",
                "missing",
                "--init-from-t1",
            ]
        )
    assert not Path("not-created").exists()


def test_run_round_refuses_unbound_run_directory(tmp_path: Path) -> None:
    p, _ = manifest(tmp_path)
    data = json.loads(p.read_bytes())
    data["run_dir"] = str((tmp_path / "approved").resolve())
    p.write_text(json.dumps(data), encoding="utf8")
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    wrong = tmp_path / "other"
    with pytest.raises(FseIntegrityError, match="run directory differs"):
        run_round(wrong, [], 1, profiles=frozen_profiles(), freeze_manifest=p,
                  freeze_sha256=digest, design_path=DESIGN)
    assert not wrong.exists()
