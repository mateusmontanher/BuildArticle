"""Identifier encoding and the item key (ADR-0011).

Native SLAM ids use the base64 alphabet ``A-Za-z0-9+/``; about 23 percent of user ids and 22
percent of session ids contain ``+`` or ``/`` and do not satisfy the project id pattern
``[A-Za-z0-9][A-Za-z0-9._:-]*`` (A-02). The pattern is not relaxed; ids are re-encoded:

* ``A-Za-z0-9`` is kept; ``+`` becomes ``-`` and ``/`` becomes ``_`` (the URL-safe base64 map);
* any other character becomes ``.<hex code point>.`` (self-delimiting, so the map is
  injective for ANY input string, and ``-``, ``_`` and ``.`` in a native id cannot collide
  with the image of ``+``, ``/``);
* a namespace prefix ``slam.<track>.<kind>.`` makes every project id start with a letter
  (native ids may start with ``+``) and keeps tracks and kinds apart.

The encoding is therefore collision-free by construction; the pipeline still counts collisions
(there must be 0). It is reversible, so a project id is exactly as identifying as the pseudonymous
native id: derived tables stay in git-ignored folders.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence

from buildarticle.data.slam.policy import ID_NAMESPACE, ITEM_KEY_VERSION

_TRACK_RE = re.compile(r"^[A-Za-z0-9_]+$")
_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
_DECODE_RE = re.compile(r"\.([0-9a-f]+)\.|([-_])")


def encode_native(raw: str) -> str:
    """Injective re-encoding of a native id into the project id charset."""
    out: list[str] = []
    for ch in raw:
        if ch in _SAFE:
            out.append(ch)
        elif ch == "+":
            out.append("-")
        elif ch == "/":
            out.append("_")
        else:
            out.append(f".{ord(ch):x}.")
    return "".join(out)


def decode_native(encoded: str) -> str:
    """Inverse of :func:`encode_native`."""

    def _one(match: re.Match[str]) -> str:
        if match.group(1) is not None:
            return chr(int(match.group(1), 16))
        return "+" if match.group(2) == "-" else "/"

    return _DECODE_RE.sub(_one, encoded)


def _check_track(track: str) -> str:
    if not _TRACK_RE.match(track):
        raise ValueError(f"track {track!r} cannot be used inside a project id")
    return track


def namespaced(track: str, kind: str, native: str) -> str:
    """``slam.<track>.<kind>.<encoded native id>``."""
    return f"{ID_NAMESPACE}.{_check_track(track)}.{kind}.{encode_native(native)}"


def student_id(track: str, raw_user: str) -> str:
    """Project ``StudentId`` of one learner of one track (a user of two tracks gets two ids)."""
    return namespaced(track, "u", raw_user)


def attempt_id(track: str, native_exercise_id: str, occurrence: int = 1) -> str:
    """Project id of one exercise block (the attempt); becomes ``StudentEvent.event_id``.

    ``occurrence`` is 1 for the first block with this native id in the track and counts up when
    a native id is repeated (never observed in the real files); the suffix keeps ids unique.
    """
    base = namespaced(track, "a", native_exercise_id)
    return base if occurrence == 1 else f"{base}.dup{occurrence}"


def item_id(track: str, item_key: str) -> str:
    """Project id of a distinct item; becomes ``StudentEvent.exercise_id``."""
    return f"{ID_NAMESPACE}.{_check_track(track)}.i.{item_key}"


def user_key(raw_user: str) -> str:
    """SHA-256 hex of the RAW user id alone: groups one pseudonym across tracks."""
    return hashlib.sha256(raw_user.encode("utf-8")).hexdigest()


def canonical_head(value: str) -> int | str:
    """``dep_head`` as an int when it is one (the official format), else the raw text."""
    try:
        return int(value)
    except ValueError:
        return value


def item_key_of(track: str, fmt: str, tokens: Sequence[tuple[str, str, str, str, str]]) -> str:
    """SHA-256 over the canonical serialisation of track, format and the token sequence.

    ``tokens`` are ``(word, pos, morph, dep_label, dep_head)``. The prompt text is NOT part of
    the key (listen exercises have none; several prompt texts can translate one sentence); the
    format IS part of it. Labels and any outcome are never part of it.
    """
    payload = json.dumps(
        {
            "v": ITEM_KEY_VERSION,
            "track": track,
            "format": fmt,
            "tokens": [[w, p, m, d, canonical_head(h)] for w, p, m, d, h in tokens],
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
