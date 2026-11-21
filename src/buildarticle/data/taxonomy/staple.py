"""STAPLE 2020 gold parser, audit statistics and the preliminary en_pt question bank.

Scope (M1): *prepare and audit* the bank. No word bank, no task transformation: STAPLE is an
English-prompt to Portuguese-translation task and an English *sentence reconstruction* word bank
is a different task (spec 14.3); nothing here converts one into the other.

Gold file format (verified, ``docs/data-sources.md`` 4): blocks separated by a blank line; first
line ``prompt_<32 hex>|<English prompt>``; then one ``<accepted translation>|<weight>`` line per
accepted translation (sorted by weight, weights sum to 1). A weight is a probability mass over
accepted translations, NOT an error probability.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from buildarticle.data.sources import dist_of

ID_NAMESPACE = "staple"
PAIR = "en_pt"
PARTITIONS = ("train", "dev", "test")
WEIGHT_SUM_TOLERANCE = 1e-6
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_NON_ALNUM = re.compile(r"[^\w\s]", re.UNICODE)


class StapleParseError(ValueError):
    """Structural problem in a gold file (a malformed line is reported with its line number)."""


@dataclass(frozen=True)
class GoldBlock:
    prompt_id: str
    prompt_text: str
    alternatives: tuple[tuple[str, float], ...]
    line_number: int


def md5_of(text: str) -> str:
    return hashlib.md5(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def iter_gold_blocks(lines: Iterator[str]) -> Iterator[GoldBlock]:
    """Parse gold lines (no EOL). Raises :class:`StapleParseError` on a malformed line."""
    prompt_id = ""
    prompt_text = ""
    start = 0
    alts: list[tuple[str, float]] = []
    in_block = False
    n = 0
    for n, raw in enumerate(lines, start=1):  # noqa: B007
        line = raw.rstrip("\r\n")
        if not line.strip():
            if in_block:
                if not alts:
                    raise StapleParseError(f"line {start}: prompt without alternatives")
                yield GoldBlock(prompt_id, prompt_text, tuple(alts), start)
            in_block, alts = False, []
            continue
        if not in_block:
            if not line.startswith("prompt_") or "|" not in line:
                raise StapleParseError(f"line {n}: expected 'prompt_<id>|<text>'")
            head, text = line.split("|", 1)
            prompt_id, prompt_text, start, in_block = head[len("prompt_") :], text, n, True
            continue
        if "|" not in line:
            raise StapleParseError(f"line {n}: alternative without '|<weight>'")
        text, weight_text = line.rsplit("|", 1)
        try:
            weight = float(weight_text)
        except ValueError as exc:
            raise StapleParseError(f"line {n}: weight {weight_text!r} is not a number") from exc
        if not text.strip():
            raise StapleParseError(f"line {n}: empty alternative text")
        alts.append((text, weight))
    if in_block:
        if not alts:
            raise StapleParseError(f"line {start}: prompt without alternatives")
        yield GoldBlock(prompt_id, prompt_text, tuple(alts), start)


def read_gold(path: Path) -> Iterator[GoldBlock]:
    def lines() -> Iterator[str]:
        with path.open("rb") as handle:
            for raw in handle:
                yield raw.decode("utf-8").rstrip("\r\n")

    yield from iter_gold_blocks(lines())


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalise_text(text: str) -> str:
    """Aggressive comparison form: NFC, casefold, punctuation removed, whitespace collapsed."""
    folded = unicodedata.normalize("NFC", text).casefold()
    return " ".join(_NON_ALNUM.sub(" ", folded).split())


def _norm_ws(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


# ---------------------------------------------------------------------------- statistics


@dataclass
class PartitionAudit:
    partition: str
    path: str
    sha256: str
    prompts: int = 0
    alternatives: int = 0
    id_matches_md5: int = 0
    duplicate_prompt_ids: int = 0
    duplicate_prompt_texts: int = 0
    prompts_with_exact_duplicate_alternatives: int = 0
    exact_duplicate_alternatives: int = 0
    prompts_with_casefold_duplicates: int = 0
    casefold_duplicate_alternatives: int = 0
    prompts_with_whitespace_nfc_duplicates: int = 0
    prompts_with_upper_case_alternatives: int = 0
    prompts_sorted_desc: int = 0
    weight_nonpositive: int = 0
    weight_sum_off: int = 0
    weight_sum_max_abs_error: float = 0.0
    prompts_with_question_mark: int = 0
    prompts_ending_with_punctuation: int = 0
    alternatives_per_prompt: list[float] = field(default_factory=list)
    prompt_words: list[float] = field(default_factory=list)
    alt_words: list[float] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "partition": self.partition,
            "prompts": self.prompts,
            "alternatives": self.alternatives,
            "id_matches_md5": self.id_matches_md5,
            "duplicate_prompt_ids": self.duplicate_prompt_ids,
            "duplicate_prompt_texts": self.duplicate_prompt_texts,
            "exact_duplicate_alternatives": self.exact_duplicate_alternatives,
            "prompts_with_casefold_duplicates": self.prompts_with_casefold_duplicates,
            "casefold_duplicate_alternatives": self.casefold_duplicate_alternatives,
            "prompts_with_whitespace_nfc_duplicates": self.prompts_with_whitespace_nfc_duplicates,
            "prompts_with_upper_case_alternatives": self.prompts_with_upper_case_alternatives,
            "prompts_sorted_desc": self.prompts_sorted_desc,
            "weight_nonpositive": self.weight_nonpositive,
            "weight_sum_off": self.weight_sum_off,
            "weight_sum_max_abs_error": self.weight_sum_max_abs_error,
            "prompts_with_question_mark": self.prompts_with_question_mark,
            "prompts_ending_with_punctuation": self.prompts_ending_with_punctuation,
            "alternatives_per_prompt": dist_of(self.alternatives_per_prompt).model_dump(),
            "prompt_words": dist_of(self.prompt_words).model_dump(),
            "alt_words": dist_of(self.alt_words).model_dump(),
        }


@dataclass
class StapleCorpus:
    """Everything the audit and the bank need, held in memory (en_pt: 5,000 prompts)."""

    blocks: dict[str, list[GoldBlock]] = field(default_factory=dict)
    audits: dict[str, PartitionAudit] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)


def audit_partition(partition: str, path: Path, rel: str) -> tuple[PartitionAudit, list[GoldBlock]]:
    audit = PartitionAudit(partition=partition, path=rel, sha256=sha256_of(path))
    blocks: list[GoldBlock] = []
    ids: set[str] = set()
    texts: set[str] = set()
    for block in read_gold(path):
        blocks.append(block)
        audit.prompts += 1
        audit.alternatives += len(block.alternatives)
        audit.alternatives_per_prompt.append(float(len(block.alternatives)))
        audit.prompt_words.append(float(len(block.prompt_text.split())))
        if md5_of(block.prompt_text) == block.prompt_id and _HEX32.match(block.prompt_id):
            audit.id_matches_md5 += 1
        if block.prompt_id in ids:
            audit.duplicate_prompt_ids += 1
        ids.add(block.prompt_id)
        if block.prompt_text in texts:
            audit.duplicate_prompt_texts += 1
        texts.add(block.prompt_text)
        if "?" in block.prompt_text:
            audit.prompts_with_question_mark += 1
        if block.prompt_text.rstrip()[-1:] in ".?!":
            audit.prompts_ending_with_punctuation += 1
        weights = [w for _, w in block.alternatives]
        audit.weight_nonpositive += sum(1 for w in weights if w <= 0)
        err = abs(sum(weights) - 1.0)
        audit.weight_sum_max_abs_error = max(audit.weight_sum_max_abs_error, err)
        if err > WEIGHT_SUM_TOLERANCE:
            audit.weight_sum_off += 1
        if all(weights[i] >= weights[i + 1] for i in range(len(weights) - 1)):
            audit.prompts_sorted_desc += 1
        alt_texts = [a for a, _ in block.alternatives]
        for a in alt_texts:
            audit.alt_words.append(float(len(a.split())))
        exact = len(alt_texts) - len(set(alt_texts))
        if exact:
            audit.prompts_with_exact_duplicate_alternatives += 1
            audit.exact_duplicate_alternatives += exact
        folded = len({a.casefold() for a in alt_texts})
        if len(set(alt_texts)) - folded > 0:
            audit.prompts_with_casefold_duplicates += 1
            audit.casefold_duplicate_alternatives += len(set(alt_texts)) - folded
        if len({_norm_ws(a) for a in alt_texts}) < len(set(alt_texts)):
            audit.prompts_with_whitespace_nfc_duplicates += 1
        if any(a != a.lower() for a in alt_texts):
            audit.prompts_with_upper_case_alternatives += 1
    return audit, blocks


def overlap_stats(corpus: StapleCorpus) -> dict[str, dict[str, int]]:
    """Prompt overlap between partitions by id, exact text and normalised text."""
    out: dict[str, dict[str, int]] = {}
    parts = [p for p in PARTITIONS if p in corpus.blocks]
    for i, a in enumerate(parts):
        for b in parts[i + 1 :]:
            ids_a = {x.prompt_id for x in corpus.blocks[a]}
            ids_b = {x.prompt_id for x in corpus.blocks[b]}
            txt_a = {x.prompt_text for x in corpus.blocks[a]}
            txt_b = {x.prompt_text for x in corpus.blocks[b]}
            nrm_a = {normalise_text(x.prompt_text) for x in corpus.blocks[a]}
            nrm_b = {normalise_text(x.prompt_text) for x in corpus.blocks[b]}
            out[f"{a}&{b}"] = {
                "shared_prompt_ids": len(ids_a & ids_b),
                "shared_prompt_texts": len(txt_a & txt_b),
                "shared_normalised_prompt_texts": len(nrm_a & nrm_b),
            }
    return out


def cross_pair_overlap(
    corpus: StapleCorpus, other_headers: dict[str, dict[str, tuple[set[str], set[str]]]]
) -> list[dict[str, Any]]:
    """Shared prompt ids and texts with the other STAPLE pairs (headers only; nothing ingested).

    ``other_headers[pair][partition] = (ids, texts)``.
    """
    rows: list[dict[str, Any]] = []
    for part in PARTITIONS:
        if part not in corpus.blocks:
            continue
        ids = {x.prompt_id for x in corpus.blocks[part]}
        texts = {x.prompt_text for x in corpus.blocks[part]}
        for pair in sorted(other_headers):
            o_ids: set[str] = set()
            o_texts: set[str] = set()
            for p_ids, p_texts in other_headers[pair].values():
                o_ids |= p_ids
                o_texts |= p_texts
            same_ids, same_texts = other_headers[pair].get(part, (set(), set()))
            rows.append(
                {
                    "partition": part,
                    "pair": pair,
                    "prompts": len(ids),
                    "shared_ids_same_partition": len(ids & same_ids),
                    "shared_texts_same_partition": len(texts & same_texts),
                    "shared_ids_with_any_partition": len(ids & o_ids),
                    "shared_texts_with_any_partition": len(texts & o_texts),
                }
            )
    return rows


def read_headers(path: Path) -> tuple[set[str], set[str]]:
    """Prompt ids and texts of a gold file without keeping the alternatives."""
    ids: set[str] = set()
    texts: set[str] = set()
    previous_blank = True
    with path.open("rb") as handle:
        for raw in handle:
            line = raw.decode("utf-8").rstrip("\r\n")
            if not line.strip():
                previous_blank = True
                continue
            if previous_blank and line.startswith("prompt_") and "|" in line:
                head, text = line.split("|", 1)
                ids.add(head[len("prompt_") :])
                texts.add(text)
            previous_blank = False
    return ids, texts


# ---------------------------------------------------------------------------- bank rows


def exercise_id_of(prompt_text: str, pair: str = PAIR) -> str:
    """Namespaced stable id: ``staple:<pair>:<md5 of the prompt text>`` (project id charset)."""
    return f"{ID_NAMESPACE}:{pair}:{md5_of(prompt_text)}"


def bank_row(block: GoldBlock, partition: str, rel_path: str, file_sha256: str) -> dict[str, Any]:
    """One preliminary, UNTAGGED question-bank row (M0 ``Question`` field mapping, plus weights).

    ``accepted_answers`` keeps the source order (weight descending) and the weights, which are a
    probability mass over translations and not error probabilities. ``all_tags`` is empty on
    purpose: M0's ``Question`` needs at least one tag, so this row is not yet a ``Question``;
    ``validation_status`` is the M0 value ``unreviewed``.
    """
    return {
        "exercise_id": exercise_id_of(block.prompt_text),
        "source": "staple",
        "source_language": "en",
        "target_language": "pt",
        "exercise_type": "translation",
        "prompt": block.prompt_text,
        "accepted_answers": [
            {"text": text, "weight": weight} for text, weight in block.alternatives
        ],
        "n_accepted_answers": len(block.alternatives),
        "all_tags": [],
        "tag_status": "untagged",
        "taxonomy_version": None,
        "validation_status": "unreviewed",
        "partition": partition,
        "native_prompt_id": block.prompt_id,
        "native_id_matches_md5": md5_of(block.prompt_text) == block.prompt_id,
        "provenance": {
            "dataset": "staple-2020",
            "pair": PAIR,
            "source_file": rel_path,
            "source_sha256": file_sha256,
            "line_number": block.line_number,
            "licence_note": "STAPLE licence unknown from local files (docs/data-sources.md 7)",
        },
    }


def sorted_bank_rows(corpus: StapleCorpus) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for part in PARTITIONS:
        for block in corpus.blocks.get(part, []):
            audit = corpus.audits[part]
            rows.append(bank_row(block, part, audit.path, audit.sha256))
    rows.sort(key=lambda r: (r["exercise_id"], r["partition"]))
    return rows


def duplicate_exercise_ids(rows: list[dict[str, Any]]) -> int:
    counts = Counter(r["exercise_id"] for r in rows)
    return sum(1 for c in counts.values() if c > 1)
