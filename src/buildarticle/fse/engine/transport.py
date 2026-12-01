"""Rendering transports of the FSE engine (T2.1, T2.4).

A transport maps one blinded request (a plain dict, the same document written to the request
file) to the rendered response text. Two transports exist:

* ``MockRenderer`` renders the intended correctness exactly: an intended CORRECT slot gets the
  reference answer, an intended ERROR slot gets the frozen deterministic corruption
  (``simulator.mock.corrupt_answer``). It is used for tests and smoke runs only.
* ``generation.file_transport.FileTransport`` reads the response file written by the
  ``lp-student-simulator`` subagent, or raises ``RenderPending`` while it is absent.

No transport calls a model API.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, Protocol

from buildarticle.fse import contracts as fse
from buildarticle.longitudinal.simulator.mock import corrupt_answer
from buildarticle.longitudinal.staple import StapleExerciseBank


class RenderPending(RuntimeError):
    """The rendering for this request does not exist yet (file route)."""

    def __init__(self, detail: str, *, request_path: str | None = None) -> None:
        super().__init__(detail)
        self.request_path = request_path


class Transport(Protocol):
    def render(self, request: Mapping[str, Any]) -> str:
        """Return the rendered response text, or raise ``RenderPending``."""
        ...


class MockRenderer:
    """In-process renderer that realises the intended correctness exactly (MOCK, no model)."""

    kind: Final = "MOCK"

    def __init__(self, bank: StapleExerciseBank, *, seed: int, trajectory_id: str) -> None:
        self._bank = bank
        self._seed = seed
        self._trajectory_id = trajectory_id

    def render(self, request: Mapping[str, Any]) -> str:
        lesson_index = int(request["lesson_index"])
        rows: list[dict[str, Any]] = []
        for entry in request["expected"]:
            position = int(entry["position"])
            exercise_id = str(entry["exercise_id"])
            intended = str(entry["intended_outcome"])
            item = self._bank.item(exercise_id)
            if intended == "CORRECT":
                text = item.reference_answer
            elif intended == "ERROR":
                text = corrupt_answer(
                    item.reference_answer,
                    item.accepted_answers,
                    self._seed,
                    self._trajectory_id,
                    lesson_index,
                    position,
                )
            else:
                raise ValueError(f"unknown intended outcome {intended!r}")
            rows.append({"position": position, "exercise_id": exercise_id, "response_text": text})
        return fse.canonical_json({"responses": rows})
