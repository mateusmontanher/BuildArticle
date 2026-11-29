"""C2.4 independent QA: reconciliation, SQL re-derivation of every feature, invariants, stats.

Independence: this script never imports the C2 engine, materializer or feature formulas. It
re-derives each prefix statistic from the frozen G6.7 store with SQL window functions over
(student, subject, exact days) groups and compares all supervised rows with the C2 store.
Outputs aggregates only (no identifiers, no row-level outcomes):

    .venv\\Scripts\\python.exe -B scripts/c2_independent_qa.py [C2_DB] [OUT_QA] [OUT_STATS]
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6.source import load_membership

ROOT = Path(__file__).resolve().parents[1]
G67 = ROOT / "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3"
C2_DB = ROOT / "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3"
OVERLAY = ROOT / "data/processed/m1_1_c1_1/restricted/negative_duration_overlay.csv"
MASK = ROOT / "data/manifests/c064_g7_mask_train_primary_v1.json"
SPLIT = ROOT / "data/manifests/split-v1.csv"
PINS = {
    "data/manifests/split-v1.csv": (
        "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db"
    ),
    "data/manifests/c064_g7_mask_train_primary_v1.json": (
        "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb"
    ),
    "data/manifests/c064_g7_eligibility_policy_v1.json": (
        "f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e"
    ),
    "data/manifests/c064_g68_closure_manifest.json": (
        "1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45"
    ),
    "data/manifests/c1_contract_v1.json": (
        "b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647"
    ),
    "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3": (
        "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df"
    ),
    "data/processed/m1_1_c1_1/restricted/manifest.json": (
        "1458e3d240418cec115c08dd18103b2fdedf872893755d8ebe7700f9ecb38ae1"
    ),
    "data/processed/m1_1_c1_1/restricted/negative_duration_overlay.csv": (
        "7e630705548089422cf14cb472b366b89854b7eae534c66407007523ab7af7a6"
    ),
}
M, H = 5.0, 7.0
TOL_ABS = 1e-9
EXPECTED = {
    "students": 1815,
    "attempts": 535638,
    "p30_primary": 1291189,
    "p30_correct": 1180945,
    "p30_error": 110244,
    "primary_outside_p30": 11639,
    "without_primary": 332493,
    "no_candidate_events": 33646,
    "quarantined_events": 12904,
    "observations": 1635321,
}

checks: list[dict[str, Any]] = []


def check(name: str, ok: bool, **evidence: Any) -> None:
    checks.append({"check": name, "result": "PASS" if ok else "FAIL", **evidence})
    print(("PASS " if ok else "FAIL ") + name, flush=True)


def sha(path: Path) -> str:
    with path.open("rb") as h:
        return hashlib.file_digest(h, "sha256").hexdigest()


def ro(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro&immutable=1"


def quantiles(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0}
    xs = sorted(values)
    n = len(xs)
    mean = math.fsum(xs) / n
    sd = math.sqrt(math.fsum((x - mean) ** 2 for x in xs) / n)

    def q(p: float) -> float:
        k = (n - 1) * p
        lo, hi = math.floor(k), math.ceil(k)
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)

    return {
        "n": n,
        "min": xs[0],
        "p01": q(0.01),
        "p05": q(0.05),
        "p25": q(0.25),
        "p50": q(0.5),
        "p75": q(0.75),
        "p95": q(0.95),
        "p99": q(0.99),
        "max": xs[-1],
        "mean": mean,
        "sd": sd,
    }


def pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = math.fsum(a) / n, math.fsum(b) / n
    cov = math.fsum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    va = math.fsum((x - ma) ** 2 for x in a)
    vb = math.fsum((y - mb) ** 2 for y in b)
    return cov / math.sqrt(va * vb) if va > 0 and vb > 0 else float("nan")


def band(n: int) -> str:
    edges = [(50, ">=50"), (20, "20-49"), (10, "10-19"), (5, "5-9"), (1, "1-4")]
    return next((label for lo, label in edges if n >= lo), "0")


def main() -> None:
    c2_path = Path(sys.argv[1]) if len(sys.argv) > 1 else C2_DB
    out_qa = (
        Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data/reports/c2_independent_qa.json"
    )
    out_stats = (
        Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "data/reports/c2_feature_quality.json"
    )

    # ---------------------------------------------------------------- inputs unchanged
    observed = {rel: sha(ROOT / rel) for rel in PINS}
    check("immutable inputs unchanged (physical SHA-256)", observed == PINS, files=len(PINS))

    db = sqlite3.connect(":memory:", uri=True)
    db.execute(f"ATTACH DATABASE '{ro(G67)}' AS g")
    db.execute(f"ATTACH DATABASE '{ro(c2_path)}' AS f")
    meta = dict(db.execute("SELECT key, value FROM f.metadata"))
    check(
        "C2 store status COMPLETE and bound to the frozen inputs",
        meta.get("status") == "COMPLETE"
        and meta.get("g67_logical_sha256")
        == "114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc"
        and meta.get("p30_policy_fingerprint")
        == "ab383e9385aae27a19e27840598b3b355329324d3ed6cd2624185c94c53c6457"
        and meta.get("c1_contract_fingerprint")
        == "60473810d307bc07b8a4f70e70c7c378cf3ffb64e3a35aec77d4f3ac2f20c462"
        and json.loads(meta.get("pinned_inputs", "{}")) == PINS,
        status=meta.get("status"),
    )
    p30 = sorted(json.loads(MASK.read_text("utf-8"))["included_subject_ids"])
    db.execute("CREATE TEMP TABLE p30(subject_id TEXT PRIMARY KEY)")
    db.executemany("INSERT INTO p30 VALUES (?)", [(s,) for s in p30])

    # ---------------------------------------------------------------- split isolation
    membership = load_membership()
    split: dict[str, str] = {}
    with SPLIT.open(encoding="utf-8", newline="") as h:
        for row in csv.DictReader(h):
            if row["track"] == "en_es":
                split[row["student_ref"]] = row["split"]
    ledger = dict(db.execute("SELECT event_id, student_id FROM f.event_ledger"))
    all_tables_students = {
        s
        for t in ("event_ledger", "subject_history", "feature_rows", "pair_manifest", "model_rows")
        for (s,) in db.execute(f"SELECT DISTINCT student_id FROM f.{t}")
    }
    partitions = {p for (p,) in db.execute("SELECT DISTINCT project_partition FROM f.event_ledger")}
    check(
        "split isolation: every C2 event/student is PROJECT_TRAIN under Policy B",
        ledger == membership.students
        and all(split.get(s) == "train" for s in all_tables_students)
        and partitions == {"PROJECT_TRAIN"},
        events=len(ledger),
        students=len(all_tables_students),
        validation_or_test_students_present=sum(
            1 for s in all_tables_students if split.get(s) != "train"
        ),
        split_counts_en_es=dict(Counter(split.values())),
    )

    # ---------------------------------------------------------------- reconciliation
    src: dict[str, int] = {}
    src["attempts"], src["students"] = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT student_ref) FROM g.events"
    ).fetchone()
    src["no_candidate_events"], src["quarantined_events"] = db.execute(
        "SELECT SUM(route='NO_CANDIDATES'), SUM(route='INHERITED_STRUCTURAL_QUARANTINE') "
        "FROM g.events"
    ).fetchone()
    obs_q = (
        "SELECT COUNT(*), SUM(o.subject_id IN (SELECT subject_id FROM p30)), "
        "SUM(ps.primary_y IS NOT NULL AND o.subject_id IN (SELECT subject_id FROM p30)), "
        "SUM(ps.primary_y = 0 AND o.subject_id IN (SELECT subject_id FROM p30)), "
        "SUM(ps.primary_y = 1 AND o.subject_id IN (SELECT subject_id FROM p30)), "
        "SUM(ps.primary_y IS NOT NULL AND o.subject_id NOT IN (SELECT subject_id FROM p30)), "
        "SUM(ps.primary_y IS NULL) "
        "FROM g.observations o JOIN g.pattern_subjects ps USING(pattern_fp, subject_id)"
    )
    (
        src["observations"],
        src["p30_exposures"],
        src["p30_primary"],
        src["p30_correct"],
        src["p30_error"],
        src["primary_outside_p30"],
        src["without_primary"],
    ) = db.execute(obs_q).fetchone()
    c2c: dict[str, int] = {}
    c2c["attempts"], c2c["students"] = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT student_id) FROM f.event_ledger"
    ).fetchone()
    c2c["no_candidate_events"], c2c["quarantined_events"] = db.execute(
        "SELECT SUM(route='NO_CANDIDATES'), SUM(route='INHERITED_STRUCTURAL_QUARANTINE') "
        "FROM f.event_ledger"
    ).fetchone()
    (
        c2c["observations"],
        c2c["p30_exposures"],
        c2c["without_primary"],
        c2c["primary_outside_p30"],
    ) = db.execute(
        "SELECT COUNT(*), SUM(exposure_confirmed), SUM(primary_mask = 0), "
        "SUM(primary_mask = 1 AND p30_mask = 0) FROM f.subject_history"
    ).fetchone()
    c2c["p30_primary"], c2c["p30_correct"], c2c["p30_error"] = db.execute(
        "SELECT COUNT(*), SUM(y = 0), SUM(y = 1) FROM f.feature_rows"
    ).fetchone()
    check(
        "cardinality reconciliation G6.8/G7 source = C2 = frozen baseline",
        all(src[k] == c2c[k] == EXPECTED.get(k, src[k]) for k in src),
        source=src,
        c2=c2c,
        expected=EXPECTED,
    )
    exp_only = dict(
        db.execute(
            "SELECT COALESCE(raw_state, 'NONE'), COUNT(*) FROM f.subject_history "
            "WHERE exposure_confirmed = 1 AND primary_mask = 0 GROUP BY 1"
        ).fetchall()
    )
    src_exp_only = dict(
        db.execute(
            "SELECT COALESCE(ps.raw_state, 'NONE'), COUNT(*) FROM g.observations o "
            "JOIN g.pattern_subjects ps USING(pattern_fp, subject_id) "
            "WHERE o.subject_id IN (SELECT subject_id FROM p30) AND ps.primary_y IS NULL "
            "GROUP BY 1"
        ).fetchall()
    )
    check(
        "exposure-only P30 observations verified at source (approved predicate)",
        src_exp_only == exp_only == {"UNOBSERVED": 53896, "AMBIGUOUS": 9036},
        source=src_exp_only,
        c2=exp_only,
    )
    nonp30_missing = db.execute(
        "SELECT SUM(np5 = 1), SUM(np5 = 0) FROM f.subject_history "
        "WHERE primary_mask = 0 AND p30_mask = 0"
    ).fetchone()
    durations = dict(
        db.execute("SELECT duration_status, COUNT(*) FROM f.event_ledger GROUP BY 1").fetchall()
    )
    unplaced = db.execute(
        "SELECT COUNT(*) FROM f.event_ledger WHERE temporal_status <> 'PLACED'"
    ).fetchone()[0]
    groups = db.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT student_ref, days FROM g.events)"
    ).fetchone()[0]
    batches = db.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT student_id, causal_batch_index FROM f.event_ledger)"
    ).fetchone()[0]
    check(
        "durations, temporal positions and causal batches reconcile",
        durations == {"VALID": 522827, "IMPUTED_NEGATIVE_C1_1": 15, "MISSING_ORIGINAL": 12796}
        and unplaced == 0
        and groups == batches == 203570,
        durations=durations,
        unplaced_events=unplaced,
        student_day_batches=batches,
        p30_exposure_only_by_raw_state=exp_only,
        non_p30_without_primary_np5_and_other=list(nonp30_missing),
    )

    # ---------------------------------------------------------------- SQL re-derivation
    overlay_rows = list(csv.DictReader(OVERLAY.open(encoding="utf-8", newline="")))
    db.execute("CREATE TEMP TABLE ov(event_id TEXT PRIMARY KEY, seconds REAL)")
    db.executemany(
        "INSERT INTO ov VALUES (?,?)",
        [(r["event_id"], float(Decimal(r["imputed_response_seconds"]))) for r in overlay_rows],
    )
    db.executescript("""
        CREATE TEMP TABLE x AS
        SELECT e.student_ref AS s, o.subject_id AS c, e.days AS d, o.event_id AS ev,
               ps.primary_y AS y,
               CASE WHEN ov.seconds IS NOT NULL THEN ov.seconds
                    WHEN e.response_seconds >= 0 THEN e.response_seconds END AS dur,
               ov.seconds IS NOT NULL AS imp
        FROM g.observations o
        JOIN g.events e USING(event_id, pattern_fp)
        JOIN g.pattern_subjects ps USING(pattern_fp, subject_id)
        LEFT JOIN ov ON ov.event_id = o.event_id
        WHERE o.subject_id IN (SELECT subject_id FROM p30);
        CREATE TEMP TABLE grp AS
        SELECT s, c, d, COUNT(*) AS n_exp, COUNT(y) AS n_out, COALESCE(SUM(y), 0) AS n_err,
               COUNT(dur) AS n_dur, COALESCE(SUM(dur), 0.0) AS s_dur, SUM(imp) AS n_imp,
               CASE WHEN COUNT(y) = 1 THEN MAX(y) END AS v1
        FROM x GROUP BY s, c, d;
        CREATE TEMP TABLE og AS
        SELECT s, c, d, n_out, v1,
               LAG(n_out) OVER w AS pk, LAG(v1) OVER w AS pv,
               ROW_NUMBER() OVER w AS gi
        FROM grp WHERE n_out > 0
        WINDOW w AS (PARTITION BY s, c ORDER BY d);
        CREATE TEMP TABLE grp2 AS
        SELECT g.*, COALESCE(og.pk IS NOT NULL AND og.pk = 1 AND og.n_out = 1, 0) AS tv,
               COALESCE(og.pk = 1 AND og.n_out = 1 AND og.v1 <> og.pv, 0) AS ta,
               COALESCE(og.pk IS NOT NULL AND NOT (og.pk = 1 AND og.n_out = 1), 0) AS tx,
               og.gi IS NOT NULL AS is_og
        FROM grp g LEFT JOIN og USING(s, c, d);
        CREATE TEMP TABLE pre AS
        SELECT s, c, d,
            COALESCE(SUM(n_exp) OVER w, 0) AS p_exp, COALESCE(SUM(n_out) OVER w, 0) AS p_out,
            COALESCE(SUM(n_err) OVER w, 0) AS p_err, COALESCE(SUM(n_dur) OVER w, 0) AS p_dur,
            COALESCE(SUM(s_dur) OVER w, 0.0) AS p_sdur, COALESCE(SUM(n_imp) OVER w, 0) AS p_imp,
            COALESCE(SUM(tv) OVER w, 0) AS p_tv, COALESCE(SUM(ta) OVER w, 0) AS p_ta,
            COALESCE(SUM(tx) OVER w, 0) AS p_tx, COALESCE(SUM(is_og) OVER w, 0) AS p_og,
            LAG(d) OVER (PARTITION BY s, c ORDER BY d) AS last_d
        FROM grp2
        WINDOW w AS (PARTITION BY s, c ORDER BY d ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING);
        CREATE INDEX pre_key ON pre(s, c, d);
    """)
    pi = Fraction(110244, 1291189)
    pi_f = float(pi)
    loso = {
        s: (n, e)
        for s, n, e in db.execute("SELECT s, COUNT(y), COALESCE(SUM(y), 0) FROM x GROUP BY s")
    }
    rows = db.execute("""
        SELECT x.y, p.p_exp, p.p_out, p.p_err, p.p_dur, p.p_sdur, p.p_imp, p.p_tv, p.p_ta,
               p.p_tx, p.p_og, x.d - p.last_d, x.s,
               fr.y, fr.alpha, fr.alpha_loso, fr.e_star, fr.v_raw, fr.v_corrected, fr.t_raw,
               fr.n_exposures, fr.n_outcomes, fr.n_errors, fr.n_response_times,
               fr.n_imputed_response_times, fr.n_valid_transitions, fr.n_alternations,
               fr.n_tie_excluded_boundaries, fr.n_outcome_groups, fr.delta_days,
               fr.v_availability_reason, fr.t_availability_reason, fr.e_status, fr.alpha_status
        FROM x JOIN pre p USING(s, c, d)
        LEFT JOIN f.feature_rows fr
          ON fr.student_id = x.s AND fr.event_id = x.ev AND fr.subject_id = x.c
        WHERE x.y IS NOT NULL
    """)
    n_rows = missing = 0
    bad: Counter[str] = Counter()
    max_err: dict[str, float] = defaultdict(float)
    for r in rows:
        n_rows += 1
        if r[13] is None:
            missing += 1
            continue
        y, pe, po, perr, pd, psd, pim, ptv, pta, ptx, pog, dlt, s = r[:13]
        fy, fa, fal, fe, fv, fvc, ft, fne, fno, fnerr, fnd, fnim, fnv, fna, fnx, fog, fdl = r[13:30]
        vstat, tstat, estat, astat = r[30:]
        n_u, e_u = loso[s]
        exp_alpha = (perr + M * pi_f) / (po + M)
        exp_loso = (perr + M * float(Fraction(110244 - e_u, 1291189 - n_u))) / (po + M)
        exp_e = 0.0 if pe == 0 else 1 - 2 ** (-dlt / H)
        if po < 2:
            exp_v, exp_vs = 0.0, "COLD_START_N_LT_2"
        elif ptv == 0:
            exp_v, exp_vs = None, "V_UNAVAILABLE_NO_IDENTIFIABLE_TRANSITION"
        else:
            exp_v, exp_vs = pta / ptv, "AVAILABLE"
        exp_t = psd / pd if pd else None
        counters_ok = (fy, fne, fno, fnerr, fnd, fnim, fnv, fna, fnx, fog) == (
            y,
            pe,
            po,
            perr,
            pd,
            pim,
            ptv,
            pta,
            ptx,
            pog,
        )
        if not counters_ok:
            bad["counters"] += 1
        for name, got, want in (
            ("alpha", fa, exp_alpha),
            ("alpha_loso", fal, exp_loso),
            ("e_star", fe, exp_e),
        ):
            err = abs(got - want)
            max_err[name] = max(max_err[name], err)
            if err > TOL_ABS:
                bad[name] += 1
        if (fv is None) != (exp_v is None) or vstat != exp_vs:
            bad["v_availability"] += 1
        elif fv is not None and exp_v is not None:
            max_err["v"] = max(max_err["v"], abs(fv - exp_v))
            if abs(fv - exp_v) > TOL_ABS:
                bad["v"] += 1
        if exp_v is None:
            exp_vc = None
        elif po < 2:
            exp_vc = 0.0  # cold-start convention shared with V
        else:
            p = perr / po
            exp_vc = exp_v - 2 * p * (1 - p)
        if (fvc is None) != (exp_vc is None) or (
            fvc is not None and exp_vc is not None and abs(fvc - exp_vc) > TOL_ABS
        ):
            bad["v_corrected"] += 1
        if (ft is None) != (exp_t is None):
            bad["t_availability"] += 1
        elif ft is not None and exp_t is not None:
            rel = abs(ft - exp_t) / max(1.0, abs(exp_t))
            max_err["t_rel"] = max(max_err["t_rel"], rel)
            if rel > TOL_ABS:
                bad["t"] += 1
        if pe and (fdl is None or abs(fdl - dlt) > 1e-6 or fdl <= 0):
            bad["delta_days"] += 1
        if (estat == "FIRST_EXPOSURE") != (pe == 0) or (astat == "COLD_START_PRIOR") != (po == 0):
            bad["status"] += 1
    check(
        "independent SQL re-derivation reproduces every supervised feature row",
        missing == 0 and not bad and n_rows == EXPECTED["p30_primary"],
        rows_compared=n_rows,
        missing_in_c2=missing,
        mismatches=dict(bad),
        max_abs_error={k: v for k, v in max_err.items()},
        tolerance_abs=TOL_ABS,
    )

    # ---------------------------------------------------------------- atomicity on real data
    tied = db.execute("""
        SELECT COUNT(*) FROM (
          SELECT student_id, subject_id, causal_batch_index,
                 COUNT(DISTINCT printf('%.17g|%.17g|%s|%s', alpha, e_star,
                       COALESCE(printf('%.17g', v_raw), 'NA'),
                       COALESCE(printf('%.17g', t_raw), 'NA'))) AS k
          FROM f.feature_rows GROUP BY 1, 2, 3 HAVING k > 1)
    """).fetchone()[0]
    tied_groups = db.execute("""
        SELECT COUNT(*) FROM (SELECT 1 FROM f.feature_rows GROUP BY student_id, subject_id,
        causal_batch_index HAVING COUNT(*) > 1)
    """).fetchone()[0]
    future = db.execute("""
        SELECT COUNT(*) FROM f.feature_rows WHERE last_exposure_days IS NOT NULL
        AND last_exposure_days >= days
    """).fetchone()[0]
    check(
        "atomic batches: same student/subject/batch rows share one pre-batch state",
        tied == 0 and future == 0,
        tied_same_subject_batches=tied_groups,
        batches_with_divergent_features=tied,
        rows_with_non_prior_last_exposure=future,
    )

    # ---------------------------------------------------------------- hierarchy and union
    pair_total = db.execute(
        "SELECT COUNT(*), SUM(n_rows), SUM(n_exposures) FROM f.pair_manifest"
    ).fetchone()
    model_n = db.execute("SELECT COUNT(*) FROM f.model_rows").fetchone()[0]
    dup = db.execute(
        "SELECT COUNT(*) - COUNT(DISTINCT student_id || '|' || event_id || '|' || subject_id) "
        "FROM f.model_rows"
    ).fetchone()[0]
    order_ok = db.execute("""
        SELECT COUNT(*) FROM (SELECT row_id, ROW_NUMBER() OVER (ORDER BY student_id, subject_id,
        causal_batch_index, event_id) AS rn FROM f.model_rows) WHERE row_id <> rn
    """).fetchone()[0]
    pairs = db.execute(
        "SELECT student_id, subject_id FROM f.pair_manifest ORDER BY student_id, subject_id"
    ).fetchall()
    union = hashlib.sha256()
    for student, subject in pairs:
        for row in db.execute(
            "SELECT x.alpha, x.e_star, x.v, x.t, y.y FROM f.model_rows r "
            "JOIN f.model_x x USING(row_id) JOIN f.model_y y USING(row_id) "
            "WHERE r.student_id = ? AND r.subject_id = ? ORDER BY r.causal_batch_index, r.event_id",
            (student, subject),
        ):
            union.update(repr(row).encode())
    global_h = hashlib.sha256()
    for row in db.execute(
        "SELECT x.alpha, x.e_star, x.v, x.t, y.y FROM f.model_x x JOIN f.model_y y USING(row_id) "
        "ORDER BY row_id"
    ):
        global_h.update(repr(row).encode())
    pair_hash_bad = 0
    for student, subject, stored in db.execute(
        "SELECT student_id, subject_id, logical_sha256 FROM f.pair_manifest"
    ).fetchall():
        d = hashlib.sha256()
        for row in db.execute(
            "SELECT * FROM f.feature_rows WHERE student_id = ? AND subject_id = ? "
            "ORDER BY causal_batch_index, event_id",
            (student, subject),
        ):
            d.update(
                (json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            )
        pair_hash_bad += d.hexdigest() != stored
    real_pairs = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT s, c FROM x)").fetchone()[0]
    check(
        "global matrix = disjoint union of the student x subject datasets",
        union.hexdigest() == global_h.hexdigest()
        and dup == 0
        and order_ok == 0
        and pair_total[1] == model_n == EXPECTED["p30_primary"]
        and pair_total[2] == src["p30_exposures"]
        and pair_total[0] == real_pairs
        and pair_hash_bad == 0,
        pairs=pair_total[0],
        pairs_in_source=real_pairs,
        rows_in_pairs=pair_total[1],
        model_rows=model_n,
        duplicate_keys=dup,
        row_order_violations=order_ok,
        pair_hash_mismatches=pair_hash_bad,
        union_sha256=union.hexdigest(),
    )

    # ---------------------------------------------------------------- model projection QA
    cols = [r[1] for r in db.execute("PRAGMA f.table_info(model_x)")]
    pre = {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM f.preprocessing")}
    register = json.loads(
        (ROOT / "data/manifests/c2_residual_decisions_v1.json").read_text("utf-8")
    )
    dec = register["decisions"]
    include_all = dec["first_supervised_observation"] == "INCLUDE_COLD_START"
    where = "" if include_all else " AND n_outcomes > 0"
    t_avail = [
        v for (v,) in db.execute(f"SELECT t_raw FROM f.feature_rows WHERE t_raw IS NOT NULL{where}")
    ]
    # V fit population defined independently: n >= 2 prior outcomes and >= 1 valid transition.
    v_avail = [
        v
        for (v,) in db.execute(
            "SELECT v_raw FROM f.feature_rows WHERE n_outcomes >= 2 "
            f"AND n_valid_transitions >= 1{where}"
        )
    ]

    def centre(values: list[float], rule: str) -> float:
        if rule == "TRAIN_MEAN_OF_AVAILABLE":
            return math.fsum(values) / len(values)
        xs = sorted(values)
        k = len(xs) // 2
        return xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2

    t_mean = centre(t_avail, dec["t_unavailable_projection"])
    v_mean = centre(v_avail, dec["v_unavailable_projection"])
    alpha_col = (
        "alpha_loso" if dec["alpha_prior_training_rows"] == "LEAVE_ONE_STUDENT_OUT" else "alpha"
    )
    expected_rows = db.execute(
        f"SELECT COUNT(*) FROM f.feature_rows WHERE 1 = 1{where}"
    ).fetchone()[0]
    imputed = db.execute(
        "SELECT SUM(v_imputed), SUM(t_imputed), COUNT(*) FROM f.model_imputation"
    ).fetchone()
    v_zero_kept = db.execute(
        "SELECT COUNT(*) FROM f.model_x x JOIN f.model_rows r USING(row_id) "
        "JOIN f.feature_rows fr ON fr.student_id = r.student_id AND fr.event_id = r.event_id "
        "AND fr.subject_id = r.subject_id WHERE fr.n_outcomes < 2 AND x.v <> 0"
    ).fetchone()[0]
    proj_bad = db.execute(
        f"""
        SELECT SUM(x.alpha <> fr.{alpha_col}) + SUM(x.e_star <> fr.e_star)
             + SUM(x.v <> COALESCE(fr.v_raw, ?)) + SUM(x.t <> COALESCE(fr.t_raw, ?))
             + SUM(y.y <> fr.y) + SUM(i.v_imputed <> (fr.v_raw IS NULL))
             + SUM(i.t_imputed <> (fr.t_raw IS NULL))
        FROM f.model_rows r JOIN f.model_x x USING(row_id) JOIN f.model_y y USING(row_id)
        JOIN f.model_imputation i USING(row_id)
        JOIN f.feature_rows fr ON fr.student_id = r.student_id AND fr.event_id = r.event_id
             AND fr.subject_id = r.subject_id
        """,
        (v_mean, t_mean),
    ).fetchone()[0]
    bounds = db.execute("""
        SELECT SUM(alpha < 0 OR alpha > 1), SUM(e_star < 0 OR e_star > 1), SUM(v < 0 OR v > 1),
               SUM(t < 0), SUM(alpha IS NULL OR e_star IS NULL OR v IS NULL OR t IS NULL),
               SUM(typeof(alpha) <> 'real' OR typeof(e_star) <> 'real' OR typeof(v) <> 'real'
                   OR typeof(t) <> 'real')
        FROM f.model_x
    """).fetchone()
    finite = all(
        math.isfinite(v)
        for row in db.execute("SELECT alpha, e_star, v, t FROM f.model_x")
        for v in row
    )
    ys = dict(db.execute("SELECT y, COUNT(*) FROM f.model_y GROUP BY y").fetchall())
    check(
        "model projection: 4 finite columns in C1 order, binary y, approved train-only fills",
        cols == ["row_id", "alpha", "e_star", "v", "t"]
        and "r" not in cols
        and json.loads(meta["model_features"]) == ["alpha", "e_star", "v", "t"]
        and proj_bad == 0
        and not any(bounds)
        and finite
        and set(ys) == {0, 1}
        and pre["t_imputation"]["fill_value"] == t_mean
        and abs(pre["v_imputation"]["fill_value"] - v_mean) <= 1e-12
        and pre["t_imputation"]["n_fit_values"] == len(t_avail)
        and pre["v_imputation"]["n_fit_values"] == len(v_avail)
        and pre["alpha_column"] == alpha_col
        and pre["pi_train"] == float(pi)
        and imputed[2] == expected_rows
        and v_zero_kept == 0,
        columns=cols[1:],
        decisions=dec,
        projection_mismatches=proj_bad,
        bound_violations=list(bounds),
        y_counts=ys,
        model_rows=imputed[2],
        v_imputed_rows=imputed[0],
        t_imputed_rows=imputed[1],
        cold_start_v_zero_changed=v_zero_kept,
        t_fill=t_mean,
        t_fill_rule=dec["t_unavailable_projection"],
        t_fit_n=len(t_avail),
        v_fill=v_mean,
        v_fill_rule=dec["v_unavailable_projection"],
        v_fit_n=len(v_avail),
        alpha_column=alpha_col,
        pi_train=float(pi),
    )

    # ---------------------------------------------------------------- preprocessing isolation
    loso_bad = 0
    for student, n_u, e_u, prior in db.execute(
        "SELECT student_id, n_outcomes, n_errors, prior_loso FROM f.student_prior"
    ).fetchall():
        loso_bad += (n_u, e_u) != loso.get(student, (0, 0)) or prior != float(
            Fraction(110244 - e_u, 1291189 - n_u)
        )
    rng = random.Random(20261129)
    sample = rng.sample(sorted(loso), 50)

    def loso_prior(total_e: int, total_n: int, own_e: int, own_n: int) -> Fraction:
        return Fraction(total_e - own_e, total_n - own_n)

    # Flipping k of u's own outcomes moves the total and u's count together: pi_-u is unchanged.
    invariant = all(
        loso_prior(110244, 1291189, loso[s][1], loso[s][0])
        == loso_prior(110244 + k, 1291189, loso[s][1] + k, loso[s][0])
        for s in sample
        for k in (-min(1, loso[s][1]), 1 if loso[s][1] < loso[s][0] else 0)
    )
    check(
        "preprocessing isolation: priors and fills fitted on PROJECT_TRAIN only",
        loso_bad == 0 and invariant and partitions == {"PROJECT_TRAIN"},
        students_checked=len(loso),
        loso_mismatches=loso_bad,
        note="pi_-u excludes every outcome of u; fills use PROJECT_TRAIN feature rows only",
    )

    # ---------------------------------------------------------------- restricted data
    tracked = subprocess.run(
        ["git", "ls-files", "data/processed"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3"],
        cwd=ROOT,
    ).returncode
    check(
        "restricted stores are git-ignored and untracked",
        not tracked and ignored == 0,
        tracked_processed_files=len(tracked),
    )

    # ---------------------------------------------------------------- statistics
    stats: dict[str, Any] = {"schema": "c2-feature-quality-v1"}
    feat_rows = db.execute("""
        SELECT r.subject_id, x.alpha, x.e_star, x.v, x.t, y.y, i.v_imputed, i.t_imputed,
               fr.n_outcomes, fr.v_availability_reason, fr.t_availability_reason, fr.e_status,
               fr.v_corrected, fr.v_raw, fr.t_raw
        FROM f.model_rows r JOIN f.model_x x USING(row_id) JOIN f.model_y y USING(row_id)
        JOIN f.model_imputation i USING(row_id)
        JOIN f.feature_rows fr ON fr.student_id = r.student_id AND fr.event_id = r.event_id
             AND fr.subject_id = r.subject_id
    """).fetchall()
    names = ["alpha", "e_star", "v", "t"]
    cols_v = {n: [r[i + 1] for r in feat_rows] for i, n in enumerate(names)}
    stats["global"] = {
        "rows": len(feat_rows),
        "error_prevalence": sum(r[5] for r in feat_rows) / len(feat_rows),
        "model_features": {n: quantiles(cols_v[n]) for n in names},
        "factual_available": {
            "v_raw": quantiles([r[13] for r in feat_rows if r[13] is not None]),
            "t_raw": quantiles([r[14] for r in feat_rows if r[14] is not None]),
            "v_corrected": quantiles([r[12] for r in feat_rows if r[12] is not None]),
        },
        "availability": {
            "v": dict(Counter(r[9] for r in feat_rows)),
            "t": dict(Counter(r[10] for r in feat_rows)),
            "e_star": dict(Counter(r[11] for r in feat_rows)),
            "alpha_cold_start_rows": sum(1 for r in feat_rows if r[8] == 0),
        },
        "imputation": {
            "v_imputed_rows": sum(r[6] for r in feat_rows),
            "t_imputed_rows": sum(r[7] for r in feat_rows),
        },
        "pearson_correlation": {
            f"{a}~{b}": pearson(cols_v[a], cols_v[b])
            for i, a in enumerate(names)
            for b in names[i + 1 :]
        },
    }
    by_subject: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    by_band: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    for r in feat_rows:
        by_subject[r[0]].append(r)
        by_band[band(r[8])].append(r)

    def summary(group: list[tuple[Any, ...]]) -> dict[str, Any]:
        return {
            "rows": len(group),
            "error_prevalence": sum(r[5] for r in group) / len(group),
            "mean": {
                n: math.fsum(r[i + 1] for r in group) / len(group) for i, n in enumerate(names)
            },
            "v_unavailable_share": sum(r[6] for r in group) / len(group),
            "t_unavailable_share": sum(r[7] for r in group) / len(group),
            "first_exposure_share": sum(r[11] == "FIRST_EXPOSURE" for r in group) / len(group),
            "alpha_cold_start_share": sum(r[8] == 0 for r in group) / len(group),
        }

    stats["by_subject"] = {k: summary(v) for k, v in sorted(by_subject.items())}
    stats["by_prior_outcome_band"] = {k: summary(v) for k, v in sorted(by_band.items())}
    lengths = [n for (n,) in db.execute("SELECT n_rows FROM f.pair_manifest WHERE n_rows > 0")]
    stats["pair_history_lengths"] = quantiles([float(x) for x in lengths])
    stats["pairs_by_rows_band"] = dict(Counter(band(n) for n in lengths))
    stats["pairs_exposure_only"] = db.execute(
        "SELECT COUNT(*) FROM f.pair_manifest WHERE n_rows = 0"
    ).fetchone()[0]
    stats["students_rows"] = quantiles(
        [float(n) for (n,) in db.execute("SELECT COUNT(*) FROM f.feature_rows GROUP BY student_id")]
    )
    stats["note"] = "Data-quality diagnostics only; not used for model or hyperparameter selection."

    result = {
        "schema": "c2-independent-qa-v1",
        "result": "PASS" if all(c["result"] == "PASS" for c in checks) else "FAIL",
        "c2_store_logical_sha256": meta.get("logical_sha256"),
        "c2_factual_logical_sha256": meta.get("factual_logical_sha256"),
        "c2_model_logical_sha256": meta.get("model_logical_sha256"),
        "independence": "SQL window re-derivation from G6.7; no C2 engine/materializer import",
        "checks": checks,
    }
    out_qa.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    out_stats.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(result["result"], sum(c["result"] == "PASS" for c in checks), "/", len(checks))


if __name__ == "__main__":
    main()
