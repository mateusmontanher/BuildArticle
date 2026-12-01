"""One synthetic FSE-0 route smoke per provider, ledger-reserved; no FSE trajectories."""

import json
from dataclasses import asdict
from pathlib import Path

from buildarticle.fse.adapters.payload import build_payload
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy, JevReplyPolicy
from buildarticle.fse.adapters.requests import (
    build_deepseek_request,
    build_jev_request,
    fse_jev_route,
    load_deepseek_route,
)
from buildarticle.fse.agenda import load_bank_and_check_hash
from buildarticle.fse.ledger.authorization import load_authorization
from buildarticle.fse.ledger.ledger import FseBudgetLedger, load_budget_policy
from buildarticle.fse.replay.paid_ledger import ledger_backed_runner
from buildarticle.fse.replay.transport import LedgerBoundHttpsTransport
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary
from buildarticle.longitudinal.contracts import HistorySnapshot
from buildarticle.longitudinal.wiring import load_env_file

root = Path(__file__).resolve().parents[1]
out = Path(r"D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\route_smoke")
out.mkdir(parents=True, exist_ok=True)
if (out / "report.json").exists():
    raise SystemExit("smoke report already exists; refusing to overwrite evidence or repeat calls")
load_env_file(root / ".env")
auth = load_authorization(root / "configs/fse/budget_authorization_100day_v1.json")
ledger = FseBudgetLedger(
    out / "budget.sqlite3", policy=load_budget_policy(), authorization=auth, run_id="fse-100d-r2-v1"
)
subjects = tuple(load_bank_and_check_hash().eligible_subjects())
snap = HistorySnapshot(
    trajectory_id="synthetic-smoke",
    as_of_day=1,
    prediction_t_seconds=32400,
    eligible_subject_ids=subjects,
    events=(),
)
payload = build_payload(snap)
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
    store_path=out / "cache",
    transport=transport,
    ledger=ledger,
    authorization=auth,
    reservation_usd={"typesafe_jev": "2.00", "openrouter_deepseek": "2.00"},
)
results = {}
for name, request, policy in cases:
    try:
        result = runner.call(request, policy)
        results[name] = {
            "status": "OK",
            "cached": result.from_cache,
            "request_key": result.request_key,
            "usage": None if result.usage is None else asdict(result.usage),
        }
    except Exception as e:
        results[name] = {"status": "FAILED", "error_class": type(e).__name__}
    record = ledger.lookup(request.request_key)
    results[name]["ledger_status"] = None if record is None else record.get("status")
    results[name]["http"] = transport.observations.get(request.request_key)
    print(name, results[name]["status"], "ledger", results[name]["ledger_status"], flush=True)
(out / "report.json").write_text(
    json.dumps(
        {"scope": "synthetic FSE-0; one request per route, no FSE-1", "results": results}, indent=2
    )
    + "\n",
    encoding="utf8",
)
