"""G5.2-R phase 3/4 (Agent D): redirect, write guard, before/after attribution, stale dispositions.

Synthetic: no store, no corpus file and no G5 artefact is opened or written.
"""

from __future__ import annotations

import csv
import inspect
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064.g5 import analyze, policy
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g51r import common as g51r
from buildarticle.data.c064.g52r import recompute as rc
from buildarticle.data.c064.g52r import stale

FIA, PNA = g51r.FIA, g51r.PNA
SCOPE: dict[str, Any] = {
    "co_subjects_on_revised_prompts": {"SLAM": ["nouns.x"], "STAPLE": ["verbs.y"]}
}


# ------------------------------------------------------------------------------------- redirect
def test_redirect_points_g5_writers_at_the_target_and_restores(tmp_path: Path) -> None:
    before = (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)
    with rc.redirect_g5_outputs(tmp_path / "s", tmp_path / "r") as rec:
        assert (tmp_path / "s", tmp_path / "r", tmp_path / "s") == (
            g5c.SANITIZED,
            g5c.RESTRICTED,
            analyze.S,
        )
        g5c.write_json(g5c.RESTRICTED / "review_pairs.json", [])
        g5c.write_csv(g5c.SANITIZED / "t.csv", [{"subject_id": "a"}])
    assert before == (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)
    assert rec["restored"] is True
    assert (tmp_path / "r/review_pairs.json").exists() and (tmp_path / "s/t.csv").exists()


def test_redirect_restores_on_exception(tmp_path: Path) -> None:
    before = (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)
    with pytest.raises(ValueError), rc.redirect_g5_outputs(tmp_path, tmp_path):
        raise ValueError("boom")
    assert before == (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)


def test_policy_args_match_policy_run_signature() -> None:
    params = list(inspect.signature(policy.run).parameters)
    assert params == ["d", "ex", "cov_rows", "summ", "reliability", "flags", "attr"]
    src = inspect.getsource(rc.Evidence.policy_args)
    assert "self.d, self.ex, self.cov, self.summ, self.reliability, self.flags, self.attr" in src


# ------------------------------------------------------------------------------------- write guard
def test_write_guard_blocks_protected_writes_and_allows_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prot = tmp_path / "protected"
    prot.mkdir()
    (prot / "keep.txt").write_text("x", encoding="utf-8")
    root = str(prot).replace("\\", "/").lower().rstrip("/") + "/"
    monkeypatch.setattr(rc, "protected_roots", lambda: (root,))
    with rc.write_guard() as st:
        with pytest.raises(PermissionError):
            (prot / "new.txt").write_text("y", encoding="utf-8")
        with pytest.raises(PermissionError):
            (prot / "sub").mkdir()
        assert (prot / "keep.txt").read_text(encoding="utf-8") == "x"
        (tmp_path / "free.txt").write_text("ok", encoding="utf-8")
        blocked = list(st["blocked"])
    assert not (prot / "new.txt").exists() and not (prot / "sub").exists()
    assert len(blocked) >= 2
    (prot / "after.txt").write_text("z", encoding="utf-8")  # disarmed outside the block


def test_tree_diff_separates_sqlite_sidecars() -> None:
    a = {"x.csv": "1", "s.sqlite": "2", "s.sqlite-shm": "3"}
    b = {"x.csv": "1", "s.sqlite": "2", "s.sqlite-shm": "4"}
    d = rc.tree_diff(a, b)
    assert d["unchanged"] and d["changed_sqlite_sidecars_informational"] == ["s.sqlite-shm"]
    d2 = rc.tree_diff(a, {**b, "x.csv": "9"})
    assert not d2["unchanged"] and d2["changed_files"] == ["x.csv"]


# ------------------------------------------------------------------------------------- attribution
@pytest.mark.parametrize(
    ("table", "key", "column", "subj", "pair", "expected"),
    [
        ("subject_coverage.csv", FIA, "slam_prompts", FIA, None, "DIRECT_REMEDIATED_SUBJECT"),
        ("subject_coverage.csv", PNA, "staple_prompts", PNA, None, "DIRECT_REMEDIATED_SUBJECT"),
        # PNA is the STAPLE defect: a SLAM-side change of PNA is not explained by the remediation
        ("subject_coverage.csv", PNA, "slam_prompts", PNA, None, "UNEXPLAINED"),
        ("subject_coverage.csv", "nouns.x", "slam_exclusive_prompts", "nouns.x", None, "CO_LABEL_ON_REVISED_PROMPT"),
        ("subject_coverage.csv", "nouns.x", "slam_prompts", "nouns.x", None, "UNEXPLAINED"),
        ("multilabel_attribution_risk.csv", "nouns.x", "risk", "nouns.x", None, "CO_LABEL_ON_REVISED_PROMPT"),
        ("cooccurrence_SLAM_prompt.csv", "SLAM_prompt|a|b", "joint", None, ("a", FIA), "PAIR_WITH_REMEDIATED_SUBJECT"),
        ("cooccurrence_SLAM_prompt.csv", "SLAM_prompt|a|b", "joint", None, ("a", "b"), "UNEXPLAINED"),
        ("cooccurrence_STAPLE_prompt.csv", "STAPLE_prompt|a|b", "phi", None, (PNA, "b"), "PAIR_WITH_REMEDIATED_SUBJECT"),
        ("subject_reliability.csv", FIA, "SLAM_reliability_flag", FIA, None,
         "RETROSPECTIVE_RELIABILITY_OF_REMEDIATED_SUBJECT"),
        ("subject_reliability.csv", "nouns.x", "SLAM_reliability_flag", "nouns.x", None, "UNEXPLAINED"),
        ("distribution_summary.json", "label_density_SLAM_prompt.mean", "label_density_SLAM_prompt.mean", None, None,
         "CORPUS_AGGREGATE_OF_REVISED_ANNOTATIONS"),
        ("passive_voice_investigation.json", "x", "x", None, None, "UNEXPLAINED"),
        ("sensitivity_analysis.csv", "25|2|2|10", "slam_event_coverage", None, None,
         "CORPUS_AGGREGATE_OF_REVISED_ANNOTATIONS"),
        ("sensitivity_analysis.csv", "25|2|2|10", "training_subjects_retained", None, None, "UNEXPLAINED"),
    ],
)  # fmt: skip
def test_attribution_classifier(
    table: str, key: str, column: str, subj: str | None, pair: tuple[str, str] | None, expected: str
) -> None:
    assert rc.attribute(table, key, column, subj, pair, SCOPE) == expected


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def test_compare_table_counts_and_attributes_changed_cells(tmp_path: Path) -> None:
    old = [
        {"subject_id": FIA, "slam_prompts": "590"},
        {"subject_id": "nouns.z", "slam_prompts": "10"},
    ]
    new = [
        {"subject_id": FIA, "slam_prompts": "597"},
        {"subject_id": "nouns.z", "slam_prompts": "11"},
    ]
    _write_csv(tmp_path / "a.csv", old)
    _write_csv(tmp_path / "b.csv", new)
    res = rc.compare_table("subject_coverage.csv", tmp_path / "a.csv", tmp_path / "b.csv", SCOPE)
    s = res["summary"]
    assert s["cells_compared"] == 4 and s["cells_changed"] == 2  # subject_id column included
    assert s["by_attribution"] == {"DIRECT_REMEDIATED_SUBJECT": 1, "UNEXPLAINED": 1}
    fia = next(c for c in res["cells"] if c["subject_id"] == FIA and c["metric"] == "slam_prompts")
    assert fia["delta"] == 7.0


def test_sensitivity_rows_are_keyed_by_thresholds() -> None:
    r = {
        "min_students": "25",
        "min_exposures_per_student": "2",
        "min_active_days": "3",
        "min_staple_exercises": "10",
    }
    assert rc._csv_key("sensitivity_analysis.csv", r) == ("25|2|3|10", None, None)


def test_flatten_tags_subjects_and_pairs() -> None:
    cells = rc.flatten(
        {
            "x": [{"subject_id": "s1", "v": 1}],
            "p": [{"subject_a": "a", "subject_b": "b", "phi": 0.5}],
        }
    )
    tags = {(path, s, pr) for path, s, pr, _ in cells}
    assert ("x[s1].v", "s1", None) in tags and ("p[a|b].phi", None, ("a", "b")) in tags


# ------------------------------------------------------------------------------------- stale register
def _row(art: str, status: str = "STALE", depends: str = "true") -> dict[str, str]:
    return {"artefact": art, "status": status, "depends_on_corrected_annotations": depends,
            "dependency": "d", "registered_by": "G5.1-R", "exists": "true", "g51r1_review": ""}  # fmt: skip


G5S = "data/processed/m1_1_c064_g5/sanitized/"


@pytest.mark.parametrize(
    ("art", "status", "expected"),
    [
        (G5S + "subject_coverage.csv", "STALE", "REGENERATED"),
        (G5S + "sensitivity_analysis.csv", "STALE", "REGENERATED"),
        (G5S + "longitudinal_meta.json", "VALID_HISTORICAL", "REGENERATED"),
        (G5S + "subject_reliability.csv", "STALE", "SUPERSEDED"),
        (G5S + "proposed_eligibility_scenarios.json", "STALE", "PENDING_PHASE5"),
        (G5S + "subject_decision_matrix.csv", "STALE", "PENDING_PHASE5"),
        (G5S + "figures", "STALE", "DEFERRED_WITH_JUSTIFICATION"),
        (
            "data/reports/m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip",
            "STALE",
            "HISTORICAL_ONLY",
        ),
        ("data/manifests/c064_g4_annotation_closure_manifest.json", "STALE", "HISTORICAL_ONLY"),
        (G5S + "sampling_manifest.json", "VALID_HISTORICAL", "HISTORICAL_ONLY"),
        ("data/processed/somewhere/unknown.csv", "STALE", "STILL_STALE"),
    ],
)
def test_stale_plan(art: str, status: str, expected: str) -> None:
    assert stale.plan_row(_row(art, status)).disposition == expected


def _deps(a1: str = "a1", part: str = "p") -> dict[str, Any]:
    return {
        "annotation_fingerprints": {
            "A1": {"record_fingerprint": a1, "subject_set_fingerprint": "s1"},
            "A2": {"record_fingerprint": "a2", "subject_set_fingerprint": "s2"},
        },
        "partition_protocol_fingerprint": part,
        "taxonomy": {"sha256": "t"},
    }


def test_dependency_mismatches() -> None:
    assert stale.dependency_mismatches(_deps(), _deps()) == []
    assert stale.dependency_mismatches(_deps(), _deps(a1="other")) == [
        "annotation_fingerprints.A1.record_fingerprint"
    ]
    assert stale.dependency_mismatches(_deps(), {}) == list(stale.DEPENDENCY_KEYS)


def test_pending_phase5_flips_only_with_file_and_matching_dependencies(tmp_path: Path) -> None:
    row = _row(G5S + "subject_decision_matrix.csv")
    plan = stale.plan_row(row)
    assert (
        plan.replacement
        == "data/processed/m1_1_c064_g52r/phase5/sanitized/subject_decision_matrix.csv"
    )
    # no phase-5 file yet
    r0 = stale.finalise(plan, row, _deps(), _deps(), None, root=tmp_path)
    assert r0["disposition"] == "PENDING_PHASE5" and r0["new_sha256"] is None
    target = tmp_path / plan.replacement
    target.parent.mkdir(parents=True)
    target.write_text("subject_id\n", encoding="utf-8")
    r1 = stale.finalise(plan, row, _deps(), _deps(), _deps(), root=tmp_path)
    assert r1["disposition"] == "REGENERATED" and r1["new_sha256"]
    r2 = stale.finalise(plan, row, _deps(), _deps(), _deps(part="old"), root=tmp_path)
    assert r2["disposition"] == "STILL_STALE"


def test_regenerated_requires_matching_phase3_dependencies(tmp_path: Path) -> None:
    row = _row(G5S + "subject_coverage.csv")
    plan = stale.plan_row(row)
    target = tmp_path / str(plan.replacement)
    target.parent.mkdir(parents=True)
    target.write_text("subject_id\n", encoding="utf-8")
    assert (
        stale.finalise(plan, row, _deps(), _deps(), None, root=tmp_path)["disposition"]
        == "REGENERATED"
    )
    assert (
        stale.finalise(plan, row, _deps(), _deps(a1="x"), None, root=tmp_path)["disposition"]
        == "STILL_STALE"
    )
    assert (
        stale.finalise(plan, row, _deps(), None, None, root=tmp_path)["disposition"]
        == "STILL_STALE"
    )
