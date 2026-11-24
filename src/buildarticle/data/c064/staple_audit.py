"""C0.6.4 / G0 - read-only inventory and audit of the STAPLE 2020 files stored locally.

Everything is computed by streaming the raw files; nothing is estimated, no network, no model.
Quantities that cannot be computed stay empty in the CSV files (never 0).

Definitions used in the output files (see also ``exercise_bank_report.md``):

* *canonical file*: among byte-identical files (same SHA-256) the copy kept for counting. The
  release directory that covers the most distinct (pair, partition, role) cells wins, then the
  shorter path, then the lexicographically smaller one.
* *exercise*: one prompt id. Its accepted translations (many lines) are counted separately.
* *designated reference*: the highest-weight accepted translation of an exercise (ties: first in
  file). Blind ``prompts`` files carry no reference.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import platform
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PARTITIONS = ("train", "dev", "test")
ROLES = ("gold", "blind_prompts", "baseline_pred")
DATASET = "STAPLE-2020"
WEIGHT_SUM_TOLERANCE = 1e-6
_FILE_RE = re.compile(
    r"^(?P<part>train|dev|test)\.(?P<pair>[a-z]{2}_[a-z]{2})\."
    r"(?:(?P<date>\d{4}-\d{2}-\d{2})\.(?P<kind>gold|prompts)|aws_baseline\.pred)\.txt$"
)
_DIR_DECLARED_SPLIT = {
    "staple-2020-train": "train",
    "staple-2020-dev-blind": "dev",
    "staple-2020-test-blind": "test",
}
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_FORMATS = {
    "gold": "text utf-8; blocks 'prompt_<id>|<prompt>' then '<accepted translation>|<weight>'",
    "blind_prompts": "text utf-8; one 'prompt_<id>|<prompt>' line per prompt",
    "baseline_pred": "text utf-8; blocks 'prompt_<id>|<prompt>' then one prediction line",
}

# ------------------------------------------------------------------------ language classifier

LATIN_LANGS = ("en", "pt", "es", "fr", "hu", "vi")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_FUNCTION_WORDS: dict[str, str] = {
    "en": (
        "the a an is are was were to of and in that it you i he she we they my your do does not "
        "for with on this have what at be can will would"
    ),
    "pt": (
        "o a os as um uma de do da dos das em no na que não é são está estou eu você vocês ele "
        "ela nós para com por mais mas se ao também muito isso isto tenho tu te pra mim meu "
        "minha seu sua nos lhe foi vai vou tem há pode poderia preciso quero aquele aquela este "
        "esta esse essa nosso nossa dele dela onde quando quem porque já ainda hoje ontem "
        "amanhã aqui lá sempre nunca como"
    ),
    "es": (
        "el la los las un una de del en que no es son está estoy yo tú usted ustedes él ella "
        "nosotros para con por más pero se al también muy eso esto tengo y como cuando donde "
        "quien porque ya aún hoy ayer mañana aquí allí siempre nunca"
    ),
    "fr": (
        "le la les un une des de du en que ne pas est sont je tu vous il elle nous ils pour "
        "avec par plus mais se au aussi très ça ce et qu j l d n c"
    ),
    "hu": (
        "a az egy és hogy nem van vagyok vagy ez ezt azt én te ő mi ti ők meg is de itt ott "
        "szeretnék nagyon kérem még csak el fel ki be nekem neked neki volt lesz szeretem tudok "
        "kell hol mikor milyen ön maga kérlek köszönöm igen mit miért hány nincs minden"
    ),
    "vi": (
        "tôi là của và không có bạn một những được anh em này cho với rất đã ở chị các trong"
    ),
}
_WORD_LANGS: dict[str, tuple[str, ...]] = {}
for _lang, _words in _FUNCTION_WORDS.items():
    for _word in _words.split():
        _WORD_LANGS[_word] = (*_WORD_LANGS.get(_word, ()), _lang)
_DIACRITIC_BONUS: dict[str, tuple[str, int]] = {}
for _ch in "ãõ":
    _DIACRITIC_BONUS[_ch] = ("pt", 2)
for _ch in "ñ¿¡":
    _DIACRITIC_BONUS[_ch] = ("es", 2)
for _ch in "èëùûœ":
    _DIACRITIC_BONUS[_ch] = ("fr", 2)
for _ch in "őű":
    _DIACRITIC_BONUS[_ch] = ("hu", 3)
for _ch in "öü":
    _DIACRITIC_BONUS[_ch] = ("hu", 2)
for _ch in "đơưă":
    _DIACRITIC_BONUS[_ch] = ("vi", 3)


def _vietnamese_extended(ch: str) -> bool:
    return 0x1EA0 <= ord(ch) <= 0x1EF9


def classify_text(text: str) -> str:
    """Return ko | ja | cjk_no_kana | en | pt | es | fr | hu | vi | undetermined.

    Script test first (Hangul, kana/han), then a curated function-word and diacritic score for
    the Latin-script languages; the label is the unique arg-max, ties and zero scores are
    ``undetermined``. This is evidence, not a language-identification model.
    """
    if not text.isascii():
        hangul = kana = han = letters = 0
        for ch in text:
            if not ch.isalpha():
                continue
            letters += 1
            o = ord(ch)
            if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
                hangul += 1
            elif 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF:
                kana += 1
            elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
                han += 1
        if letters == 0:
            return "undetermined"
        if hangul * 2 >= letters:
            return "ko"
        if kana > 0 and (kana + han) * 2 >= letters:
            return "ja"
        if han > 0 and han * 2 >= letters:
            return "cjk_no_kana"
    scores = dict.fromkeys(LATIN_LANGS, 0)
    for token in _WORD.findall(text.lower()):
        for lang in _WORD_LANGS.get(token, ()):
            scores[lang] += 1
    if not text.isascii():
        for ch in text.lower():
            bonus = _DIACRITIC_BONUS.get(ch)
            if bonus is not None:
                scores[bonus[0]] += bonus[1]
            elif _vietnamese_extended(ch):
                scores["vi"] += 3
    top = max(scores.values())
    if top == 0:
        return "undetermined"
    leaders = [lang for lang, score in scores.items() if score == top]
    return leaders[0] if len(leaders) == 1 else "undetermined"


# ---------------------------------------------------------------------------- file statistics


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class FileStats:
    """Streaming statistics of one raw file (gold, blind prompts or baseline predictions)."""

    role: str
    prompts: int = 0
    id_list: list[str] = field(default_factory=list)
    texts: set[str] = field(default_factory=set)
    duplicate_ids: int = 0
    duplicate_texts: int = 0
    id_matches_md5: int = 0
    malformed_header_lines: int = 0
    malformed_alternative_lines: int = 0
    alt_lines: int = 0
    prediction_lines: int = 0
    blocks_not_one_prediction: int = 0
    zero_alt_ids: set[str] = field(default_factory=set)
    ref_ids: set[str] = field(default_factory=set)
    alts_per_prompt: list[int] = field(default_factory=list)
    weight_sum_off: int = 0
    weight_sum_max_abs_error: float = 0.0
    nonpositive_weights: int = 0
    first_not_max: int = 0
    tie_top_weight: int = 0
    exact_duplicate_alt_lines: int = 0
    prompt_langs: Counter[str] = field(default_factory=Counter)
    resp_langs: Counter[str] = field(default_factory=Counter)
    example_prompts: list[str] = field(default_factory=list)
    example_responses: list[str] = field(default_factory=list)

    @property
    def unique_ids(self) -> int:
        return len(set(self.id_list))


class _IdSet:
    """Tracks seen ids so a duplicate is counted once per extra occurrence."""

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def add(self, value: str) -> bool:
        duplicate = value in self.seen
        self.seen.add(value)
        return duplicate


def _record_header(
    stats: FileStats,
    seen: _IdSet,
    prompt_id: str,
    text: str,
    classify: Callable[[str], str] | None,
) -> None:
    stats.prompts += 1
    if seen.add(prompt_id):
        stats.duplicate_ids += 1
    stats.id_list.append(prompt_id)
    if text in stats.texts:
        stats.duplicate_texts += 1
    stats.texts.add(text)
    if _HEX32.match(prompt_id) and md5_hex(text) == prompt_id:
        stats.id_matches_md5 += 1
    if classify is not None:
        stats.prompt_langs[classify(text)] += 1
    if len(stats.example_prompts) < 3:
        stats.example_prompts.append(text)


def _split_header(line: str) -> tuple[str, str] | None:
    if not line.startswith("prompt_") or "|" not in line:
        return None
    head, text = line.split("|", 1)
    return head[len("prompt_") :], text


def _finish_gold_block(
    stats: FileStats, prompt_id: str, weights: list[float], texts: list[str]
) -> None:
    stats.alts_per_prompt.append(len(weights))
    if not weights:
        stats.zero_alt_ids.add(prompt_id)
        return
    stats.ref_ids.add(prompt_id)
    top = max(weights)
    if weights[0] != top:
        stats.first_not_max += 1
    if weights.count(top) > 1:
        stats.tie_top_weight += 1
    err = abs(math.fsum(weights) - 1.0)
    stats.weight_sum_max_abs_error = max(stats.weight_sum_max_abs_error, err)
    if err > WEIGHT_SUM_TOLERANCE:
        stats.weight_sum_off += 1
    stats.nonpositive_weights += sum(1 for w in weights if w <= 0)
    stats.exact_duplicate_alt_lines += len(texts) - len(set(texts))


def scan_gold(lines: Iterable[str], classify: Callable[[str], str] | None = None) -> FileStats:
    """Stream a gold file (lines without EOL). Never raises on malformed lines: it counts them."""
    stats = FileStats(role="gold")
    seen = _IdSet()
    in_block = False
    skipping = False
    prompt_id = ""
    weights: list[float] = []
    texts: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            if in_block:
                _finish_gold_block(stats, prompt_id, weights, texts)
            in_block = skipping = False
            continue
        if skipping:
            continue
        if not in_block:
            header = _split_header(line)
            if header is None:
                stats.malformed_header_lines += 1
                skipping = True
                continue
            prompt_id, text = header
            _record_header(stats, seen, prompt_id, text, classify)
            in_block, weights, texts = True, [], []
            continue
        body, sep, weight_text = line.rpartition("|")
        try:
            weight = float(weight_text) if sep else math.nan
        except ValueError:
            weight = math.nan
        if not sep or math.isnan(weight) or not body.strip():
            stats.malformed_alternative_lines += 1
            continue
        weights.append(weight)
        texts.append(body)
        stats.alt_lines += 1
        if classify is not None:
            stats.resp_langs[classify(body)] += 1
        if len(stats.example_responses) < 3:
            stats.example_responses.append(body)
    if in_block:
        _finish_gold_block(stats, prompt_id, weights, texts)
    return stats


def scan_blind(lines: Iterable[str], classify: Callable[[str], str] | None = None) -> FileStats:
    stats = FileStats(role="blind_prompts")
    seen = _IdSet()
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        header = _split_header(line)
        if header is None:
            stats.malformed_header_lines += 1
            continue
        _record_header(stats, seen, header[0], header[1], classify)
    return stats


def scan_pred(lines: Iterable[str], classify: Callable[[str], str] | None = None) -> FileStats:
    stats = FileStats(role="baseline_pred")
    seen = _IdSet()
    in_block = False
    skipping = False
    n_pred = 0

    def close() -> None:
        if n_pred != 1:
            stats.blocks_not_one_prediction += 1

    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            if in_block:
                close()
            in_block = skipping = False
            continue
        if skipping:
            continue
        if not in_block:
            header = _split_header(line)
            if header is None:
                stats.malformed_header_lines += 1
                skipping = True
                continue
            _record_header(stats, seen, header[0], header[1], classify)
            in_block, n_pred = True, 0
            continue
        n_pred += 1
        stats.prediction_lines += 1
        if classify is not None:
            stats.resp_langs[classify(line)] += 1
        if len(stats.example_responses) < 3:
            stats.example_responses.append(line)
    if in_block:
        close()
    return stats


def iter_file_lines(path: Path) -> Iterable[str]:
    with path.open("rb") as handle:
        for raw in handle:
            yield raw.decode("utf-8").rstrip("\r\n")


_SCANNERS = {"gold": scan_gold, "blind_prompts": scan_blind, "baseline_pred": scan_pred}


def percentile(sorted_values: Sequence[int], q: float) -> float:
    """Linear interpolation between closest ranks (the 'inclusive' / type-7 definition)."""
    if not sorted_values:
        raise ValueError("percentile of an empty sequence")
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def fmt(value: float | int | None) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}"


def distribution(values: Sequence[int]) -> list[str]:
    """min, p25, median, p75, p90, max, mean as CSV cells (empty when no values)."""
    if not values:
        return [""] * 7
    s = sorted(values)
    return [
        fmt(s[0]),
        fmt(percentile(s, 0.25)),
        fmt(percentile(s, 0.5)),
        fmt(percentile(s, 0.75)),
        fmt(percentile(s, 0.9)),
        fmt(s[-1]),
        fmt(sum(s) / len(s)),
    ]


# ---------------------------------------------------------------------------------- inventory


@dataclass
class DataFile:
    release_dir: str
    path: Path
    rel_path: str
    pair: str
    partition: str
    role: str
    date: str
    size: int
    sha256: str
    canonical: str = ""  # rel_path of the canonical copy when this one is a duplicate

    @property
    def cell(self) -> tuple[str, str, str]:
        return (self.pair, self.partition, self.role)


def discover(datasets: Path) -> tuple[list[DataFile], list[Path], int]:
    """Return (data files, README files, ignored ``._*`` resource-fork file count)."""
    files: list[DataFile] = []
    readmes: list[Path] = []
    ignored = 0
    for release in sorted(p for p in datasets.iterdir() if p.is_dir()):
        if not release.name.startswith("staple-2020"):
            continue
        for path in sorted(release.rglob("*")):
            if not path.is_file():
                continue
            if path.name.startswith("._"):
                ignored += 1
                continue
            if path.name.lower().startswith("readme"):
                readmes.append(path)
                continue
            match = _FILE_RE.match(path.name)
            if match is None:
                continue
            role = {"gold": "gold", "prompts": "blind_prompts", None: "baseline_pred"}[
                match.group("kind")
            ]
            rel = f"{datasets.name}/{path.relative_to(datasets).as_posix()}"
            files.append(
                DataFile(
                    release_dir=release.name,
                    path=path,
                    rel_path=rel,
                    pair=match.group("pair"),
                    partition=match.group("part"),
                    role=role,
                    date=match.group("date") or "",
                    size=path.stat().st_size,
                    sha256=sha256_file(path),
                )
            )
    return files, readmes, ignored


CanonKey = tuple[tuple[str, str, str], str]  # ((pair, partition, role), sha256)


def choose_canonical(files: list[DataFile]) -> dict[CanonKey, DataFile]:
    """Group byte-identical files of the same (pair, partition, role) cell and mark duplicates.

    Identical bytes in a different cell (for example the same file under two partitions) are NOT
    merged: that would hide a partition overlap instead of reporting it.
    """
    coverage: Counter[str] = Counter()
    for cell in {f.cell for f in files}:
        for release in {f.release_dir for f in files if f.cell == cell}:
            coverage[release] += 1
    groups: dict[CanonKey, list[DataFile]] = {}
    for f in files:
        groups.setdefault((f.cell, f.sha256), []).append(f)
    canon: dict[CanonKey, DataFile] = {}
    for key, group in groups.items():
        group.sort(key=lambda f: (-coverage[f.release_dir], len(f.rel_path), f.rel_path))
        canon[key] = group[0]
        for f in group[1:]:
            f.canonical = group[0].rel_path
    return canon


@dataclass
class Cell:
    """Canonical statistics for one (pair, partition)."""

    pair: str
    partition: str
    gold: FileStats | None = None
    blind: FileStats | None = None
    pred: FileStats | None = None
    gold_file: DataFile | None = None
    blind_file: DataFile | None = None
    pred_file: DataFile | None = None

    @property
    def all_ids(self) -> set[str]:
        out: set[str] = set()
        for s in (self.gold, self.blind):
            if s is not None:
                out |= set(s.id_list)
        return out

    @property
    def all_texts(self) -> set[str]:
        out: set[str] = set()
        for s in (self.gold, self.blind):
            if s is not None:
                out |= s.texts
        return out


def scan_all(
    files: list[DataFile], canon: dict[CanonKey, DataFile], classify: Callable[[str], str] | None
) -> tuple[dict[tuple[str, str], Cell], dict[CanonKey, FileStats]]:
    """Scan each canonical file once; duplicates inherit the statistics of their canonical copy."""
    stats_by_sha: dict[CanonKey, FileStats] = {}
    cells: dict[tuple[str, str], Cell] = {}
    for key, f in sorted(canon.items(), key=lambda kv: kv[1].rel_path):
        stats = _SCANNERS[f.role](iter_file_lines(f.path), classify)
        stats_by_sha[key] = stats
        cell = cells.setdefault((f.pair, f.partition), Cell(f.pair, f.partition))
        already = {"gold": cell.gold, "blind_prompts": cell.blind, "baseline_pred": cell.pred}
        if already[f.role] is not None:
            raise ValueError(f"two different files for the same cell {f.cell}: {f.rel_path}")
        if f.role == "gold":
            cell.gold, cell.gold_file = stats, f
        elif f.role == "blind_prompts":
            cell.blind, cell.blind_file = stats, f
        else:
            cell.pred, cell.pred_file = stats, f
    return cells, stats_by_sha


def blind_matches_gold(cell: Cell) -> bool | None:
    if cell.gold is None or cell.blind is None:
        return None
    return cell.gold.id_list == cell.blind.id_list


INVENTORY_COLUMNS = [
    "dataset", "release_version", "relative_path", "file_format", "file_size_bytes", "sha256",
    "declared_split", "pair", "source_language", "target_language", "role", "is_duplicate_of",
    "raw_or_derived", "prompts_in_file", "unique_prompt_ids", "unique_prompt_texts",
    "accepted_translation_lines", "source_documentation", "target_language_verified", "notes",
]  # fmt: skip


def inventory_rows(
    files: list[DataFile],
    stats_by_sha: dict[CanonKey, FileStats],
    cells: dict[tuple[str, str], Cell],
    verdicts: dict[str, str],
) -> list[dict[str, str]]:
    order = {p: i for i, p in enumerate(PARTITIONS)}
    rows: list[dict[str, str]] = []
    for f in sorted(
        files,
        key=lambda f: (
            f.pair, order[f.partition], ROLES.index(f.role), bool(f.canonical), f.rel_path
        ),
    ):
        s = stats_by_sha[(f.cell, f.sha256)]
        notes: list[str] = []
        declared_dir = _DIR_DECLARED_SPLIT.get(f.release_dir)
        if declared_dir is not None and declared_dir != f.partition:
            notes.append(f"release dir declares {declared_dir} but file name says {f.partition}")
        if f.canonical:
            raw_or_derived = "duplicate_copy"
            notes.append("statistics copied from the byte-identical canonical copy")
        elif f.role == "gold":
            raw_or_derived = "raw"
        elif f.role == "baseline_pred":
            raw_or_derived = "derived_system_output"
            notes.append(f"prediction_lines={s.prediction_lines}; AWS machine translations")
        else:
            same = blind_matches_gold(cells[(f.pair, f.partition)])
            raw_or_derived = "derived_view_of_gold" if same else "raw"
            notes.append(
                "prompt ids identical to gold, same order" if same else "differs from gold ids"
            )
        gold = f.role == "gold"
        rows.append(
            {
                "dataset": DATASET,
                "release_version": f.date,
                "relative_path": f.rel_path,
                "file_format": _FORMATS[f.role],
                "file_size_bytes": str(f.size),
                "sha256": f.sha256,
                "declared_split": f.partition,
                "pair": f.pair,
                "source_language": f.pair.split("_")[0],
                "target_language": f.pair.split("_")[1],
                "role": f.role,
                "is_duplicate_of": f.canonical,
                "raw_or_derived": raw_or_derived,
                "prompts_in_file": str(s.prompts),
                "unique_prompt_ids": str(s.unique_ids),
                "unique_prompt_texts": str(len(s.texts)),
                "accepted_translation_lines": str(s.alt_lines) if gold else "",
                "source_documentation": (
                    f"{f.rel_path.split('/')[0]}/{f.release_dir}/README.txt; "
                    "docs/data-sources.md section 4"
                ),
                "target_language_verified": verdicts.get(f.pair, "not_available"),
                "notes": "; ".join(notes),
            }
        )
    return rows


# --------------------------------------------------------------------------------- summaries

SUMMARY_COLUMNS = [
    "pair", "partition", "dataset_release", "source_language", "target_language",
    "available_exercise_prompts", "unique_exercise_prompts", "canonical_exercises",
    "exercises_with_designated_reference", "accepted_translation_count",
    "missing_reference_count", "missing_reference_naive_blind_files_unreferenced",
    "gold_prompts", "gold_blocks_zero_alternatives", "blind_prompt_entries",
    "blind_ids_matched_in_gold", "blind_ids_without_gold_block", "gold_ids_not_in_blind",
    "blind_gold_same_order", "designated_reference_ties", "cross_partition_duplicate_ids",
    "baseline_prediction_prompts",
]  # fmt: skip


def _release_of(*files: DataFile | None) -> str:
    return ";".join(sorted({f.release_dir for f in files if f is not None}))


def summary_rows(cells: dict[tuple[str, str], Cell]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for pair in sorted({k[0] for k in cells}):
        per_part = [cells[(pair, p)] for p in PARTITIONS if (pair, p) in cells]
        for cell in per_part:
            rows.append(_summary_row(pair, cell.partition, [cell]))
        rows.append(_summary_row(pair, "ALL", per_part))
    return rows


def _summary_row(pair: str, partition: str, cells: list[Cell]) -> dict[str, str]:
    gold_ids: set[str] = set()
    blind_ids: set[str] = set()
    ref_ids: set[str] = set()
    zero_ids: set[str] = set()
    all_texts: set[str] = set()
    available = 0
    accepted = 0
    gold_prompts = 0
    blind_entries = 0
    ties = 0
    pred_prompts = 0
    sum_unique = 0
    order_flags: list[bool | None] = []
    for c in cells:
        sum_unique += len(c.all_ids)
        all_texts |= c.all_texts
        if c.gold is not None:
            gold_ids |= set(c.gold.id_list)
            ref_ids |= c.gold.ref_ids
            zero_ids |= c.gold.zero_alt_ids
            available += c.gold.prompts
            accepted += c.gold.alt_lines
            gold_prompts += c.gold.prompts
            ties += c.gold.tie_top_weight
        if c.blind is not None:
            blind_ids |= set(c.blind.id_list)
            available += c.blind.prompts
            blind_entries += c.blind.prompts
        if c.pred is not None:
            pred_prompts += c.pred.prompts
        order_flags.append(blind_matches_gold(c))
    union = gold_ids | blind_ids
    same_order = "" if any(f is None for f in order_flags) else str(all(order_flags)).lower()
    files = [f for c in cells for f in (c.gold_file, c.blind_file)]
    return {
        "pair": pair,
        "partition": partition,
        "dataset_release": _release_of(*files),
        "source_language": pair.split("_")[0],
        "target_language": pair.split("_")[1],
        "available_exercise_prompts": str(available),
        "unique_exercise_prompts": str(len(all_texts)),
        "canonical_exercises": str(len(union)),
        "exercises_with_designated_reference": str(len(ref_ids)),
        "accepted_translation_count": str(accepted),
        "missing_reference_count": str(len(union - ref_ids)),
        "missing_reference_naive_blind_files_unreferenced": str(len(blind_ids | zero_ids)),
        "gold_prompts": str(gold_prompts),
        "gold_blocks_zero_alternatives": str(len(zero_ids)),
        "blind_prompt_entries": str(blind_entries),
        "blind_ids_matched_in_gold": str(len(blind_ids & gold_ids)),
        "blind_ids_without_gold_block": str(len(blind_ids - gold_ids)),
        "gold_ids_not_in_blind": str(len(gold_ids - blind_ids)),
        "blind_gold_same_order": same_order,
        "designated_reference_ties": str(ties),
        "cross_partition_duplicate_ids": str(sum_unique - len(union)) if partition == "ALL" else "",
        "baseline_prediction_prompts": str(pred_prompts),
    }


def availability_columns(pairs: list[str]) -> list[str]:
    cols = [
        "pair", "partition", "gold_prompts", "prompts_with_ge1_accepted",
        "prompts_with_0_accepted", "accepted_per_prompt_min", "accepted_per_prompt_p25",
        "accepted_per_prompt_median", "accepted_per_prompt_p75", "accepted_per_prompt_p90",
        "accepted_per_prompt_max", "accepted_per_prompt_mean", "weight_sum_not_1_count",
        "weight_sum_max_abs_error", "nonpositive_weight_lines", "malformed_header_lines",
        "malformed_alternative_lines", "first_line_not_max_weight_prompts",
        "top_weight_tie_prompts", "exact_duplicate_accepted_lines",
        "duplicate_prompt_ids_in_partition", "duplicate_prompt_texts_in_partition",
        "prompt_id_not_md5_of_text",
    ]  # fmt: skip
    cols += [f"shared_ids_with_{p}" for p in PARTITIONS]
    cols += [f"shared_texts_with_{p}" for p in PARTITIONS]
    cols += ["ids_repeated_across_partitions", "texts_repeated_across_partitions"]
    cols += [f"shared_ids_with_pair_{p}" for p in pairs]
    cols += [f"shared_texts_with_pair_{p}" for p in pairs]
    cols += ["ids_shared_with_any_other_pair", "texts_shared_with_any_other_pair"]
    return cols


def availability_rows(cells: dict[tuple[str, str], Cell]) -> tuple[list[str], list[dict[str, str]]]:
    pairs = sorted({k[0] for k in cells})
    union_ids: dict[str, set[str]] = {p: set() for p in pairs}
    union_texts: dict[str, set[str]] = {p: set() for p in pairs}
    for (pair, _), c in cells.items():
        union_ids[pair] |= c.all_ids
        union_texts[pair] |= c.all_texts
    rows: list[dict[str, str]] = []
    for pair in pairs:
        per_part = {p: cells[(pair, p)] for p in PARTITIONS if (pair, p) in cells}
        for partition in (*per_part, "ALL"):
            sel = list(per_part.values()) if partition == "ALL" else [per_part[partition]]
            golds = [c.gold for c in sel if c.gold is not None]
            row = {col: "" for col in availability_columns(pairs)}
            row["pair"], row["partition"] = pair, partition
            ids = set().union(*(c.all_ids for c in sel))
            texts = set().union(*(c.all_texts for c in sel))
            if golds and len(golds) == len(sel):
                alts = [n for g in golds for n in g.alts_per_prompt]
                row["gold_prompts"] = str(sum(g.prompts for g in golds))
                row["prompts_with_ge1_accepted"] = str(sum(1 for n in alts if n > 0))
                row["prompts_with_0_accepted"] = str(sum(1 for n in alts if n == 0))
                dist = distribution([n for n in alts if n > 0]) if alts else [""] * 7
                for name, cell_value in zip(
                    ("min", "p25", "median", "p75", "p90", "max", "mean"), dist, strict=True
                ):
                    row[f"accepted_per_prompt_{name}"] = cell_value
                row["weight_sum_not_1_count"] = str(sum(g.weight_sum_off for g in golds))
                max_err = max(g.weight_sum_max_abs_error for g in golds)
                row["weight_sum_max_abs_error"] = f"{max_err:.3e}"
                row["nonpositive_weight_lines"] = str(sum(g.nonpositive_weights for g in golds))
                row["malformed_header_lines"] = str(sum(g.malformed_header_lines for g in golds))
                row["malformed_alternative_lines"] = str(
                    sum(g.malformed_alternative_lines for g in golds)
                )
                row["first_line_not_max_weight_prompts"] = str(sum(g.first_not_max for g in golds))
                row["top_weight_tie_prompts"] = str(sum(g.tie_top_weight for g in golds))
                row["exact_duplicate_accepted_lines"] = str(
                    sum(g.exact_duplicate_alt_lines for g in golds)
                )
                row["duplicate_prompt_ids_in_partition"] = str(sum(g.duplicate_ids for g in golds))
                row["duplicate_prompt_texts_in_partition"] = str(
                    sum(g.duplicate_texts for g in golds)
                )
                row["prompt_id_not_md5_of_text"] = str(
                    sum(g.prompts - g.id_matches_md5 for g in golds)
                )
            if partition == "ALL":
                row["ids_repeated_across_partitions"] = str(
                    sum(len(c.all_ids) for c in sel) - len(ids)
                )
                row["texts_repeated_across_partitions"] = str(
                    sum(len(c.all_texts) for c in sel) - len(texts)
                )
            else:
                for other in PARTITIONS:
                    if other != partition and other in per_part:
                        row[f"shared_ids_with_{other}"] = str(
                            len(ids & per_part[other].all_ids)
                        )
                        row[f"shared_texts_with_{other}"] = str(
                            len(texts & per_part[other].all_texts)
                        )
            any_ids: set[str] = set()
            any_texts: set[str] = set()
            for other_pair in pairs:
                if other_pair == pair:
                    continue
                row[f"shared_ids_with_pair_{other_pair}"] = str(len(ids & union_ids[other_pair]))
                row[f"shared_texts_with_pair_{other_pair}"] = str(
                    len(texts & union_texts[other_pair])
                )
                any_ids |= union_ids[other_pair]
                any_texts |= union_texts[other_pair]
            row["ids_shared_with_any_other_pair"] = str(len(ids & any_ids))
            row["texts_shared_with_any_other_pair"] = str(len(texts & any_texts))
            rows.append(row)
    return availability_columns(pairs), rows


# ----------------------------------------------------------------------------- language evidence

LANGUAGE_COLUMNS = [
    "pair", "side", "text_unit", "declared_language", "n_texts", "method",
    "declared_label_count", "declared_share_of_all", "undetermined_count",
    "declared_share_of_determined", "label_distribution", "es_label_count",
    "fr_label_count", "es_share_of_determined", "fr_share_of_determined", "example_texts",
    "verdict",
]  # fmt: skip
_METHOD_SCRIPT = (
    "script test on letters (Hangul / kana+han majority); unique-argmax label, else undetermined"
)
_METHOD_LATIN = (
    "curated function-word + diacritic scoring over en/pt/es/fr/hu/vi (code lists); "
    "unique-argmax label, ties and zero scores undetermined"
)
CONFIRMED_SHARE = 0.95


def _lang_row(
    pair: str, side: str, unit: str, declared: str, counts: Counter[str], examples: list[str]
) -> dict[str, str]:
    n = sum(counts.values())
    undetermined = counts.get("undetermined", 0)
    determined = n - undetermined
    label_n = counts.get(declared, 0)
    method = _METHOD_SCRIPT if declared in ("ja", "ko") else _METHOD_LATIN
    if determined == 0:
        verdict = "not_available"
    else:
        share = label_n / determined
        verdict = "confirmed" if share >= CONFIRMED_SHARE else "not_confirmed"

    def share_of_determined(count: int) -> str:
        return f"{count / determined:.4f}" if determined else ""

    dist = ";".join(f"{k}={v}" for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "pair": pair,
        "side": side,
        "text_unit": unit,
        "declared_language": declared,
        "n_texts": str(n),
        "method": method,
        "declared_label_count": str(label_n),
        "declared_share_of_all": f"{label_n / n:.4f}" if n else "",
        "undetermined_count": str(undetermined),
        "declared_share_of_determined": share_of_determined(label_n),
        "label_distribution": dist,
        "es_label_count": str(counts.get("es", 0)),
        "fr_label_count": str(counts.get("fr", 0)),
        "es_share_of_determined": share_of_determined(counts.get("es", 0)),
        "fr_share_of_determined": share_of_determined(counts.get("fr", 0)),
        "example_texts": " || ".join(examples),
        "verdict": verdict,
    }


def language_rows(cells: dict[tuple[str, str], Cell]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    total_resp: Counter[str] = Counter()
    for pair in sorted({k[0] for k in cells}):
        src, tgt = pair.split("_")
        p_counts: Counter[str] = Counter()
        r_counts: Counter[str] = Counter()
        b_counts: Counter[str] = Counter()
        p_ex: list[str] = []
        r_ex: list[str] = []
        b_ex: list[str] = []
        for part in PARTITIONS:
            c = cells.get((pair, part))
            if c is None:
                continue
            if c.gold is not None:
                p_counts += c.gold.prompt_langs
                r_counts += c.gold.resp_langs
                p_ex += c.gold.example_prompts[:1]
                r_ex += c.gold.example_responses[:1]
            if c.pred is not None:
                b_counts += c.pred.resp_langs
                b_ex += c.pred.example_responses[:1]
        total_resp += r_counts
        rows.append(_lang_row(pair, "prompt", "gold prompt text", src, p_counts, p_ex))
        rows.append(_lang_row(pair, "response", "gold accepted translation", tgt, r_counts, r_ex))
        rows.append(
            _lang_row(pair, "baseline_response", "AWS baseline prediction", tgt, b_counts, b_ex)
        )
    total_det = sum(total_resp.values()) - total_resp.get("undetermined", 0)
    es, fr = total_resp.get("es", 0), total_resp.get("fr", 0)
    resp_rows = [r for r in rows if r["side"] == "response"]
    per_pair_max_es = max(
        (float(r["es_share_of_determined"]) for r in resp_rows if r["es_share_of_determined"]),
        default=0.0,
    )
    per_pair_max_fr = max(
        (float(r["fr_share_of_determined"]) for r in resp_rows if r["fr_share_of_determined"]),
        default=0.0,
    )
    declared = sorted(
        {x for k in cells for x in k[0].split("_") if x in ("es", "fr")}
    )
    rows.append(
        {
            "pair": "ALL",
            "side": "response",
            "text_unit": "es_or_fr_response_language_check",
            "declared_language": "es|fr",
            "n_texts": str(sum(total_resp.values())),
            "method": _METHOD_LATIN,
            "declared_label_count": str(es + fr),
            "declared_share_of_all": "",
            "undetermined_count": str(total_resp.get("undetermined", 0)),
            "declared_share_of_determined": f"{(es + fr) / total_det:.4f}" if total_det else "",
            "label_distribution": (
                f"pairs_declaring_es_or_fr={','.join(declared) or 'none'};"
                f"max_pair_es_share={per_pair_max_es:.4f};max_pair_fr_share={per_pair_max_fr:.4f}"
            ),
            "es_label_count": str(es),
            "fr_label_count": str(fr),
            "es_share_of_determined": f"{es / total_det:.4f}" if total_det else "",
            "fr_share_of_determined": f"{fr / total_det:.4f}" if total_det else "",
            "example_texts": "",
            "verdict": (
                "no_pair_has_es_or_fr_response_language"
                if not declared and per_pair_max_es < 0.05 and per_pair_max_fr < 0.05
                else "check_manually"
            ),
        }
    )
    return rows


# ------------------------------------------------------------------------------ existing bank


def crosscheck_bank(bank_path: Path, cells: dict[tuple[str, str], Cell]) -> dict[str, Any]:
    """Compare the existing en_pt bank (reference only) with the raw files."""
    if not bank_path.exists():
        return {"status": "not_available", "path": bank_path.as_posix()}
    rows = 0
    ids: set[str] = set()
    answers = 0
    with gzip.open(bank_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            obj = json.loads(line)
            rows += 1
            ids.add(str(obj.get("native_prompt_id", "")))
            answers += int(obj.get("n_accepted_answers", 0))
    raw_ids: set[str] = set()
    raw_answers = 0
    for part in PARTITIONS:
        c = cells.get(("en_pt", part))
        if c is not None and c.gold is not None:
            raw_ids |= set(c.gold.id_list)
            raw_answers += c.gold.alt_lines
    return {
        "status": "compared",
        "path": bank_path.as_posix(),
        "bank_rows": rows,
        "bank_unique_native_prompt_ids": len(ids),
        "bank_n_accepted_answers_sum": answers,
        "raw_en_pt_gold_unique_ids": len(raw_ids),
        "raw_en_pt_gold_accepted_lines": raw_answers,
        "ids_equal": ids == raw_ids,
        "accepted_equal": answers == raw_answers,
    }


# --------------------------------------------------------------------------------------- output


def write_csv(path: Path, columns: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _md_table(header: Sequence[str], body: Sequence[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(lines)


def build_report(
    summary: list[dict[str, str]],
    avail: list[dict[str, str]],
    lang: list[dict[str, str]],
    inventory: list[dict[str, str]],
    bank: dict[str, Any],
    n_files: int,
    n_canonical: int,
    ignored: int,
) -> str:
    part_rows = [r for r in summary if r["partition"] != "ALL"]
    all_rows = [r for r in summary if r["partition"] == "ALL"]
    resp = {r["pair"]: r for r in lang if r["side"] == "response" and r["pair"] != "ALL"}
    prm = {r["pair"]: r for r in lang if r["side"] == "prompt"}
    dirs = ", ".join(
        f"{r['pair'].replace('_', ' -> ')} (prompt {r['source_language']}, response "
        f"{r['target_language']})"
        for r in all_rows
    )
    out: list[str] = ["# STAPLE 2020 local exercise bank audit (C0.6.4 / G0, agent A4)", ""]
    out += [
        "Read-only audit by deterministic streaming code (`src/buildarticle/data/c064/"
        "staple_audit.py`). No network, no model, no translation, no exercise classification.",
        "",
        "## 1. Ordered directions present locally",
        "",
        "Direction is prompt language -> response language. Declared by the file names and "
        "`README.txt`, and checked against the text itself (section 5): " + dirs + ".",
        "",
        "Every direction has English as the prompt language. STAPLE locally has no Spanish and "
        "no French direction: "
        + next(r["verdict"] for r in lang if r["pair"] == "ALL")
        + " (section 5).",
        "",
        "## 2. Files and duplicates",
        "",
        f"{n_files} data files (excluding READMEs and {ignored} macOS `._*` resource-fork "
        f"files that are ignored); {n_canonical} distinct SHA-256 contents. "
        f"{n_files - n_canonical} files are byte-identical copies and are NOT counted again: "
        "the four release directories are `staple-2020/` (all splits, gold + baseline), "
        "`staple-2020-train/` (train gold + baseline = byte copies), `staple-2020-dev-blind/` "
        "and `staple-2020-test-blind/` (blind `prompts` files + baseline = byte copies of the "
        "`staple-2020/` baselines). Canonical copy rule: release dir covering most cells, "
        "then shorter path. Blind `prompts` files are different bytes from the gold files "
        "(prompt-only view); see section 3 for how they are counted.",
        "",
    ]
    dup_n = sum(1 for r in inventory if r["is_duplicate_of"])
    out += [f"Inventory rows with `is_duplicate_of` filled: {dup_n} of {len(inventory)}.", ""]
    out += ["## 3. Counts per direction and partition (canonical files, each prompt once)", ""]
    body = [
        [
            r["pair"],
            r["partition"],
            r["canonical_exercises"],
            r["exercises_with_designated_reference"],
            r["accepted_translation_count"],
            r["missing_reference_count"],
            r["missing_reference_naive_blind_files_unreferenced"],
            r["designated_reference_ties"],
            r["blind_ids_without_gold_block"],
            r["blind_gold_same_order"],
        ]
        for r in part_rows + all_rows
    ]
    out += [
        _md_table(
            [
                "pair", "part", "exercises (prompt ids)", "with designated ref",
                "accepted translations", "missing ref (matched)", "missing ref (naive blind)",
                "top-weight ties", "blind ids w/o gold", "blind=gold order",
            ],
            body,
        ),  # fmt: skip
        "",
        "An exercise is one prompt id; its accepted translations are counted separately. "
        "`missing ref (naive blind)` counts every blind prompt as unreferenced; "
        "`missing ref (matched)` subtracts blind prompts that have a gold block in the same "
        "pair and partition. `ALL` rows count each prompt id once across partitions.",
        "",
    ]
    out += ["## 4. Reference availability and data quality", ""]
    qrows = [r for r in avail if r["partition"] != "ALL"]
    out += [
        _md_table(
            ["pair", "part", "prompts", "acc/prompt min", "median", "p90", "max", "mean",
             "weight sum off", "dup ids", "dup texts", "id != md5(text)", "malformed"],
            [
                [
                    r["pair"], r["partition"], r["gold_prompts"],
                    r["accepted_per_prompt_min"], r["accepted_per_prompt_median"],
                    r["accepted_per_prompt_p90"], r["accepted_per_prompt_max"],
                    r["accepted_per_prompt_mean"], r["weight_sum_not_1_count"],
                    r["duplicate_prompt_ids_in_partition"],
                    r["duplicate_prompt_texts_in_partition"], r["prompt_id_not_md5_of_text"],
                    str(int(r["malformed_header_lines"] or 0)
                        + int(r["malformed_alternative_lines"] or 0)),
                ]
                for r in qrows
            ],
        ),  # fmt: skip
        "",
    ]
    for pair, rows in sorted({r["pair"]: None for r in avail}.items()):
        del rows
        allr = next(r for r in avail if r["pair"] == pair and r["partition"] == "ALL")
        parts = [r for r in avail if r["pair"] == pair and r["partition"] != "ALL"]
        shared_within = sum(
            int(r[f"shared_ids_with_{p}"] or 0) for r in parts for p in PARTITIONS
        )
        out.append(
            f"- {pair}: max |sum(weights)-1| = {allr['weight_sum_max_abs_error']}; "
            f"non-positive weights {allr['nonpositive_weight_lines']}; first line not the max "
            f"weight in {allr['first_line_not_max_weight_prompts']} prompts; top-weight ties in "
            f"{allr['top_weight_tie_prompts']} prompts; exact duplicate accepted lines "
            f"{allr['exact_duplicate_accepted_lines']}; ids shared across partitions "
            f"(pairwise sum) {shared_within}; ids shared with any other pair "
            f"{allr['ids_shared_with_any_other_pair']} of {allr['gold_prompts']}."
        )
    out += [""]
    out += ["## 5. Response-language verification", ""]
    out += [
        _md_table(
            ["pair", "prompt side: label share (determined)", "response side: label share "
             "(determined)", "responses checked", "response label share (all)",
             "undetermined responses", "es share", "fr share", "verdict"],
            [
                [
                    p,
                    f"{prm[p]['declared_language']} {prm[p]['declared_share_of_determined']}",
                    f"{resp[p]['declared_language']} "
                    f"{resp[p]['declared_share_of_determined']}",
                    resp[p]["n_texts"],
                    resp[p]["declared_share_of_all"],
                    resp[p]["undetermined_count"],
                    resp[p]["es_share_of_determined"],
                    resp[p]["fr_share_of_determined"],
                    resp[p]["verdict"],
                ]
                for p in sorted(resp)
            ],
        ),  # fmt: skip
        "",
        "Method: Hangul / kana+han script tests for ko/ja; curated function-word and diacritic "
        "scoring for the Latin-script languages (lists are in the code; unique arg-max, ties "
        "undetermined). It is evidence, not a trained language identifier. `undetermined` "
        "responses are short or function-word-free texts (not counted as the declared "
        "language); the es/fr columns are the share of determined responses whose best label "
        "is es or fr, which in en_pt/en_hu/en_vi comes from shared function words (for "
        "example Portuguese `tu`), not from Spanish or French sentences. ja/ko/vi/hu/pt "
        "baseline (AWS) predictions were checked the same way (see `language_evidence.csv`). "
        "The last row of that file (`ALL`, es_or_fr check) summarises: "
        + next(r["label_distribution"] for r in lang if r["pair"] == "ALL")
        + ".",
        "",
        "## 6. Existing en_pt bank (reference only)",
        "",
        "`" + str(bank.get("path", "")) + "`: "
        + (
            f"{bank['bank_rows']} rows, {bank['bank_n_accepted_answers_sum']} accepted answers; "
            f"raw en_pt gold has {bank['raw_en_pt_gold_unique_ids']} ids and "
            f"{bank['raw_en_pt_gold_accepted_lines']} accepted lines; ids equal: "
            f"{bank['ids_equal']}; accepted counts equal: {bank['accepted_equal']}."
            if bank.get("status") == "compared"
            else "not available."
        ),
        "",
        "## 7. Limitations",
        "",
        "- STAPLE carries no student, session, timestamp or outcome data; weights are a "
        "probability mass over accepted translations (not error probabilities).",
        "- Blind `prompts` files hold prompts only; their references exist here only because "
        "the non-blind release has the same prompt ids.",
        "- Baseline files are machine predictions, never references.",
        "- The language check is heuristic; the curated word lists are small. Text identity "
        "(prompt text, response text) is exact-string, no normalisation.",
        "- The licence of STAPLE is not stated in the local files "
        "(`docs/data-sources.md` section 7); this audit does not assess it.",
        "- This report states the directions only; it does not judge compatibility with SLAM.",
        "",
    ]
    return "\n".join(out)


def run_audit(datasets: Path, out_dir: Path, argv: Sequence[str]) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files, readmes, ignored = discover(datasets)
    canon = choose_canonical(files)
    cells, stats_by_sha = scan_all(files, canon, classify_text)
    lang = language_rows(cells)
    verdicts = {
        r["pair"]: r["verdict"] for r in lang if r["side"] == "response" and r["pair"] != "ALL"
    }
    inventory = inventory_rows(files, stats_by_sha, cells, verdicts)
    summary = summary_rows(cells)
    avail_cols, avail = availability_rows(cells)
    bank_path = datasets.parent / "data/processed/staple/en_pt/questions.jsonl.gz"
    bank = crosscheck_bank(bank_path, cells)
    report = build_report(summary, avail, lang, inventory, bank, len(files), len(canon), ignored)

    outputs = {
        "staple_inventory.csv": (INVENTORY_COLUMNS, inventory),
        "staple_direction_summary.csv": (SUMMARY_COLUMNS, summary),
        "reference_availability.csv": (avail_cols, avail),
        "language_evidence.csv": (LANGUAGE_COLUMNS, lang),
    }
    created: list[str] = []
    row_counts: dict[str, int] = {}
    for name, (cols, rows) in outputs.items():
        write_csv(out_dir / name, cols, rows)
        created.append(name)
        row_counts[name] = len(rows)
    with (out_dir / "exercise_bank_report.md").open("w", encoding="utf-8", newline="\n") as h:
        h.write(report)
    created.append("exercise_bank_report.md")
    manifest: dict[str, Any] = {
        "task": "C0.6.4 / G0 agent A4 STAPLE inventory (read-only)",
        "code_path": "src/buildarticle/data/c064/staple_audit.py",
        "code_sha256": sha256_file(Path(__file__)),
        "command": " ".join(argv),
        "python_version": sys.version,
        "platform": platform.platform(),
        "datasets_dir": datasets.as_posix(),
        "ignored_macos_resource_fork_files": ignored,
        "input_data_files": [
            {
                "relative_path": f.rel_path,
                "sha256": f.sha256,
                "size": f.size,
                "role": f.role,
                "is_duplicate_of": f.canonical,
            }
            for f in sorted(files, key=lambda f: f.rel_path)
        ],
        "input_readme_files": [
            {
                "relative_path": f"{datasets.name}/{p.relative_to(datasets).as_posix()}",
                "sha256": sha256_file(p),
            }
            for p in readmes
        ],
        "existing_bank_crosscheck": bank,
        "output_row_counts": row_counts,
        "files_created": [],
        "output_sha256": {name: sha256_file(out_dir / name) for name in created},
    }
    created.append("a4_run_manifest.json")
    manifest["files_created"] = [(out_dir / n).as_posix() for n in created]
    row_counts["a4_run_manifest.json"] = 1
    with (out_dir / "a4_run_manifest.json").open("w", encoding="utf-8", newline="\n") as h:
        json.dump(manifest, h, ensure_ascii=False, indent=2)
        h.write("\n")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only STAPLE 2020 inventory and audit.")
    parser.add_argument("--datasets", type=Path, default=Path("datasets"))
    parser.add_argument("--out", type=Path, default=Path("data/processed/m1_1_c064/staple"))
    args = parser.parse_args(argv)
    full = ["python", "-m", "buildarticle.data.c064.staple_audit", *(argv or sys.argv[1:])]
    manifest = run_audit(args.datasets, args.out, full)
    print(json.dumps(manifest["output_row_counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
