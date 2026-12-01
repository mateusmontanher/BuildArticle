"""File transport of the round driver (T2.4): the response file written by a subagent.

The engine writes the blinded request file first; the ``lp-student-simulator`` subagent (dispatched
by the integrator) reads it and writes the response file at ``response_path``. This transport only
reads that file. It never calls a model and never writes a response.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.engine.transport import RenderPending
from buildarticle.fse.engine.validate import ResponseInvalid


class FileTransport:
    kind: Final = "SUBAGENT_FILE"

    def render(self, request: Mapping[str, Any]) -> str:
        path = Path(str(request["response_path"]))
        if not path.exists():
            raise RenderPending(f"awaiting {path.name}", request_path=None)
        try:
            return path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ResponseInvalid("response is not valid UTF-8") from exc
