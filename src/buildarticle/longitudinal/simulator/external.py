"""File-based frontier-model simulator (Claude Haiku via the Claude Code subagent route).

Protocol per lesson (W2):

1. ``write_request(request, dir)`` writes ``dNN_request.json``: the versioned system prompt,
   the per-lesson task text and the exact output path. It contains NO numeric private state,
   profile parameters or predictor information.
2. The harness asks the ``lp-student-simulator`` subagent to read that file and write
   ``dNN_response.json`` (``{"responses":[{"position","exercise_id","response_text"}]}``).
3. ``read_response(path, request)`` validates the response strictly, attaches the code-sampled
   SIMULATED durations, corrects every answer with the frozen correction contract (W1
   ``Corrector``), applies the post-lesson state update from those CORRECTED outcomes and
   returns a ``LessonSimulationResult`` with provenance (model claimed, prompt/request/response
   SHA-256).

This module never calls any model itself.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    Corrector,
    LessonSimulationRequest,
    LessonSimulationResult,
    SimulatedResponse,
    UsageRecord,
    canonical_json,
    fingerprint,
    sha256_text,
)
from buildarticle.longitudinal.simulator.attempt_manifest_v2 import validate_attempt_manifest
from buildarticle.longitudinal.simulator.lesson import (
    STATE_MODEL_VERSION,
    ItemPlan,
    check_attribution_version,
    finish_lesson,
    prepare_lesson,
)
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.prompt import (
    PROMPT_VERSION,
    PromptEntry,
    build_lesson_instruction,
    focus_text,
    last_lesson_summary,
    prompt_sha256,
    system_prompt,
)

REQUEST_FORMAT = "lp-simulator-request-v1"
RESPONSE_KEYS = frozenset({"position", "exercise_id", "response_text"})
MAX_RESPONSE_CHARS = 600
SUBAGENT_NAME = "lp-student-simulator"
DEFAULT_MODEL_CLAIMED = f"claude-haiku (Claude Code subagent {SUBAGENT_NAME}, subscription)"

WORKER_INSTRUCTIONS = (
    "Treat 'system_prompt' as your instructions and 'lesson_instruction' as your task. "
    "Write the single JSON object it asks for to the file named in 'response_path' using one "
    "complete Write call. Do not read or write any other file."
)


class SimulatorResponseError(ValueError):
    """The simulator response file violates the strict output contract."""


def request_filename(day: int) -> str:
    return f"d{day:02d}_request.json"


def response_filename(day: int) -> str:
    return f"d{day:02d}_response.json"


def _pretty(document: Mapping[str, Any]) -> bytes:
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    return (text + "\n").encode("utf-8")


class ExternalFileSimulator:
    """Frontier-model simulator driven through request/response files (no API calls)."""

    kind = "EXTERNAL_FILE"

    def __init__(
        self,
        profiles: ProfileSet,
        corrector: Corrector,
        *,
        model_claimed: str = DEFAULT_MODEL_CLAIMED,
        attribution_version: str = "lp1",
    ) -> None:
        if attribution_version not in ("lp1", "target-only-v2"):
            raise ValueError("unknown attribution version")
        self.profiles = profiles
        self.corrector = corrector
        self.model_claimed = model_claimed
        self.attribution_version = attribution_version

    # ---------------------------------------------------------------- request side

    def prompt_entries(
        self, request: LessonSimulationRequest, plans: tuple[ItemPlan, ...]
    ) -> list[PromptEntry]:
        intended = self.profiles.shared.steering_mode == "INTENDED_OUTCOME"
        items = {it.exercise_id: it for it in request.items}
        return [
            PromptEntry(
                position=p.position,
                exercise_id=p.exercise_id,
                english_prompt=items[p.exercise_id].prompt,
                reference_translation=items[p.exercise_id].reference_answer,
                focus=focus_text(p.target_subject, p.all_tags),
                mastery=p.descriptor,
                intended_outcome=(
                    ("CORRECT" if p.intended_correct else "ERROR") if intended else None
                ),
            )
            for p in plans
        ]

    def request_core(self, request: LessonSimulationRequest) -> dict[str, Any]:
        """Path-independent request content (hashed as ``request_core_sha256``)."""
        check_attribution_version(request, self.attribution_version)
        shared = self.profiles.shared
        plans = prepare_lesson(self.profiles, request)
        persona = self.profiles.profile(request.profile_id).persona_text
        memory = (
            last_lesson_summary(request.own_history, request.day)
            if shared.longitudinal_memory == "LAST_LESSON_SUMMARY"
            else None
        )
        core: dict[str, Any] = {
            "format": REQUEST_FORMAT,
            "prompt_version": PROMPT_VERSION,
            "prompt_sha256": prompt_sha256(shared.steering_mode),
            "steering_mode": shared.steering_mode,
            # trajectory/lesson ids are deliberately absent: they embed the profile letter.
            "day": request.day,
            "system_prompt": system_prompt(shared.steering_mode),
            "lesson_instruction": build_lesson_instruction(
                persona, self.prompt_entries(request, plans), memory
            ),
            "expected": [{"position": p.position, "exercise_id": p.exercise_id} for p in plans],
        }
        if self.attribution_version != "lp1":
            core["attribution_version"] = self.attribution_version
        return core

    def write_request(self, request: LessonSimulationRequest, directory: Path | str) -> Path:
        """Write ``dNN_request.json`` into ``directory`` and return its path."""
        target_dir = Path(directory).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        core = self.request_core(request)
        document = {
            **core,
            "request_core_sha256": fingerprint(core),
            "worker_instructions": WORKER_INSTRUCTIONS,
            "response_path": str(target_dir / response_filename(request.day)),
        }
        path = target_dir / request_filename(request.day)
        path.write_bytes(_pretty(document))
        return path

    # ---------------------------------------------------------------- response side

    @staticmethod
    def parse_response_text(
        text: str, request: LessonSimulationRequest
    ) -> tuple[tuple[int, str, str], ...]:
        """Strictly validate the response JSON; returns ``(position, exercise_id, text)``."""

        def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            keys = [k for k, _ in pairs]
            if len(keys) != len(set(keys)):
                raise SimulatorResponseError("duplicate JSON keys")
            return dict(pairs)

        try:
            doc = json.loads(text, object_pairs_hook=no_duplicates)
        except json.JSONDecodeError as exc:
            raise SimulatorResponseError(f"response is not a single JSON object: {exc}") from exc
        if not isinstance(doc, dict) or set(doc) != {"responses"}:
            raise SimulatorResponseError("top level must be exactly {'responses': [...]}")
        rows = doc["responses"]
        slots = request.plan.slots
        if not isinstance(rows, list) or len(rows) != len(slots):
            raise SimulatorResponseError(f"expected exactly {len(slots)} responses")
        out: list[tuple[int, str, str]] = []
        for slot, row in zip(slots, rows, strict=True):
            if not isinstance(row, dict) or set(row) != RESPONSE_KEYS:
                raise SimulatorResponseError(
                    f"position {slot.position}: entry keys must be exactly {sorted(RESPONSE_KEYS)}"
                )
            pos, eid, resp = row["position"], row["exercise_id"], row["response_text"]
            if isinstance(pos, bool) or not isinstance(pos, int) or pos != slot.position:
                raise SimulatorResponseError(
                    f"expected position {slot.position} in plan order, got {pos!r}"
                )
            if eid != slot.exercise_id:
                raise SimulatorResponseError(f"position {pos}: exercise_id mismatch")
            if not isinstance(resp, str) or not resp.strip():
                raise SimulatorResponseError(f"position {pos}: response_text must be non-empty")
            if len(resp) > MAX_RESPONSE_CHARS:
                raise SimulatorResponseError(f"position {pos}: response_text too long")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in resp):
                raise SimulatorResponseError(f"position {pos}: control character in response")
            out.append((pos, eid, resp))
        return tuple(out)

    def read_response(
        self, path: Path | str, request: LessonSimulationRequest
    ) -> LessonSimulationResult:
        """Validate ``dNN_response.json``, correct, update state and return the result."""
        response_path = Path(path)
        raw = response_path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SimulatorResponseError("response is not valid UTF-8") from exc
        if text.startswith("﻿"):
            raise SimulatorResponseError("response starts with a byte-order mark")
        parsed = self.parse_response_text(text, request)
        core = self.request_core(request)
        core_sha = fingerprint(core)
        attempt_manifest_sha: str | None = None
        if self.attribution_version == "target-only-v2":
            try:
                attempt_manifest_sha = validate_attempt_manifest(
                    response_path.parent / f"d{request.day:02d}_attempts.json",
                    request_sha256=core_sha,
                    response_sha256=sha256_text(text),
                )
            except ValueError as exc:
                raise SimulatorResponseError(str(exc)) from exc
        request_file = response_path.parent / request_filename(request.day)
        request_file_sha: str | None = None
        if request_file.exists():
            on_disk = json.loads(request_file.read_bytes().decode("utf-8"))
            if on_disk.get("request_core_sha256") != core_sha:
                raise SimulatorResponseError("request file on disk does not match this request")
            request_file_sha = sha256_text(request_file.read_bytes().decode("utf-8"))
        plans = prepare_lesson(self.profiles, request)
        items = {it.exercise_id: it for it in request.items}
        corrections: dict[int, CorrectionResult] = {
            pos: self.corrector.correct(items[eid], resp) for pos, eid, resp in parsed
        }
        responses = tuple(
            SimulatedResponse(
                position=plan.position,
                exercise_id=plan.exercise_id,
                response_text=resp,
                duration_s=plan.duration_s,
            )
            for plan, (_, _, resp) in zip(plans, parsed, strict=True)
        )
        state_after, trace = finish_lesson(
            self.profiles, request, plans, corrections, attribution_version=self.attribution_version
        )
        intended_agreement = sum(
            1 for t in trace if t.y is not None and (t.y == 0) == t.intended_correct
        )
        provenance: dict[str, Any] = {
            "simulator": self.kind,
            "model_claimed": self.model_claimed,
            "subagent": SUBAGENT_NAME,
            "prompt_version": PROMPT_VERSION,
            "prompt_sha256": core["prompt_sha256"],
            "steering_mode": core["steering_mode"],
            "request_core_sha256": core_sha,
            "request_file_sha256": request_file_sha,
            "response_sha256": sha256_text(text),
            "profile_fingerprint": self.profiles.fingerprint,
            "state_model_version": STATE_MODEL_VERSION,
            "correction_version": self.corrector.version,
            "duration_kind": "SIMULATED",
            "assessable_matching_intended": intended_agreement,
            "n_responses": len(responses),
        }
        if self.attribution_version != "lp1":
            provenance["attribution_version"] = self.attribution_version
            provenance["attempt_manifest_sha256"] = attempt_manifest_sha
        usage = UsageRecord(
            component="SIMULATOR",
            category="SHARED",
            requests=1,
            cost_usd_observed=None,
            cost_usd_estimated=None,
            cost_basis="Claude Code subscription subagent; tokens and charge not reported",
        )
        canonical_json(provenance)  # provenance must be canonical-serialisable
        return LessonSimulationResult(
            trajectory_id=request.trajectory_id,
            day=request.day,
            responses=responses,
            private_state_after=state_after,
            provenance=provenance,
            usage=usage,
        )
