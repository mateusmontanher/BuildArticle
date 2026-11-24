"""Independent recomputation of the C0.6.4 / G0 dataset-census metrics (agent A5).

Everything here is written from the raw files and the documented definitions only. It shares no
code with the supervisor's census modules. Standard library only, plus two pre-existing repo
helpers that fix the pseudonym conventions (``student_ref_of``, ``student_id``, ``user_key``,
``item_key_of``, ``group_key_of``).

Outcome policy: label characters are never stored, counted or reported. For students of the
project split ``train`` a label is tested for membership in ``{0, 1}`` (a boolean per token that
is discarded); for every other student only the length of the label field and the key token id are
tested.

Sub-commands (each writes one JSON file into the A5 audit directory)::

    scan       raw SLAM streaming scan (the long step)
    staple     STAPLE gold-file scan
    checksums  sha256 of the raw SLAM files and of datasets/CHANGELOG.md
    history    read-only SQL on the historical identity database
    mutation   size + mtime_ns of historical files and ``git status --short``
    report     compare everything with the supervisor outputs and write the CSV deliverables
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import pickle
import re
import sqlite3
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from buildarticle.data.slam.ids import decode_native, item_key_of, student_id, user_key
from buildarticle.data.splits import group_key_of, student_ref_of

ROOT = Path(__file__).resolve().parents[4]
DATASETS = ROOT / "datasets"
SPLIT_CSV = ROOT / "data" / "manifests" / "split-v1.csv"
A5_DIR = ROOT / "data" / "processed" / "m1_1_c064" / "audit" / "a5"
IDENTITY_DB = ROOT / "data" / "processed" / "m1_1_c0" / "identity-v1.sqlite3"

TRACKS: tuple[str, ...] = ("en_es", "es_en", "fr_en")
PARTITIONS: tuple[str, ...] = ("train", "dev", "test")
REVERSE_FORMATS: frozenset[str] = frozenset({"reverse_translate", "reverse_tap"})
SPLITS: tuple[str, ...] = ("train", "validation", "test")
STAPLE_PAIRS: tuple[str, ...] = ("en_hu", "en_ja", "en_ko", "en_pt", "en_vi")
FORMAT_INDEX: dict[str, int] = {"listen": 0, "reverse_tap": 1, "reverse_translate": 2}
FORMAT_NAMES: tuple[str, ...] = ("listen", "reverse_tap", "reverse_translate", "other")
HEADER_KEYS: frozenset[str] = frozenset(
    {"user", "countries", "days", "client", "session", "format", "time"}
)


# --------------------------------------------------------------------------------------------
# small pure helpers
# --------------------------------------------------------------------------------------------


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Streaming sha256 of one file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


_SPACES = re.compile(r"[ \t]+")


def normalise_prompt(text: str) -> str:
    """NFC, CRLF -> LF, runs of spaces/tabs folded to one space, stripped."""
    folded = unicodedata.normalize("NFC", text).replace("\r\n", "\n")
    return _SPACES.sub(" ", folded).strip()


def prompt_key(norm_text: str, language: str) -> str:
    """Prompt-only key: sha256(normalised prompt + 0x1f + prompt language code)."""
    return hashlib.sha256(f"{norm_text}\x1f{language}".encode()).hexdigest()


def direction_of(track: str) -> tuple[str, str]:
    """(prompt language, response language) of a track named ``<response>_<prompt>``."""
    response, prompt = track.split("_")
    return prompt, response


def direction_id(track: str, fmt: str) -> str:
    """Direction label of one exercise: ``en>es`` for text prompts, ``audio_en>en`` for listen."""
    prompt, response = direction_of(track)
    if fmt in REVERSE_FORMATS:
        return f"{prompt}>{response}"
    return f"audio_{response}>{response}"


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (numpy default); ``q`` in [0, 1]."""
    n = len(sorted_values)
    if n == 0:
        raise ValueError("percentile of an empty sequence")
    pos = (n - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    t = pos - lo
    a = sorted_values[lo]
    b = sorted_values[hi]
    diff = b - a
    if t >= 0.5:
        return b - diff * (1 - t)
    return a + diff * t


def describe(values: Sequence[float]) -> dict[str, float]:
    """n, min, p25, median, p75, p90, max, mean."""
    ordered = sorted(values)
    return {
        "n": float(len(ordered)),
        "min": float(ordered[0]),
        "p25": percentile(ordered, 0.25),
        "median": percentile(ordered, 0.5),
        "p75": percentile(ordered, 0.75),
        "p90": percentile(ordered, 0.9),
        "max": float(ordered[-1]),
        "mean": math.fsum(ordered) / len(ordered),
    }


def parse_header(line: str) -> dict[str, str]:
    """Parse ``# user:<id>  countries:..  days:..`` into a dict (values have no spaces)."""
    fields: dict[str, str] = {}
    for part in line.split()[1:]:
        key, _, value = part.partition(":")
        fields[key] = value
    return fields


def parse_days(text: str) -> float | None:
    """A finite float or None."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


# --------------------------------------------------------------------------------------------
# own language checker (function words + a few marker characters)
# --------------------------------------------------------------------------------------------

_FUNCTION_WORDS: dict[str, str] = {
    "en": (
        "the and of to in is are was were it that this these those i you she we they my your "
        "his her our their with for at by from not does did have had be been will would can "
        "me on one two plus up out let us he has "
        "could what which who where when why how there here but if him them its am don isn "
        "doesn aren do an or as than then also very just only some any no yes please"
    ),
    "es": (
        "el la los las un una unos unas y de del que en es está están son soy eres somos yo tú "
        "él ella nosotros ellos ellas usted ustedes mi mis tu tus su sus con por para pero se lo "
        "le muy más como cómo qué quién cuál cuáles cuánto cuántos cuántas dónde cuándo este "
        "esta esto estos estas ese esa eso hay tengo tiene tienen también ahora aquí allí al "
        "sobre entre hasta sin desde porque todo todos todas nada algo mucho poco no si te me "
        "nos quiero quiere puedo puede bien ya he has ha han"
    ),
    "fr": (
        "le la les un une des du de et est sont suis es êtes sommes je tu il elle nous vous ils "
        "elles on mon ton son sa notre votre leur leurs avec pour dans sur nos vos lui entre "
        "me te se "
        "sous par pas ne qui que quoi où quand comment pourquoi combien quel quelle quels "
        "quelles ce cet cette ces ça ici très plus mais ou donc aussi bien au aux en y qu c l "
        "j avons avez ont ai avoir être fait faire veux veut peux peut allez vais va vont"
    ),
    "pt": (
        "o os as um uma uns umas de do da dos das em no na nos nas e é são sou és somos eu tu "
        "ele ela nós eles elas você vocês meu minha meus minhas seu sua seus suas nosso nossa "
        "com por para pra mas não que se me te nos vos lhe lhes muito mais como qual quem onde "
        "quando porque este esta isto esse essa isso aquele tem têm tenho ao aos também agora "
        "aqui ali já ainda só sim ser estar está estão foi vai vou quero posso pode bom bem"
    ),
    "hu": (
        "az egy és hogy nem van vannak volt én ő ők ön ez ezt azt ezek azok vagy csak még már "
        "nagyon itt ott hol mit miért hogyan mikor mennyi lesz igen szeretnék tudok kell lehet "
        "nekem neked neki nekünk nekik velem veled vele minden valami semmi mindig soha "
        "a te mi ti ki el le be meg fel is de"
    ),
    "vi": (
        "tôi bạn anh chị em ông bà cô chúng họ của và là có không một những các được này đó "
        "kia rất đã sẽ đang với cho để trong ở từ đến như nhưng nếu vì nên khi đây nào gì ai "
        "đâu sao bao nhiêu thế cũng còn chỉ mọi nhiều ít"
    ),
}

_MARKER_CHARS: dict[str, str] = {
    "es": "ñ¿¡",
    "fr": "œèùûîëï",
    "pt": "ãõ",
    "hu": "őű",
    "vi": "ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ",
}

_WORD_RE = re.compile(r"[^\W\d_]+")


class LangDetector:
    """Unique-argmax function-word classifier over a fixed set of languages."""

    def __init__(self, languages: Sequence[str]) -> None:
        self.languages: tuple[str, ...] = tuple(languages)
        self._index: dict[str, tuple[str, ...]] = {}
        table: dict[str, list[str]] = {}
        for lang in self.languages:
            for word in _FUNCTION_WORDS[lang].split():
                table.setdefault(word, []).append(lang)
        self._index = {word: tuple(langs) for word, langs in table.items()}
        self._markers: dict[str, str] = {
            lang: _MARKER_CHARS[lang] for lang in self.languages if lang in _MARKER_CHARS
        }

    def scores(self, words: Sequence[str]) -> dict[str, int]:
        """Function-word hits (plus marker characters) per language."""
        result = dict.fromkeys(self.languages, 0)
        for word in words:
            low = word.lower()
            if not low.isascii():
                low = unicodedata.normalize("NFC", low)
            for lang in self._index.get(low, ()):
                result[lang] += 1
            if not low.isascii():
                for lang, chars in self._markers.items():
                    result[lang] += sum(1 for ch in low if ch in chars)
        return result

    def label_words(self, words: Sequence[str]) -> str:
        """Language label of a word list, or ``undetermined`` (tie or no evidence)."""
        scores = self.scores(words)
        best = max(scores.values())
        if best == 0:
            return "undetermined"
        winners = [lang for lang, value in scores.items() if value == best]
        return winners[0] if len(winners) == 1 else "undetermined"

    def label_text(self, text: str) -> str:
        """Language label of free text."""
        return self.label_words(_WORD_RE.findall(text))


_KANA = re.compile("[぀-ヿ]")
_HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏가-힯]")
_HAN = re.compile("[一-鿿]")
_LATIN = re.compile("[A-Za-zÀ-ɏ]")


def script_label(text: str) -> str:
    """Script-based label for the ja / ko responses."""
    hangul = len(_HANGUL.findall(text))
    kana = len(_KANA.findall(text))
    han = len(_HAN.findall(text))
    latin = len(_LATIN.findall(text))
    top = max(hangul, kana + han, latin)
    if top == 0:
        return "undetermined"
    if hangul == top and hangul > kana + han and hangul > latin:
        return "ko"
    if kana > 0 and kana + han == top and kana + han > hangul and kana + han > latin:
        return "ja"
    if han > 0 and kana == 0 and han == top and han > hangul and han > latin:
        return "han_only"
    if latin == top and latin > hangul and latin > kana + han:
        return "latin"
    return "undetermined"


# --------------------------------------------------------------------------------------------
# SLAM raw scan
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class SplitRow:
    """One row of the frozen split table."""

    student_ref: str
    track: str
    group_key: str
    split: str
    history_complete: str
    n_exercises: int


def load_split_rows(path: Path = SPLIT_CSV) -> dict[tuple[str, str], SplitRow]:
    """Split CSV keyed by (track, student_ref); a repeated key is an error."""
    rows: dict[tuple[str, str], SplitRow] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for rec in csv.DictReader(handle):
            key = (rec["track"], rec["student_ref"])
            if key in rows:
                raise ValueError(f"duplicate split row {key}")
            rows[key] = SplitRow(
                student_ref=rec["student_ref"],
                track=rec["track"],
                group_key=rec["group_key"],
                split=rec["split"],
                history_complete=rec["history_complete"],
                n_exercises=int(rec["n_exercises"]),
            )
    return rows


@dataclass(slots=True)
class Student:
    """Per-student accumulator (counts only; no outcome value exists here)."""

    index: int
    raw_user: str
    ref: str
    split: str | None
    group_key: str
    n_blocks: int = 0
    n_nondup: int = 0
    n_elig: int = 0
    prev_days: float | None = None
    first_days: float | None = None
    last_days: float | None = None
    min_days: float | None = None
    max_days: float | None = None
    floors_all: set[int] = field(default_factory=set)
    floors_elig: set[int] = field(default_factory=set)
    prompts_elig: set[int] = field(default_factory=set)
    partitions: set[str] = field(default_factory=set)
    chrono_decreases: int = 0


@dataclass(slots=True)
class Cell:
    """Counts and distinct sets of one (track, modality, scope, value) cell."""

    records: int = 0
    tokens: int = 0
    nondup: int = 0
    direction_ok: int = 0
    prompt_ok: int = 0
    outcome_ok: int = 0
    eligible: int = 0
    students: set[int] = field(default_factory=set)
    items: set[int] = field(default_factory=set)
    prompts: set[int] = field(default_factory=set)
    raw_prompts: set[str] = field(default_factory=set)
    word_seqs: set[int] = field(default_factory=set)
    canon: set[int] = field(default_factory=set)
    content: set[int] = field(default_factory=set)
    e_canon: set[int] = field(default_factory=set)
    e_students: set[int] = field(default_factory=set)
    e_items: set[int] = field(default_factory=set)
    e_prompts: set[int] = field(default_factory=set)

    def export(self) -> dict[str, int]:
        return {
            "records": self.records,
            "tokens": self.tokens,
            "nondup": self.nondup,
            "direction_ok": self.direction_ok,
            "prompt_ok": self.prompt_ok,
            "outcome_ok": self.outcome_ok,
            "eligible": self.eligible,
            "students": len(self.students),
            "items": len(self.items),
            "prompts": len(self.prompts),
            "raw_prompts": len(self.raw_prompts),
            "word_seqs": len(self.word_seqs),
            "canon": len(self.canon),
            "content": len(self.content),
            "e_canon": len(self.e_canon),
            "e_students": len(self.e_students),
            "e_items": len(self.e_items),
            "e_prompts": len(self.e_prompts),
        }


@dataclass(slots=True)
class Block:
    """One raw exercise block."""

    prompt: str | None
    header: str
    tokens: list[list[str]]


def iter_blocks(path: Path, anomalies: Counter[str]) -> Iterator[Block]:
    """Stream the blocks of one SLAM instance file (blocks end at a blank line)."""
    prompt: str | None = None
    header: str | None = None
    tokens: list[list[str]] = []
    with path.open(encoding="utf-8", newline="\n") as handle:
        for raw in handle:
            line = raw[:-1] if raw.endswith("\n") else raw
            if "\r" in line:
                anomalies["carriage_return_lines"] += 1
            if not line.strip():
                if header is not None:
                    yield Block(prompt, header, tokens)
                elif prompt is not None or tokens:
                    anomalies["block_without_header"] += 1
                prompt, header, tokens = None, None, []
                continue
            if line[0] == "#":
                if line.startswith("# prompt:"):
                    if prompt is not None:
                        anomalies["repeated_prompt_line"] += 1
                    prompt = line[len("# prompt:") :]
                elif line.startswith("# user:"):
                    if header is not None:
                        anomalies["repeated_header_line"] += 1
                    header = line
                else:
                    anomalies["unknown_comment_line"] += 1
            else:
                tokens.append(line.split())
    if header is not None:
        anomalies["block_not_closed_by_blank_line"] += 1
        yield Block(prompt, header, tokens)


@dataclass(slots=True)
class FunnelCounts:
    """Sequential funnel counters of one direction."""

    stages: list[int] = field(default_factory=lambda: [0] * 8)
    reasons: Counter[str] = field(default_factory=Counter)


@dataclass(slots=True)
class TrackScan:
    """Everything accumulated for one track."""

    track: str
    users: dict[str, Student] = field(default_factory=dict)
    seen_ids: set[str] = field(default_factory=set)
    seen_sigs: set[int] = field(default_factory=set)
    dup_events: int = 0
    sig_repeats: int = 0
    prompt_ids: dict[str, int] = field(default_factory=dict)
    prompt_norm: list[str] = field(default_factory=list)
    prompt_lang_label: list[str] = field(default_factory=list)
    prompt_by_raw: dict[str, int] = field(default_factory=dict)
    raw_prompts: set[str] = field(default_factory=set)
    cells: dict[tuple[str, str, str], Cell] = field(default_factory=dict)
    funnel: dict[str, FunnelCounts] = field(default_factory=dict)
    fmt_all: Counter[str] = field(default_factory=Counter)
    fmt_nondup: Counter[str] = field(default_factory=Counter)
    prompt_presence: Counter[tuple[str, str]] = field(default_factory=Counter)
    lang_prompt: Counter[tuple[str, str]] = field(default_factory=Counter)
    lang_response: Counter[tuple[str, str]] = field(default_factory=Counter)
    contradictions: Counter[str] = field(default_factory=Counter)
    contradiction_examples: dict[str, list[str]] = field(default_factory=dict)
    event_codes: dict[str, int] = field(default_factory=dict)
    elig_part: Counter[str] = field(default_factory=Counter)
    elig_proj: Counter[str] = field(default_factory=Counter)
    elig_fmt: Counter[str] = field(default_factory=Counter)
    elig_part_proj: Counter[tuple[str, str]] = field(default_factory=Counter)
    elig_prompt_pids: set[int] = field(default_factory=set)
    elig_items: set[int] = field(default_factory=set)
    outcome_policy: Counter[str] = field(default_factory=Counter)
    blocks_by_part: Counter[str] = field(default_factory=Counter)
    tokens_by_part: Counter[str] = field(default_factory=Counter)
    key_consumed: Counter[str] = field(default_factory=Counter)
    key_unused: Counter[str] = field(default_factory=Counter)
    key_misaligned: Counter[str] = field(default_factory=Counter)
    anomalies: Counter[str] = field(default_factory=Counter)
    chrono_decreases_all: int = 0
    item_ids: dict[str, int] = field(default_factory=dict)
    pid_items: dict[int, set[int]] = field(default_factory=dict)
    pid_fmts: dict[int, set[str]] = field(default_factory=dict)
    pid_events: Counter[int] = field(default_factory=Counter)
    item_prompts: dict[int, Counter[int]] = field(default_factory=dict)


def _cell(scan: TrackScan, track: str, mod: str, scope: str, value: str) -> Cell:
    key = (mod, scope, value)
    cell = scan.cells.get(key)
    if cell is None:
        cell = Cell()
        scan.cells[key] = cell
    return cell


def _prompt_id(scan: TrackScan, raw: str, detector: LangDetector) -> int:
    pid = scan.prompt_by_raw.get(raw)
    if pid is not None:
        return pid
    norm = normalise_prompt(raw)
    pid = scan.prompt_ids.get(norm)
    if pid is None:
        pid = len(scan.prompt_norm)
        scan.prompt_ids[norm] = pid
        scan.prompt_norm.append(norm)
        scan.prompt_lang_label.append(detector.label_text(norm))
    scan.prompt_by_raw[raw] = pid
    return pid


def _signature(user: str, d: Mapping[str, str], words: Sequence[str]) -> int:
    fields = [user]
    fields.extend(d.get(k, "") for k in ("days", "format", "client", "session", "time"))
    fields.extend(words)
    payload = "\x1f".join(fields)
    return int.from_bytes(hashlib.blake2b(payload.encode(), digest_size=12).digest(), "big")


def _stage_flags(
    *, dup: bool, prompt_ok: bool, modality_ok: bool, chrono_ok: bool, outcome_ok: bool
) -> list[bool]:
    """Cumulative pass flags for stages 1..6 (identity, direction, prompt, modality, ...)."""
    s1 = not dup
    s2 = s1  # direction is established for every track by the track name
    s3 = s2 and prompt_ok
    s4 = s3 and modality_ok
    s5 = s4 and chrono_ok
    s6 = s5 and outcome_ok
    return [s1, s2, s3, s4, s5, s6]


def scan_track(
    track: str,
    split_rows: Mapping[tuple[str, str], SplitRow],
    datasets: Path = DATASETS,
    progress: bool = True,
) -> TrackScan:
    """Stream every partition of one track and accumulate all metrics."""
    scan = TrackScan(track=track)
    prompt_lang, response_lang = direction_of(track)
    detector = LangDetector(("en", "es", "fr"))
    for part in PARTITIONS:
        path = datasets / f"{track}.slam.20190204.{part}"
        if not path.exists():
            scan.anomalies[f"missing_file_{part}"] += 1
            continue
        key_handle = None
        if part != "train":
            key_handle = (datasets / f"{track}.slam.20190204.{part}.key").open(
                encoding="utf-8", newline="\n"
            )
        t0 = time.time()
        try:
            _scan_partition(
                scan,
                track,
                part,
                path,
                key_handle,
                split_rows,
                detector,
                prompt_lang,
                response_lang,
            )
        finally:
            if key_handle is not None:
                key_handle.close()
        if progress:
            print(
                f"[scan] {track}.{part}: blocks={scan.blocks_by_part[part]} "
                f"tokens={scan.tokens_by_part[part]} ({time.time() - t0:.0f}s)",
                flush=True,
            )
    return scan


def _scan_partition(
    scan: TrackScan,
    track: str,
    part: str,
    path: Path,
    key_handle: IO[str] | None,
    split_rows: Mapping[tuple[str, str], SplitRow],
    detector: LangDetector,
    prompt_lang: str,
    response_lang: str,
) -> None:
    anomalies = scan.anomalies
    for block in iter_blocks(path, anomalies):
        d = parse_header(block.header)
        if set(d) != HEADER_KEYS:
            anomalies["header_key_set_differs"] += 1
        raw_user = d.get("user", "")
        student = scan.users.get(raw_user)
        if student is None:
            ref = student_ref_of(student_id(track, raw_user))
            row = split_rows.get((track, ref))
            group = group_key_of(user_key(raw_user))
            student = Student(
                index=len(scan.users),
                raw_user=raw_user,
                ref=ref,
                split=row.split if row is not None else None,
                group_key=group,
            )
            scan.users[raw_user] = student
        toks = block.tokens
        fmt = d.get("format", "")
        words = tuple(t[1] for t in toks if len(t) > 1)
        scan.blocks_by_part[part] += 1
        scan.tokens_by_part[part] += len(toks)
        student.n_blocks += 1
        student.partitions.add(part)
        if not toks:
            anomalies["empty_block"] += 1
            continue
        nid = toks[0][0][:10]
        # ---- structure of the token lines and outcome identity (counts only) ----
        expected_cols = 7 if part == "train" else 6
        train_split = student.split == "train"
        outcome_ok = True
        item_tokens: list[tuple[str, str, str, str, str]] = []
        for t in toks:
            kp: list[str] = []
            if key_handle is not None:
                kline = key_handle.readline()
                if kline:
                    scan.key_consumed[part] += 1
                    kp = kline.split()
                else:
                    anomalies["key_exhausted"] += 1
                    outcome_ok = False
            if len(t) != expected_cols:
                anomalies[f"token_columns_{len(t)}_in_{part}"] += 1
                outcome_ok = False
                item_tokens.append(("", "", "", "", ""))
                continue
            if len(t[0]) != 12 or t[0][:10] != nid:
                anomalies["token_id_not_in_exercise"] += 1
            item_tokens.append((t[1], t[2], t[3], t[4], t[5]))
            if key_handle is None:
                lab = t[6]
                if len(lab) != 1 or (train_split and lab not in ("0", "1")):
                    outcome_ok = False
            elif kp:
                if len(kp) != 2 or kp[0] != t[0]:
                    scan.key_misaligned[part] += 1
                    outcome_ok = False
                elif len(kp[1]) != 1 or (train_split and kp[1] not in ("0", "1")):
                    outcome_ok = False
        if train_split:
            scan.outcome_policy["wellformed_checked"] += 1
        else:
            scan.outcome_policy["structural_only"] += 1
        # ---- identity, chronology ----
        dup = nid in scan.seen_ids
        if dup:
            scan.dup_events += 1
        else:
            scan.seen_ids.add(nid)
        sig = _signature(raw_user, d, words)
        if sig in scan.seen_sigs:
            scan.sig_repeats += 1
        else:
            scan.seen_sigs.add(sig)
        days = parse_days(d.get("days", ""))
        chrono_ok = days is not None and days >= 0.0
        if days is not None and student.prev_days is not None and days < student.prev_days:
            chrono_ok = False
            student.chrono_decreases += 1
            scan.chrono_decreases_all += 1
        if days is not None and not dup:
            student.prev_days = days
        # ---- prompt ----
        prompt_ok = block.prompt is not None and bool(block.prompt.strip())
        if block.prompt is not None and not block.prompt.strip():
            anomalies["empty_prompt_text"] += 1
        scan.prompt_presence[(fmt, "with" if block.prompt is not None else "without")] += 1
        pid = -1
        if block.prompt is not None and prompt_ok:
            pid = _prompt_id(scan, block.prompt, detector)
            scan.raw_prompts.add(block.prompt)
        modality_ok = fmt in REVERSE_FORMATS
        student_ok = student.split is not None
        flags = _stage_flags(
            dup=dup,
            prompt_ok=prompt_ok,
            modality_ok=modality_ok,
            chrono_ok=chrono_ok,
            outcome_ok=outcome_ok,
        )
        eligible = flags[5] and student_ok
        grp = "listen" if fmt == "listen" else "reverse"
        did = direction_id(track, fmt)
        fun = scan.funnel.setdefault(did, FunnelCounts())
        fun.stages[0] += 1
        for i, flag in enumerate(flags, start=1):
            if flag:
                fun.stages[i] += 1
        if eligible:
            fun.stages[7] += 1
        reasons = fun.reasons
        if dup:
            reasons["duplicate_event"] += 1
        if not modality_ok:
            reasons["unsupported_modality"] += 1
        if not prompt_ok:
            reasons["missing_prompt"] += 1
        if not chrono_ok:
            reasons["missing_chronology"] += 1
        if not outcome_ok:
            reasons["invalid_outcome"] += 1
        if not student_ok:
            reasons["missing_student_identity"] += 1
        scan.fmt_all[fmt] += 1
        if not dup:
            scan.fmt_nondup[fmt] += 1
        # ---- language evidence (own check) ----
        resp_label = detector.label_words(words)
        scan.lang_response[(fmt, resp_label)] += 1
        if pid >= 0:
            plabel = scan.prompt_lang_label[pid]
            scan.lang_prompt[(fmt, plabel)] += 1
            if plabel not in ("undetermined", prompt_lang):
                ckey = f"{fmt}:prompt_looks_{plabel}"
                scan.contradictions[ckey] += 1
                shown = scan.contradiction_examples.setdefault(ckey, [])
                if len(shown) < 8 and (block.prompt or "") not in shown:
                    shown.append(block.prompt or "")
        if resp_label not in ("undetermined", response_lang):
            ckey = f"{fmt}:response_looks_{resp_label}"
            scan.contradictions[ckey] += 1
            shown = scan.contradiction_examples.setdefault(ckey, [])
            if len(shown) < 8 and " ".join(words) not in shown:
                shown.append(" ".join(words))
        # ---- item key ----
        ikey = item_key_of(track, fmt, item_tokens)
        iid = scan.item_ids.setdefault(ikey[:24], len(scan.item_ids))
        if not dup:
            scan.event_codes[nid] = (
                FORMAT_INDEX.get(fmt, 3)
                | (PARTITIONS.index(part) << 2)
                | ((SPLITS.index(student.split) if student.split in SPLITS else 3) << 4)
                | (int(eligible) << 6)
            )
        # ---- student aggregates ----
        if not dup:
            student.n_nondup += 1
            if days is not None:
                student.floors_all.add(math.floor(days))
        if eligible and days is not None:
            student.n_elig += 1
            student.floors_elig.add(math.floor(days))
            student.prompts_elig.add(pid)
            if student.first_days is None:
                student.first_days = days
            student.last_days = days
            student.min_days = days if student.min_days is None else min(student.min_days, days)
            student.max_days = days if student.max_days is None else max(student.max_days, days)
            scan.elig_part[part] += 1
            scan.elig_proj[student.split or "?"] += 1
            scan.elig_fmt[fmt] += 1
            scan.elig_part_proj[(part, student.split or "?")] += 1
            scan.elig_prompt_pids.add(pid)
            scan.elig_items.add(iid)
            scan.pid_items.setdefault(pid, set()).add(iid)
            scan.pid_fmts.setdefault(pid, set()).add(fmt)
            scan.pid_events[pid] += 1
            scan.item_prompts.setdefault(iid, Counter())[pid] += 1
        # ---- cells ----
        cells = [
            _cell(scan, track, fmt, "part", part),
            _cell(scan, track, fmt, "proj", student.split or "?"),
            _cell(scan, track, fmt, "all", ""),
            _cell(scan, track, grp, "dir", ""),
        ]
        words_h = hash(words)
        canon_h = hash((pid, words, fmt))
        content_h = hash((pid, words))
        for cell in cells:
            cell.records += 1
            cell.tokens += len(toks)
            if dup:
                continue
            cell.nondup += 1
            cell.students.add(student.index)
            cell.items.add(iid)
            cell.word_seqs.add(words_h)
            cell.canon.add(canon_h)
            cell.direction_ok += 1
            if outcome_ok:
                cell.outcome_ok += 1
            if prompt_ok:
                cell.prompt_ok += 1
                cell.prompts.add(pid)
                cell.content.add(content_h)
                cell.raw_prompts.add(block.prompt or "")
            if eligible:
                cell.eligible += 1
                cell.e_students.add(student.index)
                cell.e_items.add(iid)
                cell.e_prompts.add(pid)
                cell.e_canon.add(canon_h)
    if key_handle is not None:
        rest = key_handle.readline()
        unused = 0
        while rest:
            unused += 1
            rest = key_handle.readline()
        scan.key_unused[part] = unused


def count_lines(path: Path) -> int:
    """Number of newline-terminated (or final partial) lines."""
    n = 0
    with path.open("rb") as handle:
        for _ in handle:
            n += 1
    return n


def dedup_stats(scan: TrackScan) -> dict[str, Any]:
    """Prompt-key / item-key relations among eligible events (counts only)."""
    items_per = sorted(len(v) for v in scan.pid_items.values())
    events_per = sorted(scan.pid_events.values())
    multi_item = {pid for pid, v in scan.pid_items.items() if len(v) > 1}
    multi_mod = sum(1 for v in scan.pid_fmts.values() if len(v) > 1)
    differs = 0
    multi_variant = 0
    for prompts in scan.item_prompts.values():
        if len(prompts) > 1:
            multi_variant += 1
        modal = min(prompts, key=lambda q: (-prompts[q], scan.prompt_norm[q]))
        differs += sum(n for q, n in prompts.items() if q != modal)
    return {
        "prompt_keys": len(scan.pid_items),
        "item_keys": len(scan.item_prompts),
        "keys_multi_item": len(multi_item),
        "keys_multi_modality": multi_mod,
        "events_in_multi_item_keys": sum(scan.pid_events[pid] for pid in multi_item),
        "items_per_key_max": items_per[-1],
        "items_per_key_median": percentile(items_per, 0.5),
        "events_per_key_median": percentile(events_per, 0.5),
        "events_per_key_p90": percentile(events_per, 0.9),
        "events_per_key_max": events_per[-1],
        "events_differing_from_modal_prompt": differs,
        "items_multi_variant": multi_variant,
    }


def export_scan(scan: TrackScan) -> dict[str, Any]:
    """JSON-serialisable summary of one track scan (no outcome value of any kind)."""
    students: list[dict[str, Any]] = []
    for st in scan.users.values():
        students.append(
            {
                "ref": st.ref,
                "raw_group_key": st.group_key,
                "split": st.split,
                "n_blocks": st.n_blocks,
                "n_nondup": st.n_nondup,
                "n_elig": st.n_elig,
                "days_all": len(st.floors_all),
                "days_elig": len(st.floors_elig),
                "first": st.first_days,
                "last": st.last_days,
                "min": st.min_days,
                "max": st.max_days,
                "n_prompts": len(st.prompts_elig),
                "partitions": sorted(st.partitions),
                "chrono_decreases": st.chrono_decreases,
            }
        )
    return {
        "track": scan.track,
        "n_students": len(scan.users),
        "dup_events": scan.dup_events,
        "sig_repeats": scan.sig_repeats,
        "chrono_decreases_all": scan.chrono_decreases_all,
        "blocks_by_part": dict(scan.blocks_by_part),
        "tokens_by_part": dict(scan.tokens_by_part),
        "key_consumed": dict(scan.key_consumed),
        "key_unused": dict(scan.key_unused),
        "key_misaligned": dict(scan.key_misaligned),
        "anomalies": dict(scan.anomalies),
        "fmt_all": dict(scan.fmt_all),
        "fmt_nondup": dict(scan.fmt_nondup),
        "prompt_presence": {f"{k[0]}|{k[1]}": v for k, v in scan.prompt_presence.items()},
        "raw_prompt_texts": len(scan.raw_prompts),
        "norm_prompt_texts": len(scan.prompt_norm),
        "lang_prompt": {f"{k[0]}|{k[1]}": v for k, v in scan.lang_prompt.items()},
        "lang_response": {f"{k[0]}|{k[1]}": v for k, v in scan.lang_response.items()},
        "contradictions": dict(scan.contradictions),
        "contradiction_examples": scan.contradiction_examples,
        "elig_part": dict(scan.elig_part),
        "elig_proj": dict(scan.elig_proj),
        "elig_fmt": dict(scan.elig_fmt),
        "elig_part_proj": {f"{k[0]}|{k[1]}": v for k, v in scan.elig_part_proj.items()},
        "elig_prompt_keys": len(scan.elig_prompt_pids),
        "elig_items": len(scan.elig_items),
        "all_items": len(scan.item_ids),
        "dedup": dedup_stats(scan),
        "outcome_policy": dict(scan.outcome_policy),
        "funnel": {
            did: {"stages": f.stages, "reasons": dict(f.reasons)} for did, f in scan.funnel.items()
        },
        "cells": {f"{k[0]}|{k[1]}|{k[2]}": c.export() for k, c in scan.cells.items()},
        "norm_prompts": scan.prompt_norm,
        "elig_prompt_pids": sorted(scan.elig_prompt_pids),
        "students": students,
    }


def run_scan(out: Path, tracks: Sequence[str] = TRACKS) -> dict[str, Any]:
    """Scan every track and write the JSON (+ per-track event code pickles in ``work/``)."""
    started = time.time()
    split_rows = load_split_rows()
    result: dict[str, Any] = {"tracks": {}, "line_counts": {}}
    work = out.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    for track in tracks:
        scan = scan_track(track, split_rows)
        with (work / f"event_codes_{track}.pkl").open("wb") as handle:
            pickle.dump(scan.event_codes, handle, protocol=4)
        result["tracks"][track] = export_scan(scan)
        for part in PARTITIONS:
            path = DATASETS / f"{track}.slam.20190204.{part}"
            if path.exists():
                result["line_counts"][f"{track}.{part}"] = count_lines(path)
        del scan
    result["split_rows"] = {
        f"{t}|{r}": [v.group_key, v.split, v.history_complete, v.n_exercises]
        for (t, r), v in split_rows.items()
    }
    result["runtime_seconds"] = round(time.time() - started, 1)
    out.write_text(json.dumps(result), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------------
# STAPLE
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class GoldStats:
    """Counts of one STAPLE gold file."""

    prompts: int = 0
    translation_lines: int = 0
    ids: set[str] = field(default_factory=set)
    texts: set[str] = field(default_factory=set)
    with_translation: int = 0
    per_prompt: list[int] = field(default_factory=list)
    prompt_texts: list[str] = field(default_factory=list)
    ordered_ids: list[str] = field(default_factory=list)
    md5_matches: int = 0
    malformed: int = 0


def parse_gold_lines(lines: Iterator[str]) -> Iterator[tuple[str, str, list[str]]]:
    """Yield (prompt id, prompt text, accepted translation texts) per block."""
    pid: str | None = None
    text = ""
    translations: list[str] = []
    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip():
            if pid is not None:
                yield pid, text, translations
            pid, text, translations = None, "", []
            continue
        if pid is None:
            head, _, body = line.partition("|")
            pid, text = head, body
        else:
            translations.append(line.rsplit("|", 1)[0])
    if pid is not None:
        yield pid, text, translations


def scan_gold(
    path: Path, response_labeller: Callable[[str], str] | None = None
) -> tuple[GoldStats, Counter[str]]:
    """Stream one gold file; optionally label every accepted translation."""
    stats = GoldStats()
    labels: Counter[str] = Counter()
    with path.open(encoding="utf-8", newline="\n") as handle:
        for head, text, translations in parse_gold_lines(iter(handle)):
            if not head.startswith("prompt_"):
                stats.malformed += 1
            ident = head[len("prompt_") :]
            stats.prompts += 1
            stats.ids.add(ident)
            stats.ordered_ids.append(ident)
            stats.texts.add(text)
            stats.prompt_texts.append(text)
            if hashlib.md5(text.encode(), usedforsecurity=False).hexdigest() == ident:
                stats.md5_matches += 1
            stats.translation_lines += len(translations)
            stats.per_prompt.append(len(translations))
            if translations:
                stats.with_translation += 1
            if response_labeller is not None:
                for tr in translations:
                    labels[response_labeller(tr)] += 1
    return stats, labels


def find_gold(pair: str, part: str, root: Path = DATASETS) -> Path:
    """Canonical gold file of a pair and partition under ``staple-2020``."""
    found = sorted((root / "staple-2020" / pair).glob(f"{part}.{pair}.*.gold.txt"))
    if len(found) != 1:
        raise FileNotFoundError(f"gold file of {pair}/{part}: {found}")
    return found[0]


def run_staple(out: Path) -> dict[str, Any]:
    """Scan the canonical STAPLE gold files and compare release copies."""
    started = time.time()
    en_detector = LangDetector(["en", "es", "fr", "pt"])
    response_languages = {
        "hu": ("hu", "es", "fr", "en", "pt"),
        "pt": ("pt", "es", "fr", "en"),
        "vi": ("vi", "es", "fr", "en", "pt"),
    }
    result: dict[str, Any] = {"pairs": {}, "copies": [], "blind": []}
    for pair in STAPLE_PAIRS:
        target = pair.split("_")[1]
        labeller: Callable[[str], str] = (
            script_label
            if target in ("ja", "ko")
            else LangDetector(response_languages[target]).label_text
        )
        per_part: dict[str, Any] = {}
        resp_total: Counter[str] = Counter()
        prompt_total: Counter[str] = Counter()
        for part in ("train", "dev", "test"):
            path = find_gold(pair, part)
            stats, labels = scan_gold(path, labeller)
            plabels: Counter[str] = Counter(en_detector.label_text(t) for t in stats.prompt_texts)
            resp_total.update(labels)
            prompt_total.update(plabels)
            counts = sorted(stats.per_prompt)
            per_part[part] = {
                "file": path.relative_to(ROOT).as_posix(),
                "prompts": stats.prompts,
                "translation_lines": stats.translation_lines,
                "distinct_ids": len(stats.ids),
                "distinct_texts": len(stats.texts),
                "with_translation": stats.with_translation,
                "md5_matches": stats.md5_matches,
                "malformed": stats.malformed,
                "per_prompt": {
                    "min": counts[0],
                    "p25": percentile(counts, 0.25),
                    "median": percentile(counts, 0.5),
                    "p75": percentile(counts, 0.75),
                    "p90": percentile(counts, 0.9),
                    "max": counts[-1],
                    "mean": math.fsum(counts) / len(counts),
                },
                "prompt_labels": dict(plabels),
                "response_labels": dict(labels),
            }
            blind_dir = {"dev": "staple-2020-dev-blind", "test": "staple-2020-test-blind"}
            if part in blind_dir:
                bpath = sorted(
                    p
                    for p in (DATASETS / blind_dir[part] / pair).glob("*.prompts.txt")
                    if not p.name.startswith("._")
                )[0]
                bids: list[str] = []
                btexts: list[str] = []
                with bpath.open(encoding="utf-8", newline="\n") as handle:
                    for line in handle:
                        head, _, body = line.rstrip("\n").partition("|")
                        bids.append(head[len("prompt_") :])
                        btexts.append(body)
                result["blind"].append(
                    {
                        "pair": pair,
                        "partition": part,
                        "prompts": len(bids),
                        "ids_equal_gold_same_order": bids == stats.ordered_ids,
                        "texts_equal_gold_same_order": btexts == stats.prompt_texts,
                    }
                )
        result["pairs"][pair] = {
            "partitions": per_part,
            "prompt_labels": dict(prompt_total),
            "response_labels": dict(resp_total),
        }
    # byte-identical copies across release directories
    canon = DATASETS / "staple-2020"
    for rel in ("staple-2020-train", "staple-2020-dev-blind", "staple-2020-test-blind"):
        for path in sorted((DATASETS / rel).rglob("*")):
            if not path.is_file() or path.name.startswith("._"):
                continue
            twin = canon / path.relative_to(DATASETS / rel)
            entry: dict[str, Any] = {
                "file": path.relative_to(DATASETS).as_posix(),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
                "twin": twin.relative_to(DATASETS).as_posix() if twin.exists() else None,
            }
            if twin.exists():
                entry["twin_sha256"] = sha256_file(twin)
                entry["identical"] = entry["sha256"] == entry["twin_sha256"]
            result["copies"].append(entry)
    result["canonical"] = [
        {
            "file": p.relative_to(DATASETS).as_posix(),
            "size": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        for p in sorted(canon.rglob("*"))
        if p.is_file() and not p.name.startswith("._")
    ]
    result["runtime_seconds"] = round(time.time() - started, 1)
    out.write_text(json.dumps(result), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------------
# checksums, history (sqlite), mutation facts
# --------------------------------------------------------------------------------------------


def run_checksums(out: Path) -> dict[str, Any]:
    """sha256 + size of every raw SLAM file and datasets/CHANGELOG.md."""
    files: dict[str, Any] = {}
    names: list[Path] = []
    for track in TRACKS:
        for part in PARTITIONS:
            for suffix in ("", ".key"):
                if suffix and part == "train":
                    continue
                path = DATASETS / f"{track}.slam.20190204.{part}{suffix}"
                if path.exists():
                    names.append(path)
    names.append(DATASETS / "CHANGELOG.md")
    for path in names:
        files[path.relative_to(ROOT).as_posix()] = {
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
        print(f"[checksums] {path.name}", flush=True)
    present = {p.name for p in DATASETS.glob("*.slam.20190204.*")}
    result = {"files": files, "slam_files_present": sorted(present)}
    out.write_text(json.dumps(result), encoding="utf-8")
    return result


def run_history(out: Path, db: Path = IDENTITY_DB) -> dict[str, Any]:
    """Read-only counts from the historical identity database."""
    uri = f"file:{db.as_posix()}?mode=ro&immutable=1"
    con = sqlite3.connect(uri, uri=True)
    work = out.parent / "work"
    try:
        events = con.execute(
            "SELECT dataset, track, partition, mapping_status, COUNT(*) FROM source_item_map "
            "GROUP BY 1,2,3,4 ORDER BY 1,2,3,4"
        ).fetchall()
        slam_hashes = con.execute(
            "SELECT COUNT(DISTINCT item_hash) FROM source_item_map "
            "WHERE dataset='slam' AND mapping_status='classifiable'"
        ).fetchone()[0]
        slam_by_track = con.execute(
            "SELECT track, COUNT(DISTINCT item_hash) FROM source_item_map "
            "WHERE dataset='slam' AND mapping_status='classifiable' GROUP BY 1 ORDER BY 1"
        ).fetchall()
        staple_pt = con.execute(
            "SELECT COUNT(DISTINCT item_hash) FROM source_item_map "
            "WHERE dataset='staple' AND track='en_pt' AND mapping_status='classifiable'"
        ).fetchone()[0]
        union = con.execute(
            "SELECT COUNT(DISTINCT item_hash) FROM source_item_map WHERE "
            "(dataset='slam' OR (dataset='staple' AND track='en_pt')) "
            "AND mapping_status='classifiable'"
        ).fetchone()[0]
        statuses = con.execute(
            "SELECT status, COUNT(*) FROM canonical_items GROUP BY 1 ORDER BY 1"
        ).fetchall()
        cells: dict[str, int] = {}
        join: dict[str, Any] = {}
        for track in TRACKS:
            codes_path = work / f"event_codes_{track}.pkl"
            if not codes_path.exists():
                continue
            with codes_path.open("rb") as handle:
                codes: dict[str, int] = pickle.load(handle)
            prefix = f"slam.{track}.a."
            sets: dict[str, set[str]] = {}
            seen = 0
            missing = 0
            status_vs_format: Counter[str] = Counter()
            matched: set[str] = set()
            for _part, status, event_id, item_hash in con.execute(
                "SELECT partition, mapping_status, event_id, item_hash FROM source_item_map "
                "WHERE dataset='slam' AND track=?",
                (track,),
            ):
                seen += 1
                nid = decode_native(event_id[len(prefix) :])
                code = codes.get(nid)
                if code is None:
                    missing += 1
                    continue
                matched.add(nid)
                fmt = FORMAT_NAMES[code & 3]
                part = PARTITIONS[(code >> 2) & 3]
                split = (*SPLITS, "?")[(code >> 4) & 3]
                eligible = bool((code >> 6) & 1)
                status_vs_format[f"{fmt}:{status}"] += 1
                grp = "listen" if fmt == "listen" else "reverse"
                keys = [
                    f"{track}|{fmt}|part|{part}",
                    f"{track}|{fmt}|proj|{split}",
                    f"{track}|{fmt}|all|",
                    f"{track}|{grp}|dir|",
                ]
                for key in keys:
                    sets.setdefault(key, set()).add(item_hash)
                    if eligible:
                        sets.setdefault(key + "|elig", set()).add(item_hash)
            for key, hashes in sets.items():
                cells[key] = len(hashes)
            join[track] = {
                "db_rows": seen,
                "rows_not_in_scan": missing,
                "scan_events_not_in_db": len(codes) - len(matched),
                "status_vs_format": dict(status_vs_format),
            }
    finally:
        con.close()
    result = {
        "events": [list(r) for r in events],
        "slam_distinct_classifiable_hashes": slam_hashes,
        "slam_distinct_classifiable_hashes_by_track": [list(r) for r in slam_by_track],
        "staple_en_pt_distinct_classifiable_hashes": staple_pt,
        "union_distinct_hashes": union,
        "canonical_item_status": [list(r) for r in statuses],
        "cell_distinct_hashes": cells,
        "join_checks": join,
    }
    out.write_text(json.dumps(result), encoding="utf-8")
    return result


HISTORICAL_FILES: tuple[str, ...] = (
    "data/processed/m1_1_c0/identity-v1.sqlite3",
    "data/processed/m1_1_c0_final/identity-v1.sqlite3",
    "data/processed/m1_1_c06/c06-queue.sqlite3",
    "data/processed/m1_1_c062/c062-ledger.sqlite3",
    "data/processed/m1_1_c063/c063-queue.sqlite3",
    "data/manifests/split-v1.csv",
    "data/manifests/split-v1.json",
    "data/interim/slam/manifest.json",
    "data/processed/slam/assembly-manifest.json",
    "data/processed/taxonomy/annotations.jsonl.gz",
)


def run_mutation(out: Path) -> dict[str, Any]:
    """size + mtime_ns of historical files, and ``git status --short``."""
    stats: dict[str, Any] = {}
    for rel in HISTORICAL_FILES:
        path = ROOT / rel
        if path.exists():
            st = path.stat()
            stats[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
        else:
            stats[rel] = None
    git = subprocess.run(
        ["git", "status", "--short"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    result = {
        "files": stats,
        "git_status_short": git.stdout.splitlines(),
        "git_returncode": git.returncode,
        "checked_at_epoch": time.time(),
    }
    out.write_text(json.dumps(result), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------------
# comparison with the supervisor's outputs
# --------------------------------------------------------------------------------------------

SUPERVISOR_DIR = ROOT / "data" / "processed" / "m1_1_c064"
STAT_FIELDS: tuple[str, ...] = ("n", "min", "p25", "median", "p75", "p90", "max", "mean")
_INT_RE = re.compile(r"-?\d+")


def _normalise(value: object) -> int | float | str:
    """Comparable form of a reported / recomputed value."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return value
    text = str(value).strip()
    if _INT_RE.fullmatch(text):
        return int(text)
    try:
        return float(text)
    except ValueError:
        return text.lower() if text.lower() in ("true", "false") else text


def values_equal(reported: object, recomputed: object, tol: float = 0.0) -> bool:
    """Exact for ints and strings; relative 1e-9 (or absolute ``tol``) for floats."""
    a = _normalise(reported)
    b = _normalise(recomputed)
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    if isinstance(a, int) and isinstance(b, int):
        return a == b
    if tol > 0.0:
        return abs(float(a) - float(b)) <= tol
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)


@dataclass(slots=True)
class CompareCell:
    """One compared number or string."""

    key: str
    reported: str
    recomputed: str
    agree: bool


@dataclass(slots=True)
class CompareGroup:
    """A set of comparable cells reported as one row of the main CSV."""

    gid: str
    description: str
    method: str
    cells: list[CompareCell] = field(default_factory=list)
    info: list[tuple[str, str]] = field(default_factory=list)
    not_recomputed: str = ""


class Comparator:
    """Collects comparisons group by group."""

    def __init__(self) -> None:
        self.groups: dict[str, CompareGroup] = {}

    def define(self, gid: str, description: str, method: str) -> CompareGroup:
        group = CompareGroup(gid=gid, description=description, method=method)
        self.groups[gid] = group
        return group

    def add(
        self, gid: str, key: str, reported: object, recomputed: object, tol: float = 0.0
    ) -> None:
        self.groups[gid].cells.append(
            CompareCell(
                key=key,
                reported=str(reported),
                recomputed=str(recomputed),
                agree=values_equal(reported, recomputed, tol),
            )
        )

    def note(self, gid: str, key: str, value: object) -> None:
        self.groups[gid].info.append((key, str(value)))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _track_of_direction(row: Mapping[str, str]) -> str:
    return row["track"]


def _hash_cell(hist: Mapping[str, Any], track: str, key: str, elig: bool) -> int:
    full = f"{track}|{key}" + ("|elig" if elig else "")
    return int(hist["cell_distinct_hashes"].get(full, 0))


_CELL_COLUMNS: tuple[tuple[str, str], ...] = (
    ("raw_records", "records"),
    ("raw_tokens", "tokens"),
    ("unique_exercise_events", "nondup"),
    ("events_with_identifiable_direction", "direction_ok"),
    ("events_with_authentic_prompt", "prompt_ok"),
    ("events_with_valid_outcome", "outcome_ok"),
    ("eligible_events", "eligible"),
)


def _cell_tables(
    cmp: Comparator,
    gid: str,
    title: str,
    csv_path: Path,
    scan: Mapping[str, Any],
    hist: Mapping[str, Any],
    scope: str,
    scope_column: str,
) -> None:
    """Compare one supervisor cell table column family by column family."""
    rows = _read_csv(csv_path)
    fam = {
        "counts": f"{gid}.counts",
        "students": f"{gid}.students",
        "prompts": f"{gid}.prompts",
        "canonical": f"{gid}.canonical_items",
        "canonical_db": f"{gid}.canonical_items_vs_db",
        "content": f"{gid}.content_keys",
    }
    cmp.define(
        fam["counts"],
        f"{title}: raw records, raw tokens, unique events, identifiable direction, authentic "
        "prompt, valid outcome, eligible events per cell",
        "streamed the raw files; one cell per (track, modality, scope value); outcome checked "
        "structurally only (train-split students: well-formedness)",
    )
    cmp.define(
        fam["students"],
        f"{title}: unique students and eligible students per cell",
        "distinct raw user ids per cell, mapped through the frozen split",
    )
    cmp.define(
        fam["prompts"],
        f"{title}: unique prompt texts and eligible unique prompts per cell",
        "distinct NFC/whitespace-folded prompt texts among events with a prompt",
    )
    cmp.define(
        fam["canonical"],
        f"{title}: unique and eligible canonical items per cell",
        "OWN DEFINITION reverse-engineered from the data (phase 1): canonical item = distinct "
        "(normalised prompt, token word sequence, format); for listen (no prompt, historical "
        "hash is NULL) the supervisor figure equals distinct word sequences",
    )
    cmp.define(
        fam["canonical_db"],
        f"{title}: unique and eligible canonical items per cell vs the historical database",
        "read-only SQL: distinct source_item_map.item_hash joined to the raw event by native id "
        "(event_id decoded), per cell; reverse cells only (listen events have a NULL hash)",
    )
    cmp.define(
        fam["content"],
        f"{title}: unique content keys per cell (definition not documented)",
        "OWN DEFINITION reverse-engineered from the data (phase 1): content key = distinct "
        "(normalised prompt, token word sequence), format-independent, events with a prompt",
    )
    for row in rows:
        track = row["track"]
        if "exercise_modality" in row:
            mod = row["exercise_modality"]
            ckey = f"{mod}|{scope}|{row[scope_column]}"
            hkey = f"{mod}|{scope}|{row[scope_column]}"
        else:
            mod = "listen" if row["direction_id"].startswith("audio_") else "reverse"
            ckey = f"{mod}|dir|"
            hkey = ckey
        label = f"{track}|{mod}|{row.get(scope_column, 'direction')}"
        mine = scan["tracks"][track]["cells"].get(ckey)
        if mine is None:
            cmp.add(fam["counts"], label + "|cell_exists", "yes", "no")
            continue
        for col, fld in _CELL_COLUMNS:
            cmp.add(fam["counts"], f"{label}|{col}", row[col], mine[fld])
        cmp.add(
            fam["students"], f"{label}|unique_students", row["unique_students"], mine["students"]
        )
        cmp.add(
            fam["students"],
            f"{label}|eligible_students",
            row["eligible_students"],
            mine["e_students"],
        )
        cmp.add(
            fam["prompts"],
            f"{label}|unique_prompt_texts",
            row["unique_prompt_texts"],
            mine["prompts"],
        )
        cmp.add(
            fam["prompts"],
            f"{label}|eligible_unique_prompts",
            row["eligible_unique_prompts"],
            mine["e_prompts"],
        )
        cmp.add(
            fam["canonical"],
            f"{label}|unique_canonical_items",
            row["unique_canonical_items"],
            mine["word_seqs"] if mod == "listen" else mine["canon"],
        )
        cmp.add(
            fam["canonical"],
            f"{label}|eligible_canonical_items",
            row["eligible_canonical_items"],
            mine["e_canon"],
        )
        if mod != "listen":
            cmp.add(
                fam["canonical_db"],
                f"{label}|unique_canonical_items",
                row["unique_canonical_items"],
                _hash_cell(hist, track, hkey, False),
            )
            cmp.add(
                fam["canonical_db"],
                f"{label}|eligible_canonical_items",
                row["eligible_canonical_items"],
                _hash_cell(hist, track, hkey, True),
            )
        if row["unique_content_keys"] != "not_available":
            cmp.add(
                fam["content"],
                f"{label}|unique_content_keys",
                row["unique_content_keys"],
                mine["content"],
            )


def build_comparisons(a5: Path = A5_DIR, sup: Path = SUPERVISOR_DIR) -> Comparator:
    """Run every comparison M01 - M15 from the scan files and the supervisor outputs."""
    scan = _load_json(a5 / "a5_scan_slam.json")
    sums = _load_json(a5 / "a5_scan_checksums.json")
    staple = _load_json(a5 / "a5_scan_staple.json")
    hist = _load_json(a5 / "a5_scan_history.json")
    mut = _load_json(a5 / "a5_scan_mutation.json")
    summary = _load_json(sup / "analysis" / "slam_census_summary.json")
    cmp = Comparator()
    tracks: Mapping[str, Any] = scan["tracks"]
    split_rows: Mapping[str, list[Any]] = scan["split_rows"]

    _m01(cmp, sums, scan, sup)
    _m02(cmp, tracks, summary, scan)
    _m03_m04_m05(cmp, tracks, summary, sup, split_rows)
    _m06(cmp, tracks, summary, sup)
    for gid, title, fname, scope, column in (
        (
            "M07.part",
            "direction x track x modality x official partition",
            "direction_track_modality_split.csv",
            "part",
            "original_split",
        ),
        (
            "M07.proj",
            "direction x track x modality x project split",
            "direction_track_modality_project_split.csv",
            "proj",
            "project_split",
        ),
        ("M07.dir", "direction census", "direction_census.csv", "dir", "direction_id"),
    ):
        _cell_tables(cmp, gid, title, sup / "slam" / fname, scan, hist, scope, column)
    _m07_summary(cmp, tracks, summary, hist)
    _m08(cmp, tracks, summary, sup)
    _m09_m10(cmp, tracks, sup, split_rows)
    _m11(cmp, tracks, split_rows, sup)
    flags = {
        t: int(i["informational_lexicon_direction_flags_all_false_positives"])
        for t, i in summary["per_track"].items()
    }
    _m12(cmp, tracks, sup, flags)
    _m13(cmp, staple, sup)
    _m14(cmp, tracks, hist, summary)
    _m15(cmp, mut, summary)
    return cmp


def _m01(cmp: Comparator, sums: Mapping[str, Any], scan: Mapping[str, Any], sup: Path) -> None:
    reported = _load_json(sup / "audit" / "input_checksums.json")["files"]
    manifest = _load_json(ROOT / "data" / "interim" / "slam" / "manifest.json")
    g = "M01.checksums_vs_input_checksums"
    cmp.define(
        g,
        "sha256 and size of every SLAM raw file and datasets/CHANGELOG.md vs "
        "audit/input_checksums.json",
        "streamed sha256 (hashlib) of each file; size from the file system",
    )
    for rel, mine in sums["files"].items():
        rep = reported.get(rel)
        cmp.add(g, f"{rel}|sha256", rep["sha256"] if rep else "absent", mine["sha256"])
        cmp.add(g, f"{rel}|size", rep["size_bytes"] if rep else "absent", mine["size_bytes"])
    listed = sorted(p for p in reported if ".slam." in p)
    present = sorted(sums["files"])
    cmp.add(
        g,
        "slam_file_set",
        ";".join(listed),
        ";".join(p for p in present if ".slam." in p),
    )
    g2 = "M01.checksums_vs_interim_manifest"
    cmp.define(
        g2,
        "sha256 of instance and key files vs data/interim/slam/manifest.json (independent "
        "historical record of the same files); parsed line counts",
        "same streamed sha256; manifest partitions[*].sha256 / key_sha256 / lines / blocks",
    )
    for track, tinfo in manifest["tracks"].items():
        for part, pinfo in tinfo["partitions"].items():
            inst = f"datasets/{pinfo['file']}"
            cmp.add(g2, f"{inst}|sha256", pinfo["sha256"], sums["files"][inst]["sha256"])
            cmp.add(
                g2, f"{track}.{part}|lines", pinfo["lines"], scan["line_counts"][f"{track}.{part}"]
            )
            cmp.add(g2, f"{track}.{part}|blocks", pinfo["blocks"], tracks_blocks(scan, track, part))
            if pinfo.get("key_file"):
                key = f"datasets/{pinfo['key_file']}"
                cmp.add(g2, f"{key}|sha256", pinfo["key_sha256"], sums["files"][key]["sha256"])


def tracks_blocks(scan: Mapping[str, Any], track: str, part: str) -> int:
    """Blocks of one (track, partition) from the scan JSON."""
    return int(scan["tracks"][track]["blocks_by_part"].get(part, 0))


def _m02(
    cmp: Comparator, tracks: Mapping[str, Any], summary: Mapping[str, Any], scan: Mapping[str, Any]
) -> None:
    facts = {(f["track"], f["partition"]): f for f in summary["file_facts"]}
    gb, gt = "M02.blocks", "M02.token_lines"
    cmp.define(gb, "raw blocks per (track, partition)", "streamed blank-line separated blocks")
    cmp.define(gt, "raw token lines per (track, partition)", "streamed non-comment lines")
    for (track, part), fact in sorted(facts.items()):
        mine_b = tracks[track]["blocks_by_part"].get(part)
        mine_t = tracks[track]["tokens_by_part"].get(part)
        if fact["present"]:
            cmp.add(
                gb, f"{track}.{part}", fact["blocks"], mine_b if mine_b is not None else "absent"
            )
            cmp.add(
                gt,
                f"{track}.{part}",
                fact["token_lines"],
                mine_t if mine_t is not None else "absent",
            )
        else:
            cmp.add(
                gb, f"{track}.{part}|present", "absent", "absent" if mine_b is None else "present"
            )
    g = "M02.track_totals"
    cmp.define(g, "per-track raw blocks and token lines (summary.per_track)", "sum over partitions")
    for track, info in summary["per_track"].items():
        cmp.add(
            g,
            f"{track}|raw_blocks",
            info["raw_blocks"],
            sum(tracks[track]["blocks_by_part"].values()),
        )
        cmp.add(
            g,
            f"{track}|raw_token_lines",
            info["raw_token_lines"],
            sum(tracks[track]["tokens_by_part"].values()),
        )
    g = "M02.key_alignment"
    cmp.define(
        g,
        "key file lines consumed / unused / misaligned (dev, test)",
        "read each .key line in step with the token lines; id mismatch counted; remainder counted",
    )
    for name, info in summary["key_file_alignment"].items():
        track, part = name.split(".")
        cmp.add(
            g, f"{name}|consumed", info["key_lines_consumed"], tracks[track]["key_consumed"][part]
        )
        cmp.add(g, f"{name}|unused", info["key_lines_unused"], tracks[track]["key_unused"][part])
        cmp.add(
            g,
            f"{name}|misaligned",
            info["misaligned"],
            tracks[track]["key_misaligned"].get(part, 0),
        )
    g = "M02.parser_anomalies"
    cmp.define(
        g,
        "parser anomalies (summary.parser_anomalies is empty)",
        "own strict streaming parser: header key set, column counts, token id shape, stray lines",
    )
    mine_anoms: dict[str, int] = {}
    for track, t in tracks.items():
        for k, v in t["anomalies"].items():
            if k.startswith("missing_file_"):
                continue
            mine_anoms[f"{track}:{k}"] = v
    cmp.add(
        g, "total_anomalies", sum(summary["parser_anomalies"].values()), sum(mine_anoms.values())
    )
    for k, v in mine_anoms.items():
        cmp.note(g, k, v)
    cmp.note(g, "line_counts", json.dumps(scan["line_counts"]))


def _m03_m04_m05(
    cmp: Comparator,
    tracks: Mapping[str, Any],
    summary: Mapping[str, Any],
    sup: Path,
    split_rows: Mapping[str, list[Any]],
) -> None:
    g = "M03.students_per_track"
    cmp.define(g, "distinct students per track", "distinct raw user ids over all partitions")
    for track, info in summary["per_track"].items():
        cmp.add(g, f"{track}|unique_students", info["unique_students"], tracks[track]["n_students"])
        cmp.add(
            g,
            f"{track}|eligible_students",
            info["eligible_students"],
            sum(1 for s in tracks[track]["students"] if s["n_elig"] > 0),
        )
    g = "M03.students_per_split"
    cmp.define(
        g,
        "distinct (eligible) students per track x project split",
        "raw user -> student_ref_of(student_id(track, user)) -> split-v1.csv",
    )
    for track, info in summary["per_track"].items():
        mine: Counter[str] = Counter(
            s["split"] for s in tracks[track]["students"] if s["n_elig"] > 0
        )
        for split in SPLITS:
            cmp.add(
                g,
                f"{track}|{split}",
                info["eligible_students_by_project_split"].get(split, 0),
                mine.get(split, 0),
            )
        csv_count: Counter[str] = Counter(
            v[1] for k, v in split_rows.items() if k.startswith(f"{track}|")
        )
        for split in SPLITS:
            cmp.add(
                g, f"{track}|{split}|vs_split_csv_rows", csv_count.get(split, 0), mine.get(split, 0)
            )
    g = "M03.partition_presence_vs_docs"
    cmp.define(
        g,
        "students present in which official partitions vs the figures in "
        "docs/slam-processing.md section 4 (historical record, not a supervisor output)",
        "set of partitions in which each raw user id occurs",
    )
    documented = {
        "en_es": {"train+dev+test": 2592, "train+test": 1},
        "es_en": {"dev+test": 2639, "dev": 1, "test": 2},
        "fr_en": {"train+dev+test": 1201},
    }
    for track, expected in documented.items():
        order = {"train": 0, "dev": 1, "test": 2}
        pattern: Counter[str] = Counter(
            "+".join(sorted(s["partitions"], key=lambda p: order[p]))
            for s in tracks[track]["students"]
        )
        for key, n in expected.items():
            cmp.add(g, f"{track}|{key}", n, pattern.get(key, 0))
    g = "M04.events_by_format"
    cmp.define(g, "non-duplicate events per track x format", "native-id de-duplication, first kept")
    for track, info in summary["per_track"].items():
        for fmt in ("listen", "reverse_tap", "reverse_translate"):
            cmp.add(
                g,
                f"{track}|{fmt}",
                info["events_by_format"][fmt],
                tracks[track]["fmt_nondup"].get(fmt, 0),
            )
    g = "M04.duplicates"
    cmp.define(g, "duplicate native ids and unique events per track", "set of (track, native id)")
    for track, info in summary["per_track"].items():
        cmp.add(
            g, f"{track}|duplicate_events", info["duplicate_events"], tracks[track]["dup_events"]
        )
        cmp.add(
            g,
            f"{track}|unique_events",
            info["unique_events"],
            sum(tracks[track]["fmt_nondup"].values()),
        )
    g = "M04.signature_repeats"
    cmp.define(
        g,
        "identical-record-signature repeats per track",
        "set of blake2b(user, days text, format, client, session, time text, words) per track",
    )
    for track, info in summary["per_track"].items():
        cmp.add(
            g,
            f"{track}|identical_record_signature_repeats",
            info["identical_record_signature_repeats"],
            tracks[track]["sig_repeats"],
        )
    g = "M05.prompt_presence"
    cmp.define(
        g,
        "events with a '# prompt:' line per track x format (provenance table)",
        "prompt line seen before the header of the block, non-empty after strip",
    )
    prov = _read_csv(sup / "slam" / "prompt_provenance_by_direction.csv")
    for row in prov:
        if row["provenance_state"] not in ("observed_original", "missing"):
            continue
        track, mod = row["track"], row["exercise_modality"]
        t = tracks[track]
        with_p = t["prompt_presence"].get(f"{mod}|with", 0)
        without = t["prompt_presence"].get(f"{mod}|without", 0)
        mine = with_p if row["provenance_state"] == "observed_original" else without
        cmp.add(g, f"{track}|{mod}|{row['provenance_state']}", row["unique_events"], mine)
    for track, t in tracks.items():
        cmp.note(
            g, f"{track}|empty_prompt_text_anomalies", t["anomalies"].get("empty_prompt_text", 0)
        )
        cmp.note(g, f"{track}|repeated_prompt_line", t["anomalies"].get("repeated_prompt_line", 0))
    g = "M05.prompt_provenance_distinct"
    cmp.define(
        g,
        "unique prompt texts per (direction, modality) cell in prompt_provenance_by_direction.csv",
        "distinct normalised prompt texts among events of the modality (all partitions)",
    )
    for row in prov:
        if row["provenance_state"] != "observed_original":
            continue
        cell = tracks[row["track"]]["cells"][f"{row['exercise_modality']}|all|"]
        cmp.add(
            g,
            f"{row['track']}|{row['exercise_modality']}",
            row["unique_prompt_texts_in_cell"],
            cell["prompts"],
        )


def _m06(cmp: Comparator, tracks: Mapping[str, Any], summary: Mapping[str, Any], sup: Path) -> None:
    g = "M06.distinct_prompts_overall"
    cmp.define(
        g,
        "distinct prompt texts overall (summary.distinct_prompt_texts)",
        "union over tracks of NFC/whitespace-normalised prompt texts; alternatives as info",
    )
    norm_sets = {t: set(tracks[t]["norm_prompts"]) for t in tracks}
    union_text = set().union(*norm_sets.values())
    cmp.add(g, "distinct_prompt_texts", summary["distinct_prompt_texts"], len(union_text))
    pair_keys = {(txt, direction_of(t)[0]) for t in tracks for txt in norm_sets[t]}
    cmp.note(g, "union_text", len(union_text))
    cmp.note(g, "union_text_plus_prompt_language", len(pair_keys))
    cmp.note(g, "sum_of_tracks", sum(len(v) for v in norm_sets.values()))
    cmp.note(g, "en_prompts_shared_es_en_fr_en", len(norm_sets["es_en"] & norm_sets["fr_en"]))
    g = "M06.distinct_prompts_per_track"
    cmp.define(
        g,
        "distinct prompt texts per track / prompt-only keys per direction (eligible)",
        "per track: distinct normalised prompt texts; keys: sha256(norm + 0x1f + language)",
    )
    census = {r["direction_id"]: r for r in _read_csv(sup / "slam" / "direction_census.csv")}
    dedup = {r["track"]: r for r in _read_csv(sup / "slam" / "prompt_deduplication_audit.csv")}
    for track, info in summary["per_track"].items():
        t = tracks[track]
        lang = direction_of(track)[0]
        keys = {prompt_key(t["norm_prompts"][pid], lang) for pid in t["elig_prompt_pids"]}
        did = direction_id(track, "reverse_tap")
        cmp.add(
            g,
            f"{track}|eligible_unique_prompt_keys(summary)",
            info["eligible_unique_prompt_keys"],
            len(keys),
        )
        cmp.add(
            g,
            f"{track}|unique_prompt_texts(direction_census)",
            census[did]["unique_prompt_texts"],
            t["norm_prompt_texts"],
        )
        cmp.add(
            g,
            f"{track}|eligible_unique_prompts(direction_census)",
            census[did]["eligible_unique_prompts"],
            len(keys),
        )
        cmp.add(
            g,
            f"{track}|unique_prompt_keys(dedup_audit)",
            dedup[track]["unique_prompt_keys"],
            len(keys),
        )
        cmp.note(g, f"{track}|raw_prompt_texts", t["raw_prompt_texts"])
    g = "M06.prompt_dedup_audit"
    cmp.define(
        g,
        "prompt_deduplication_audit.csv relations between prompt keys and item keys",
        "own item key = ids.item_key_of (track, format, tokens; prompt NOT part); eligible events",
    )
    for track in tracks:
        d = tracks[track]["dedup"]
        row = dedup[track]
        pairs = (
            ("eligible_events", sum(tracks[track]["elig_fmt"].values())),
            ("unique_prompt_keys", d["prompt_keys"]),
            ("eligible_item_keys", d["item_keys"]),
            ("prompt_keys_with_more_than_one_item", d["keys_multi_item"]),
            ("prompt_keys_with_more_than_one_modality", d["keys_multi_modality"]),
            ("events_in_prompt_keys_with_more_than_one_item", d["events_in_multi_item_keys"]),
            ("items_per_prompt_key_max", d["items_per_key_max"]),
            ("items_per_prompt_key_median", d["items_per_key_median"]),
            ("events_per_prompt_key_median", d["events_per_key_median"]),
            ("events_per_prompt_key_p90", d["events_per_key_p90"]),
            ("events_per_prompt_key_max", d["events_per_key_max"]),
            (
                "eligible_events_whose_prompt_differs_from_item_modal_prompt",
                d["events_differing_from_modal_prompt"],
            ),
            ("items_with_more_than_one_prompt_variant", d["items_multi_variant"]),
        )
        for col, mine in pairs:
            cmp.add(g, f"{track}|{col}", row[col], mine)
    cmp.groups[g].not_recomputed = "prompt_keys_with_more_than_one_reference: reference undefined"


def _m07_summary(
    cmp: Comparator, tracks: Mapping[str, Any], summary: Mapping[str, Any], hist: Mapping[str, Any]
) -> None:
    g = "M07.eligible_per_track"
    cmp.define(
        g,
        "eligible events, eligible students, by project split, by official partition, content "
        "keys, canonical hashes (summary.per_track)",
        "eligibility computed event by event as defined in the task",
    )
    for track, info in summary["per_track"].items():
        t = tracks[track]
        cmp.add(g, f"{track}|eligible_events", info["eligible_events"], sum(t["elig_fmt"].values()))
        for part, n in info["eligible_events_by_official_partition"].items():
            cmp.add(g, f"{track}|official_partition|{part}", n, t["elig_part"].get(part, 0))
        for split, n in info["eligible_events_by_project_split"].items():
            cmp.add(g, f"{track}|project_split|{split}", n, t["elig_proj"].get(split, 0))
        cmp.add(
            g,
            f"{track}|eligible_classifiable_canonical_hashes",
            info["eligible_classifiable_canonical_hashes"],
            _hash_cell(hist, track, "reverse|dir|", True),
        )
        cmp.add(
            g,
            f"{track}|eligible_content_keys",
            info["eligible_content_keys"],
            t["cells"]["reverse|dir|"]["content"],
        )
        cmp.add(
            g,
            f"{track}|outcome_policy|wellformed_checked",
            info["outcome_policy_events"]["wellformed_checked"],
            t["outcome_policy"].get("wellformed_checked", 0),
        )
        cmp.add(
            g,
            f"{track}|outcome_policy|structural_only",
            info["outcome_policy_events"]["structural_only"],
            t["outcome_policy"].get("structural_only", 0),
        )
        cmp.add(
            g,
            f"{track}|outcome_structurally_invalid",
            info["outcome_structurally_invalid"],
            sum(f["reasons"].get("invalid_outcome", 0) for f in t["funnel"].values()),
        )
        cmp.add(
            g,
            f"{track}|chronology_violations",
            info["chronology_violations"],
            t["chrono_decreases_all"],
        )
        cmp.add(
            g,
            f"{track}|students_without_split",
            info["students_without_split"],
            sum(1 for s in t["students"] if s["split"] is None),
        )
    cmp.add(
        g,
        "distinct_item_keys(summary, all tracks, all formats)",
        summary["distinct_item_keys"],
        sum(tracks[t]["all_items"] for t in tracks),
    )
    cmp.note(
        g,
        "own_item_key_count_eligible_per_track",
        json.dumps({t: tracks[t]["elig_items"] for t in tracks}),
    )


def _m08(cmp: Comparator, tracks: Mapping[str, Any], summary: Mapping[str, Any], sup: Path) -> None:
    g = "M08.funnel"
    cmp.define(
        g,
        "sequential eligibility funnel per direction: events remaining / lost / share per stage",
        "stages: raw, identity (non-duplicate), direction, prompt, modality, chronology, "
        "outcome, final (student maps to split)",
    )
    stage_names = (
        "total_raw_records",
        "passed_event_identity",
        "passed_direction",
        "passed_authentic_prompt",
        "passed_modality",
        "passed_chronology",
        "passed_outcome_identity",
        "final_eligible_events",
    )
    for row in _read_csv(sup / "slam" / "eligibility_funnel.csv"):
        track = row["track"]
        f = tracks[track]["funnel"][row["direction_id"]]["stages"]
        order = int(row["stage_order"])
        assert row["stage"] == stage_names[order]
        key = f"{row['direction_id']}|{row['stage']}"
        cmp.add(g, key + "|events_remaining", row["events_remaining"], f[order])
        lost = 0 if order == 0 else f[order - 1] - f[order]
        cmp.add(g, key + "|events_lost_at_stage", row["events_lost_at_stage"], lost)
        cmp.add(
            g, key + "|share_of_raw_records", row["share_of_raw_records"], f[order] / f[0], tol=5e-7
        )
    g = "M08.exclusion_reasons"
    cmp.define(
        g,
        "non-exclusive exclusion reason counts per direction",
        "each reason evaluated independently per event (duplicate, direction, prompt, modality, "
        "chronology, outcome, student identity)",
    )
    g2 = "M08.exclusion_reasons_constant"
    cmp.define(
        g2,
        "exclusion reasons constant by construction (unverified_prompt, generated_translation)",
        "NOT recomputed: no machine-generated or unverified prompt source exists in the SLAM "
        "files (prompts are raw '# prompt:' lines); the two reasons are definitional zeros",
    )
    cmp.groups[g2].not_recomputed = "definitional zeros; no event-level evidence to recompute"
    for row in _read_csv(sup / "slam" / "exclusion_reasons.csv"):
        track = row["track"]
        f = tracks[track]["funnel"][row["direction_id"]]
        reason = row["reason"]
        if reason in ("unverified_prompt", "generated_translation"):
            cmp.note(g2, f"{row['direction_id']}|{reason}", row["events_with_reason"])
            continue
        mine = 0 if reason == "unknown_direction" else f["reasons"].get(reason, 0)
        cmp.add(g, f"{row['direction_id']}|{reason}|events", row["events_with_reason"], mine)
        cmp.add(
            g,
            f"{row['direction_id']}|{reason}|share",
            row["share_of_raw_records"],
            mine / f["stages"][0],
            tol=5e-7,
        )


def _students_of(tracks: Mapping[str, Any], track: str, split: str) -> list[Mapping[str, Any]]:
    rows = [s for s in tracks[track]["students"] if s["n_elig"] > 0]
    return rows if split == "all" else [s for s in rows if s["split"] == split]


_METRIC_VALUES: dict[str, Any] = {
    "eligible_events_per_student": lambda s: float(s["n_elig"]),
    "observed_days_per_student": lambda s: float(s["days_elig"]),
    "elapsed_history_days": lambda s: s["last"] - s["first"],
    "unique_prompts_per_student": lambda s: float(s["n_prompts"]),
    "all_unique_events_per_student": lambda s: float(s["n_nondup"]),
    "first_eligible_relative_day": lambda s: s["first"],
    "last_eligible_relative_day": lambda s: s["last"],
}


def _m09_m10(
    cmp: Comparator,
    tracks: Mapping[str, Any],
    sup: Path,
    split_rows: Mapping[str, list[Any]],
) -> None:
    ga, gs = "M09.distributions_all", "M09.distributions_by_split"
    cmp.define(
        ga,
        "student history distributions (n, min, p25, median, p75, p90, max, mean), scope all: "
        "eligible events, observed days, elapsed history, unique prompts per student "
        "(+ all unique events, first and last eligible day)",
        "per-student values from the raw stream; linear-interpolation percentiles",
    )
    cmp.define(
        gs, "same distributions for the train / validation / test project splits", "as above"
    )
    for row in _read_csv(sup / "longitudinal" / "history_distributions.csv"):
        track, split, metric = row["track"], row["project_split"], row["metric"]
        values = [_METRIC_VALUES[metric](s) for s in _students_of(tracks, track, split)]
        mine = describe(values)
        gid = ga if split == "all" else gs
        for stat in STAT_FIELDS:
            cmp.add(gid, f"{track}|{split}|{metric}|{stat}", row[stat], mine[stat], tol=1e-9)
    gm_all, gm_split = "M09.min_history_scenarios_all", "M09.min_history_scenarios_by_split"
    cmp.define(
        gm_all,
        "minimum-history scenarios (students/events retained), scope all",
        "students with >= 1 eligible event; retained = eligible events >= N, or observed "
        "distinct floor(days) >= N",
    )
    cmp.define(gm_split, "same scenarios for train / validation / test", "as above")
    for row in _read_csv(sup / "longitudinal" / "minimum_history_scenarios.csv"):
        track, split, scen = row["track"], row["project_split"], row["scenario"]
        studs = _students_of(tracks, track, split)
        kind, _, thr = scen.partition(">=")
        n = int(thr)
        field_name = "n_elig" if kind == "min_events" else "days_elig"
        kept = [s for s in studs if s[field_name] >= n]
        gid = gm_all if split == "all" else gm_split
        total_e = sum(s["n_elig"] for s in studs)
        kept_e = sum(s["n_elig"] for s in kept)
        key = f"{track}|{split}|{scen}"
        cmp.add(gid, key + "|students_before", row["students_before"], len(studs))
        cmp.add(gid, key + "|students_retained", row["students_retained"], len(kept))
        cmp.add(gid, key + "|events_before", row["events_before"], total_e)
        cmp.add(gid, key + "|events_retained", row["events_retained"], kept_e)
        cmp.add(
            gid,
            key + "|student_retention_pct",
            row["student_retention_pct"],
            100.0 * len(kept) / len(studs),
            tol=6e-4,
        )
        cmp.add(
            gid,
            key + "|event_retention_pct",
            row["event_retention_pct"],
            100.0 * kept_e / total_e,
            tol=6e-4,
        )
    g = "M09.student_history_summary"
    cmp.define(
        g,
        "per-student history table (6448 rows x 9 columns)",
        "recomputed per student from the raw stream; compared row by row on (track, student_ref)",
    )
    rows = _read_csv(sup / "longitudinal" / "student_history_summary.csv")
    mine_idx = {(t, s["ref"]): s for t in tracks for s in tracks[t]["students"]}
    cmp.add(g, "row_count", len(rows), len(mine_idx))
    cmp.add(g, "row_set", len({(r["track"], r["student_ref"]) for r in rows}), len(mine_idx))
    for r in rows:
        s = mine_idx.get((r["track"], r["student_ref"]))
        if s is None:
            cmp.add(g, f"{r['track']}|{r['student_ref']}|exists", "yes", "no")
            continue
        key = f"{r['track']}|{r['student_ref']}"
        hc = split_rows[f"{r['track']}|{r['student_ref']}"][2]
        cmp.add(g, key + "|project_split", r["project_split"], s["split"])
        cmp.add(g, key + "|history_complete", r["history_complete"], hc)
        cmp.add(g, key + "|all_unique_events", r["all_unique_events"], s["n_nondup"])
        cmp.add(g, key + "|eligible_events", r["eligible_events"], s["n_elig"])
        cmp.add(g, key + "|observed_days_all_events", r["observed_days_all_events"], s["days_all"])
        cmp.add(g, key + "|observed_days_eligible", r["observed_days_eligible"], s["days_elig"])
        cmp.add(
            g,
            key + "|first_eligible_relative_day",
            r["first_eligible_relative_day"],
            s["first"],
            tol=1e-9,
        )
        cmp.add(
            g,
            key + "|last_eligible_relative_day",
            r["last_eligible_relative_day"],
            s["last"],
            tol=1e-9,
        )
        cmp.add(
            g,
            key + "|elapsed_history_days",
            r["elapsed_history_days"],
            s["last"] - s["first"],
            tol=1e-6,
        )
        cmp.add(g, key + "|unique_prompts_eligible", r["unique_prompts_eligible"], s["n_prompts"])
    # ---- M10 ----
    g = "M10.first_eligible_day_median"
    cmp.define(
        g,
        "median first eligible `days` per track (es_en expected mid-course)",
        "median (linear interpolation) of each student's first eligible days",
    )
    dist = {
        (r["track"], r["project_split"], r["metric"]): r
        for r in _read_csv(sup / "longitudinal" / "history_distributions.csv")
    }
    for track in tracks:
        firsts = sorted(s["first"] for s in _students_of(tracks, track, "all"))
        cmp.add(
            g,
            f"{track}|median_first_eligible_days",
            dist[(track, "all", "first_eligible_relative_day")]["median"],
            percentile(firsts, 0.5),
            tol=1e-9,
        )
        cmp.note(
            g,
            f"{track}|share_first_eligible_days_lt_1",
            sum(1 for v in firsts if v < 1) / len(firsts),
        )
    g = "M10.history_complete_flags"
    cmp.define(
        g,
        "history_complete flags per track (students true / false) in split-v1.csv vs the "
        "supervisor's student table and the interim manifest",
        "count of rows by flag in data/manifests/split-v1.csv",
    )
    sup_rows = _read_csv(sup / "longitudinal" / "student_history_summary.csv")
    manifest = _load_json(ROOT / "data" / "interim" / "slam" / "manifest.json")
    for track in tracks:
        mine_c: Counter[str] = Counter(
            v[2] for k, v in split_rows.items() if k.startswith(f"{track}|")
        )
        rep_c: Counter[str] = Counter(
            r["history_complete"] for r in sup_rows if r["track"] == track
        )
        cmp.add(g, f"{track}|true", rep_c.get("true", 0), mine_c.get("true", 0))
        cmp.add(g, f"{track}|false", rep_c.get("false", 0), mine_c.get("false", 0))
        cmp.add(
            g,
            f"{track}|track_flag_in_interim_manifest",
            str(manifest["tracks"][track]["history_complete"]).lower(),
            "true" if mine_c.get("false", 0) == 0 and mine_c.get("true", 0) > 0 else "false",
        )


def _m11(
    cmp: Comparator,
    tracks: Mapping[str, Any],
    split_rows: Mapping[str, list[Any]],
    sup: Path,
) -> None:
    rep = _load_json(sup / "longitudinal" / "split_integrity.json")
    g = "M11.split_integrity"
    cmp.define(
        g,
        "split integrity: students, groups, group/split consistency, n_exercises, chronology, "
        "duplicates, eligible events official partition x project split",
        "own recomputation of group_key = group_key_of(user_key(raw user)); row-by-row check "
        "against split-v1.csv",
    )
    all_students = [(t, s) for t in tracks for s in tracks[t]["students"]]
    csv_keys = set(split_rows)
    mine_keys = {f"{t}|{s['ref']}" for t, s in all_students}
    cmp.add(g, "students_in_census", rep["students_in_census"], len(all_students))
    cmp.add(g, "students_in_frozen_split", rep["students_in_frozen_split"], len(csv_keys))
    cmp.add(
        g,
        "census_students_missing_from_split_or_wrong_split",
        rep["census_students_missing_from_split_or_wrong_split"],
        len(mine_keys - csv_keys) + len(csv_keys - mine_keys),
    )
    group_splits: dict[str, set[str]] = {}
    group_tracks: dict[str, set[str]] = {}
    gk_mismatch = 0
    nex_mismatch = 0
    split_mismatch = 0
    for t, s in all_students:
        row = split_rows.get(f"{t}|{s['ref']}")
        if row is None:
            continue
        if row[0] != s["raw_group_key"]:
            gk_mismatch += 1
        if row[3] != s["n_blocks"]:
            nex_mismatch += 1
        if row[1] != s["split"]:
            split_mismatch += 1
        group_splits.setdefault(s["raw_group_key"], set()).add(row[1])
        group_tracks.setdefault(s["raw_group_key"], set()).add(t)
    cmp.add(g, "groups_total", rep["groups_total"], len(group_splits))
    cmp.add(
        g,
        "groups_spanning_multiple_tracks",
        rep["groups_spanning_multiple_tracks"],
        sum(1 for v in group_tracks.values() if len(v) > 1),
    )
    cmp.add(
        g,
        "groups_with_more_than_one_split",
        rep["groups_with_more_than_one_split"],
        sum(1 for v in group_splits.values() if len(v) > 1),
    )
    cmp.add(
        g,
        "split_n_exercises_mismatches_vs_census",
        rep["split_n_exercises_mismatches_vs_census"],
        nex_mismatch,
    )
    cmp.add(
        g,
        "chronology_violations",
        rep["chronology_violations"],
        sum(t["chrono_decreases_all"] for t in tracks.values()),
    )
    cmp.add(
        g,
        "duplicate_events_in_census",
        rep["duplicate_events_in_census"],
        sum(t["dup_events"] for t in tracks.values()),
    )
    cmp.add(
        g,
        "students_whose_events_fall_in_more_than_one_split",
        rep["students_whose_events_fall_in_more_than_one_split"],
        split_mismatch,
    )
    cmp.note(g, "own_group_key_recompute_mismatches_vs_csv", gk_mismatch)
    matrix: Counter[str] = Counter()
    for t in tracks.values():
        for k, v in t["elig_part_proj"].items():
            part, split = k.split("|")
            matrix[f"{part}|{split}"] += v
    for k, v in rep["eligible_events_official_partition_by_project_split"].items():
        cmp.add(g, f"eligible_events_official_partition_by_project_split|{k}", v, matrix.get(k, 0))


def _share(counts: Mapping[str, int], key: str) -> float:
    return counts[key] / max(1, sum(counts.values()))


def _m12(
    cmp: Comparator,
    tracks: Mapping[str, Any],
    sup: Path,
    summary_flags: Mapping[str, int],
) -> None:
    g1 = "M12.event_and_prompt_counts"
    g2 = "M12.direction_verdict"
    g3 = "M12.expected_language_share"
    cmp.define(g1, "events and events with prompt text per track x format", "streamed counts")
    cmp.define(
        g2,
        "direction verified (prompt language = second half of the track name, response language "
        "= first half) per track x format",
        "own function-word classifier (en/es/fr word lists written independently); verified if "
        ">= 99% of determined prompts / responses carry the expected language",
    )
    cmp.define(
        g3,
        "share of the expected language among determined texts (supervisor vs own classifier)",
        "compared with a 2 percentage-point tolerance because the two lexicons differ",
    )
    for row in _read_csv(sup / "provenance" / "language_evidence.csv"):
        track, fmt = row["track"], row["format"]
        t = tracks[track]
        cmp.add(g1, f"{track}|{fmt}|events", row["events"], t["fmt_nondup"].get(fmt, 0))
        cmp.add(
            g1,
            f"{track}|{fmt}|events_with_prompt_text",
            row["events_with_prompt_text"],
            t["prompt_presence"].get(f"{fmt}|with", 0),
        )
        p_lang, r_lang = direction_of(track)
        mine_p = {k: t["lang_prompt"].get(f"{fmt}|{k}", 0) for k in ("en", "es", "fr")}
        mine_r = {k: t["lang_response"].get(f"{fmt}|{k}", 0) for k in ("en", "es", "fr")}
        rep_r = {k: int(row[f"response_{k}"]) for k in ("en", "es", "fr")}
        rep_p = {k: int(row[f"prompt_{k}"]) for k in ("en", "es", "fr")}
        resp_ok = _share(mine_r, r_lang) >= 0.99
        prompt_ok = fmt == "listen" or _share(mine_p, p_lang) >= 0.99
        cmp.add(g2, f"{track}|{fmt}", row["direction_verified"], resp_ok and prompt_ok)
        cmp.add(
            g3,
            f"{track}|{fmt}|response_{r_lang}_share",
            _share(rep_r, r_lang),
            _share(mine_r, r_lang),
            tol=0.02,
        )
        if fmt != "listen":
            cmp.add(
                g3,
                f"{track}|{fmt}|prompt_{p_lang}_share",
                _share(rep_p, p_lang),
                _share(mine_p, p_lang),
                tol=0.02,
            )
        cmp.note(g3, f"{track}|{fmt}|own_prompt_counts", json.dumps(mine_p))
        cmp.note(g3, f"{track}|{fmt}|own_response_counts", json.dumps(mine_r))
        cmp.note(
            g3,
            f"{track}|{fmt}|own_undetermined_prompt",
            t["lang_prompt"].get(f"{fmt}|undetermined", 0),
        )
        cmp.note(
            g3,
            f"{track}|{fmt}|own_undetermined_response",
            t["lang_response"].get(f"{fmt}|undetermined", 0),
        )
    for track, t in tracks.items():
        cmp.note(g3, f"{track}|contradiction_counts", json.dumps(t["contradictions"]))
        cmp.note(
            g3,
            f"{track}|contradiction_examples",
            json.dumps(t["contradiction_examples"], ensure_ascii=False),
        )
    g4 = "M12.direction_contradictions"
    cmp.define(
        g4,
        "events the supervisor flagged as language-direction contradictions "
        "(informational_lexicon_direction_flags_all_false_positives): how many are consistent "
        "with the track direction under my own classifier",
        "own classifier on the flagged prompt text and response words; consistent = label equals "
        "the expected language or is undetermined",
    )
    detector = LangDetector(("en", "es", "fr"))
    consistent: Counter[str] = Counter()
    flagged: Counter[str] = Counter()
    path = sup / "provenance" / "direction_contradiction_events.csv"
    for row in _read_csv(path) if path.exists() else []:
        exp_p, _, exp_r = row["expected_direction"].partition(">")
        flagged[row["track"]] += 1
        plab = detector.label_text(row["prompt_text"])
        rlab = detector.label_words(row["response_words"].split())
        if plab in (exp_p, "undetermined") and rlab in (exp_r, "undetermined"):
            consistent[row["track"]] += 1
    for track in tracks:
        cmp.add(
            g4,
            f"{track}|flagged_events_that_are_false_positives",
            summary_flags[track],
            consistent.get(track, 0),
        )
        cmp.add(g4, f"{track}|flagged_event_rows", summary_flags[track], flagged.get(track, 0))


def _m13(cmp: Comparator, staple: Mapping[str, Any], sup: Path) -> None:
    summ = {
        (r["pair"], r["partition"]): r
        for r in _read_csv(sup / "staple" / "staple_direction_summary.csv")
    }
    ref = {
        (r["pair"], r["partition"]): r
        for r in _read_csv(sup / "staple" / "reference_availability.csv")
    }
    g1, g2, g3 = "M13.gold_counts", "M13.reference_availability", "M13.copies_and_inventory"
    cmp.define(
        g1,
        "STAPLE gold prompts, accepted-translation lines, distinct prompt ids, prompts with >= 1 "
        "translation per pair x partition (and ALL)",
        "own gold parser: blocks separated by blank lines, 'prompt_<id>|<text>' then "
        "'<translation>|<weight>' lines",
    )
    cmp.define(
        g2,
        "accepted translations per prompt distribution and prompts with 0 translations",
        "per-prompt counts of translation lines, linear-interpolation percentiles",
    )
    cmp.define(
        g3,
        "byte-identical copies across release directories and file inventory (sha256, size)",
        "streamed sha256 of every non-AppleDouble file in the release directories",
    )
    for pair, info in staple["pairs"].items():
        tot = dict.fromkeys(("prompts", "translation_lines", "distinct_ids", "with_translation"), 0)
        for part in ("train", "dev", "test"):
            p = info["partitions"][part]
            for k in tot:
                tot[k] += p[k]
            s, r = summ[(pair, part)], ref[(pair, part)]
            cmp.add(g1, f"{pair}|{part}|gold_prompts", s["gold_prompts"], p["prompts"])
            cmp.add(
                g1,
                f"{pair}|{part}|accepted_translation_count",
                s["accepted_translation_count"],
                p["translation_lines"],
            )
            cmp.add(
                g1,
                f"{pair}|{part}|canonical_exercises(distinct ids)",
                s["canonical_exercises"],
                p["distinct_ids"],
            )
            cmp.add(
                g1,
                f"{pair}|{part}|exercises_with_designated_reference(>=1 translation)",
                s["exercises_with_designated_reference"],
                p["with_translation"],
            )
            cmp.add(
                g2,
                f"{pair}|{part}|prompts_with_ge1_accepted",
                r["prompts_with_ge1_accepted"],
                p["with_translation"],
            )
            cmp.add(
                g2,
                f"{pair}|{part}|prompts_with_0_accepted",
                r["prompts_with_0_accepted"],
                p["prompts"] - p["with_translation"],
            )
            pp = p["per_prompt"]
            for stat in ("min", "p25", "median", "p75", "p90", "max", "mean"):
                cmp.add(
                    g2,
                    f"{pair}|{part}|accepted_per_prompt_{stat}",
                    r[f"accepted_per_prompt_{stat}"],
                    pp[stat],
                    tol=1e-3,
                )
            cmp.add(
                g1,
                f"{pair}|{part}|prompt_id_equals_md5(text)",
                r["prompt_id_not_md5_of_text"],
                p["prompts"] - p["md5_matches"],
            )
        s_all = summ[(pair, "ALL")]
        cmp.add(g1, f"{pair}|ALL|gold_prompts", s_all["gold_prompts"], tot["prompts"])
        cmp.add(
            g1,
            f"{pair}|ALL|accepted_translation_count",
            s_all["accepted_translation_count"],
            tot["translation_lines"],
        )
    for blind in staple["blind"]:
        key = f"{blind['pair']}|{blind['partition']}"
        row = summ[(blind["pair"], blind["partition"])]
        cmp.add(g1, f"{key}|blind_prompt_entries", row["blind_prompt_entries"], blind["prompts"])
        cmp.add(
            g1,
            f"{key}|blind_gold_same_order",
            row["blind_gold_same_order"],
            blind["ids_equal_gold_same_order"],
        )
    inventory = _read_csv(sup / "staple" / "staple_inventory.csv")
    mine_files: dict[str, tuple[str, int]] = {}
    for c in staple["copies"]:
        mine_files[f"datasets/{c['file']}"] = (c["sha256"], c["size"])
        if c.get("twin"):
            mine_files[f"datasets/{c['twin']}"] = (c["twin_sha256"], 0)
    for c in staple["canonical"]:
        mine_files[f"datasets/{c['file']}"] = (c["sha256"], c["size"])
    for row in inventory:
        rel = row["relative_path"]
        mine = mine_files.get(rel)
        if mine is None:
            cmp.note(g3, f"{rel}|not_hashed_by_a5", "")
            continue
        cmp.add(g3, f"{rel}|sha256", row["sha256"], mine[0])
        if mine[1]:
            cmp.add(g3, f"{rel}|size", row["file_size_bytes"], mine[1])
        if row["raw_or_derived"] == "duplicate_copy":
            twin = next((c for c in staple["copies"] if f"datasets/{c['file']}" == rel), None)
            cmp.add(
                g3,
                f"{rel}|duplicate_copy_byte_identical",
                "true",
                twin is not None and bool(twin.get("identical")),
            )
    cmp.add(
        g3,
        "all_copies_byte_identical(any non-identical?)",
        "true",
        all(
            c.get("identical", True)
            for c in staple["copies"]
            if not c["file"].endswith("README.txt")
        ),
    )
    # language checks
    g4 = "M13.languages"
    cmp.define(
        g4,
        "verified languages of prompts (English) and responses (hu/ja/ko/pt/vi; no es/fr)",
        "prompts and pt/hu/vi responses: own function-word lists; ja/ko responses: script test",
    )
    lang_rows = {
        (r["pair"], r["side"]): r
        for r in _read_csv(sup / "staple" / "language_evidence.csv")
        if r["pair"] != "ALL"
    }
    total_resp = 0
    es_fr = 0
    for pair, info in staple["pairs"].items():
        target = pair.split("_")[1]
        pl = info["prompt_labels"]
        det_p = sum(v for k, v in pl.items() if k != "undetermined")
        cmp.add(
            g4,
            f"{pair}|prompt_en_share_of_determined>=0.99",
            lang_rows[(pair, "prompt")]["verdict"],
            "confirmed" if pl.get("en", 0) / max(1, det_p) >= 0.99 else "rejected",
        )
        rl = info["response_labels"]
        n_resp = sum(rl.values())
        total_resp += n_resp
        es_fr += rl.get("es", 0) + rl.get("fr", 0)
        own_ok = rl.get(target, 0) / max(1, n_resp - rl.get("undetermined", 0)) >= 0.99
        if target in ("ja", "ko"):
            own_ok = (rl.get(target, 0) + rl.get("han_only", 0)) / max(
                1, n_resp - rl.get("undetermined", 0)
            ) >= 0.99
        cmp.add(
            g4,
            f"{pair}|response_{target}_verdict",
            lang_rows[(pair, "response")]["verdict"],
            "confirmed" if own_ok else "rejected",
        )
        cmp.add(g4, f"{pair}|response_line_count", lang_rows[(pair, "response")]["n_texts"], n_resp)
        cmp.add(
            g4,
            f"{pair}|response_es_or_fr_share_lt_1pct",
            "true",
            (rl.get("es", 0) + rl.get("fr", 0)) / max(1, n_resp) < 0.01,
        )
        cmp.note(g4, f"{pair}|own_response_labels", json.dumps(rl))
        cmp.note(g4, f"{pair}|own_prompt_labels", json.dumps(pl))
    cmp.add(
        g4, "ALL|no_pair_has_es_or_fr_response_language", "true", es_fr / max(1, total_resp) < 0.01
    )
    cmp.note(g4, "ALL|own_es_or_fr_response_lines", f"{es_fr} of {total_resp}")


def _m14(
    cmp: Comparator, tracks: Mapping[str, Any], hist: Mapping[str, Any], summary: Mapping[str, Any]
) -> None:
    rec = summary["reconciliation_with_historical_identity"]
    g = "M14.classifiable_events"
    cmp.define(
        g,
        "historical SLAM classifiable events per track x partition vs my non-listen events "
        "that have a prompt",
        "read-only SQL on source_item_map (dataset slam) vs own stream",
    )
    db = {(r[1], r[2], r[3]): r[4] for r in hist["events"] if r[0] == "slam"}
    for track, t in tracks.items():
        for part in ("train", "dev", "test"):
            if part not in t["blocks_by_part"]:
                continue
            mine = (
                t["cells"][f"reverse_tap|part|{part}"]["prompt_ok"]
                + t["cells"][f"reverse_translate|part|{part}"]["prompt_ok"]
            )
            cmp.add(
                g,
                f"{track}.{part}|db_classifiable_vs_own_reverse_with_prompt",
                db.get((track, part, "classifiable"), 0),
                mine,
            )
            listen = t["cells"][f"listen|part|{part}"]["records"]
            cmp.add(
                g,
                f"{track}.{part}|db_insufficient_evidence_vs_own_listen",
                db.get((track, part, "insufficient_evidence"), 0),
                listen,
            )
            cmp.add(
                g,
                f"{track}.{part}|supervisor_reconciliation_table_vs_db",
                rec["historical_event_counts"][f"{track}.{part}.classifiable"],
                db.get((track, part, "classifiable"), 0),
            )
    g = "M14.hashes"
    cmp.define(
        g,
        "distinct classifiable item hashes: SLAM 27,558, STAPLE en_pt 5,000, union 32,558",
        "SELECT COUNT(DISTINCT item_hash) over source_item_map (classifiable)",
    )
    cmp.add(
        g,
        "slam_distinct_classifiable_hashes",
        rec["historical_slam_classifiable_hashes"],
        hist["slam_distinct_classifiable_hashes"],
    )
    cmp.add(
        g,
        "slam_distinct_classifiable_hashes==27558",
        27558,
        hist["slam_distinct_classifiable_hashes"],
    )
    cmp.add(
        g,
        "staple_en_pt_distinct_classifiable_hashes",
        5000,
        hist["staple_en_pt_distinct_classifiable_hashes"],
    )
    cmp.add(g, "union_slam_plus_en_pt", 32558, hist["union_distinct_hashes"])
    for track, n in hist["slam_distinct_classifiable_hashes_by_track"]:
        cmp.add(
            g,
            f"{track}|distinct_classifiable_hashes",
            summary["per_track"][track]["eligible_classifiable_canonical_hashes"],
            n,
        )
    g = "M14.event_join"
    cmp.define(
        g,
        "every database SLAM event matches exactly one raw block and vice versa; "
        "mapping_status classifiable <=> reverse format, insufficient_evidence <=> listen",
        "decode event_id to the native exercise id and join on the raw stream",
    )
    for track, info in hist["join_checks"].items():
        cmp.add(g, f"{track}|db_rows_without_raw_block", 0, info["rows_not_in_scan"])
        cmp.add(g, f"{track}|raw_blocks_without_db_row", 0, info["scan_events_not_in_db"])
        wrong = sum(
            v
            for k, v in info["status_vs_format"].items()
            if (k.startswith("listen:") != k.endswith("insufficient_evidence"))
        )
        cmp.add(g, f"{track}|status_format_inconsistencies", 0, wrong)


def _m15(cmp: Comparator, mut: Mapping[str, Any], summary: Mapping[str, Any]) -> None:
    g = "M15.historical_file_snapshots"
    cmp.define(
        g,
        "size + mtime_ns of historical files now vs the snapshots the supervisor recorded in "
        "slam_census_summary.json (taken at audit time)",
        "os.stat",
    )
    snaps = summary["historical_file_snapshots"]
    for path, (size, mtime) in snaps.items():
        rel = Path(path).relative_to(ROOT).as_posix()
        mine = mut["files"].get(rel)
        if mine is None:
            cmp.add(g, f"{rel}|exists", "yes", "no")
            continue
        cmp.add(g, f"{rel}|size", size, mine["size"])
        cmp.add(g, f"{rel}|mtime_ns", mtime, mine["mtime_ns"])
    for rel, st in mut["files"].items():
        stamp = (
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st["mtime_ns"] / 1e9))
            if st
            else "absent"
        )
        cmp.note(g, rel, f"{json.dumps(st)} mtime_local={stamp}")
    for line in mut["git_status_short"]:
        cmp.note(g, "git_status_short", line)


# --------------------------------------------------------------------------------------------
# output writers
# --------------------------------------------------------------------------------------------


def _group_values(group: CompareGroup) -> tuple[str, str, str]:
    cells = group.cells
    if not cells:
        return "n/a", "n/a", "not_recomputed"
    if len(cells) <= 4:
        rep = "; ".join(f"{c.key}={c.reported}" for c in cells)
        mine = "; ".join(f"{c.key}={c.recomputed}" for c in cells)
    else:

        def total(values: list[str], first_key: str) -> str:
            try:
                return f"{len(values)} cells; sum={sum(float(v) for v in values):.10g}"
            except ValueError:
                return f"{len(values)} cells (non-numeric); first: {first_key}={values[0][:64]}"

        rep = total([c.reported for c in cells], cells[0].key)
        mine = total([c.recomputed for c in cells], cells[0].key)
    n_ok = sum(c.agree for c in cells)
    verdict = "yes" if n_ok == len(cells) else ("no" if n_ok == 0 else "partial")
    return rep, mine, verdict


def write_outputs(
    cmp: Comparator, a5: Path = A5_DIR, explanations: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Write a5_independent_recomputation.csv, a5_detail.csv and return counters."""
    explanations = explanations or {}
    main_rows: list[dict[str, str]] = []
    n_cells = n_agree = 0
    groups_agree = groups_partial = groups_no = 0
    for gid, group in cmp.groups.items():
        rep, mine, verdict = _group_values(group)
        n_ok = sum(c.agree for c in group.cells)
        n_cells += len(group.cells)
        n_agree += n_ok
        bad = [c for c in group.cells if not c.agree]
        auto = ""
        if bad:
            sample = "; ".join(
                f"{c.key}: reported {c.reported} vs recomputed {c.recomputed}" for c in bad[:4]
            )
            auto = f"{len(bad)} of {len(group.cells)} cells differ. e.g. {sample}"
        if group.not_recomputed:
            auto = (auto + " | " if auto else "") + f"not_recomputed: {group.not_recomputed}"
        explanation = explanations.get(gid, auto)
        if verdict == "yes" and not group.not_recomputed:
            explanation = explanations.get(gid, "")
        if verdict == "yes":
            groups_agree += 1
        elif verdict == "no":
            groups_no += 1
        else:
            groups_partial += 1
        main_rows.append(
            {
                "metric_id": gid,
                "description": group.description
                + (f" [{len(group.cells)} cells, {n_ok} agree]" if group.cells else ""),
                "primary_reported_value": rep,
                "independently_recomputed_value": mine,
                "agreement": verdict,
                "method": group.method,
                "discrepancy_explanation": explanation,
            }
        )
    columns = [
        "metric_id",
        "description",
        "primary_reported_value",
        "independently_recomputed_value",
        "agreement",
        "method",
        "discrepancy_explanation",
    ]
    with (a5 / "a5_independent_recomputation.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(main_rows)
    with (a5 / "a5_detail.csv").open("w", encoding="utf-8", newline="") as handle:
        detail = csv.writer(handle)
        detail.writerow(["metric_id", "key", "reported", "recomputed", "agree"])
        for gid, group in cmp.groups.items():
            big = len(group.cells) > 4000
            for c in group.cells:
                if big and c.agree:
                    continue
                detail.writerow([gid, c.key, c.reported, c.recomputed, "yes" if c.agree else "NO"])
            if big:
                detail.writerow(
                    [
                        gid,
                        "(agreeing cells omitted)",
                        len(group.cells),
                        sum(c.agree for c in group.cells),
                        "summary",
                    ]
                )
            for key, value in group.info:
                detail.writerow([gid, key, "", value, "info"])
    return {
        "groups": len(cmp.groups),
        "groups_agree": groups_agree,
        "groups_partial": groups_partial,
        "groups_disagree": groups_no,
        "cells": n_cells,
        "cells_agree": n_agree,
        "cells_disagree": n_cells - n_agree,
    }


def run_report(a5: Path = A5_DIR) -> dict[str, Any]:
    """Build every comparison and write the CSV outputs."""
    cmp = build_comparisons(a5)
    path = a5 / "a5_explanations.json"
    explanations: dict[str, str] = _load_json(path) if path.exists() else {}
    counters = write_outputs(cmp, a5, explanations)
    (a5 / "a5_counters.json").write_text(json.dumps(counters, indent=2), encoding="utf-8")
    return counters


# --------------------------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("scan", "staple", "checksums", "history", "mutation", "report")
    )
    parser.add_argument("--out-dir", type=Path, default=A5_DIR)
    args = parser.parse_args(argv)
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    if args.command == "scan":
        run_scan(out_dir / "a5_scan_slam.json")
    elif args.command == "staple":
        run_staple(out_dir / "a5_scan_staple.json")
    elif args.command == "checksums":
        run_checksums(out_dir / "a5_scan_checksums.json")
    elif args.command == "history":
        run_history(out_dir / "a5_scan_history.json")
    elif args.command == "mutation":
        run_mutation(out_dir / "a5_scan_mutation.json")
    else:
        print(json.dumps(run_report(out_dir), indent=2))
    print(f"[{args.command}] done in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
