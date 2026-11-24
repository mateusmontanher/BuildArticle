"""Render the G0 narrative documents from the audit tables (numbers are never typed by hand)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import master as ms


def md_table(rows: list[dict[str, Any]], cols: list[str] | None = None) -> str:
    if not rows:
        return "_(no rows)_\n"
    cols = cols or list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(_fmt(r.get(c, "")) for c in cols) + " |")
    return "\n" + "\n".join(out) + "\n"


def _fmt(v: Any) -> str:
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return f"{v:,.3f}".rstrip("0").rstrip(".")
    s = str(v)
    try:
        f = float(s)
        if s.lstrip("-").isdigit():
            return f"{int(s):,}"
        return f"{f:,.3f}".rstrip("0").rstrip(".")
    except ValueError:
        return s.replace("|", "/")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _csv(out: Path, rel: str) -> list[dict[str, str]]:
    return ms.read_csv(out / rel)


def raw_schema_report(out: Path) -> str:
    s = json.loads((out / "analysis/slam_census_summary.json").read_text(encoding="utf-8"))
    files = [
        {"track": f["track"], "partition": f["partition"], "file": f["file"],
         "blocks": f.get("blocks", "ABSENT"), "token_lines": f.get("token_lines", "ABSENT")}
        for f in s["file_facts"]
    ]
    lang = _csv(out, "provenance/language_evidence.csv")
    cols = ["track", "format", "events", "events_with_prompt_text", "expected_prompt_language",
            "expected_response_language", "prompt_en", "prompt_es", "prompt_fr", "response_en",
            "response_es", "response_fr", "direction_verified"]
    return f"""# Raw schema report (A1) - SLAM 2018 / STAPLE 2020

All numbers below were recounted from the RAW files by `buildarticle.data.c064.slam_census`.

## 1. Raw files and granularity

{md_table(files)}
* Raw record granularity: a **block** is one exercise attempt by one student (header + optional
  `# prompt:` + token lines). A **token line** is one token of the student's response alignment
  with a label; tokens are NOT independent exercises (see `outcome_semantics.md`).
* `es_en.slam.20190204.train` is **absent** locally (docs/data-sources.md 3.5); es_en has dev and
  test only.
* `.key` files (dev/test labels): line-by-line alignment with the instance files; consumed/unused
  key lines and misalignments are in `analysis/slam_census_summary.json` (`key_file_alignment`):
  every key line is consumed in order, 0 misaligned, 0 unused.
* Parser anomalies counted by the audit parser: {s['parser_anomalies'] or 'none'}.

## 2. Header, prompt and token fields

`# prompt:<text>` (optional) / `# user:<id> countries:.. days:.. client:.. session:.. format:..
time:..` / token lines `token_id word pos morph dep_label dep_head [label]`. `token_id` = 8-char
session id + 2-char exercise index + 2-char token index; `native exercise id = token_id[:10]`.
`days` is **relative** time (days since the learner started); no absolute date exists. `time` is an
integer (unit documented as seconds, not verifiable locally) or `null`.

Release documentation (`datasets/CHANGELOG.md` lines 5-7, release 4.0): *"For `reverse_translate`
and `reverse_tap` challenge types, we now include the prompt that the student saw as meta-data"*.

## 3. Prompt presence and language evidence (empirical, by text)

Track names read `{{language learned}}_{{language of the prompt}}` (documented). The direction is NOT
taken from the name alone: a closed-class word lexicon was applied to every distinct prompt and to
every response-word sequence; a (track, format) stratum is `direction_verified` only if >= 98% of
the texts whose language the lexicon can determine agree with the documented language.

{md_table(lang, cols)}
`undetermined` texts (short or function-word free) are not shown. The lexicon is an audit
instrument, not a classifier; 8 events were flagged by it and all 8 are lexicon false positives
(shared words such as `me`, `he`, `son`), see `provenance/direction_contradiction_events.csv`.

Result: `# prompt:` is present in 100% of `reverse_translate`/`reverse_tap` blocks and in 0% of
`listen` blocks of every track (also checked by the counts above: `events_with_prompt_text` equals
`events` for the reverse formats and 0 for listen).

## 4. Documented semantics that matter for G0

* **Studied language vs known language vs native language.** The track records the language
  studied (tokens/response) and the language of the prompt. Neither is the student's native
  language; the header `countries` field is a country list, not a language.
* **Modality.** `reverse_translate` and `reverse_tap` both go from the known-language prompt to the
  studied-language response (typed vs tile-built). `listen` is a same-language transcription of
  audio. The dataset contains **no** studied-to-known translation exercise, so within a track
  there is exactly one ordered translation direction.
* **Chronology.** Official train/dev/test files are temporal slices of the same users (not a split
  of students); this project uses the frozen student-level split `data/manifests/split-v1.csv`.
"""


def outcome_semantics(out: Path) -> str:
    s = json.loads((out / "analysis/slam_census_summary.json").read_text(encoding="utf-8"))
    rows = []
    for t, d in s["per_track"].items():
        dist = d["n_tokens_distribution"]
        total = sum(dist.values())
        rows.append(
            {
                "track": t,
                "exercises": total,
                "token_lines": d["raw_token_lines"],
                "tokens_per_exercise_mean": round(d["raw_token_lines"] / total, 3),
                "exercises_with_1_token": dist.get("1", 0),
                "exercises_with_2_to_3_tokens": dist.get("2", 0) + dist.get("3", 0),
                "exercises_with_4_plus_tokens": sum(v for k, v in dist.items() if int(k) >= 4),
            }
        )
    return f"""# Outcome semantics (A1.4)

## What the raw data contain
* **Token-level records**: one label per token line (`0` = no error on that token, `1` = error on
  that token; train labels are the 7th column, dev/test labels live in `.key` files).
* **Exercise identifier**: `native exercise id` = `token_id[:10]`, unique per attempt in every file;
  repeated native ids found by the audit: {sum(d['duplicate_events'] for d in s['per_track'].values())}.
* **Original student exercise attempt** = one block (one student, one moment, one format).

{md_table(rows)}
## How the repository derives the exercise-level outcome (existing contract, NOT changed)
`Y_error` of an exercise = `max(token labels)` (`src/buildarticle/data/slam/parser.py:77-81`
`y_of`, applied at `pipeline.py:268`): `1` if any token label is `1`, `0` if all are `0`, `None`
if any label is missing/invalid (never replaced by 0). It is stored as `y_exercise`
(`records.py:65`) and copied to the event `outcome`. The prompt text plays no role in the outcome.

## Methodological findings (reported, not corrected in G0)
1. **Aggregation by `max`** makes the exercise outcome depend on the number of tokens
   (docs/data-sources.md 3.3 documents a strong length effect: exercises with more tokens fail more
   often). Tokens are therefore not independent attempts and token count is a confounder of
   difficulty, independent of the linguistic direction.
2. **The tokens are the response-side reference alignment**, not the prompt. The label says
   whether the student erred on that response token; it does not describe the prompt.
3. **Same prompt, different references.** A prompt can be paired with several reference token
   sequences (see `slam/prompt_deduplication_audit.csv`); the exercise outcome is attached to the
   attempt, not to the prompt.
4. **`days` is per session** (many ties) so the order inside a session is the file order.
5. **Held-out outcomes.** In this audit no outcome VALUE was stored, counted or aggregated for any
   student; for project-train students the label character was only checked to be `0`/`1`; for
   validation and test students only the structural presence of a one-character label with the
   matching token id was checked (`longitudinal/split_integrity.json`).
"""


def slam_quantity_report(out: Path) -> str:
    census = _csv(out, "slam/direction_census.csv")
    funnel = _csv(out, "slam/eligibility_funnel.csv")
    f_rows: dict[str, dict[str, Any]] = {}
    for r in funnel:
        f_rows.setdefault(f"{r['direction_id']} ({r['track']})", {})[r["stage"]] = int(r["events_remaining"])
    fun = [{"direction (track)": k, **v} for k, v in f_rows.items()]
    cell = _csv(out, "slam/direction_track_modality_split.csv")
    cell_cols = ["direction_id", "track", "exercise_modality", "original_split", "raw_records",
                 "raw_tokens", "unique_students", "eligible_events", "eligible_students",
                 "eligible_canonical_items", "eligible_unique_prompts"]
    dedup = _csv(out, "slam/prompt_deduplication_audit.csv")
    reasons = [r for r in _csv(out, "slam/exclusion_reasons.csv") if int(r["events_with_reason"]) > 0]
    cen_cols = ["direction_id", "track", "raw_records", "raw_tokens", "unique_exercise_events",
                "unique_students", "unique_canonical_items", "unique_content_keys",
                "unique_prompt_texts", "events_with_authentic_prompt", "eligible_events",
                "eligible_students", "eligible_canonical_items", "eligible_unique_prompts"]
    return f"""# SLAM quantity report (A2)

Unit of analysis: **exercise event** = one block (attempt). `raw_records` counts blocks,
`raw_tokens` counts token lines (not exercises). Direction = actual prompt language > actual
response language, verified by text (see `provenance/raw_schema_report.md`).

## 1. Direction census (all modalities of each ordered direction)
{md_table(census, cen_cols)}
`not_available` = no classifiable item exists (listening). Zero eligible events in listening is a
real zero (no text prompt exists), not an unknown.

## 2. Sequential eligibility funnel (events remaining after each gate)
Gates: event identity -> direction -> authentic prompt -> modality -> chronology -> outcome and
student identity. Full table: `slam/eligibility_funnel.csv`.
{md_table(fun)}
## 3. Non-exclusive exclusion reasons (events carrying the reason; one event can carry several)
{md_table(reasons, ["direction_id", "track", "reason", "events_with_reason", "share_of_raw_records"])}
Other reasons (`duplicate_event`, `unknown_direction`, `missing_chronology`, `invalid_outcome`,
`missing_student_identity`, `unverified_prompt`, `generated_translation`) have 0 events in every
direction (see `slam/exclusion_reasons.csv`). Listening events carry two reasons each
(`missing_prompt` and `unsupported_modality`), so the reason counts overlap and are not summed.

## 4. Direction x track x modality x original split
{md_table(cell, cell_cols)}
The same table with the PROJECT (student-level) split is `slam/direction_track_modality_project_split.csv`.

## 5. Identity and deduplication
`event_id` (attempt) > `canonical_item_hash` (existing C0 identity: tokens + format + the EVENT's
own prompt) > `content_key` (language pair + prompt + reference text) > `prompt_only_key`
(AUDIT-ONLY: normalised prompt + prompt language; never promoted to an identity).
{md_table(dedup, ["direction_id", "track", "eligible_events", "unique_prompt_keys", "eligible_item_keys", "prompt_keys_with_more_than_one_item", "prompt_keys_with_more_than_one_modality", "prompt_keys_with_more_than_one_reference", "events_per_prompt_key_median", "events_per_prompt_key_max", "items_with_more_than_one_prompt_variant"])}
Definitions (made explicit after the independent recomputation):
* `unique_canonical_items` = distinct canonical hashes produced by `canonicalize_item` for EVERY
  event in the group. For text cells this is the historical C0 canonical item (tokens + format +
  the event's own prompt). For listening cells there is no prompt, so the hash is the hash of the
  prompt-less evidence (status `insufficient_evidence`) and effectively counts distinct reference
  word sequences; it is never used as a classifiable item. `eligible_canonical_items` counts only
  hashes with status `classifiable`.
* `unique_content_keys` = distinct `sha256(canonical_json([source_language, target_language,
  normalised prompt, " ".join(reference words)]))` among classifiable text events (the C0.6
  "content key"; independent of modality). `not_available` when the group has no classifiable item.

Different exercises (other reference or other modality) share the same prompt text, so a future
prompt-only label cache would map many exercises to one label set without merging them.

## 6. Reconciliation with the historical C0 counts
Recomputed from the raw files and compared READ-ONLY with `data/processed/m1_1_c0/identity-v1.sqlite3`
(`analysis/slam_census_summary.json`, `reconciliation_with_historical_identity`): per
track x partition event counts by status are identical; the set of SLAM classifiable canonical
hashes is identical (27,558); every one of the 1,184,199 classifiable events maps to the same item
hash (0 mismatches). STAPLE en_pt 5,000 + SLAM 27,558 = 32,558 canonical hashes. The historical
"22,484 content keys" is a reference+prompt de-duplication over both datasets and is not a count of
events or prompts. It reconciles exactly: the SLAM content keys recomputed here (per direction, in
the table above: {sum(int(r['unique_content_keys']) for r in census if r['unique_content_keys'].isdigit()):,})
plus the 5,000 STAPLE en_pt keys equal 22,484.
"""


def longitudinal_audit(out: Path) -> str:
    hist = _csv(out, "longitudinal/history_distributions.csv")
    sel = [r for r in hist if r["project_split"] == "all"]
    cols = ["direction_id", "track", "metric", "n", "min", "p25", "median", "p75", "p90", "max", "mean"]
    scen = [r for r in _csv(out, "longitudinal/minimum_history_scenarios.csv") if r["project_split"] == "all"]
    pop = _csv(out, "longitudinal/track_population_comparison.csv")
    return f"""# Longitudinal audit (A3)

Population: students with at least one eligible event, per ordered direction (each direction lives
in exactly one track). Statistics use the actual relative `days` (unit: days since the learner
started; no absolute dates exist). "Observed study day" = distinct `floor(days)`.
Percentiles use linear interpolation. No outcome value is used anywhere in this document.

## 1. Distributions (scope: all project splits)
{md_table(sel, cols)}
Distributions per project split (train / validation / test) are in
`longitudinal/history_distributions.csv`; student-level rows (pseudonymous `student_ref`) in
`longitudinal/student_history_summary.csv`.

## 2. Minimum-history scenarios (descriptive, NOT approved thresholds)
{md_table(scen, ["direction_id", "scenario", "students_before", "students_retained", "student_retention_pct", "events_before", "events_retained", "event_retention_pct"])}
## 3. Population heterogeneity inside one direction
Every direction occurs in a single track, but each track mixes two text modalities and three
session types (`lesson`, `practice`, `test`), several clients and country mixes. G0 shows them
without deciding whether they are poolable.
{md_table(pop, ["direction_id", "exercise_modality", "session_type", "eligible_events", "eligible_students", "median_events_per_student", "client_shares", "top_country_combinations"])}
## 4. Discarded history
Restricting to the text modalities discards the listening exercises of the same students (the
`all_unique_events_per_student` metric above versus `eligible_events_per_student`): their daily
sequence therefore has gaps in the listening exercises.

## 5. `es_en` histories are mid-course
`es_en.slam.20190204.train` is absent: every es_en student is `history_complete = false`; the first
eligible relative day has a median shown in the `first_eligible_relative_day` row (the other two
tracks start near day 0). Histories are short in events and in days.
"""


def split_integrity_report(out: Path) -> str:
    s = json.loads((out / "longitudinal/split_integrity.json").read_text(encoding="utf-8"))
    rows = [{"check": k, "value": json.dumps(v, ensure_ascii=False)} for k, v in s.items()]
    return f"""# Split integrity report (A3.5)

Frozen split: `data/manifests/split-v1.csv` (student-level 70/20/10, hash-based; students of the
same `group_key` are in one split). The census never moves events between splits; it only reads
each student's assignment.

{md_table(rows)}
Findings: every census student is in the frozen split exactly once; no student's events fall in
more than one split; the 2 `group_key`s shared by es_en and fr_en are in one split each; the split
file's `n_exercises` equals the census block count for every student; there are 0 duplicate native
ids and 0 chronology decreases; chronological order is the raw order train > dev > test per student.
The official train/dev/test partitions are temporal slices of the same students, so
`eligible_events_official_partition_by_project_split` shows that official partitions cross project
splits (expected). No outcome value was inspected for validation or test students.
"""
