"""LP2 generation step with an append-only simulator attempt ledger (LP-R4 11.3).

    python scripts/lp2_gen_step.py --run-dir RUN --trajectories lp2-A-r1,lp2-D-r1 \
        --lp-run-args "<common lp_run.py arguments>"

For each trajectory this step (1) inspects a pending ``dNN_response.json`` written by an
``lp-student-simulator`` Haiku subagent, validates its schema, and either accepts it
(writing the ``dNN_attempts.json`` manifest that the target-only external simulator requires)
or rejects it (preserving the rejected file and recording the attempt, so the coordinator
re-dispatches); (2) runs ``lp_run.py generate`` to ingest the accepted lesson and emit the
next request; (3) records the dispatch of every new request before any subagent sees it.

Every attempt - accepted, rejected, superseded - stays in ``simulator_attempts/ledger.jsonl``.
Token usage and charge of subscription subagents are not reported: they are recorded as
``null`` (unknown), never as zero.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EXECUTOR = "claude-code-subagent:lp-student-simulator"
MODEL = "claude-haiku (Claude Code subagent model alias 'haiku'; exact snapshot not reported)"
PROVIDER = "anthropic-claude-code-subscription"
PYTHON = sys.executable


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ledger_path(run_dir: Path) -> Path:
    return run_dir / "simulator_attempts" / "ledger.jsonl"


def read_ledger(run_dir: Path) -> list[dict[str, Any]]:
    path = ledger_path(run_dir)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def append_ledger(run_dir: Path, row: dict[str, Any]) -> None:
    path = ledger_path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def validate_response(text: str, request: dict[str, Any]) -> str | None:
    """Mirror of ExternalFileSimulator.parse_response_text; returns a reason or None."""
    if text.startswith("ï»¿"):
        return "byte-order mark"
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        return f"not JSON: {exc.msg}"
    if not isinstance(doc, dict) or set(doc) != {"responses"}:
        return "top level must be exactly {'responses': [...]}"
    rows = doc["responses"]
    expected = request["expected"]
    if not isinstance(rows, list) or len(rows) != len(expected):
        return f"expected exactly {len(expected)} responses"
    for want, row in zip(expected, rows, strict=True):
        if not isinstance(row, dict) or set(row) != {"position", "exercise_id", "response_text"}:
            return "entry keys"
        if row["position"] != want["position"] or row["exercise_id"] != want["exercise_id"]:
            return f"position/exercise mismatch at {want['position']}"
        resp = row["response_text"]
        if not isinstance(resp, str) or not resp.strip():
            return f"empty response at {want['position']}"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in resp):
            return f"control character at {want['position']}"
    return None


def attempts_for(rows: list[dict[str, Any]], tid: str, day: int) -> list[dict[str, Any]]:
    return [r for r in rows if r["trajectory_id"] == tid and r["day"] == day]


def write_manifest(
    sim_dir: Path, day: int, request_sha: str, attempts: list[dict[str, Any]]
) -> None:
    rows = []
    for n, a in enumerate(attempts, 1):
        rows.append(
            {
                "number": n,
                "provider": PROVIDER,
                "model": MODEL,
                "request_id": a["attempt_id"],
                "started_at": a["dispatched_at"],
                "status": a["status"],
                "response_sha256": a.get("response_sha256"),
                "input_tokens": None,
                "output_tokens": None,
                "cost_usd": None,
            }
        )
    doc = {
        "version": "lp-simulator-attempts-v2",
        "request_sha256": request_sha,
        "complete": True,
        "attempts": rows,
    }
    (sim_dir / f"d{day:02d}_attempts.json").write_text(
        json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8"
    )


def process_response(run_dir: Path, tid: str) -> str:
    """Accept or reject a pending response; returns a status word."""
    sim_dir = run_dir / "simulator" / tid
    if not sim_dir.exists():
        return "NO_SIMULATOR_DIR"
    rows = read_ledger(run_dir)
    pending = [
        r
        for r in rows
        if r["trajectory_id"] == tid and r["event"] == "dispatched" and r.get("closed") is None
    ]
    open_dispatch = {}
    for r in rows:
        if r["trajectory_id"] != tid:
            continue
        key = (r["day"], r["attempt"])
        if r["event"] == "dispatched":
            open_dispatch[key] = r
        elif r["event"] in ("response_accepted", "response_rejected", "superseded"):
            open_dispatch.pop(key, None)
    if not open_dispatch:
        return "NOTHING_PENDING"
    (day, attempt), disp = max(open_dispatch.items())
    del pending
    request_file = sim_dir / f"d{day:02d}_request.json"
    response_file = sim_dir / f"d{day:02d}_response.json"
    if not response_file.exists():
        return f"WAITING d{day:02d} attempt {attempt}"
    request = json.loads(request_file.read_text("utf-8"))
    raw = response_file.read_bytes()
    try:
        text = raw.decode("utf-8")
        reason = validate_response(text, request)
    except UnicodeDecodeError:
        reason = "not UTF-8"
    base = {
        "trajectory_id": tid,
        "day": day,
        "attempt": attempt,
        "attempt_id": disp["attempt_id"],
        "request_core_sha256": request["request_core_sha256"],
        "response_sha256": _sha(raw),
        "at": _now(),
    }
    if reason is not None:
        kept = sim_dir / f"d{day:02d}_response.rejected{attempt}.json"
        response_file.rename(kept)
        append_ledger(
            run_dir,
            base
            | {
                "event": "response_rejected",
                "status": "schema_error",
                "detail": reason,
                "preserved_as": kept.name,
            },
        )
        return f"REJECTED d{day:02d} attempt {attempt}: {reason}"
    append_ledger(run_dir, base | {"event": "response_accepted", "status": "accepted"})
    history = attempts_for(read_ledger(run_dir), tid, day)
    dispatched = {r["attempt"]: r for r in history if r["event"] == "dispatched"}
    closed = {
        r["attempt"]: r for r in history if r["event"] in ("response_accepted", "response_rejected")
    }
    manifest_rows = []
    for n in sorted(dispatched):
        c = closed.get(n)
        manifest_rows.append(
            {
                "attempt_id": dispatched[n]["attempt_id"],
                "dispatched_at": dispatched[n]["at"],
                "status": c["status"] if c else "transport_error",
                "response_sha256": c["response_sha256"] if c else None,
            }
        )
    write_manifest(sim_dir, day, request["request_core_sha256"], manifest_rows)
    return f"ACCEPTED d{day:02d} attempt {attempt}"


def run_generate(run_dir: Path, tid: str, lp_run_args: list[str]) -> dict[str, Any]:
    cmd = [
        PYTHON,
        "scripts/lp_run.py",
        "--run-dir",
        str(run_dir),
        *lp_run_args,
        "generate",
        "--trajectory",
        tid,
        "--simulator",
        "external",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)
    if proc.returncode not in (0, 3):
        raise SystemExit(f"{tid}: generate failed ({proc.returncode}):\n{proc.stderr[-3000:]}")
    status: dict[str, Any] = json.loads(proc.stdout)
    return status


def record_dispatch(run_dir: Path, tid: str, day: int) -> str:
    sim_dir = run_dir / "simulator" / tid
    request_file = sim_dir / f"d{day:02d}_request.json"
    request = json.loads(request_file.read_text("utf-8"))
    rows = attempts_for(read_ledger(run_dir), tid, day)
    attempts = [r["attempt"] for r in rows if r["event"] == "dispatched"]
    open_attempts = {r["attempt"] for r in rows if r["event"] == "dispatched"} - {
        r["attempt"] for r in rows if r["event"] in ("response_accepted", "response_rejected")
    }
    if open_attempts:
        return f"{request_file} (attempt {max(open_attempts)} already dispatched)"
    attempt = max(attempts, default=0) + 1
    append_ledger(
        run_dir,
        {
            "event": "dispatched",
            "trajectory_id": tid,
            "day": day,
            "attempt": attempt,
            "attempt_id": f"{tid}/d{day:02d}/a{attempt}",
            "executor": EXECUTOR,
            "model": MODEL,
            "route": "Claude Code Agent tool, subagent_type lp-student-simulator",
            "request_core_sha256": request["request_core_sha256"],
            "request_file_sha256": _sha(request_file.read_bytes()),
            "steering_mode": request.get("steering_mode"),
            "input_tokens": None,
            "output_tokens": None,
            "cost_usd": None,
            "usage_note": "subscription subagent; usage not reported (UNKNOWN, not zero)",
            "at": _now(),
        },
    )
    return str(request_file)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--trajectories", required=True)
    ap.add_argument("--lp-run-args", required=True)
    ap.add_argument(
        "--reported-usage",
        default="",
        help="tid=subagent_tokens:duration_ms,... as reported by the Claude Code harness",
    )
    args = ap.parse_args()
    lp_args = shlex.split(args.lp_run_args, posix=True)
    reported = {}
    for item in [x for x in args.reported_usage.split(",") if x]:
        tid_, _, val = item.partition("=")
        tokens, _, ms = val.partition(":")
        reported[tid_] = {"subagent_tokens_total": int(tokens), "duration_ms": int(ms)}
    out = {}
    for tid in [t for t in args.trajectories.split(",") if t]:
        if tid in reported:
            rows = read_ledger(args.run_dir)
            open_d = [
                r
                for r in rows
                if r["trajectory_id"] == tid
                and r["event"] == "dispatched"
                and not any(
                    x["trajectory_id"] == tid
                    and x["day"] == r["day"]
                    and x["attempt"] == r["attempt"]
                    and x["event"] in ("response_accepted", "response_rejected")
                    for x in rows
                )
            ]
            if open_d:
                d = open_d[-1]
                append_ledger(
                    args.run_dir,
                    {
                        "event": "harness_usage",
                        "trajectory_id": tid,
                        "day": d["day"],
                        "attempt": d["attempt"],
                        "attempt_id": d["attempt_id"],
                        **reported[tid],
                        "note": (
                            "Claude Code harness subagent total tokens (input/output split and "
                            "charge not reported)"
                        ),
                        "at": _now(),
                    },
                )
        processed = process_response(args.run_dir, tid)
        if processed.startswith(("REJECTED", "WAITING")):
            out[tid] = {"response": processed, "dispatch": None}
            if processed.startswith("REJECTED"):
                day = int(processed.split()[1][1:])
                out[tid]["dispatch"] = record_dispatch(args.run_dir, tid, day)
            continue
        status = run_generate(args.run_dir, tid, lp_args)
        entry: dict[str, Any] = {
            "response": processed,
            "status": status["status"],
            "completed_days": status["completed_days"],
        }
        if status["status"] == "NEEDS_EXTERNAL":
            entry["dispatch"] = record_dispatch(args.run_dir, tid, int(status["pending_day"]))
        if status.get("seal_id"):
            entry["seal_id"] = status["seal_id"]
        out[tid] = entry
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
