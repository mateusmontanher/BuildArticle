"""Round driver of the FSE generation by Claude subagents (T2.4).

Protocol (the same spirit as ``scripts/lp2_gen_step.py``). For round k the driver, per trajectory:

1. checks the driver manifest (prompt SHA-256 and policy) and refuses out-of-order rounds;
2. ingests the response of the open attempt, if the subagent has written it (strict validation,
   one correction per answer, state update, commit) or records a rejection;
3. writes the blinded request of the next attempt (``requests/dNNN_request[_aN].json``), whose
   response path the subagent must write;
4. reports the state. It never calls a model API: the integrator dispatches the subagents of type
   ``lp-student-simulator`` between two driver calls.

Re-running the same round changes nothing once the step is done. At most two retries per lesson;
the third invalid attempt halts the trajectory with ``HALTED_FAILED_RENDER``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.engine.constants import (
    ATTRIBUTION_VERSION,
    ENGINE_VERSION,
    MANIFEST_FORMAT,
    MAX_ATTEMPTS,
    STEERING_MODE,
)
from buildarticle.fse.engine.engine import EngineStep, TrajectoryEngine
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object, write_json_once
from buildarticle.fse.engine.request import PROMPT_FILE, prompt_file_sha256
from buildarticle.fse.generation.file_transport import FileTransport
from buildarticle.fse.generation.freeze import verify_freeze, verify_spec
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.prompt import PROMPT_VERSION, prompt_sha256
from buildarticle.longitudinal.staple import StapleExerciseBank

SUBAGENT_TYPE: Final = "lp-student-simulator"


@dataclass(frozen=True, slots=True)
class RoundReport:
    trajectory_id: str
    round_index: int
    status: str
    committed_lessons: int
    lesson_index: int | None = None
    attempt: int | None = None
    request_path: str | None = None
    detail: str = ""


def manifest_path(run_dir: Path) -> Path:
    return run_dir / "generation" / "manifest.json"


def driver_manifest() -> dict[str, Any]:
    """Prompt SHA-256 (file and system text), policy and subagent identity of the generation."""
    file_sha = prompt_file_sha256(PROMPT_FILE)
    return {
        "format": MANIFEST_FORMAT,
        "engine_version": ENGINE_VERSION,
        "subagent_type": SUBAGENT_TYPE,
        "api_calls": 0,
        "steering_mode": STEERING_MODE,
        "attribution_version": ATTRIBUTION_VERSION,
        "prompt_file": PROMPT_FILE.name,
        "prompt_file_sha256": file_sha,
        "prompt_version": PROMPT_VERSION,
        "system_prompt_sha256": prompt_sha256(STEERING_MODE),
        "max_attempts_per_lesson": MAX_ATTEMPTS,
        "max_retries_per_lesson": MAX_ATTEMPTS - 1,
    }


def ensure_manifest(run_dir: Path) -> dict[str, Any]:
    expected = driver_manifest()
    path = manifest_path(run_dir)
    if path.exists():
        stored = read_json_object(path)
        if stored != expected:
            raise FseIntegrityError("driver manifest differs from the current prompt or policy")
        return stored
    write_json_once(path, expected)
    return expected


def _report(
    trajectory_id: str, round_index: int, committed_before: int, step: EngineStep
) -> RoundReport:
    if step.status == "STOPPED":
        status = "ALREADY_COMMITTED" if committed_before >= round_index else "COMMITTED"
    else:
        status = step.status
    return RoundReport(
        trajectory_id=trajectory_id,
        round_index=round_index,
        status=status,
        committed_lessons=step.committed_lessons,
        lesson_index=step.lesson_index,
        attempt=step.attempt,
        request_path=step.request_path,
        detail=step.detail,
    )


def run_round(
    run_dir: Path,
    trajectory_ids: Iterable[str],
    round_index: int,
    *,
    profiles: ProfileSet,
    freeze_manifest: Path,
    freeze_sha256: str,
    design_path: Path,
    bank: StapleExerciseBank | None = None,
    transport_failures: Iterable[str] = (),
) -> list[RoundReport]:
    """Run only trajectories explicitly bound to a verified prospective freeze."""
    frozen = verify_freeze(freeze_manifest, freeze_sha256, design_path)
    recorded_dir = frozen["manifest"].get("run_dir")
    if not isinstance(recorded_dir, str) or not Path(recorded_dir).is_absolute():
        raise FseIntegrityError("freeze must bind the absolute persistent run directory")
    if Path(recorded_dir).resolve() != Path(run_dir).resolve():
        raise FseIntegrityError("run directory differs from the frozen persistent location")
    ids = list(trajectory_ids)
    if len(ids) != len(set(ids)):
        raise FseIntegrityError("duplicate trajectory identifiers")
    for tid in ids:
        verify_spec(TrajectoryLayout(Path(run_dir), tid), frozen)
    return _run_round_unchecked(
        run_dir,
        ids,
        round_index,
        profiles=profiles,
        bank=bank,
        transport_failures=transport_failures,
    )


def _run_round_unchecked(
    run_dir: Path,
    trajectory_ids: Iterable[str],
    round_index: int,
    *,
    profiles: ProfileSet,
    bank: StapleExerciseBank | None = None,
    transport_failures: Iterable[str] = (),
) -> list[RoundReport]:
    """One driver call for round ``round_index`` over the given trajectories."""
    if round_index < 1:
        raise ValueError("round index starts at 1")
    run_dir = Path(run_dir)
    ensure_manifest(run_dir)
    failures = set(transport_failures)
    reports: list[RoundReport] = []
    for trajectory_id in trajectory_ids:
        layout = TrajectoryLayout(run_dir, trajectory_id)
        if not layout.spec_path.exists():
            reports.append(
                RoundReport(trajectory_id, round_index, "NOT_INITIALISED", 0, detail="no spec")
            )
            continue
        engine = TrajectoryEngine.open(layout, profiles=profiles, bank=bank)
        committed_before = engine.committed_lessons
        if committed_before + 1 < round_index and not engine.is_halted():
            reports.append(
                RoundReport(
                    trajectory_id,
                    round_index,
                    "OUT_OF_ORDER",
                    committed_before,
                    detail=f"lesson {committed_before + 1} must be generated first",
                )
            )
            continue
        if trajectory_id in failures:
            engine.record_open_attempt_failure("operator-reported transport failure")
        step = engine.advance(FileTransport(), stop_after=round_index)
        reports.append(_report(trajectory_id, round_index, committed_before, step))
    return reports


def format_reports(reports: Sequence[RoundReport]) -> list[str]:
    lines: list[str] = []
    for report in reports:
        parts = [
            f"{report.trajectory_id:<8}",
            f"round={report.round_index:03d}",
            report.status,
            f"committed={report.committed_lessons:03d}",
        ]
        if report.lesson_index is not None:
            parts.append(f"lesson={report.lesson_index:03d}")
        if report.attempt is not None:
            parts.append(f"attempt={report.attempt}")
        if report.request_path:
            parts.append(f"request={report.request_path}")
        if report.detail and report.status not in ("WAITING",):
            parts.append(f"detail={report.detail}")
        lines.append(" ".join(parts))
    return lines
