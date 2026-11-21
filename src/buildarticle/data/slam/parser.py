"""Strict streaming parser for SLAM 2018 instance files and ``.key`` label files.

Why a new parser and not ``buildarticle.data.sources`` (Gate A): that module is a lenient
*profiler* (it counts irregularities and never fails, undecodable bytes become U+FFFD, a new
header silently closes the previous block, labels are only counted). The pipeline needs the
opposite contract: structural violations raise :class:`SlamFormatError` with file and line, UTF-8
is strict, and labels are merged by ``token_id`` with every mismatch counted and flagged. The two
modules do not share state; ``sources.py`` is untouched.

Format (verified on the real files, ``docs/data-sources.md`` section 3)::

    # prompt:<text>                                (reverse_translate / reverse_tap only)
    # user:<id> countries:<CC[|CC]> days:<d.ddd> client:<c> session:<s> format:<f> time:<n|null>
    <token_id> <word> <pos> <morph> <dep_label> <dep_head> [<label>]     one line per token
    <blank line>

``token_id`` is 12 characters: 8 session id + 2 exercise index + 2 token index. Labels are the
7th column of train files; dev/test labels live in ``.key`` files (``<token_id> <label>``).

Memory: the instance file is streamed line by line; only a ``.key`` file is held in memory (at
most ~0.4 million short lines per file).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from buildarticle.data.slam.policy import (
    FLAG_COUNTRIES_EMPTY,
    FLAG_EXTRA_HEADER_FIELD,
    FLAG_INLINE_LABEL_IGNORED,
    FLAG_LABEL_DUPLICATE_KEY,
    FLAG_LABEL_INVALID,
    FLAG_LABEL_MISSING,
    FLAG_LABEL_ORDER_MISMATCH,
    FLAG_MULTI_COUNTRY,
    FLAG_ODD_TOKEN,
    FLAG_TIME_INVALID,
    FLAG_TIME_LARGE,
    FLAG_TIME_NEGATIVE,
    FLAG_TIME_NULL,
    FLAG_TIME_ZERO,
    LABEL_CORRECT,
    LABEL_ERROR,
    LABEL_UNKNOWN,
    TIME_LARGE_SECONDS,
)

REQUIRED_HEADER = ("user", "countries", "days", "client", "session", "format", "time")
_DAYS_RE = re.compile(r"^\d+(?:\.\d+)?$")
_TIME_RE = re.compile(r"^-?\d+$")
_PROMPT_PREFIX = "# prompt:"
_USER_PREFIX = "# user:"
TOKEN_ID_LENGTH = 12

Token = tuple[str, str, str, str, str]
"""``(word, pos, morph, dep_label, dep_head as text)``."""


class SlamFormatError(ValueError):
    """The file does not follow the SLAM format; carries the file name and the line number."""

    def __init__(self, source: str, line: int, message: str) -> None:
        super().__init__(f"{source}:{line}: {message}")
        self.source = source
        self.line = line


# ---------------------------------------------------------------------------- pure helpers


def y_of(labels: str) -> int | None:
    """``Y_exercise = max(token_error_labels)`` (spec 11.2); ``None`` if any label is missing."""
    if LABEL_UNKNOWN in labels:
        return None
    return 1 if LABEL_ERROR in labels else 0


def duration_of(time: int | None) -> float | None:
    """ADR-0010: ``None`` for null or negative time; zero and positive values are kept."""
    if time is None or time < 0:
        return None
    return float(time)


def time_flags(time_text: str, time: int | None) -> list[str]:
    if time_text == "null":
        return [FLAG_TIME_NULL]
    if time is None:
        return [FLAG_TIME_INVALID]
    flags: list[str] = []
    if time < 0:
        flags.append(FLAG_TIME_NEGATIVE)
    elif time == 0:
        flags.append(FLAG_TIME_ZERO)
    elif time > TIME_LARGE_SECONDS:
        flags.append(FLAG_TIME_LARGE)
    return flags


# ---------------------------------------------------------------------------- key labels


@dataclass
class KeySummary:
    """Counts of the merge of one ``.key`` file (all must be 0 except ``matched_in_order``)."""

    lines: int = 0
    malformed_lines: int = 0
    duplicate_ids: int = 0
    matched_in_order: int = 0
    out_of_order: int = 0
    tokens_without_key: int = 0
    unused_key_ids: int = 0
    invalid_labels: int = 0


class KeyIndex:
    """Labels of a ``.key`` file by ``token_id`` with in-order correspondence accounting.

    The expected position of a token is the next unread key line. A token whose id sits at
    another position is ``out_of_order`` (the label is still taken BY ID and the exercise is
    flagged); a token with no key id gets ``?`` (never ``0``) and the exercise is flagged.
    """

    def __init__(self, lines: Iterable[str], source: str = "<key>") -> None:
        self._index: dict[str, int] = {}
        self._labels: list[str] = []
        self._dups: set[str] = set()
        self._used = bytearray()
        self._next = 0
        self.summary = KeySummary()
        for line in lines:
            if not line.strip():
                continue
            self.summary.lines += 1
            parts = line.split()
            if len(parts) != 2:
                self.summary.malformed_lines += 1
                continue
            token_id, label = parts
            if token_id in self._index:
                self.summary.duplicate_ids += 1
                self._dups.add(token_id)
                continue
            self._index[token_id] = len(self._labels)
            self._labels.append(label)
        self._used = bytearray(len(self._labels))
        self.source = source

    def label(self, token_id: str) -> tuple[str, list[str]]:
        """``(label character, flags)`` of one token."""
        position = self._index.get(token_id)
        if position is None:
            self.summary.tokens_without_key += 1
            return LABEL_UNKNOWN, [FLAG_LABEL_MISSING]
        flags: list[str] = []
        if position == self._next:
            self.summary.matched_in_order += 1
        else:
            self.summary.out_of_order += 1
            flags.append(FLAG_LABEL_ORDER_MISMATCH)
        self._next = position + 1
        self._used[position] = 1
        if token_id in self._dups:
            flags.append(FLAG_LABEL_DUPLICATE_KEY)
        raw = self._labels[position]
        if raw not in (LABEL_CORRECT, LABEL_ERROR):
            self.summary.invalid_labels += 1
            flags.append(FLAG_LABEL_INVALID)
            return LABEL_UNKNOWN, flags
        return raw, flags

    def skip(self, token_id: str) -> None:
        """Account for a token the consumer chose not to read (``--limit-users``), silently."""
        position = self._index.get(token_id)
        if position is not None:
            self._next = position + 1
            self._used[position] = 1

    def finish(self) -> KeySummary:
        self.summary.unused_key_ids = self._used.count(0)
        return self.summary


# ---------------------------------------------------------------------------- blocks


@dataclass(slots=True)
class RawBlock:
    line_no: int
    prompt: str | None
    header: dict[str, str]
    token_lines: list[str]


def _parse_header(line: str, source: str, number: int) -> dict[str, str]:
    fields: dict[str, str] = {}
    for part in line[1:].split():
        name, sep, value = part.partition(":")
        if not sep or not name:
            raise SlamFormatError(source, number, f"malformed header field {part!r}")
        if name in fields:
            raise SlamFormatError(source, number, f"repeated header field {name!r}")
        fields[name] = value
    missing = [name for name in REQUIRED_HEADER if name not in fields]
    if missing:
        raise SlamFormatError(source, number, f"header lacks required field(s) {missing}")
    return fields


def iter_blocks(lines: Iterable[str], source: str = "<lines>") -> Iterator[RawBlock]:
    """Group decoded lines (no EOL) into exercise blocks; strict about structure."""
    prompt: str | None = None
    header: dict[str, str] | None = None
    start = 0
    tokens: list[str] = []
    number = 0
    for number, line in enumerate(lines, 1):
        if not line.strip():
            if header is not None:
                if not tokens:
                    raise SlamFormatError(source, start, "exercise header without token lines")
                yield RawBlock(start, prompt, header, tokens)
                prompt, header, tokens = None, None, []
            elif prompt is not None:
                raise SlamFormatError(source, number, "prompt line not followed by a header")
            continue
        if line[0] == "#":
            if line.startswith(_PROMPT_PREFIX):
                if prompt is not None or header is not None:
                    raise SlamFormatError(
                        source, number, "exercise block not closed by a blank line"
                    )
                prompt = line[len(_PROMPT_PREFIX) :]
                start = number
            elif line.startswith(_USER_PREFIX):
                if header is not None:
                    raise SlamFormatError(
                        source, number, "exercise block not closed by a blank line"
                    )
                header = _parse_header(line, source, number)
                if prompt is None:
                    start = number
            else:
                raise SlamFormatError(source, number, f"unknown comment line {line[:40]!r}")
            continue
        if header is None:
            raise SlamFormatError(source, number, "token line outside an exercise block")
        tokens.append(line)
    if header is not None:
        if not tokens:
            raise SlamFormatError(source, start, "exercise header without token lines")
        yield RawBlock(start, prompt, header, tokens)
    elif prompt is not None:
        raise SlamFormatError(source, number, "prompt line at end of file without a header")


# ---------------------------------------------------------------------------- exercises


@dataclass(slots=True)
class ParsedExercise:
    """One exercise block with labels merged (before ids, ordering and provenance)."""

    line_no: int
    prompt: str | None
    user: str
    countries: tuple[str, ...]
    days_text: str
    days: float
    client: str
    session: str
    format: str
    time_text: str
    time: int | None
    tokens: list[Token]
    native_exercise_id: str
    labels: str
    flags: list[str] = field(default_factory=list)

    @property
    def native_session_id(self) -> str:
        return self.native_exercise_id[:8]

    @property
    def exercise_index(self) -> str:
        return self.native_exercise_id[8:10]


def build_exercise(
    block: RawBlock, source: str, key: KeyIndex | None, *, label_column: bool
) -> ParsedExercise:
    """Turn one raw block into a :class:`ParsedExercise`.

    ``key`` given: labels come from it (an inline 7th column is ignored and flagged).
    ``key`` is ``None`` and ``label_column``: labels are the 7th column. Otherwise labels are
    ``?``.
    """
    header = block.header
    days_text = header["days"]
    if not _DAYS_RE.match(days_text):
        raise SlamFormatError(source, block.line_no, f"days {days_text!r} is not a number >= 0")
    time_text = header["time"]
    time: int | None = int(time_text) if _TIME_RE.match(time_text) else None
    flags: list[str] = time_flags(time_text, time)
    extra = [name for name in header if name not in REQUIRED_HEADER]
    if extra:
        flags.append(FLAG_EXTRA_HEADER_FIELD)
    country_text = header["countries"]
    countries = tuple(country_text.split("|")) if country_text else ()
    if not countries or any(not c for c in countries):
        flags.append(FLAG_COUNTRIES_EMPTY)
        countries = tuple(c for c in countries if c)
    if len(countries) > 1:
        flags.append(FLAG_MULTI_COUNTRY)

    tokens: list[Token] = []
    labels: list[str] = []
    prefix = ""
    odd = False
    for position, line in enumerate(block.token_lines, 1):
        parts = line.split()
        columns = len(parts)
        if columns not in (6, 7):
            raise SlamFormatError(
                source, block.line_no, f"token line {position} has {columns} columns (6 or 7)"
            )
        token_id = parts[0]
        if len(token_id) != TOKEN_ID_LENGTH:
            raise SlamFormatError(
                source, block.line_no, f"token id {token_id!r} is not {TOKEN_ID_LENGTH} characters"
            )
        if position == 1:
            prefix = token_id[:10]
        elif token_id[:10] != prefix:
            raise SlamFormatError(
                source, block.line_no, f"token {position} belongs to another exercise id"
            )
        word, pos, morph, dep_label, dep_head = parts[1], parts[2], parts[3], parts[4], parts[5]
        if token_id[10:12] != f"{position:02d}" or not word.isprintable():
            odd = True
        if not dep_head.lstrip("-").isdigit():
            odd = True
        tokens.append((word, pos, morph, dep_label, dep_head))
        if key is not None:
            char, label_flags = key.label(token_id)
            flags.extend(label_flags)
            if columns == 7:
                flags.append(FLAG_INLINE_LABEL_IGNORED)
        elif label_column and columns == 7:
            char = parts[6]
            if char not in (LABEL_CORRECT, LABEL_ERROR):
                flags.append(FLAG_LABEL_INVALID)
                char = LABEL_UNKNOWN
        else:
            char = LABEL_UNKNOWN
            flags.append(FLAG_LABEL_MISSING)
        labels.append(char)
    if odd:
        flags.append(FLAG_ODD_TOKEN)
    return ParsedExercise(
        line_no=block.line_no,
        prompt=block.prompt if block.prompt else None,
        user=header["user"],
        countries=countries,
        days_text=days_text,
        days=float(days_text),
        client=header["client"],
        session=header["session"],
        format=header["format"],
        time_text=time_text,
        time=time,
        tokens=tokens,
        native_exercise_id=prefix,
        labels="".join(labels),
        flags=sorted(set(flags)),
    )


# ---------------------------------------------------------------------------- files


class _Hasher(Protocol):
    def update(self, data: bytes, /) -> object: ...


def _decoded_lines(path: Path, hasher: _Hasher | None, source: str) -> Iterator[str]:
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, 1):
            if hasher is not None:
                hasher.update(raw)
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SlamFormatError(source, number, f"not valid UTF-8: {exc.reason}") from exc
            yield text.rstrip("\r\n")


class PartitionReader:
    """Iterate the exercises of one instance file, merging its ``.key`` file when given.

    After a complete iteration ``sha256`` holds the digest of every byte read (compare it with
    the canonical map before trusting the output) and ``key_summary`` the label merge counts.
    ``completed`` is False when the consumer stopped early (``user_filter`` never stops the
    read; only the consumer can), in which case the digest is not comparable.
    """

    def __init__(
        self,
        path: Path,
        *,
        label: str,
        key_path: Path | None = None,
        label_column: bool = False,
        user_filter: Callable[[str], bool] | None = None,
    ) -> None:
        self.path = path
        self.label = label
        self.key_path = key_path
        self.label_column = label_column
        self.user_filter = user_filter
        self._hasher = hashlib.sha256()
        self.completed = False
        self.n_lines = 0
        self.n_blocks = 0
        self.key_summary: KeySummary | None = None

    @property
    def sha256(self) -> str:
        return self._hasher.hexdigest()

    def __iter__(self) -> Iterator[ParsedExercise]:
        key: KeyIndex | None = None
        if self.key_path is not None:
            key_label = self.key_path.name
            key = KeyIndex(_decoded_lines(self.key_path, None, key_label), key_label)
        lines = _decoded_lines(self.path, self._hasher, self.label)
        counted = self._count(lines)
        for block in iter_blocks(counted, self.label):
            self.n_blocks += 1
            if self.user_filter is not None and not self.user_filter(block.header.get("user", "")):
                if key is not None:  # keep the key cursor honest for the next kept exercise
                    for line in block.token_lines:
                        key.skip(line.split(None, 1)[0])
                continue
            yield build_exercise(block, self.label, key, label_column=self.label_column)
        self.completed = True
        if key is not None:
            self.key_summary = key.finish()

    def _count(self, lines: Iterator[str]) -> Iterator[str]:
        for line in lines:
            self.n_lines += 1
            yield line
