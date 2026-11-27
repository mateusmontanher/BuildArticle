"""Run a bounded batch from the frozen GPT audit roster."""

import argparse
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

from g6_phase2_codex_calibration import MODEL, Codex
from g6_phase2_g63_adjudication import (
    ADJ,
    DB,
    ROOT,
    R,
    _check1,
    _check2,
    _outputs,
    _stage1,
    _stage2,
)
from g6_phase2_protocol_v3_4 import canonical_fp

from buildarticle.data.c064.g6.contract import assert_minimized

APPROVED = "b8bd6d65c522a4e2300b1e006db88e08c7a058aff7fdfeb142be62c9dbdad961"


def read(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def validate(answer: dict[str, Any], stage: int, payload: dict[str, Any]) -> bool:
    if not isinstance(answer, dict) or not isinstance(answer.get("note"), str):
        return False
    if len(answer["note"]) > 200:
        return False
    subjects = [item["subject_id"] for item in payload["candidate_subjects"]]
    if stage == 2:
        return not _check2(answer, subjects)
    if _check1(answer, subjects):
        return False
    positions = {token["i"] for token in payload["reference_tokens"]}
    return type(answer.get("escalate")) is bool and all(
        isinstance(item.get("positions"), list)
        and all(type(p) is int and p in positions for p in item["positions"])
        for item in answer["subjects"]
    )


def stage(
    client: Codex,
    db: sqlite3.Connection,
    uid: str,
    effort: str,
    number: int,
    payload: dict[str, Any],
    prompt: str,
    continuation: tuple[str, str] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    key = (APPROVED, uid, effort, number)
    rows = db.execute(
        "SELECT attempt, answer FROM attempts WHERE protocol=? AND unit=? AND effort=? "
        "AND stage=? ORDER BY attempt",
        key,
    ).fetchall()
    for _, answer in rows:
        if answer is not None:
            return json.loads(answer), None
    for attempt in range(len(rows) + 1, 3):
        client.limits()
        thread, message = continuation or (client.start(), prompt)
        continuation = None
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,NULL,NULL)", (*key, attempt, MODEL))
        db.commit()
        try:
            answer, usage = client.turn(thread, message, effort)
            valid = validate(answer, number, payload)
        except (ValueError, TypeError, KeyError, AttributeError):
            valid = False
        if valid:
            db.execute(
                "UPDATE attempts SET answer=?, usage=? WHERE protocol=? AND unit=? "
                "AND effort=? AND stage=? AND attempt=?",
                (json.dumps(answer), json.dumps(usage), *key, attempt),
            )
            db.commit()
            return answer, thread
        # A malformed reply must not influence the next attempt.
    return None, None


def adjudicate(
    client: Codex,
    db: sqlite3.Connection,
    uid: str,
    initial_effort: str,
    payload: dict[str, Any],
    arm_a: dict[str, Any],
    arm_b: dict[str, Any],
) -> str:
    prompt = _stage1(payload)
    for effort in ("low", "medium") if initial_effort == "low" else ("medium",):
        first, thread = stage(client, db, uid, effort, 1, payload, prompt)
        if first is None:
            return "quarantined"
        if effort == "low" and first["escalate"]:
            continue
        ratings = _stage2(arm_a, arm_b)
        # Restore only the approved evidence and frozen judgment if the session closed.
        second_prompt = (
            f"{prompt}\nFrozen independent assessment:\n{json.dumps(first, ensure_ascii=False)}"
            f"\n{ratings}"
        )
        continuation = (thread, ratings) if thread else None
        second, _ = stage(client, db, uid, effort, 2, payload, second_prompt, continuation)
        return "done" if second is not None else "quarantined"
    raise RuntimeError("Unexpected effort state")


def run(
    client: Codex,
    db: sqlite3.Connection,
    roster: list[tuple[str, str, str, str]],
    history: dict[str, tuple[str, str]],
    haiku: dict[str, Any],
    jev: dict[str, Any],
    count: int,
) -> None:
    client.verify_account()
    client.start()
    allowed, used, resets = client.quota()
    print(json.dumps({"used_percent": used, "resets_at": resets}), flush=True)
    if not allowed or max(used) >= 73:
        return
    # Calibration observed about 1.25 short-window points/unit. Leave additional headroom.
    count = min(count, (73 - used[0]) * 2 // 3, (73 - used[1]) * 2 // 3)
    for uid, segment, _, effort in roster:
        if count <= 0 or max(client.limits()) >= 73:
            break
        if db.execute(
            "SELECT 1 FROM outcomes WHERE protocol=? AND unit=?", (APPROVED, uid)
        ).fetchone():
            continue
        fp, a_is = history[uid]
        payload = read(R / "payloads" / f"{fp}.json")
        assert_minimized(payload)
        arms = (haiku, jev) if a_is == "haiku" else (jev, haiku)
        status = adjudicate(client, db, uid, effort, payload, arms[0][fp], arms[1][fp])
        db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?)", (APPROVED, uid, segment, a_is, status))
        db.commit()
        count -= 1
        print(
            json.dumps({"segment": segment, "status": status, "used_percent": client.limits()}),
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, choices=range(1, 26), default=20)
    args = parser.parse_args()
    doc = read(ROOT / "data/manifests/c064_g6_phase2_protocol_v3_5_execution.json")
    roster = read(ADJ / "v3_5_roster.json")
    if doc["fingerprint"] != APPROVED or canonical_fp(doc["protocol"]) != APPROVED:
        raise RuntimeError("Protocol fingerprint mismatch")
    if canonical_fp(roster) != doc["protocol"]["restricted_roster_sha256"]:
        raise RuntimeError("Roster fingerprint mismatch")
    preflight = read(ROOT / "data/manifests/c064_g6_phase2_openai_preflight.json")
    if (
        preflight["protocolo"] != APPROVED
        or preflight["isolamento"]["estado"] != "VALIDADO_SEM_AMBIENTE"
    ):
        raise RuntimeError("Approved isolation evidence is missing")
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        history = {
            uid: (fp, a_is)
            for uid, fp, a_is in db.execute(
                "SELECT unit_id,payload_fp,a_is FROM units "
                "WHERE status IN ('pending','needs_medium')"
            )
        }
    remaining = sorted(roster["remaining"], key=lambda row: row[1] != "S-AUD-P")
    if {row[0] for row in remaining} != history.keys():
        raise RuntimeError("Historical audit checkpoint differs from the frozen roster")
    _, haiku, jev = _outputs()
    with (
        closing(sqlite3.connect(ADJ / "v3_5_audit_lease.sqlite3", timeout=0)) as lease,
        sqlite3.connect(ADJ / "v3_5_audit.sqlite3") as db,
        tempfile.TemporaryDirectory(prefix="g6-audit-", ignore_cleanup_errors=True) as directory,
    ):
        lease.execute("BEGIN IMMEDIATE")
        db.executescript(
            "CREATE TABLE IF NOT EXISTS attempts (protocol TEXT,unit TEXT,effort TEXT,stage INT,"
            "attempt INT,model TEXT,answer TEXT,usage TEXT,"
            "PRIMARY KEY(protocol,unit,effort,stage,attempt));"
            "CREATE TABLE IF NOT EXISTS outcomes (protocol TEXT,unit TEXT,segment TEXT,a_is TEXT,"
            "status TEXT,PRIMARY KEY(protocol,unit));"
        )
        client = Codex(directory)
        try:
            run(client, db, remaining, history, haiku, jev, args.batch)
        finally:
            client.close()


if __name__ == "__main__":
    main()
