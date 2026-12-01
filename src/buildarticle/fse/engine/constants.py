"""Constants of the FSE trajectory engine (T2). Not part of the frozen ``contracts`` module."""

from __future__ import annotations

from typing import Final

ENGINE_VERSION: Final = "fse-engine-v1"
SPEC_FORMAT: Final = "fse-trajectory-spec-v1"
LESSON_FORMAT: Final = "fse-lesson-record-v1"
SEAL_FORMAT: Final = "fse-trajectory-seal-v1"
LEDGER_FORMAT: Final = "fse-attempt-ledger-v1"
MANIFEST_FORMAT: Final = "fse-generation-manifest-v1"
ATTRIBUTION_VERSION: Final = "target-only-v2"
STEERING_MODE: Final = "INTENDED_OUTCOME"
MEMORY_MODE: Final = "NONE"
MAX_ATTEMPTS: Final = 3
"""One initial request plus at most two retries per lesson (design: at most 2 retries)."""
