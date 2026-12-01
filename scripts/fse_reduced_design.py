"""Materialize the proposed 100-day FSE design without generating trajectories."""

from __future__ import annotations

import json
from pathlib import Path

from buildarticle.fse import agenda, calendars
from buildarticle.fse import contracts as c


def build_reduced_design() -> dict:
    bank = agenda.load_bank_and_check_hash()
    replicas = {}
    counts = {}
    for r in c.ACTIVE_REPLICAS:
        source = agenda.build_agenda(r, bank=bank)
        schedules = {}
        for calendar in c.CALENDARS:
            days = [d for d in calendars.calendar_for(calendar, r) if d <= c.ACTIVE_HORIZON_DAYS]
            if not days or len(source.lessons) < len(days):
                raise ValueError("calendar has no lessons or exceeds the available paired agenda")
            lessons = []
            for day, draw in zip(days, source.lessons, strict=False):
                lessons.append(
                    {
                        "lesson_index": draw.lesson,
                        "elapsed_day": day,
                        "subjects": list(draw.subjects),
                        "slots": [
                            {
                                "position": pos,
                                "target_subject": target,
                                "exercise_id": eid,
                                "all_tags": list(tags),
                            }
                            for pos, ((target, eid), tags) in enumerate(
                                zip(draw.draws, draw.draw_tags, strict=True)
                            )
                        ],
                    }
                )
            distinct = len({slot["exercise_id"] for lesson in lessons for slot in lesson["slots"]})
            data = {
                "calendar": calendar,
                "days": days,
                "lessons": lessons,
                "n_lessons": len(lessons),
                "n_outcomes": len(lessons) * c.OUTCOMES_PER_LESSON,
                "distinct_exercises": distinct,
                "repeated_draws": len(lessons) * c.OUTCOMES_PER_LESSON - distinct,
            }
            data["calendar_sha256"] = c.sha256_of_json(days)
            data["agenda_sha256"] = c.sha256_of_json(lessons)
            schedules[calendar] = data
        replicas[str(r)] = {
            "agenda_seed": c.derive_seed("agenda", replica=r),
            "irregular_calendar_seed": c.derive_seed("calendar_irregular", replica=r),
            "schedules": schedules,
        }
        for profile in c.ACTIVE_PROFILES:
            for calendar in c.CALENDARS:
                tid = c.trajectory_id(profile, calendar, r)
                counts[tid] = {
                    "profile": profile,
                    "calendar": calendar,
                    "replica": r,
                    "n_lessons": schedules[calendar]["n_lessons"],
                    "n_outcomes": schedules[calendar]["n_outcomes"],
                    "profile_subject_seed": c.derive_seed(
                        "profile_subject_draw", replica=r, profile=profile
                    ),
                    "outcome_seed": c.derive_seed(
                        "outcome_draw", replica=r, profile=profile, calendar=calendar
                    ),
                }
    result = {
        "format": c.ACTIVE_DESIGN_VERSION,
        "status": "PROPOSED_NOT_FROZEN",
        "horizon_calendar_days": c.ACTIVE_HORIZON_DAYS,
        "milestones": list(c.ACTIVE_MILESTONES),
        "blocks": [[1, 50], [51, 100]],
        "profiles": list(c.ACTIVE_PROFILES),
        "cells": list(c.ACTIVE_CELLS),
        "replicas": list(c.ACTIVE_REPLICAS),
        "master_seed": c.MASTER_SEED,
        "bank_fingerprint": bank.bank_fingerprint,
        "bank_items_sha256": bank.items_sha256,
        "replica_schedules": replicas,
        "trajectories": counts,
        "totals": {
            "trajectories": len(counts),
            "lessons": sum(v["n_lessons"] for v in counts.values()),
            "outcomes": sum(v["n_outcomes"] for v in counts.values()),
        },
    }
    result["design_sha256"] = c.sha256_of_json(result)
    return result


def main() -> None:
    path = Path("configs/fse/design_100day_v1.json")
    result = build_reduced_design()
    content = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf8") != content:
        raise SystemExit(f"refusing to overwrite non-identical {path}")
    path.write_text(content, encoding="utf8")
    print(json.dumps(result["totals"]))


if __name__ == "__main__":
    main()
