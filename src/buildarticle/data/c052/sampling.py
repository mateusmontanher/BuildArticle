"""Deterministic, outcome-blind sampling for C0.5.2 (SLAM cohort, STAPLE sample, anchors)."""

import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.identity.mapping import read_json, rows, verify
from buildarticle.data.micro_pilot_sample import (
    MAX_EVENTS,
    MIN_ELIGIBLE,
    MIN_EVENTS,
    TRACKS,
    item_link,
    signature,
)
from buildarticle.data.splits import student_ref_of

SEED = 20261124
PER_TRACK = 5
STAPLE_N = 50
STAPLE_PARTITION = "train"
POLICY = (
    "study-train + source-train, 12-120 attempts, >=8 unique eligible items, >=2 days and "
    "sessions; 5/track; people disjoint from C0.5 and C0.5.1; greedy match to the C0.5.1 cohort "
    "on relative length and listening/tap shares; outcome-blind; seed 20261124"
)
STAPLE_POLICY = (
    "STAPLE en_pt train gold file only (dev/test never read for selection); stratified "
    "round-robin over surface-cue x translation-variant groups in SHA-256 order; no labels, "
    "weights or outcomes used; seed 20261124"
)


def ordered(keys: list[str] | set[str], salt: str) -> list[str]:
    return sorted(keys, key=lambda key: sha256(f"{SEED}:{salt}:{key}"))


def interleave(groups: dict[str, list[str]], salt: str) -> list[str]:
    ranked = [ordered(group, f"{salt}:{name}") for name, group in sorted(groups.items())]
    return [
        group[i]
        for i in range(max(map(len, ranked), default=0))
        for group in ranked
        if i < len(group)
    ]


# --------------------------------------------------------------------------------- SLAM cohort


def previous_people(
    eligible: list[tuple[str, list[dict[str, Any]], Any]],
    train: dict[str, str],
    cohorts: list[dict[str, Any]],
) -> set[str]:
    """Person groups already used by earlier cohorts, found by history signature (no raw IDs)."""
    people: set[str] = set()
    for cohort in cohorts:
        by_alias: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for event in cohort["events"]:
            by_alias[event["student_alias"]].append(event)
        sigs = {signature(h, "day_relative", "exercise_type") for h in by_alias.values()}
        for ref, history, _ in eligible:
            if signature(history, "days", "format") in sigs:
                people.add(train[ref])
    return people


def select_cohort(
    data: Path,
    db: sqlite3.Connection,
    *,
    earlier: list[dict[str, Any]],
    reference: dict[str, Any],
) -> dict[str, Any]:
    """Freeze ~10 new SLAM students. Never reads labels, outcomes or model output for selection."""
    split = read_json(data / "manifests/split-v1.json")
    split_path = data / "manifests/split-v1.csv"
    verify(split_path, split["csv_sha256"])
    with split_path.open(encoding="utf-8", newline="") as handle:
        train = {
            r["student_ref"]: r["group_key"]
            for r in csv.DictReader(handle)
            if r["split"] == "train" and r["track"] in TRACKS
        }
    manifest = read_json(data / "interim/slam/manifest.json")
    metrics = read_json(data / "manifests/m1_1_c0_metrics.json")
    fingerprint = db.execute("SELECT fingerprint FROM corpus").fetchone()
    if fingerprint is None or fingerprint[0] != metrics["corpus_fingerprint"]:
        raise ValueError("cache differs from the verified C0 snapshot")
    out: dict[str, Any] = {
        "sample_seed": SEED,
        "student_selection_policy": POLICY,
        "split_sha256": split["csv_sha256"],
        "corpus_fingerprint": fingerprint[0],
        "distributions": {},
        "excluded_people_by_track": {},
        "events": [],
    }
    reference_by_track: dict[str, list[list[dict[str, Any]]]] = defaultdict(list)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in reference["events"]:
        groups[event["student_alias"]].append(event)
    for history in groups.values():
        reference_by_track[history[0]["track"]].append(history)
    used: set[str] = set()
    for track in TRACKS:
        meta = manifest["tracks"][track]["outputs"]["exercises"]
        path = data / "interim/slam" / meta["path"]
        verify(path, meta["sha256"])
        counts: Counter[str] = Counter()
        histories: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows(path):
            if row["partition"] != "train":
                continue
            ref = student_ref_of(row["student_id"])
            if ref not in train:
                continue
            counts[ref] += 1
            if counts[ref] <= MAX_EVENTS:
                histories[ref].append(row)
            else:
                histories.pop(ref, None)
        eligible = []
        for ref, history in histories.items():
            if (
                len(history) < MIN_EVENTS
                or min(
                    len({int(r["days"]) for r in history}),
                    len({r["session_index"] for r in history}),
                )
                < 2
            ):
                continue
            links = [item_link(db, row) for row in history]
            if (
                len({lk["item_hash"] for lk in links if lk["item_hash"] is not None})
                >= MIN_ELIGIBLE
            ):
                eligible.append((ref, history, links))
        excluded = previous_people(eligible, train, earlier)
        pool = [x for x in eligible if train[x[0]] not in excluded]
        out["excluded_people_by_track"][track] = len(excluded)
        out["distributions"][track] = {
            "source_train_students": len(counts),
            "eligible_histories": len(eligible),
            "eligible_after_exclusion": len(pool),
            "attempts_per_student": {
                "min": min(counts.values()),
                "median": sorted(counts.values())[len(counts) // 2],
                "max": max(counts.values()),
            },
        }
        selected = []
        for ref_history in reference_by_track[track][:PER_TRACK]:

            def distance(
                cand: tuple[str, list[dict[str, Any]], Any],
                ref_history: list[dict[str, Any]] = ref_history,
            ) -> tuple[float, str]:
                ref, history, _ = cand
                mismatch = abs(len(history) - len(ref_history)) / len(ref_history)
                for mode in ("listen", "reverse_tap"):
                    mismatch += abs(
                        sum(r["format"] == mode for r in history) / len(history)
                        - sum(r["exercise_type"] == mode for r in ref_history) / len(ref_history)
                    )
                return mismatch, sha256(f"{SEED}:{ref}")

            free = [x for x in pool if train[x[0]] not in used]
            if not free:
                raise ValueError(f"not enough eligible new students for {track}")
            chosen = min(free, key=distance)
            used.add(train[chosen[0]])
            selected.append(chosen)
        for rank, (_, history, links) in enumerate(selected, start=1):
            alias = f"c052-{track}-{rank:02d}"
            paired = sorted(
                zip(history, links, strict=True),
                key=lambda x: (x[0]["days"], x[0]["sequence_index"]),
            )
            for index, (row, link) in enumerate(paired, start=1):
                expected = (
                    int(max(row["token_error_labels"]))
                    if "?" not in row["token_error_labels"]
                    else None
                )
                if row["y_exercise"] != expected:
                    raise ValueError("M1 outcome fails token reconciliation")
                out["events"].append(
                    {
                        "student_alias": alias,
                        "track": track,
                        "day_relative": row["days"],
                        "sequence_index": row["sequence_index"],
                        "session_index": row["session_index"],
                        "event_id_alias": f"{alias}-e{index:03d}",
                        "source_exercise_id_alias": f"{alias}-s{index:03d}",
                        "evidence_hash": link["evidence_hash"],
                        "canonical_item_hash": link["item_hash"],
                        "mapping_status": link["mapping_status"],
                        "exercise_type": row["format"],
                        "y_exercise": row["y_exercise"],
                        "response_time": row["duration_seconds"],
                    }
                )
    selection = [
        {k: v for k, v in e.items() if k not in {"y_exercise", "response_time"}}
        for e in out["events"]
    ]
    out["selection_sha256"] = sha256(canonical_json(selection))
    return out


def chronology_ok(events: list[dict[str, Any]]) -> bool:
    """Each student's events are listed in non-decreasing (day, sequence) order."""
    last: dict[str, tuple[float, int]] = {}
    for e in events:
        key = (float(e["day_relative"]), int(e["sequence_index"]))
        if e["student_alias"] in last and key < last[e["student_alias"]]:
            return False
        last[e["student_alias"]] = key
    return True


def cohort_summary(cohort: dict[str, Any], db: sqlite3.Connection) -> dict[str, Any]:
    """Descriptive audit of the frozen cohort (no labels involved)."""
    by_student: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in cohort["events"]:
        by_student[e["student_alias"]].append(e)
    item_counts = Counter(e["evidence_hash"] for e in cohort["events"])
    eligible = {e["evidence_hash"] for e in cohort["events"] if e["canonical_item_hash"]}
    students = {}
    for alias, events in sorted(by_student.items()):
        students[alias] = {
            "track": events[0]["track"],
            "events": len(events),
            "days": len({e["day_relative"] for e in events}),
            "sessions": len({e["session_index"] for e in events}),
            "unique_items": len({e["evidence_hash"] for e in events}),
            "unique_eligible_items": len(
                {e["evidence_hash"] for e in events if e["canonical_item_hash"]}
            ),
            "unclassifiable_listening_events": sum(not e["canonical_item_hash"] for e in events),
        }
    cached: Counter[str] = Counter()
    for key in eligible:
        for name, protocol in (("v1", "c0.5-jev-noul-v1"), ("v2", "c0.5.1-jev-noul-v2")):
            hit = db.execute(
                "SELECT 1 FROM label_cache WHERE item_hash=? AND annotation_protocol_version=? "
                "AND status IN ('classified','abstained','needs_review')",
                (key, protocol),
            ).fetchone()
            cached[name] += bool(hit)
    return {
        "chronology_ok": chronology_ok(cohort["events"]),
        "students": students,
        "students_per_track": dict(Counter(s["track"] for s in students.values())),
        "events": len(cohort["events"]),
        "unique_items": len(item_counts),
        "unique_eligible_items": len(eligible),
        "unclassifiable_listening_events": sum(
            not e["canonical_item_hash"] for e in cohort["events"]
        ),
        "repeated_item_frequency": {
            str(k): v for k, v in sorted(Counter(item_counts.values()).items())
        },
        "previous_cache_hits_among_eligible": dict(cached),
    }


# ---------------------------------------------------------------------------------------- STAPLE

CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("question", re.compile(r"\?")),
    ("conditional", re.compile(r"\bif\b", re.I)),
    ("negation", re.compile(r"\b(not|no|never|nobody|nothing|none|neither|nowhere)\b|n't", re.I)),
    ("modal", re.compile(r"\b(can|could|must|should|may|might|would|shall)\b", re.I)),
    ("future", re.compile(r"\bwill\b|going to|'ll\b", re.I)),
    ("progressive", re.compile(r"\b(am|is|are|was|were)\s+\w+ing\b|'(m|re)\s+\w+ing\b", re.I)),
    ("comparison", re.compile(r"\b(than|more|most|better|worse|best|worst)\b", re.I)),
    (
        "connector",
        re.compile(r"\b(because|when|while|although|but|which|who|whom|whose|so)\b", re.I),
    ),
    (
        "number_time",
        re.compile(r"\d|\b(today|tomorrow|yesterday|o'clock|monday|friday|sunday)\b", re.I),
    ),
    ("past", re.compile(r"\b(was|were|did|had)\b|\b\w+ed\b", re.I)),
    ("possessive", re.compile(r"\b(my|your|his|her|our|their|its)\b", re.I)),
)
MULTI_CUE = 4


def staple_cues(prompt: str) -> list[str]:
    return [name for name, pattern in CUES if pattern.search(prompt)]


def staple_group(prompt: str, translations: int) -> str:
    """Sampling stratum from surface cues only. These cues are NOT labels of any kind."""
    cues = staple_cues(prompt)
    if len(prompt.split()) <= 3:
        stratum = "short_expression"
    elif len(cues) >= MULTI_CUE:
        stratum = "multi_cue_possibly_ambiguous"
    else:
        stratum = cues[0] if cues else "plain_declarative"
    band = "many_translations" if translations >= 200 else "few" if translations <= 24 else "mid"
    return f"{stratum}|{band}"


def select_staple(db: sqlite3.Connection, data: Path, n: int = STAPLE_N) -> list[dict[str, Any]]:
    """Choose n STAPLE en_pt items from the train gold file. Dev/test are never queried."""
    candidates = db.execute(
        """
        SELECT m.source_id, m.line_number, m.source_file, m.source_digest, m.evidence_used,
               m.item_hash, c.payload
        FROM source_item_map m JOIN canonical_items c ON c.item_hash=m.item_hash
        WHERE m.dataset='staple' AND m.track='en_pt' AND m.partition=?
          AND m.mapping_status='classifiable'
        """,
        (STAPLE_PARTITION,),
    ).fetchall()
    by_group: dict[str, list[str]] = defaultdict(list)
    info: dict[str, dict[str, Any]] = {}
    for row in candidates:
        payload = json.loads(row["payload"])
        group = staple_group(
            payload["prompt_normalized"], len(payload["reference_material_normalized"])
        )
        info[row["item_hash"]] = {
            "canonical_item_hash": row["item_hash"],
            "payload": row["payload"],
            "source_native_id": row["source_id"],
            "source_line": row["line_number"],
            "source_file": row["source_file"],
            "source_digest": row["source_digest"],
            "evidence_used": row["evidence_used"],
            "partition": STAPLE_PARTITION,
            "blind_gold_provenance": "train gold file: prompt plus accepted translations",
            "sampling_group": group,
            "surface_cues": staple_cues(payload["prompt_normalized"]),
            "accepted_translation_count": len(payload["reference_material_normalized"]),
        }
        by_group[group].append(row["item_hash"])
    chosen = interleave(by_group, "staple")[:n]
    if len(chosen) < n:
        raise ValueError("not enough STAPLE candidates")
    return [info[k] for k in chosen]
