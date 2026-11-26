"""G6 training-only projection core; no raw data is opened by this module.

Callers must supply a verified Policy B event-to-student mapping and guarded streams.
Mixed input lines may be physically buffered, including held-out label bytes. They are
not interpreted for unauthorized events. This is application-level protection only.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass

from buildarticle.data.c064.g1.stream import RawBlock
from buildarticle.data.slam.ids import attempt_id, student_id
from buildarticle.data.splits import student_ref_of


class ProjectionError(ValueError):
    """Input cannot be reconciled safely; messages never contain source records."""


@dataclass(frozen=True, slots=True)
class Token:
    token_id: str
    surface: str
    pos: str
    morph: str
    dependency: str
    head: str
    outcome: int


@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    student_ref: str
    prompt: str | None
    header: Mapping[str, str]
    tokens: tuple[Token, ...]


@dataclass(slots=True)
class ByteBlock:
    prompt: bytes | None
    header: dict[str, str]
    token_lines: list[bytes]


def decode_binary(value: str) -> int:
    if value not in ("0", "1"):
        raise ProjectionError("invalid authorized binary outcome")
    return int(value)


def project_blocks(
    blocks: Iterable[RawBlock | ByteBlock],
    authorized: Mapping[str, str],
    *,
    key_lines: Iterable[str | bytes] | None = None,
    decoder: Callable[[str], int] = decode_binary,
    allowed_events: Set[str] | None = None,
) -> Iterator[Event]:
    """Select by event and student before examining any outcome field.

    All token and key identities for an authorized event are checked before its first
    outcome is decoded. A caller must fully consume the iterator and reconcile its
    returned event IDs against the approved mapping before committing any output.
    """
    keys = iter(key_lines) if key_lines is not None else None
    seen: set[str] = set()
    for block in blocks:
        if not block.token_lines:
            raise ProjectionError("empty token block")
        lines = [line.encode("utf-8") if isinstance(line, str) else line for line in block.token_lines]
        ids = [line.split(None, 1)[0] for line in lines]
        if any(len(token_id) != 12 for token_id in ids):
            raise ProjectionError("invalid token identity")
        native = ids[0][:10]
        if any(token_id != native + f"{i:02d}".encode() for i, token_id in enumerate(ids, 1)):
            raise ProjectionError("invalid token order or identity")
        try:
            event_id = attempt_id("en_es", native.decode("ascii"))
        except UnicodeDecodeError as exc:
            raise ProjectionError("invalid token identity encoding") from exc
        if event_id in seen:
            raise ProjectionError("duplicate event identity")
        seen.add(event_id)
        raw_keys: list[bytes] = []
        if keys is not None:
            for token_id in ids:
                raw = next(keys, None)
                if isinstance(raw, str):
                    raw = raw.encode("utf-8")
                if raw is None or raw[:12] != token_id:
                    raise ProjectionError("key token alignment failure")
                raw_keys.append(raw)
        expected = authorized.get(event_id)
        if expected is None:
            continue
        if allowed_events is not None and event_id not in allowed_events:
            raise ProjectionError("event appears in unexpected provider partition")
        user = block.header.get("user", "")
        if not user or student_ref_of(student_id("en_es", user)) != expected:
            raise ProjectionError("event and student authorization mismatch")
        fields = [line.decode("utf-8").split() for line in lines]
        required = 6 if keys is not None else 7
        if any(len(parts) != required for parts in fields):
            raise ProjectionError("invalid authorized token structure")
        raw_labels = [line[12:].strip().decode("utf-8") for line in raw_keys] if keys is not None else [
            parts[6] for parts in fields
        ]
        tokens = tuple(
            Token(parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], decoder(label))
            for parts, label in zip(fields, raw_labels, strict=True)
        )
        prompt = block.prompt
        if isinstance(prompt, bytes):
            prompt = prompt.decode("utf-8")
        yield Event(event_id, expected, prompt, dict(block.header), tokens)
    if keys is not None and next(keys, None) is not None:
        raise ProjectionError("extra key lines")
