"""Gate B pilot: deterministic stratified sample, blind review packets and reviewer files.

Sampling uses only item content and the annotator's output to *choose which items get reviewed*
(over-sampling multi-tag, low-confidence and contested items, as the spec asks). It never reads an
outcome. Because the design over-samples, every sampled item carries a stratum weight
``N_cell / n_cell`` so population-level metrics can be estimated in addition to the raw
sample metrics.

Randomness: ``sha256(f"{seed}|{salt}|{track}|{key}")`` ranks items inside a stratum, with
``seed`` from the project config (20261119) and a documented salt. No ``random`` module state.

The review packets contain item content and the taxonomy guidelines only: no classifier output,
no confidence, no outcome, no sampling pool. The packets of reviewers A and B list the same
items in different (hash-shuffled) orders; B reviews a documented subset.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from buildarticle.data.taxonomy.models import AnnotationRow, ItemContent, Taxonomy
from buildarticle.data.taxonomy.rules import LOW_CONFIDENCE_THRESHOLD

PILOT_SALT = "taxonomy-pilot-v1"
PILOT_SAMPLE_VERSION = 1
POOL_ORDER = ("flagged", "contested", "dense", "plain")
POOL_QUOTAS: dict[str, int] = {"flagged": 15, "contested": 20, "dense": 25, "plain": 40}
REVIEWER_B_QUOTAS: dict[str, int] = {"flagged": 8, "contested": 8, "dense": 8, "plain": 16}
DENSE_PERCENTILE = 0.75

FORBIDDEN_PACKET_KEYS = frozenset(
    {
        "tags", "tag", "confidence", "confidences", "offline_training_subject", "status",
        "evidence", "low_confidence", "annotator_id", "annotator_version", "pool", "weight",
        "cell", "response", "y", "y_exercise", "label", "labels", "outcome", "error", "errors",
        "token_labels", "n_users", "n_exercises", "user", "student", "student_id",
    }
)  # fmt: skip
PACKET_ITEM_KEYS = ("item_key", "track", "language", "format", "prompt_text", "tokens")
PACKET_TOKEN_KEYS = ("i", "word", "pos", "morph", "dep_label", "dep_head")


class _M(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PilotItem(_M):
    item_key: str
    track: str
    pool: str
    format: str
    length_band: str
    weight: float = Field(gt=0)
    reviewer_b: bool


class PilotSample(_M):
    sample_version: int
    taxonomy_version: str
    annotator_id: str
    seed: int
    salt: str
    pool_quotas: dict[str, int]
    reviewer_b_quotas: dict[str, int]
    dense_min_tags: dict[str, int]
    length_band_bounds: tuple[int, ...]
    population: dict[str, dict[str, int]]
    """Per track and pool: number of distinct sentences eligible for sampling."""
    unit: str
    items: tuple[PilotItem, ...]


def length_band(n_tokens: int, bounds: Sequence[int]) -> str:
    labels: list[str] = []
    for i, lower in enumerate(bounds):
        labels.append(f"{lower}-{bounds[i + 1] - 1}" if i + 1 < len(bounds) else f"{lower}+")
    idx = 0
    for i, lower in enumerate(bounds):
        if n_tokens >= lower:
            idx = i
    return labels[idx]


def score(seed: int, salt: str, track: str, key: str) -> int:
    digest = hashlib.sha256(f"{seed}|{salt}|{track}|{key}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def sentence_key(item: ItemContent) -> str:
    """Identity of the displayed sentence (words only): one sentence is reviewed at most once."""
    payload = "\x1f".join(t.word for t in item.tokens)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class _Cand(_M):
    item_key: str
    track: str
    format: str
    band: str
    n_tags: int
    flagged: bool
    contested: bool
    rank_score: int


def _percentile_threshold(values: list[int], q: float) -> int:
    if not values:
        return 10**9
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def build_pilot_sample(
    items: Iterable[ItemContent],
    annotations: dict[str, AnnotationRow],
    *,
    taxonomy: Taxonomy,
    seed: int,
    per_track: int,
    band_bounds: Sequence[int],
    salt: str = PILOT_SALT,
    pool_quotas: Mapping[str, int] | None = None,
    reviewer_b_quotas: Mapping[str, int] | None = None,
) -> PilotSample:
    """Deterministic stratified pilot sample (``per_track`` sentences for every track present).

    ``pool_quotas`` (default :data:`POOL_QUOTAS`, summing to 100) says how many sentences each
    pool gets per track; when it does not sum to ``per_track`` the plain pool absorbs the
    difference. A pool with fewer sentences than its quota gives everything it has and the
    plain pool (then the others) takes up the deficit.
    """
    quotas = dict(pool_quotas if pool_quotas is not None else POOL_QUOTAS)
    b_quotas = dict(reviewer_b_quotas if reviewer_b_quotas is not None else REVIEWER_B_QUOTAS)
    if sum(quotas.values()) != per_track:
        quotas["plain"] = max(0, per_track - sum(v for k, v in quotas.items() if k != "plain"))
    by_track: dict[str, dict[str, _Cand]] = defaultdict(dict)  # track -> sentence -> best cand
    for item in items:
        row = annotations.get(item.item_key)
        if row is None:
            continue
        sk = sentence_key(item)
        cand = _Cand(
            item_key=item.item_key,
            track=item.track,
            format=item.format or "unknown",
            band=length_band(len(item.tokens), band_bounds),
            n_tags=len(row.tags),
            flagged=row.status != "tagged",
            contested=row.status == "tagged"
            and any(t.confidence < LOW_CONFIDENCE_THRESHOLD for t in row.tags),
            rank_score=score(seed, salt, item.track, sk),
        )
        known = by_track[item.track].get(sk)
        if known is None or (cand.rank_score, cand.item_key) < (known.rank_score, known.item_key):
            by_track[item.track][sk] = cand

    population: dict[str, dict[str, int]] = {}
    dense_min: dict[str, int] = {}
    chosen: list[PilotItem] = []
    for track in sorted(by_track):
        cands = sorted(by_track[track].values(), key=lambda c: (c.rank_score, c.item_key))
        threshold = max(
            _percentile_threshold([c.n_tags for c in cands if not c.flagged], DENSE_PERCENTILE), 2
        )
        dense_min[track] = threshold
        pools: dict[str, list[_Cand]] = {p: [] for p in POOL_ORDER}
        for c in cands:
            if c.flagged:
                pools["flagged"].append(c)
            elif c.contested:
                pools["contested"].append(c)
            elif c.n_tags >= threshold:
                pools["dense"].append(c)
            else:
                pools["plain"].append(c)
        population[track] = {p: len(pools[p]) for p in POOL_ORDER}

        take = {p: min(quotas[p], len(pools[p])) for p in POOL_ORDER}
        deficit = per_track - sum(take.values())
        for p in ("plain", "dense", "contested", "flagged"):  # redistribute, plain first
            extra = min(deficit, len(pools[p]) - take[p])
            take[p] += extra
            deficit -= extra

        b_take: dict[str, int] = {}
        for p in POOL_ORDER:
            b_take[p] = min(b_quotas[p], take[p])
        b_deficit = sum(b_quotas.values()) - sum(b_take.values())
        for p in ("plain", "dense", "contested", "flagged"):
            extra = min(b_deficit, take[p] - b_take[p])
            b_take[p] += extra
            b_deficit -= extra

        for pool in POOL_ORDER:
            cells: dict[tuple[str, str], list[_Cand]] = defaultdict(list)
            for c in pools[pool]:
                cells[(c.format, c.band)].append(c)
            picked: dict[tuple[str, str], list[_Cand]] = {k: [] for k in cells}
            order = sorted(cells)
            remaining = take[pool]
            while remaining > 0:
                progressed = False
                for cell in order:
                    if remaining == 0:
                        break
                    queue = cells[cell]
                    if len(picked[cell]) < len(queue):
                        picked[cell].append(queue[len(picked[cell])])
                        remaining -= 1
                        progressed = True
                if not progressed:
                    break
            selected_all = [c for cell in order for c in picked[cell]]
            b_ranked = sorted(
                selected_all, key=lambda c: score(seed, salt + ":B", c.track, c.item_key)
            )
            b_keys = {c.item_key for c in b_ranked[: b_take[pool]]}
            for cell in order:
                if not picked[cell]:
                    continue
                weight = len(cells[cell]) / len(picked[cell])
                for c in picked[cell]:
                    chosen.append(
                        PilotItem(
                            item_key=c.item_key,
                            track=track,
                            pool=pool,
                            format=c.format,
                            length_band=c.band,
                            weight=round(weight, 6),
                            reviewer_b=c.item_key in b_keys,
                        )
                    )
    chosen.sort(key=lambda p: (p.track, p.item_key))
    return PilotSample(
        sample_version=PILOT_SAMPLE_VERSION,
        taxonomy_version=taxonomy.taxonomy_version,
        annotator_id=next(iter(annotations.values())).annotator_id if annotations else "",
        seed=seed,
        salt=salt,
        pool_quotas=quotas,
        reviewer_b_quotas=b_quotas,
        dense_min_tags=dense_min,
        length_band_bounds=tuple(band_bounds),
        population=population,
        unit="distinct sentence (one item per token-word sequence)",
        items=tuple(chosen),
    )


def sample_json(sample: PilotSample) -> str:
    return json.dumps(sample.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def load_sample(path: Path) -> PilotSample:
    return PilotSample.model_validate_json(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------- packets


def _packet_item(item: ItemContent) -> dict[str, Any]:
    return {
        "item_key": item.item_key,
        "track": item.track,
        "language": item.language,
        "format": item.format,
        "prompt_text": item.prompt_text,
        "tokens": [
            {
                "i": i,
                "word": t.word,
                "pos": t.pos,
                "morph": t.morph,
                "dep_label": t.dep_label,
                "dep_head": t.dep_head,
            }
            for i, t in enumerate(item.tokens, start=1)
        ],
    }


def _guideline_subjects(taxonomy: Taxonomy) -> list[dict[str, Any]]:
    return [
        {
            "id": s.id,
            "name": s.name,
            "languages": list(s.languages),
            "definition": s.definition,
            "criterion": s.reviewer_criterion,
        }
        for s in sorted(taxonomy.subjects, key=lambda s: s.id)
    ]


def build_packet(
    reviewer: str,
    sample: PilotSample,
    items_by_key: dict[str, ItemContent],
    taxonomy: Taxonomy,
) -> dict[str, Any]:
    """Blind packet: item content + guidelines only, in a reviewer-specific shuffled order."""
    chosen = [p for p in sample.items if reviewer == "A" or p.reviewer_b]
    ordered = sorted(
        chosen,
        key=lambda p: score(sample.seed, f"{sample.salt}:order:{reviewer}", p.track, p.item_key),
    )
    return {
        "packet": reviewer,
        "kind": "AI-assisted independent review packet (not human ground truth)",
        "taxonomy_version": taxonomy.taxonomy_version,
        "instructions_file": "reviewer-instructions.md",
        "subjects": _guideline_subjects(taxonomy),
        "items": [_packet_item(items_by_key[p.item_key]) for p in ordered],
    }


def packet_json(packet: dict[str, Any]) -> str:
    return json.dumps(packet, indent=1, sort_keys=False, ensure_ascii=False) + "\n"


def assert_packet_blind(packet: dict[str, Any]) -> None:
    """Raise if any item or token carries a field outside the allowed content schema."""
    for item in packet["items"]:
        extra = set(item) - set(PACKET_ITEM_KEYS)
        if extra or set(item) & FORBIDDEN_PACKET_KEYS:
            raise ValueError(f"packet item has forbidden keys: {sorted(extra | set(item))}")
        for tok in item["tokens"]:
            if set(tok) != set(PACKET_TOKEN_KEYS):
                raise ValueError(f"packet token has unexpected keys: {sorted(tok)}")
    for key in packet:
        if key in FORBIDDEN_PACKET_KEYS:
            raise ValueError(f"packet has forbidden key {key}")


# ---------------------------------------------------------------------------- reviews


class ReviewRow(_M):
    item_key: str
    tags: tuple[str, ...]
    unclassifiable: bool
    note: str = ""


def parse_review_file(
    path: Path, taxonomy: Taxonomy, tracks_of: dict[str, str]
) -> tuple[dict[str, ReviewRow], list[str]]:
    """Read a reviewer's JSONL output. Returns rows by item_key and a list of problems."""
    rows: dict[str, ReviewRow] = {}
    problems: list[str] = []
    by_id = taxonomy.by_id()
    lang_of_track = {"en_es": "en", "es_en": "es", "fr_en": "fr"}
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = ReviewRow.model_validate_json(line)
        except ValueError as exc:
            problems.append(f"line {n}: {str(exc).splitlines()[0]}")
            continue
        if row.item_key in rows:
            problems.append(f"line {n}: duplicate item_key {row.item_key}")
            continue
        if row.item_key not in tracks_of:
            problems.append(f"line {n}: item_key {row.item_key} is not in the sample")
            continue
        if len(set(row.tags)) != len(row.tags):
            problems.append(f"line {n}: repeated tags")
            continue
        unknown = [t for t in row.tags if t not in by_id]
        if unknown:
            problems.append(f"line {n}: unknown subject ids {unknown}")
            continue
        language = lang_of_track[tracks_of[row.item_key]]
        outside = [t for t in row.tags if language not in by_id[t].languages]
        if outside:
            problems.append(f"line {n}: subjects not applicable to {language}: {outside}")
            continue
        if row.unclassifiable == bool(row.tags):
            problems.append(f"line {n}: unclassifiable must be true exactly when tags is empty")
            continue
        rows[row.item_key] = row
    return rows, problems


def reviewer_instructions(taxonomy: Taxonomy) -> str:
    lines = [
        "# Reviewer instructions: taxonomy audit pilot (Gate B)",
        "",
        "You are an **AI-assisted independent reviewer**. Your labels are an independent second "
        "opinion used to audit an automatic classifier. They are **not** human ground truth and "
        "must never be described as such.",
        "",
        "## Rules (read carefully)",
        "",
        "1. **Be blind.** Use only your packet file (`packet-A.json` or `packet-B.json`) and this "
        "file. Do not open any other file of the repository or any other reviewer's file. In "
        "particular do not look for classifier output, annotation tables, pilot sample files, "
        "student outcomes or error labels: none is needed, and using them invalidates the audit.",
        "2. **Be independent.** Do not consult the other reviewer. Decide every item alone.",
        "3. **Judge the sentence.** Each item is one exercise sentence in the language being "
        "learned (`language`: en, es or fr), given as tokens with Universal-Dependencies-style "
        "annotation (`pos`, `morph`, `dep_label`, `dep_head`; `dep_head` 0 = root) and, for two "
        "of three formats, the learner's prompt in the other language. **The annotation comes "
        "from an automatic parser and is often wrong** (short sentences, es/fr verbs, "
        "sentence-initial words). Decide by reading the sentence as a language teacher would; "
        "use the annotation only as a hint. The prompt is context, not evidence of what the "
        "student found hard.",
        "4. **Tags mean presence, not difficulty.** A tag says the construct is present in the "
        "sentence. You are NOT asked what a student would get wrong and you must not infer a "
        "cause of any error.",
        "5. **Multi-label.** Assign every subject whose construct is present, from the list "
        "below, using only subjects whose `languages` include the item's language. Use the "
        "exact subject ids. Include a subject when you judge it more likely present than not. If "
        "no subject applies, set `unclassifiable` to true with an empty `tags` list; never "
        "invent a subject: unclassifiable is a legitimate answer.",
        "6. **One output line per item**, in the same order as the packet is convenient but not "
        "required. Review every item of your packet.",
        "",
        "## Output",
        "",
        "Write a JSON Lines file (`review-A.jsonl` or `review-B.jsonl`), one JSON object per "
        "line, UTF-8, with exactly these fields:",
        "",
        "```json",
        '{"item_key": "<copied from the packet>", "tags": ["subject.id", "..."], '
        '"unclassifiable": false, "note": "<optional, short, free text>"}',
        "```",
        "",
        "`unclassifiable` must be `true` exactly when `tags` is empty. `note` may mention a doubt "
        "(for example a parser error) and must not mention any classifier.",
        "",
        f"## Taxonomy {taxonomy.taxonomy_version}: subjects and what counts",
        "",
        "Subject ids are stable. The criterion is what to look for in the sentence.",
        "",
        "| id | name | languages | definition | criterion |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in sorted(taxonomy.subjects, key=lambda s: s.id):
        lines.append(
            f"| `{s.id}` | {s.name} | {','.join(s.languages)} | {s.definition} | "
            f"{s.reviewer_criterion} |"
        )
    lines += [
        "",
        "## Reminders",
        "",
        "- A sentence usually carries several tags (a subject pronoun, an article, a present-tense "
        "verb...): list all that are really present.",
        "- Do not tag a construct that is only implied (a dropped subject, a missing article).",
        "- Parser noise: a word the parser calls PROPN, NOUN or DET may be something else; trust "
        "the sentence.",
        "- If you are genuinely unsure whether a construct is present, apply the rule above "
        "(more likely present than not) and explain the doubt in `note`.",
        "",
    ]
    return "\n".join(lines) + "\n"
