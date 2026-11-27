"""Validate candidate deterministic routes for G6.6 against the completed G6.3 adjudications.

Read-only and local: uses the frozen payloads, the adjudicators' independent stage-1
judgments (Opus or GPT, with provenance) and the G6.6 census. No model is called. The
validation reference is AI adjudication, not human-validated accuracy.

Routes examined
  R0  pattern without candidate subjects  -> no call (nothing to attribute)
  R1  every candidate has a NOT_PRESERVED correspondence prior -> no call under ABSTAIN
  R2  fully-correct pattern, per subject: local detector found the construction and the prior
      is not NOT_PRESERVED -> CORRECT_SUPPORTED; otherwise abstain (no observation)
Per-subject acceptance proposed for R2 (pre-existing G6 criterion): >= 10 adjudicated cases and
precision >= 0.90 for the routed CORRECT_SUPPORTED decision.
"""

from __future__ import annotations

import json
import pickle
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from g6_g66_production import INDEX, PATTERNS, _pilot_cache
from g6_phase2_g63_adjudication import DB, ROOT, R

import buildarticle.data.c064.g6.assessability as asm

OUTPUT = ROOT / "data/reports/c064_g66_routing_validation.json"


def _prior(subject: dict[str, Any]) -> str:
    return str(subject["correspondence_prior"]).split(":", 1)[0]


def adjudicated() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    rows: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    gpt = sqlite3.connect(
        (R / "adjudication/v3_5_audit.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    )
    answers = {
        (u, e): json.loads(a)
        for u, e, a in gpt.execute(
            "SELECT unit, effort, answer FROM attempts WHERE stage=1 AND answer IS NOT NULL"
        )
    }
    hist = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    for uid, pfp, kind, status, s1 in hist.execute(
        "SELECT unit_id, payload_fp, kind, status, stage1 FROM units "
        "WHERE segment IN ('S-AUD-P','S-AUD-D')"
    ):
        if status == "no_subjects":
            continue
        stage1 = (
            json.loads(s1)
            if status == "done"
            else answers.get((uid, "medium")) or answers[(uid, "low")]
        )
        payload = json.loads((R / "payloads" / f"{pfp}.json").read_text(encoding="utf-8"))
        rows.append((kind, payload, {s["subject_id"]: s for s in stage1["subjects"]}))
    return rows


def main() -> None:
    rows = adjudicated()
    per_subject: dict[str, Counter[str]] = defaultdict(Counter)
    overall: Counter[str] = Counter()
    prior_check: Counter[str] = Counter()
    for kind, payload, ref in rows:
        for subject in payload["candidate_subjects"]:
            sid = subject["subject_id"]
            judged = ref[sid]
            if _prior(subject) == "NOT_PRESERVED":
                prior_check[f"{kind}:{judged['assessability']}|{judged['state']}"] += 1
            if kind != "correct":
                continue
            routed = bool(subject["detector_positions"]) and _prior(subject) != "NOT_PRESERVED"
            truth = judged["state"] == "CORRECT_SUPPORTED"
            cell = "tp" if routed and truth else "fp" if routed else "fn" if truth else "tn"
            per_subject[sid][cell] += 1
            overall[cell] += 1
    accepted = {
        sid: c
        for sid, c in per_subject.items()
        if c["tp"] + c["fp"] >= 10 and c["tp"] / (c["tp"] + c["fp"]) >= 0.90
    }
    with PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    db = sqlite3.connect(INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    kinds = dict(
        db.execute("SELECT DISTINCT pattern_fp, kind FROM events WHERE pattern_fp IS NOT NULL")
    )
    events = Counter(
        fp for (fp,) in db.execute("SELECT pattern_fp FROM events WHERE pattern_fp IS NOT NULL")
    )
    cached = _pilot_cache()
    routes: Counter[str] = Counter()
    route_events: Counter[str] = Counter()
    for fp, pattern in patterns.items():
        kind = kinds[fp]
        candidates = list(pattern.request.candidate_subjects)
        priors = [asm.correspondence_prior_label(s).split(":", 1)[0] for s in candidates]
        if fp in cached:
            route = f"{kind}:already_classified"
        elif not candidates:
            route = f"{kind}:R0_no_candidates"
        elif all(p == "NOT_PRESERVED" for p in priors):
            route = f"{kind}:R1_all_not_preserved"
        elif kind == "correct" and all(
            s in accepted or p == "NOT_PRESERVED" for s, p in zip(candidates, priors, strict=True)
        ):
            route = "correct:R2_detector_route_if_approved"
        else:
            route = f"{kind}:needs_classifier"
        routes[route] += 1
        route_events[route] += events[fp]
    report = {
        "schema": "c064-g66-routing-validation-v1",
        "reference": "AI adjudication (Opus 55 / GPT-6.2 Sol 182 audit units); not human-validated",
        "not_preserved_prior_vs_adjudicator": dict(sorted(prior_check.items())),
        "r2_correct_detector_overall": dict(overall),
        "r2_precision_overall": overall["tp"] / max(1, overall["tp"] + overall["fp"]),
        "r2_recall_overall": overall["tp"] / max(1, overall["tp"] + overall["fn"]),
        "r2_per_subject": {s: dict(c) for s, c in sorted(per_subject.items())},
        "r2_subjects_meeting_criterion": sorted(accepted),
        "routes_patterns": dict(sorted(routes.items())),
        "routes_events": dict(sorted(route_events.items())),
        "status": "PROPOSED_ROUTES_REQUIRE_RESEARCHER_APPROVAL",
    }
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "not_preserved_prior_vs_adjudicator",
                    "r2_correct_detector_overall",
                    "r2_precision_overall",
                    "r2_recall_overall",
                    "r2_subjects_meeting_criterion",
                    "routes_patterns",
                    "routes_events",
                )
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
