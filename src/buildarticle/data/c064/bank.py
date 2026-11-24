"""SLAM x STAPLE compatibility matrix and alternative (SLAM-internal) exercise-bank feasibility.

Feasibility only: no bank is built, nothing is translated, nothing is classified.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Final

from buildarticle.data.c064.analysis import Ev, pct
from buildarticle.data.c064.slam_census import Census
from buildarticle.data.identity.canonicalization import normalize

STAPLE_PAIRS: Final = ("en_hu", "en_ja", "en_ko", "en_pt", "en_vi")
_PUNCT: Final = re.compile(r"[^\w\s]", re.UNICODE)


def fold(text: str) -> str:
    """Comparison form for the informational prompt-overlap count (casefold, no punctuation)."""
    return " ".join(_PUNCT.sub(" ", normalize(text).casefold()).split())


def read_staple_summary(path: Path) -> dict[str, dict[str, str]]:
    """``pair -> ALL row`` of agent A4's ``staple_direction_summary.csv``."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["pair"]: r for r in csv.DictReader(fh) if r["partition"] == "ALL"}


def staple_prompt_texts(datasets: Path, pairs: tuple[str, ...] = STAPLE_PAIRS) -> dict[str, set[str]]:
    """Normalised English prompt texts per pair from the canonical (non-blind) gold files."""
    out: dict[str, set[str]] = {}
    for pair in pairs:
        texts: set[str] = set()
        for part, date in (("train", "2020-01-13"), ("dev", "2020-02-20"), ("test", "2020-02-20")):
            path = datasets / "staple-2020" / pair / f"{part}.{pair}.{date}.gold.txt"
            previous_blank = True
            with path.open("rb") as fh:
                for raw in fh:
                    line = raw.decode("utf-8").rstrip("\r\n")
                    if not line.strip():
                        previous_blank = True
                        continue
                    if previous_blank and line.startswith("prompt_") and "|" in line:
                        texts.add(fold(line.split("|", 1)[1]))
                    previous_blank = False
        out[pair] = texts
    return out


def compatibility_rows(
    summary: dict[str, dict[str, str]],
    slam_dirs: list[dict[str, Any]],
    prompt_overlap: dict[tuple[str, str], int],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sd in slam_dirs:
        s_prompt, s_resp = sd["actual_prompt_language"], sd["actual_response_language"]
        text_direction = not str(s_prompt).startswith("audio_")
        for pair in STAPLE_PAIRS:
            st = summary[pair]
            t_prompt, t_resp = st["source_language"], st["target_language"]
            exact = text_direction and (s_prompt, s_resp) == (t_prompt, t_resp)
            same_prompt = text_direction and s_prompt == t_prompt
            same_resp = text_direction and s_resp == t_resp
            if not text_direction:
                limitation = (
                    "listening has no text prompt (audio of the response language); a "
                    "same-language transcription task is not a translation direction"
                )
            elif exact:
                limitation = "exact ordered direction; modality and task semantics still differ"
            elif same_prompt:
                limitation = (
                    "same prompt language but a different response language: not the same ordered "
                    "direction (response-language proficiency differs)"
                )
            else:
                limitation = "neither prompt language nor response language matches"
            rows.append(
                {
                    "slam_direction": sd["direction_id"],
                    "slam_track": sd["track"],
                    "staple_direction": f"{t_prompt}>{t_resp}",
                    "staple_pair": pair,
                    "exact_direction_match": str(exact).lower(),
                    "same_prompt_language": str(same_prompt).lower(),
                    "same_response_language": str(same_resp).lower(),
                    "reference_availability": (
                        f"STAPLE: {st['exercises_with_designated_reference']} of "
                        f"{st['canonical_exercises']} exercises have a designated reference "
                        f"({st['accepted_translation_count']} accepted translations); SLAM: one "
                        "ordered reference token sequence per item (no accepted-answer set)"
                    ),
                    "task_modality_compatibility": (
                        "not_applicable"
                        if not text_direction
                        else "partial: STAPLE = free typed translation with weighted accepted "
                        "answers; SLAM = reverse_translate (typed) and reverse_tap (tile bank)"
                    ),
                    "compatible_exercise_count": (
                        int(st["canonical_exercises"]) if exact else 0
                    ),
                    "staple_exercises_sharing_prompt_language_informational": (
                        int(st["canonical_exercises"]) if same_prompt else 0
                    ),
                    "staple_prompts_also_in_slam_prompts_casefold_nopunct_informational": (
                        prompt_overlap.get((sd["direction_id"], pair), "") if same_prompt else ""
                    ),
                    "remaining_limitations": limitation,
                }
            )
    return rows


def alternative_bank_rows(c: Census, evs: list[Ev]) -> list[dict[str, Any]]:
    """Feasibility of using SLAM's own eligible exercises as a (non-production) exercise bank."""
    by_dir: dict[tuple[str, str], list[Ev]] = defaultdict(list)
    for v in evs:
        if v.eligible:
            by_dir[(v.direction, v.e.track)].append(v)
    rows: list[dict[str, Any]] = []
    for (direction, track), vs in sorted(by_dir.items()):
        pk_refs: dict[str, set[tuple[str, ...]]] = defaultdict(set)
        pk_fmts: dict[str, set[str]] = defaultdict(set)
        pk_splits: dict[str, set[str]] = defaultdict(set)
        pk_users: dict[str, set[int]] = defaultdict(set)
        for v in vs:
            assert v.pkey is not None
            pk_refs[v.pkey].add(tuple(t[0] for t in c.items[v.e.item_idx][2]))
            pk_fmts[v.pkey].add(v.e.fmt)
            pk_splits[v.pkey].add(v.split)
            pk_users[v.pkey].add(v.e.user)
        n_ref = sorted(len(r) for r in pk_refs.values())
        n_students = sorted(len(u) for u in pk_users.values())
        test_events = [v for v in vs if v.split == "test"]
        train_keys = {v.pkey for v in vs if v.split == "train"}
        leak = sum(1 for v in test_events if v.pkey in train_keys)
        rows.append(
            {
                "slam_direction": direction,
                "slam_track": track,
                "distinct_exercises_with_authentic_prompt": len(pk_refs),
                "distinct_canonical_items": len({v.chash for v in vs}),
                "distinct_content_keys": len({v.ckey for v in vs if v.ckey}),
                "exercises_with_valid_reference_pct": round(
                    100 * sum(v.canonical_status == "classifiable" for v in vs) / len(vs), 3
                ),
                "references_per_prompt_median": pct(n_ref, 0.5),
                "references_per_prompt_max": n_ref[-1],
                "prompts_with_more_than_one_distinct_reference": sum(1 for x in n_ref if x > 1),
                "prompts_available_in_both_modalities": sum(1 for f in pk_fmts.values() if len(f) > 1),
                "prompts_seen_by_students_in_more_than_one_project_split": sum(
                    1 for s in pk_splits.values() if len(s) > 1
                ),
                "prompts_seen_in_all_three_project_splits": sum(
                    1 for s in pk_splits.values() if len(s) == 3
                ),
                "students_per_prompt_median": pct(n_students, 0.5),
                "students_per_prompt_max": n_students[-1],
                "test_split_events_whose_prompt_also_occurs_in_train_split_events": leak,
                "test_split_events": len(test_events),
                "modality_compatibility": (
                    "reverse_translate (typed) and reverse_tap (tile bank); both L1 text -> L2 text"
                ),
                "exposure_and_leakage_risk": (
                    "most prompts were practised by several dataset students and many appear in "
                    "more than one student split (counts in this row); a recommendation bank "
                    "built from these prompts re-exposes items already seen in the evaluation data"
                ),
                "needs_different_scientific_protocol": (
                    "yes: item-level exposure control, separate bank vs evaluation items, and "
                    "accepted-answer sets for grading would be required"
                ),
                "additional_data_required": (
                    "accepted-answer sets (SLAM has one ordered reference per item); no extra "
                    "prompts needed"
                ),
                "feasibility_note": "feasibility only; no bank is constructed in G0",
            }
        )
    return rows


def prompt_overlap(
    evs: list[Ev], c: Census, staple_texts: dict[str, set[str]]
) -> dict[tuple[str, str], int]:
    slam_texts: dict[str, set[str]] = defaultdict(set)
    for v in evs:
        if v.eligible:
            slam_texts[v.direction].add(fold(c.prompts[v.e.prompt_idx]))
    out: dict[tuple[str, str], int] = {}
    for direction, texts in slam_texts.items():
        for pair, st in staple_texts.items():
            out[(direction, pair)] = len(texts & st)
    return out
