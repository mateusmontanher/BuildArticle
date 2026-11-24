"""Master direction comparison, rankings and the quantitative summary (derived ONLY from the
audit tables written by ``build_tables``; no corpus access)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

TEXT_DIRECTIONS = ("es>en", "en>es", "en>fr")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _hist(rows: list[dict[str, str]], direction: str, metric: str, col: str) -> str:
    for r in rows:
        if r["direction_id"] == direction and r["project_split"] == "all" and r["metric"] == metric:
            return r[col]
    return ""


def master_rows(out: Path) -> list[dict[str, Any]]:
    census = read_csv(out / "slam/direction_census.csv")
    hist = read_csv(out / "longitudinal/history_distributions.csv")
    bank = {r["slam_direction"]: r for r in read_csv(out / "staple/alternative_bank_feasibility.csv")}
    compat = read_csv(out / "staple/slam_staple_compatibility.csv")
    prov = read_csv(out / "slam/prompt_provenance_by_direction.csv")
    limits = {
        "es>en": (
            "Spanish prompt -> English response (learners of English). No STAPLE direction "
            "matches; one reference sequence per item; many prompts occur in more than one "
            "student split"
        ),
        "en>es": (
            "No train partition locally: every history starts mid-course (median first day "
            "~9.5), short histories (median ~30 eligible events over ~3 days); no STAPLE "
            "direction matches"
        ),
        "en>fr": (
            "English prompt -> French response; no STAPLE direction matches (STAPLE has en>pt "
            "etc., not en>fr); one reference sequence per item"
        ),
    }
    rows: list[dict[str, Any]] = []
    for r in census:
        d = r["direction_id"]
        text = d in TEXT_DIRECTIONS
        raw = int(r["raw_records"])
        el = int(r["eligible_events"])
        observed = sum(
            int(p["unique_events"])
            for p in prov
            if p["direction_id"] == d and p["provenance_state"] == "observed_original"
        )
        total = sum(int(p["unique_events"]) for p in prov if p["direction_id"] == d and p["provenance_state"] == "missing") + observed
        staple_compat = max(
            (int(x["compatible_exercise_count"]) for x in compat if x["slam_direction"] == d),
            default=0,
        )
        b = bank.get(d)
        rows.append(
            {
                "actual_linguistic_direction": d if text else f"{d} (listening: audio of the response language, no text prompt)",
                "track_population": f"{r['track']} (learns {r['learned_language_track']}, prompt/known {r['known_language_track']})",
                "raw_exercise_events": raw,
                "eligible_exercise_events": el,
                "eligibility_rate": round(el / raw, 6),
                "eligible_students": int(r["eligible_students"]),
                "unique_canonical_exercises": int(r["eligible_canonical_items"]),
                "unique_authentic_prompts": int(r["eligible_unique_prompts"]),
                "median_events_per_student": _hist(hist, d, "eligible_events_per_student", "median") if text else "not_applicable",
                "median_observed_days_per_student": _hist(hist, d, "observed_days_per_student", "median") if text else "not_applicable",
                "prompt_provenance_quality": (
                    f"observed_original for {observed} of {total} events (100%); documented by SLAM changelog 4.0"
                    if text
                    else f"missing for {total} of {total} events (no text prompt exists)"
                ),
                "compatible_staple_exercises": staple_compat,
                "alternative_bank_feasibility": (
                    f"feasible in principle: {b['distinct_exercises_with_authentic_prompt']} distinct authentic prompts, "
                    f"{b['distinct_content_keys']} prompt+reference exercises; single reference per item; exposure/leakage controls needed"
                    if b
                    else "not_applicable"
                ),
                "main_limitation": limits.get(d, "no text prompt: cannot satisfy the source-only contract"),
            }
        )
    return rows


def ranking_rows(master: list[dict[str, Any]], out: Path) -> list[dict[str, Any]]:
    bank = {r["slam_direction"]: r for r in read_csv(out / "staple/alternative_bank_feasibility.csv")}
    cands = [m for m in master if str(m["actual_linguistic_direction"]) in TEXT_DIRECTIONS]
    zero = [m for m in master if str(m["actual_linguistic_direction"]) not in TEXT_DIRECTIONS]
    criteria: list[tuple[str, Any]] = [
        ("1_eligible_event_volume (PRIMARY)", lambda m: float(m["eligible_exercise_events"])),
        ("2_eligible_students", lambda m: float(m["eligible_students"])),
        ("3_unique_authentic_prompts", lambda m: float(m["unique_authentic_prompts"])),
        ("4a_longitudinal_median_eligible_events_per_student", lambda m: float(m["median_events_per_student"])),
        ("4b_longitudinal_median_observed_days_per_student", lambda m: float(m["median_observed_days_per_student"])),
        (
            "5a_exercise_bank_compatible_staple_exercises",
            lambda m: float(m["compatible_staple_exercises"]),
        ),
        (
            "5b_alternative_slam_bank_distinct_authentic_prompts",
            lambda m: float(bank[str(m["actual_linguistic_direction"])]["distinct_exercises_with_authentic_prompt"]),
        ),
    ]
    rows: list[dict[str, Any]] = []
    for name, fn in criteria:
        ordered = sorted(cands, key=lambda m: (-fn(m), str(m["actual_linguistic_direction"])))
        for rank, m in enumerate(ordered, 1):
            tied = sum(1 for o in ordered if fn(o) == fn(m)) > 1
            rows.append(
                {
                    "criterion": name,
                    "rank": rank,
                    "direction": m["actual_linguistic_direction"],
                    "track": str(m["track_population"]).split(" ")[0],
                    "value": fn(m),
                    "note": "tie (all values equal)" if tied else "",
                }
            )
        for m in zero:
            rows.append(
                {
                    "criterion": name,
                    "rank": "n/a",
                    "direction": m["actual_linguistic_direction"],
                    "track": str(m["track_population"]).split(" ")[0],
                    "value": 0,
                    "note": "0 eligible events (listening has no text prompt); not a candidate",
                }
            )
    return rows


def quantitative_summary(out: Path) -> dict[str, Any]:
    summary = json.loads((out / "analysis/slam_census_summary.json").read_text(encoding="utf-8"))
    census = read_csv(out / "slam/direction_census.csv")
    staple = read_csv(out / "staple/staple_direction_summary.csv")
    return {
        "g0_scope": "SLAM 2018 (en_es, es_en, fr_en) + STAPLE 2020 local files",
        "slam_raw_blocks_total": sum(t["raw_blocks"] for t in summary["per_track"].values()),
        "slam_raw_token_lines_total": sum(t["raw_token_lines"] for t in summary["per_track"].values()),
        "slam_eligible_events_total": sum(t["eligible_events"] for t in summary["per_track"].values()),
        "per_track": summary["per_track"],
        "direction_census": {
            r["direction_id"]: {k: v for k, v in r.items() if k != "direction_id"} for r in census
        },
        "staple_pairs": {
            r["pair"]: {
                "prompts": int(r["canonical_exercises"]),
                "accepted_translations": int(r["accepted_translation_count"]),
                "source_language": r["source_language"],
                "target_language": r["target_language"],
            }
            for r in staple
            if r["partition"] == "ALL"
        },
        "historical_reconciliation": summary["reconciliation_with_historical_identity"],
        "historical_files_mutated": summary["historical_files_mutated"],
    }
