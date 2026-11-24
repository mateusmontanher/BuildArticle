"""A1 deliverables: dataset inventory, track semantics, prompt lineage, provenance examples."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Final

from buildarticle.data.c064 import slam_census as sc

SLAM_FIELDS: Final = (
    "block header (user, countries, days, client, session, format, time); optional '# prompt:'; "
    "token lines (token_id, word, pos, morph, dep_label, dep_head[, label])"
)
CHANGELOG_DOC: Final = "datasets/CHANGELOG.md (4.0, 2019-02-13); docs/data-sources.md section 3"
_USER_RE: Final = re.compile(r"user:\S+")


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def inventory_rows(root: Path, out: Path) -> list[dict[str, Any]]:
    checks = json.loads((out / "audit/input_checksums.json").read_text(encoding="utf-8"))["files"]
    rows: list[dict[str, Any]] = []
    for track in sc.TRACKS:
        learned, known = sc.learned_known(track)
        for part in sc.PARTS:
            for suffix, kind in (("", "instances"), (".key", "labels")):
                if part == "train" and suffix:
                    continue
                name = f"{track}.slam.{sc.RELEASE}.{part}{suffix}"
                rel = f"datasets/{name}"
                present = rel in checks
                rows.append(
                    {
                        "dataset": "SLAM-2018",
                        "release_version": f"{sc.RELEASE} (changelog 4.0 adds prompts)",
                        "relative_path": rel,
                        "file_format": "text/utf-8 blocks" if kind == "instances" else "text/utf-8 'token_id label'",
                        "file_size": checks[rel]["size_bytes"] if present else "not_available",
                        "sha256": checks[rel]["sha256"] if present else "not_available",
                        "declared_split": part,
                        "course_or_track": f"{track} (learns {learned}; prompt language {known})",
                        "raw_record_granularity": (
                            "block = one exercise attempt; token line = one response token (not an independent exercise)"
                            if kind == "instances"
                            else "one outcome label per token line (dev/test only)"
                        ),
                        "available_fields": SLAM_FIELDS if kind == "instances" else "token_id, label",
                        "source_documentation": CHANGELOG_DOC,
                        "raw_or_derived": "raw",
                        "counted_as_data": "yes" if present else "no: file absent locally",
                    }
                )
    for rel in ("datasets/CHANGELOG.md", "datasets/README.md", "datasets/CITING.md", "datasets/LICENSE.md"):
        rows.append(
            {
                "dataset": "SLAM-2018",
                "release_version": sc.RELEASE,
                "relative_path": rel,
                "file_format": "markdown",
                "file_size": checks[rel]["size_bytes"],
                "sha256": checks[rel]["sha256"],
                "declared_split": "",
                "course_or_track": "",
                "raw_record_granularity": "documentation",
                "available_fields": "",
                "source_documentation": "release documentation",
                "raw_or_derived": "raw_documentation",
                "counted_as_data": "no",
            }
        )
    for rel, why in (
        ("data/manifests/split-v1.csv", "frozen student-level split (derived)"),
        ("data/interim/slam/manifest.json", "Gate-A/M1 parsing manifest (derived)"),
        ("data/processed/slam/assembly-manifest.json", "Gate-B assembly manifest (derived)"),
    ):
        rows.append(
            {
                "dataset": "BuildArticle-derived",
                "release_version": "",
                "relative_path": rel,
                "file_format": "csv/json",
                "file_size": checks[rel]["size_bytes"],
                "sha256": checks[rel]["sha256"],
                "declared_split": "",
                "course_or_track": "",
                "raw_record_granularity": "derived",
                "available_fields": why,
                "source_documentation": "docs/splits.md; docs/slam-processing.md",
                "raw_or_derived": "derived",
                "counted_as_data": "no (never counted as additional data)",
            }
        )
    for r in _read(out / "staple/staple_inventory.csv"):
        dup = bool(r["is_duplicate_of"])
        rows.append(
            {
                "dataset": "STAPLE-2020",
                "release_version": r["release_version"],
                "relative_path": r["relative_path"],
                "file_format": r["file_format"],
                "file_size": r["file_size_bytes"],
                "sha256": r["sha256"],
                "declared_split": r["declared_split"],
                "course_or_track": r["pair"],
                "raw_record_granularity": f"{r['role']}: one prompt block",
                "available_fields": "prompt id, English prompt, accepted translations + weights"
                if r["role"] == "gold"
                else r["role"],
                "source_documentation": r["source_documentation"],
                "raw_or_derived": r["raw_or_derived"],
                "counted_as_data": "no: byte-identical duplicate of " + r["is_duplicate_of"]
                if dup
                else ("yes" if r["role"] in ("gold", "blind_prompts") else "no: system output"),
            }
        )
    return rows


def track_semantics_rows(out: Path) -> list[dict[str, Any]]:
    lang = _read(out / "provenance/language_evidence.csv")
    rows: list[dict[str, Any]] = []
    for r in lang:
        track, fmt = r["track"], r["format"]
        learned, known = sc.learned_known(track)
        p_lang, r_lang = sc.direction_of(track, fmt)
        text = fmt in sc.TEXT_FORMATS
        determined_prompt = sum(int(r[f"prompt_{k}"]) for k in ("en", "es", "fr"))
        determined_resp = sum(int(r[f"response_{k}"]) for k in ("en", "es", "fr"))
        rows.append(
            {
                "track": track,
                "exercise_modality": fmt,
                "language_studied": learned,
                "language_known_or_interface_documented": known,
                "documentation_note": "track name = learned_prompt; known language is not the native language",
                "actual_prompt_language": p_lang,
                "actual_response_language": r_lang,
                "direction_id": sc.direction_id(p_lang, r_lang),
                "modality_description": {
                    "reverse_translate": "student sees a prompt in the known language and TYPES the answer in the studied language",
                    "reverse_tap": "student sees a prompt in the known language and BUILDS the answer by tapping word tiles in the studied language",
                    "listen": "student hears the studied language and types what was said (transcription, same language)",
                }[fmt],
                "reverses_translation_direction": (
                    "yes_known_to_studied (the dataset contains no studied_to_known translation exercise)"
                    if text
                    else "not_a_translation"
                ),
                "text_prompt_in_data": "yes" if text else "no (audio)",
                "empirical_prompt_language_share_of_determined": (
                    round(int(r[f"prompt_{p_lang}"]) / determined_prompt, 5) if text and determined_prompt else "not_applicable"
                ),
                "empirical_response_language_share_of_determined": (
                    round(int(r[f"response_{r_lang}"]) / determined_resp, 5) if determined_resp else ""
                ),
                "direction_verified_by_text": r["direction_verified"],
                "events": r["events"],
            }
        )
    return rows


def lineage_rows() -> list[dict[str, Any]]:
    steps = [
        ("L0", "raw", "datasets/{track}.slam.20190204.{train|dev|test}", "# prompt:<text> line", "(raw file)", "observed_original", "Release changelog 4.0: 'For reverse_translate and reverse_tap challenge types, we now include the prompt that the student saw as meta-data'", "datasets/CHANGELOG.md:5-7"),
        ("L1", "parser", "src/buildarticle/data/slam/parser.py", "RawBlock.prompt = text after '# prompt:'", "no transformation", "observed_original", "strip of the 9-character prefix only", "parser.py:57,235-241"),
        ("L2", "parser", "src/buildarticle/data/slam/parser.py", "ParsedExercise.prompt", "empty string -> None", "observed_original", "no translation, no reconstruction", "parser.py:369"),
        ("L3", "pipeline", "src/buildarticle/data/slam/pipeline.py", "SlamExerciseRecord.item_prompt = ex.prompt (per EVENT)", "copy", "observed_original", "the exact prompt the student saw for THIS attempt", "pipeline.py:345; records.py:68"),
        ("L4", "pipeline", "src/buildarticle/data/slam/pipeline.py", "SlamItem.prompt_text = modal prompt of the item", "most frequent variant (ties: smallest)", "observed_original (summary of observed variants)", "NOT used for event identity", "pipeline.py:519-520; records.py:76-79"),
        ("L5", "identity", "src/buildarticle/data/identity/mapping.py", "Evidence.prompt <- event['item_prompt']", "copy", "observed_original", "canonical hash uses the event's own prompt", "mapping.py:126-142,156"),
        ("L6", "identity", "src/buildarticle/data/identity/canonicalization.py", "payload.prompt_normalized = normalize(prompt)", "NFC + whitespace folding", "observed_original", "no language conversion", "canonicalization.py:25-29,51,67"),
        ("L7", "labeling (C0.6)", "src/buildarticle/data/c06/protocol.py", "worker_item.prompt (context) + target_reference.text (what was labelled)", "reference = ' '.join(ordered response tokens)", "n/a", "C0.6/C0.6.3 labelled the TARGET REFERENCE, not the prompt", "c06/protocol.py:47-74"),
        ("L8", "audit", "src/buildarticle/data/c064/slam_census.py", "prompt_only_key = sha256(normalised prompt + language)", "audit-only fingerprint", "observed_original", "never promoted to production identity", "c064/slam_census.py (prompt_only_key)"),
    ]
    keys = ("step", "stage", "file", "field", "transformation", "provenance_state", "evidence_or_comment", "code_location")
    return [dict(zip(keys, s, strict=True)) for s in steps]


def _raw_example(path: Path, fmt: str) -> dict[str, Any] | None:
    block: list[str] = []
    start = 0
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            line = line.rstrip("\r\n")
            if not line.strip():
                if block and any(x.startswith("# user:") and f"format:{fmt}" in x for x in block):
                    return {"file": path.name, "line_offset": start, "raw_lines": [_USER_RE.sub("user:<redacted>", x) for x in block[:8]]}
                block, start = [], 0
                continue
            if not block:
                start = number
            block.append(line)
    return None


def example_rows(datasets: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for track in sc.TRACKS:
        learned, known = sc.learned_known(track)
        for fmt in sc.ALL_FORMATS:
            ex = _raw_example(datasets / f"{track}.slam.{sc.RELEASE}.dev", fmt)
            if ex is None:
                continue
            text = fmt in sc.TEXT_FORMATS
            prompt_line = next((x for x in ex["raw_lines"] if x.startswith("# prompt:")), None)
            words = [x.split()[1] for x in ex["raw_lines"] if x and not x.startswith("#")]
            out.append(
                {
                    "provenance_state": "observed_original" if text else "missing",
                    "track": track,
                    "exercise_modality": fmt,
                    "direction_id": sc.direction_id(*sc.direction_of(track, fmt)),
                    "raw_source": {"file": ex["file"], "line_offset": ex["line_offset"]},
                    "raw_lines_user_redacted": ex["raw_lines"],
                    "field_lineage": (
                        f"prompt <- raw line '{prompt_line}' (language {known}); reference tokens <- token column 2 "
                        f"{words} (language {learned}); the reference is NOT the prompt"
                        if text
                        else f"no '# prompt:' line exists; token words {words} are the transcription of audio in {learned}"
                    ),
                }
            )
    for state, why in (
        ("faithful_reconstruction", "no field of the raw data is used to rebuild a prompt; none needed"),
        ("generated_translation", "no prompt in the repository or in this audit was machine-translated"),
        ("inferred_or_unverified", "every prompt used is a raw '# prompt:' line; the only residual uncertainty is that authenticity rests on the changelog statement of the dataset provider"),
    ):
        out.append({"provenance_state": state, "count": 0, "examples": [], "evidence": why})
    return out
