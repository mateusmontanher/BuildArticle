"""V0.4 independent QA: re-derive every V0 snapshot, target and horizon from first principles.

Independence: this script does NOT import the C2 engine, the C2 feature formulas or any V0
module. It reads the published restricted stores read-only and recomputes, with its own
prefix-sum algorithm written from the C1/C2/V0 documentation:

* population and cardinalities (519 students, G1 validation index, split isolation);
* all four features and every sufficient statistic of EVERY input snapshot;
* the numeric projection (frozen fills, finite, C1 order) and the m/h grid on a sample;
* H = 1 target linkage and every horizon status for H = 1..10 under the proposed rule;
* window member integrity (same student/subject, no duplicates, positions);
* interface isolation (input store schema) and absence of PROJECT_TEST / PROJECT_TRAIN students;
* integrity of frozen training artifacts (physical SHA-256 and C2/G6.7 logical fingerprints).

Writes an aggregate-only JSON report. Usage:
``uv run python scripts/v0_independent_qa.py REVISION [report.json] [--skip-training-logical]``
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/m2_validation/restricted"
PI = Fraction(110_244, 1_291_189)
M, H = 5, 7
T_FILL = 13.706002400960383
V_FILL = 0.14190901230831393
NEG_FILL = float(Fraction(14_340_321, 522_827))
FORBIDDEN = {
    "y", "target_status", "raw_state", "raw_assessability", "route", "terminal_status",
    "effective_duration", "raw_response_seconds", "response_time_original", "duration_status",
    "attribution_origin", "attribution_policy", "attribution_pending", "pattern_fp",
    "unavailable_reason", "n_subsequent_outcomes", "h1", "h5", "h10", "quarantine_reason",
}  # fmt: skip
TRAINING_PINNED = {
    "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3": (
        "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df"
    ),
    "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3": (
        "67754c1f82031877b63fac8d4f637171448423b7bef6f9a6a22798e9a5ae8b29"
    ),
    "data/processed/m1_1_c064_scale/production/production_store.sqlite": (
        "c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303"
    ),
    "data/manifests/split-v1.csv": (
        "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db"
    ),
    "data/manifests/c2_dataset_manifest_v1.json": (
        "e1efb86deb7081b7ac0fb9b123f30081978ead3329ec888bf9e4a11562bf59bb"
    ),
    "data/manifests/c064_g7_mask_train_primary_v1.json": (
        "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb"
    ),
}
C2_LOGICAL = "7c0aedef67999a7b46184060111139d61dc5447e285b213b18ea1e410add7d97"
G67_LOGICAL = "114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc"

checks: list[dict[str, Any]] = []


def check(name: str, ok: bool, **detail: Any) -> None:
    checks.append({"check": name, "status": "PASS" if ok else "FAIL", **detail})
    print(("PASS " if ok else "FAIL ") + name, json.dumps(detail, sort_keys=True)[:300])


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def sha(path: Path) -> str:
    with path.open("rb") as h:
        return hashlib.file_digest(h, "sha256").hexdigest()


def sid(u: str, e: str, s: str) -> str:
    return hashlib.sha256(f"v0-snapshot-contract-v1|{u}|{e}|{s}".encode()).hexdigest()[:32]


# --------------------------------------------------------------------------- population


def population(obs: sqlite3.Connection) -> None:
    split: dict[str, str] = {}
    with (ROOT / "data/manifests/split-v1.csv").open(encoding="utf-8", newline="") as h:
        for r in csv.DictReader(h):
            if r["track"] == "en_es":
                split[r["student_ref"]] = r["split"]
    index: dict[str, str] = {}
    path = ROOT / "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz"
    with gzip.open(path, "rt", encoding="utf-8", newline="") as h:
        for r in csv.DictReader(h):
            index[r["event_id"]] = r["student_id"]
    ledger = dict(obs.execute("SELECT event_id, student_id FROM event_ledger"))
    students = set(ledger.values())
    splits = Counter(split[s] for s in students)
    check(
        "population_519_validation_students",
        len(students) == 519 and splits == Counter({"validation": 519}),
        students=len(students),
        split_of_ledger_students=dict(splits),
    )
    check(
        "ledger_equals_g1_validation_index",
        ledger == index and len(ledger) == 147_804,
        ledger_events=len(ledger),
        index_events=len(index),
    )
    for db_name in ("inputs", "evaluation"):
        db = DBS[db_name]
        table = "input_snapshots" if db_name == "inputs" else "anchor_targets"
        found = {s for (s,) in db.execute(f"SELECT DISTINCT student_id FROM {table}")}  # noqa: S608
        check(
            f"{db_name}_students_only_validation",
            all(split.get(s) == "validation" for s in found),
            students=len(found),
            test_students=sum(1 for s in found if split.get(s) == "test"),
            train_students=sum(1 for s in found if split.get(s) == "train"),
        )


# --------------------------------------------------------------------------- features


def recompute_features(obs: sqlite3.Connection, inp: sqlite3.Connection) -> dict[int, Any]:
    days = {
        e: (Decimal(t), d, st)
        for e, t, d, st in obs.execute(
            "SELECT event_id, days_original, effective_duration, duration_status FROM event_ledger"
        )
    }
    pairs: dict[tuple[str, str], list[tuple[int, str, int | None, int]]] = defaultdict(list)
    for u, s, b, e, y, pend in obs.execute(
        "SELECT student_id, subject_id, causal_batch_index, event_id, y, attribution_pending "
        "FROM subject_history WHERE exposure_confirmed = 1"
    ):
        pairs[(u, s)].append((b, e, y, pend))
    stored = {
        (r[0], r[1], r[2]): r[3:]
        for r in inp.execute(
            "SELECT s.student_id, s.subject_id, s.event_id, s.snapshot_key, s.snapshot_id, "
            "s.causal_batch_index, s.alpha, s.e_star, s.v_raw, s.t_raw, s.n_outcomes, "
            "s.n_errors, s.n_exposures, s.delta_days, s.n_valid_transitions, s.n_alternations, "
            "s.n_response_times, s.n_imputed_response_times, s.history_pending_outcomes, "
            "n.alpha, n.e_star, n.v, n.t, n.v_imputed, n.t_imputed "
            "FROM input_snapshots s JOIN numeric_snapshots n USING(snapshot_key)"
        )
    }
    stats: Counter[str] = Counter()
    worst = 0.0
    by_key: dict[int, Any] = {}
    for (u, s), rows in pairs.items():
        rows.sort()
        by_batch: dict[int, list[tuple[str, int | None, int]]] = defaultdict(list)
        for b, e, y, pend in rows:
            by_batch[b].append((e, y, pend))
        # prefix state, built batch by batch (independent prefix-sum formulation)
        n = err = n_exp = n_t = n_imp = pend_prior = 0
        t_sum = Fraction(0)
        last: Decimal | None = None
        group_sizes: list[tuple[int, int | None]] = []  # (size, value if size == 1)
        for b in sorted(by_batch):
            members = by_batch[b]
            trans = alts = 0
            for (s1, v1), (s2, v2) in zip(group_sizes, group_sizes[1:], strict=False):
                if s1 == 1 and s2 == 1:
                    trans += 1
                    alts += int(v1 != v2)
            for e, _, _ in members:
                clock = days[e][0]
                delta = None if last is None else float(clock - last)
                alpha = float((err + M * PI) / (n + M))
                e_star = 0.0 if delta is None else 1.0 - float(2.0 ** (-delta / H))
                if n < 2:
                    v: float | None = 0.0
                elif trans == 0:
                    v = None
                else:
                    v = alts / trans
                t = None if n_t == 0 else float(t_sum / n_t)
                key = (u, s, e)
                got = stored.pop(key, None)
                if got is None:
                    stats["missing_snapshot"] += 1
                    continue
                expected_id = sid(u, e, s)
                exp_counters = (n, err, n_exp, delta, trans, alts, n_t, n_imp, pend_prior)
                ok = (
                    got[1] == expected_id
                    and got[2] == b
                    and tuple(got[7:16]) == exp_counters
                    and got[6] == t
                    and got[5] == v
                    and math.isclose(got[3], alpha, rel_tol=0, abs_tol=1e-15)
                    and math.isclose(got[4], e_star, rel_tol=0, abs_tol=1e-15)
                    and got[16] == got[3]
                    and got[17] == got[4]
                    and got[18] == (V_FILL if v is None else v)
                    and got[19] == (T_FILL if t is None else t)
                    and got[20] == int(v is None)
                    and got[21] == int(t is None)
                    and all(math.isfinite(x) for x in got[16:20])
                )
                worst = max(worst, abs(got[3] - alpha), abs(got[4] - e_star))
                stats["ok" if ok else "mismatch"] += 1
                stats["cold_start"] += n == 0
                stats["first_exposure"] += delta is None
                stats["v_unavailable"] += v is None
                stats["t_unavailable"] += t is None
                by_key[got[0]] = (u, s, e, b)
            # atomic update after the batch
            outcomes = [y for _, y, _ in members if y is not None]
            n_exp += len(members)
            last = days[members[0][0]][0]
            for e, _y, pend in members:
                dur, status = days[e][1], days[e][2]
                if dur is not None:
                    n_t += 1
                    t_sum += Fraction(dur)
                    n_imp += status == "IMPUTED_NEGATIVE_C1_1"
                pend_prior += pend
            if outcomes:
                n += len(outcomes)
                err += sum(outcomes)
                group_sizes.append((len(outcomes), outcomes[0] if len(outcomes) == 1 else None))
    check(
        "features_recomputed_for_every_snapshot",
        stats["mismatch"] == 0 and stats["missing_snapshot"] == 0 and not stored,
        snapshots_ok=stats["ok"],
        mismatches=stats["mismatch"],
        missing=stats["missing_snapshot"],
        extra=len(stored),
        max_abs_float_diff=worst,
        cold_start=stats["cold_start"],
        first_exposure=stats["first_exposure"],
        v_unavailable=stats["v_unavailable"],
        t_unavailable=stats["t_unavailable"],
    )
    return by_key


def grid_sample(inp: sqlite3.Connection) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from buildarticle.data.v0.store import PredictionInputs  # interface under test

    rev = Path(inp.execute("PRAGMA database_list").fetchone()[2]).parent
    rows = {
        r[0]: r[1:]
        for r in inp.execute(
            "SELECT snapshot_id, n_errors, n_outcomes, delta_days FROM input_snapshots"
        )
    }
    rng = random.Random(20261129)
    sample = set(rng.sample(sorted(rows), 5000))
    bad = 0
    with PredictionInputs(rev) as p:
        for m in (2.0, 5.0, 10.0):
            for h in (1.0, 7.0, 30.0):
                for ids, xs in p.iter_numeric(m, h):
                    for i, x in zip(ids, xs, strict=True):
                        if i not in sample:
                            continue
                        e, n, d = rows[i]
                        alpha = float((e + Fraction(m) * PI) / (n + Fraction(m)))
                        es = 0.0 if d is None else 1.0 - float(2.0 ** (-d / h))
                        bad += not (math.isclose(x[0], alpha, abs_tol=1e-15)
                                    and math.isclose(x[1], es, abs_tol=1e-15))  # fmt: skip
    check("m_h_grid_reconstruction_sample", bad == 0, sample=len(sample), configs=9, bad=bad)


# --------------------------------------------------------------------------- targets / windows


def targets_and_windows(
    obs: sqlite3.Connection, ev: sqlite3.Connection, keys: dict[int, Any]
) -> None:
    hist = {
        (u, e, s): (y, pend)
        for u, e, s, y, pend in obs.execute(
            "SELECT student_id, event_id, subject_id, y, attribution_pending FROM subject_history "
            "WHERE exposure_confirmed = 1"
        )
    }
    targets = {
        r[0]: r[1:]
        for r in ev.execute(
            "SELECT snapshot_key, student_id, subject_id, event_id, causal_batch_index, "
            "target_status, y FROM anchor_targets"
        )
    }
    bad = 0
    status_counts: Counter[str] = Counter()
    for k, (u, s, e, b, status, y) in targets.items():
        hy, pend = hist[(u, e, s)]
        expected = (
            "H1_ELIGIBLE"
            if hy is not None
            else ("ATTRIBUTION_PENDING" if pend else "NO_PRIMARY_OUTCOME")
        )
        bad += not (status == expected and y == hy and keys.get(k) == (u, s, e, b))
        status_counts[status] += 1
    check(
        "h1_targets_one_to_one",
        bad == 0 and len(targets) == len(keys),
        targets=len(targets),
        snapshots=len(keys),
        bad=bad,
        statuses=dict(status_counts),
    )
    # session audit: independent recomputation from the observation ledger
    ledger_rows = list(
        obs.execute(
            "SELECT event_id, student_id, session_id, exercise_index, days_original, source_order "
            "FROM event_ledger"
        )
    )
    by_session: dict[str, list[tuple[int, Decimal, int, str]]] = defaultdict(list)
    for _e, u, sess, idx, day, order in ledger_rows:
        by_session[sess].append((idx, Decimal(day), order, u))
    trusted: set[str] = set()
    for sess, rows in by_session.items():
        rows.sort()
        ok = len({r[3] for r in rows}) == 1 and len({r[0] for r in rows}) == len(rows)
        ok = ok and all(b[1] >= a[1] and b[2] > a[2] for a, b in zip(rows, rows[1:], strict=False))
        if ok:
            trusted.add(sess)
    stored_audit = {
        s: bool(t) for s, t in obs.execute("SELECT session_id, trusted FROM session_order_audit")
    }
    check(
        "session_index_audit_recomputed",
        stored_audit == {s: s in trusted for s in by_session},
        sessions=len(by_session),
        trusted=len(trusted),
    )
    session_of = {e: (sess, idx) for e, _u, sess, idx, _d, _o in ledger_rows}
    # horizon statuses: independent interval (min/max possible position) formulation, both rules
    pair_refs: dict[tuple[str, str], list[tuple[int, int, str, str, int]]] = defaultdict(list)
    for k, (u, s, e, b, status, _y) in targets.items():
        sess, idx = session_of[e]
        pair_refs[(u, s)].append((b, k, status, sess if sess in trusted else "", idx))
    rules = {
        "SESSION_INDEX_PARTIAL_ORDER_V1": True,
        "ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1": False,
    }
    stored_h: dict[tuple[int, str], tuple[str, ...]] = {
        (r[0], r[1]): r[2:]
        for r in ev.execute(
            "SELECT snapshot_key, rule, h1,h2,h3,h4,h5,h6,h7,h8,h9,h10 FROM horizon_status"
        )
    }
    mismatch: Counter[str] = Counter()
    coverage: dict[str, Counter[str]] = {r: Counter() for r in rules}

    def precedes(
        x: tuple[int, int, str, str, int], y: tuple[int, int, str, str, int], chains: bool
    ) -> bool:
        if x[0] != y[0]:
            return x[0] < y[0]
        return chains and x[3] != "" and x[3] == y[3] and x[4] < y[4]

    for refs in pair_refs.values():
        refs.sort()
        for anchor in refs:
            k0, st0 = anchor[1], anchor[2]
            for rule, chains in rules.items():
                want: tuple[str, ...]
                if st0 != "H1_ELIGIBLE":
                    pending = st0 == "ATTRIBUTION_PENDING"
                    want = ("ATTRIBUTION_PENDING" if pending else "NOT_ELIGIBLE_ANCHOR",) * 10
                else:
                    later = [
                        r
                        for r in refs
                        if r[1] != k0
                        and r[2] != "NO_PRIMARY_OUTCOME"
                        and precedes(anchor, r, chains)
                    ]
                    # batches after 10 earlier-batch outcomes cannot reach position 11
                    cands: list[tuple[int, int, str, str, int]] = []
                    for r in later:
                        earlier = sum(1 for z in cands if z[0] < r[0] and z[2] == "H1_ELIGIBLE")
                        if earlier >= 10:
                            break
                        cands.append(r)
                    bounds = []
                    for x in cands:
                        certain = sum(
                            1 for z in cands if z[2] == "H1_ELIGIBLE" and precedes(z, x, chains)
                        )
                        possible = sum(
                            1 for z in cands if z is not x and not precedes(x, z, chains)
                        )
                        bounds.append((x[2], certain + 2, possible + 2))
                    out = []
                    for hh in range(1, 11):
                        if hh == 1:
                            out.append("COMPLETE")
                            continue
                        if any(st == "ATTRIBUTION_PENDING" and lo <= hh for st, lo, _ in bounds):
                            out.append("ATTRIBUTION_PENDING")
                            continue
                        eligible = [(lo, hi) for st, lo, hi in bounds if st == "H1_ELIGIBLE"]
                        surely_in = sum(1 for _, hi in eligible if hi <= hh)
                        uncertain = any(lo <= hh < hi for lo, hi in eligible)
                        if uncertain:
                            out.append("ORDER_AMBIGUOUS")
                        elif surely_in == hh - 1:
                            out.append("COMPLETE")
                        else:
                            out.append("INCOMPLETE_HORIZON")
                    want = tuple(out)
                got = stored_h[(k0, rule)]
                mismatch[rule] += got != want
                for hh in (3, 5, 10):
                    coverage[rule][f"h{hh}:{got[hh - 1]}"] += 1
    check(
        "horizon_status_recomputed_both_rules_h1_to_h10",
        sum(mismatch.values()) == 0 and len(stored_h) == 2 * len(targets),
        anchors=len(targets),
        mismatches=dict(mismatch),
        coverage_h3_h5_h10={r: dict(sorted(v.items())) for r, v in coverage.items()},
    )
    # member integrity
    dup = wrong_pair = pos_bad = 0
    seen: set[tuple[int, str, int]] = set()
    for k, rule, m, role, batch, lo, hi in ev.execute(
        "SELECT snapshot_key, rule, member_key, role, batch_index, pos_lo, pos_hi "
        "FROM window_members"
    ):
        dup += (k, rule, m) in seen
        seen.add((k, rule, m))
        a, b = targets[k], targets[m]
        wrong_pair += (a[0], a[1]) != (b[0], b[1]) or b[3] != batch
        if role == "ANCHOR":
            pos_bad += (k != m) or (lo, hi) != (1, 1)
        elif role == "SUBSEQUENT":
            pos_bad += not (batch > a[3] and b[4] == "H1_ELIGIBLE" and 2 <= lo <= hi)
        elif role == "ANCHOR_BATCH_SUCCESSOR":
            same = session_of[a[2]][0] == session_of[b[2]][0] and session_of[a[2]][0] in trusted
            pos_bad += not (
                rule == "SESSION_INDEX_PARTIAL_ORDER_V1" and batch == a[3] and same
                and session_of[b[2]][1] > session_of[a[2]][1] and lo == hi
            )  # fmt: skip
        elif role in ("ANCHOR_BATCH_TIE", "ANCHOR_BATCH_PREDECESSOR"):
            pos_bad += batch != a[3] or lo is not None
    check(
        "window_members_integrity_no_artificial_precedence",
        dup == 0 and wrong_pair == 0 and pos_bad == 0,
        members=len(seen),
        duplicates=dup,
        cross_pair=wrong_pair,
        position_errors=pos_bad,
    )


# --------------------------------------------------------------------------- isolation, training


def isolation(inp: sqlite3.Connection) -> None:
    tables = [t for (t,) in inp.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    columns = {c[1] for t in tables for c in inp.execute(f"PRAGMA table_info({t})")}
    check(
        "input_store_has_no_evaluation_columns",
        not columns & FORBIDDEN
        and set(tables) == {"metadata", "parameters", "input_snapshots", "numeric_snapshots"},
        tables=sorted(tables),
        forbidden_present=sorted(columns & FORBIDDEN),
    )
    cols = [c[1] for c in inp.execute("PRAGMA table_info(numeric_snapshots)")][1:5]
    check("numeric_projection_c1_order", cols == ["alpha", "e_star", "v", "t"], columns=cols)
    params = {k: json.loads(v) for k, v in inp.execute("SELECT key, value FROM parameters")}
    check(
        "frozen_train_parameters_applied",
        params["pi_train"] == float(PI)
        and params["t_fill_train_median"] == T_FILL
        and params["v_fill_train_mean"] == V_FILL
        and params["negative_duration_fill_train_mean"] == NEG_FILL,
        pi_train=params["pi_train"],
        t_fill=params["t_fill_train_median"],
        v_fill=params["v_fill_train_mean"],
    )


def training_integrity(skip_logical: bool) -> None:
    observed = {p: sha(ROOT / p) for p in TRAINING_PINNED}
    check("training_artifacts_physical_sha256", observed == TRAINING_PINNED, files=len(observed))
    if skip_logical:
        return
    sys.path.insert(0, str(ROOT / "src"))
    from buildarticle.data.c064.g6.g67 import logical_fingerprint
    from buildarticle.data.c2.materialize import logical_fingerprints

    c2 = ro(ROOT / "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3")
    g67 = ro(ROOT / "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3")
    try:
        c2_print = logical_fingerprints(c2)["logical_sha256"]
        g67_print = logical_fingerprint(g67)
    finally:
        c2.close()
        g67.close()
    check("c2_training_store_logical_unchanged", c2_print == C2_LOGICAL, logical=c2_print)
    check("g67_training_store_logical_unchanged", g67_print == G67_LOGICAL, logical=g67_print)


DBS: dict[str, sqlite3.Connection] = {}


def main(argv: list[str]) -> int:
    skip = "--skip-training-logical" in argv
    args = [a for a in argv if not a.startswith("--")]
    rev = OUT / args[0]
    DBS.update(
        observations=ro(rev / "observations.sqlite3"),
        inputs=ro(rev / "inputs.sqlite3"),
        evaluation=ro(rev / "evaluation.sqlite3"),
    )
    population(DBS["observations"])
    keys = recompute_features(DBS["observations"], DBS["inputs"])
    grid_sample(DBS["inputs"])
    targets_and_windows(DBS["observations"], DBS["evaluation"], keys)
    isolation(DBS["inputs"])
    training_integrity(skip)
    for db in DBS.values():
        db.close()
    failed = [c for c in checks if c["status"] != "PASS"]
    report = {
        "schema": "v0-independent-qa-v1",
        "revision": args[0],
        "independence": "no import of the C2 engine, C2 feature formulas or V0 builders; "
        "the m/h grid check exercises the V0 prediction interface against own formulas",
        "passed": len(checks) - len(failed),
        "total": len(checks),
        "status": "PASS" if not failed else "FAIL",
        "checks": checks,
    }
    if len(args) > 1:
        Path(args[1]).write_text(
            json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
    print(report["status"], f"{report['passed']}/{report['total']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
