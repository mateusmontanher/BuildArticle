"""Post-execution materialisation and descriptive statistics of the production annotations (A1 SLAM / A2 STAPLE).

    python -m buildarticle.data.c064.scale.analysis

Two output trees:

* ``final/restricted/`` (git-ignored, never bundled): prompt annotation index with verbatim evidence spans and the
  canonical item -> subject index.
* ``final/analysis/`` (sanitized, bundled): subject IDs, counts and fractions only. No prompt text, no evidence, no
  item/event/student identifier, no outcome. Student exposure is a distinct-student COUNT.

Units are never mixed: prompt, canonical exercise, training event and distinct student are reported separately. No
threshold is applied, no subject is eliminated or selected and nothing predictive is computed.
"""

import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import inventory, offline
from buildarticle.data.c064.scale import materialize as mz

FINAL = c.OUT / "final"
ANALYSIS = FINAL / "analysis"
RESTRICTED = FINAL / "restricted"
MODEL_PROVENANCE = (
    "requested alias 'haiku' via the Claude Code Agent tool; workers self-declared claude-haiku-5-5 "
    "(no harness-verified model version)"
)
LANG = {"A1": "es", "A2": "en"}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: _cell(v) for k, v in r.items()})


def _cell(v: Any) -> Any:
    if isinstance(v, float):
        return f"{v:.6f}"
    if isinstance(v, list | dict):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return v


def _jsonl_gz(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def coverage(
    records: dict[str, Any],
    item_to_prompt: dict[str, str],
    prompt_events: dict[str, int] | None = None,
    prompt_students: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """How much of each exposure unit is covered by a validated annotation (quarantined -> uncovered, never none)."""
    items = len(item_to_prompt)
    covered_items = sum(1 for pk in item_to_prompt.values() if pk in records)
    out: dict[str, Any] = {
        "canonical_exercises": items,
        "exercises_with_validated_annotation": covered_items,
        "exercises_without_annotation": items - covered_items,
    }
    if prompt_events is not None:
        ev = sum(prompt_events.values())
        cov = sum(n for pk, n in prompt_events.items() if pk in records)
        out |= {"events": ev, "events_covered": cov, "events_uncovered": ev - cov}
    if prompt_students is not None:
        all_st = set().union(*prompt_students.values())
        cov_st = set().union(*(s for pk, s in prompt_students.items() if pk in records))
        out |= {"students": len(all_st), "students_with_any_covered_event": len(cov_st)}
    return out


def weighted_density(records: dict[str, Any], weight: dict[str, int]) -> float | None:
    """Mean labels per unit when every prompt is weighted by its exercise/event count."""
    tot = sum(weight.get(pk, 0) for pk in records)
    if not tot:
        return None
    return sum(len(r["subjects"]) * weight.get(pk, 0) for pk, r in records.items()) / tot


def run() -> dict[str, Any]:
    store = offline.open_store()
    proto = json.loads((c.CONFIG / "production_protocol.json").read_text(encoding="utf-8"))
    tax = t21.load_frozen()
    tsha = tx.taxonomy_sha256(tax)
    subjects = tx.all_subjects(tax)
    all_ids = sorted(s["subject_id"] for s in subjects)
    by_id = {s["subject_id"]: s for s in subjects}
    rec = {ph: store.validated_records(ph) for ph in ("A1", "A2")}
    exp = inventory.slam_train_exposure()
    a2_items = inventory.staple_item_prompt()
    item_maps = {"A1": exp["item_to_prompt"], "A2": a2_items}

    # ---------------------------------------------------------------- restricted materialisation (never bundled)
    for ph in ("A1", "A2"):
        rows = mz.prompt_annotation_rows(
            rec[ph],
            dict.fromkeys(rec[ph], LANG[ph]),
            taxonomy_version=tax["taxonomy_version"],
            taxonomy_sha256=tsha,
            protocol_fingerprint=proto["production_protocol_fingerprint"],
            cache_key_of={pk: store.identity.cache_key(pk) for pk in rec[ph]},
            model_provenance=MODEL_PROVENANCE,
        )
        _jsonl_gz(RESTRICTED / f"{ph}_prompt_annotation_index.jsonl.gz", rows)
        _jsonl_gz(
            RESTRICTED / f"{ph}_item_subject_index.jsonl.gz",
            mz.item_subject_rows(item_maps[ph], rec[ph]),
        )

    # ---------------------------------------------------------------- sanitized statistics
    freq_a1 = mz.subject_frequencies(
        all_ids, rec["A1"], exp["item_to_prompt"], exp["prompt_events"], exp["prompt_students"]
    )
    freq_a2 = mz.subject_frequencies(all_ids, rec["A2"], a2_items)
    n_items = {ph: len(item_maps[ph]) for ph in ("A1", "A2")}
    for ph, rows_ in (("A1", freq_a1), ("A2", freq_a2)):
        allowed = tx.subject_ids_for(tax, LANG[ph])
        for r in rows_:
            r["applicable_in_language"] = r["subject_id"] in allowed
            r["exercise_fraction"] = r["exercises"] / n_items[ph]
            if ph == "A1":
                r["event_fraction"] = r["events"] / exp["events"]
                r["student_fraction"] = r["students"] / exp["students"]
        write_csv(ANALYSIS / f"subject_frequencies_{ph}.csv", rows_)

    f1 = {r["subject_id"]: r for r in freq_a1}
    f2 = {r["subject_id"]: r for r in freq_a2}
    by_language = [
        {
            "subject_id": sid,
            "cross_language_equivalence_status": by_id[sid]["cross_language_equivalence_status"],
            "applicable_languages": "+".join(by_id[sid]["applicable_languages"]),
            "recommendation_candidate": by_id[sid]["recommendation_candidate"],
            "es_slam_prompts": f1[sid]["prompts"],
            "es_slam_prompt_fraction": f1[sid]["prompt_fraction"],
            "en_staple_prompts": f2[sid]["prompts"],
            "en_staple_prompt_fraction": f2[sid]["prompt_fraction"],
        }
        for sid in all_ids
    ]
    write_csv(ANALYSIS / "subject_frequencies_by_language.csv", by_language)

    density = {
        "A1": mz.label_density(rec["A1"])
        | {
            "exercise_weighted_mean": weighted_density(
                rec["A1"], Counter(exp["item_to_prompt"].values())
            ),
            "event_weighted_mean": weighted_density(rec["A1"], exp["prompt_events"]),
        },
        "A2": mz.label_density(rec["A2"])
        | {"exercise_weighted_mean": weighted_density(rec["A2"], Counter(a2_items.values()))},
    }
    c.write_json(ANALYSIS / "label_density.json", density)

    for ph in ("A1", "A2"):
        allowed_sorted = sorted(tx.subject_ids_for(tax, LANG[ph]))
        rows_ = mz.cooccurrence(
            allowed_sorted, rec[ph], exp["prompt_events"] if ph == "A1" else None
        )
        write_csv(ANALYSIS / f"cooccurrence_{ph}.csv", rows_)

    shared = mz.shared_candidate_coverage(tax, f1, f2)
    for r in shared:
        r["staple_prompts"] = f2[r["subject_id"]]["prompts"]
    write_csv(ANALYSIS / "shared_candidate_coverage.csv", shared)

    unobserved = [
        {
            "subject_id": sid,
            "applicable_languages": "+".join(by_id[sid]["applicable_languages"]),
            "es_slam_prompts": f1[sid]["prompts"],
            "en_staple_prompts": f2[sid]["prompts"],
            "observation": "; ".join(
                m
                for m, cond in (
                    (
                        "not observed in SLAM es although applicable",
                        "es" in by_id[sid]["applicable_languages"] and f1[sid]["prompts"] == 0,
                    ),
                    (
                        "not observed in STAPLE en although applicable",
                        "en" in by_id[sid]["applicable_languages"] and f2[sid]["prompts"] == 0,
                    ),
                    (
                        "label present in a language where it is not applicable",
                        ("es" not in by_id[sid]["applicable_languages"] and f1[sid]["prompts"] > 0)
                        or (
                            "en" not in by_id[sid]["applicable_languages"]
                            and f2[sid]["prompts"] > 0
                        ),
                    ),
                )
                if cond
            ),
        }
        for sid in all_ids
    ]
    unresolved = [r for r in unobserved if r["observation"]]
    write_csv(ANALYSIS / "unresolved_subjects.csv", unresolved)

    cov = {
        "A1": coverage(
            rec["A1"], exp["item_to_prompt"], exp["prompt_events"], exp["prompt_students"]
        ),
        "A2": coverage(rec["A2"], a2_items),
    }
    summary = {
        "annotation_status": "AI_ASSISTED_ONLY",
        "taxonomy_version": tax["taxonomy_version"],
        "taxonomy_sha256": tsha,
        "production_protocol_fingerprint": proto["production_protocol_fingerprint"],
        "model_provenance": MODEL_PROVENANCE,
        "validated_prompts": {ph: len(rec[ph]) for ph in ("A1", "A2")},
        "valid_none": {ph: density[ph]["valid_none"] for ph in ("A1", "A2")},
        "exposure_coverage": cov,
        "subjects_total": len(all_ids),
        "subjects_observed": {
            "A1_es": sum(1 for r in freq_a1 if r["prompts"]),
            "A2_en": sum(1 for r in freq_a2 if r["prompts"]),
        },
        "inapplicable_labels": {
            "A1_es": sum(r["prompts"] for r in freq_a1 if not r["applicable_in_language"]),
            "A2_en": sum(r["prompts"] for r in freq_a2 if not r["applicable_in_language"]),
        },
        "shared_candidates": len(shared),
        "shared_candidates_present_in_both": sum(1 for r in shared if r["present_in_both"]),
        "unresolved_subjects": len(unresolved),
        "label_density_mean": {ph: density[ph]["mean"] for ph in ("A1", "A2")},
        "thresholds_applied": None,
        "note": "descriptive only; no subject selected or eliminated; no outcome or predictive quantity computed",
    }
    c.write_json(ANALYSIS / "quantitative_summary.json", summary)
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), indent=1, sort_keys=True))
