"""G5.2-R residual outcome-access remediation: guard registry, metadata projections, audit hook.

Synthetic fixtures (tmp_path) cover the guard logic; real-data tests skip when the git-ignored
artefacts are absent. No outcome value is read: synthetic databases hold invented values only,
and real-data checks touch headers, hashes and identifier columns.
"""

from __future__ import annotations

import ast
import csv
import gzip
import hashlib
import io
import itertools
import json
import re
import sqlite3
import zipfile
from pathlib import Path

import pytest

from buildarticle.data.c064 import outcome_guard as og
from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g52r import residual_access as ra

ROOT = Path(__file__).resolve().parents[1]
C064 = ROOT / "src/buildarticle/data/c064"
POST_G1_PACKAGES = ("g5", "g51r", "g51r1", "g52r", "scale")
TRAIN_EVENTS = g5c.G1_OUT / g5c.SLAM_TRAIN_EVENTS
HAVE_EVENTS = TRAIN_EVENTS.exists()
HAVE_STORE = g5c.STORE.exists()
HAVE_STAPLE = (g5c.G1_OUT / g5c.STAPLE_BANK).exists()
C063_BUNDLE = ROOT / og.source("c063_presence_bundle").pattern
HAVE_RESIDUAL = ra.C063_JSON.exists() and ra.SANITIZED_ZIP.exists() and C063_BUNDLE.exists()

# ------------------------------------------------------------------------------ refused
REFUSED = [
    "datasets/en_es.slam.20190204.train",
    "datasets/fr_en.slam.20190204.dev",
    "datasets/es_en.slam.20190204.test",
    "datasets/en_es.slam.20190204.dev.key",
    "datasets\\fr_en.slam.20190204.test.key",
    "DATASETS/EN_ES.SLAM.20190204.TRAIN",
    "somewhere/else/labels.key",
    "data/processed/m1_1_c0/identity-v1.sqlite3",
    "data\\processed\\m1_1_c0_final\\identity-v1.sqlite3",
    "DATA/Processed/M1_1_C0/IDENTITY-V1.SQLITE3",
    "data/processed/m1_1_c0/identity-v1.sqlite3-wal",
    "data/processed/m1_1_c064_g52r/../m1_1_c0/identity-v1.sqlite3",
    "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip",
    "data\\reports\\m1_1_c063_presence_review_bundle.ZIP",
    "data/processed/m1_1_c064_g52r/residual/../../../reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip",
    "data/processed/m1_1_c063/bundle_src/analysis/operational_projection_demo.csv",
    "data/processed/m1_1_c063/zip_check/analysis/operational_projection_demo.csv",
    "data/reports/m1_1_c052_REVIEW_BUNDLE.zip",
    "data/reports/m1_1_c053_REVIEW_BUNDLE.zip",
    "data/reports/m1_1_micro_pilot_events.csv",
    "data/reports/m1_1_c051_new_students_events.csv",
    "data/processed/m1_1_c0_5/frozen-sample.json",
    "data/processed/m1_1_c051/cohort.json",
    "data/processed/m1_1_c052/cohort.json",
    "data/processed/m1_1_c0/metrics-v1.json",
    "data/manifests/m1_1_c0_metrics.json",
    "data/interim/slam/stats/en_es.json",
    "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz",
    "data/processed/m1_1_c064_g1/slam/events/slam_events_test.csv.gz",
    "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz",
    "data/interim/slam/exercises/en_es.jsonl.gz",
    "data/processed/slam/events/en_es.jsonl.gz",
]

ALLOWED = [
    "data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz",
    "data/processed/m1_1_c064_g1/staple/staple_en_pt_exercise_bank.jsonl.gz",
    "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz",
    "data/processed/m1_1_c064_scale/production/production_store.sqlite",
    "data/manifests/split-v1.csv",
    "data/manifests/c064_g52r_partition_protocol_v1.json",
    "data/manifests/c064_g1_selection_manifest.json",
    "data/interim/slam/manifest.json",
    "data/interim/slam/students.jsonl.gz",
    "data/processed/m1_1_c064_g52r/residual/sanitized/m1_1_c063_PRESENCE_REVIEW_BUNDLE_SANITIZED.zip",
    "data/reports/m1_1_c064_G1_SELECTION_REVIEW_BUNDLE.zip",
    "datasets/staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt",
]


@pytest.mark.parametrize("path", REFUSED)
def test_guard_refuses_registered_outcome_sources(path: str) -> None:
    with pytest.raises(og.OutcomeAccessViolation):
        og.guard_c064_path(path)
    with pytest.raises(og.OutcomeAccessViolation):
        og.guard_c064_path(ROOT / path.replace("\\", "/"))
    with pytest.raises(access.BoundaryViolation):
        access.guard_path(Path(path))


@pytest.mark.parametrize("path", ALLOWED)
def test_guard_allows_legitimate_post_g1_inputs(path: str) -> None:
    assert og.violation_of(path) is None
    assert og.guard_c064_path(path) == Path(path)
    p = Path(path)
    assert access.guard_path(p) is p


def test_registry_ids_unique_and_bundle_registered() -> None:
    ids = [s.source_id for s in og.REGISTRY]
    assert len(ids) == len(set(ids))
    assert og.registered_source_of(C063_BUNDLE) is og.source("c063_presence_bundle")
    assert set(access.FORBIDDEN_FILES) <= set(og.G5_FORBIDDEN_MARKERS)
    for tree in og.M1_OUTCOME_TREES:
        assert any(s.kind == "tree" and s.pattern == tree for s in og.REGISTRY)


def test_registered_files_on_disk_are_all_blocked() -> None:
    files = og.registered_files()
    for _, p in files:
        assert og.violation_of(p) is not None
    if C063_BUNDLE.exists():
        assert C063_BUNDLE.resolve() in {p.resolve() for _, p in files}


def test_registry_walk_finds_synthetic_sources(tmp_path: Path) -> None:
    (tmp_path / "datasets").mkdir()
    (tmp_path / "data/processed/x").mkdir(parents=True)
    for name in (
        "datasets/en_es.slam.20190204.train",
        "datasets/a.slam.1.dev.key",
        "data/processed/x/identity-v1.sqlite3",
        "data/processed/x/ok.csv",
    ):
        (tmp_path / name).write_bytes(b"synthetic")
    found = {(s.source_id, p.name) for s, p in og.registered_files(tmp_path)}
    assert found == {("slam_raw_files", "en_es.slam.20190204.train"),
                     ("key_files", "a.slam.1.dev.key"),
                     ("c0_identity_db", "identity-v1.sqlite3")}  # fmt: skip


# ------------------------------------------------------------------ SQLite metadata projection
def _synthetic_identity(path: Path) -> None:
    cx = sqlite3.connect(path)
    cx.execute("CREATE TABLE source_item_map (event_id TEXT, partition TEXT, item_hash TEXT, "
               "outcome INTEGER)")  # fmt: skip
    cx.execute("CREATE TABLE other (event_id TEXT, y_exercise INTEGER, label_status TEXT)")
    cx.executemany(
        "INSERT INTO source_item_map VALUES (?, ?, ?, ?)",
        [(f"e{i}", "train" if i % 2 else "dev", f"h{i % 3}", i % 2) for i in range(10)],
    )
    cx.commit()
    cx.close()


def test_identity_metadata_denies_outcome_columns(tmp_path: Path) -> None:
    db = tmp_path / "identity-v1.sqlite3"
    _synthetic_identity(db)
    cx = og.open_identity_metadata(db)
    try:
        cols = [r[1] for r in cx.execute("PRAGMA table_info(source_item_map)")]
        assert "outcome" in cols  # schema stays readable
        assert cx.execute("SELECT COUNT(*) FROM source_item_map").fetchone() == (10,)
        assert cx.execute("SELECT COUNT(DISTINCT event_id) FROM source_item_map").fetchone() == (
            10,
        )
        rows = cx.execute("SELECT partition, COUNT(*) FROM source_item_map GROUP BY 1 ORDER BY 1")
        assert rows.fetchall() == [("dev", 5), ("train", 5)]
        for sql in (
            "SELECT outcome FROM source_item_map",
            "SELECT * FROM source_item_map",
            "SELECT SUM(outcome) FROM source_item_map",
            "SELECT event_id FROM source_item_map WHERE outcome = 1",
            "SELECT y_exercise FROM other",
            "SELECT label_status FROM other",
            "DELETE FROM source_item_map",
        ):
            with pytest.raises(sqlite3.DatabaseError):
                cx.execute(sql).fetchall()
    finally:
        cx.close()


def test_identity_metadata_connection_is_read_only(tmp_path: Path) -> None:
    db = tmp_path / "identity-v1.sqlite3"
    _synthetic_identity(db)
    before = db.read_bytes()
    cx = og.open_identity_metadata(db, denied=frozenset())
    try:
        with pytest.raises(sqlite3.DatabaseError):
            cx.execute("INSERT INTO other VALUES ('x', 1, 'y')")
    finally:
        cx.close()
    assert db.read_bytes() == before


def _synthetic_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("analysis/slice.csv", "student_alias,observed_outcome,split\r\n"
                   "Sa,1,train\r\nSb,0,test\r\n")  # fmt: skip
        z.writestr("notes.md", "synthetic")


def test_zip_projection_refuses_outcome_columns(tmp_path: Path) -> None:
    z = tmp_path / "bundle.zip"
    _synthetic_zip(z)
    assert og.zip_member_names(z) == ["analysis/slice.csv", "notes.md"]
    assert og.zip_csv_header(z, "analysis/slice.csv") == [
        "student_alias",
        "observed_outcome",
        "split",
    ]
    assert og.zip_csv_project(z, "analysis/slice.csv", ["student_alias", "split"]) == [
        ("Sa", "train"),
        ("Sb", "test"),
    ]
    with pytest.raises(og.OutcomeAccessViolation):
        og.zip_csv_project(z, "analysis/slice.csv", ["student_alias", "observed_outcome"])


def test_sanitize_member_drops_columns_deterministically() -> None:
    data = b"student_alias,a,observed_outcome,b\r\nSx,1,0,2\r\nSy,3,1,4\r\n"
    out = ra.sanitize_member(data, {"student_alias", "observed_outcome"})
    assert out == b"a,b\r\n1,2\r\n3,4\r\n"
    assert ra.sanitize_member(data, {"student_alias", "observed_outcome"}) == out


# ---------------------------------------------------------------------------- audit hook
def test_audit_hook_refuses_open_and_sqlite_connect(tmp_path: Path) -> None:
    raw = tmp_path / "en_es.slam.20190204.train"
    raw.write_text("synthetic\n", encoding="utf-8")
    key = tmp_path / "x.slam.1.dev.key"
    key.write_text("synthetic\n", encoding="utf-8")
    db = tmp_path / "identity-v1.sqlite3"
    _synthetic_identity(db)
    gz = tmp_path / "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz"
    gz.parent.mkdir(parents=True)
    with gzip.open(gz, "wt", encoding="utf-8") as fh:
        fh.write("synthetic\n")
    bundle = tmp_path / "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip"
    bundle.parent.mkdir(parents=True)
    _synthetic_zip(bundle)
    ok = tmp_path / "allowed.csv"
    ok.write_text("a\n", encoding="utf-8")

    assert not og.audit_active()
    with og.outcome_audit():
        assert og.audit_active()
        with pytest.raises(og.OutcomeAccessViolation):
            open(raw, encoding="utf-8")  # noqa: SIM115
        with pytest.raises(og.OutcomeAccessViolation):
            key.read_text(encoding="utf-8")
        with pytest.raises(og.OutcomeAccessViolation):
            gzip.open(gz, "rt")  # noqa: SIM115
        with pytest.raises(og.OutcomeAccessViolation):
            zipfile.ZipFile(bundle)
        with pytest.raises(og.OutcomeAccessViolation):
            sqlite3.connect(db)
        with pytest.raises(og.OutcomeAccessViolation):
            sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
        with pytest.raises(og.OutcomeAccessViolation):
            sqlite3.connect(str(db).replace("/", "\\").upper())
        with pytest.raises(og.OutcomeAccessViolation):
            open(str(tmp_path / "sub" / ".." / raw.name), encoding="utf-8")  # noqa: SIM115
        with pytest.raises(og.OutcomeAccessViolation), og.outcome_audit():  # nesting
            raw.read_bytes()
        assert og.audit_active()
        assert ok.read_text(encoding="utf-8") == "a\n"
        sqlite3.connect(":memory:").close()
    assert not og.audit_active()
    # inert outside the block (historical stages keep working)
    assert raw.read_text(encoding="utf-8") == "synthetic\n"
    sqlite3.connect(db).close()
    assert any(r.endswith(raw.name) for r in og.refused_events())


def test_sqlite_uri_target_parsing() -> None:
    assert og._sqlite_target("file:C:/x/identity-v1.sqlite3?mode=ro") == "C:/x/identity-v1.sqlite3"
    assert og._sqlite_target("file:///C:/x/a%20b.sqlite3?mode=ro") == "C:/x/a b.sqlite3"
    assert og._sqlite_target("file:///home/u/db.sqlite3") == "/home/u/db.sqlite3"
    assert og._sqlite_target("plain.sqlite3") == "plain.sqlite3"


@pytest.mark.skipif(not HAVE_EVENTS, reason="G1 training events not present")
def test_g5_training_events_work_under_audit_hook() -> None:
    with og.outcome_audit():
        first = list(itertools.islice(access.iter_train_events(), 100))
    assert len(first) == 100


@pytest.mark.skipif(not HAVE_STORE, reason="production annotation store not present")
def test_g5_store_access_works_under_audit_hook() -> None:
    with og.outcome_audit():
        cx = access.connect_ro()
        try:
            assert sum(access.unit_status_counts(cx).values()) > 0
        finally:
            cx.close()


@pytest.mark.skipif(not HAVE_STAPLE, reason="STAPLE bank not present")
def test_g5_staple_access_works_under_audit_hook() -> None:
    with og.outcome_audit():
        assert len(access.staple_item_prompt()) > 0


# ---------------------------------------------------------------------------- static scan
def _div_chain(n: ast.AST, parts: list[str]) -> list[str]:
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        _div_chain(n.left, parts)
        _div_chain(n.right, parts)
    elif isinstance(n, ast.Constant) and isinstance(n.value, str):
        parts.append(n.value)
    else:
        parts.append("<expr>")
    return parts


def _path_like_literals(tree: ast.AST) -> list[str]:
    """Whitespace-free string constants and constant ``/`` chains (prose is ignored)."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value and not re.search(r"\s", node.value):
                found.append(node.value)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append("/".join(_div_chain(node, [])))
    return found


BARE_SUFFIX = re.compile(r"^\.[A-Za-z0-9]+$")  # e.g. ".key" used by refusal checks


def _registered_literals(src: str) -> list[str]:
    return [
        lit for lit in _path_like_literals(ast.parse(src))
        if not BARE_SUFFIX.match(lit) and og.violation_of(lit) is not None
        and (og.registered_source_of(lit) is not None or og.m1_tree_of(lit) is not None)
    ]  # fmt: skip


# Pre-existing literals that name G1 held-out/outcome files only to PROVE they are refused
# (forbidden-marker tuples and guard probes, all predating this remediation). Any other literal
# reference to a registered source in a post-G1 package fails the scan.
REFUSAL_PROBES = {
    ("src/buildarticle/data/c064/g5/access.py", "slam_events_validation"): "FORBIDDEN_FILES",
    ("src/buildarticle/data/c064/g5/access.py", "slam_events_test"): "FORBIDDEN_FILES",
    ("src/buildarticle/data/c064/g51r/verify.py", "slam_events_validation"): "FORBIDDEN_PATH_PARTS",
    ("src/buildarticle/data/c064/g51r/verify.py", "slam_events_test"): "FORBIDDEN_PATH_PARTS",
    ("src/buildarticle/data/c064/g5/baseline.py", "slam/events/slam_events_validation.csv.gz"): "reserved_ok probe",
    ("src/buildarticle/data/c064/g5/baseline.py", "slam/events/slam_events_test.csv.gz"): "reserved_ok probe",
    ("src/buildarticle/data/c064/g52r/baseline.py", "slam/events/slam_events_validation.csv.gz"): "guard_refuses probe",
    ("src/buildarticle/data/c064/g52r/baseline.py", "slam/events/slam_events_test.csv.gz"): "guard_refuses probe",
    ("src/buildarticle/data/c064/g52r/partition.py", "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz"): "I5.guard probe",
    ("src/buildarticle/data/c064/g52r/partition.py", "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz"): "I5.guard probe",
}  # fmt: skip


def test_post_g1_packages_reference_no_registered_source() -> None:
    hits = []
    for pkg in POST_G1_PACKAGES:
        for py in sorted((C064 / pkg).rglob("*.py")):
            rel = py.relative_to(ROOT).as_posix()
            for lit in _registered_literals(py.read_text(encoding="utf-8")):
                if (rel, lit) not in REFUSAL_PROBES:
                    hits.append(f"{rel}: {lit}")
    assert hits == []


def test_refusal_probes_only_name_previously_guarded_g1_files() -> None:
    for _, lit in REFUSAL_PROBES:
        src = og.registered_source_of(lit) or og.registered_source_of(Path(lit).name)
        assert src is not None
        assert src.source_id in ("g1_validation_events", "g1_test_events", "g1_train_outcomes")
        assert any(m in lit for m in og.G5_FORBIDDEN_MARKERS)  # blocked before this remediation


def test_static_scan_detects_planted_literals() -> None:
    src = (
        'A = "datasets/en_es.slam.20190204.train"\n'
        'B = ROOT / "data" / "processed" / "m1_1_c0" / "identity-v1.sqlite3"\n'
        'C = root / "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip"\n'
        'D = "en_es.slam.20190204.dev.key"\n'
        'E = name.endswith(".key")\n'
        'F = "see datasets/en_es.slam.20190204.train for prose"\n'
    )
    hits = _registered_literals(src)
    assert any("slam.20190204.train" in h for h in hits)
    assert any("identity-v1.sqlite3" in h for h in hits)
    assert any("PRESENCE_REVIEW_BUNDLE" in h for h in hits)
    assert "en_es.slam.20190204.dev.key" in hits
    assert ".key" not in hits
    assert not any(" " in h for h in hits)


# ---------------------------------------------------------------------- residual outputs
@pytest.mark.skipif(not HAVE_RESIDUAL, reason="residual outputs not built")
def test_original_bundle_unchanged_and_sanitized_replacement_clean() -> None:
    inv = json.loads(ra.C063_JSON.read_text(encoding="utf-8"))
    size, sha = og.file_fingerprint(C063_BUNDLE)
    assert inv["bundle"]["unchanged"] is True
    assert sha == inv["bundle"]["sha256_before"] == inv["bundle"]["sha256_after"]
    assert size == inv["bundle"]["size_before"]
    assert (
        hashlib.sha256(ra.SANITIZED_ZIP.read_bytes()).hexdigest()
        == inv["sanitized_replacement"]["sha256"]
    )
    with zipfile.ZipFile(C063_BUNDLE) as zo, zipfile.ZipFile(ra.SANITIZED_ZIP) as zs:
        assert zs.namelist() == [*zo.namelist(), "SANITIZATION_NOTE.md"]
        for name in zo.namelist():
            if name == ra.C063_SLICE_MEMBER:
                header = next(csv.reader(io.StringIO(zs.read(name).decode("utf-8"))))
                assert not set(header) & {*ra.C063_OUTCOME_COLUMNS, *ra.C063_ID_COLUMNS}
                assert ra.C063_SPLIT_COLUMN in header
            else:
                assert zs.read(name) == zo.read(name)


@pytest.mark.skipif(not HAVE_RESIDUAL, reason="residual outputs not built")
def test_sanitized_zip_is_reproducible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inv = json.loads(ra.C063_JSON.read_text(encoding="utf-8"))
    target = tmp_path / "again.zip"
    monkeypatch.setattr(ra, "SANITIZED_ZIP", target)
    ra.write_sanitized_zip(
        C063_BUNDLE, inv["sanitized_replacement"]["dropped_columns"], inv["bundle"]["sha256_before"]
    )
    assert og.file_fingerprint(target)[1] == inv["sanitized_replacement"]["sha256"]


@pytest.mark.skipif(not HAVE_RESIDUAL, reason="residual outputs not built")
def test_sanitized_outputs_carry_no_restricted_identifiers() -> None:
    restricted = list(csv.DictReader(ra.RESTRICTED_SLICE.open(encoding="utf-8", newline="")))
    refs = {r["student_ref8"] for r in restricted}
    assert len(refs) == 5
    for p in (ra.INVENTORY_JSON, ra.C063_JSON, ra.REPORT_MD, ra.DEPENDENCIES_JSON):
        text = p.read_text(encoding="utf-8")
        assert not any(ref in text for ref in refs), p.name
    with zipfile.ZipFile(ra.SANITIZED_ZIP) as z:
        assert not any(ref.encode() in z.read(ra.C063_SLICE_MEMBER) for ref in refs)
    deps = json.loads(ra.DEPENDENCIES_JSON.read_text(encoding="utf-8"))
    for rel_path, sha in deps["outputs"].items():
        assert hashlib.sha256((ROOT / rel_path).read_bytes()).hexdigest() == sha


@pytest.mark.skipif(not HAVE_RESIDUAL, reason="residual outputs not built")
def test_partition_protocol_unchanged() -> None:
    inv = json.loads(ra.C063_JSON.read_text(encoding="utf-8"))
    fp = inv["heldout_exposure"]["policy_b_protocol_semantic_fingerprint"]
    assert fp.startswith("82fa25f5")
    protocol = json.loads(ra.PROTOCOL.read_text(encoding="utf-8"))
    assert protocol["semantic_fingerprint"]["value"] == fp
    assert inv["heldout_exposure"]["partition_changed"] is False
