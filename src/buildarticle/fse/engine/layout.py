"""On-disk layout and atomic JSON helpers of the FSE trajectory engine (T2).

Public artefacts (visible to the audit, never to predictors): ``generation/<tid>/`` with the spec,
the attempts ledger, requests, responses, lesson records and the seal. Private artefacts (never
given to a subagent): ``private/<tid>/state_dNNN.json``, the simulator state after lesson NNN.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.longitudinal.history import atomic_write_text

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _request_or_response_name(kind: str, lesson_index: int, attempt: int) -> str:
    if attempt < 1:
        raise ValueError("attempt numbers start at 1")
    if attempt == 1:
        return f"d{lesson_index:03d}_{kind}.json"
    return f"d{lesson_index:03d}_{kind}_a{attempt}.json"


class TrajectoryLayout:
    """Paths of one trajectory under a run directory (``runs/fse-v1`` in production)."""

    def __init__(self, run_dir: Path, trajectory_id: str) -> None:
        if not _SAFE_ID.match(trajectory_id):
            raise ValueError(f"unsafe trajectory identifier {trajectory_id!r}")
        self.run_dir = Path(run_dir)
        self.trajectory_id = trajectory_id
        self.root = self.run_dir / "generation" / trajectory_id
        self.private_dir = self.run_dir / "private" / trajectory_id

    @property
    def spec_path(self) -> Path:
        return self.root / "spec.json"

    @property
    def ledger_path(self) -> Path:
        return self.root / "attempts.jsonl"

    @property
    def seal_path(self) -> Path:
        return self.root / "seal.json"

    def request_path(self, lesson_index: int, attempt: int) -> Path:
        return self.root / "requests" / _request_or_response_name("request", lesson_index, attempt)

    def response_path(self, lesson_index: int, attempt: int) -> Path:
        name = _request_or_response_name("response", lesson_index, attempt)
        return self.root / "responses" / name

    def lesson_path(self, lesson_index: int) -> Path:
        if lesson_index < 1:
            raise ValueError("lesson_index must be >= 1")
        return self.root / "lessons" / f"d{lesson_index:03d}.json"

    def state_path(self, lesson_index: int) -> Path:
        """Private state after lesson ``lesson_index`` (0 = before the first lesson)."""
        if lesson_index < 0:
            raise ValueError("lesson_index must be >= 0")
        return self.private_dir / f"state_d{lesson_index:03d}.json"


def pretty_json(document: Any) -> str:
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    return text + "\n"


def write_text_once(path: Path, text: str) -> None:
    """Atomically create ``path``; an existing file must hold exactly ``text`` (idempotent)."""
    if path.exists():
        if path.read_bytes() != text.encode("utf-8"):
            raise FseIntegrityError(f"{path.name} exists with different content")
        return
    atomic_write_text(path, text)


def write_json_once(path: Path, document: Any) -> None:
    write_text_once(path, pretty_json(document))


def read_json_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FseIntegrityError(f"missing artefact {path.name}")
    loaded = json.loads(path.read_bytes().decode("utf-8"))
    if not isinstance(loaded, dict):
        raise FseIntegrityError(f"{path.name} is not a JSON object")
    return loaded
