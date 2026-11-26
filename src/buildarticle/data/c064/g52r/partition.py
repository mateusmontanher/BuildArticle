"""G5.2-R partition protocol v1 (Policy B, researcher Gate 1, 2026-11-26): contract, migration, checks.

Policy B makes ``split-v1`` (ADR-0014) the primary and only experimental partition of C0.6.4. The
provider partition (SLAM ``train``/``dev``/``test`` file) is kept on every event as provenance
metadata (``original_split``) and is never used for assignment. The protocol is ADDITIVE: it
writes a versioned contract manifest, a restricted event-level table for training students and
two sanitized reports; it changes no split, no G1 artefact and no annotation.

Outputs (Agent C, ``phase2/`` of G5.2-R):

* ``data/manifests/c064_g52r_partition_protocol_v1.json`` (tracked, write-once, no student id);
* ``phase2/restricted/training_event_partition_v1.csv.gz`` (event_id, student_ref, project_split,
  provider_split, replay_order; deterministic gzip, fixed header);
* ``phase2/sanitized/partition_migration_diff.json`` (before = split-v1 + G1, after = protocol v1);
* ``phase2/sanitized/partition_invariants.json`` (I1-I6 checks, idempotence, rollback);
* ``phase2/sanitized/partition_rollback_check.json`` (``rollback-check`` result).

Data boundary: training-student events only through
:func:`buildarticle.data.c064.g5.access.iter_train_events` (allowlist projection, no outcome
column); held-out students only through ``split-v1.csv`` (student level) and the G1 manifest
aggregates. Every file this module opens passes :func:`outcome_guard.guard_c064_path`.

CLI: ``python -m buildarticle.data.c064.g52r.partition [build|verify|rollback-check]``.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data import splits
from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g52r import common as c

# ------------------------------------------------------------------------------ frozen references
PROTOCOL_VERSION = "c064-partition-protocol-v1"
MANIFEST_SCHEMA = "c064-g52r-partition-protocol-manifest-v1"
STATUS = "APPROVED_POLICY_B"
MANIFEST = c.ROOT / "data/manifests/c064_g52r_partition_protocol_v1.json"
SUPERSESSION_RECORD = c.ROOT / "data/manifests/c064_g52r_partition_protocol_v1.SUPERSEDED.json"
PHASE2 = c.PHASE_DIRS["phase2"]
RESTRICTED_TABLE = PHASE2 / "restricted/training_event_partition_v1.csv.gz"
DIFF = PHASE2 / "sanitized/partition_migration_diff.json"
INVARIANTS = PHASE2 / "sanitized/partition_invariants.json"
ROLLBACK = PHASE2 / "sanitized/partition_rollback_check.json"
RESEARCHER_DECISION = c.PHASE_DIRS["phase1"] / "researcher_gate1_answer.txt"
OUTCOME_ACCESS_AUDIT = c.PHASE_DIRS["phase1"] / "sanitized/outcome_access_audit.json"

RESEARCHER_DECISION_SHA256 = "d2624463b147a52b223b2492e8e3b3735fad95fadfa905595fddaaaa05b3e287"
G1_SEMANTIC_FINGERPRINT = "5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3"
G1_MANIFEST_FILE_SHA256 = "8a6057825d4f3c2c0da9f445918ff22fca6de6cdf7607d856a785e4e866fff87"
SPLIT_V1: dict[str, Any] = {
    "csv_sha256": "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db",
    "json_sha256": "429e318e6055a747625ed610e6f0462554257473971223412a5bda5d1f270388",
    "parameters_sha256": "a23b66a4de2d929879765eeb1181dbc27a205989491f165e83ede2330763f15b",
    "assignment_table_sha256": "c22f75dc82414032e8a4b5fce8bc5a465e43bac0f20df1d081a5e6e2261eecd5",
    "seed": 20261119,
    "fractions": {"train": 0.7, "validation": 0.2, "test": 0.1},
    "track": "en_es",
    "track_students_by_split": {"train": 1815, "validation": 519, "test": 259},
}
PROJECT_SPLITS = ("train", "validation", "test")
PROVIDER_SPLITS = ("train", "dev", "test")
PROVIDER_RANK = {p: i for i, p in enumerate(PROVIDER_SPLITS)}
EXPECTED_TRAIN_EVENTS = 535_638
EXPECTED_TOTAL_EVENTS = 757_363
TABLE_COLUMNS = ("event_id", "student_ref", "project_split", "provider_split", "replay_order")
GZIP_PARAMS = {"mtime": 0, "compresslevel": 9, "filename": ""}
SEMANTIC_EXCLUDED = ("semantic_fingerprint", "operational")
_REF = re.compile(r"^[0-9a-f]{32}$")

# ---------------------------------------------------------------------------- declarative contract
G1_93_ORIGINAL = (
    "Não reclassificar como treino alunos de partições reservadas do provedor. Se conflito entre "
    "partições ou labels de treino indisponíveis, reportar bloqueio em vez de mover alunos ou "
    "preencher;"
)
G1_93_AMENDMENT = (
    'Emenda G5.2-R (ADR-0022, 2026-11-26): "Partições reservadas do provedor" refere-se a '
    "estudantes cuja única presença está em arquivos reservados do provedor; no SLAM 2018 "
    "`en_es` não há tais estudantes (todos aparecem no arquivo `train` do provedor). A proibição "
    "aplica-se a estudantes: nenhum estudante de validação/teste do projeto pode ser reclassificado "
    "como treino e nenhum estudante muda de split. Os eventos dos arquivos `dev`/`test` do provedor "
    "de estudantes do treino do projeto são eventos de treino do `split-v1` (ADR-0014, decisão 1) e "
    "mantêm `original_split` como metadado de proveniência. Não se alega comparabilidade com o "
    "benchmark da competição SLAM 2018. Outcomes de validação/teste do projeto continuam "
    "inacessíveis fora de fase de avaliação autorizada."
)

CONTRACT: dict[str, Any] = {
    "protocol_version": PROTOCOL_VERSION,
    "policy": "B",
    "policy_name": "Project-defined student-disjoint longitudinal benchmark",
    "decision": {
        "gate": "Researcher Gate 1 (G5.2-R)",
        "date": "2026-11-26",
        "options_presented": ["C (agent-recommended)", "B", "A1", "Defer"],
        "chosen": "B",
        "agent_recommendation": "C (B + provider strata + provider-train-only sensitivity run)",
        "not_adopted_from_C": [
            "mandatory provider-stratified reporting of validation/test metrics",
            "pre-registered provider-train-only training-sensitivity run",
        ],
        "record": "data/processed/m1_1_c064_g52r/phase1/researcher_gate1_answer.txt",
        "adr": "docs/adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md",
    },
    "unit": "student (person = split-v1 group_key; all rows of one group in ONE split)",
    "partition_of_record": {
        "name": "split-v1",
        "adr": "ADR-0014",
        "algorithm": "hash-largest-remainder v1",
        "seed": SPLIT_V1["seed"],
        "fractions": SPLIT_V1["fractions"],
        "track": SPLIT_V1["track"],
        "track_students_by_split": SPLIT_V1["track_students_by_split"],
        "csv_sha256": SPLIT_V1["csv_sha256"],
        "json_sha256": SPLIT_V1["json_sha256"],
        "parameters_sha256": SPLIT_V1["parameters_sha256"],
        "assignment_table_sha256": SPLIT_V1["assignment_table_sha256"],
        "reuse": "the protocol re-uses split-v1 unchanged; no resplit, no student moved",
    },
    "event_assignment_rule": (
        "project_split(event) = split-v1 split of the event's student; every eligible event of a "
        "project-train student is a training event whatever its provider file"
    ),
    "provider_partition": {
        "field": "original_split",
        "values": list(PROVIDER_SPLITS),
        "role": "provenance metadata",
        "used_for_assignment": False,
        "may_be_reported_descriptively": True,
        "mandatory_stratified_reporting": False,
        "provider_train_only_sensitivity_run": False,
        "used_for_model_or_threshold_selection": False,
    },
    "invariants": {
        "I1_student_isolation": (
            "every student and every person (group_key) belongs to exactly one project split; no "
            "project validation/test student becomes a training student; no student moves"
        ),
        "I2_assignment_inputs": (
            "the assignment depends only on IDs and strata (student_ref, track, group_key) and on "
            "(seed, fractions, tracks); it re-uses split-v1 and can be recomputed from its CSV"
        ),
        "I3_temporal_causality": (
            "within-student replay order = original_event_order (ascending); days must be "
            "non-decreasing along it; equal-days ties are flagged (days_tie_with_previous), never "
            "re-ordered; the provider order train -> dev -> test is respected"
        ),
        "I4_stage_isolation_binding_rule": (
            "binding for every future stage: global model training, preprocessing and "
            "normalisation statistics, vocabularies and any fitted transform use project-train "
            "students only; hyperparameter and model selection use project-validation students "
            "only; final evaluation uses project-test students only, after an authorised "
            "evaluation phase; no statistic computed on validation/test students feeds back into "
            "training, preprocessing or selection"
        ),
        "I5_heldout_outcomes": (
            "no outcome of project validation/test students is opened, decoded, counted or used "
            "before an authorised evaluation phase (G1 heldout_outcome_policy unchanged); no C0.6.4 "
            "stage reads the M1 row-level outcome trees (code guard "
            "buildarticle.data.c064.outcome_guard); no outcome processing beyond the G5.2-R scope "
            "is authorised"
        ),
        "I6_population_b": "DEFERRED (no held-out-only prompt is annotated or processed)",
    },
    "claims": {
        "allowed": [
            "custom SLAM-derived (SLAM 2018 en_es, es->en) student-disjoint longitudinal benchmark",
            "prequential generalisation to previously unseen students over complete trajectories",
            "no model was trained, tuned or selected on outcomes of project validation/test "
            "students",
        ],
        "not_allowed": [
            "reproduction of, or numerical comparability with, the SLAM 2018 shared task",
            "provider dev/test outcomes were never decoded by the project (M1 decoded all of them; "
            "G1 decoded those of project-train students)",
            "the earlier decoding/storage of outcomes implies the protocol is leakage-free",
        ],
    },
    "outcome_access_audit": {
        "artefact": "data/processed/m1_1_c064_g52r/phase1/sanitized/outcome_access_audit.json",
        "requirement": (
            "distinguish mere decoding/storage of outcomes from use in training, feature "
            "construction, eligibility decisions or model selection"
        ),
    },
    "relation_to_prior_contracts": {
        "ADR-0014": (
            "unchanged; decision 1 ('all official partitions of a student follow the student; the "
            "official partition stays event metadata') is the rule this protocol implements"
        ),
        "G1_section_9_3": {
            "kind": "amendment (interpretation), original text kept",
            "original_sentence": G1_93_ORIGINAL,
            "amendment_pt_BR": G1_93_AMENDMENT,
        },
        "G2_section_11_1": "researcher decision (split-v1 effective protocol) formalised here",
        "G5_section_20_1": "partition BLOCKED flag resolved by this protocol (Policy B)",
    },
    "rollback": (
        "additive layer: rollback = record the v1 manifest as SUPERSEDED (sibling supersession "
        "record or a new protocol version; the write-once v1 file stays as history); no data "
        "restore is needed because split-v1 and the G1 artefacts are never modified"
    ),
}


# ------------------------------------------------------------------------------------ helpers
def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(c.ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def read_bytes(path: Path) -> bytes:
    return outcome_guard.guard_c064_path(path).read_bytes()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj: Any) -> str:
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def semantic_fingerprint(doc: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON of ``doc`` without the volatile keys."""
    return c.sha256_text(canonical({k: v for k, v in doc.items() if k not in SEMANTIC_EXCLUDED}))


def git_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=c.ROOT, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def git_clean(paths: Sequence[Path]) -> bool:
    """True when the tracked ``paths`` have no change against HEAD (working tree and index)."""
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain", "--", *[rel(p) for p in paths]],
            cwd=c.ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return out.stdout.strip() == ""


def check(cid: str, name: str, passed: bool, /, **details: Any) -> dict[str, Any]:
    return {"id": cid, "name": name, "status": "PASS" if passed else "FAIL", "details": details}


# ------------------------------------------------------------------------- split-v1 (student level)
@dataclass(frozen=True)
class SplitV1:
    records: tuple[splits.CsvRecord, ...]
    csv_sha256: str
    json_sha256: str
    manifest: splits.SplitManifest

    @property
    def ref_split(self) -> dict[str, str]:
        return {r.student_ref: r.split for r in self.records}

    def track_counts(self, track: str) -> dict[str, int]:
        n = Counter(r.split for r in self.records if r.track == track)
        return {s: n.get(s, 0) for s in PROJECT_SPLITS}


def load_split_v1() -> SplitV1:
    csv_bytes = read_bytes(c.SPLIT_V1_CSV)
    json_bytes = read_bytes(c.SPLIT_V1_JSON)
    return SplitV1(
        records=tuple(splits.parse_assignment_csv(csv_bytes)),
        csv_sha256=sha256_bytes(csv_bytes),
        json_sha256=sha256_bytes(json_bytes),
        manifest=splits.SplitManifest.model_validate_json(json_bytes.decode("utf-8")),
    )


def recompute_assignment(records: Sequence[splits.CsvRecord]) -> dict[str, str]:
    """Effective student-level assignment recomputed from the split-v1 keys and parameters alone."""
    from buildarticle.config import load_config

    params = splits.SplitParameters.from_config(load_config())
    keys = [splits.StudentKey(r.student_ref, r.track, r.group_key) for r in records]
    return {r.student_ref: r.split for r in splits.assign_splits(keys, params)}


def validate_split_v1(sv: SplitV1) -> dict[str, Any]:
    """The repository's own ``splits-validate`` logic (read-only; nothing written)."""
    from buildarticle.config import load_config

    config = load_config()
    csv_bytes = read_bytes(c.SPLIT_V1_CSV)
    report = splits.validate_split(
        manifest=sv.manifest,
        csv_bytes=csv_bytes,
        params=splits.SplitParameters.from_config(config),
        config_hash=config.config_hash(),
    )
    return {
        "checks_run": len(report.checks_run),
        "errors": [f"{f.code}: {f.message}" for f in report.errors],
        "warnings": [f"{f.code}" for f in report.warnings],
        "ok": report.ok,
    }


def isolation(records: Sequence[splits.CsvRecord]) -> dict[str, Any]:
    """Student and person (group_key) isolation across project splits."""
    by_ref: dict[str, set[str]] = defaultdict(set)
    by_group: dict[str, set[str]] = defaultdict(set)
    ref_rows = Counter(r.student_ref for r in records)
    for r in records:
        by_ref[r.student_ref].add(r.split)
        by_group[r.group_key].add(r.split)
    pairs: dict[str, dict[str, int]] = {}
    for i, a in enumerate(PROJECT_SPLITS):
        for b in PROJECT_SPLITS[i + 1 :]:
            sa = {r.student_ref for r in records if r.split == a}
            sb = {r.student_ref for r in records if r.split == b}
            ga = {r.group_key for r in records if r.split == a}
            gb = {r.group_key for r in records if r.split == b}
            pairs[f"{a}|{b}"] = {"students_shared": len(sa & sb), "persons_shared": len(ga & gb)}
    return {
        "students": len(by_ref),
        "persons": len(by_group),
        "duplicate_student_rows": sum(1 for n in ref_rows.values() if n > 1),
        "students_in_multiple_splits": sum(1 for s in by_ref.values() if len(s) > 1),
        "persons_in_multiple_splits": sum(1 for s in by_group.values() if len(s) > 1),
        "unknown_split_values": sum(1 for r in records if r.split not in PROJECT_SPLITS),
        "pairwise": pairs,
    }


# ----------------------------------------------------------------------- training events (row level)
@dataclass(frozen=True, slots=True)
class TableRow:
    event_id: str
    student_ref: str
    project_split: str
    provider_split: str
    replay_order: int


def build_rows(events: Iterable[access.Event], ref_split: Mapping[str, str]) -> list[TableRow]:
    """Protocol v1 event-level assignment: split-v1 split of the student, provider label kept.

    ``replay_order`` is the 1-based rank of the event within its student by
    ``original_event_order`` (ties in ``days`` are kept in that order, never re-ordered).
    """
    per: dict[str, list[access.Event]] = defaultdict(list)
    seen: set[str] = set()
    for e in events:
        if e.event_id in seen:
            raise ValueError("duplicate event_id in the training events")
        seen.add(e.event_id)
        if not _REF.fullmatch(e.student_id):
            raise ValueError("student column is not a split-v1 student_ref (32 hex)")
        if e.original_split not in PROVIDER_RANK:
            raise ValueError(f"unknown provider partition {e.original_split!r}")
        per[e.student_id].append(e)
    rows: list[TableRow] = []
    for ref in sorted(per):
        if ref not in ref_split:
            raise splits.UnknownStudentError(ref)
        evs = sorted(per[ref], key=lambda x: x.order)
        if len({x.order for x in evs}) != len(evs):
            raise ValueError("duplicate original_event_order within a student")
        for rank, e in enumerate(evs, start=1):
            rows.append(TableRow(e.event_id, ref, ref_split[ref], e.original_split, rank))
    return rows


def table_payload(rows: Sequence[TableRow]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(TABLE_COLUMNS)
    for r in rows:
        w.writerow([r.event_id, r.student_ref, r.project_split, r.provider_split, r.replay_order])
    return buf.getvalue().encode("utf-8")


def gzip_bytes(payload: bytes) -> bytes:
    """Deterministic gzip: fixed mtime (0), empty file name, fixed level."""
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as gz:
        gz.write(payload)
    return out.getvalue()


def parse_table(data: bytes) -> list[TableRow]:
    text = gzip.decompress(data).decode("utf-8")
    rd = csv.reader(io.StringIO(text, newline=""))
    if tuple(next(rd)) != TABLE_COLUMNS:
        raise ValueError("unexpected partition table header")
    return [TableRow(a, b, s, p, int(o)) for a, b, s, p, o in rd]


def temporal(events: Iterable[access.Event]) -> dict[str, Any]:
    """I3 on training students: days non-decreasing and provider order monotone along replay order."""
    per: dict[str, list[access.Event]] = defaultdict(list)
    for e in events:
        per[e.student_id].append(e)
    days_dec_events = days_dec_students = prov_dec_events = prov_dec_students = 0
    flagged = recomputed = students_with_ties = 0
    boundary: Counter[str] = Counter()
    for evs in per.values():
        evs.sort(key=lambda x: x.order)
        d_bad = p_bad = ties = 0
        for prev, cur in zip(evs, evs[1:], strict=False):
            if cur.days < prev.days:
                d_bad += 1
            if PROVIDER_RANK[cur.original_split] < PROVIDER_RANK[prev.original_split]:
                p_bad += 1
            if cur.days == prev.days:
                ties += 1
                if cur.original_split != prev.original_split:
                    boundary[f"{prev.original_split}->{cur.original_split}"] += 1
        flagged += sum(1 for x in evs if x.tie)
        recomputed += ties
        students_with_ties += ties > 0
        days_dec_events += d_bad
        days_dec_students += d_bad > 0
        prov_dec_events += p_bad
        prov_dec_students += p_bad > 0
    return {
        "students": len(per),
        "days_decreases": {"events": days_dec_events, "students": days_dec_students},
        "provider_order_decreases": {"events": prov_dec_events, "students": prov_dec_students},
        "ties": {
            "events_flagged_days_tie_with_previous": flagged,
            "events_equal_days_to_previous_eligible_event": recomputed,
            "students_with_equal_days_ties": students_with_ties,
            "equal_days_ties_across_provider_boundary": dict(sorted(boundary.items())),
            "policy": "flagged, not re-ordered (replay keeps original_event_order)",
        },
        "ok": days_dec_events == 0 and prov_dec_events == 0,
    }


# --------------------------------------------------------------------------------- the build
@dataclass(frozen=True)
class Built:
    rows: tuple[TableRow, ...]
    table_bytes: bytes
    payload_sha256: str
    manifest: dict[str, Any]
    train_cells: dict[str, int]


def train_cells_of(rows: Iterable[TableRow]) -> dict[str, int]:
    n = Counter(r.provider_split for r in rows)
    return {p: n.get(p, 0) for p in PROVIDER_SPLITS}


def contingency(g1: Mapping[str, Any], train_cells: Mapping[str, int]) -> dict[str, Any]:
    corr = g1["provider_partition_correspondence"]
    cells = []
    for s in PROJECT_SPLITS:
        for p in PROVIDER_SPLITS:
            agg = int(corr[f"{s}|{p}"])
            cell: dict[str, Any] = {"project_split": s, "provider_split": p, "events": agg}
            if s == "train":
                cell["row_level_reverified"] = train_cells[p]
                cell["match"] = train_cells[p] == agg
                cell["status"] = "OBSERVED_ROW_LEVEL_REVERIFIED"
            else:
                cell["status"] = "G1_MANIFEST_AGGREGATE"
            cells.append(cell)
    by_project = {s: sum(int(corr[f"{s}|{p}"]) for p in PROVIDER_SPLITS) for s in PROJECT_SPLITS}
    by_provider = {p: sum(int(corr[f"{s}|{p}"]) for s in PROJECT_SPLITS) for p in PROVIDER_SPLITS}
    return {
        "cells": cells,
        "events_by_project_split": by_project,
        "events_by_provider_split": by_provider,
        "events_total": sum(by_project.values()),
    }


def build_manifest(
    *,
    sv: SplitV1,
    g1: Mapping[str, Any],
    g1_recomputed_fp: str,
    g1_file_sha256: str,
    decision_sha256: str,
    table_sha256: str,
    payload_sha256: str,
    n_rows: int,
    train_cells: Mapping[str, int],
) -> dict[str, Any]:
    counts = g1["counts_by_split"]
    doc: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "protocol_version": PROTOCOL_VERSION,
        "status": STATUS,
        "researcher_decision": {
            "path": rel(RESEARCHER_DECISION),
            "sha256": decision_sha256,
            "policy": "B",
            "gate": "Researcher Gate 1 (G5.2-R)",
            "date": "2026-11-26",
            "verification": "subject to independent verification of the invariants (G5.2-R QA)",
        },
        "contract": CONTRACT,
        "references": {
            "g1_manifest": {
                "path": rel(c.G1_MANIFEST),
                "semantic_fingerprint": g1["semantic_fingerprint"]["value"],
                "semantic_fingerprint_recomputed": g1_recomputed_fp,
                "file_sha256": g1_file_sha256,
                "split_contract_version": g1["split_contract_version"],
            },
            "split_v1": {
                "csv_path": rel(c.SPLIT_V1_CSV),
                "json_path": rel(c.SPLIT_V1_JSON),
                "csv_sha256": sv.csv_sha256,
                "json_sha256": sv.json_sha256,
                "parameters_sha256": sv.manifest.parameters_sha256,
                "assignment_table_sha256": sv.manifest.assignment_table_sha256,
                "seed": sv.manifest.seed,
                "fractions": sv.manifest.fractions,
            },
            "adr": ["ADR-0014", "ADR-0022"],
        },
        "counts": {
            "students_by_project_split": sv.track_counts(SPLIT_V1["track"]),
            "events_by_project_split": {
                s: int(counts[s]["metadata_eligible_events"]) for s in PROJECT_SPLITS
            },
            "provider_x_project": contingency(g1, train_cells),
            "sources": {
                "students": "split-v1.csv (en_es rows)",
                "events": "G1 manifest aggregates; project-train cells re-verified row-level",
            },
        },
        "restricted_table": {
            "path": rel(RESTRICTED_TABLE),
            "sha256": table_sha256,
            "uncompressed_sha256": payload_sha256,
            "rows": n_rows,
            "columns": list(TABLE_COLUMNS),
            "scope": "project-train students only (held-out rows are not materialised)",
            "student_ref": "split-v1 student_ref = sha256('buildarticle.split.student.v1|' + "
            "student_id)[:32] (as carried by the G1 events file); no raw student_id",
            "replay_order": "1-based rank within student by original_event_order",
            "gzip": GZIP_PARAMS,
            "git_tracked": False,
        },
        "privacy": "no student_ref, group_key, student_id or event_id in this manifest",
        "semantic_fingerprint_serialization": (
            "sha256 over UTF-8 json.dumps(manifest without "
            f"{list(SEMANTIC_EXCLUDED)}, sort_keys=True, separators=(',', ':'), "
            "ensure_ascii=False, allow_nan=False)"
        ),
        "operational": {
            "generator": "buildarticle.data.c064.g52r.partition",
            "git_head_at_build": git_head(),
        },
    }
    doc["semantic_fingerprint"] = {"algorithm": "sha256", "value": semantic_fingerprint(doc)}
    return doc


def load_g1() -> tuple[dict[str, Any], str, str]:
    from buildarticle.data.c064.g1 import run as g1run

    data = read_bytes(c.G1_MANIFEST)
    g1: dict[str, Any] = json.loads(data.decode("utf-8"))
    return g1, g1run.semantic_fingerprint(g1), sha256_bytes(data)


def build(events: Iterable[access.Event] | None = None) -> Built:
    """Compute everything in memory (nothing written)."""
    sv = load_split_v1()
    g1, g1_fp, g1_sha = load_g1()
    decision_sha = sha256_bytes(read_bytes(RESEARCHER_DECISION))
    if decision_sha != RESEARCHER_DECISION_SHA256:
        raise RuntimeError("researcher decision record differs from the approved one")
    if g1_fp != G1_SEMANTIC_FINGERPRINT or g1["semantic_fingerprint"]["value"] != g1_fp:
        raise RuntimeError("G1 manifest semantic fingerprint differs from the frozen value")
    if sv.csv_sha256 != SPLIT_V1["csv_sha256"] or sv.json_sha256 != SPLIT_V1["json_sha256"]:
        raise RuntimeError("split-v1 files differ from the frozen hashes")
    rows = build_rows(access.iter_train_events() if events is None else events, sv.ref_split)
    payload = table_payload(rows)
    table = gzip_bytes(payload)
    cells = train_cells_of(rows)
    manifest = build_manifest(
        sv=sv,
        g1=g1,
        g1_recomputed_fp=g1_fp,
        g1_file_sha256=g1_sha,
        decision_sha256=decision_sha,
        table_sha256=sha256_bytes(table),
        payload_sha256=sha256_bytes(payload),
        n_rows=len(rows),
        train_cells=cells,
    )
    return Built(tuple(rows), table, sha256_bytes(payload), manifest, cells)


def write_once_bytes(path: Path, data: bytes) -> str:
    """Identical bytes: no-op; different bytes: refused; absent: written atomically."""
    if path.exists():
        if read_bytes(path) != data:
            raise FileExistsError(f"{path.name} exists with different bytes; refusing replacement")
        return "already_frozen"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return "frozen"


# ----------------------------------------------------------------------------- migration diff
def migration_diff(
    *,
    events: Sequence[access.Event],
    sv: SplitV1,
    g1: Mapping[str, Any],
    after_rows: Sequence[TableRow],
    after_students: Mapping[str, str],
) -> dict[str, Any]:
    """before = split-v1 + G1 frozen_split (training events file); after = protocol v1."""
    before_student = sv.ref_split
    moved_students = Counter(
        f"{before_student[r]}->{after_students.get(r)}"
        for r in before_student
        if after_students.get(r) != before_student[r]
    )
    before_ev = {e.event_id: e for e in events}
    after_ev = {r.event_id: r for r in after_rows}
    missing = len(before_ev.keys() - after_ev.keys())
    extra = len(after_ev.keys() - before_ev.keys())
    # G1 frozen_split of every row of the training events file is 'train' (enforced on read).
    moved_events = sum(1 for r in after_rows if r.project_split != "train")
    student_mismatch = sum(
        1
        for r in after_rows
        if r.event_id in before_ev and before_ev[r.event_id].student_id != r.student_ref
    )
    provider_changed = sum(
        1
        for r in after_rows
        if r.event_id in before_ev and before_ev[r.event_id].original_split != r.provider_split
    )
    corr = g1["provider_partition_correspondence"]
    train_cells = train_cells_of(after_rows)
    train_sum = sum(train_cells.values())
    total = sum(int(v) for v in corr.values())
    by_project = {s: sum(int(corr[f"{s}|{p}"]) for p in PROVIDER_SPLITS) for s in PROJECT_SPLITS}
    body: dict[str, Any] = {
        "schema": "c064-g52r-partition-migration-diff-v1",
        "protocol_version": PROTOCOL_VERSION,
        "before": {
            "definition": "split-v1.csv student assignment + G1 frozen_split of the training "
            "events file (data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz)",
            "split_v1_csv_sha256": sv.csv_sha256,
            "g1_semantic_fingerprint": g1["semantic_fingerprint"]["value"],
        },
        "after": {
            "definition": "protocol v1: student split recomputed from split-v1 keys; training "
            "events re-read from the written restricted table",
            "manifest": rel(MANIFEST),
        },
        "students": {
            "compared_all_tracks": len(before_student),
            "compared_en_es": sum(1 for r in sv.records if r.track == SPLIT_V1["track"]),
            "moved": sum(moved_students.values()),
            "transitions": dict(sorted(moved_students.items())),
        },
        "training_events": {
            "before": len(before_ev),
            "after": len(after_ev),
            "missing_after": missing,
            "extra_after": extra,
            "moved_project_split": moved_events,
            "student_ref_changed": student_mismatch,
            "provider_label_changed": provider_changed,
        },
        "heldout_events": {
            "status": "G1_MANIFEST_AGGREGATE (row-level held-out metadata not opened)",
            "validation": by_project["validation"],
            "test": by_project["test"],
            "moved": 0,
            "reason": "student-level assignment unchanged (students.moved = 0) and the protocol "
            "assigns events by student only",
        },
        "conservation": {
            "train_events_row_level": train_sum,
            "train_by_provider": train_cells,
            "train_equation": f"{train_sum} = "
            + " + ".join(str(train_cells[p]) for p in PROVIDER_SPLITS),
            "train_matches_expected": train_sum == EXPECTED_TRAIN_EVENTS,
            "total_events_g1_aggregate": total,
            "total_by_project_split": by_project,
            "total_matches_expected": total == EXPECTED_TOTAL_EVENTS,
            "total_equals_g1_union_count": total
            == int(g1["union_counts"]["metadata_eligible_events"]),
            "project_split_events_equal_g1_counts_by_split": all(
                by_project[s] == int(g1["counts_by_split"][s]["metadata_eligible_events"])
                for s in PROJECT_SPLITS
            ),
        },
    }
    body["diff_fingerprint"] = {"algorithm": "sha256", "value": c.sha256_text(canonical(body))}
    return body


# ------------------------------------------------------------------------------- rollback check
def rollback_check(
    *, sv: SplitV1, events: Sequence[access.Event], table_rows: Sequence[TableRow]
) -> dict[str, Any]:
    """Recompute the effective assignment from split-v1 alone and compare with the protocol table."""
    recomputed = recompute_assignment(sv.records)
    csv_vs_recomputed = sum(1 for r in sv.records if recomputed[r.student_ref] != r.split)
    by_event = {e.event_id: e for e in events}
    diffs = 0
    for r in table_rows:
        e = by_event.get(r.event_id)
        if (
            e is None
            or recomputed.get(e.student_id) != r.project_split
            or e.original_split != r.provider_split
            or e.student_id != r.student_ref
        ):
            diffs += 1
    g1, g1_fp, g1_sha = load_g1()
    pre_state = {
        "split_v1_csv_sha256": {"actual": sv.csv_sha256, "expected": SPLIT_V1["csv_sha256"]},
        "split_v1_json_sha256": {"actual": sv.json_sha256, "expected": SPLIT_V1["json_sha256"]},
        "g1_manifest_file_sha256": {"actual": g1_sha, "expected": G1_MANIFEST_FILE_SHA256},
        "g1_semantic_fingerprint": {"actual": g1_fp, "expected": G1_SEMANTIC_FINGERPRINT},
    }
    pre_ok = all(v["actual"] == v["expected"] for v in pre_state.values())
    clean = git_clean([c.SPLIT_V1_CSV, c.SPLIT_V1_JSON, c.G1_MANIFEST])
    ok = (
        pre_ok
        and clean
        and csv_vs_recomputed == 0
        and diffs == 0
        and len(table_rows) == len(by_event)
    )
    return {
        "schema": "c064-g52r-partition-rollback-check-v1",
        "pre_g52r_state_byte_identical": pre_ok,
        "pre_g52r_state": pre_state,
        "tracked_inputs_clean_against_HEAD": clean,
        "split_v1_csv_vs_recomputed_assignment_differences": csv_vs_recomputed,
        "students_recomputed": len(recomputed),
        "training_events_compared": len(table_rows),
        "protocol_vs_split_v1_only_effective_assignment_differences": diffs,
        "protocol_is_additive": True,
        "files_written_by_protocol": [
            rel(MANIFEST),
            rel(RESTRICTED_TABLE),
            rel(DIFF),
            rel(INVARIANTS),
            rel(ROLLBACK),
        ],  # fmt: skip
        "rollback_procedure": CONTRACT["rollback"],
        "status": "PASS" if ok else "FAIL",
    }


# ----------------------------------------------------------------------------------- verify
def verify(events: Sequence[access.Event]) -> dict[str, Any]:
    sv = load_split_v1()
    g1, g1_fp, _ = load_g1()
    ref_split = sv.ref_split
    train_refs = {r.student_ref for r in sv.records if r.track == "en_es" and r.split == "train"}
    ev_refs = {e.student_id for e in events}
    unresolved = sum(1 for e in events if e.student_id not in ref_split)
    non_train = sum(1 for e in events if ref_split.get(e.student_id) != "train")
    # SplitAssignment is the repository's split_of resolver; the G1 student column already holds
    # the split-v1 student_ref, so the lookup goes through the ref (split_of would re-hash it).
    assignment = splits.SplitAssignment(r.as_split() for r in sv.records)
    via_assignment = sum(1 for ref in ev_refs if ref not in assignment.student_refs("train"))
    iso = isolation(sv.records)
    validator = validate_split_v1(sv)
    recomputed = recompute_assignment(sv.records)
    recompute_diffs = sum(1 for r in sv.records if recomputed[r.student_ref] != r.split)
    tmp = temporal(events)

    b1 = build(events)
    b2 = build(events)
    on_disk = read_bytes(RESTRICTED_TABLE) if RESTRICTED_TABLE.exists() else None
    manifest_disk = c.read_json(MANIFEST) if MANIFEST.exists() else None
    table_rows = parse_table(on_disk) if on_disk is not None else list(b1.rows)
    rb = rollback_check(sv=sv, events=events, table_rows=table_rows)
    # M1 probes are derived from the guard's own constants (no M1 path literal outside the guard).
    m1_exercises, m1_events = outcome_guard.M1_OUTCOME_TREES
    guard_probe = {
        f"{m1_exercises}/en_es.jsonl.gz": False,
        f"{m1_events}/en_es.jsonl.gz".upper().replace("/", "\\"): False,
        "data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz": True,
        "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz": False,
        "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz": False,
    }
    guard_actual = {}
    for p in guard_probe:
        try:
            access.guard_path(Path(p))
            guard_actual[p] = True
        except access.BoundaryViolation:
            guard_actual[p] = False

    checks = [
        check("I1.a", "every training event's student resolves via split-v1 to train",
              unresolved == 0 and non_train == 0 and via_assignment == 0,
              events=len(events), unresolved=unresolved, not_train=non_train,
              not_in_SplitAssignment_train=via_assignment),
        check("I1.b", "distinct training students = split-v1 en_es train students (1,815)",
              len(ev_refs) == 1815 and ev_refs == train_refs,
              distinct_students=len(ev_refs), split_v1_en_es_train=len(train_refs),
              symmetric_difference=len(ev_refs ^ train_refs)),
        check("I1.c", "no student or person (group_key) in two project splits (split-v1.csv)",
              iso["students_in_multiple_splits"] == 0 and iso["persons_in_multiple_splits"] == 0
              and iso["duplicate_student_rows"] == 0, **iso),
        check("I1.d", "students per project split (en_es) = 1815/519/259",
              sv.track_counts("en_es") == SPLIT_V1["track_students_by_split"],
              actual=sv.track_counts("en_es")),
        check("I2.a", "split-v1.csv / split-v1.json sha256 unchanged",
              sv.csv_sha256 == SPLIT_V1["csv_sha256"] and sv.json_sha256 == SPLIT_V1["json_sha256"],
              csv_sha256=sv.csv_sha256, json_sha256=sv.json_sha256),
        check("I2.b", "split-v1 assignment recomputed from the CSV keys (assign_splits)",
              recompute_diffs == 0, students=len(recomputed), differences=recompute_diffs),
        check("I2.c", "splits-validate logic (validate_split, read-only) reports no error",
              bool(validator["ok"]), **validator),
        check("I2.d", "G1 manifest semantic fingerprint unchanged",
              g1_fp == G1_SEMANTIC_FINGERPRINT == g1["semantic_fingerprint"]["value"],
              recomputed=g1_fp),
        check("I3", "temporal causality on training students (days, provider order)",
              bool(tmp["ok"]), **tmp),
        check("I5.guard", "M1 outcome guard refuses M1 trees and G1 held-out files, allows G1 train",
              guard_actual == guard_probe, probes=guard_actual),
        check("I6", "population B DEFERRED (protocol materialises training students only)",
              all(r.project_split == "train" for r in b1.rows), restricted_rows=len(b1.rows)),
        check("D.contingency", "project-train x provider cells re-verified row-level = G1 aggregates",
              all(cell.get("match", True) for cell in
                  contingency(g1, b1.train_cells)["cells"]),
              train_cells=b1.train_cells),
        check("D.idempotence", "build twice -> identical table bytes and manifest fingerprint",
              b1.table_bytes == b2.table_bytes
              and b1.manifest["semantic_fingerprint"] == b2.manifest["semantic_fingerprint"]
              and (on_disk is None or on_disk == b1.table_bytes)
              and (manifest_disk is None
                   or manifest_disk["semantic_fingerprint"] == b1.manifest["semantic_fingerprint"]),
              table_sha256=sha256_bytes(b1.table_bytes),
              manifest_semantic_fingerprint=b1.manifest["semantic_fingerprint"]["value"],
              table_on_disk_identical=None if on_disk is None else on_disk == b1.table_bytes,
              manifest_on_disk_identical=None if manifest_disk is None
              else manifest_disk["semantic_fingerprint"] == b1.manifest["semantic_fingerprint"]),
        check("D.rollback", "rollback / historical reconstruction from split-v1 alone",
              rb["status"] == "PASS", **{k: v for k, v in rb.items() if k != "schema"}),
    ]  # fmt: skip
    return {
        "schema": "c064-g52r-partition-invariants-v1",
        "protocol_version": PROTOCOL_VERSION,
        "checks": checks,
        "summary": {
            "pass": sum(1 for x in checks if x["status"] == "PASS"),
            "fail": sum(1 for x in checks if x["status"] == "FAIL"),
            "total": len(checks),
        },
        "binding_rules_not_checkable_now": {
            "I4": CONTRACT["invariants"]["I4_stage_isolation_binding_rule"],
            "I5": "held-out outcome non-use before an authorised evaluation phase is a process "
            "rule; see the outcome-access audit (phase1/sanitized/outcome_access_audit.json)",
        },
    }


# --------------------------------------------------------------------------------------- CLI
OPENED: list[str] = []


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    if event != "open" or not args or isinstance(args[0], int):
        return
    try:
        p = os.fsdecode(args[0]).replace("\\", "/")
    except TypeError:
        return
    root = str(c.ROOT).replace("\\", "/").lower()
    if p.lower().startswith(root + "/data/"):
        r = p[len(root) + 1 :]
        if r not in OPENED:
            OPENED.append(r)


def _opened_report() -> dict[str, Any]:
    refused = []
    for r in OPENED:
        try:
            outcome_guard.guard_c064_path(r)
        except outcome_guard.OutcomeAccessViolation:
            refused.append(r)
    return {"files_opened_under_data": sorted(OPENED), "forbidden_opened": refused}


def cmd_build() -> int:
    events = list(access.iter_train_events())
    b = build(events)
    st_table = write_once_bytes(RESTRICTED_TABLE, b.table_bytes)
    st_manifest = c.freeze_json(MANIFEST, b.manifest, "semantic_fingerprint")
    sv = load_split_v1()
    g1, _, _ = load_g1()
    after_rows = parse_table(read_bytes(RESTRICTED_TABLE))
    after_students = recompute_assignment(sv.records)
    diff = migration_diff(
        events=events, sv=sv, g1=g1, after_rows=after_rows, after_students=after_students
    )
    c.write_json(DIFF, diff)
    print(json.dumps({
        "restricted_table": st_table,
        "manifest": st_manifest,
        "manifest_semantic_fingerprint": b.manifest["semantic_fingerprint"]["value"],
        "table_sha256": sha256_bytes(b.table_bytes),
        "diff_fingerprint": diff["diff_fingerprint"]["value"],
        "students_moved": diff["students"]["moved"],
        "events_moved": diff["training_events"]["moved_project_split"],
        "provider_labels_changed": diff["training_events"]["provider_label_changed"],
    }, indent=1))  # fmt: skip
    return 0


def cmd_verify() -> int:
    events = list(access.iter_train_events())
    out = verify(events)
    out["boundaries"] = _opened_report()
    out["boundaries"]["ok"] = not out["boundaries"]["forbidden_opened"]
    c.write_json(INVARIANTS, out)
    print(json.dumps(out["summary"]))
    return 0 if out["summary"]["fail"] == 0 and out["boundaries"]["ok"] else 1


def cmd_rollback_check() -> int:
    events = list(access.iter_train_events())
    sv = load_split_v1()
    if not RESTRICTED_TABLE.exists():
        print("error: restricted table absent; run build first", file=sys.stderr)
        return 1
    rb = rollback_check(sv=sv, events=events, table_rows=parse_table(read_bytes(RESTRICTED_TABLE)))
    c.write_json(ROLLBACK, rb)
    keys = (
        "status",
        "pre_g52r_state_byte_identical",
        "protocol_vs_split_v1_only_effective_assignment_differences",
    )
    print(json.dumps({k: rb[k] for k in keys}))
    return 0 if rb["status"] == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m buildarticle.data.c064.g52r.partition")
    ap.add_argument("command", choices=("build", "verify", "rollback-check"))
    args = ap.parse_args(argv)
    sys.addaudithook(_audit_hook)
    if args.command == "build":
        return cmd_build()
    if args.command == "verify":
        return cmd_verify()
    return cmd_rollback_check()


if __name__ == "__main__":
    raise SystemExit(main())
