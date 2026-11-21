"""Builders for tiny synthetic source trees. Nothing here is real SLAM or STAPLE data."""

from __future__ import annotations

import struct
from collections.abc import Mapping, Sequence
from pathlib import Path


def write_tree(root: Path, files: Mapping[str, bytes]) -> Path:
    """Create ``files`` (relative POSIX path -> bytes) under ``root`` and return ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def slam_exercise(
    session: str,
    index: int,
    user: str,
    days: str,
    words: Sequence[str],
    *,
    labels: Sequence[str] | None = None,
    fmt: str = "reverse_translate",
    time: str = "5",
    client: str = "web",
    prompt: str | None = None,
) -> str:
    """One synthetic SLAM exercise block (header, optional prompt, token lines, blank line)."""
    assert len(session) == 8
    lines: list[str] = []
    if prompt is not None:
        lines.append(f"# prompt:{prompt}")
    lines.append(
        f"# user:{user}  countries:US  days:{days}  client:{client}  session:lesson  "
        f"format:{fmt}  time:{time}"
    )
    for position, word in enumerate(words, start=1):
        token_id = f"{session}{index:02d}{position:02d}"
        line = f"{token_id}  {word}  NOUN  Number=Sing|fPOS=NOUN++  ROOT  0"
        if labels is not None:
            line += f"  {labels[position - 1]}"
        lines.append(line)
    lines.append("")
    return "\n".join(lines) + "\n"


def key_for(session: str, index: int, labels: Sequence[str]) -> str:
    return "".join(f"{session}{index:02d}{p:02d} {lab}\n" for p, lab in enumerate(labels, start=1))


def staple_gold(blocks: Mapping[str, Sequence[tuple[str, float]]], texts: Mapping[str, str]) -> str:
    """Synthetic STAPLE gold file: ``prompt_id|text`` then ``alt|weight`` lines per block."""
    out: list[str] = []
    for prompt_id, alts in blocks.items():
        out.append(f"{prompt_id}|{texts[prompt_id]}")
        out.extend(f"{alt}|{weight}" for alt, weight in alts)
        out.append("")
    return "\n".join(out) + "\n"


def appledouble_bytes(xattr: str = "com.apple.quarantine") -> bytes:
    """Minimal AppleDouble v2 blob: magic 00 05 16 07, one attribute entry, empty resource fork."""
    attr = b"ATTR" + xattr.encode("ascii") + b"\x00"
    header = struct.pack(">II", 0x00051607, 0x00020000) + b"\x00" * 16 + struct.pack(">H", 2)
    entries = struct.pack(">III", 9, 50, len(attr)) + struct.pack(">III", 2, 50 + len(attr), 0)
    return header + entries + attr
