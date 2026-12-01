"""Tests for active 100-day prospective design and generation boundary."""

import json
from pathlib import Path

import pytest

from buildarticle.fse import contracts as c
from buildarticle.fse.generation.t1_bridge import elapsed_days, init_trajectory_from_t1


def test_active_design_agendas_and_calendar_are_paired_and_bounded() -> None:
    design = json.loads(Path("configs/fse/design_100day_v1.json").read_text(encoding="utf8"))
    assert design["status"] == "PROPOSED_NOT_FROZEN"
    assert design["cells"] == ["A1", "A2", "D1", "D2"]
    assert design["replicas"] == [1, 2]
    assert design["totals"] == {"trajectories": 8, "lessons": 594, "outcomes": 4752}
    assert {
        r: design["replica_schedules"][str(r)]["schedules"]["irregular"]["n_lessons"]
        for r in (1, 2)
    } == {1: 45, 2: 52}
    for r in (1, 2):
        schedules = design["replica_schedules"][str(r)]["schedules"]
        for name in ("daily", "irregular"):
            schedule = schedules[name]
            assert schedule["days"] == elapsed_days(name, r)
            assert max(schedule["days"]) <= 100
            assert schedule["n_outcomes"] == 8 * schedule["n_lessons"]
        for daily, irregular in zip(
            schedules["daily"]["lessons"], schedules["irregular"]["lessons"], strict=False
        ):
            assert daily["subjects"] == irregular["subjects"]
            assert daily["slots"] == irregular["slots"]
        for key in ("daily", "irregular"):
            assert all(
                len(set(x["exercise_id"] for x in lesson["slots"])) == 8
                for lesson in schedules[key]["lessons"]
            )
    body = {k: v for k, v in design.items() if k != "design_sha256"}
    assert c.sha256_of_json(body) == design["design_sha256"]


def test_retired_profile_and_replica_are_rejected_before_file_access(tmp_path: Path) -> None:
    for profile, replica in [("E", 1), ("A", 3)]:
        with pytest.raises(ValueError, match="outside the active"):
            init_trajectory_from_t1(
                tmp_path,
                profile_key=profile,
                calendar="daily",
                replica=replica,
                bank_dir=tmp_path / "absent",
                bank_fingerprint="none",
            )
