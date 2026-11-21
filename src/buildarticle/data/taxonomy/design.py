"""Taxonomy design analysis: data-derived subject selection and the design report.

Protocol (documented in ``docs/taxonomy.md`` and ADR-0012). Every candidate of the catalog is run
over the distinct items of the three SLAM tracks. A candidate enters taxonomy v1 only if

1. it is interpretable as a pedagogical construct (catalog flag);
2. its scope is non-empty: a track joins the scope only with at least ``MIN_TRACK_ITEMS`` items
   carrying the tag with support >= ``LOW_CONFIDENCE_THRESHOLD``;
3. the pooled confident support over its scope is at least ``MIN_POOLED_ITEMS``;
4. it is not redundant: if two candidates have Jaccard overlap >= ``MAX_JACCARD`` on every track
   of their common scope, the more frequent (less specific) one is dropped.

``rank`` is then frozen: ascending pooled confident support (rarest, most specific first), ties
by id. Counts use distinct item content only: no outcome, user or time is read anywhere.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from buildarticle.data.taxonomy.catalog import CANDIDATES, Candidate
from buildarticle.data.taxonomy.features import ItemView
from buildarticle.data.taxonomy.models import (
    TRACK_LANGUAGE,
    ExcludedCandidate,
    ItemContent,
    SubjectSpec,
    Taxonomy,
)
from buildarticle.data.taxonomy.rules import LOW_CONFIDENCE_THRESHOLD, RULES, confidence_of

MIN_TRACK_ITEMS = 20
MIN_POOLED_ITEMS = 100
MAX_JACCARD = 0.90
TAXONOMY_VERSION = "v1.0.0"
TRACKS = tuple(TRACK_LANGUAGE)

METHOD = (
    "Candidates (docs/taxonomy.md, catalog.py) were run over the distinct items of the SLAM "
    "en_es, es_en and fr_en tracks (content only: tokens and UD annotation). Selection used the "
    "support protocol recorded in support_protocol; rank is frozen from the pooled confident "
    "support. No outcome label, user, time or partition was read."
)
CANNOT_CLAIM = (
    "A tag means the construct is present in the exercise sentence; it does not say what the "
    "student got wrong or why (spec 2: automatic classification does not prove a cognitive "
    "cause of an error).",
    "Multi-tag means several constructs are present, not that several were failed.",
    "Confidence is a rule-derived support score, not a calibrated probability.",
    "Subjects are language-specific in scope: a subject shared across languages does not imply "
    "equivalent difficulty or equivalent evidence quality across languages.",
    "The taxonomy is derived from SLAM sentence exercises; it has not been validated for STAPLE "
    "en-pt translation prompts (domain shift).",
    "No validation is claimed before the Gate B pilot review has been completed (AI-assisted "
    "independent review, not human ground truth).",
)


@dataclass
class DesignStats:
    """Per-track item counts and per-candidate item membership (item index sets)."""

    n_items: dict[str, int] = field(default_factory=dict)
    confident: dict[str, dict[str, set[int]]] = field(default_factory=dict)
    anysupport: dict[str, dict[str, set[int]]] = field(default_factory=dict)
    conflicts: dict[str, dict[str, int]] = field(default_factory=dict)
    lengths: dict[str, list[int]] = field(default_factory=dict)


def compute_design_stats(
    items_by_track: dict[str, Iterable[ItemContent]], candidates: Iterable[Candidate] = CANDIDATES
) -> DesignStats:
    cands = [c for c in candidates if c.id in RULES]
    stats = DesignStats()
    for track, items in items_by_track.items():
        lang = TRACK_LANGUAGE[track]
        conf: dict[str, set[int]] = {c.id: set() for c in cands}
        anys: dict[str, set[int]] = {c.id: set() for c in cands}
        conflicts: Counter[str] = Counter()
        lengths: list[int] = []
        n = 0
        seen: set[tuple[tuple[str, str, str, str, int], ...]] = set()
        for item in items:
            sentence = tuple((t.word, t.pos, t.morph, t.dep_label, t.dep_head) for t in item.tokens)
            if sentence in seen:  # the same sentence in another format is not a new design item
                continue
            seen.add(sentence)
            idx = n
            n += 1
            view = ItemView.from_content(item)
            lengths.append(len(item.tokens))
            for c in cands:
                if lang not in c.languages:
                    continue
                evs = RULES[c.id](view)
                score = confidence_of(evs)
                if score > 0.0:
                    anys[c.id].add(idx)
                    if score >= LOW_CONFIDENCE_THRESHOLD:
                        conf[c.id].add(idx)
                    if any(e.kind == "conflict" for e in evs):
                        conflicts[c.id] += 1
        stats.n_items[track] = n
        stats.confident[track] = conf
        stats.anysupport[track] = anys
        stats.conflicts[track] = dict(conflicts)
        stats.lengths[track] = lengths
    return stats


def jaccard(a: set[int], b: set[int]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass(frozen=True)
class Selection:
    included: tuple[SubjectSpec, ...]
    excluded: tuple[ExcludedCandidate, ...]
    redundancy_notes: tuple[str, ...]


def select_subjects(stats: DesignStats, candidates: Iterable[Candidate] = CANDIDATES) -> Selection:
    cands = [c for c in candidates if c.id in RULES]
    per: dict[str, dict[str, int]] = {}
    scope: dict[str, tuple[str, ...]] = {}
    pooled: dict[str, int] = {}
    excluded: dict[str, ExcludedCandidate] = {}

    def counts_of(c: Candidate) -> dict[str, int]:
        return {
            t: len(stats.confident[t][c.id])
            for t in stats.n_items
            if TRACK_LANGUAGE[t] in c.languages
        }

    for c in cands:
        counts = counts_of(c)
        per[c.id] = counts
        tracks = tuple(t for t in counts if counts[t] >= MIN_TRACK_ITEMS)
        scope[c.id] = tracks
        pooled[c.id] = sum(counts[t] for t in tracks)
        reason = ""
        if not c.interpretable:
            reason = f"not interpretable as a pedagogical construct: {c.exclusion_note}"
        elif not tracks:
            reason = f"no applicable track reaches {MIN_TRACK_ITEMS} supported items"
        elif pooled[c.id] < MIN_POOLED_ITEMS:
            reason = f"pooled support {pooled[c.id]} < {MIN_POOLED_ITEMS} items"
        if reason:
            excluded[c.id] = ExcludedCandidate(
                id=c.id, name=c.name, reason=reason, design_item_counts=counts
            )

    alive = [c for c in cands if c.id not in excluded]
    notes: list[str] = []
    changed = True
    while changed:
        changed = False
        for i, a in enumerate(alive):
            for b in alive[i + 1 :]:
                common = [t for t in scope[a.id] if t in scope[b.id]]
                if not common:
                    continue
                if all(
                    jaccard(stats.confident[t][a.id], stats.confident[t][b.id]) >= MAX_JACCARD
                    for t in common
                ):
                    drop = a if pooled[a.id] >= pooled[b.id] else b
                    keep = b if drop is a else a
                    notes.append(f"{drop.id} dropped: Jaccard >= {MAX_JACCARD} with {keep.id}")
                    excluded[drop.id] = ExcludedCandidate(
                        id=drop.id,
                        name=drop.name,
                        reason=f"redundant with {keep.id} (Jaccard >= {MAX_JACCARD})",
                        design_item_counts=per[drop.id],
                    )
                    alive.remove(drop)
                    changed = True
                    break
            if changed:
                break

    ordered = sorted(alive, key=lambda c: (pooled[c.id], c.id))
    specs: list[SubjectSpec] = []
    for rank, c in enumerate(ordered, start=1):
        langs = tuple(sorted({TRACK_LANGUAGE[t] for t in scope[c.id]}))
        specs.append(
            SubjectSpec(
                id=c.id,
                name=c.name,
                family=c.family,
                definition=c.definition,
                ud_evidence_rule=c.ud_evidence_rule,
                reviewer_criterion=c.reviewer_criterion,
                languages=langs,
                rank=rank,
                expected_coverage={
                    t: round(per[c.id][t] / stats.n_items[t], 4) for t in scope[c.id]
                },
                design_item_counts={t: per[c.id][t] for t in scope[c.id]},
                known_limitations=c.known_limitations,
                requires_dependencies=c.requires_dependencies,
            )
        )
    return Selection(
        included=tuple(specs),
        excluded=tuple(sorted(excluded.values(), key=lambda e: e.id)),
        redundancy_notes=tuple(notes),
    )


def build_taxonomy(selection: Selection) -> Taxonomy:
    return Taxonomy(
        taxonomy_version=TAXONOMY_VERSION,
        status="design-v1; not validated until Gate B (AI-assisted independent review)",
        created_by="Agent T (taxonomy and annotation engineer), milestone M1",
        method=METHOD,
        support_protocol={
            "min_track_items": MIN_TRACK_ITEMS,
            "min_pooled_items": MIN_POOLED_ITEMS,
            "max_jaccard": MAX_JACCARD,
            "confident_threshold": LOW_CONFIDENCE_THRESHOLD,
            "rank_rule": "ascending pooled confident support (rarest first), ties by id",
        },
        subjects=selection.included,
        excluded_candidates=selection.excluded,
        cannot_claim=CANNOT_CLAIM,
    )


def taxonomy_json(taxonomy: Taxonomy) -> str:
    return (
        json.dumps(taxonomy.model_dump(mode="json"), indent=2, sort_keys=True, ensure_ascii=True)
        + "\n"
    )


# ---------------------------------------------------------------------------- report


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def design_report(stats: DesignStats, selection: Selection, source_note: str) -> str:
    tracks = list(stats.n_items)
    lines = [
        "# Taxonomy design report (milestone M1, Agent T)",
        "",
        f"Generated by `taxonomy-design`. Items: {source_note}.",
        "Counts are distinct items (distinct token sequences); content only, no outcomes.",
        "A tag is *confident* when its rule support score is at least "
        f"{LOW_CONFIDENCE_THRESHOLD} (see `docs/taxonomy.md`).",
        "",
        "## 1. Items per track",
        "",
        "| track | items |",
        "| --- | --- |",
    ]
    for t in tracks:
        lines.append(f"| {t} | {stats.n_items[t]:,} |")
    lines += [
        "",
        "## 2. Support protocol",
        "",
        f"- a track joins a subject's scope with >= {MIN_TRACK_ITEMS} confident items;",
        f"- pooled confident support over the scope >= {MIN_POOLED_ITEMS} items;",
        f"- redundancy: Jaccard >= {MAX_JACCARD} on every common scope track drops the more "
        "frequent candidate;",
        "- rank = ascending pooled confident support, ties by id (frozen in the taxonomy file).",
        "",
        "## 3. Candidates: confident item counts per track",
        "",
        "`any` counts items where the rule fired at any support (including lexical-only and "
        "conflict); `conf` counts support >= threshold; `conflict` counts items whose best "
        "evidence contradicts itself (parser feature vs word form).",
        "",
        "| candidate | "
        + " | ".join(f"{t} conf (any/conflict)" for t in tracks)
        + " | pooled | verdict |",
        "| --- | " + " | ".join("---" for _ in tracks) + " | --- | --- |",
    ]
    included = {s.id: s for s in selection.included}
    excl = {e.id: e for e in selection.excluded}
    ordered = sorted(
        CANDIDATES,
        key=lambda c: (c.id not in included, included[c.id].rank if c.id in included else 0, c.id),
    )
    for c in ordered:
        if c.id not in RULES:
            continue
        cells = []
        for t in tracks:
            if TRACK_LANGUAGE[t] not in c.languages:
                cells.append("n/a")
                continue
            conf = len(stats.confident[t][c.id])
            anyn = len(stats.anysupport[t][c.id])
            conflict = stats.conflicts[t].get(c.id, 0)
            cells.append(f"{conf} ({_pct(conf, stats.n_items[t])}; {anyn}/{conflict})")
        if c.id in included:
            s = included[c.id]
            verdict = f"INCLUDED rank {s.rank}, scope {','.join(s.languages)}"
            pooled = str(sum(s.design_item_counts.values()))
        else:
            verdict = f"excluded: {excl[c.id].reason}"
            pooled = str(sum(excl[c.id].design_item_counts.values()))
        lines.append(f"| `{c.id}` | " + " | ".join(cells) + f" | {pooled} | {verdict} |")

    lines += ["", "## 4. Redundancy", ""]
    if selection.redundancy_notes:
        lines += [f"- {n}" for n in selection.redundancy_notes]
    else:
        lines.append(
            f"No pair of included candidates reached Jaccard >= {MAX_JACCARD} on every "
            "common track."
        )
    lines += [
        "",
        "Highest pairwise overlaps among included subjects (Jaccard, and the share of the "
        "rarer subject contained in the other), per track:",
        "",
    ]
    ids = [s.id for s in selection.included]
    for t in tracks:
        rows: list[tuple[float, str, str, float]] = []
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                sa, sb = stats.confident[t].get(a, set()), stats.confident[t].get(b, set())
                if not sa or not sb:
                    continue
                inter = len(sa & sb)
                rare = min(len(sa), len(sb))
                rows.append((jaccard(sa, sb), a, b, inter / rare))
        rows.sort(key=lambda r: (-r[0], r[1], r[2]))
        lines.append(f"**{t}**")
        lines.append("")
        lines.append("| A | B | Jaccard | share of the rarer one contained in the other |")
        lines.append("| --- | --- | --- | --- |")
        for jac, a, b, cont in rows[:8]:
            lines.append(f"| `{a}` | `{b}` | {jac:.3f} | {cont:.3f} |")
        lines.append("")

    lines += ["## 5. Coverage of the included taxonomy (design items)", ""]
    lines += [
        "| track | items | with >= 1 confident tag | none | tags per item (mean) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for t in tracks:
        covered: Counter[int] = Counter()
        for s in selection.included:
            for idx in stats.confident[t].get(s.id, set()):
                covered[idx] += 1
        n = stats.n_items[t]
        lines.append(
            f"| {t} | {n:,} | {len(covered):,} ({_pct(len(covered), n)}) | {n - len(covered):,} "
            f"({_pct(n - len(covered), n)}) | {sum(covered.values()) / n:.2f} |"
        )
    lines += [
        "",
        "Items without a confident tag are reported, never given a fabricated tag. "
        "`taxonomy-annotate` reports the final coverage including low-confidence tags.",
        "",
    ]
    return "\n".join(lines) + "\n"
