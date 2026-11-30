import pytest
from scripts.lp_run import open_ledger

from buildarticle.longitudinal.contracts import BudgetExceeded
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger


def test_version_choice_is_shared_before_ledger_initialization(tmp_path):
    import concurrent.futures

    def claim(version):
        try:
            open_ledger(tmp_path, None, version)
            return version
        except ValueError:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ["lp1", "sqlite-v2"]))
    assert sum(value is not None for value in results) == 1


def test_runner_selects_one_persistent_ledger_and_fails_closed(tmp_path):
    ledger = open_ledger(tmp_path, None, "sqlite-v2")
    assert isinstance(ledger, SQLiteBudgetLedger)
    with pytest.raises(BudgetExceeded):
        ledger.reserve("QWEN", 0.01, key="no-budget")
    with pytest.raises(ValueError, match="mix"):
        open_ledger(tmp_path, None)


def test_runner_refuses_to_mix_existing_lp1(tmp_path):
    open_ledger(tmp_path, None)
    with pytest.raises(ValueError, match="mix"):
        open_ledger(tmp_path, None, "sqlite-v2")


def test_managed_mock_generation_resume_and_budget(tmp_path):
    import json
    import sqlite3

    from scripts.lp_run import main

    budget = tmp_path / "budget.json"
    budget.write_text(
        json.dumps({"caps_usd": {"SIMULATOR": 1.0}, "global_cap_usd": 1.0}), encoding="utf-8"
    )
    base = [
        "--run-dir",
        str(tmp_path / "run"),
        "--providers",
        "fake",
        "--ledger-version",
        "sqlite-v2",
        "--budget",
        str(budget),
        "--option",
        "attribution_version=target-only-v2",
    ]
    assert main([*base, "schedule", "--trajectories", "lp1-A-r1", "--seed", "5"]) == 0
    command = [
        *base,
        "generate",
        "--trajectory",
        "lp1-A-r1",
        "--simulator",
        "managed-mock",
        "--max-days",
        "1",
        "--no-seal",
    ]
    assert main(command) == 0
    assert main(command) == 0
    with sqlite3.connect(tmp_path / "run" / "ledger" / "budget-v2.sqlite3") as db:
        calls = db.execute(
            "SELECT COUNT(*) FROM events WHERE kind='simulator_transport_succeeded'"
        ).fetchone()[0]
        accepted = db.execute(
            "SELECT COUNT(*) FROM events WHERE kind='simulator_schema_accepted'"
        ).fetchone()[0]
    assert calls == accepted == 1


def test_sealed_mock_trajectory_replay_v2_runner(tmp_path):
    import json

    from scripts.lp_run import main

    from buildarticle.longitudinal.calendar_v2 import LessonTime
    from buildarticle.longitudinal.contracts import lesson_start_seconds
    from buildarticle.longitudinal.history import TrajectoryStore
    from buildarticle.longitudinal.trajectory_manifest_v2 import seal_trajectory

    budget = tmp_path / "budget.json"
    budget.write_text(
        json.dumps({"caps_usd": {"SIMULATOR": 1.0}, "global_cap_usd": 1.0}), encoding="utf-8"
    )
    run = tmp_path / "run"
    base = [
        "--run-dir",
        str(run),
        "--providers",
        "fake",
        "--ledger-version",
        "sqlite-v2",
        "--budget",
        str(budget),
        "--option",
        "attribution_version=target-only-v2",
    ]
    assert main([*base, "schedule", "--trajectories", "lp1-A-r1", "--seed", "5"]) == 0
    assert main([*base, "generate", "--trajectory", "lp1-A-r1", "--simulator", "managed-mock"]) == 0
    store = TrajectoryStore.open(run / "trajectories" / "lp1-A-r1")
    store.verify_seal()
    manifest = tmp_path / "trajectory-v2.json"
    digest = seal_trajectory(
        manifest,
        trajectory_id=store.trajectory_id,
        lessons=[
            LessonTime(day, day, lesson_start_seconds(day))
            for day in range(1, store.meta.n_days + 1)
        ],
        eligible_subjects=store.meta.eligible_subject_ids,
        events=store.events(),
        expected_lessons=store.meta.n_days,
        expected_events_per_lesson=8,
    )
    output = tmp_path / "replay"
    command = [
        *base,
        "replay-v2-mock",
        "--trajectory",
        "lp1-A-r1",
        "--lesson",
        "4",
        "--manifest",
        str(manifest),
        "--manifest-sha256",
        digest,
        "--destination",
        str(output),
        "--prior",
        "0.1",
        "--frequency-strength",
        "10",
    ]
    assert main(command) == 0
    assert (output / "manifest.json").exists()
    with pytest.raises(FileExistsError):
        main(command)
