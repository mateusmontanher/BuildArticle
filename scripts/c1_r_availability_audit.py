"""C1-R availability impact audit (diagnostic only).

Simulates, for every Policy B training prediction point student x subject x exercise that the
G6.8 primary-observability mask and the frozen G7 P30 subject mask admit, which availability
state the approved R contract would assign. No value of R, alpha or any other feature is
computed; only boundary/ordering/support predicates over the history strictly before the
target's exact `days` coordinate are evaluated.

Regimes
-------
A0  Approved C1-C rule: the SLAM source carries no certified pedagogical lesson boundary, so
    every position is R_UNAVAILABLE_NO_BOUNDARY. This is the regime that applies today.
H1  Counterfactual ceiling (NOT approved, NOT a lesson definition): treat every recovered
    provider session with session_type='lesson' as if its boundary were certified.
H2  Stricter counterfactual ceiling: as H1, but only lesson sessions without visible
    partial-observation indicators (first retained index 01 and no internal index gap) count as
    certified; other lesson sessions are uncertain boundaries.
H1 and H2 only bound what certification could ever deliver; they never define a lesson.

Classification under H1/H2 for position (u, s, target group t), using lesson-type sessions of u
closed strictly before t in which s has a P30 candidate observation ("identified lessons"):
  1. most recent identified lesson uncertified                       -> NO_BOUNDARY
  2. fewer than two certified identified lessons and an uncertified one exists -> NO_BOUNDARY
     (uncertain boundary takes precedence over cold start)
  3. fewer than two certified identified lessons                      -> COLD_START_ZERO
  4. last identified lesson shares its exact `days` with another session of u -> TIED_ORDER
  5. last identified lesson has no observed primary outcome of s      -> INSUFFICIENT_TRANSITIONS
  6. otherwise                                                        -> COMPUTABLE
Variant "outcome-only" counts only lessons with an observed primary outcome of s as identified.

Usage: .venv\\Scripts\\python.exe -B scripts/c1_r_availability_audit.py OUT.json
Reads only the project-train G6.7 store and frozen manifests; writes one aggregate JSON.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6.source import load_membership
from buildarticle.data.c064.g6.store import STORE
from buildarticle.data.slam.ids import decode_native

G67_SHA = "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df"
MASK = Path("data/manifests/c064_g7_mask_train_primary_v1.json")
MASK_SHA = "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb"
POLICY = Path("data/manifests/c064_g7_eligibility_policy_v1.json")
POLICY_SHA = "f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e"
G68 = Path("data/manifests/c064_g68_closure_manifest.json")
G68_SHA = "1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45"
SPLIT = Path("data/manifests/split-v1.csv")
SPLIT_SHA = "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db"
PREFIX = "slam.en_es.a."
MEMBERSHIP_SHA = "84f383e59b2d8b5ae7ecd472a18a00a31a4061d80e44af78eddcaac123280b90"

STATES = [
    "R_COMPUTABLE",
    "R_COLD_START_ZERO",
    "R_UNAVAILABLE_NO_BOUNDARY",
    "R_UNAVAILABLE_TIED_ORDER",
    "R_UNAVAILABLE_INSUFFICIENT_TRANSITIONS",
]
AVAILABLE = {"R_COMPUTABLE", "R_COLD_START_ZERO"}


def digest(path: Path) -> str:
    with path.open("rb") as h:
        return hashlib.file_digest(h, "sha256").hexdigest()


def ro(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("pragma query_only=on")
    db.execute("pragma temp_store=memory")
    return db


Lesson = tuple[bool, bool, bool, int]


def classify(lessons: list[Lesson]) -> str:
    """lessons: chronological (certified, tied, has_outcome, group_sessions) of prior lessons."""
    if lessons and not lessons[-1][0]:
        return "R_UNAVAILABLE_NO_BOUNDARY"
    certified = sum(1 for c, *_ in lessons if c)
    if certified < 2:
        if certified < len(lessons):
            return "R_UNAVAILABLE_NO_BOUNDARY"
        return "R_COLD_START_ZERO"
    _, tied, has_outcome, _ = lessons[-1]
    if tied:
        return "R_UNAVAILABLE_TIED_ORDER"
    if not has_outcome:
        return "R_UNAVAILABLE_INSUFFICIENT_TRANSITIONS"
    return "R_COMPUTABLE"


def bucket(value: float, edges: Sequence[float], labels: Sequence[str]) -> str:
    for edge, label in zip(edges, labels[:-1], strict=True):
        if value < edge:
            return label
    return labels[-1]


def main() -> None:
    out = Path(sys.argv[1])
    assert not out.exists(), "refusing to overwrite"
    inputs = {str(p): digest(p) for p in (MASK, POLICY, G68, SPLIT)}
    assert inputs == {
        str(MASK): MASK_SHA,
        str(POLICY): POLICY_SHA,
        str(G68): G68_SHA,
        str(SPLIT): SPLIT_SHA,
    }, inputs
    membership = load_membership()
    assert len(membership.students) == 535638 and len(set(membership.students.values())) == 1815
    g67 = STORE.parent / "g67/v1/observations.sqlite3"
    assert digest(g67) == G67_SHA
    db = ro(g67)
    # Whitelist reconciliation before reading any content beyond the partition projection.
    ids = {
        e: (s, p, r)
        for e, s, p, r in db.execute(
            "select event_id,student_ref,provider_split,replay_order from events"
        )
    }
    assert ids.keys() == membership.students.keys()
    assert all(
        ids[e] == (s, membership.provider[e], membership.replay_order[e])
        for e, s in membership.students.items()
    )
    mask = json.loads(MASK.read_text(encoding="utf-8"))
    p30 = set(mask["included_subject_ids"])
    assert len(p30) == 22 and mask["axis"] == "TRAIN_PRIMARY"

    # Events, sessions and exact-time groups.
    event: dict[str, tuple[str, Decimal, str, str]] = {}
    sessions: dict[str, dict[str, Any]] = {}
    for eid, student, days_text, stype in db.execute(
        "select event_id,student_ref,days_original,session_type from events"
    ):
        native = decode_native(eid[len(PREFIX) :])
        assert eid.startswith(PREFIX) and len(native) == 10
        sid, idx = native[:8], int(native[8:])
        clock = Decimal(days_text)
        event[eid] = (student, clock, sid, stype)
        info = sessions.setdefault(
            sid, {"student": student, "clock": clock, "type": stype, "idx": []}
        )
        assert (info["student"], info["clock"], info["type"]) == (student, clock, stype)
        info["idx"].append(idx)
    group_sessions: dict[tuple[str, Decimal], set[str]] = defaultdict(set)
    for sid, info in sessions.items():
        group_sessions[(info["student"], info["clock"])].add(sid)
        order = sorted(info["idx"])
        info["complete_visible"] = order[0] == 1 and all(
            b - a == 1 for a, b in zip(order, order[1:], strict=False)
        )
    for info in sessions.values():
        info["tied"] = len(group_sessions[(info["student"], info["clock"])]) > 1
        info["group_sessions"] = len(group_sessions[(info["student"], info["clock"])])
    assert len(sessions) == 207976 and len(group_sessions) == 203570
    assert sum(1 for s in group_sessions.values() if len(s) > 1) == 1835

    # P30 candidate observations (exposure) and primary observability (positions).
    rows = db.execute(
        "select o.event_id,o.subject_id,ps.primary_y,ps.np5 from observations o "
        "join pattern_subjects ps using(pattern_fp,subject_id)"
    )
    hist: dict[tuple[str, str], dict[Decimal, list[tuple[str, int | None]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    candidates = primaries = errors = 0
    for eid, subject, y, np5 in rows:
        if subject not in p30:
            continue
        candidates += 1
        if y is not None:
            assert np5 == 0 and y in (0, 1)
            primaries += 1
            errors += y
        student, clock, sid, _ = event[eid]
        hist[(student, subject)][clock].append((sid, y))
    assert (candidates, primaries, errors) == (1354121, 1291189, 110244), (
        candidates,
        primaries,
        errors,
    )

    regimes: dict[str, Callable[[dict[str, Any]], bool]] = {
        "H1_lesson_sessions": lambda s: True,
        "H2_lesson_sessions_visibly_complete": lambda s: bool(s["complete_visible"]),
    }
    variants = ("exposure_identified", "outcome_only")
    days_edges = [1, 7, 14, 30, 60, 90]
    days_labels = ["[0,1)", "[1,7)", "[7,14)", "[14,30)", "[30,60)", "[60,90)", ">=90"]
    rank_labels = ["1", "2-5", "6-20", "21-50", "51-100", "101-200", ">200"]
    rank_edges = [2, 6, 21, 51, 101, 201]
    lesson_labels = ["0", "1", "2", "3-5", "6-10", "11-20", ">20"]
    lesson_edges = [1, 2, 3, 6, 11, 21]

    def zero() -> Counter[str]:
        return Counter()

    res: dict[tuple[str, str], dict[str, Any]] = {
        (r, v): {
            "global": Counter(),
            "subject": defaultdict(zero),
            "student": defaultdict(zero),
            "days": defaultdict(zero),
            "rank": defaultdict(zero),
            "lessons_seen": defaultdict(zero),
            "target_type": defaultdict(zero),
            "target_group_size": defaultdict(zero),
            "tie_group_sessions": Counter(),
            "label": defaultdict(zero),
            "student_first_avail_rank": [],
        }
        for r in regimes
        for v in variants
    }
    a0_subject: Counter[str] = Counter()
    a0_students: set[str] = set()
    pos_student: Counter[str] = Counter()

    for (student, subject), groups in hist.items():
        ordered = sorted(groups)
        state: dict[tuple[str, str], list[Lesson]] = {(r, v): [] for r in regimes for v in variants}
        rank = 0
        first_avail: dict[tuple[str, str], int | None] = {
            (r, v): None for r in regimes for v in variants
        }
        for clock in ordered:
            members = groups[clock]
            positions = [(sid, y) for sid, y in members if y is not None]
            group_size = len({sid for sid, _ in members})
            for sid, y in positions:
                rank += 1
                a0_subject[subject] += 1
                a0_students.add(student)
                pos_student[student] += 1
                for key, lessons in state.items():
                    r, v = key
                    st = classify(lessons)
                    d = res[key]
                    d["global"][st] += 1
                    d["subject"][subject][st] += 1
                    d["student"][student][st] += 1
                    d["days"][bucket(float(clock), days_edges, days_labels)][st] += 1
                    d["rank"][bucket(rank, rank_edges, rank_labels)][st] += 1
                    n_cert = sum(1 for c, *_ in lessons if c)
                    d["lessons_seen"][bucket(n_cert, lesson_edges, lesson_labels)][st] += 1
                    d["target_type"][sessions[sid]["type"]][st] += 1
                    d["label"][f"y={y}"][st] += 1
                    d["target_group_size"]["1 session" if group_size == 1 else ">1 session"][
                        st
                    ] += 1
                    if st == "R_UNAVAILABLE_TIED_ORDER":
                        d["tie_group_sessions"][lessons[-1][3]] += 1
                    if st in AVAILABLE and first_avail[key] is None:
                        first_avail[key] = rank
            # Close the group: append identified lessons in this group, chronological.
            by_session: dict[str, list[int | None]] = defaultdict(list)
            for sid, y in members:
                by_session[sid].append(y)
            for sid in sorted(by_session):
                info = sessions[sid]
                if info["type"] != "lesson":
                    continue
                has_outcome = any(y is not None for y in by_session[sid])
                for r, cert in regimes.items():
                    for v in variants:
                        if v == "outcome_only" and not has_outcome:
                            continue
                        state[(r, v)].append(
                            (cert(info), info["tied"], has_outcome, info["group_sessions"])
                        )
        for key, fa in first_avail.items():
            res[key]["student_first_avail_rank"].append(fa)

    assert sum(a0_subject.values()) == 1291189 and len(a0_subject) == 22

    def pct(n: int, d: int) -> float | None:
        return round(100 * n / d, 4) if d else None

    def summarize(counter: Counter[str]) -> dict[str, Any]:
        total = sum(counter.values())
        return {
            "total": total,
            **{s: counter.get(s, 0) for s in STATES},
            "available": sum(counter.get(s, 0) for s in AVAILABLE),
            "available_pct": pct(sum(counter.get(s, 0) for s in AVAILABLE), total),
            "computable_pct": pct(counter.get("R_COMPUTABLE", 0), total),
        }

    report: dict[str, Any] = {
        "schema": "c1-r-availability-audit-v1",
        "scope": (
            "Policy B project train; G6.8 primary observability; G7 P30 TRAIN_PRIMARY (22 subjects)"
        ),
        "inputs_sha256": {
            **inputs,
            "g67/v1/observations.sqlite3": G67_SHA,
            "policy_b_membership_gzip": MEMBERSHIP_SHA,
        },
        "population": {
            "positions": primaries,
            "p30_candidate_observations": candidates,
            "exposure_only_candidates": candidates - primaries,
            "students": len(a0_students),
            "subjects": len(a0_subject),
            "student_subject_histories": sum(
                1 for g in hist.values() if any(y is not None for m in g.values() for _, y in m)
            ),
            "sessions": len(sessions),
            "lesson_sessions": sum(1 for s in sessions.values() if s["type"] == "lesson"),
            "lesson_sessions_visibly_complete": sum(
                1 for s in sessions.values() if s["type"] == "lesson" and s["complete_visible"]
            ),
            "lesson_sessions_tied": sum(
                1 for s in sessions.values() if s["type"] == "lesson" and s["tied"]
            ),
        },
        "A0_approved_rule": {
            "global": summarize(Counter({"R_UNAVAILABLE_NO_BOUNDARY": primaries})),
            "subject": {
                k: summarize(Counter({"R_UNAVAILABLE_NO_BOUNDARY": n}))
                for k, n in sorted(a0_subject.items())
            },
            "students": {"all_available": 0, "partial": 0, "none_available": len(a0_students)},
            "alternative_A_keep_R_only_available": {
                "retained": 0,
                "lost": primaries,
                "students_retained": 0,
                "subjects_retained": 0,
            },
            "alternative_B_remove_R": {
                "retained": primaries,
                "students_retained": len(a0_students),
                "subjects_retained": len(a0_subject),
            },
        },
        "counterfactual_ceilings": {},
    }
    for (r, v), d in res.items():
        studs = d["student"]
        full = sum(1 for c in studs.values() if sum(c[s] for s in AVAILABLE) == sum(c.values()))
        none = sum(1 for c in studs.values() if sum(c[s] for s in AVAILABLE) == 0)
        full_comp = sum(1 for c in studs.values() if c["R_COMPUTABLE"] == sum(c.values()))
        none_comp = sum(1 for c in studs.values() if c["R_COMPUTABLE"] == 0)
        share = sorted(sum(c[s] for s in AVAILABLE) / sum(c.values()) for c in studs.values())
        retained = sum(d["global"][s] for s in AVAILABLE)
        subj_avail: dict[str, Any] = {
            k: pct(sum(c[s] for s in AVAILABLE), sum(c.values())) for k, c in d["subject"].items()
        }
        report["counterfactual_ceilings"][f"{r}|{v}"] = {
            "global": summarize(d["global"]),
            "subject": {k: summarize(c) for k, c in sorted(d["subject"].items())},
            "subject_available_pct_range": [min(subj_avail.values()), max(subj_avail.values())],
            "students": {
                "n": len(studs),
                "all_available": full,
                "partial": len(studs) - full - none,
                "none_available": none,
                "all_computable": full_comp,
                "none_computable": none_comp,
                "available_share_quartiles": statistics.quantiles(share, n=4),
                "first_available_rank_median": statistics.median(
                    [x for x in d["student_first_avail_rank"] if x is not None] or [0]
                ),
            },
            "by_days_bucket": {k: summarize(c) for k, c in d["days"].items()},
            "by_history_rank": {k: summarize(c) for k, c in d["rank"].items()},
            "by_certified_lessons_seen": {k: summarize(c) for k, c in d["lessons_seen"].items()},
            "by_target_session_type": {k: summarize(c) for k, c in d["target_type"].items()},
            "by_target_label": {k: summarize(c) for k, c in d["label"].items()},
            "by_target_group_sessions": {
                k: summarize(c) for k, c in d["target_group_size"].items()
            },
            "tied_last_lesson_group_sessions": dict(sorted(d["tie_group_sessions"].items())),
            "alternative_A_keep_R_only_available": {
                "retained": retained,
                "lost": primaries - retained,
                "retained_computable_only": d["global"]["R_COMPUTABLE"],
                "students_retained": len(studs) - none,
                "subjects_retained": sum(1 for v_ in subj_avail.values() if v_),
            },
        }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as h:
        h.write(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n")
    print(
        json.dumps({k: v["global"] for k, v in report["counterfactual_ceilings"].items()}, indent=1)
    )
    print(json.dumps(report["population"], indent=1))


if __name__ == "__main__":
    main()
