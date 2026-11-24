"""G1 streaming selection of SLAM ``en_es`` (es -> en) with held-out outcome protection.

Design (spec section 5.3): the block HEADER is parsed first and the student's frozen split is
resolved from it; the raw token lines stay un-split strings until then. Label fields (the 7th
column of the provider ``train`` file and the second column of the ``.key`` files) are decoded
ONLY through :func:`decode_label`, which refuses (and counts) any call for a validation/test
student. Key-file lines of held-out students are consumed by position and token id only.

Counts, eligibility and identities of validation/test events therefore cannot depend on any
reserved outcome value; ``Selection.label_decodes`` records the instrumented evidence.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from buildarticle.data.c064 import langid
from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1.identity import (
    canonical_json,
    normalize_prompt,
    prompt_key,
    sha256_text,
)
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item
from buildarticle.data.slam.ids import student_id
from buildarticle.data.splits import student_ref_of

TOKEN_ID_LEN = 12
ALL_FORMATS = ("reverse_translate", "reverse_tap", "listen")
FUNNEL_STAGES = (
    "event_identity",
    "supported_modality",
    "authentic_prompt",
    "token_structure",
    "canonical_identity",
    "student_split_identity",
    "chronology",
    "train_outcome_valid",
    "direction_verified",
)
REASONS = (
    "duplicate_event",
    "unsupported_modality",
    "missing_prompt",
    "malformed_token_line",
    "no_canonical_item",
    "missing_student_identity",
    "chronology_invalid",
    "train_outcome_invalid",
    "direction_unverified",
)
_STAGE_REASON = dict(zip(FUNNEL_STAGES, REASONS, strict=True))


class SelectionError(ValueError):
    pass


# --------------------------------------------------------------------------- raw block reader


@dataclass(slots=True)
class RawBlock:
    start_line: int
    prompt: str | None
    header: dict[str, str]
    token_lines: list[str]


def _lines(path: Path) -> Iterator[str]:
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, 1):
            try:
                yield raw.decode("utf-8").rstrip("\r\n")
            except UnicodeDecodeError as exc:
                raise SelectionError(f"{path.name}:{number}: not UTF-8") from exc


def iter_raw_blocks(path: Path) -> Iterator[RawBlock]:
    """Blocks with the header parsed and the token lines left as RAW strings."""
    prompt: str | None = None
    header: dict[str, str] | None = None
    tokens: list[str] = []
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
            raise SelectionError(f"{path.name}:{n}: unknown comment line")
        else:
            tokens.append(line)
    if header is not None:
        yield RawBlock(start, prompt, header, tokens)


def _key_lines(path: Path) -> Iterator[str]:
    for line in _lines(path):
        if line.strip():
            yield line


# --------------------------------------------------------------------------- label decoding


def decode_label(counter: Counter[str], split: str, raw: str) -> int | None:
    """The ONLY place where an outcome label is interpreted. Training students only."""
    counter[split] += 1
    if split != "train":  # defensive: callers must never reach this for held-out students
        raise AssertionError(f"outcome label decoded for a {split} student")
    return int(raw) if raw in ("0", "1") else None


# --------------------------------------------------------------------------- result types


@dataclass(slots=True)
class Ident:
    chash: str
    content_key: str
    pkey: str
    normalized_prompt: str
    reference_answer: str
    reference_token_count: int
    modality: str


@dataclass(slots=True)
class Ev:
    native_id: str
    user: int
    part: int  # index into SLAM_PARTITIONS
    line: int
    fmt: str
    session: str
    days_raw: str
    order: int
    tie: bool
    split: str
    y: int  # -1 when not a frozen-train event
    ident: int
    rp: int  # index into Selection.raw_prompts


@dataclass
class Selection:
    track: str = k.SLAM_TRACK
    events: list[Ev] = field(default_factory=list)  # events passing every gate before direction
    idents: list[Ident] = field(default_factory=list)
    raw_prompts: list[str] = field(default_factory=list)  # distinct raw '# prompt:' texts
    user_refs: list[str] = field(default_factory=list)
    funnel: Counter[tuple[str, str]] = field(default_factory=Counter)  # (split, stage) -> n
    reasons: Counter[tuple[str, str]] = field(default_factory=Counter)  # (split, reason) -> n
    raw_blocks: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    # (split, provider partition, format) -> raw blocks
    language_evidence: dict[str, Counter[str]] = field(default_factory=dict)
    file_facts: list[dict[str, object]] = field(default_factory=list)
    key_facts: dict[str, dict[str, int]] = field(default_factory=dict)
    anomalies: Counter[str] = field(default_factory=Counter)
    label_decodes: Counter[str] = field(default_factory=Counter)
    verified_formats: dict[str, bool] = field(default_factory=dict)
    tie_events: int = 0
    students_seen: int = 0


def _ident_key(fmt: str, prompt: str, words: tuple[str, ...]) -> str:
    return canonical_json([fmt, prompt, list(words)])


def _build_ident(fmt: str, prompt: str, words: tuple[str, ...]) -> tuple[Ident | None, str]:
    item = canonicalize_item(
        Evidence(
            k.SLAM_PROMPT_LANGUAGE,
            k.SLAM_RESPONSE_LANGUAGE,
            fmt,
            prompt,
            words,
            "ordered_reference_tokens",
        )
    )
    if item.status != "classifiable":
        return None, item.item_hash
    payload = json.loads(item.payload)
    ckey = sha256_text(
        canonical_json(
            [
                payload["source_language"],
                payload["target_language"],
                payload["prompt_normalized"],
                " ".join(payload["reference_material_normalized"]),
            ]
        )
    )
    normalized = normalize_prompt(prompt)
    return (
        Ident(
            item.item_hash,
            ckey,
            prompt_key(k.SLAM_PROMPT_LANGUAGE, prompt),
            normalized,
            " ".join(payload["reference_material_normalized"]),
            len(payload["reference_material_normalized"]),
            fmt,
        ),
        item.item_hash,
    )


# --------------------------------------------------------------------------- the stream


def run_selection(
    datasets: Path,
    split_map: dict[tuple[str, str], str],
    *,
    track: str = k.SLAM_TRACK,
    release: str = k.SLAM_RELEASE,
) -> Selection:
    """Stream the three provider partitions of one track and apply every pre-direction gate.

    ``split_map`` maps ``(student_ref, track)`` to the frozen split name.
    """
    sel = Selection(track=track)
    for fmt in ALL_FORMATS:
        sel.language_evidence[fmt] = Counter()
    user_index: dict[str, int] = {}
    user_split: list[str | None] = []
    seen_native: set[str] = set()
    last_days: dict[int, float] = {}
    order_of: dict[int, int] = {}
    ident_index: dict[str, int] = {}
    ident_of_key: dict[str, int] = {}  # (fmt, prompt, words) -> ident index or -1
    raw_prompt_index: dict[str, int] = {}
    plang_cache: dict[str, str] = {}
    rlang_cache: dict[tuple[str, ...], str] = {}

    for part_ix, part in enumerate(k.SLAM_PARTITIONS):
        path = datasets / f"{track}.slam.{release}.{part}"
        if not path.is_file():
            sel.file_facts.append({"partition": part, "file": path.name, "present": False})
            continue
        key_path = datasets / f"{track}.slam.{release}.{part}.key"
        keys = _key_lines(key_path) if key_path.is_file() else None
        blocks = token_lines = key_misaligned = key_used = 0
        for block in iter_raw_blocks(path):
            blocks += 1
            h = block.header
            user = h.get("user", "")
            uix = user_index.get(user)
            if uix is None:
                uix = len(user_index)
                user_index[user] = uix
                ref = student_ref_of(student_id(track, user)) if user else ""
                sel.user_refs.append(ref)
                user_split.append(split_map.get((ref, track)) if ref else None)
                if user_split[uix] is None:
                    sel.anomalies["user_without_split"] += 1
            split = user_split[uix]  # <- selection by METADATA, before any label is touched
            split_label = split if split is not None else "unassigned"
            train_student = split == "train"
            fmt = h.get("format", "")
            native = ""
            struct_ok = bool(block.token_lines)
            words: list[str] = []
            labels: list[int | None] = []
            for i, line in enumerate(block.token_lines):
                token_lines += 1
                head = line.split(None, 6)
                if len(head) < 6 or len(head[0]) != TOKEN_ID_LEN:
                    sel.anomalies["malformed_token_line"] += 1
                    struct_ok = False
                    words.append(head[1] if len(head) > 1 else "")
                    key_line = next(keys, None) if keys is not None else None
                    if key_line is None and keys is not None:
                        key_misaligned += 1
                    elif keys is not None:
                        key_used += 1
                    continue
                if i == 0:
                    native = head[0][:10]
                if head[0][:10] != native or head[0][10:] != f"{i + 1:02d}":
                    sel.anomalies["token_id_inconsistent"] += 1
                words.append(head[1])
                # --- outcome label access: only for frozen-train students ---------------------
                if keys is not None:
                    key_line = next(keys, None)
                    if key_line is None:
                        key_misaligned += 1
                        if train_student:
                            labels.append(None)
                        continue
                    key_used += 1
                    if key_line[:TOKEN_ID_LEN] != head[0]:
                        key_misaligned += 1
                        if train_student:
                            labels.append(None)
                    elif train_student:
                        labels.append(
                            decode_label(
                                sel.label_decodes, "train", key_line[TOKEN_ID_LEN:].strip()
                            )
                        )
                elif train_student:
                    labels.append(
                        decode_label(sel.label_decodes, "train", head[6])
                        if len(head) == 7
                        else None
                    )
            # ------------------------------------------------------------- chronology / order
            try:
                parsed = float(h["days"])
                days = parsed if math.isfinite(parsed) and parsed >= 0 else None
            except (KeyError, ValueError):
                days = None
            chrono_ok = days is not None
            tie = False
            if days is not None:
                prev = last_days.get(uix)
                if prev is not None and days < prev:
                    chrono_ok = False
                else:
                    tie = prev is not None and days == prev
                    last_days[uix] = days
            order = order_of.get(uix, 0) + 1
            order_of[uix] = order
            dup = native in seen_native
            if native:
                seen_native.add(native)
            sel.raw_blocks[(split_label, part, fmt)] += 1

            # ------------------------------------------------------------- language evidence
            prompt = block.prompt
            prompt_present = bool(prompt)
            ev_counter = sel.language_evidence.get(fmt)
            if ev_counter is not None:
                if prompt_present and prompt is not None:
                    pl = plang_cache.get(prompt)
                    if pl is None:
                        pl = langid.identify(prompt)[0]
                        plang_cache[prompt] = pl
                    ev_counter["events_with_prompt_text"] += 1
                    ev_counter[f"prompt_{pl}"] += 1
                wk = tuple(words)
                rl = rlang_cache.get(wk)
                if rl is None:
                    rl = langid.identify(" ".join(words))[0]
                    rlang_cache[wk] = rl
                ev_counter["events"] += 1
                ev_counter[f"response_{rl}"] += 1

            # ------------------------------------------------------------- gates (sequential)
            modality_ok = fmt in k.INCLUDED_MODALITIES
            prompt_ok = prompt_present and bool(prompt and normalize_prompt(prompt))
            canon_idx = -1
            canon_ok = False
            if modality_ok and prompt_ok and struct_ok and prompt is not None:
                ikey = _ident_key(fmt, prompt, tuple(words))
                canon_idx = ident_of_key.get(ikey, -2)
                if canon_idx == -2:
                    ident, _h = _build_ident(fmt, prompt, tuple(words))
                    if ident is None:
                        canon_idx = -1
                    else:
                        found = ident_index.get(ident.chash)
                        if found is None:
                            found = len(sel.idents)
                            ident_index[ident.chash] = found
                            sel.idents.append(ident)
                        canon_idx = found
                    ident_of_key[ikey] = canon_idx
                canon_ok = canon_idx >= 0
            student_ok = split is not None and bool(user)
            y = -1
            outcome_ok = True
            if train_student:
                outcome_ok = (
                    struct_ok
                    and len(labels) == len(block.token_lines)
                    and all(lab is not None for lab in labels)
                )
                if outcome_ok:
                    y = max(int(lab) for lab in labels if lab is not None)
            canon_attempted = modality_ok and prompt_ok and struct_ok
            gates = (
                (not dup, "event_identity", True),
                (modality_ok, "supported_modality", True),
                (prompt_ok, "authentic_prompt", True),
                (struct_ok, "token_structure", True),
                (canon_ok, "canonical_identity", canon_attempted),
                (student_ok, "student_split_identity", True),
                (chrono_ok, "chronology", True),
                (outcome_ok, "train_outcome_valid", True),
            )
            sel.funnel[(split_label, "total_raw_blocks")] += 1
            alive = True
            for passed, name, applicable in gates:
                if not passed:
                    if applicable:  # a reason is only counted when its gate could be evaluated
                        sel.reasons[(split_label, _STAGE_REASON[name])] += 1
                    alive = False
                elif alive:
                    sel.funnel[(split_label, name)] += 1
            if alive and split is not None and prompt is not None:
                rp = raw_prompt_index.get(prompt)
                if rp is None:
                    rp = len(sel.raw_prompts)
                    raw_prompt_index[prompt] = rp
                    sel.raw_prompts.append(prompt)
                sel.events.append(
                    Ev(
                        native,
                        uix,
                        part_ix,
                        block.start_line,
                        fmt,
                        h.get("session", ""),
                        h.get("days", ""),
                        order,
                        tie,
                        split,
                        y,
                        canon_idx,
                        rp,
                    )
                )
        key_extra = sum(1 for _ in keys) if keys is not None else 0
        if keys is not None:
            sel.key_facts[f"{track}.{part}"] = {
                "key_lines_consumed": key_used,
                "key_lines_unused": key_extra,
                "misaligned": key_misaligned,
            }
        sel.file_facts.append(
            {
                "partition": part,
                "file": path.name,
                "present": True,
                "blocks": blocks,
                "token_lines": token_lines,
            }
        )
    sel.students_seen = len(user_index)
    return sel


# --------------------------------------------------------------------------- direction gate


def verify_direction(sel: Selection) -> dict[str, bool]:
    """Stratum verification of the ordered direction (es prompt, en response), as in G0."""
    out: dict[str, bool] = {}
    for fmt in k.INCLUDED_MODALITIES:
        ev = sel.language_evidence[fmt]

        def share(kind: str, expected: str, ev: Counter[str] = ev) -> float | None:
            counts = {lang: ev.get(f"{kind}_{lang}", 0) for lang in langid.LANGS}
            total = sum(counts.values())
            return counts[expected] / total if total else None

        resp = share("response", k.SLAM_RESPONSE_LANGUAGE)
        prm = share("prompt", k.SLAM_PROMPT_LANGUAGE)
        out[fmt] = (
            resp is not None
            and prm is not None
            and resp >= k.DIRECTION_AGREEMENT
            and prm >= k.DIRECTION_AGREEMENT
        )
    sel.verified_formats = out
    return out


def eligible_events(sel: Selection) -> list[Ev]:
    """Events passing every gate including the stratum direction verification."""
    ok = sel.verified_formats or verify_direction(sel)
    kept = [e for e in sel.events if ok.get(e.fmt, False)]
    # account the last funnel stage / reason by split
    passed: Counter[str] = Counter(e.split for e in kept)
    before: Counter[str] = Counter(e.split for e in sel.events)
    for split in (*k.PROJECT_SPLITS, "unassigned"):
        if before[split] or passed[split]:
            sel.funnel[(split, "direction_verified")] = passed[split]
            lost = before[split] - passed[split]
            if lost:
                sel.reasons[(split, "direction_unverified")] += lost
    return kept
