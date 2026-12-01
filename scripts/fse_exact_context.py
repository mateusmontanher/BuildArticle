"""Measure exact FSE request bytes on synthetic histories and actual FSE calendars.

Offline preflight only; estimates are not tokenizer measurements or policy approval.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from buildarticle.fse import agenda, calendars
from buildarticle.fse.adapters.payload import build_payload
from buildarticle.fse.adapters.requests import (
    fse_jev_route,
    load_deepseek_route,
    measure_deepseek_body,
    measure_jev_body,
)
from buildarticle.fse.context.measure import LessonRecord, Outcome, build_snapshot
from buildarticle.fse.context.window import window_membership
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--short-windows", action="store_true")
    args = parser.parse_args()
    bank = agenda.load_bank_and_check_hash()
    subjects = tuple(bank.eligible_subjects())
    glossary = dict(subject_glossary(subjects))
    jev = fse_jev_route()
    deepseek = load_deepseek_route(ROOT / "configs/fse/providers_v1.json")
    policies = (
        [{"kind": "days", "value": 5}, {"kind": "days", "value": 10}]
        if args.short_windows
        else ["FULL", {"kind": "days", "value": 20}, {"kind": "lessons", "value": 20}]
    )
    rows = []
    for calendar in ("daily", "irregular"):
        for replica in (1, 2, 3):
            days = calendars.calendar_for(calendar, replica)
            draws = agenda.build_agenda(replica, bank=bank).lessons
            lessons = [
                LessonRecord(
                    lesson_index=k,
                    elapsed_day=day,
                    outcomes=tuple(
                        Outcome(
                            target_subject=target,
                            y=(k + i) % 2,
                            duration_s=22.516546167247395,
                            secondary_tags=tuple(t for t in tags if t != target),
                        )
                        for i, ((target, _), tags) in enumerate(
                            zip(draw.draws, draw.draw_tags, strict=True)
                        )
                    ),
                )
                for k, (day, draw) in enumerate(zip(days, draws, strict=True), start=1)
            ]
            for k in range(1, 201):
                for policy in policies:
                    positions = window_membership(
                        days[k - 1], days, policy, prediction_lesson_index=k
                    )
                    history = [lessons[i] for i in positions]
                    snapshot = build_snapshot(
                        history,
                        prediction_elapsed_day=days[k - 1],
                        prediction_lesson_index=k,
                        subject_ids=subjects,
                    )
                    payload = build_payload(snapshot, windowed=policy != "FULL")
                    j = measure_jev_body(jev, payload, glossary)
                    d = measure_deepseek_body(deepseek, payload, glossary)
                    rows.append(
                        {
                            "calendar": calendar,
                            "replica": replica,
                            "lesson": k,
                            "elapsed_day": days[k - 1],
                            "policy": policy,
                            "history_lessons": len(history),
                            "jev": asdict(j),
                            "deepseek": asdict(d),
                        }
                    )
    name = "exact_request_bytes_short_v1.json" if args.short_windows else "exact_request_bytes_v2.json"
    out = ROOT / "runs/fse-v1/context" / name
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "status": "EXPLORATORY_NOT_APPROVED",
                "note": "Synthetic outcomes, actual agendas, exercise tags, calendars and bank subject glossary. Byte sizes only; no tokenizer calls.",  # noqa: E501
                "rows": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(rows)} rows to {out}")
    for policy in policies:
        label = policy if isinstance(policy, str) else f"{policy['kind']}:{policy['value']}"
        group = [r for r in rows if r["policy"] == policy]
        print(
            label,
            "Jev body bytes",
            max(r["jev"]["body_bytes"] for r in group),
            "Jev question bytes",
            max(r["jev"]["largest_window_bytes"] for r in group),
            "DeepSeek prompt bytes",
            max(r["deepseek"]["prompt_bytes"] for r in group),
        )


if __name__ == "__main__":
    main()
