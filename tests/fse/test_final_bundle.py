"""Offline tests of the final FSE audit bundle builder (synthetic roots only)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fse_final_bundle.py"
spec = importlib.util.spec_from_file_location("fse_final_bundle", SCRIPT)
assert spec and spec.loader
fb = importlib.util.module_from_spec(spec)
sys.modules["fse_final_bundle"] = fb  # dataclasses resolve annotations via sys.modules
spec.loader.exec_module(fb)

KEY = "0" * 64
BODY = "1" * 64
REPLY = "2" * 64


def put(root: Path, name: str, content: str | bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def make_ledger(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, detail TEXT)")
    con.execute("CREATE TABLE reservations (request_key TEXT PRIMARY KEY, status TEXT NOT NULL)")
    con.executemany("INSERT INTO events VALUES (?, ?, ?)", [(1, "open", None), (2, "settle", "{}")])
    con.execute("INSERT INTO reservations VALUES (?, 'SETTLED')", (KEY,))
    con.commit()
    con.close()


def synthetic(tmp_path: Path, *, with_fse3: bool = True) -> object:
    repo, handoff, fse_root = (
        tmp_path / "repo",
        tmp_path / "fse" / "handoff" / "h",
        tmp_path / "fse",
    )
    gen = "fse1/trajectories/generation/A1-R1"
    put(handoff, f"{gen}/spec.json", "{}")
    put(handoff, f"{gen}/seal.json", "{}")
    put(handoff, f"{gen}/attempts.jsonl", "{}\n")
    put(handoff, f"{gen}/lessons/d001.json", '{"elapsed_day": 1}')
    put(handoff, f"{gen}/requests/d001_request.json", '{"prompt": "hola"}')
    put(handoff, f"{gen}/responses/d001_response.json", '{"answers": []}')
    put(handoff, "fse1/trajectories/private/A1-R1/state_d000.json", "{}")
    put(handoff, "fse1/trajectories/private/A1-R1/state_d001.json", "{}")
    put(handoff, "fse1/reports/orchestrator_rounds.log", "round 1\n")
    put(handoff, "HANDOFF_FSE1.json", "{}")
    prediction = {"body": {"paid_requests": {"DEEPSEEK_PROB": {"request_key": KEY}}}}
    put(handoff, "fse2/predictions/A1-R1/L001.json", json.dumps(prediction))
    put(handoff, "fse2/predictions/commit_index.jsonl", "{}\n")
    put(handoff, "fse2/evaluations/A1-R1/L001.json", "{}")
    put(handoff, "fse2/tables/predictions_long.csv", "a,b\n1,2\n")
    call = {"request_key": KEY, "body_sha256": BODY, "reply_sha256": REPLY}
    put(handoff, f"fse2/cache/calls/{KEY}.json", json.dumps(call))
    put(handoff, f"fse2/cache/requests/{BODY}.bin", b'{"messages": []}')
    put(handoff, f"fse2/cache/replies/{REPLY}.bin", b'{"choices": []}')
    put(handoff, "fse2/logs/run.out", "ok\n")
    put(handoff, "fse2/.fse_replay_driver.lock", "pid")
    make_ledger(handoff / "fse2/retry_ledgers/pass1.sqlite3")
    make_ledger(handoff / "manifest/route_smoke/budget.sqlite3")
    put(handoff, "manifest/route_smoke/budget.sqlite3-journal", b"\0" * 16)
    put(handoff, "manifest/FSE0_FREEZE.json", "{}")
    put(handoff, "fse3_smoke_partial/x.json", "{}")
    if with_fse3:
        put(handoff, "fse3/metrics.json", '{"auc": 0.5}')
    put(repo, "docs/fse/STATUS.md", "status\n")
    put(repo, "docs/fse/reviews/R1.md", "review\n")
    put(repo, "docs/fse/execution_reports/S.md", "report\n")
    put(repo, "docs/fse/final/README.md", "# readme\n")
    put(repo, "docs/fse/final/DATA_DICTIONARY.md", "# dd\n")
    put(repo, "docs/fse/final/REPRODUCTION_GUIDE.md", "# rg\n")
    put(repo, "docs/fse/final/FINAL_SCIENTIFIC_REPORT.md", "# report\n")
    put(repo, "src/buildarticle/__init__.py", "")
    put(repo, "src/buildarticle/fse/__init__.py", "from buildarticle.data.c2 import engine\n")
    put(repo, "src/buildarticle/data/__init__.py", "")
    put(repo, "src/buildarticle/data/c2/__init__.py", "")
    put(repo, "src/buildarticle/data/c2/engine.py", "x = 1\n")
    put(repo, "src/buildarticle/fse/__pycache__/m.cpython-312.pyc", b"\0")
    put(repo, "scripts/fse_run.py", "print(1)\n")
    put(repo, "configs/fse/.env", "X=1\n")
    put(repo, "pyproject.toml", "[project]\n")
    put(repo, "runs/p-m2m3-final-v1/model.json", "{}")
    put(repo, "docs/longitudinal/LP1.md", "lp1\n")
    put(repo, "data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip", b"PK-lp1")
    put(
        repo,
        "data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip.sha256",
        hashlib.sha256(b"PK-lp1").hexdigest()
        + "  LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip\n",
    )
    put(fse_root, "FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip", b"PK-partial")
    return fb.Sources(repo=repo, handoff=handoff, fse_root=fse_root)


def names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def test_build_then_verify_and_layout(tmp_path: Path) -> None:
    sources = synthetic(tmp_path)
    report = fb.build(sources, tmp_path / "out")
    archive = tmp_path / "out" / fb.ARCHIVE_NAME
    assert fb.verify(archive)["warnings"] == []
    members = names(archive)
    for doc in fb.REQUIRED_ROOT:
        assert doc in members
    expected = {
        "raw/fse1/trajectories/generation/A1-R1/lessons/d001.json",
        "raw/fse1/trajectories/private/A1-R1/state_d001.json",
        "raw/fse1/HANDOFF_FSE1.json",
        "raw/fse2/ledgers/pass1.sqlite3",
        "raw/fse2/ledgers/pass1/events.csv",
        "raw/fse2/ledgers/budget/reservations.csv",
        "raw/fse2/ledgers/budget.sqlite3",
        "manifest/FSE0_FREEZE.json",
        "processed/fse3/metrics.json",
        "audits/R1.md",
        "docs/STATUS.md",
        "code/GIT_PROVENANCE.json",
        "code/src/buildarticle/data/c2/engine.py",  # transitive import dependency
        "code/runs/p-m2m3-final-v1/model.json",
        "historical/EXTERNAL_REFERENCES.json",
        "historical/sidecars/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip.sha256",
    }
    assert expected <= members
    assert not any("budget.sqlite3-journal" in m for m in members)
    # D-40 / Audit E O1: the superseded smoke run is kept only under its labelled prefix
    smoke = [m for m in members if "fse3_smoke_partial" in m]
    assert all(m.startswith("processed/fse3_smoke_partial_superseded/") for m in smoke)
    assert not any(m.endswith((".lock", ".env", ".pyc")) for m in members)
    # only small SLAM/P evidence zips are embedded (Audit E R4); large bundles are referenced
    assert all(m.startswith("historical/slam_p/") for m in members if m.endswith(".zip"))
    assert "manifest/route_smoke/budget.sqlite3" not in members  # relocated, not duplicated
    with zipfile.ZipFile(archive) as zf:
        index = json.loads(zf.read(fb.INDEX_NAME))
        events = zf.read("raw/fse2/ledgers/pass1/events.csv").decode()
        refs = json.loads(zf.read("historical/EXTERNAL_REFERENCES.json"))["references"]
        assert all(info.date_time == fb.FIXED_TIME for info in zf.infolist())
    assert events.splitlines() == ["id,kind,detail", "1,open,", "2,settle,{}"]
    reasons = {e["source"]: e["reason"] for e in index["exclusions"]}
    assert "processed/fse3_smoke_partial_superseded/x.json" in members
    assert "lock" in reasons["handoff:fse2/.fse_replay_driver.lock"]
    assert "environment" in reasons["repo:configs/fse/.env"]
    lesson = index["relation_groups"]["lesson/A1-R1/L001"]
    assert lesson["prediction_commit"] == "raw/fse2/predictions/A1-R1/L001.json"
    assert lesson["simulator_response"].endswith("d001_response.json")
    call = index["relation_groups"][lesson["paid_calls"]["DEEPSEEK_PROB"]]
    assert call["reply_body"] == f"raw/fse2/cache/replies/{REPLY}.bin"
    partial = next(r for r in refs if r["name"] == "FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip")
    assert (
        partial["sha256"] == hashlib.sha256(b"PK-partial").hexdigest() and not partial["embedded"]
    )
    assert next(r for r in refs if r["name"].startswith("LONGITUDINAL"))["sidecar_matches"] is True
    side = (tmp_path / "out" / (fb.ARCHIVE_NAME + ".sha256")).read_text().split()
    assert side[0] == hashlib.sha256(archive.read_bytes()).hexdigest() == report["zip_sha256"]
    built = json.loads((tmp_path / "out" / fb.REPORT_NAME).read_text())
    assert built["member_count"] == len(members) and built["exclusions"]


def test_sums_exclude_itself_and_index_is_bijective(tmp_path: Path) -> None:
    fb.build(synthetic(tmp_path), tmp_path / "out")
    with zipfile.ZipFile(tmp_path / "out" / fb.ARCHIVE_NAME) as zf:
        members = set(zf.namelist())
        sums = [line.split("  ", 1)[1] for line in zf.read(fb.SUMS_NAME).decode().splitlines()]
        index = json.loads(zf.read(fb.INDEX_NAME))
    assert fb.SUMS_NAME not in sums and set(sums) == members - {fb.SUMS_NAME}
    listed = [m["path"] for m in index["members"]]
    assert len(listed) == len(set(listed)) and set(listed) == members
    assert {m["category"] for m in index["members"]} <= {
        "raw",
        "processed",
        "operational",
        "documentation",
        "audit",
        "historical",
        "code",
    }


def test_deterministic(tmp_path: Path) -> None:
    sources = synthetic(tmp_path)
    fb.build(sources, tmp_path / "a")
    fb.build(sources, tmp_path / "b")
    a = (tmp_path / "a" / fb.ARCHIVE_NAME).read_bytes()
    b = (tmp_path / "b" / fb.ARCHIVE_NAME).read_bytes()
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()


def test_tampered_member_fails_verify(tmp_path: Path) -> None:
    fb.build(synthetic(tmp_path), tmp_path / "out")
    original = tmp_path / "out" / fb.ARCHIVE_NAME
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(tampered, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "processed/fse3/metrics.json":
                data = b'{"auc": 0.99}'
            dst.writestr(info, data)
    with pytest.raises(fb.BundleError, match="hash mismatch"):
        fb.verify(tampered)
    # A matching sidecar for the tampered ZIP does not help: members are re-hashed.
    (tmp_path / "tampered.zip.sha256").write_text(
        hashlib.sha256(tampered.read_bytes()).hexdigest() + "  tampered.zip\n"
    )
    with pytest.raises(fb.BundleError, match="member hash mismatch"):
        fb.verify(tampered)


def test_planted_key_blocks_build(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sources = synthetic(tmp_path)
    fake = "sk-" + "or-v1-" + "abcdef0123456789" * 4  # built at runtime: no literal key in source
    put(sources.handoff, "fse2/cache/requests/" + "3" * 64 + ".bin", f'{{"h": "{fake}"}}')
    with pytest.raises(fb.SecretFoundError) as caught:
        fb.build(sources, tmp_path / "out")
    assert caught.value.hits[0][0] == "raw/fse2/cache/requests/" + "3" * 64 + ".bin"
    assert fake not in str(caught.value)
    assert not (tmp_path / "out" / fb.ARCHIVE_NAME).exists()
    code = fb.main(
        [
            "build",
            "--out-dir",
            str(tmp_path / "out2"),
            "--repo",
            str(sources.repo),
            "--handoff",
            str(sources.handoff),
            "--fse-root",
            str(sources.fse_root),
        ]
    )
    err = capsys.readouterr().err
    assert code == 3 and fake not in err and "3" * 64 in err


def test_missing_fse3_and_final_docs(tmp_path: Path) -> None:
    sources = synthetic(tmp_path, with_fse3=False)
    with pytest.raises(fb.BundleError, match="fse3"):
        fb.build(sources, tmp_path / "out")
    report = fb.build(sources, tmp_path / "out", allow_missing=["fse3"])
    assert report["allowed_missing"] == ["fse3"]
    (sources.repo / "docs/fse/final/README.md").unlink()
    with pytest.raises(fb.BundleError, match="README.md"):
        fb.build(sources, tmp_path / "out2", allow_missing=["fse3"])
    fb.build(sources, tmp_path / "out3", allow_missing=["fse3"], placeholders=True)
    result = fb.verify(tmp_path / "out3" / fb.ARCHIVE_NAME)
    assert any("placeholder" in w for w in result["warnings"])
    with zipfile.ZipFile(tmp_path / "out3" / fb.ARCHIVE_NAME) as zf:
        assert b"PLACEHOLDER" in zf.read("README.md")


def test_refuses_overwrite_and_dry_run_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sources = synthetic(tmp_path)
    fb.build(sources, tmp_path / "out")
    with pytest.raises(fb.BundleError, match="overwrite"):
        fb.build(sources, tmp_path / "out")
    dry = tmp_path / "dry"
    code = fb.main(
        [
            "build",
            "--dry-run",
            "--out-dir",
            str(dry),
            "--repo",
            str(sources.repo),
            "--handoff",
            str(sources.handoff),
            "--fse-root",
            str(sources.fse_root),
        ]
    )
    assert code == 0 and not dry.exists()
    assert "TOTAL" in capsys.readouterr().out


def test_concurrent_writer_blocks_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources = synthetic(tmp_path)
    real = fb.plan_bundle

    def plan_then_write(*args: object, **kwargs: object) -> object:
        plan = real(*args, **kwargs)
        put(sources.handoff, "fse2/predictions/A1-R1/L002.json", "{}")  # driver still running
        return plan

    monkeypatch.setattr(fb, "plan_bundle", plan_then_write)
    with pytest.raises(fb.BundleError, match="changed during assembly"):
        fb.build(sources, tmp_path / "out")
