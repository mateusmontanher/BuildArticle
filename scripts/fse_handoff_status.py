"""Validate frozen FSE-1 progress and atomically write a non-sensitive handoff checkpoint.

No requests, responses, models or providers are created or invoked. A verified frozen manifest is
mandatory; use the independently retained SHA-256, not a digest computed at execution time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as c
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.ledger import AttemptLedger
from buildarticle.fse.engine.request import PROMPT_FILE, prompt_file_sha256
from buildarticle.fse.engine.seal import verify_trajectory
from buildarticle.fse.engine.spec import spec_from_document
from buildarticle.fse.generation.freeze import verify_freeze, verify_spec
from buildarticle.longitudinal.simulator.external import WORKER_INSTRUCTIONS


def snapshot(
    run_dir: Path, manifest_path: Path, freeze_sha256: str, design_path: Path
) -> dict[str, Any]:
    """Recheck the complete frozen binding and each durable trajectory without changing it."""
    frozen = verify_freeze(manifest_path, freeze_sha256, design_path)
    manifest, design = frozen["manifest"], frozen["design"]
    recorded_dir = manifest.get("run_dir")
    if not isinstance(recorded_dir, str) or Path(recorded_dir).resolve() != run_dir.resolve():
        raise FseIntegrityError("frozen run directory does not match")
    run_id, freeze_id, commit = (
        manifest.get("run_id"),
        manifest.get("freeze_id"),
        manifest.get("commit"),
    )
    if not isinstance(run_id, str) or not run_id or not isinstance(freeze_id, str) or not freeze_id:
        raise FseIntegrityError("freeze must record run_id and freeze_id")
    if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise FseIntegrityError("freeze must record a full commit SHA")
    trajectories: dict[str, Any] = {}
    for cell in c.ACTIVE_CELLS:
        for replica in c.ACTIVE_REPLICAS:
            tid = f"{cell}-R{replica}"
            layout = TrajectoryLayout(run_dir, tid)
            verify_spec(layout, frozen)
            spec_doc = read_json_object(layout.spec_path)
            spec = spec_from_document(spec_doc)
            if layout.ledger_path.exists():
                raw = layout.ledger_path.read_bytes()
                if raw and not raw.endswith(b"\n"):
                    raise FseIntegrityError(f"{tid}: torn attempt ledger requires recovery")
            verified = verify_trajectory(layout, spec)
            rows = AttemptLedger(layout.ledger_path, tid).rows()
            committed = verified["committed_lessons"]
            halted = any(row["event"] == "halted" for row in rows)
            current = committed + 1
            attempts = [
                r
                for r in rows
                if r.get("event") == "request_written" and r.get("lesson_index") == current
            ]
            closed = {
                (r.get("lesson_index"), r.get("attempt"))
                for r in rows
                if r.get("event") in ("response_rejected", "transport_failure", "response_accepted")
            }
            pending = [r for r in attempts if (current, r.get("attempt")) not in closed]
            if len(pending) > 1:
                raise FseIntegrityError(f"{tid}: multiple open attempts")
            active = pending[0] if pending else None
            accepted = any(
                r.get("event") == "response_accepted" and r.get("lesson_index") == current
                for r in rows
            )
            request_path = (
                None if active is None else layout.request_path(current, int(active["attempt"]))
            )
            response_path = (
                None if active is None else layout.response_path(current, int(active["attempt"]))
            )
            if active is not None:
                request = read_json_object(request_path)
                core_keys = (
                    "format",
                    "lesson_index",
                    "steering_mode",
                    "prompt_version",
                    "prompt_sha256",
                    "system_prompt",
                    "lesson_instruction",
                    "expected",
                )
                try:
                    core = {key: request[key] for key in core_keys}
                except KeyError as exc:
                    raise FseIntegrityError(f"{tid}: incomplete pending request") from exc
                if (
                    c.sha256_of_json(core) != active.get("content_sha256")
                    or request.get("request_core_sha256") != active.get("content_sha256")
                    or request.get("lesson_index") != current
                    or request.get("attempt") != active["attempt"]
                    or Path(str(request.get("response_path", ""))).resolve()
                    != response_path.resolve()
                    or request.get("prompt_file_sha256") != prompt_file_sha256(PROMPT_FILE)
                    or request.get("worker_instructions") != WORKER_INSTRUCTIONS
                ):
                    raise FseIntegrityError(
                        f"{tid}: pending request does not match its ledger or contract"
                    )
            if verified["sealed"]:
                status = "SEALED"
            elif halted:
                status = "HALTED_FAILED_RENDER"
            elif accepted:
                status = "ACCEPTED_PENDING_COMMIT"
            elif active is not None:
                status = (
                    "RESPONSE_PENDING_INGEST" if response_path.exists() else "WAITING_FOR_RENDER"
                )
            elif committed == spec.n_lessons:
                status = "COMPLETE_UNSEALED"
            elif committed:
                status = "READY_FOR_NEXT_LESSON"
            else:
                status = "NOT_STARTED"
            trajectories[tid] = {
                "status": status,
                "expected_lessons": spec.n_lessons,
                "committed_lessons": committed,
                "expected_outcomes": spec.n_lessons * c.OUTCOMES_PER_LESSON,
                "committed_outcomes": committed * c.OUTCOMES_PER_LESSON,
                "lesson_index": current if committed < spec.n_lessons else None,
                "attempt": None if active is None else active["attempt"],
                "request_path": None if request_path is None else str(request_path.resolve()),
                "response_path": None if response_path is None else str(response_path.resolve()),
                "spec_sha256": spec_doc["spec_sha256"],
                "seal_file_sha256": hashlib.sha256(layout.seal_path.read_bytes()).hexdigest()
                if verified["sealed"]
                else None,
                "attempt_ledger_head_sha256": AttemptLedger(layout.ledger_path, tid).head_sha256(),
            }
    totals = design["totals"]
    actual_lessons = sum(t["committed_lessons"] for t in trajectories.values())
    statuses = {t["status"] for t in trajectories.values()}
    state = (
        "COMPLETE"
        if statuses == {"SEALED"}
        else "BLOCKED"
        if "HALTED_FAILED_RENDER" in statuses
        else "PARTIAL"
    )
    return {
        "format": "fse1-handoff-checkpoint-v1",
        "updated_at_utc": datetime.now(UTC).isoformat(),
        "run_id": run_id,
        "freeze_id": freeze_id,
        "freeze_sha256": freeze_sha256,
        "commit": commit,
        "repository": str(Path(__file__).resolve().parents[1]),
        "run_directory": str(run_dir.resolve()),
        "freeze_manifest": str(manifest_path.resolve()),
        "design_path": str(design_path.resolve()),
        "status": state,
        "expected_trajectories": totals["trajectories"],
        "expected_lessons": totals["lessons"],
        "expected_outcomes": totals["outcomes"],
        "committed_lessons": actual_lessons,
        "committed_outcomes": actual_lessons * c.OUTCOMES_PER_LESSON,
        "trajectories": trajectories,
        "renderer": {
            "provider": "Claude Code subagent",
            "model": "haiku",
            "resolved_model_identity": "UNKNOWN_UNTIL_REPORTED_BY_HARNESS",
        },
        "cost": {
            "claude_code_actual": None,
            "currency": "BRL",
            "status": "UNKNOWN",
            "researcher_manual_funding_ceiling_brl": 70,
        },
        "limitations": ["No provider billing or model identity inferred from this checkpoint."],
        "final_simulation_report": str((run_dir.parent / "reports" / "FSE1_REPORT.md").resolve()),
    }


def write_atomic(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".handoff-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--freeze-manifest", required=True, type=Path)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--design-path", required=True, type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    if run_dir.name != "trajectories" or run_dir.parent.name != "fse1":
        raise FseIntegrityError("run directory must be the frozen fse1/trajectories directory")
    document = snapshot(run_dir, args.freeze_manifest, args.freeze_sha256, args.design_path)
    output = run_dir.parent.parent / "HANDOFF_FSE1.json"
    write_atomic(output, document)
    print(
        json.dumps(
            {
                "status": document["status"],
                "committed_lessons": document["committed_lessons"],
                "expected_lessons": document["expected_lessons"],
                "path": str(output),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
