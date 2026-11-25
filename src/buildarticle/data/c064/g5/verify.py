"""Independent verification of G5 (standard library + read-only SQLite only).

This module deliberately does NOT import any other G5 module: paths are re-declared, raw files are re-parsed with
separately written logic and the results are compared with the sanitized tables produced by the analysis path.

    python -m buildarticle.data.c064.g5.verify
"""

import csv
import gzip
import hashlib
import json
import math
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
G1 = ROOT / "data/processed/m1_1_c064_g1"
STORE = ROOT / "data/processed/m1_1_c064_scale/production/production_store.sqlite"
G5 = ROOT / "data/processed/m1_1_c064_g5"
SAN = G5 / "sanitized"
TOL = 1e-6


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rd(name: str) -> list[dict[str, str]]:
    with (SAN / name).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def num(x: str) -> float | None:
    return None if x in ("NA", "") else float(x)


class Checks:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def eq(self, name: str, expected: Any, got: Any, what: str = "") -> None:
        if isinstance(expected, float) or isinstance(got, float):
            ok = (expected is None and got is None) or (
                expected is not None and got is not None and abs(float(expected) - float(got)) <= TOL * max(1.0, abs(float(got)))
            )
        else:
            ok = expected == got
        self.rows.append({"check": name, "detail": what, "analysis_value": expected, "independent_value": got, "pass": ok})


def annotations(cx: sqlite3.Connection, phase: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for pk, rec in cx.execute(
        "SELECT units.prompt_key, cache.record FROM cache, units WHERE units.cache_key = cache.cache_key "
        "AND units.phase = ? AND units.pass_kind = 'primary' AND units.status = 'VALIDATED'", (phase,)
    ):
        out[pk] = {s["subject_id"] for s in json.loads(rec)["subjects"]}
    return out


def main() -> int:
    ck = Checks()
    cx = sqlite3.connect("file:" + str(STORE).replace("\\", "/") + "?mode=ro", uri=True)
    a1, a2 = annotations(cx, "A1"), annotations(cx, "A2")

    # ---------------------------------------------------------------- raw training events (allowlisted fields)
    seq: dict[str, list[tuple[int, float, str, str, str]]] = defaultdict(list)
    with gzip.open(G1 / "slam/events/slam_events_train.csv.gz", "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            seq[r["student_id"]].append((int(r["original_event_order"]), float(r["days"]), r["canonical_item_hash"],
                                         r["prompt_key"], r["original_split"]))
    n_events = sum(len(v) for v in seq.values())
    items = {e[2]: e[3] for v in seq.values() for e in v}
    base = json.loads((SAN / "baseline_integrity.json").read_text(encoding="utf-8"))
    inv = base["inventory"]["actual"]
    ck.eq("population.events", inv["A1"]["training_events"], n_events)
    ck.eq("population.students", inv["A1"]["training_students"], len(seq))
    ck.eq("population.slam_exercises", inv["A1"]["canonical_exercises"], len(items))
    ck.eq("population.slam_prompts", inv["A1"]["validated_prompts"], len(a1))
    ck.eq("population.staple_prompts", inv["A2"]["validated_prompts"], len(a2))
    ck.eq("population.slam_none", inv["A1"]["valid_none"], sum(1 for v in a1.values() if not v))
    ck.eq("population.staple_none", inv["A2"]["valid_none"], sum(1 for v in a2.values() if not v))
    split = Counter(e[4] for v in seq.values() for e in v)
    ck.eq("partition.provider_dev_test_events", base["partition_audit"]["training_events_from_provider_dev_or_test"],
          split["dev"] + split["test"])

    # ---------------------------------------------------------------- subject frequencies
    cov = {r["subject_id"]: r for r in rd("subject_coverage.csv")}
    p_cnt = Counter(s for v in a1.values() for s in v)
    i_cnt = Counter(s for pk in items.values() for s in a1[pk])
    e_cnt: Counter[str] = Counter()
    stud: dict[str, set[str]] = defaultdict(set)
    for u, v in seq.items():
        for e in v:
            for s in a1[e[3]]:
                e_cnt[s] += 1
                stud[s].add(u)
    sp_cnt = Counter(s for v in a2.values() for s in v)
    for s, r in cov.items():
        ck.eq("coverage.slam_prompts", int(r["slam_prompts"]), p_cnt[s], s)
        ck.eq("coverage.slam_exercises", int(r["slam_exercises"]), i_cnt[s], s)
        ck.eq("coverage.slam_events", int(r["slam_events"]), e_cnt[s], s)
        ck.eq("coverage.slam_students", int(r["slam_students"]), len(stud[s]), s)
        ck.eq("coverage.staple_prompts", int(r["staple_prompts"]), sp_cnt[s], s)

    # ---------------------------------------------------------------- exposure, temporal support, concentration
    n_uc: dict[str, Counter[str]] = defaultdict(Counter)
    days_uc: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for u, v in seq.items():
        for e in v:
            for s in a1[e[3]]:
                n_uc[s][u] += 1
                days_uc[s][u].add(int(math.floor(e[1])))
    ex = {r["subject_id"]: r for r in rd("student_subject_exposure_summary.csv")}
    tp = {r["subject_id"]: r for r in rd("temporal_support.csv")}
    cc = {r["subject_id"]: r for r in rd("exposure_concentration.csv")}
    for s in cov:
        for k in (1, 2, 3, 5, 10, 20):
            ck.eq(f"exposure.students_ge_{k}", int(ex[s][f"students_ge_{k}_exposures"]), sum(1 for x in n_uc[s].values() if x >= k), s)
        for k in (2, 3, 5):
            ck.eq(f"temporal.students_ge_{k}_days", int(tp[s][f"students_ge_{k}_active_days"]),
                  sum(1 for x in days_uc[s].values() if len(x) >= k), s)
        vals = list(n_uc[s].values())
        tot, sq = sum(vals), sum(x * x for x in vals)
        ck.eq("concentration.n_eff", num(cc[s]["n_eff_concentration"]), (tot * tot / sq) if sq else None, s)
        k10 = math.ceil(0.10 * len(seq))
        ck.eq("concentration.top10", num(cc[s]["top10pct_students_share"]),
              (sum(sorted(vals, reverse=True)[:k10]) / tot) if tot else None, s)

    # ---------------------------------------------------------------- horizon H=1 by a different (direct) algorithm
    hz = {r["subject_id"]: r for r in rd("horizon_exposure_support.csv")}
    h1_any: Counter[str] = Counter()
    h1_hist: Counter[str] = Counter()
    for v in seq.values():
        evs = sorted(v)
        seen: set[str] = set()
        for t in range(len(evs) - 1):
            seen |= a1[evs[t][3]]
            for s in a1[evs[t + 1][3]]:
                h1_any[s] += 1
                if s in seen:
                    h1_hist[s] += 1
    for s in cov:
        ck.eq("horizon.H1_positions", int(hz[s]["H1_positions_with_future_exposure"]), h1_any[s], s)
        ck.eq("horizon.H1_positions_with_history", int(hz[s]["H1_positions_with_prior_and_future_exposure"]), h1_hist[s], s)

    # ---------------------------------------------------------------- pairwise co-occurrence (prompt level, both corpora)
    for corpus, ann, fname in (("SLAM", a1, "cooccurrence_SLAM_prompt.csv"), ("STAPLE", a2, "cooccurrence_STAPLE_prompt.csv")):
        joint: Counter[tuple[str, str]] = Counter()
        single = Counter(s for subs in ann.values() for s in subs)
        for subs in ann.values():
            ls = sorted(subs)
            for i in range(len(ls)):
                for j in range(i + 1, len(ls)):
                    joint[(ls[i], ls[j])] += 1
        for r in rd(fname):
            a, b = r["subject_a"], r["subject_b"]
            n11 = joint[(a, b)]
            ck.eq(f"cooccurrence.{corpus}.joint", int(r["joint"]), n11, f"{a}|{b}")
            den = single[a] + single[b] - n11
            ck.eq(f"cooccurrence.{corpus}.jaccard", num(r["jaccard"]), (n11 / den) if den else None, f"{a}|{b}")

    # ---------------------------------------------------------------- scenario B recomputed from raw exposure + reliability flags
    sc = json.loads((SAN / "proposed_eligibility_scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    rel = {r["subject_id"]: r for r in rd("subject_reliability.csv")}
    for name, smin, emin, dmin in (("A_permissive", 25, 2, 2), ("B_intermediate", 100, 5, 3)):
        blocked = {"SEMANTIC_REVIEW_REQUIRED"} if name == "B_intermediate" else set()
        train = sorted(
            s for s in cov
            if sum(1 for u, x in n_uc[s].items() if x >= emin and len(days_uc[s][u]) >= dmin) >= smin
            and rel[s].get("SLAM_reliability_flag") not in blocked
        )
        ck.eq(f"scenario.{name}.training_candidates", sc[name]["training_candidates"], train)
        tr = set(train)
        covered_events = sum(1 for v in seq.values() for e in v if a1[e[3]] & tr)
        ck.eq(f"scenario.{name}.event_coverage", sc[name]["training_coverage"]["event_coverage"], covered_events / n_events)

    # ---------------------------------------------------------------- sampling plan sizes and probabilistic selection
    plan = json.loads((G5 / "restricted/sampling_manifest_restricted.json").read_text(encoding="utf-8"))
    for ph, ann in (("A1", a1), ("A2", a2)):
        sp = plan["samples"][ph]
        ranked = sorted(ann, key=lambda k: hashlib.sha256(f"{plan['seed']}|A:{ph}|{k}".encode()).hexdigest())[:100]
        ck.eq(f"sampling.{ph}.A_selection", sp["A_probabilistic"]["keys"], ranked)
        bkeys = [k for slot in sp["B_targeted"]["slots"].values() for k in slot]
        ck.eq(f"sampling.{ph}.B_unique_and_capped", True, len(bkeys) == len(set(bkeys)) and len(bkeys) <= 60)
        ck.eq(f"sampling.{ph}.B_disjoint_from_A_and_C", True,
              not (set(bkeys) & (set(sp["A_probabilistic"]["keys"]) | set(sp["C_known_g4"]["keys"]))))
    known = {pk for (pk,) in cx.execute("SELECT prompt_key FROM g4_recovery UNION SELECT prompt_key FROM semantic_alerts")}
    ck.eq("sampling.C_is_all_known_g4_cases", sorted(known),
          sorted(plan["samples"]["A1"]["C_known_g4"]["keys"] + plan["samples"]["A2"]["C_known_g4"]["keys"]))
    ck.eq("sampling.unique_requests", plan["unique_review_requests"], len(plan["review_requests"]))

    # ---------------------------------------------------------------- review agreement from raw worker outputs
    ledger = [json.loads(x) for x in (G5 / "review_ledger.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rev: dict[str, set[str]] = {}
    for bdir in sorted({r["batch_id"] for r in ledger}):
        by_item = {r["item_id"]: r["request"] for r in ledger if r["batch_id"] == bdir}
        for line in (G5 / "review_runs" / bdir / "output.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                rq = by_item.get(o.get("item_id"))
                if rq is not None and rq not in rev:
                    rev[rq] = {s["subject_id"] for s in o["subjects"]}
    ck.eq("review.outputs_parsed", len(plan["review_requests"]), len(rev))
    agg = {(x["corpus"], x["stratum"]): x for x in json.loads((SAN / "semantic_audit_aggregates.json").read_text(encoding="utf-8"))["strata"]}
    for ph, corpus, ann in (("A1", "SLAM", a1), ("A2", "STAPLE", a2)):
        keys = plan["samples"][ph]["A_probabilistic"]["keys"]
        ex_ = sum(1 for k in keys if ann[k] == rev[f"{ph}:{k}"])
        jac = [1.0 if not (ann[k] | rev[f"{ph}:{k}"]) else len(ann[k] & rev[f"{ph}:{k}"]) / len(ann[k] | rev[f"{ph}:{k}"]) for k in keys]
        ck.eq(f"review.{corpus}.A.exact", agg[(corpus, "A_probabilistic")]["exact_set_agreement"], ex_ / len(keys))
        ck.eq(f"review.{corpus}.A.mean_jaccard", agg[(corpus, "A_probabilistic")]["mean_jaccard"], sum(jac) / len(jac))
    usage = Counter(r["kind"] for r in ledger)
    ck.eq("review.budget_within_ceiling", True, usage["primary"] <= 338 and usage["retry"] <= 338 and len(ledger) <= 676)

    # ---------------------------------------------------------------- protected artefact fingerprints
    fp = base["fingerprints"]
    ck.eq("protected.g4_bundle_sha256", "eaf84c661aaa4b68b393a495911066751fa801f9c9ec940e0e864826689cb02c",
          sha_file(ROOT / "data/reports/m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip"))
    ck.eq("protected.production_store_unchanged", fp["production_store_sha256"], sha_file(STORE))
    ck.eq("protected.slam_train_events_unchanged", fp["slam_train_events_sha256"], sha_file(G1 / "slam/events/slam_events_train.csv.gz"))
    ck.eq("protected.staple_bank_unchanged", fp["staple_bank_sha256"], sha_file(G1 / "staple/staple_en_pt_exercise_bank.jsonl.gz"))
    pm = json.loads((ROOT / "data/manifests/c064_scale_production_manifest.json").read_text(encoding="utf-8"))
    ck.eq("protected.production_manifest_fp",
          "217a0c55c4b803b873f65c9337f80c5849590fb8c745cf00994506278fd32a40",
          hashlib.sha256(json.dumps(pm["semantic"], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest())
    rev_rows = cx.execute("SELECT count(*) FROM record_revisions").fetchone()[0]
    ck.eq("protected.record_revisions_unchanged", 1, rev_rows)
    cx.close()

    out = G5 / "sanitized/independent_verification.csv"
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check", "detail", "analysis_value", "independent_value", "pass"], lineterminator="\n")
        w.writeheader()
        for r in ck.rows:
            def show(v: Any, check: str = r["check"]) -> Any:
                if isinstance(v, list) and check.startswith("sampling."):  # prompt keys are restricted: digest only
                    return f"sha256:{hashlib.sha256(json.dumps(v).encode()).hexdigest()} (n={len(v)})"
                return json.dumps(v) if isinstance(v, list) else v

            w.writerow({k: (show(v) if k in ("analysis_value", "independent_value") else v) for k, v in r.items()})
    groups = Counter(r["check"].split(".")[0] for r in ck.rows)
    failed = [r for r in ck.rows if not r["pass"]]
    summary = {"checks": len(ck.rows), "passed": len(ck.rows) - len(failed), "failed": len(failed),
               "by_group": dict(sorted(groups.items())), "first_failures": failed[:10],
               "not_independently_verified": [
                   "horizon support for H=5 and H=10 (only H=1 is recomputed with a different algorithm)",
                   "per-pair temporal medians (durations, intervals) and repeated-item shares",
                   "event- and exercise-level co-occurrence tables (prompt level is recomputed)",
                   "SVD spectra and redundancy flags (derived from the verified co-occurrence counts)",
                   "executor adjudication categories (a judgement, not a computation)",
                   "scenario C (concentration gate) and union coverage beyond scenarios A and B",
               ]}
    (G5 / "sanitized/independent_verification_summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "first_failures"} | {"first_failures": failed[:5]}, indent=1, default=str))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
