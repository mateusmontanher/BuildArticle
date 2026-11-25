"""G5.3 longitudinal support from the training-student exposure matrix (exposure counts only; no outcome).

n[u,c] = number of training events of student u whose prompt carries subject c. It is an exposure count, not a count
of correct answers, errors, mastered concepts or independent supervised observations. A multilabel event adds 1 to
every subject it carries but stays one event.

Chronology: within a student, events are ordered by the provider's ``original_event_order`` (file order); the
``days`` field (fractional days since the learner's first event) must be non-decreasing along it and ties are
counted, never broken by invention. Active day = floor(days).
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.coverage import describe
from buildarticle.data.c064.g5.dataset import Data


@dataclass
class Pair:
    n: int = 0
    items: set[str] = field(default_factory=set)
    days: set[int] = field(default_factory=set)
    first: float = math.inf
    last: float = -math.inf
    positions: list[int] = field(default_factory=list)
    times: list[float] = field(default_factory=list)


@dataclass
class Exposure:
    students: list[str]
    seq_len: dict[str, int]
    pairs: dict[str, dict[str, Pair]]  # subject -> student -> Pair
    provider_train_counts: dict[str, Counter[str]]  # subject -> student -> n restricted to original_split == train
    chronology: dict[str, Any]
    distinct_items_per_student: dict[str, int]


def build(d: Data) -> Exposure:
    a1 = d.ann["A1"].subjects
    per_student: dict[str, list[Any]] = defaultdict(list)
    for e in d.slam.events:
        per_student[e.student_id].append(e)
    pairs: dict[str, dict[str, Pair]] = {s: {} for s in d.tax.ids}
    ptc: dict[str, Counter[str]] = {s: Counter() for s in d.tax.ids}
    violations = ties = dup_order = 0
    precision: Counter[int] = Counter()
    seq_len: dict[str, int] = {}
    distinct_items: dict[str, int] = {}
    for u in sorted(per_student):
        evs = sorted(per_student[u], key=lambda e: (e.order, e.event_id))
        seq_len[u] = len(evs)
        distinct_items[u] = len({e.item for e in evs})
        orders = [e.order for e in evs]
        dup_order += len(orders) - len(set(orders))
        for i, e in enumerate(evs):
            if i and e.days < evs[i - 1].days:
                violations += 1
            if i and e.days == evs[i - 1].days:
                ties += 1
            txt = repr(e.days)
            precision[len(txt.split(".")[1]) if "." in txt else 0] += 1
            for s in a1[e.prompt_key]:
                p = pairs[s].setdefault(u, Pair())
                p.n += 1
                p.items.add(e.item)
                p.days.add(math.floor(e.days))
                p.first = min(p.first, e.days)
                p.last = max(p.last, e.days)
                p.positions.append(i)
                p.times.append(e.days)
                if e.original_split == "train":
                    ptc[s][u] += 1
    chronology = {
        "ordering": "within student: original_event_order ascending (provider file order), event_id as a final "
        "deterministic tie-break (never needed: duplicate orders = " + str(dup_order) + ")",
        "days_decreasing_along_order": violations,
        "consecutive_equal_days_ties": ties,
        "tie_share_of_events": c.ratio(ties, len(d.slam.events)),
        "days_missing": 0,
        "days_decimal_places_distribution": dict(sorted(precision.items())),
        "day_boundary": c.CONFIG["day_boundary"],
        "timestamp_unit": "fractional days since the learner's first event (provider field 'days'); no clock time zone",
    }
    return Exposure(sorted(per_student), seq_len, pairs, ptc, chronology, distinct_items)


def _neff(counts: list[int]) -> float | None:
    tot = sum(counts)
    sq = sum(x * x for x in counts)
    return None if sq == 0 else tot * tot / sq


def _top_share(counts: list[int], frac: float, population: int) -> float | None:
    tot = sum(counts)
    if tot == 0:
        return None
    k = max(1, math.ceil(frac * population))
    return sum(sorted(counts, reverse=True)[:k]) / tot


def horizon_support(pairs: dict[str, Pair], seq_len: dict[str, int], h: int) -> dict[str, int]:
    """Positions t (any event of the student) whose next H events include >= 1 exposure to the subject.

    ``with_history`` additionally requires an exposure at or before t. Counts are of potential future exposure
    opportunities only; no outcome or target is constructed.
    """
    any_pos = hist_pos = students_any = students_hist = 0
    for u, p in pairs.items():
        L = seq_len[u]
        intervals = sorted((max(0, q - h), q - 1) for q in p.positions if q - 1 >= 0)
        merged: list[list[int]] = []
        for a, b in intervals:
            if merged and a <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        n_any = sum(min(b, L - 1) - a + 1 for a, b in merged if a <= L - 1)
        first = min(p.positions)
        n_hist = sum(max(0, min(b, L - 1) - max(a, first) + 1) for a, b in merged)
        any_pos += n_any
        hist_pos += n_hist
        students_any += n_any > 0
        students_hist += n_hist > 0
    return {
        "positions_with_future_exposure": any_pos,
        "positions_with_prior_and_future_exposure": hist_pos,
        "students_with_future_exposure_position": students_any,
        "students_with_prior_and_future_exposure_position": students_hist,
    }


def summaries(d: Data, ex: Exposure) -> dict[str, list[dict[str, Any]]]:
    n_students = len(ex.students)
    expo, temporal, conc, horizon = [], [], [], []
    for s in d.tax.ids:
        pr = ex.pairs[s]
        counts_all = [pr[u].n if u in pr else 0 for u in ex.students]
        exposed = [x for x in counts_all if x > 0]
        row: dict[str, Any] = {"subject_id": s, "population_students": n_students}
        for k in c.CONFIG["exposure_thresholds"]:
            row[f"students_ge_{k}_exposures"] = sum(1 for x in exposed if x >= k)
        for k in (2, 5, 10):
            row[f"provider_train_only_students_ge_{k}"] = sum(1 for x in ex.provider_train_counts[s].values() if x >= k)
        da = describe(counts_all)
        dc = describe(exposed)
        row |= {f"all_{k}": v for k, v in da.items() if k != "n"}
        row["zero_exposure_share"] = c.ratio(n_students - len(exposed), n_students)
        row["exposed_students"] = len(exposed)
        row |= {f"exposed_{k}": v for k, v in dc.items() if k != "n"}
        row["denominators"] = f"all_*: {n_students} training students (zeros included); exposed_*: {len(exposed)} exposed students"
        expo.append(row)

        days = [len(p.days) for p in pr.values()]
        items = [len(p.items) for p in pr.values()]
        dur = [p.last - p.first for p in pr.values()]
        gaps = [b - a for p in pr.values() for a, b in zip(p.times, p.times[1:], strict=False)]
        tot_n = sum(p.n for p in pr.values())
        t: dict[str, Any] = {"subject_id": s, "exposed_students": len(pr)}
        for k in c.CONFIG["active_day_thresholds"]:
            t[f"students_ge_{k}_active_days"] = sum(1 for x in days if x >= k)
        dd, di, du, dg = describe(days), describe(items), describe(dur), describe(gaps)
        t |= {
            "active_days_median": dd["q50"],
            "active_days_mean": dd["mean"],
            "distinct_exercises_median": di["q50"],
            "distinct_exercises_mean": di["mean"],
            "first_exposure_day_median": describe([p.first for p in pr.values()])["q50"],
            "last_exposure_day_median": describe([p.last for p in pr.values()])["q50"],
            "observed_duration_days_median": du["q50"],
            "observed_duration_days_q90": du["q90"],
            "inter_exposure_interval_days_median": dg["q50"],
            "inter_exposure_interval_days_q90": dg["q90"],
            "inter_exposure_intervals": dg["n"],
            "zero_day_intervals_share": c.ratio(sum(1 for g in gaps if g == 0), len(gaps)),
            "repeated_item_exposure_share": c.ratio(tot_n - sum(items), tot_n),
            "denominators": f"{len(pr)} exposed students; {len(gaps)} consecutive within-student exposure intervals; "
            f"{tot_n} exposures",
        }
        temporal.append(t)

        neff = _neff(counts_all)
        tot = sum(counts_all)
        conc.append(
            {
                "subject_id": s,
                "total_exposures": tot,
                "exposed_students": len(exposed),
                "n_eff_concentration": neff,
                "n_eff_over_exposed_students": c.ratio(neff, len(exposed)) if neff is not None else None,
                "top1pct_students_share": _top_share(counts_all, 0.01, n_students),
                "top5pct_students_share": _top_share(counts_all, 0.05, n_students),
                "top10pct_students_share": _top_share(counts_all, 0.10, n_students),
                "convention": f"top k% = the ceil(k% x {n_students}) most exposed training students; N_eff = "
                "(sum n)^2 / sum n^2 over all training students; NA when the subject has no exposure",
            }
        )
        hrow: dict[str, Any] = {"subject_id": s}
        for h in c.CONFIG["horizons"]:
            hs = horizon_support(pr, ex.seq_len, h)
            hrow |= {f"H{h}_{k}": v for k, v in hs.items()}
        hrow["denominator"] = f"{sum(ex.seq_len.values())} chronological positions of {n_students} training students"
        hrow["scope"] = "available future exposure opportunities only; NOT evaluable targets, NOT outcome availability"
        horizon.append(hrow)
    return {"exposure": expo, "temporal": temporal, "concentration": conc, "horizon": horizon}


def flag_limited_diversity(conc: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Subjects with many exposures but concentrated on few students (exploratory rule)."""
    out = []
    for r in conc:
        if r["total_exposures"] >= 1000 and r["top10pct_students_share"] is not None and (
            r["top10pct_students_share"] >= 0.5 or (r["n_eff_over_exposed_students"] or 1) < 0.25
        ):
            out.append({k: r[k] for k in ("subject_id", "total_exposures", "exposed_students", "n_eff_concentration",
                                           "top10pct_students_share")})
    return out


def student_distribution(ex: Exposure) -> dict[str, Any]:
    return {
        "events_per_student": describe(list(ex.seq_len.values())),
        "distinct_exercises_per_student": describe(list(ex.distinct_items_per_student.values())),
        "denominator": f"{len(ex.students)} training students",
    }
