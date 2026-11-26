"""Single path guard against row-level outcome material for every post-G1 C0.6.4 stage.

Researcher Gate 1 of G5.2-R (2026-11-26) approved a code guard so that no C0.6.4 stage can read
the M1 row-level outcome files. M1 decoded ``y_exercise`` for EVERY student and provider
partition and stored it row-level under two trees (``docs/slam-processing.md``):

* ``data/interim/slam/exercises``  (parsed exercises, one file per track)
* ``data/processed/slam/events``   (assembled StudentEvent files, one per track)

:func:`guard_c064_path` refuses any path inside those trees and any path carrying one of the G5
forbidden markers (G1 outcome file, G1 validation/test event files). It is wired into
:func:`buildarticle.data.c064.g5.access.guard_path`, so G5, G5.1-R, G5.1-R.1 and G5.2-R (all of
which open data through that access layer) are covered. The G1 training-student events file
``data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz`` is NOT blocked: matching is
by whole path segments, and its ``slam/events`` sits under ``m1_1_c064_g1``, not under
``data/processed``.

Matching rules: the path is made absolute against the repository root when relative, normalised
(``..`` collapsed, both separators accepted) and compared case-insensitively. Earlier stages
(G0 census, G1 materialisation) read the raw SLAM files, not these trees, and only hash the M1
*manifests* (``data/interim/slam/manifest.json``, ``data/processed/slam/assembly-manifest.json``),
which stay readable.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

# Row-level M1 outcome trees (repository-relative, POSIX, lower case).
M1_OUTCOME_TREES: tuple[str, ...] = (
    "data/interim/slam/exercises",
    "data/processed/slam/events",
)
# Must stay a superset of buildarticle.data.c064.g5.access.FORBIDDEN_FILES (pinned by a test).
G5_FORBIDDEN_MARKERS: tuple[str, ...] = ("outcomes", "slam_events_validation", "slam_events_test")


class OutcomeAccessViolation(PermissionError):
    """A C0.6.4 stage tried to open row-level outcome material."""


def normalise(path: str | os.PathLike[str], root: Path = ROOT) -> str:
    """Absolute, ``..``-collapsed, forward-slash, lower-case form of ``path``."""
    text = os.fspath(path).replace("\\", "/")
    p = Path(text)
    if not p.is_absolute():
        p = root / p
    return os.path.normpath(str(p)).replace("\\", "/").lower()


def m1_tree_of(path: str | os.PathLike[str], root: Path = ROOT) -> str | None:
    """The M1 outcome tree ``path`` lies in (segment-bounded match), or ``None``."""
    probe = "/" + normalise(path, root).strip("/") + "/"
    for tree in M1_OUTCOME_TREES:
        if "/" + tree + "/" in probe:
            return tree
    return None


def guard_c064_path(path: str | os.PathLike[str], root: Path = ROOT) -> Path:
    """Return ``Path(path)`` unchanged, or raise :class:`OutcomeAccessViolation`."""
    tree = m1_tree_of(path, root)
    if tree is not None:
        raise OutcomeAccessViolation(
            f"C0.6.4 may not open M1 row-level outcome files ({tree}): {Path(os.fspath(path)).name}"
        )
    low = normalise(path, root)
    marker = next((m for m in G5_FORBIDDEN_MARKERS if m in low), None)
    if marker is not None:
        raise OutcomeAccessViolation(
            f"C0.6.4 may not open {Path(os.fspath(path)).name} (marker {marker!r})"
        )
    return Path(os.fspath(path))
