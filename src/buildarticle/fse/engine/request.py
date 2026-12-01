"""Blinded simulator request of one lesson attempt (T2.1, T2.4).

The prompt text is the frozen LP2 simulator prompt, reused unchanged: the system prompt comes from
``simulator.prompt.system_prompt("INTENDED_OUTCOME")``, the per-lesson text from
``simulator.prompt.build_lesson_instruction`` and the worker instructions from
``simulator.external.WORKER_INSTRUCTIONS``. The SHA-256 of the versioned prompt document
(``configs/longitudinal/simulator_prompt_v1.md``) is recorded in every request.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as fse
from buildarticle.longitudinal.contracts import ExerciseItem
from buildarticle.longitudinal.simulator.external import WORKER_INSTRUCTIONS
from buildarticle.longitudinal.simulator.lesson import ItemPlan
from buildarticle.longitudinal.simulator.profiles import DEFAULT_PROFILES_PATH
from buildarticle.longitudinal.simulator.prompt import (
    PROMPT_VERSION,
    PromptEntry,
    build_lesson_instruction,
    focus_text,
    prompt_sha256,
    system_prompt,
)

REQUEST_FORMAT: Final = "fse-simulator-request-v1"
STEERING_MODE: Final = "INTENDED_OUTCOME"
PROMPT_FILE: Final[Path] = DEFAULT_PROFILES_PATH.with_name("simulator_prompt_v1.md")


def prompt_file_sha256(path: Path = PROMPT_FILE) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_request(
    *,
    lesson_index: int,
    attempt: int,
    persona_text: str,
    plans: Sequence[ItemPlan],
    items: Sequence[ExerciseItem],
    response_path: str,
    prompt_file_sha: str,
) -> dict[str, Any]:
    """Blinded request document. Identical content for every attempt except ``attempt``."""
    by_id = {item.exercise_id: item for item in items}
    entries: list[PromptEntry] = []
    expected: list[dict[str, Any]] = []
    for plan in plans:
        item = by_id[plan.exercise_id]
        intended = "CORRECT" if plan.intended_correct else "ERROR"
        entries.append(
            PromptEntry(
                position=plan.position,
                exercise_id=plan.exercise_id,
                english_prompt=item.prompt,
                reference_translation=item.reference_answer,
                focus=focus_text(plan.target_subject, plan.all_tags),
                mastery=plan.descriptor,
                intended_outcome=intended,
            )
        )
        expected.append(
            {
                "position": plan.position,
                "exercise_id": plan.exercise_id,
                "intended_outcome": intended,
            }
        )
    core: dict[str, Any] = {
        "format": REQUEST_FORMAT,
        "lesson_index": lesson_index,
        "steering_mode": STEERING_MODE,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": prompt_sha256(STEERING_MODE),
        "system_prompt": system_prompt(STEERING_MODE),
        "lesson_instruction": build_lesson_instruction(persona_text, entries, None),
        "expected": expected,
    }
    document: dict[str, Any] = dict(core)
    document["request_core_sha256"] = fse.sha256_of_json(core)
    document["attempt"] = attempt
    document["prompt_file"] = PROMPT_FILE.name
    document["prompt_file_sha256"] = prompt_file_sha
    document["worker_instructions"] = WORKER_INSTRUCTIONS
    document["response_path"] = response_path
    return document
