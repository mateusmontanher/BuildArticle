"""Materialize the SLAM G1 tables and aggregate counts from a :class:`Selection`.

Pure functions: no file is written here except through :mod:`identity` writers called by
:func:`write_slam_artifacts`. No outcome of a validation/test student exists in any structure.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident
from buildarticle.data.c064.g1.stream import Ev, Selection
from buildarticle.data.slam.ids import attempt_id

PART_NAMES = k.SLAM_PARTITIONS


def _prov(parts: set[int]) -> str:
    names = "+".join(PART_NAMES[i] for i in sorted(parts))
    return f"slam-2018/{k.SLAM_RELEASE}/{k.SLAM_TRACK}/partitions={names}/field=# prompt:"


def sorted_events(sel: Selection, events: list[Ev]) -> list[Ev]:
    """Deterministic order: pseudonymous student, then original per-student order."""
    refs = sel.user_refs
    return sorted(events, key=lambda e: (refs[e.user], e.order))


def event_rows(sel: Selection, events: list[Ev]) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    for e in events:
        it = sel.idents[e.ident]
        rows.append(
            (
                attempt_id(sel.track, e.native_id),
                sel.user_refs[e.user],
                it.chash,
                it.pkey,
                sel.track,
                k.SLAM_DIRECTION,
                e.fmt,
                e.session,
                PART_NAMES[e.part],
                e.split,
                e.days_raw,
                e.order,
                int(e.tie),
                e.line,
            )
        )
    return rows


def catalog_and_prompts(
    sel: Selection, events: list[Ev]
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]], dict[str, Any]]:
    """``(catalog rows, item->prompt rows, prompt inventory rows, stats)``."""
    item_variants: dict[int, set[int]] = defaultdict(set)
    item_parts: dict[int, set[int]] = defaultdict(set)
    prompt_variants: dict[str, set[int]] = defaultdict(set)
    prompt_parts: dict[str, set[int]] = defaultdict(set)
    prompt_items: dict[str, set[int]] = defaultdict(set)
    p_events: Counter[str] = Counter()
    p_events_split: Counter[tuple[str, str]] = Counter()
    p_items_split: dict[tuple[str, str], set[int]] = defaultdict(set)
    prompt_norm: dict[str, str] = {}
    for e in events:
        it = sel.idents[e.ident]
        item_variants[e.ident].add(e.rp)
        item_parts[e.ident].add(e.part)
        prompt_variants[it.pkey].add(e.rp)
        prompt_parts[it.pkey].add(e.part)
        prompt_items[it.pkey].add(e.ident)
        p_events[it.pkey] += 1
        p_events_split[(it.pkey, e.split)] += 1
        p_items_split[(it.pkey, e.split)].add(e.ident)
        prompt_norm[it.pkey] = it.normalized_prompt
    catalog: list[tuple[Any, ...]] = []
    mapping: list[tuple[Any, ...]] = []
    for ix in sorted(item_variants, key=lambda i: sel.idents[i].chash):
        it = sel.idents[ix]
        original = min(sel.raw_prompts[r] for r in item_variants[ix])
        catalog.append(
            (
                it.chash,
                it.content_key,
                it.pkey,
                original,
                it.normalized_prompt,
                k.SLAM_PROMPT_LANGUAGE,
                k.SLAM_RESPONSE_LANGUAGE,
                k.SLAM_DIRECTION,
                it.reference_answer,
                it.reference_token_count,
                it.modality,
                "observed_original",
                _prov(item_parts[ix]),
            )
        )
        mapping.append((it.chash, it.pkey))
    prompts: list[tuple[Any, ...]] = []
    for pkey in sorted(prompt_variants):
        original = min(sel.raw_prompts[r] for r in prompt_variants[pkey])
        prompts.append(
            (
                "slam",
                pkey,
                k.SLAM_PROMPT_LANGUAGE,
                original,
                prompt_norm[pkey],
                k.SLAM_DIRECTION,
                len(prompt_items[pkey]),
                p_events[pkey],
                *(p_events_split[(pkey, s)] for s in k.PROJECT_SPLITS),
                *(len(p_items_split[(pkey, s)]) for s in k.PROJECT_SPLITS),
                len(prompt_variants[pkey]),
                _prov(prompt_parts[pkey]),
            )
        )
    stats = {
        "catalog_items": len(catalog),
        "prompts": len(prompts),
        "prompts_with_multiple_items": sum(1 for v in prompt_items.values() if len(v) > 1),
        "max_items_per_prompt": max((len(v) for v in prompt_items.values()), default=0),
        "prompts_with_multiple_raw_variants": sum(
            1 for v in prompt_variants.values() if len(v) > 1
        ),
        "items_with_multiple_raw_variants": sum(1 for v in item_variants.values() if len(v) > 1),
    }
    return catalog, mapping, prompts, stats


def outcome_rows(sel: Selection, events: list[Ev]) -> list[tuple[Any, ...]]:
    return [(attempt_id(sel.track, e.native_id), e.y) for e in events if e.split == "train"]


def write_slam_artifacts(
    sel: Selection, events: list[Ev], out: Path
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Write every SLAM artifact; return ``(name -> digests, identity stats)``."""
    ordered = sorted_events(sel, events)
    catalog, mapping, prompts, stats = catalog_and_prompts(sel, ordered)
    results: dict[str, dict[str, Any]] = {}
    rows_by_split = {s: [e for e in ordered if e.split == s] for s in k.PROJECT_SPLITS}
    spec: dict[str, tuple[tuple[str, ...], list[tuple[Any, ...]]]] = {
        "slam_exercise_catalog": (k.CATALOG_COLUMNS, catalog),
        "slam_item_prompt_map": (k.MAP_COLUMNS, mapping),
        "slam_prompt_inventory": (
            (*k.INVENTORY_COMMON, *k.SLAM_INVENTORY_EXTRA),
            prompts,
        ),
        "slam_train_outcomes": (k.OUTCOME_COLUMNS, outcome_rows(sel, ordered)),
    }
    for split in k.PROJECT_SPLITS:
        spec[f"slam_events_{split}"] = (k.EVENT_COLUMNS, event_rows(sel, rows_by_split[split]))
    for name, (cols, rows) in spec.items():
        digest = ident.write_csv_gz(out / k.ARTIFACTS[name], cols, rows)
        digest["rows"] = len(rows)
        results[name] = digest
    return results, stats


# --------------------------------------------------------------------------- aggregate tables


def _split_sets(sel: Selection, events: list[Ev]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for s in (*k.PROJECT_SPLITS, "union"):
        evs = events if s == "union" else [e for e in events if e.split == s]
        idents = {e.ident for e in evs}
        out[s] = {
            "events": evs,
            "students": {e.user for e in evs},
            "items": idents,
            "content_keys": {sel.idents[i].content_key for i in idents},
            "prompts": {sel.idents[i].pkey for i in idents},
        }
    return out


def aggregate_tables(sel: Selection, events: list[Ev]) -> dict[str, Any]:
    sets = _split_sets(sel, events)
    split_rows: list[dict[str, Any]] = []
    for s in (*k.PROJECT_SPLITS, "union"):
        d = sets[s]
        evs: list[Ev] = d["events"]
        mod = Counter(e.fmt for e in evs)
        ses = Counter(e.session for e in evs)
        split_rows.append(
            {
                "split": s,
                "metadata_eligible_events": len(evs),
                "supervised_training_examples": sum(1 for e in evs if e.y >= 0),
                "students": len(d["students"]),
                "canonical_exercises": len(d["items"]),
                "content_keys": len(d["content_keys"]),
                "unique_prompts": len(d["prompts"]),
                **{f"{m}_events": mod.get(m, 0) for m in k.INCLUDED_MODALITIES},
                **{f"session_{x}_events": ses.get(x, 0) for x in k.INCLUDED_SESSION_TYPES},
                "events_other_session_type": sum(
                    n for x, n in ses.items() if x not in k.INCLUDED_SESSION_TYPES
                ),
            }
        )
    modality_rows = [
        {"modality": m, "split": s, "events": sum(1 for e in sets[s]["events"] if e.fmt == m)}
        for m in k.INCLUDED_MODALITIES
        for s in (*k.PROJECT_SPLITS, "union")
    ]
    session_rows = [
        {
            "modality": m,
            "session_type": x,
            "split": s,
            "events": sum(1 for e in sets[s]["events"] if e.fmt == m and e.session == x),
        }
        for m in k.INCLUDED_MODALITIES
        for x in k.INCLUDED_SESSION_TYPES
        for s in (*k.PROJECT_SPLITS, "union")
    ]
    direction_rows = [
        {
            "track": sel.track,
            "direction": k.SLAM_DIRECTION,
            "g0_direction_id": k.SLAM_DIRECTION_G0_ID,
            "modality": m,
            "stratum_direction_verified": (
                str(sel.verified_formats[m]).lower()
                if m in sel.verified_formats
                else "not_applicable_no_text_prompt"
            ),
            "events_with_prompt_text": sel.language_evidence[m].get("events_with_prompt_text", 0),
            **{
                f"prompt_{lang}": sel.language_evidence[m].get(f"prompt_{lang}", 0)
                for lang in ("en", "es", "fr", "undetermined")
            },
            **{
                f"response_{lang}": sel.language_evidence[m].get(f"response_{lang}", 0)
                for lang in ("en", "es", "fr", "undetermined")
            },
            "eligible_events": sum(1 for e in events if e.fmt == m),
        }
        for m in (*k.INCLUDED_MODALITIES, *k.EXCLUDED_MODALITIES)
    ]
    # cross-split overlap (metadata only)
    overlap_rows: list[dict[str, Any]] = []
    pairs = [("train", "validation"), ("train", "test"), ("validation", "test")]
    for kind in ("students", "items", "content_keys", "prompts"):
        for a, b in pairs:
            overlap_rows.append(
                {
                    "entity": {"items": "canonical_exercises", "prompts": "unique_prompts"}.get(
                        kind, kind
                    ),
                    "split_a": a,
                    "split_b": b,
                    "shared": len(sets[a][kind] & sets[b][kind]),
                    "size_a": len(sets[a][kind]),
                    "size_b": len(sets[b][kind]),
                    "shared_share_of_smaller": round(
                        len(sets[a][kind] & sets[b][kind])
                        / max(1, min(len(sets[a][kind]), len(sets[b][kind]))),
                        6,
                    ),
                }
            )
        triple = sets["train"][kind] & sets["validation"][kind] & sets["test"][kind]
        in_multi = len(
            (sets["train"][kind] & sets["validation"][kind])
            | (sets["train"][kind] & sets["test"][kind])
            | (sets["validation"][kind] & sets["test"][kind])
        )
        overlap_rows.append(
            {
                "entity": {"items": "canonical_exercises", "prompts": "unique_prompts"}.get(
                    kind, kind
                ),
                "split_a": "all_three",
                "split_b": "",
                "shared": len(triple),
                "size_a": len(sets["union"][kind]),
                "size_b": "",
                "shared_share_of_smaller": "",
                "in_more_than_one_split": in_multi,
            }
        )
    # provider partition vs frozen split correspondence (metadata only)
    corr = Counter((e.split, PART_NAMES[e.part]) for e in events)
    corr_rows = [
        {"frozen_split": s, "provider_partition": p, "events": corr.get((s, p), 0)}
        for s in k.PROJECT_SPLITS
        for p in PART_NAMES
    ]
    # histories (metadata only: counts of eligible events per student)
    per_student: Counter[int] = Counter(e.user for e in events)
    hist_rows = []
    for s in (*k.PROJECT_SPLITS, "union"):
        counts = sorted(per_student[u] for u in sets[s]["students"])
        hist_rows.append(
            {
                "split": s,
                "students": len(counts),
                "students_with_single_event": sum(1 for c in counts if c == 1),
                "min_events": counts[0] if counts else "",
                "median_events": counts[len(counts) // 2] if counts else "",
                "max_events": counts[-1] if counts else "",
            }
        )
    tie_students = len({e.user for e in events if e.tie})
    # maximal runs of consecutive ELIGIBLE events of one student sharing the same 'days' string
    run_sizes: list[int] = []
    cur_user, cur_days, cur_n = -1, "", 0
    for e in sorted(events, key=lambda x: (x.user, x.order)):
        if e.user == cur_user and e.days_raw == cur_days:
            cur_n += 1
        else:
            if cur_n > 1:
                run_sizes.append(cur_n)
            cur_user, cur_days, cur_n = e.user, e.days_raw, 1
    if cur_n > 1:
        run_sizes.append(cur_n)
    eligible_chain_ties = 0
    prev_user, prev_days = -1, ""
    for e in sorted(events, key=lambda x: (x.user, x.order)):
        if e.user == prev_user and e.days_raw == prev_days:
            eligible_chain_ties += 1
        prev_user, prev_days = e.user, e.days_raw
    tie_row = {
        "events_with_days_equal_to_previous_block": sum(1 for e in events if e.tie),
        "events_with_days_equal_to_previous_eligible_event": eligible_chain_ties,
        "students_with_at_least_one_tie": tie_students,
        "eligible_event_runs_with_identical_days": len(run_sizes),
        "eligible_events_in_such_runs": sum(run_sizes),
        "max_run_length": max(run_sizes, default=0),
        "ordering_rule": "provider file order train->dev->test (verified non-decreasing in days); "
        "intra-run order cannot be verified beyond file order and is flagged, not re-ordered",
    }
    # exclusion funnel
    splits_all = (*k.PROJECT_SPLITS, "unassigned")
    funnel_rows = []
    stages = ("total_raw_blocks", *(s for s in _stages()))
    for st in stages:
        row: dict[str, Any] = {"stage": st}
        for sp in splits_all:
            row[sp] = sel.funnel.get((sp, st), 0)
        row["total"] = sum(row[sp] for sp in splits_all)
        funnel_rows.append(row)
    reason_rows = []
    from buildarticle.data.c064.g1.stream import REASONS

    for r in REASONS:
        row = {"reason_non_exclusive": r}
        for sp in splits_all:
            row[sp] = sel.reasons.get((sp, r), 0)
        row["total"] = sum(row[sp] for sp in splits_all)
        reason_rows.append(row)
    raw_rows = [
        {"frozen_split": sp, "provider_partition": p, "format": f, "raw_blocks": n}
        for (sp, p, f), n in sorted(sel.raw_blocks.items())
    ]
    counts_by_split = {
        s: {kk: vv for kk, vv in split_rows[i].items() if kk != "split"}
        for i, s in enumerate((*k.PROJECT_SPLITS, "union"))
    }
    return {
        "split_counts": split_rows,
        "modality_counts": modality_rows,
        "session_counts": session_rows,
        "direction_counts": direction_rows,
        "cross_split_overlap": overlap_rows,
        "provider_partition_correspondence": corr_rows,
        "student_history_summary": hist_rows,
        "chronology_ties": [tie_row],
        "exclusion_funnel": funnel_rows,
        "exclusion_counts": reason_rows,
        "raw_blocks_by_split_partition_format": raw_rows,
        "counts_by_split": {s: v for s, v in counts_by_split.items() if s != "union"},
        "union_counts": counts_by_split["union"],
        "students_in_multiple_splits": len(
            (sets["train"]["students"] & sets["validation"]["students"])
            | (sets["train"]["students"] & sets["test"]["students"])
            | (sets["validation"]["students"] & sets["test"]["students"])
        ),
    }


def _stages() -> tuple[str, ...]:
    from buildarticle.data.c064.g1.stream import FUNNEL_STAGES

    return FUNNEL_STAGES
