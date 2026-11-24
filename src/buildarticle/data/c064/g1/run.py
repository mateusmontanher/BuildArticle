"""G1 orchestrator: select, materialize, reconcile, fingerprint and freeze.

    python -m buildarticle.data.c064.g1.run --root . [--out data/processed/m1_1_c064_g1]

Zero network, zero model calls, zero writes to historical files (verified by a before/after
digest guard over taxonomy files, label caches, identity databases, split files and raw data).
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident
from buildarticle.data.c064.g1 import materialize as mat
from buildarticle.data.c064.g1 import staple as stp
from buildarticle.data.c064.g1 import stream

G0_BASE_COMMIT = "ce14d8ee758e7a483f886e14639c587449c6b514"
SEMANTIC_EXCLUDED = (
    "semantic_fingerprint",
    "inputs_fingerprint",
    "source_file_sha256",
    "operational",
    "base_git_commit",
    "implementation_git_commit",
)
FINGERPRINT_SERIALIZATION = (
    "sha256 over UTF-8 bytes of json.dumps(manifest_without_excluded_keys, sort_keys=True, "
    "separators=(',', ':'), ensure_ascii=False, allow_nan=False); excluded top-level keys: "
    + ", ".join(SEMANTIC_EXCLUDED)
    + "; artifact entries carry the SHA-256 of the UNCOMPRESSED canonical bytes (not of the "
    "gzip). The raw-source hashes are covered by the separate inputs_fingerprint because the "
    "raw SLAM files physically contain the reserved labels: the semantic fingerprint therefore "
    "does not change when a reserved label value changes, the inputs fingerprint does"
)


# --------------------------------------------------------------------------- inputs / guards


def input_files(root: Path) -> list[str]:
    rel = [f"datasets/{k.SLAM_TRACK}.slam.{k.SLAM_RELEASE}.{p}" for p in k.SLAM_PARTITIONS]
    rel += [f"datasets/{k.SLAM_TRACK}.slam.{k.SLAM_RELEASE}.{p}.key" for p in ("dev", "test")]
    rel += [path for _, path in k.STAPLE_FILES]
    rel += [k.SPLIT_CSV, k.SPLIT_JSON]
    rel += ["datasets/LICENSE.md", "datasets/CHANGELOG.md", "datasets/CITING.md"]
    rel += ["datasets/staple-2020/README.txt"]
    return [r for r in rel if (root / r).is_file()]


def protected_files(root: Path) -> list[Path]:
    """Historical artefacts that G1 must never modify."""
    patterns = [
        "data/taxonomy/*",
        "data/processed/taxonomy/*",
        "data/processed/m1_1_c0/*",
        "data/processed/m1_1_c0_final/*",
        "data/processed/m1_1_c06/*",
        "data/processed/m1_1_c061/*",
        "data/processed/m1_1_c062/*",
        "data/processed/m1_1_c063/*",
        "data/processed/slam/assembly-manifest.json",
        "data/processed/staple/en_pt/questions.jsonl.gz",
        "data/manifests/split-v1.csv",
        "data/manifests/split-v1.json",
    ]
    out: list[Path] = []
    for pat in patterns:
        out.extend(p for p in sorted(root.glob(pat)) if p.is_file())
    return out


def digest_map(root: Path, files: list[Path]) -> dict[str, str]:
    return {str(p.relative_to(root)).replace("\\", "/"): ident.sha256_file(p) for p in files}


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


# --------------------------------------------------------------------------- split contract


def load_split(root: Path) -> tuple[dict[tuple[str, str], str], dict[str, Any]]:
    path = root / k.SPLIT_CSV
    split_map: dict[tuple[str, str], str] = {}
    members: dict[str, set[str]] = {s: set() for s in k.PROJECT_SPLITS}
    groups: dict[str, set[str]] = {s: set() for s in k.PROJECT_SPLITS}
    dup = 0
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row["student_ref"], row["track"])
            if key in split_map:
                dup += 1
            split_map[key] = row["split"]
            if row["track"] == k.SLAM_TRACK:
                members[row["split"]].add(row["student_ref"])
                groups[row["split"]].add(row["group_key"])
    meta = json.loads((root / k.SPLIT_JSON).read_text(encoding="utf-8"))
    csv_sha = ident.sha256_file(path)
    inter = {
        "train_validation": len(members["train"] & members["validation"]),
        "train_test": len(members["train"] & members["test"]),
        "validation_test": len(members["validation"] & members["test"]),
    }
    group_inter = {
        "train_validation": len(groups["train"] & groups["validation"]),
        "train_test": len(groups["train"] & groups["test"]),
        "validation_test": len(groups["validation"] & groups["test"]),
    }
    info = {
        "split_contract_version": k.SPLIT_CONTRACT_VERSION,
        "csv_sha256": csv_sha,
        "csv_sha256_matches_split_json": csv_sha == meta.get("csv_sha256"),
        "assignment_table_sha256": meta.get("assignment_table_sha256"),
        "parameters_sha256": meta.get("parameters_sha256"),
        "algorithm": meta.get("algorithm"),
        "duplicate_student_rows": dup,
        "en_es_students_by_split": {s: len(members[s]) for s in k.PROJECT_SPLITS},
        "student_intersections": inter,
        "group_intersections": group_inter,
    }
    if dup or any(inter.values()) or any(group_inter.values()):
        raise stream.SelectionError(f"frozen split integrity failure: {info}")
    if not info["csv_sha256_matches_split_json"]:
        raise stream.SelectionError("split-v1.csv does not match split-v1.json csv_sha256")
    return split_map, info


# --------------------------------------------------------------------------- tables I/O


def write_plain_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for r in rows:
        for key in r:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({kk: r.get(kk, "") for kk in fields})


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def schemas() -> dict[str, Any]:
    return {
        "slam_events_{train|validation|test}": list(k.EVENT_COLUMNS),
        "slam_train_outcomes": list(k.OUTCOME_COLUMNS),
        "slam_exercise_catalog": list(k.CATALOG_COLUMNS),
        "slam_item_prompt_map": list(k.MAP_COLUMNS),
        "slam_prompt_inventory": [*k.INVENTORY_COMMON, *k.SLAM_INVENTORY_EXTRA],
        "staple_prompt_inventory": [*k.INVENTORY_COMMON, *k.STAPLE_INVENTORY_EXTRA],
        "staple_exercise_bank": [
            "canonical_exercise_id",
            "prompt_key",
            "original_prompt",
            "normalized_prompt",
            "prompt_language",
            "response_language",
            "direction",
            "designated_reference",
            "designated_reference_rule",
            "accepted_translations[{text,weight}]",
            "accepted_translation_count",
            "source_provenance{dataset,release,pair,provider_partition,source_file,source_line,"
            "source_sha256,native_prompt_id}",
            "licence_note",
        ],
        "column_semantics": {
            "event_id": "attempt id of the original SLAM block (slam.en_es.a.<native id>)",
            "student_id": "student_ref pseudonym of split-v1 (never the raw user id)",
            "original_split": "provider partition of the block: train, dev or test (event metadata)",
            "frozen_split": "split-v1 assignment of the student: train, validation or test",
            "days": "verbatim provider string: days since the student's course start",
            "original_event_order": "1-based ordinal of the block in the student's provider stream "
            "(train->dev->test, file order) over ALL raw blocks incl. excluded listening blocks; "
            "gaps among eligible events are expected",
            "days_tie_with_previous": "1 when 'days' equals that of the student's immediately "
            "preceding RAW block; the order of such events is the provider file order and cannot "
            "be verified beyond it",
            "source_line": "1-based line of the block start in the provider file",
            "Y_error": "max over the token labels of the attempt: 0 correct, 1 incorrect (train only)",
        },
        "encodings": {
            "csv": "UTF-8, LF, RFC 4180 quoting, gzip header mtime=0",
            "jsonl": "UTF-8, canonical JSON per line, gzip header mtime=0",
            "days": "verbatim provider string: days since the student's course start",
        },
    }


# --------------------------------------------------------------------------- reconciliation


def g0_reconciliation(
    root: Path, agg: dict[str, Any], sel: stream.Selection, ev_count: int
) -> list[dict[str, Any]]:
    path = root / "data/processed/m1_1_c064/analysis/slam_census_summary.json"
    if not path.is_file():
        return [
            {
                "metric": "g0_summary_available",
                "g0": "no",
                "g1": "",
                "delta": "",
                "explanation": "G0 summary absent locally",
            }
        ]
    g0 = json.loads(path.read_text(encoding="utf-8"))["per_track"][k.SLAM_TRACK]
    u = agg["union_counts"]
    rows: list[tuple[str, Any, Any]] = [
        ("eligible_events_union", g0["eligible_events"], ev_count),
        ("eligible_students_union", g0["eligible_students"], u["students"]),
        (
            "canonical_exercises_union",
            g0["eligible_classifiable_canonical_hashes"],
            u["canonical_exercises"],
        ),
        ("content_keys_union", g0["eligible_content_keys"], u["content_keys"]),
        ("unique_prompts_union", g0["eligible_unique_prompt_keys"], u["unique_prompts"]),
    ]
    for s in k.PROJECT_SPLITS:
        rows.append(
            (
                f"eligible_events_{s}",
                g0["eligible_events_by_project_split"].get(s, 0),
                agg["counts_by_split"][s]["metadata_eligible_events"],
            )
        )
        rows.append(
            (
                f"eligible_students_{s}",
                g0["eligible_students_by_project_split"].get(s, 0),
                agg["counts_by_split"][s]["students"],
            )
        )
    corr = {
        (r["frozen_split"], r["provider_partition"]): r["events"]
        for r in agg["provider_partition_correspondence"]
    }
    for part in k.SLAM_PARTITIONS:
        rows.append(
            (
                f"eligible_events_provider_{part}",
                g0["eligible_events_by_official_partition"].get(part, 0),
                sum(corr[(s, part)] for s in k.PROJECT_SPLITS),
            )
        )
    rows.append(("raw_blocks", g0["raw_blocks"], sum(sel.raw_blocks.values())))
    out = []
    for metric, a, b in rows:
        delta = b - a
        out.append(
            {
                "metric": metric,
                "g0": a,
                "g1": b,
                "delta": delta,
                "explanation": "identical"
                if delta == 0
                else "UNEXPLAINED DISCREPANCY - investigate before freezing",
            }
        )
    return out


# --------------------------------------------------------------------------- manifest


def semantic_fingerprint(manifest: dict[str, Any]) -> str:
    body = {kk: v for kk, v in manifest.items() if kk not in SEMANTIC_EXCLUDED}
    return ident.sha256_text(ident.canonical_json(body))


def build(
    root: Path,
    out: Path,
    *,
    implementation_commit: str | None = None,
    base_commit: str = G0_BASE_COMMIT,
    guard: bool = True,
    write_tracked_manifest: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    before = digest_map(root, protected_files(root)) if guard else {}
    inputs_rel = input_files(root)
    input_sha = {r: ident.sha256_file(root / r) for r in inputs_rel}
    split_map, split_info = load_split(root)

    sel = stream.run_selection(root / "datasets", split_map)
    stream.verify_direction(sel)
    events = stream.eligible_events(sel)
    if not events:
        raise stream.SelectionError("empty selection")

    slam_digests, id_stats = mat.write_slam_artifacts(sel, events, out)
    agg = mat.aggregate_tables(sel, events)

    staple_sha = {rel: input_sha[rel] for _, rel in k.STAPLE_FILES}
    records, inventory, staple_summary = stp.build_bank(root, staple_sha)
    staple_digests = stp.write_bank(records, inventory, out)

    artifacts: dict[str, dict[str, Any]] = {**slam_digests, **staple_digests}
    for name in artifacts:
        artifacts[name]["path"] = k.ARTIFACTS[name]
    recon = g0_reconciliation(root, agg, sel, len(events))

    # ------------------------------------------------------------------ analysis tables
    analysis = out / "analysis"
    for name in (
        "split_counts",
        "modality_counts",
        "session_counts",
        "direction_counts",
        "cross_split_overlap",
        "provider_partition_correspondence",
        "student_history_summary",
        "chronology_ties",
        "exclusion_funnel",
        "exclusion_counts",
        "raw_blocks_by_split_partition_format",
    ):
        write_plain_csv(analysis / f"{name}.csv", agg[name])
    write_plain_csv(analysis / "g0_reconciliation.csv", recon)
    write_plain_csv(
        analysis / "prompt_identity_summary.csv",
        [
            {"metric": kk, "value": vv}
            for kk, vv in {
                "schema_version": k.PROMPT_IDENTITY_SCHEMA,
                "normalizer": k.PROMPT_NORMALIZER,
                "slam_canonical_items": id_stats["catalog_items"],
                "slam_unique_prompts_future_classification_units": id_stats["prompts"],
                "slam_prompts_shared_by_several_canonical_items": id_stats[
                    "prompts_with_multiple_items"
                ],
                "slam_max_canonical_items_per_prompt": id_stats["max_items_per_prompt"],
                "slam_prompts_with_multiple_raw_text_variants": id_stats[
                    "prompts_with_multiple_raw_variants"
                ],
                "slam_items_with_multiple_raw_text_variants": id_stats[
                    "items_with_multiple_raw_variants"
                ],
                "staple_canonical_exercises": staple_summary["canonical_exercises"],
                "staple_unique_prompts_future_classification_units": staple_summary[
                    "unique_prompts"
                ],
                "staple_prompts_shared_by_several_exercises": staple_summary[
                    "prompts_shared_by_several_exercises"
                ],
            }.items()
        ],
    )
    write_plain_csv(
        analysis / "staple_bank_summary.csv",
        [
            {"metric": kk, "value": json.dumps(vv) if isinstance(vv, dict) else vv}
            for kk, vv in staple_summary.items()
        ],
    )

    # ------------------------------------------------------------------ manifest
    funnel = {
        row["stage"]: {s: row[s] for s in (*k.PROJECT_SPLITS, "unassigned", "total")}
        for row in agg["exclusion_funnel"]
    }
    reasons = {
        row["reason_non_exclusive"]: {s: row[s] for s in (*k.PROJECT_SPLITS, "unassigned", "total")}
        for row in agg["exclusion_counts"]
    }
    manifest: dict[str, Any] = {
        "schema_version": k.MANIFEST_SCHEMA,
        "specification_version": "C0.6.4 section 9 (Notion 4225ccb5), contract "
        + k.CONTRACT_VERSION,
        "base_git_commit": base_commit,
        "implementation_git_commit": implementation_commit
        or (git(root, "rev-parse", "HEAD") if guard else ""),
        "dataset_releases": {
            "slam": {"dataset": k.SLAM_DATASET, "release": k.SLAM_RELEASE, "track": k.SLAM_TRACK},
            "staple": {
                "dataset": k.STAPLE_DATASET,
                "release": k.STAPLE_RELEASE,
                "pair": k.STAPLE_PAIR,
            },
        },
        "source_file_paths": inputs_rel,
        "source_file_sha256": input_sha,
        "selected_slam_track": k.SLAM_TRACK,
        "selected_slam_direction": {
            "id": k.SLAM_DIRECTION,
            "g0_id": k.SLAM_DIRECTION_G0_ID,
            "prompt_language": k.SLAM_PROMPT_LANGUAGE,
            "response_language": k.SLAM_RESPONSE_LANGUAGE,
            "verified_strata": {m: sel.verified_formats[m] for m in k.INCLUDED_MODALITIES},
        },
        "selected_staple_subset": {
            "pair": k.STAPLE_PAIR,
            "direction": k.STAPLE_DIRECTION,
            "prompt_language": k.STAPLE_PROMPT_LANGUAGE,
            "response_language": k.STAPLE_RESPONSE_LANGUAGE,
            "role": "demonstration_exercise_bank",
            "summary": staple_summary,
        },
        "included_modalities": list(k.INCLUDED_MODALITIES),
        "excluded_modalities": list(k.EXCLUDED_MODALITIES),
        "included_session_types": list(k.INCLUDED_SESSION_TYPES),
        "minimum_history_policy": k.MINIMUM_HISTORY_POLICY,
        "prompt_provenance_policy": k.PROMPT_PROVENANCE_POLICY,
        "event_eligibility_rules": list(k.EVENT_ELIGIBILITY_RULES),
        "event_identity_contract": k.EVENT_IDENTITY_CONTRACT,
        "prompt_identity_contract": k.PROMPT_IDENTITY_CONTRACT,
        "normalization_rules": list(k.NORMALIZATION_RULES),
        "outcome_contract": k.OUTCOME_CONTRACT,
        "heldout_outcome_policy": k.HELDOUT_OUTCOME_POLICY,
        "split_contract_version": k.SPLIT_CONTRACT_VERSION,
        "split_fingerprint": {
            "csv_sha256": split_info["csv_sha256"],
            "assignment_table_sha256": split_info["assignment_table_sha256"],
            "parameters_sha256": split_info["parameters_sha256"],
            "algorithm": split_info["algorithm"],
            "en_es_students_by_split": split_info["en_es_students_by_split"],
        },
        "schema_versions": {
            "manifest": k.MANIFEST_SCHEMA,
            "prompt_identity": k.PROMPT_IDENTITY_SCHEMA,
            "prompt_normalizer": k.PROMPT_NORMALIZER,
            "contract": k.CONTRACT_VERSION,
            "tables": schemas(),
        },
        "counts_by_split": agg["counts_by_split"],
        "union_counts": agg["union_counts"],
        "exclusion_counts": {"funnel_sequential": funnel, "reasons_non_exclusive": reasons},
        "identity_stats": id_stats,
        "chronology": agg["chronology_ties"][0],
        "provider_partition_correspondence": {
            f"{r['frozen_split']}|{r['provider_partition']}": r["events"]
            for r in agg["provider_partition_correspondence"]
        },
        "students_in_multiple_splits": agg["students_in_multiple_splits"],
        "student_history_summary": {r["split"]: r for r in agg["student_history_summary"]},
        "cross_split_overlap": agg["cross_split_overlap"],
        "artifact_paths": {n: f"{k.OUT_DIR}/{v['path']}" for n, v in sorted(artifacts.items())},
        "artifact_semantic_fingerprints": {
            n: {"rows": v["rows"], "semantic_sha256": v["semantic_sha256"]}
            for n, v in sorted(artifacts.items())
        },
        "shared_taxonomy_contract": k.SHARED_TAXONOMY_CONTRACT,
        "model_scope": k.MODEL_SCOPE,
        "licensing_status": k.LICENSING_STATUS,
        "known_limitations": list(k.KNOWN_LIMITATIONS),
        "fingerprint_serialization": FINGERPRINT_SERIALIZATION,
    }
    manifest["inputs_fingerprint"] = {
        "algorithm": "sha256",
        "value": ident.sha256_text(ident.canonical_json(input_sha)),
        "covers": "source_file_sha256",
    }
    manifest["semantic_fingerprint"] = {
        "algorithm": "sha256",
        "value": semantic_fingerprint(manifest),
    }
    after = digest_map(root, protected_files(root)) if guard else {}
    changed = sorted(kk for kk in set(before) | set(after) if before.get(kk) != after.get(kk))
    manifest["operational"] = {
        "generated_by": "buildarticle.data.c064.g1.run",
        "runtime_seconds": round(time.time() - t0, 1),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "artifact_file_sha256": {n: v["file_sha256"] for n, v in sorted(artifacts.items())},
        "g0_reconciliation_all_identical": all(
            r["delta"] == 0 for r in recon if isinstance(r.get("delta"), int)
        )
        and any(isinstance(r.get("delta"), int) for r in recon),
        "protected_files_checked": len(before),
        "protected_files_changed": changed,
        "label_decodes_by_split": dict(sel.label_decodes),
        "parser_anomalies": dict(sel.anomalies),
        "file_facts": sel.file_facts,
        "key_file_alignment": sel.key_facts,
        "students_seen_in_en_es": sel.students_seen,
        "raw_blocks": sum(sel.raw_blocks.values()),
    }
    if changed:
        raise stream.SelectionError(f"protected historical files changed: {changed}")
    write_json(out / "g1_selection_manifest.json", manifest)
    if write_tracked_manifest:
        write_json(root / k.TRACKED_MANIFEST, manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--implementation-commit", default=None)
    ap.add_argument("--no-tracked-manifest", action="store_true")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    out = args.out.resolve() if args.out else root / k.OUT_DIR
    manifest = build(
        root,
        out,
        implementation_commit=args.implementation_commit,
        write_tracked_manifest=not args.no_tracked_manifest,
    )
    print(
        json.dumps(
            {
                "semantic_fingerprint": manifest["semantic_fingerprint"]["value"],
                "union_counts": manifest["union_counts"],
                "counts_by_split": manifest["counts_by_split"],
                "inputs_fingerprint": manifest["inputs_fingerprint"]["value"],
                "g0_reconciliation_all_identical": manifest["operational"][
                    "g0_reconciliation_all_identical"
                ],
                "protected_files_changed": manifest["operational"]["protected_files_changed"],
                "label_decodes_by_split": manifest["operational"]["label_decodes_by_split"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
