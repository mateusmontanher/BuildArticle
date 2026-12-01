"""One synthetic 10-day FSE-0 route smoke, separate from experimental trajectories."""

import json
from dataclasses import asdict
from pathlib import Path

from buildarticle.fse import agenda, calendars
from buildarticle.fse.adapters.payload import build_payload
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy, JevReplyPolicy
from buildarticle.fse.adapters.requests import (
    build_deepseek_request,
    build_jev_request,
    fse_jev_route,
    load_deepseek_route,
)
from buildarticle.fse.context.measure import LessonRecord, Outcome, build_snapshot
from buildarticle.fse.ledger.authorization import load_authorization
from buildarticle.fse.ledger.ledger import FseBudgetLedger, load_budget_policy
from buildarticle.fse.replay.paid_ledger import ledger_backed_runner
from buildarticle.fse.replay.transport import LedgerBoundHttpsTransport
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary
from buildarticle.longitudinal.wiring import load_env_file

root = Path(__file__).resolve().parents[1]
base = Path(r"D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\route_smoke")
report = base / "window10_report.json"
if report.exists():
    raise SystemExit("existing report; refusing repeated smoke")
load_env_file(root / ".env")
auth = load_authorization(root / "configs/fse/budget_authorization_100day_v1.json")
ledger = FseBudgetLedger(
    base / "budget.sqlite3",
    policy=load_budget_policy(),
    authorization=auth,
    run_id="fse-100d-r2-v1",
)
bank = agenda.load_bank_and_check_hash()
subjects = tuple(bank.eligible_subjects())
draws = agenda.build_agenda(1, bank=bank).lessons
days = calendars.daily_elapsed_days()
lessons = []
for idx in range(90, 100):
    draw = draws[idx - 1]
    outcomes = tuple(
        Outcome(
            target_subject=s,
            y=i % 2,
            duration_s=22.5,
            secondary_tags=tuple(t for t in tags if t != s),
        )
        for i, ((s, _), tags) in enumerate(zip(draw.draws, draw.draw_tags, strict=True))
    )
    lessons.append(LessonRecord(lesson_index=idx, elapsed_day=days[idx - 1], outcomes=outcomes))
snapshot = build_snapshot(
    lessons, prediction_elapsed_day=100, prediction_lesson_index=100, subject_ids=subjects
)
payload = build_payload(snapshot, windowed=True)
glossary = dict(subject_glossary(subjects))
j = fse_jev_route()
d = load_deepseek_route(root / "configs/fse/providers_v1.json")
cases = [
    ("typesafe_jev", build_jev_request(j, payload, glossary), JevReplyPolicy(j.model, subjects)),
    (
        "openrouter_deepseek",
        build_deepseek_request(d, payload, glossary),
        DeepSeekReplyPolicy(d.expected_reply_model, d.expected_reply_provider, subjects),
    ),
]
transport = LedgerBoundHttpsTransport(ledger)
for _, req, _ in cases:
    transport.bind(req)
runner = ledger_backed_runner(
    store_path=base / "cache",
    transport=transport,
    ledger=ledger,
    authorization=auth,
    reservation_usd={"typesafe_jev": "0.003", "openrouter_deepseek": "0.25"},
)
results = {}
for name, req, policy in cases:
    try:
        result = runner.call(req, policy)
        results[name] = {
            "status": "OK",
            "request_key": result.request_key,
            "usage": None if result.usage is None else asdict(result.usage),
        }
    except Exception as e:
        results[name] = {"status": "FAILED", "error_class": type(e).__name__}
    record = ledger.lookup(req.request_key)
    results[name]["ledger_status"] = None if record is None else record.get("status")
    results[name]["http"] = transport.observations.get(req.request_key)
    print(name, results[name]["status"], results[name]["ledger_status"], flush=True)
report.write_text(
    json.dumps(
        {"scope": "synthetic 10-day FSE-0 smoke; no FSE-1", "lesson_count": 10, "results": results},
        indent=2,
    )
    + "\n",
    encoding="utf8",
)
