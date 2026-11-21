"""Builders of tiny synthetic SLAM trees and canonical maps. Nothing here is real data.

The generated files follow the real format (``docs/data-sources.md`` section 3): optional
``# prompt:`` line, ``# user:`` header, token lines with 7 columns in train and 6 in dev/test,
blank line between exercises, labels of dev/test in ``.key`` files.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from dataclasses import dataclass, field
from pathlib import Path

from buildarticle.data.inventory import (
    CanonicalEntry,
    CanonicalSources,
    RequiredCells,
    Role,
)

RELEASE = "20190204"
_counter = itertools.count(1)


@dataclass
class Ex:
    """One synthetic exercise block."""

    user: str
    days: str
    words: tuple[str, ...]
    labels: str | None = None  # one char per token; default all "0"
    fmt: str = "reverse_translate"
    prompt: str | None = "PROMPT"
    session: str = "lesson"
    client: str = "web"
    countries: str = "CO"
    time: str = "9"
    sid: str | None = None  # 8-character session id; unique by default
    idx: int = 1
    pos: str = "NOUN"
    extra_header: str = ""
    _sid: str = field(default="", repr=False)

    def session_id(self) -> str:
        if self.sid is not None:
            assert len(self.sid) == 8
            return self.sid
        if not self._sid:
            self._sid = f"S{next(_counter):07d}"
        return self._sid

    def label_chars(self) -> str:
        return self.labels if self.labels is not None else "0" * len(self.words)

    def render(self, *, inline_labels: bool) -> str:
        lines: list[str] = []
        if self.prompt is not None and self.fmt != "listen":
            lines.append(f"# prompt:{self.prompt}")
        lines.append(
            f"# user:{self.user}  countries:{self.countries}  days:{self.days}  "
            f"client:{self.client}  session:{self.session}  format:{self.fmt}  "
            f"time:{self.time}{self.extra_header}"
        )
        for position, word in enumerate(self.words, start=1):
            token_id = f"{self.session_id()}{self.idx:02d}{position:02d}"
            line = f"{token_id}  {word}  {self.pos}  Number=Sing|fPOS={self.pos}++  ROOT  0"
            if inline_labels:
                line += f"  {self.label_chars()[position - 1]}"
            lines.append(line)
        lines.append("")
        return "\n".join(lines) + "\n"

    def key_lines(self) -> str:
        return "".join(
            f"{self.session_id()}{self.idx:02d}{p:02d} {lab}\n"
            for p, lab in enumerate(self.label_chars(), start=1)
        )


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SyntheticSource:
    """A source folder with SLAM files plus its canonical map, under ``root``."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.source = root / "datasets"
        self.manifests = root / "manifests"
        self.source.mkdir(parents=True, exist_ok=True)
        self.manifests.mkdir(parents=True, exist_ok=True)
        self.entries: list[CanonicalEntry] = []
        (self.source / "README.md").write_text("synthetic readme\n", encoding="utf-8")

    def add_track(
        self,
        track: str,
        partitions: dict[str, list[Ex]],
        *,
        missing: tuple[str, ...] = (),
        sha_override: dict[str, str] | None = None,
    ) -> None:
        for partition in missing:
            self.entries.append(
                CanonicalEntry(
                    dataset="slam",
                    track=track,
                    partition=partition,
                    role="slam_instances",
                    path=None,
                    sha256=None,
                    size_bytes=None,
                    status="MISSING_REQUIRED",
                    reason="synthetic: file absent",
                    evidence=[],
                )
            )
        for partition, exercises in partitions.items():
            name = f"{track}.slam.{RELEASE}.{partition}"
            inline = partition == "train"
            body = "".join(e.render(inline_labels=inline) for e in exercises).encode("utf-8")
            (self.source / name).write_bytes(body)
            digest = (sha_override or {}).get(name, sha(body))
            self._entry(track, partition, "slam_instances", name, digest, len(body))
            if not inline:
                key_body = "".join(e.key_lines() for e in exercises).encode("utf-8")
                (self.source / f"{name}.key").write_bytes(key_body)
                self._entry(track, partition, "slam_labels_key", f"{name}.key", sha(key_body), 0)

    def _entry(
        self, track: str, partition: str, role: Role, path: str, digest: str, size: int
    ) -> None:
        self.entries.append(
            CanonicalEntry(
                dataset="slam",
                track=track,
                partition=partition,
                role=role,
                path=path,
                sha256=digest,
                size_bytes=size,
                status="INGEST",
                reason="synthetic",
                evidence=[],
            )
        )

    def write_canonical(self) -> Path:
        canonical = CanonicalSources(
            schema_version=1,
            tool="synthetic",
            package_version="0",
            config_hash="0" * 64,
            source_root="datasets",
            source_tree_sha256="0" * 64,
            policy="synthetic",
            required=RequiredCells(
                slam_tracks=["en_es", "es_en", "fr_en"],
                slam_partitions=["train", "dev", "test"],
                staple_tracks=[],
                staple_partitions=[],
            ),
            summary={},
            entries=self.entries,
        )
        path = self.manifests / "canonical-sources.json"
        path.write_text(json.dumps(canonical.model_dump(mode="json")), encoding="utf-8")
        return path


def basic_source(root: Path) -> SyntheticSource:
    """Two tracks: ``en_es`` complete for two users, ``es_en`` without train (incomplete)."""
    src = SyntheticSource(root)
    src.add_track(
        "en_es",
        {
            "train": [
                Ex("uA+/1", "0.001", ("I", "am"), "00"),
                Ex(
                    "uA+/1", "0.001", ("You", "are"), "01", fmt="reverse_tap", sid="SESSION1", idx=2
                ),
                Ex("uA+/1", "2.500", ("I", "am"), "10", client="ios", time="null"),
                Ex("uB", "0.002", ("I", "am"), "00", time="-5"),
                Ex("uB", "0.900", ("We", "go", "home"), "000", fmt="listen", prompt=None, time="0"),
            ],
            "dev": [
                Ex("uA+/1", "5.000", ("I", "am"), "01", countries="CA|US"),
                Ex("uB", "3.000", ("She", "runs"), "11"),
            ],
            "test": [
                Ex("uA+/1", "9.000", ("I", "am"), "00", time="700"),
                Ex("uB", "8.000", ("We", "go", "home"), "100", fmt="listen", prompt=None),
            ],
        },
    )
    src.add_track(
        "es_en",
        {
            "dev": [
                Ex("uA+/1", "10.000", ("Yo", "soy"), "00"),
                Ex("uC", "11.000", ("Yo", "soy"), "01"),
            ],
            "test": [Ex("uC", "20.000", ("Tu", "eres"), "00")],
        },
        missing=("train",),
    )
    src.write_canonical()
    return src
