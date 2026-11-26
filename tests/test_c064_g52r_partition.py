"""G5.2-R partition protocol v1 (Policy B) and the C0.6.4 M1 outcome guard.

Synthetic fixtures cover the protocol logic; real-data tests skip when the (git-ignored) G1
training events or the protocol outputs are absent. No outcome, held-out row or M1 file is read.
"""

from __future__ import annotations

import ast
import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data import splits
from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g52r import common as c
from buildarticle.data.c064.g52r import partition as pt

ROOT = Path(__file__).resolve().parents[1]
C064 = ROOT / "src/buildarticle/data/c064"
TRAIN_EVENTS = g5c.G1_OUT / g5c.SLAM_TRAIN_EVENTS
HAVE_EVENTS = TRAIN_EVENTS.exists() and c.SPLIT_V1_CSV.exists() and c.G1_MANIFEST.exists()
HAVE_OUTPUTS = HAVE_EVENTS and pt.MANIFEST.exists() and pt.RESTRICTED_TABLE.exists()
needs_events = pytest.mark.skipif(not HAVE_EVENTS, reason="G1 training events not present")
needs_outputs = pytest.mark.skipif(not HAVE_OUTPUTS, reason="protocol outputs not built")


def _ref(i: int) -> str:
    return f"{i:032x}"


def _ev(student: int, order: int, days: float, prov: str, tie: bool = False) -> access.Event:
    return access.Event(
        event_id=f"e{student}-{order}",
        student_id=_ref(student),
        item="item",
        prompt_key="pk",
        original_split=prov,
        session_type="lesson",
        days=days,
        order=order,
        tie=tie,
    )


def _synthetic_events() -> list[access.Event]:
    evs = []
    for s in range(1, 6):
        day = 0.0
        for k in range(1, 13):
            prov = "train" if k <= 8 else ("dev" if k <= 10 else "test")
            day += 0.0 if k % 4 == 0 else 0.5
            evs.append(_ev(s, 2 * k, day, prov, tie=k % 4 == 0))
    return evs


# ------------------------------------------------------------------------- contract / manifest
def _doc() -> dict[str, Any]:
    return {
        "schema": "x",
        "status": pt.STATUS,
        "contract": pt.CONTRACT,
        "counts": {"a": 1, "b": [1, 2]},
        "operational": {"git_head_at_build": "abc"},
    }


def test_semantic_fingerprint_is_deterministic_and_ignores_volatile_keys() -> None:
    a = _doc()
    b = dict(reversed(list(_doc().items())))
    b["operational"] = {"git_head_at_build": "other", "anything": 1}
    assert pt.semantic_fingerprint(a) == pt.semantic_fingerprint(b)
    a2 = _doc()
    a2["semantic_fingerprint"] = {"algorithm": "sha256", "value": "0" * 64}
    assert pt.semantic_fingerprint(a2) == pt.semantic_fingerprint(a)
    changed = _doc()
    changed["counts"] = {"a": 2, "b": [1, 2]}
    assert pt.semantic_fingerprint(changed) != pt.semantic_fingerprint(a)


def test_contract_is_policy_b_without_strata_or_sensitivity_run() -> None:
    k = pt.CONTRACT
    assert k["policy"] == "B" and k["decision"]["chosen"] == "B"
    prov = k["provider_partition"]
    assert prov["field"] == "original_split" and prov["used_for_assignment"] is False
    assert prov["mandatory_stratified_reporting"] is False
    assert prov["provider_train_only_sensitivity_run"] is False
    assert set(k["invariants"]) == {
        "I1_student_isolation",
        "I2_assignment_inputs",
        "I3_temporal_causality",
        "I4_stage_isolation_binding_rule",
        "I5_heldout_outcomes",
        "I6_population_b",
    }
    assert "DEFERRED" in k["invariants"]["I6_population_b"]
    assert k["partition_of_record"]["seed"] == 20261119
    assert k["partition_of_record"]["track_students_by_split"] == {
        "train": 1815,
        "validation": 519,
        "test": 259,
    }
    rel = k["relation_to_prior_contracts"]["G1_section_9_3"]
    assert rel["original_sentence"].startswith("Não reclassificar como treino alunos")
    assert "sensibilidade" not in rel["amendment_pt_BR"]  # Policy C sentence removed


def test_write_once_refuses_different_content(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    doc = _doc()
    doc["semantic_fingerprint"] = {"algorithm": "sha256", "value": pt.semantic_fingerprint(doc)}
    assert c.freeze_json(path, doc, "semantic_fingerprint") == "frozen"
    first = path.read_bytes()
    assert c.freeze_json(path, doc, "semantic_fingerprint") == "already_frozen"
    assert path.read_bytes() == first
    other = _doc()
    other["status"] = "SUPERSEDED"
    other["semantic_fingerprint"] = {"algorithm": "sha256", "value": pt.semantic_fingerprint(other)}
    with pytest.raises(FileExistsError):
        c.freeze_json(path, other, "semantic_fingerprint")
    assert path.read_bytes() == first

    table = tmp_path / "table.csv.gz"
    assert pt.write_once_bytes(table, b"abc") == "frozen"
    assert pt.write_once_bytes(table, b"abc") == "already_frozen"
    with pytest.raises(FileExistsError):
        pt.write_once_bytes(table, b"abd")


# ------------------------------------------------------------------------------- isolation
def _records(assign: dict[int, tuple[str, int]]) -> list[splits.CsvRecord]:
    return [
        splits.CsvRecord(_ref(s), "en_es", _ref(1000 + g), split, True, 10)
        for s, (split, g) in assign.items()
    ]


def test_student_isolation_on_synthetic_split() -> None:
    params = splits.SplitParameters(
        seed=7, fractions={"train": "0.7", "validation": "0.2", "test": "0.1"}, tracks=("en_es",)
    )
    keys = [splits.StudentKey(_ref(i), "en_es", _ref(5000 + i)) for i in range(50)]
    rows = splits.assign_splits(keys, params)
    recs = [splits.CsvRecord(r.student_ref, r.track, r.group_key, r.split, True, 1) for r in rows]
    iso = pt.isolation(recs)
    assert iso["students_in_multiple_splits"] == 0 and iso["persons_in_multiple_splits"] == 0
    assert all(v == {"students_shared": 0, "persons_shared": 0} for v in iso["pairwise"].values())

    # seeded violations: one person (group) in train and test; one student row duplicated
    bad = _records({1: ("train", 1), 2: ("test", 1), 3: ("validation", 3)})
    bad.append(splits.CsvRecord(_ref(3), "en_es", _ref(1003), "test", True, 10))
    iso_bad = pt.isolation(bad)
    assert iso_bad["persons_in_multiple_splits"] == 2
    assert iso_bad["students_in_multiple_splits"] == 1
    assert iso_bad["duplicate_student_rows"] == 1
    assert iso_bad["pairwise"]["train|test"]["persons_shared"] == 1


def test_held_out_or_unknown_students_are_never_materialised() -> None:
    evs = _synthetic_events()
    ref_split = {_ref(s): "train" for s in range(1, 6)}
    rows = pt.build_rows(evs, ref_split)
    assert {r.project_split for r in rows} == {"train"}
    with pytest.raises(splits.UnknownStudentError):
        pt.build_rows(evs, {_ref(s): "train" for s in range(1, 5)})


# -------------------------------------------------------------------------------- temporal
def test_temporal_checker_passes_clean_and_catches_seeded_violations() -> None:
    clean = pt.temporal(_synthetic_events())
    assert clean["ok"] is True
    assert clean["days_decreases"] == {"events": 0, "students": 0}
    assert clean["ties"]["events_flagged_days_tie_with_previous"] == 15
    assert clean["ties"]["events_equal_days_to_previous_eligible_event"] == 15

    evs = _synthetic_events()
    evs.append(_ev(1, 100, 0.1, "test"))  # days go back in time
    evs.append(_ev(2, 101, 99.0, "train"))  # provider order test -> train
    bad = pt.temporal(evs)
    assert bad["ok"] is False
    assert bad["days_decreases"] == {"events": 1, "students": 1}
    assert bad["provider_order_decreases"] == {"events": 1, "students": 1}


def test_replay_order_follows_original_event_order_and_keeps_ties() -> None:
    evs = [_ev(1, 9, 1.0, "dev"), _ev(1, 3, 1.0, "train", tie=True), _ev(1, 5, 1.0, "train")]
    rows = pt.build_rows(evs, {_ref(1): "train"})
    assert [(r.event_id, r.replay_order) for r in rows] == [("e1-3", 1), ("e1-5", 2), ("e1-9", 3)]
    with pytest.raises(ValueError):
        pt.build_rows([_ev(1, 3, 1.0, "train"), _ev(1, 3, 2.0, "train")], {_ref(1): "train"})


# ------------------------------------------------------------------------ deterministic migration
def test_migration_table_is_deterministic_and_order_independent() -> None:
    evs = _synthetic_events()
    ref_split = {_ref(s): "train" for s in range(1, 6)}
    first = pt.gzip_bytes(pt.table_payload(pt.build_rows(evs, ref_split)))
    shuffled = list(evs)
    random.Random(3).shuffle(shuffled)
    second = pt.gzip_bytes(pt.table_payload(pt.build_rows(shuffled, ref_split)))
    assert first == second
    assert first[4:8] == b"\x00\x00\x00\x00"  # gzip mtime field fixed at 0
    back = pt.parse_table(first)
    assert back == pt.build_rows(evs, ref_split)
    assert pt.train_cells_of(back) == {"train": 40, "dev": 10, "test": 10}


def test_rollback_reconstruction_from_split_alone_on_synthetic_data() -> None:
    params = splits.SplitParameters(
        seed=11, fractions={"train": "0.7", "validation": "0.2", "test": "0.1"}, tracks=("en_es",)
    )
    keys = [splits.StudentKey(_ref(i), "en_es", _ref(7000 + i)) for i in range(1, 30)]
    frozen = {r.student_ref: r.split for r in splits.assign_splits(keys, params)}
    train = sorted(r for r, s in frozen.items() if s == "train")
    evs = [_ev(int(r, 16), k, float(k), "train") for r in train for k in range(1, 4)]
    table = pt.parse_table(pt.gzip_bytes(pt.table_payload(pt.build_rows(evs, frozen))))
    # removing the protocol layer: effective assignment = split recomputed from the keys alone
    again = {r.student_ref: r.split for r in splits.assign_splits(list(reversed(keys)), params)}
    assert again == frozen
    by_event = {e.event_id: e for e in evs}
    assert all(again[by_event[r.event_id].student_id] == r.project_split for r in table)


# ------------------------------------------------------------------------------------ guard
G1_TRAIN = "data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz"
M1_PATHS = [
    "data/interim/slam/exercises/en_es.jsonl.gz",
    "data\\interim\\slam\\exercises\\en_es.jsonl.gz",
    "DATA/Interim/SLAM/Exercises/EN_ES.jsonl.gz",
    "data/processed/slam/events/en_es.jsonl.gz",
    "data\\processed\\slam\\events\\fr_en.jsonl.gz",
    "Data\\PROCESSED\\Slam\\EVENTS",
    "data/processed/m1_1_c064_g1/../slam/events/es_en.jsonl.gz",
]


@pytest.mark.parametrize("path", M1_PATHS)
def test_guard_refuses_m1_outcome_trees(path: str) -> None:
    with pytest.raises(outcome_guard.OutcomeAccessViolation):
        outcome_guard.guard_c064_path(path)
    with pytest.raises(outcome_guard.OutcomeAccessViolation):
        outcome_guard.guard_c064_path(ROOT / path.replace("\\", "/"))
    with pytest.raises(access.BoundaryViolation):
        access.guard_path(Path(path))


@pytest.mark.parametrize(
    "path",
    [
        G1_TRAIN,
        G1_TRAIN.replace("/", "\\"),
        G1_TRAIN.upper(),
        "data/interim/slam/manifest.json",
        "data/processed/slam/assembly-manifest.json",
        "data/interim/slam/exercises_index_note.txt",
        "data/manifests/split-v1.csv",
    ],
)
def test_guard_allows_g1_training_events_and_m1_manifests(path: str) -> None:
    assert outcome_guard.guard_c064_path(path) == Path(path)
    p = Path(path)
    assert access.guard_path(p) is p  # unchanged G5 behaviour for allowed paths


def test_guard_keeps_g5_markers() -> None:
    assert set(access.FORBIDDEN_FILES) <= set(outcome_guard.G5_FORBIDDEN_MARKERS)
    for name in (
        "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz",
        "data/processed/m1_1_c064_g1/slam/events/slam_events_test.csv.gz",
        "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz",
    ):
        with pytest.raises(outcome_guard.OutcomeAccessViolation):
            outcome_guard.guard_c064_path(name)
        with pytest.raises(access.BoundaryViolation):
            access.guard_path(Path(name))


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
    """Whitespace-free string constants and constant ``/`` chains (prose strings are ignored)."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if not re.search(r"\s", node.value):
                found.append(node.value)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append("/".join(_div_chain(node, [])))
    return found


def test_no_c064_code_references_m1_outcome_paths() -> None:
    hits = []
    for py in sorted(C064.rglob("*.py")):
        if py.name == "outcome_guard.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for lit in _path_like_literals(tree):
            probe = "/" + lit.replace("\\", "/").lower().strip("/") + "/"
            if any("/" + t + "/" in probe for t in outcome_guard.M1_OUTCOME_TREES):
                hits.append(f"{py.relative_to(ROOT).as_posix()}: {lit}")
    assert hits == []


def test_static_scan_detects_a_planted_literal() -> None:
    src = (
        'P = "data/interim/slam/exercises/en_es.jsonl.gz"\n'
        'Q = root / "data" / "processed" / "slam" / "events"\n'
    )
    lits = _path_like_literals(ast.parse(src))
    assert any("data/interim/slam/exercises" in x for x in lits)
    assert any("data/processed/slam/events" in x for x in lits)


# ------------------------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real_events() -> list[access.Event]:
    return list(access.iter_train_events())


@needs_events
def test_real_build_is_deterministic_and_matches_frozen_outputs(
    real_events: list[access.Event],
) -> None:
    b1 = pt.build(real_events)
    b2 = pt.build(real_events)
    assert b1.table_bytes == b2.table_bytes
    assert b1.manifest["semantic_fingerprint"] == b2.manifest["semantic_fingerprint"]
    assert len(b1.rows) == 535_638
    assert b1.train_cells == {"train": 420_950, "dev": 58_134, "test": 56_554}
    if HAVE_OUTPUTS:
        assert pt.read_bytes(pt.RESTRICTED_TABLE) == b1.table_bytes
        disk = json.loads(pt.MANIFEST.read_text(encoding="utf-8"))
        assert disk["semantic_fingerprint"] == b1.manifest["semantic_fingerprint"]
        assert pt.semantic_fingerprint(disk) == disk["semantic_fingerprint"]["value"]


@needs_outputs
def test_real_manifest_holds_no_student_identifier() -> None:
    text = pt.MANIFEST.read_text(encoding="utf-8")
    refs = {r.student_ref for r in pt.load_split_v1().records}
    groups = {r.group_key for r in pt.load_split_v1().records}
    tokens = set(re.findall(r"\b[0-9a-f]{32}\b", text))
    assert not tokens & (refs | groups)
    doc = json.loads(text)
    assert doc["status"] == "APPROVED_POLICY_B"
    assert doc["researcher_decision"]["sha256"] == pt.RESEARCHER_DECISION_SHA256
    assert doc["references"]["g1_manifest"]["semantic_fingerprint"] == pt.G1_SEMANTIC_FINGERPRINT


@needs_outputs
def test_real_migration_diff_and_rollback(real_events: list[access.Event]) -> None:
    sv = pt.load_split_v1()
    g1, _, _ = pt.load_g1()
    table = pt.parse_table(pt.read_bytes(pt.RESTRICTED_TABLE))
    diff = pt.migration_diff(
        events=real_events,
        sv=sv,
        g1=g1,
        after_rows=table,
        after_students=pt.recompute_assignment(sv.records),
    )
    assert diff["students"]["moved"] == 0
    assert diff["training_events"]["moved_project_split"] == 0
    assert diff["training_events"]["provider_label_changed"] == 0
    assert diff["conservation"]["train_matches_expected"] is True
    assert diff["conservation"]["total_matches_expected"] is True
    rb = pt.rollback_check(sv=sv, events=real_events, table_rows=table)
    assert rb["status"] == "PASS"
    assert rb["protocol_vs_split_v1_only_effective_assignment_differences"] == 0


@needs_events
def test_real_temporal_causality(real_events: list[access.Event]) -> None:
    t = pt.temporal(real_events)
    assert t["ok"] is True and t["students"] == 1815
