"""Exceptions of the FSE trajectory engine (T2)."""

from __future__ import annotations


class FseIntegrityError(RuntimeError):
    """A persisted FSE artefact contradicts an invariant (hash, count, order or identity)."""


class TrajectorySpecError(ValueError):
    """Trajectory inputs (calendar, agenda, profile, bank) violate the frozen design."""
