"""Decision-support, limitations and exercise-bank addendum documents (numbers from tables)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from buildarticle.data.c064 import master as ms
from buildarticle.data.c064.docs_build import md_table

TEXT = ("es>en", "en>es", "en>fr")


def _by_dir(rows: list[dict[str, str]], key: str = "direction_id") -> dict[str, dict[str, str]]:
    return {r[key]: r for r in rows}


def facts(out: Path) -> dict[str, dict[str, Any]]:
    census = _by_dir(ms.read_csv(out / "slam/direction_census.csv"))
    hist = ms.read_csv(out / "longitudinal/history_distributions.csv")
    bank = _by_dir(ms.read_csv(out / "staple/alternative_bank_feasibility.csv"), "slam_direction")
    dedup = _by_dir(ms.read_csv(out / "slam/prompt_deduplication_audit.csv"))
    listen_of = {"es>en": "audio_en>en", "en>es": "audio_es>es", "en>fr": "audio_fr>fr"}
    out_f: dict[str, dict[str, Any]] = {}
    for d in TEXT:
        c = census[d]
        lis = census[listen_of[d]]

        def h(metric: str, col: str, d: str = d) -> str:
            return next(
                r[col] for r in hist
                if r["direction_id"] == d and r["project_split"] == "all" and r["metric"] == metric
            )

        el = int(c["eligible_events"])
        discarded = int(lis["raw_records"])
        out_f[d] = {
            "track": c["track"],
            "eligible_events": el,
            "eligible_students": int(c["eligible_students"]),
            "unique_prompts": int(c["eligible_unique_prompts"]),
            "canonical_items": int(c["eligible_canonical_items"]),
            "content_keys": int(c["unique_content_keys"]),
            "discarded_listening_events": discarded,
            "discarded_share_of_track": round(discarded / (el + discarded), 4),
            "median_events": h("eligible_events_per_student", "median"),
            "median_days": h("observed_days_per_student", "median"),
            "first_day_median": h("first_eligible_relative_day", "median"),
            "bank": bank[d],
            "dedup": dedup[d],
        }
    return out_f


def decision_support(out: Path) -> str:
    f = facts(out)
    master = ms.master_rows(out)
    table = [
        {
            "direction": m["actual_linguistic_direction"],
            "track": m["track_population"],
            "raw events": m["raw_exercise_events"],
            "eligible": m["eligible_exercise_events"],
            "rate": m["eligibility_rate"],
            "students": m["eligible_students"],
            "canonical exercises": m["unique_canonical_exercises"],
            "authentic prompts": m["unique_authentic_prompts"],
            "median ev/student": m["median_events_per_student"],
            "median days/student": m["median_observed_days_per_student"],
            "STAPLE compatible": m["compatible_staple_exercises"],
        }
        for m in master
    ]
    blocks = []
    for d in TEXT:
        x = f[d]
        blocks.append(
            f"""### {d} (track {x['track']})
* Training volume that would remain: **{x['eligible_events']:,} eligible events** from **{x['eligible_students']:,} students**.
* Unique prompts that would eventually require classification: **{x['unique_prompts']:,}** (audit prompt-only keys);
  the reference-based C0.6 workload for this direction was {x['content_keys']:,} content keys, and {x['canonical_items']:,} canonical exercises exist.
* Historical information discarded: the same students' **{x['discarded_listening_events']:,} listening events**
  ({x['discarded_share_of_track']:.1%} of the track's events) have no text prompt.
* Prompts authentic: yes, `observed_original` for 100% of eligible events (documented by the dataset provider).
* Source-only classifier operationally viable: yes at the data level (every eligible event has an observed prompt and its language is verified).
* STAPLE compatible: **no** (0 exercises): STAPLE has only English -> hu/ja/ko/pt/vi.
* Alternative SLAM-internal bank: plausible in principle ({x['bank']['distinct_exercises_with_authentic_prompt']} distinct authentic prompts, one reference token sequence per item, {x['bank']['prompts_seen_in_all_three_project_splits']} prompts seen in all three project splits); requires exposure control and accepted-answer sets.
* Longitudinal: median {x['median_events']} eligible events and {x['median_days']} observed days per student; median first eligible day {x['first_day_median']}.
"""
        )
    return f"""# Decision support (supervisor) - NOT a decision

G1 belongs to the researcher. Nothing here selects, approves or freezes a direction.

## Master comparison
{md_table(table)}
Full table (all required columns): `analysis/master_direction_comparison.csv`; rankings (no composite
score): `analysis/candidate_rankings.csv`.

## Outcome of the prompt-availability gate (spec section 11)
* **Outcome A holds for every text direction**: original prompts are present and authentic
  (`observed_original`), documented by the SLAM 4.0 changelog. No prompt is a generated translation,
  and none had to be reconstructed.
* Listening events (471,472 events, the three tracks together) have no text prompt and are not
  eligible.
* **Exercise bank: Outcome D applies to STAPLE only.** No ordered direction in STAPLE equals any SLAM
  direction (STAPLE is English -> hu/ja/ko/pt/vi; SLAM text directions are es>en, en>es, en>fr).
  Whether a SLAM-internal bank is acceptable is a researcher decision.

## Candidate analysis
{chr(10).join(blocks)}
## Which answers differ by criterion (see `candidate_rankings.csv`)
* Eligible event volume and per-student history length (events and observed days) favour **es>en** (en_es track).
* Eligible students favour **en>es** (es_en track) by a small margin, but its histories are the
  shortest and mid-course (no train file).
* Unique authentic prompts favour **es>en**.
* STAPLE bank compatibility: all directions tie at 0.

## Verified facts
Counts in the tables; directions verified by text; prompts observed; STAPLE directions; split
integrity; exact reconciliation with the historical C0 identity (events and hashes).

## Methodological interpretations (not verified facts)
* The changelog statement is taken as evidence that prompts are the prompts the student saw; it
  cannot be independently authenticated from the files.
* Direction pooling across `lesson`/`practice`/`test` sessions and across the two text modalities is
  not decided here.
* The `max`-over-tokens outcome and its length effect are carried over unchanged.

## Unresolved uncertainties
* Whether a SLAM-internal bank is scientifically acceptable (exposure, accepted answers).
* Whether es_en histories (no train file) are usable.
* Licence of STAPLE (not stated locally); SLAM licence is CC BY-NC 4.0.

## Decisions reserved for the researcher (G1)
Direction, track/population, modalities, session types, history thresholds, bank source.
"""


def limitations(out: Path) -> str:
    return """# Limitations (G0)

1. Language identification uses small closed-class word lists; it verifies directions at the stratum
   level (>= 98% agreement among determinable texts) and is not an event-level classifier. Short texts
   are `undetermined` and inherit the stratum direction.
2. Authenticity of prompts rests on the SLAM release changelog; the files cannot prove it independently.
3. Outcome values were not inspected: eligibility "valid outcome" means structurally present labels
   (well-formed `0/1` only for project-train students).
4. `days` is relative time without absolute dates; study days = distinct `floor(days)`; ties inside
   sessions are not ordered by the data.
5. The es_en train partition is missing locally; its histories are mid-course by construction.
6. The `max`-over-tokens exercise outcome and its length effect are inherited, not re-derived.
7. STAPLE has no students, timestamps or outcomes; its language checks are heuristic.
8. Quantities describe the local files only; they do not generalise to other SLAM releases.
9. The recomputation by agent A5 used a separate implementation but the same raw files and the same
   conceptual definitions; it can catch coding errors, not a wrong definition.
10. The ZIP does not contain the raw datasets: recomputing the summaries from the bundled tables is
    possible without them; recounting the corpus needs `datasets/` in the repository.
"""


def staple_addendum(out: Path) -> str:
    comp = [
        r for r in ms.read_csv(out / "staple/slam_staple_compatibility.csv")
        if r["slam_direction"] in TEXT
    ]
    bank = ms.read_csv(out / "staple/alternative_bank_feasibility.csv")
    return f"""

---

# Supervisor addendum: SLAM x STAPLE compatibility and alternative bank

STAPLE is English -> {{hu, ja, ko, pt, vi}} locally (agent A4). SLAM text directions are es>en,
en>es, en>fr. **No STAPLE pair has the same ordered direction as any SLAM direction.**
`en>es` and `en>fr` share only the prompt language with STAPLE; their response languages differ, so
they are not the same ordered direction. STAPLE contains neither Spanish nor French.

{md_table(comp, ["slam_direction", "staple_direction", "exact_direction_match", "same_prompt_language", "same_response_language", "compatible_exercise_count", "staple_prompts_also_in_slam_prompts_casefold_nopunct_informational"])}
The last column is informational only (English prompt texts that coincide after case/punctuation
folding); coinciding prompts do not make the exercises compatible because the response language
differs.

## Alternative bank from existing SLAM items (feasibility only; nothing is built)
{md_table(bank, ["slam_direction", "distinct_exercises_with_authentic_prompt", "distinct_canonical_items", "distinct_content_keys", "exercises_with_valid_reference_pct", "references_per_prompt_median", "references_per_prompt_max", "prompts_with_more_than_one_distinct_reference", "prompts_available_in_both_modalities", "prompts_seen_in_all_three_project_splits", "test_split_events_whose_prompt_also_occurs_in_train_split_events", "test_split_events"])}
* References: SLAM provides one ordered token sequence per item (the response alignment), not an
  accepted-answer set with weights as STAPLE does; grading free-form answers would need extra data.
* Exposure/leakage: most prompts were practised by several dataset students and many appear in more
  than one student split (counts in the table); reusing them as a recommendation bank re-exposes
  evaluation material and would require a different protocol (bank items separated from evaluation
  items).
* No translation was generated and no production bank was constructed.
"""
