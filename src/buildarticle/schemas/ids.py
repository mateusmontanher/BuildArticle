"""Stable identifier types.

Every identifier is a non-empty string of at most 128 characters that matches
``[A-Za-z0-9][A-Za-z0-9._:\\-]*``. There is no whitespace in the charset, so an
identifier can never be padded: ``" s1"`` and ``"s1\\n"`` are rejected rather
than silently trimmed (an identifier that changes on the way in is not stable).

Identifier kinds are distinct *static* types (``NewType`` underneath), so mypy
rejects passing a ``BranchId`` where a ``StudentId`` is expected. At runtime they
are plain ``str`` and share one charset; the distinction is not enforced at
runtime. Version tags (``VersionTag``) and language codes are not identifiers but
live here because they share the same charset discipline.
"""

from typing import Annotated, NewType

from pydantic import StringConstraints

ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:\-]*$"
ID_MAX_LENGTH = 128

_ID = StringConstraints(min_length=1, max_length=ID_MAX_LENGTH, pattern=ID_PATTERN)
# Versions additionally allow "+" (semver build metadata), e.g. "1.2.3+build.5".
_VERSION = StringConstraints(
    min_length=1, max_length=ID_MAX_LENGTH, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+:\-]*$"
)
# Simplified BCP-47: "en", "pt-BR", "es".
_LANGUAGE = StringConstraints(
    min_length=2, max_length=16, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"
)

_StudentId = NewType("_StudentId", str)
_BranchId = NewType("_BranchId", str)
_LessonId = NewType("_LessonId", str)
_ExerciseId = NewType("_ExerciseId", str)
_SnapshotId = NewType("_SnapshotId", str)
_ModelRunId = NewType("_ModelRunId", str)
_ModelId = NewType("_ModelId", str)
_EventId = NewType("_EventId", str)
_Subject = NewType("_Subject", str)
_VersionTag = NewType("_VersionTag", str)

StudentId = Annotated[_StudentId, _ID]
BranchId = Annotated[_BranchId, _ID]
LessonId = Annotated[_LessonId, _ID]
ExerciseId = Annotated[_ExerciseId, _ID]
SnapshotId = Annotated[_SnapshotId, _ID]
ModelRunId = Annotated[_ModelRunId, _ID]
ModelId = Annotated[_ModelId, _ID]
EventId = Annotated[_EventId, _ID]
Subject = Annotated[_Subject, _ID]
"""Taxonomy tag id (a pedagogical content tag, e.g. ``"verb.past_simple"``)."""
VersionTag = Annotated[_VersionTag, _VERSION]
LanguageCode = Annotated[str, _LANGUAGE]

DEFAULT_BRANCH_ID = BranchId("main")
"""The root trajectory of every student. Defined once; import it, never retype it."""
