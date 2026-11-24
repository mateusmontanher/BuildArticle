"""G0 SLAM census: stream the RAW SLAM files once and build an in-memory event table.

Independent of the Gate-A/M1 parsers: the raw instance files and ``.key`` files are read directly
(strict UTF-8) and only the *pseudonym mapping* (``student_ref``) and the canonical identity
functions (``canonicalize_item``, ``item_key_of``) are imported, read-only, so that the new
quantities can be reconciled with the existing identities.

Outcome policy (G0): no outcome VALUE is ever stored, counted or aggregated. For students of the
project ``train`` split the label character is checked for well-formedness (``0``/``1``); for
``validation`` and ``test`` students only the structural presence of a one-character label whose
token id matches is checked (the character itself is not inspected).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from buildarticle.data.c064 import langid
from buildarticle.data.identity.canonicalization import (
    Evidence,
    canonical_json,
    canonicalize_item,
    normalize,
    sha256,
)
from buildarticle.data.slam.ids import item_key_of, student_id
from buildarticle.data.splits import student_ref_of

TRACKS: Final = ("en_es", "es_en", "fr_en")
PARTS: Final = ("train", "dev", "test")
RELEASE: Final = "20190204"
TEXT_FORMATS: Final = ("reverse_translate", "reverse_tap")
ALL_FORMATS: Final = ("reverse_translate", "reverse_tap", "listen")
PROJECT_SPLITS: Final = ("train", "validation", "test")

# Token line layout: token_id word pos morph dep_label dep_head [label]
TOKEN_ID_LEN: Final = 12


def learned_known(track: str) -> tuple[str, str]:
    """``(language learned = response language, language of the prompt)`` from the track name.

    Documented in ``docs/data-sources.md`` 3; VERIFIED empirically by :func:`verify_languages`.
    """
    learned, known = track.split("_")
    return learned, known


def direction_of(track: str, fmt: str) -> tuple[str, str]:
    """``(prompt language, response language)``; listening has an audio (non-text) prompt."""
    learned, known = learned_known(track)
    if fmt in TEXT_FORMATS:
        return known, learned
    return f"audio_{learned}", learned


def direction_id(prompt_lang: str, response_lang: str) -> str:
    return f"{prompt_lang}>{response_lang}"


# --------------------------------------------------------------------------------- parsing


class CensusFormatError(ValueError):
    pass


@dataclass(slots=True)
class RawBlock:
    line_no: int
    prompt: str | None
    header: dict[str, str]
    tokens: list[list[str]]


def _lines(path: Path) -> Iterator[str]:
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, 1):
            try:
                yield raw.decode("utf-8").rstrip("\r\n")
            except UnicodeDecodeError as exc:
                raise CensusFormatError(f"{path.name}:{number}: not UTF-8") from exc


def iter_blocks(path: Path) -> Iterator[RawBlock]:
    prompt: str | None = None
    header: dict[str, str] | None = None
    tokens: list[list[str]] = []
    start = 0
    for n, line in enumerate(_lines(path), 1):
        if not line.strip():
            if header is not None:
                yield RawBlock(start, prompt, header, tokens)
                prompt, header, tokens = None, None, []
            continue
        if line.startswith("# prompt:"):
            prompt = line[len("# prompt:") :]
            start = n
        elif line.startswith("# user:"):
            header = {}
            for part in line[2:].split():
                name, _, value = part.partition(":")
                header[name] = value
            if prompt is None:
                start = n
        elif line[0] == "#":
            raise CensusFormatError(f"{path.name}:{n}: unknown comment")
        else:
            tokens.append(line.split())
    if header is not None:
        yield RawBlock(start, prompt, header, tokens)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _key_lines(path: Path) -> Iterator[tuple[str, str]]:
    for line in _lines(path):
        if line.strip():
            parts = line.split()
            yield (parts[0], parts[1] if len(parts) > 1 else "")


# --------------------------------------------------------------------------------- split map


def load_split_map(path: Path) -> dict[tuple[str, str], tuple[str, str, bool]]:
    """``(student_ref, track) -> (split, group_key, history_complete)`` from the frozen split."""
    out: dict[tuple[str, str], tuple[str, str, bool]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            out[(row["student_ref"], row["track"])] = (
                row["split"],
                row["group_key"],
                row["history_complete"] == "true",
            )
    return out


# --------------------------------------------------------------------------------- events


@dataclass(slots=True)
class Event:
    track: str
    official_partition: str
    line_no: int
    native_id: str
    user: int  # index into Census.users[track]
    fmt: str
    session: str
    days: float | None
    n_tokens: int
    prompt_idx: int  # -1: no prompt text
    item_idx: int
    duplicate_event: bool
    chronology_ok: bool
    outcome_ok: bool
    identical_signature: bool
    outcome_policy: str  # "wellformed_checked" | "structural_only" | "no_split"
    client: str
    countries: str


@dataclass
class Census:
    events: dict[str, list[Event]] = field(default_factory=dict)
    users: dict[str, list[str]] = field(default_factory=dict)  # raw user ids (never exported)
    user_split: dict[str, list[tuple[str, str, bool, str] | None]] = field(default_factory=dict)
    prompts: list[str] = field(default_factory=list)  # raw prompt texts
    prompt_index: dict[str, int] = field(default_factory=dict)
    items: list[tuple[str, str, tuple[tuple[str, str, str, str, str], ...]]] = field(
        default_factory=list
    )  # (track, fmt, tokens)
    item_index: dict[str, int] = field(default_factory=dict)  # item_key -> idx
    item_keys: list[str] = field(default_factory=list)
    file_facts: list[dict[str, object]] = field(default_factory=list)
    key_facts: dict[str, dict[str, int]] = field(default_factory=dict)
    anomalies: Counter[str] = field(default_factory=Counter)
    canon_cache: dict[tuple[int, int], tuple[str, str, str | None]] = field(default_factory=dict)


def _prompt_idx(c: Census, prompt: str | None) -> int:
    if not prompt:
        return -1
    found = c.prompt_index.get(prompt)
    if found is None:
        found = len(c.prompts)
        c.prompt_index[prompt] = found
        c.prompts.append(prompt)
    return found


def _item_idx(c: Census, track: str, fmt: str, toks: tuple[tuple[str, str, str, str, str], ...]) -> int:
    key = item_key_of(track, fmt, toks)
    found = c.item_index.get(key)
    if found is None:
        found = len(c.items)
        c.item_index[key] = found
        c.items.append((track, fmt, toks))
        c.item_keys.append(key)
    return found


def run_census(
    datasets: Path, split_map: dict[tuple[str, str], tuple[str, str, bool]]
) -> Census:
    """Stream all raw SLAM instance files in the order train, dev, test of each track."""
    c = Census()
    for track in TRACKS:
        events: list[Event] = []
        c.events[track] = events
        users: list[str] = []
        user_ix: dict[str, int] = {}
        usplit: list[tuple[str, str, bool, str] | None] = []
        c.users[track] = users
        c.user_split[track] = usplit
        seen_native: set[str] = set()
        last_days: dict[int, float] = {}
        signatures: set[tuple[object, ...]] = set()
        for part in PARTS:
            path = datasets / f"{track}.slam.{RELEASE}.{part}"
            if not path.is_file():
                c.file_facts.append(
                    {"track": track, "partition": part, "file": path.name, "present": False}
                )
                continue
            key_path = datasets / f"{track}.slam.{RELEASE}.{part}.key"
            keys = _key_lines(key_path) if key_path.is_file() else None
            blocks = tokens_n = 0
            key_misaligned = 0
            key_lines_used = 0
            for block in iter_blocks(path):
                blocks += 1
                h = block.header
                user = h.get("user", "")
                ix = user_ix.get(user)
                if ix is None:
                    ix = len(users)
                    user_ix[user] = ix
                    users.append(user)
                    ref = student_ref_of(student_id(track, user)) if user else ""
                    info = split_map.get((ref, track))
                    usplit.append((info[0], info[1], info[2], ref) if info else None)
                    if info is None:
                        c.anomalies[f"{track}:user_without_split"] += 1
                us = usplit[ix]
                policy = "no_split" if us is None else (
                    "wellformed_checked" if us[0] == "train" else "structural_only"
                )
                first = block.tokens[0][0] if block.tokens else ""
                native = first[:10]
                toks: list[tuple[str, str, str, str, str]] = []
                outcome_ok = bool(block.tokens)
                for i, parts in enumerate(block.tokens):
                    tokens_n += 1
                    if len(parts) not in (6, 7) or len(parts[0]) != TOKEN_ID_LEN:
                        c.anomalies[f"{track}:malformed_token_line"] += 1
                        outcome_ok = False
                        toks.append((parts[1] if len(parts) > 1 else "", "", "", "", ""))
                        continue
                    if parts[0][:10] != native or parts[0][10:] != f"{i + 1:02d}":
                        c.anomalies[f"{track}:token_id_inconsistent"] += 1
                    toks.append((parts[1], parts[2], parts[3], parts[4], parts[5]))
                    if keys is not None:
                        try:
                            kid, klabel = next(keys)
                        except StopIteration:
                            outcome_ok = False
                            key_misaligned += 1
                            continue
                        key_lines_used += 1
                        if kid != parts[0]:
                            outcome_ok = False
                            key_misaligned += 1
                        elif policy == "wellformed_checked":
                            outcome_ok = outcome_ok and klabel in ("0", "1")
                        else:
                            outcome_ok = outcome_ok and len(klabel) == 1
                    elif len(parts) == 7:
                        if policy == "wellformed_checked":
                            outcome_ok = outcome_ok and parts[6] in ("0", "1")
                        else:
                            outcome_ok = outcome_ok and len(parts[6]) == 1
                    else:
                        outcome_ok = False
                days: float | None
                try:
                    parsed = float(h["days"])
                    days = parsed if math.isfinite(parsed) and parsed >= 0 else None
                except (KeyError, ValueError):
                    days = None
                chrono_ok = days is not None
                if days is not None:
                    prev = last_days.get(ix)
                    if prev is not None and days < prev:
                        chrono_ok = False
                    else:
                        last_days[ix] = days
                dup = native in seen_native
                seen_native.add(native)
                fmt = h.get("format", "")
                sig = (ix, h.get("days"), fmt, h.get("client"), h.get("session"), h.get("time"),
                       tuple(t[0] for t in toks))
                ident = sig in signatures
                signatures.add(sig)
                events.append(
                    Event(
                        track=track,
                        official_partition=part,
                        line_no=block.line_no,
                        native_id=native,
                        user=ix,
                        fmt=fmt,
                        session=h.get("session", ""),
                        days=days,
                        n_tokens=len(block.tokens),
                        prompt_idx=_prompt_idx(c, block.prompt),
                        item_idx=_item_idx(c, track, fmt, tuple(toks)),
                        duplicate_event=dup,
                        chronology_ok=chrono_ok,
                        outcome_ok=outcome_ok,
                        identical_signature=ident,
                        outcome_policy=policy,
                        client=h.get("client", ""),
                        countries=h.get("countries", ""),
                    )
                )
            if keys is not None:
                key_extra = sum(1 for _ in keys)
                c.key_facts[f"{track}.{part}"] = {
                    "key_lines_consumed": key_lines_used,
                    "key_lines_unused": key_extra,
                    "misaligned": key_misaligned,
                }
            c.file_facts.append(
                {
                    "track": track,
                    "partition": part,
                    "file": path.name,
                    "present": True,
                    "blocks": blocks,
                    "token_lines": tokens_n,
                }
            )
    return c


# --------------------------------------------------------------------------------- derived


@dataclass
class Derived:
    prompt_lang: list[tuple[str, bool]]  # per raw prompt idx
    item_lang: list[tuple[str, bool]]  # per item idx (response words)
    item_prompt_modal: list[int]  # per item idx: modal prompt idx (-1 none); diagnostic only
    item_prompt_variants: list[int]


def prompt_only_key(prompt: str, language: str) -> str:
    """AUDIT-ONLY fingerprint of ``normalised prompt text + prompt language`` (never an identity)."""
    return sha256(f"{normalize(prompt)}\x1f{language}")


def derive(c: Census) -> Derived:
    prompt_lang = [langid.identify(p) for p in c.prompts]
    item_lang = [langid.identify(" ".join(t[0] for t in toks)) for _, _, toks in c.items]
    # modal prompt per item (ties: smallest text), as the Gate-A item table does
    per_item: dict[int, Counter[int]] = defaultdict(Counter)
    for evs in c.events.values():
        for e in evs:
            if e.prompt_idx >= 0:
                per_item[e.item_idx][e.prompt_idx] += 1
    modal = [-1] * len(c.items)
    variants = [0] * len(c.items)
    for i, counts in per_item.items():
        best = sorted(counts.items(), key=lambda kv: (-kv[1], c.prompts[kv[0]]))[0][0]
        modal[i] = best
        variants[i] = len(counts)
    return Derived(prompt_lang, item_lang, modal, variants)


def canonical_for(c: Census, item_idx: int, prompt_idx: int) -> tuple[str, str, str | None]:
    """``(canonical item hash, status, content key)`` of one (item, event prompt) pair.

    Mirrors ``identity.mapping.slam_rows``: the historical C0 identity hashes the item tokens
    together with the prompt text OF THE EVENT (not the item's modal prompt), so an item shown
    with two prompt variants yields two canonical hashes.
    """
    cache_key = (item_idx, prompt_idx)
    found = c.canon_cache.get(cache_key)
    if found is not None:
        return found
    track, fmt, toks = c.items[item_idx]
    learned, known = learned_known(track)
    prompt = c.prompts[prompt_idx] if prompt_idx >= 0 else None
    item = canonicalize_item(
        Evidence(
            learned if fmt == "listen" else known,
            learned,
            fmt,
            prompt,
            tuple(t[0] for t in toks),
            "ordered_reference_tokens",
        )
    )
    ckey: str | None = None
    if item.status == "classifiable" and fmt != "listen":
        payload = json.loads(item.payload)
        ckey = sha256(
            canonical_json(
                [
                    payload["source_language"],
                    payload["target_language"],
                    payload["prompt_normalized"],
                    " ".join(payload["reference_material_normalized"]),
                ]
            )
        )
    result = (item.item_hash, item.status, ckey)
    c.canon_cache[cache_key] = result
    return result


def verify_languages(c: Census) -> list[dict[str, object]]:
    """Empirical language evidence per (track, format): prompt language and response language."""
    rows: list[dict[str, object]] = []
    prompt_langs = [langid.identify(p) for p in c.prompts]
    item_langs = [langid.identify(" ".join(t[0] for t in toks)) for _, _, toks in c.items]
    for track in TRACKS:
        for fmt in ALL_FORMATS:
            evs = [e for e in c.events[track] if e.fmt == fmt]
            if not evs:
                continue
            pc: Counter[str] = Counter()
            rc: Counter[str] = Counter()
            for e in evs:
                if e.prompt_idx >= 0:
                    pc[prompt_langs[e.prompt_idx][0]] += 1
                rc[item_langs[e.item_idx][0]] += 1
            exp_prompt, exp_resp = direction_of(track, fmt)
            rows.append(
                {
                    "track": track,
                    "format": fmt,
                    "events": len(evs),
                    "events_with_prompt_text": sum(pc.values()),
                    "expected_prompt_language": exp_prompt,
                    "expected_response_language": exp_resp,
                    **{f"prompt_{k}": pc.get(k, 0) for k in (*langid.LANGS, "undetermined")},
                    **{f"response_{k}": rc.get(k, 0) for k in (*langid.LANGS, "undetermined")},
                }
            )
    return rows
