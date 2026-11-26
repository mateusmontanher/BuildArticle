"""G5.2-R residual outcome-access investigation and remediation (risks R2 and R3).

Researcher authorisation 2026-11-27 (bounded): inventory every outcome-bearing source, extend the
application-level guard (:mod:`buildarticle.data.c064.outcome_guard`) and investigate the C0.6.3
presence-review bundle. It does NOT read outcome VALUES, engineer features, train, touch
population B or G6, and it does not change partition Policy B.

What this module reads (all through explicitly authorised metadata projections):

* whole-file size and SHA-256 of each registered source (bytes hashed, never decoded);
* CSV header rows, JSON/JSONL key names, ZIP member lists, SQLite schema and ``COUNT(*)`` of
  identifier columns (outcome columns refused by an SQLite authorizer);
* from the C0.6.3 bundle: ONLY the ``student_alias``, ``original_event_alias`` and
  ``project_split_v1`` columns of the slice CSV (outcome column refused by the projection);
* the M1 student list (``student_id``, ``track``; no outcome field) to recompute the C0.6.3
  salted aliases, and ``split-v1.csv`` through :class:`buildarticle.data.splits.SplitAssignment`.

The sanitized replacement bundle is written by copying every member verbatim except the slice
CSV, whose student, event and outcome columns are dropped while parsing. The original bundle is
never modified (SHA-256 recorded before and after). Registered source paths come from the guard
registry: this module holds no literal path of a registered source.

Run: ``python -m buildarticle.data.c064.g52r.residual_access`` (deterministic; no timestamps).
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import sqlite3
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data import splits
from buildarticle.data.c063 import operational
from buildarticle.data.c064 import outcome_guard as og
from buildarticle.data.c064.g52r import common as c

OUT = c.OUT / "residual"
SANITIZED = OUT / "sanitized"
RESTRICTED = OUT / "restricted"
STUDENT_LIST = c.ROOT / "data/interim/slam/students.jsonl.gz"
PROTOCOL = c.ROOT / "data/manifests/c064_g52r_partition_protocol_v1.json"

INVENTORY_JSON = SANITIZED / "outcome_source_inventory.json"
C063_JSON = SANITIZED / "c063_bundle_investigation.json"
REPORT_MD = SANITIZED / "residual_access_report.md"
DEPENDENCIES_JSON = SANITIZED / "dependencies.json"
SANITIZED_ZIP = SANITIZED / "m1_1_c063_PRESENCE_REVIEW_BUNDLE_SANITIZED.zip"
RESTRICTED_SLICE = RESTRICTED / "c063_slice_students.csv"

C063_BUNDLE_ID = "c063_presence_bundle"
C063_SLICE_MEMBER = "analysis/" + og.source("c063_projection_demo").pattern
# Student outcome column of the slice (operational.py L123). Read by name only, never projected.
C063_OUTCOME_COLUMNS = ("observed_outcome",)
C063_ID_COLUMNS = ("student_alias", "original_event_alias")
C063_SPLIT_COLUMN = "project_split_v1"
G1_TRACK = "en_es"  # C0.6.4 SLAM selection (G1 manifest; partition I1.d)
OTHER_TRACK_NOTE = (
    "held-out students of other M1 tracks (outside the C0.6.4 SLAM selection, still project "
    "split-v1 validation/test students)"
)
SUMMARY_COUNT_KEYS = ("slice_students", "slice_events", "slice_projection_rows")
ID_NAME = re.compile(r"(?i)student|user_id|event_alias|event_id|person_id")
SPLITS = ("train", "validation", "test")

# Commit facts (git log; verified 2026-11-27).
COMMITS = {
    "split_v1_frozen": {"commit": "201e403", "date": "2026-11-21 13:30:59 -0300",
                        "note": "only commit touching data/manifests/split-v1.csv"},
    "c063_bundle_built": {"commit": "d8364ca", "date": "2026-11-23 20:31:56 -0300",
                          "note": "C0.6.3 run; bundle zip is git-ignored (.gitignore L92)"},
    "c05_smoke_fits": {"commit": "b2e4c1b", "note": "only model fits in the repository (E6)"},
}  # fmt: skip

# Historical, authorised readers of each registered source (code/docs; guard not wired there).
LEGITIMATE_READERS: dict[str, list[str]] = {
    "m1_exercises_tree": ["M1 SLAM parser (src/buildarticle/data/slam/; docs/slam-processing.md)"],
    "m1_events_tree": [
        "M1 assembly; C0.5 micro-pilot sampling; C0.6.3 operational.py (outcome audit E1, E6, E10)"
    ],
    "m1_label_stats_tree": ["M1 parser statistics / reports (src/buildarticle/data/slam/)"],
    "key_files": [
        "M1 SLAM parser (dev/test labels merged from .key)",
        "C0.6.4 G1 materialisation: c064/g1/stream.py L256-326 (train students only)",
    ],
    "slam_raw_files": [
        "Gate A inventory (data/inventory.py); M1 SLAM parser",
        "C0.6.4 G0 census: c064/slam_census.py, build_tables.py, independent_recompute.py",
        "C0.6.4 G1 materialisation: c064/g1/stream.py, run.py, bundle.py (raw_user_ids)",
    ],
    "c0_identity_db": [
        "C0 identity build (src/buildarticle/data/identity/)",
        "C0.5-C0.6.3 label caches (label_cache, c05x/c06x usage tables); c063/operational.py",
        "C0.6.4 G0 build_tables.reconcile_identity_db + provenance hashing",
    ],
    "c0_metrics_aggregate": ["C0 identity commands (outcome_counts per track)"],
    "c0_metrics_manifest": ["C0 identity commands (outcome_counts per track)"],
    "g1_train_outcomes": ["C0.6.4 G1 materialise/verify/evidence (hash + Y_error summary)"],
    "g1_validation_events": ["C0.6.4 G1 materialise/verify (structure only)"],
    "g1_test_events": ["C0.6.4 G1 materialise/verify (structure only)"],
    "c05_frozen_sample": ["C0.5 micro-pilot (micro_pilot_*), c051/c052 commands (cohort reuse)"],
    "c051_cohort": ["C0.5.1 commands; C0.5.2 commands (disjointness)"],
    "c052_cohort": ["C0.5.2 sampling/export; C0.5.3 commands"],
    "micro_pilot_events_report": ["C0.5 micro-pilot report export"],
    "c051_events_report": ["C0.5.1 report export"],
    "c052_review_bundle": ["C0.5.2 bundle build; C0.5.3 baseline bundle check"],
    "c053_review_bundle": ["C0.5.3 bundle build"],
    "c063_presence_bundle": ["C0.6.3 build.py (writer only)"],
    "c063_projection_demo": ["C0.6.3 build.py / operational.py (writer only)"],
}

# Files that look outcome-related by name but were checked and are NOT student outcomes.
CHECKED_NOT_OUTCOME: list[dict[str, str]] = [
    {"what": "STAPLE gold files (datasets/staple-2020*/)",
     "why": "weighted accepted translations of prompts; no student and no outcome"},
    {"what": "production / scale SQLite stores: attempts.outcome, g4_attempts.outcome",
     "why": "LLM classification attempt outcome (classified/none/invalid...), not a student "
            "outcome (c064/g2/runs.py L231-246)"},
    {"what": "G2/G3/G3.1/G4/scale bundles: 'outcome' fields in pilot/validation outputs",
     "why": "LLM classification status (c064/g2/metrics.py L158-164)"},
    {"what": "G1 review bundle analysis/train_outcome_summary.csv",
     "why": "pooled Y_error counts of project-TRAIN students only (E12); aggregate, not row-level"},
    {"what": "G0 bundle / data/processed/m1_1_c064 'events_with_valid_outcome'",
     "why": "counts of structurally valid labels, never of values (E11)"},
    {"what": "data/processed/m1_1_c053/paired-sample.json",
     "why": "key names checked: no outcome field (the C0.5.3 outcomes live in its bundle)"},
    {"what": "data/interim/slam/students.jsonl.gz",
     "why": "per-student metadata (ids, days, counts, partitions); no outcome field"},
    {"what": "data/reports/slam-label-bias.md, split-coverage.md, source-audit.md, "
             "data/manifests/source-profile.json",
     "why": "prose/aggregate held-out label rates already seen (risk R1); not registered because "
            "no row-level outcome and earlier stages regenerate them; disclosed in outcome audit"},
]  # fmt: skip


# ----------------------------------------------------------------------------- helpers
def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(c.ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def key_paths(obj: Any, prefix: str = "", out: set[str] | None = None) -> set[str]:
    """Key paths (names only, list indices collapsed to ``[]``)."""
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            out.add(p)
            key_paths(v, p, out)
    elif isinstance(obj, list):
        for v in obj:
            key_paths(v, prefix + "[]", out)
    return out


def member_names(name: str, data: bytes) -> tuple[str, list[str]]:
    """(kind, column/key names) of a ZIP member; values are parsed and discarded."""
    if name.endswith(".csv"):
        return "csv", next(csv.reader(io.StringIO(data.decode("utf-8"))), [])
    if name.endswith(".jsonl"):
        names: set[str] = set()
        for line in data.decode("utf-8").splitlines():
            if line.strip():
                key_paths(json.loads(line), "", names)
        return "jsonl", sorted(names)
    if name.endswith(".json"):
        return "json", sorted(key_paths(json.loads(data.decode("utf-8"))))
    return "other", []


def leaf(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def guard_status_before(path: Path) -> str:
    """Status under the pre-remediation guard (M1 trees + G5 markers only)."""
    tree = og.m1_tree_of(path)
    if tree is not None:
        return f"BLOCKED (M1 tree {tree})"
    low = og.normalise(path)
    marker = next((m for m in og.G5_FORBIDDEN_MARKERS if m in low), None)
    if marker is not None:
        return f"BLOCKED (marker {marker!r})"
    return "UNGUARDED"


def guard_status_after(path: Path) -> str:
    reason = og.violation_of(path)
    return "ALLOWED" if reason is None else f"BLOCKED ({reason})"


# ----------------------------------------------------------------------- verification
def verify_fields(path: Path) -> dict[str, Any]:
    """Outcome-like field names found by a metadata-only look (or why the file was not opened)."""
    name = path.name.lower()
    if name.startswith("._"):
        return {"method": "not opened", "note": "AppleDouble metadata stub (no data)"}
    if ".sqlite3" in name and not name.endswith(("-wal", "-shm")):
        cx = og.open_identity_metadata(path)
        try:
            tables = [
                r[0]
                for r in cx.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                )
            ]
            flagged = {}
            for t in tables:
                cols = [r[1] for r in cx.execute(f'PRAGMA table_info("{t}")')]
                hit = [col for col in cols if col.lower() in ("outcome", "y_exercise", "y_error")]
                if hit:
                    flagged[t] = hit
            rows = (
                {
                    f"{d}/{p}": n
                    for d, p, n in cx.execute(
                        "SELECT dataset, partition, COUNT(*) FROM source_item_map GROUP BY 1, 2 "
                        "ORDER BY 1, 2"
                    )
                }
                if "source_item_map" in tables
                else {}
            )
            denied = False
            try:
                cx.execute("SELECT outcome FROM source_item_map LIMIT 0").fetchall()
            except sqlite3.DatabaseError:
                denied = True
        finally:
            cx.close()
        return {"method": "sqlite schema + COUNT(*) (authorizer denies outcome columns)",
                "outcome_columns": flagged, "source_item_map_rows_by_dataset_partition": rows,
                "authorizer_denied_select_outcome": denied}  # fmt: skip
    if name.endswith(".csv"):
        with path.open(encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh), [])
        return {
            "method": "csv header",
            "outcome_columns": [h for h in header if h in ("y_exercise", "observed_outcome")],
        }
    if name.endswith(".json"):
        keys = key_paths(json.loads(path.read_text(encoding="utf-8")))
        wanted = ("y_exercise", "outcome_counts", "outcome", "token_labels")
        return {
            "method": "json key names",
            "outcome_fields": sorted(k for k in keys if leaf(k) in wanted),
        }
    if name.endswith(".zip"):
        zip_hits: dict[str, list[str]] = {}
        for m in og.zip_member_names(path):
            if m.endswith(".csv"):
                header = og.zip_csv_header(path, m)
                hit = [h for h in header if h.startswith("y_exercise") or h == "observed_outcome"]
                if hit:
                    zip_hits[m] = hit
        return {"method": "zip member CSV headers", "outcome_columns": zip_hits}
    return {
        "method": "not opened",
        "note": "blocked or raw provider format; field from code/docs (outcome audit)",
    }


def inventory() -> dict[str, Any]:
    rows = []
    for src, path in og.registered_files():
        size, sha = og.file_fingerprint(path)
        rows.append({
            "source_id": src.source_id,
            "path": rel(path),
            "size": size,
            "sha256": sha,
            "granularity": src.granularity,
            "outcome_fields": list(src.outcome_fields),
            "verification": verify_fields(path),
            "coverage": src.coverage,
            "previous_guard_status": guard_status_before(path),
            "new_guard_status": guard_status_after(path),
            "legitimate_readers": LEGITIMATE_READERS.get(src.source_id, []),
            "appledouble_stub": path.name.startswith("._"),
        })  # fmt: skip
    registry = [
        {"source_id": s.source_id, "kind": s.kind, "pattern": s.pattern,
         "outcome_fields": list(s.outcome_fields), "granularity": s.granularity,
         "coverage": s.coverage, "files_on_disk": sum(1 for r in rows
                                                       if r["source_id"] == s.source_id)}
        for s in og.REGISTRY
    ]  # fmt: skip
    newly = [r["path"] for r in rows if r["previous_guard_status"] == "UNGUARDED"]
    return {
        "schema": "c064-g52r-outcome-source-inventory-v1",
        "authorisation": "researcher 2026-11-27, bounded residual investigation (R2, R3)",
        "method": "registry walk of datasets/ and data/; whole-file sha256; headers, key names and "
        "SQLite schema only; no outcome value read",
        "registry": registry,
        "files": rows,
        "summary": {
            "registered_sources": len(og.REGISTRY),
            "files": len(rows),
            "files_excluding_appledouble_stubs": sum(1 for r in rows if not r["appledouble_stub"]),
            "previously_unguarded_files": len(newly),
            "previously_unguarded_non_stub_files": sum(
                1
                for r in rows
                if r["previous_guard_status"] == "UNGUARDED" and not r["appledouble_stub"]
            ),
            "now_blocked_files": sum(1 for r in rows if r["new_guard_status"] != "ALLOWED"),
        },
        "checked_not_outcome_bearing": CHECKED_NOT_OUTCOME,
        "notes": [
            "es_en provider train file is absent on disk (only its AppleDouble stub exists).",
            "AppleDouble '._*' stubs (macOS metadata, ~200 bytes) match the raw-SLAM patterns and "
            "are blocked too; they hold no data.",
        ],
    }


# ------------------------------------------------------------------------- C0.6.3 bundle
def c063_bundle_path() -> Path:
    return c.ROOT / og.source(C063_BUNDLE_ID).pattern


def alias_index(wanted: set[str]) -> tuple[dict[str, list[tuple[str, str]]], int]:
    """alias -> [(project student_id, track)] for the wanted aliases; plus colliding aliases."""
    seen: Counter[str] = Counter()
    hits: dict[str, list[tuple[str, str]]] = defaultdict(list)
    with gzip.open(STUDENT_LIST, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            sid, track = rec["student_id"], rec["track"]
            a = operational.alias("S", sid, 8)
            seen[a] += 1
            if a in wanted:
                hits[a].append((sid, track))
    collisions = sum(1 for n in seen.values() if n > 1)
    return dict(hits), collisions


def sanitize_member(data: bytes, drop: set[str]) -> bytes:
    rows = csv.reader(io.StringIO(data.decode("utf-8"), newline=""))
    header = next(rows)
    keep = [i for i, h in enumerate(header) if h not in drop]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([header[i] for i in keep])
    for r in rows:
        if r:
            w.writerow([r[i] for i in keep])
    return buf.getvalue().encode("utf-8")


SANITIZATION_NOTE = """# Sanitized C0.6.3 presence-review bundle (G5.2-R residual remediation)

This archive is a copy of `m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip` in which every member is
byte-identical to the original EXCEPT `{member}`, from which the columns
{dropped} were removed (student alias, event alias and the observed student
outcome). All other columns and rows are kept in the original order.

`manifest.json` is copied verbatim, so its hash entry for `{member}` describes the ORIGINAL
member. The original archive is retained unchanged as RESTRICTED historical evidence (sha256
{orig_sha}); see `c063_bundle_investigation.json` of G5.2-R residual.
"""


def write_sanitized_zip(bundle: Path, drop: dict[str, list[str]], orig_sha: str) -> list[str]:
    SANITIZED_ZIP.parent.mkdir(parents=True, exist_ok=True)
    note = SANITIZATION_NOTE.format(
        member=C063_SLICE_MEMBER, dropped=", ".join(f"`{x}`" for x in drop[C063_SLICE_MEMBER]),
        orig_sha=orig_sha)  # fmt: skip
    written = []
    with zipfile.ZipFile(bundle) as zin, zipfile.ZipFile(SANITIZED_ZIP, "w") as zout:
        for name in zin.namelist():
            data = zin.read(name)
            if name in drop:
                data = sanitize_member(data, set(drop[name]))
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zout.writestr(info, data, compresslevel=9)
            written.append(name)
        info = zipfile.ZipInfo("SANITIZATION_NOTE.md", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zout.writestr(info, note.encode("utf-8"), compresslevel=9)
    return written


REFERENCE_SCAN_EXCLUDED = (
    "src/buildarticle/data/c063/",
    "src/buildarticle/data/c064/g52r/",
    "src/buildarticle/data/c064/outcome_guard.py",
    "tests/test_c064_g52r",
)
# Mentions that only point a reader to the C0.6.3 report (verified by reading the line).
REFERENCE_POINTERS = {"docs/m1_1_c063_implementation.md": "L3: link to the C0.6.3 report bundle"}


def references_outside_c063() -> list[str]:
    """Code/doc files mentioning the slice outside its writer and the G5.2-R audit modules."""
    hits = []
    stems = ("operational_projection", "PRESENCE_REVIEW_BUNDLE")
    for top in ("src", "docs", "tests"):
        for p in sorted((c.ROOT / top).rglob("*")):
            if p.suffix not in (".py", ".md") or "__pycache__" in p.parts:
                continue
            r = rel(p)
            if r.startswith(REFERENCE_SCAN_EXCLUDED):
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            if any(s in text for s in stems):
                hits.append(r)
    return hits


def c063_investigation() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    bundle = c063_bundle_path()
    size_before, sha_before = og.file_fingerprint(bundle)
    members: list[dict[str, Any]] = []
    with zipfile.ZipFile(bundle) as z:
        for name in z.namelist():
            kind, names = member_names(name, z.read(name))
            members.append({
                "member": name,
                "kind": kind,
                "n_names": len(names),
                "identifier_columns": [n for n in names if kind == "csv" and ID_NAME.search(n)],
                "student_outcome_columns": [n for n in names if leaf(n) in C063_OUTCOME_COLUMNS],
                "names": names,
            })  # fmt: skip
    # Count fields of the C0.6.3 summary (counts only; no outcome value or rate exists there).
    summary_member = C063_SLICE_MEMBER.replace("_demo.csv", "_summary.json")
    with zipfile.ZipFile(bundle) as z:
        bundle_summary = json.loads(z.read(summary_member).decode("utf-8"))
    summary_counts = {k: bundle_summary[k] for k in SUMMARY_COUNT_KEYS}
    slice_header = og.zip_csv_header(bundle, C063_SLICE_MEMBER)
    projected = og.zip_csv_project(bundle, C063_SLICE_MEMBER, (*C063_ID_COLUMNS, C063_SPLIT_COLUMN))
    rows_by_alias: Counter[str] = Counter()
    events_by_alias: dict[str, set[str]] = defaultdict(set)
    bundle_split: dict[str, set[str]] = defaultdict(set)
    for student_alias, event_alias, split in projected:
        rows_by_alias[student_alias] += 1
        events_by_alias[student_alias].add(event_alias)
        bundle_split[student_alias].add(split)
    aliases = set(rows_by_alias)
    hits, collisions = alias_index(aliases)
    assignment = splits.SplitAssignment.from_csv(c.SPLIT_V1_CSV)
    restricted: list[dict[str, Any]] = []
    for a in sorted(aliases):
        matches = hits.get(a, [])
        resolved = [(sid, tr, assignment.split_of(sid)) for sid, tr in matches if sid in assignment]
        restricted.append({
            "student_ref8": splits.student_ref_of(matches[0][0])[:8] if len(matches) == 1 else "",
            "track": matches[0][1] if len(matches) == 1 else "",
            "alias_matches": len(matches),
            "split_v1": resolved[0][2] if len(resolved) == 1 else "UNRESOLVED",
            "split_in_bundle_column": "|".join(sorted(bundle_split[a])),
            "events": len(events_by_alias[a]),
            "projection_rows": rows_by_alias[a],
        })  # fmt: skip
    restricted.sort(
        key=lambda r: (
            SPLITS.index(r["split_v1"]) if r["split_v1"] in SPLITS else 9,
            r["student_ref8"],
        )
    )
    students_by_split = Counter(r["split_v1"] for r in restricted)
    events_by_split = Counter[str]()
    rows_by_split = Counter[str]()
    for r in restricted:
        events_by_split[r["split_v1"]] += r["events"]
        rows_by_split[r["split_v1"]] += r["projection_rows"]
    by_split_track: dict[str, dict[str, int]] = {}
    for r in restricted:
        cell = by_split_track.setdefault(
            f"{r['split_v1']}/{r['track']}", {"students": 0, "events": 0}
        )
        cell["students"] += 1
        cell["events"] += r["events"]
    heldout_g1_track = {k: v for k, v in by_split_track.items()
                        if k.split("/")[0] in ("validation", "test")
                        and k.endswith("/" + G1_TRACK)}  # fmt: skip
    agree = sum(1 for r in restricted if r["split_v1"] == r["split_in_bundle_column"])
    heldout_students = sum(n for s, n in students_by_split.items() if s in ("validation", "test"))
    heldout_events = sum(n for s, n in events_by_split.items() if s in ("validation", "test"))

    drop = {
        C063_SLICE_MEMBER: [
            h for h in slice_header if h in C063_OUTCOME_COLUMNS or h in C063_ID_COLUMNS
        ]
    }
    other_id = [m for m in members if m["identifier_columns"] and m["member"] != C063_SLICE_MEMBER]
    for m in other_id:
        drop[m["member"]] = list(m["identifier_columns"])
    write_sanitized_zip(bundle, drop, sha_before)
    san_size, san_sha = og.file_fingerprint(SANITIZED_ZIP)
    with zipfile.ZipFile(SANITIZED_ZIP) as z:
        san_header = next(csv.reader(io.StringIO(z.read(C063_SLICE_MEMBER).decode("utf-8"))))
        san_members = z.namelist()
    size_after, sha_after = og.file_fingerprint(bundle)

    split_v1_sha = c.sha256_file(c.SPLIT_V1_CSV)
    protocol = c.read_json(PROTOCOL)
    refs = references_outside_c063()
    consumers = [r for r in refs if r not in REFERENCE_POINTERS]
    summary_keys = next(m for m in members if m["member"].endswith("projection_summary.json"))
    summary_value_like = [
        k
        for k in summary_keys["names"]
        if re.search(r"(?i)rate|mean|share|proportion|accuracy", leaf(k))
    ]

    def axis(value: str, evidence: str) -> dict[str, str]:
        return {"value": value, "evidence": evidence}

    influence = {
        "present_in_bundle": axis(
            "TRUE",
            f"{C063_SLICE_MEMBER} header has "
            f"{list(C063_OUTCOME_COLUMNS)}; c063/operational.py L123",
        ),
        "decoded": axis(
            "TRUE",
            "c063/operational.py L57-93 (identity DB outcome + M1 event "
            "'response' loaded for 3,504 matched events, equality check)",
        ),
        "descriptively_summarised": axis(
            "FALSE" if not summary_value_like else "UNKNOWN",
            "operational_projection_summary.json key names are counts and boolean checks only "
            f"(value-like keys found: {summary_value_like}); operational.py L134-169",
        ),
        "used_in_partition_assignment": axis(
            "FALSE",
            f"split-v1 frozen at {COMMITS['split_v1_frozen']['commit']} "
            f"({COMMITS['split_v1_frozen']['date']}) before the bundle "
            f"({COMMITS['c063_bundle_built']['commit']}, {COMMITS['c063_bundle_built']['date']}); "
            "split-v1.csv has no later commit; ADR-0014 decision 3 (IDs and strata only); "
            "Policy B protocol derives from split-v1 unchanged",
        ),
        "used_in_subject_taxonomy_decisions": axis(
            "FALSE" if not consumers else "UNKNOWN",
            "scan of src/, docs/, tests/ outside c063/ and the G5.2-R audit: mentions "
            f"{refs or 'none'}, of which report pointers {sorted(REFERENCE_POINTERS)} and "
            f"consumers {consumers or 'none'}; C0.6.4 G2-G3.1 taxonomy work is source-only "
            "(g2/audit.py L98, g3/audit.py L81 refuse outcome paths)",
        ),
        "used_in_annotation_decisions": axis(
            "FALSE",
            "annotation inputs are prompt text only (ADR-0013 L28-31; E14); slice not "
            "referenced by c06x/c064 annotation code",
        ),
        "used_in_eligibility_thresholds": axis(
            "FALSE",
            "G5 thresholds/policy grid are metadata constants (c064/g5/common.py CONFIG, "
            "PROPOSED_NOT_FROZEN); no reference to the slice",
        ),
        "used_in_feature_engineering": axis(
            "FALSE",
            "no feature code exists in the repository after C0.5; operational.py L135 "
            "'no P training, no feature engineering'",
        ),
        "used_in_model_training_or_selection": axis(
            "FALSE",
            "the only fits are the C0.5 smoke tests (b2e4c1b, E6), which predate C0.6.3; "
            "no model selection exists in the repository",
        ),
        "row_values_viewed_by_humans_or_agents": axis(
            "UNKNOWN",
            "the bundle was produced for review (README_FIRST/report); no record shows "
            "whether a reviewer or agent opened the slice CSV",
        ),
    }
    adjudication = heldout_students > 0
    result = {
        "schema": "c064-g52r-c063-bundle-investigation-v1",
        "authorisation": "researcher 2026-11-27, bounded residual investigation (R3)",
        "bundle": {
            "path": rel(bundle),
            "status": "RESTRICTED_HISTORICAL_EVIDENCE",
            "guard": guard_status_after(bundle),
            "size_before": size_before, "sha256_before": sha_before,
            "size_after": size_after, "sha256_after": sha_after,
            "unchanged": sha_before == sha_after and size_before == size_after,
            "members": len(members),
        },
        "members": members,
        "slice": {
            "member": C063_SLICE_MEMBER,
            "header": slice_header,
            "student_identifier_columns": list(C063_ID_COLUMNS),
            "student_outcome_columns": list(C063_OUTCOME_COLUMNS),
            "split_column": C063_SPLIT_COLUMN,
            "projected_columns_read": [*C063_ID_COLUMNS, C063_SPLIT_COLUMN],
            "outcome_column_read": False,
            "projection_rows": sum(rows_by_alias.values()),
            "students": len(aliases),
            "events": sum(len(v) for v in events_by_alias.values()),
            "bundle_summary_counts": summary_counts,
            "events_without_rows": summary_counts["slice_events"]
            - sum(len(v) for v in events_by_alias.values()),
            "events_without_rows_note": "operational.py L111-128 writes one row per STABLE "
            "subject; a slice event whose item has no stable two-pass subject produces no row, "
            "so its outcome is not in the CSV (it is counted in summary slice_events only)",
            "selection": "top-5 students by number of events matched to the 80 newly labelled "
            "SLAM items (operational.py L100-101, Counter.most_common); outcome-blind, "
            "split-blind",
        },
        "split_mapping": {
            "method": "alias = 'S' + sha256('c063-operational-demo-v1|' + project student_id)[:8] "
            "(c063/operational.py L19-24, L115) recomputed over the M1 student list; split via "
            "splits.SplitAssignment.from_csv(split-v1.csv).split_of(student_id) (student_ref = "
            "sha256('buildarticle.split.student.v1|' + student_id)[:32])",
            "student_list_rows_alias_collisions": collisions,
            "aliases_resolved_uniquely": sum(1 for r in restricted if r["alias_matches"] == 1),
            "students_by_split": {s: students_by_split.get(s, 0) for s in (*SPLITS, "UNRESOLVED")},
            "events_by_split": {s: events_by_split.get(s, 0) for s in (*SPLITS, "UNRESOLVED")},
            "projection_rows_by_split": {s: rows_by_split.get(s, 0)
                                         for s in (*SPLITS, "UNRESOLVED")},
            "by_split_and_track": dict(sorted(by_split_track.items())),
            "bundle_split_column_agrees_with_split_v1": f"{agree}/{len(restricted)}",
            "split_v1_csv_sha256": split_v1_sha,
        },
        "heldout_exposure": {
            "heldout_students": heldout_students,
            "heldout_events": heldout_events,
            "heldout_in_c064_slam_track": heldout_g1_track,
            "statement": (
                f"{heldout_students} of the {len(aliases)} slice students are project "
                f"validation/test students; {heldout_events} of their events carry an observed "
                "outcome stored row-level in the original bundle. In the C0.6.4 SLAM track "
                f"({G1_TRACK}, the G1/Policy B population) this is "
                f"{sum(v['students'] for v in heldout_g1_track.values())} held-out student(s) "
                f"with {sum(v['events'] for v in heldout_g1_track.values())} event(s) "
                f"({heldout_g1_track}); the rest are {OTHER_TRACK_NOTE}."
                if adjudication else
                "No slice student is a project validation/test student; the row-level outcomes "
                "in the bundle belong to project-train students only."),
            "effect_on_independence": (
                "Row-level outcomes of these held-out students' events were exported and may have "
                "been seen descriptively (axis row_values_viewed UNKNOWN); they were not used for "
                "any decision. Validation/test independence is weakened for these students' "
                "events only in the sense of possible human/agent exposure, not of model use. "
                "Phases 3-5 of G5.2-R are source-only and use the training population only; they "
                "do not touch the evaluation population."
                if adjudication else
                "No effect on validation/test independence from this bundle."),
            "status": "REQUIRES_RESEARCHER_ADJUDICATION" if adjudication else "NO_ACTION_REQUIRED",
            "partition_changed": False,
            "policy_b_protocol_semantic_fingerprint": protocol.get("semantic_fingerprint", {})
            .get("value"),
        },
        "influence": influence,
        "commits": COMMITS,
        "sanitized_replacement": {
            "path": rel(SANITIZED_ZIP),
            "size": san_size,
            "sha256": san_sha,
            "members": len(san_members),
            "dropped_columns": drop,
            "slice_header_after": san_header,
            "added_member": "SANITIZATION_NOTE.md",
            "other_members": "byte-identical copies",
        },
    }  # fmt: skip
    return result, restricted


# ------------------------------------------------------------------------------ report
def fmt_table(rows: list[list[str]]) -> str:
    head = "| " + " | ".join(rows[0]) + " |\n| " + " | ".join("---" for _ in rows[0]) + " |\n"
    return head + "".join("| " + " | ".join(r) + " |\n" for r in rows[1:])


def render_report(inv: dict[str, Any], c63: dict[str, Any]) -> str:
    by_src: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in inv["files"]:
        by_src[r["source_id"]].append(r)
    table = [
        [
            "source",
            "files (excl. stubs)",
            "outcome field",
            "granularity",
            "coverage",
            "previous guard",
            "new guard",
        ]
    ]
    for s in inv["registry"]:
        files = [r for r in by_src.get(s["source_id"], []) if not r["appledouble_stub"]]
        prev = sorted({r["previous_guard_status"].split(" (")[0] for r in files}) or ["-"]
        new = sorted({r["new_guard_status"].split(" (")[0] for r in files}) or ["BLOCKED (pattern)"]
        table.append([f"`{s['source_id']}` `{s['pattern']}`", str(len(files)),
                      "; ".join(s["outcome_fields"]), s["granularity"], s["coverage"],
                      "/".join(prev), "/".join(new)])  # fmt: skip
    m = c63["split_mapping"]
    ho = c63["heldout_exposure"]
    infl = [["axis", "value", "evidence"]] + [
        [k, v["value"], v["evidence"]] for k, v in c63["influence"].items()
    ]
    split_rows = [["split", "students", "events", "projection rows"]] + [
        [
            s,
            str(m["students_by_split"][s]),
            str(m["events_by_split"][s]),
            str(m["projection_rows_by_split"][s]),
        ]
        for s in (*SPLITS, "UNRESOLVED")
    ]
    summ = inv["summary"]
    return f"""# G5.2-R residual outcome access (R2, R3)

Bounded investigation authorised by the researcher on 2026-11-27. No outcome VALUE was read or
printed: sizes, whole-file SHA-256, headers, key names, SQLite schema and identifier columns
only. No feature engineering, training, population B or G6. Partition Policy B is unchanged.

## 1. Outcome-bearing source inventory (R2)

{summ["registered_sources"]} registered sources, {summ["files"]} files on disk
({summ["files_excluding_appledouble_stubs"]} excluding AppleDouble stubs).
{summ["previously_unguarded_non_stub_files"]} non-stub files were UNGUARDED before this change;
all {summ["now_blocked_files"]} are now refused by `guard_c064_path` for post-G1 stages. Per-file
size, sha256, verification and readers are in `outcome_source_inventory.json`.

{fmt_table(table)}
Checked and NOT outcome-bearing: {"; ".join(x["what"] for x in inv["checked_not_outcome_bearing"])}.

## 2. Guard changes (`src/buildarticle/data/c064/outcome_guard.py`)

* `REGISTRY` (deny-by-default) of exact files, trees and basename globs (`*.key`, `*.slam.*`,
  `identity*.sqlite3*`, `operational_projection_demo.csv`, ...); `registered_source_of`,
  `violation_of`, `registered_files`. `guard_c064_path` (and therefore `g5.access.guard_path`)
  refuses every registered source in addition to the M1 trees and G5 markers. The G1
  training-events file stays allowed.
* Authorised metadata projections: `file_fingerprint`, `open_identity_metadata` (read-only
  `mode=ro` URI + SQLite authorizer denying `source_item_map.outcome` and any outcome/label-named
  column, and all writes), `zip_member_names`, `zip_csv_header`, `zip_csv_project` (refuses
  outcome columns).
* Runtime tripwire: `with outcome_guard.outcome_audit(): ...` installs (once) a process-global
  `sys.addaudithook` hook gated by a depth counter; inside the block any `open` or
  `sqlite3.connect` of a guarded path raises `OutcomeAccessViolation`.
* Historical stages (M1, C0-C0.6.3, G0 census, G1 materialisation) are not wired to the guard and
  keep reproducing as before.

## 3. Application-level guards versus filesystem-level enforcement

Everything above is an APPLICATION-LEVEL guard: Python checks that only protect code paths that
go through `outcome_guard` / the G5 access layer, or that run inside `outcome_audit()`. They are
bypassed by any code that does not use them, by a subprocess, by C extensions or `ctypes` that
skip CPython audit events, by a shell (`cat`, `sqlite3`, `unzip`), by an editor, and by a human
or agent with workspace access. They are tripwires and audit evidence, not isolation.

FILESYSTEM-LEVEL enforcement was NOT applied (outside this authorisation: it would modify the
environment and historical files). It would require, for example: moving the registered sources
out of the workspace to an access-controlled store (with re-pointed historical reproduction),
NTFS ACLs denying read to the account that runs analyses/agents (separate OS accounts for the
researcher and the agents), EFS/BitLocker or archive encryption with keys held by the researcher,
and a read-only mount of the training artefacts for M2+ jobs. Until then this repository does NOT
provide complete isolation of held-out outcomes.

## 4. C0.6.3 presence-review bundle (R3)

* Original: `{c63["bundle"]["path"]}`, {c63["bundle"]["size_before"]} bytes, sha256
  `{c63["bundle"]["sha256_before"]}` (after: `{c63["bundle"]["sha256_after"]}`, unchanged =
  {c63["bundle"]["unchanged"]}). Registered as RESTRICTED historical evidence and blocked by the
  guard.
* Slice member `{c63["slice"]["member"]}`: identifier columns
  {c63["slice"]["student_identifier_columns"]}, outcome column
  {c63["slice"]["student_outcome_columns"]}; {c63["slice"]["students"]} students,
  {c63["slice"]["events"]} events with rows, {c63["slice"]["projection_rows"]} projection rows.
  The bundle summary counts {c63["slice"]["bundle_summary_counts"]["slice_events"]} slice events:
  {c63["slice"]["events_without_rows"]} have no stable subject, hence no row and no exported
  outcome. Only the identifier and split columns were projected.
* Split mapping ({m["aliases_resolved_uniquely"]}/{c63["slice"]["students"]} aliases resolved
  uniquely; alias collisions in the student list: {m["student_list_rows_alias_collisions"]};
  bundle split column agrees with split-v1: {m["bundle_split_column_agrees_with_split_v1"]}):

{fmt_table(split_rows)}
* {ho["statement"]} Status: **{ho["status"]}**. {ho["effect_on_independence"]} No partition was
  changed.
* Sanitized replacement: `{c63["sanitized_replacement"]["path"]}`, sha256
  `{c63["sanitized_replacement"]["sha256"]}` (columns dropped:
  {c63["sanitized_replacement"]["dropped_columns"]}; other members byte-identical).

Influence classification:

{fmt_table(infl)}
## 5. Limitations

* Application-level only (section 3); no claim of complete isolation.
* Aggregate held-out rates already seen (R1) cannot be withdrawn by any guard.
* Whether any human or agent viewed the slice rows is UNKNOWN.
* The static scan and the registry cover the sources found on 2026-11-27; new outcome-bearing
  files must be added to `REGISTRY` before any post-G1 stage runs.
"""


# ----------------------------------------------------------------------------------- main
def run() -> dict[str, Any]:
    inv = inventory()
    c63, restricted = c063_investigation()
    c.write_json(INVENTORY_JSON, inv)
    c.write_json(C063_JSON, c63)
    c.write_csv(RESTRICTED_SLICE, restricted, columns=[
        "student_ref8", "track", "split_v1", "split_in_bundle_column", "alias_matches",
        "events", "projection_rows"])  # fmt: skip
    c.write_text(REPORT_MD, render_report(inv, c63))
    outputs = [INVENTORY_JSON, C063_JSON, REPORT_MD, SANITIZED_ZIP, RESTRICTED_SLICE]
    deps = {
        "schema": "c064-g52r-residual-dependencies-v1",
        "outputs": {rel(p): c.sha256_file(p) for p in outputs},
        "inputs": {
            rel(c063_bundle_path()): c63["bundle"]["sha256_after"],
            rel(c.SPLIT_V1_CSV): c63["split_mapping"]["split_v1_csv_sha256"],
            rel(PROTOCOL): c.sha256_file(PROTOCOL),
            rel(STUDENT_LIST): c.sha256_file(STUDENT_LIST),
        },
        "code": {rel(Path(og.__file__)): c.sha256_file(Path(og.__file__)),
                 rel(Path(__file__)): c.sha256_file(Path(__file__))},
    }  # fmt: skip
    c.write_json(DEPENDENCIES_JSON, deps)
    return {"inventory": inv["summary"], "c063": c63["split_mapping"]["students_by_split"],
            "c063_events": c63["split_mapping"]["events_by_split"],
            "c063_status": c63["heldout_exposure"]["status"],
            "bundle_unchanged": c63["bundle"]["unchanged"],
            "sanitized_sha256": c63["sanitized_replacement"]["sha256"]}  # fmt: skip


def main() -> int:
    summary = run()
    sys.stdout.write(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
