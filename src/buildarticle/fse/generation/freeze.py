"""Fail-closed prospective freeze guard for FSE generation.

Digests establish byte integrity, not identity, approval or prospective timing. The caller must
retain the manifest digest independently before generation. No model/provider operation occurs here.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as c
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.spec import spec_from_document

FORMAT = "fse-replay-freeze-anchor-v1"
REPO_ROOT = Path(__file__).resolve().parents[4]
REQUIRED_GENERATION_ARTIFACTS = (
    "src/buildarticle/fse/contracts.py",
    "src/buildarticle/fse/generation/driver.py",
    "src/buildarticle/fse/generation/t1_bridge.py",
    "src/buildarticle/fse/generation/freeze.py",
    "src/buildarticle/fse/engine/engine.py",
    "src/buildarticle/fse/engine/seal.py",
    "configs/longitudinal/profiles_v2.json",
    "configs/longitudinal/simulator_prompt_v1.md",
    "configs/fse/profiles_fse_v1.json",
    "scripts/fse_gen_step.py",
    "src/buildarticle/fse/agenda.py",
    "src/buildarticle/fse/calendars.py",
    "src/buildarticle/fse/profiles.py",
    "src/buildarticle/longitudinal/contracts.py",
    "src/buildarticle/longitudinal/correction.py",
    "src/buildarticle/longitudinal/staple.py",
    "src/buildarticle/longitudinal/calendar_v2.py",
)


def required_generation_artifacts() -> set[str]:
    """All local code in the engine, generator and frozen simulator must be pinned."""
    paths = set(REQUIRED_GENERATION_ARTIFACTS)
    for folder in (
        "src/buildarticle/fse/engine",
        "src/buildarticle/fse/generation",
        "src/buildarticle/longitudinal/simulator",
    ):
        paths.update(
            p.relative_to(REPO_ROOT).as_posix() for p in (REPO_ROOT / folder).rglob("*.py")
        )
    return paths


def verify_freeze(manifest_path: Path, expected_sha256: str, design_path: Path) -> dict[str, Any]:
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256 or ""):
        raise FseIntegrityError("independently retained freeze SHA-256 is required")
    try:
        raw = Path(manifest_path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise FseIntegrityError("freeze manifest SHA-256 mismatch")
        manifest = json.loads(raw)
        if not isinstance(manifest, dict):
            raise FseIntegrityError("freeze manifest must be an object")
        design_raw = Path(design_path).read_bytes()
        if hashlib.sha256(design_raw).hexdigest() != manifest.get("design_file_sha256"):
            raise FseIntegrityError("active design file differs from frozen manifest")
        design = json.loads(design_raw)
    except (OSError, ValueError, TypeError) as exc:
        raise FseIntegrityError("freeze manifest or design unavailable or malformed") from exc
    if (
        manifest.get("format") != FORMAT
        or manifest.get("status") != "FROZEN"
        or not isinstance(design, dict)
        or design.get("format") != c.ACTIVE_DESIGN_VERSION
    ):
        raise FseIntegrityError("freeze manifest or design is not the active frozen contract")
    if (
        design.get("profiles") != list(c.ACTIVE_PROFILES)
        or design.get("cells") != list(c.ACTIVE_CELLS)
        or design.get("replicas") != list(c.ACTIVE_REPLICAS)
        or design.get("horizon_calendar_days") != c.ACTIVE_HORIZON_DAYS
    ):
        raise FseIntegrityError("frozen design differs from the active research scope")
    bindings = manifest.get("trajectory_specs")
    expected_ids = {f"{cell}-R{r}" for cell in c.ACTIVE_CELLS for r in c.ACTIVE_REPLICAS}
    if (
        not isinstance(bindings, dict)
        or not isinstance(design.get("trajectories"), dict)
        or set(bindings) != expected_ids
        or set(design["trajectories"]) != expected_ids
    ):
        raise FseIntegrityError("freeze must bind exactly the eight active trajectory specs")
    artifacts = manifest.get("generation_artifact_sha256")
    if not isinstance(artifacts, dict) or not required_generation_artifacts().issubset(artifacts):
        raise FseIntegrityError("freeze does not bind required generation artifacts")
    for name, digest in artifacts.items():
        path = (REPO_ROOT / name).resolve()
        if not path.is_relative_to(REPO_ROOT) or not path.is_file():
            raise FseIntegrityError(
                "frozen generation artifact is unavailable or outside repository"
            )
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise FseIntegrityError(f"frozen generation artifact differs: {name}")
    return {"manifest": manifest, "design": design}


def verify_spec(layout: TrajectoryLayout, frozen: dict[str, Any]) -> None:
    spec_doc = read_json_object(layout.spec_path)
    spec = spec_from_document(spec_doc)
    design = frozen["design"]
    tid = layout.trajectory_id
    binding = frozen["manifest"]["trajectory_specs"].get(tid)
    expected = design["trajectories"].get(tid)
    if (
        expected is None
        or spec.trajectory_id != tid
        or binding != spec_doc["spec_sha256"]
        or spec.profile_key not in c.ACTIVE_PROFILES
        or spec.replica not in c.ACTIVE_REPLICAS
    ):
        raise FseIntegrityError("trajectory identity or frozen spec binding mismatch")
    schedule = design["replica_schedules"][str(spec.replica)]["schedules"][spec.calendar]
    if (
        list(spec.elapsed_days) != schedule["days"]
        or spec.n_lessons != expected["n_lessons"]
        or spec.outcome_seed != expected["outcome_seed"]
        or spec.bank_fingerprint != design["bank_fingerprint"]
    ):
        raise FseIntegrityError("trajectory calendar, seed or bank differs from active design")
    for actual, planned in zip(spec.agenda, schedule["lessons"], strict=True):
        if (
            actual.lesson_index != planned["lesson_index"]
            or list(actual.sampled_subjects) != planned["subjects"]
        ):
            raise FseIntegrityError("trajectory agenda subjects differ from active design")
        slots = [
            {
                "position": s.position,
                "target_subject": s.target_subject,
                "exercise_id": s.exercise_id,
                "all_tags": list(s.all_tags),
            }
            for s in actual.slots
        ]
        if slots != planned["slots"]:
            raise FseIntegrityError("trajectory agenda slots differ from active design")
