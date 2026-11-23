"""C0.6.3 metrics: standard library only, no network, no repository imports.

This exact file is shipped in the review bundle (``code/metrics_core.py``) and driven by
``code/reproduce_offline.py`` so that every number in the report can be recomputed from the raw outputs.
"""

import csv
import json
import math
import random
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

ZERO_TAG_STATUSES = ("none", "out_of_taxonomy")
BOOTSTRAP_SEED = 20261123
BOOTSTRAP_N = 10000


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def norm(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"\s+", " ", folded).strip()


def tagset(rec: dict[str, Any]) -> frozenset[str]:
    return frozenset(t["subject_id"] for t in rec["all_tags"])


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def length_bucket(n_tokens: int) -> str:
    return "short(<=3)" if n_tokens <= 3 else "medium(4-5)" if n_tokens <= 5 else "long(>=6)"


def mean(xs: Iterable[float]) -> float | None:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def rate(n: int, d: int) -> float | None:
    return n / d if d else None


# --------------------------------------------------------------------------- per-arm statistics


def arm_stats(
    item_ids: list[str], p1: dict[str, dict[str, Any]], p2: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    ids = [i for i in item_ids if i in p1 and i in p2]
    s1 = Counter(p1[i]["classification_status"] for i in ids)
    s2 = Counter(p2[i]["classification_status"] for i in ids)
    t1 = {i: tagset(p1[i]) for i in ids}
    t2 = {i: tagset(p2[i]) for i in ids}
    exact = sum(t1[i] == t2[i] for i in ids)
    status_agree = sum(
        p1[i]["classification_status"] == p2[i]["classification_status"] for i in ids
    )
    jac = [jaccard(t1[i], t2[i]) for i in ids]
    jac_nonempty = [jaccard(t1[i], t2[i]) for i in ids if t1[i] | t2[i]]
    shared = sum(len(t1[i] & t2[i]) for i in ids)
    only1 = sum(len(t1[i] - t2[i]) for i in ids)
    only2 = sum(len(t2[i] - t1[i]) for i in ids)
    cls1 = [i for i in ids if p1[i]["classification_status"] == "classified"]
    cls2 = [i for i in ids if p2[i]["classification_status"] == "classified"]
    n_tags1 = sum(len(t1[i]) for i in ids)
    n_tags2 = sum(len(t2[i]) for i in ids)
    union_subjects = set().union(*t1.values(), *t2.values()) if ids else set()
    return {
        "n_items": len(ids),
        "status_pass1": dict(s1),
        "status_pass2": dict(s2),
        "zero_tag_pass1": sum(s1.get(s, 0) for s in ZERO_TAG_STATUSES),
        "zero_tag_pass2": sum(s2.get(s, 0) for s in ZERO_TAG_STATUSES),
        "tags_pass1": n_tags1,
        "tags_pass2": n_tags2,
        "mean_tags_per_classified_pass1": rate(n_tags1, len(cls1)),
        "mean_tags_per_classified_pass2": rate(n_tags2, len(cls2)),
        "mean_tags_per_item": rate(n_tags1 + n_tags2, 2 * len(ids)),
        "max_tags_in_item": max([len(t) for t in [*t1.values(), *t2.values()]] or [0]),
        "distinct_subjects_pass1": len(set().union(*t1.values())) if ids else 0,
        "distinct_subjects_pass2": len(set().union(*t2.values())) if ids else 0,
        "distinct_subjects_union": len(union_subjects),
        "status_agreement": rate(status_agree, len(ids)),
        "status_agreement_n": status_agree,
        "exact_tagset_agreement": rate(exact, len(ids)),
        "exact_tagset_agreement_n": exact,
        "jaccard_mean": mean(jac),
        "jaccard_mean_excluding_both_empty": mean(jac_nonempty),
        "n_both_empty": len(ids) - len(jac_nonempty),
        "shared_tag_assignments": shared,
        "only_pass1": only1,
        "only_pass2": only2,
        "micro_jaccard": rate(shared, shared + only1 + only2),
    }


def evidence_variation(
    item_ids: list[str], p1: dict[str, dict[str, Any]], p2: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """For subjects assigned in both passes: is the evidence excerpt identical / overlapping / disjoint?"""
    identical = overlapping = disjoint = 0
    lengths: list[int] = []
    roles: Counter[str] = Counter()
    for i in item_ids:
        if i not in p1 or i not in p2:
            continue
        for rec in (p1[i], p2[i]):
            for t in rec["all_tags"]:
                lengths.append(len(t["evidence_text"]))
                roles[t["evidence_role"]] += 1
        a = {t["subject_id"]: norm(t["evidence_text"]) for t in p1[i]["all_tags"]}
        b = {t["subject_id"]: norm(t["evidence_text"]) for t in p2[i]["all_tags"]}
        for sid in a.keys() & b.keys():
            if a[sid] == b[sid]:
                identical += 1
            elif a[sid] in b[sid] or b[sid] in a[sid] or set(a[sid].split()) & set(b[sid].split()):
                overlapping += 1
            else:
                disjoint += 1
    n = identical + overlapping + disjoint
    return {
        "shared_subject_pairs": n,
        "evidence_identical": identical,
        "evidence_overlapping": overlapping,
        "evidence_disjoint": disjoint,
        "evidence_identical_rate": rate(identical, n),
        "mean_evidence_chars": mean(lengths),
        "evidence_role_counts": dict(roles),
    }


def grouped(
    item_ids: list[str],
    p1: dict[str, dict[str, Any]],
    p2: dict[str, dict[str, Any]],
    key: Callable[[str], str],
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for i in item_ids:
        groups[key(i)].append(i)
    out = {}
    for g, ids in sorted(groups.items()):
        s = arm_stats(ids, p1, p2)
        out[g] = {
            k: s[k]
            for k in (
                "n_items",
                "mean_tags_per_item",
                "status_agreement",
                "exact_tagset_agreement",
                "exact_tagset_agreement_n",
                "jaccard_mean",
                "zero_tag_pass1",
                "zero_tag_pass2",
                "micro_jaccard",
            )
        }
    return out


def per_subject(
    item_ids: list[str], p1: dict[str, dict[str, Any]], p2: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, int]] = defaultdict(
        lambda: {"pass1": 0, "pass2": 0, "shared": 0, "union": 0, "items_any": 0}
    )
    for i in item_ids:
        if i not in p1 or i not in p2:
            continue
        a, b = tagset(p1[i]), tagset(p2[i])
        for sid in a | b:
            c[sid]["union"] += 1
            c[sid]["items_any"] += 1
        for sid in a:
            c[sid]["pass1"] += 1
        for sid in b:
            c[sid]["pass2"] += 1
        for sid in a & b:
            c[sid]["shared"] += 1
    out = {}
    for sid, d in sorted(c.items()):
        out[sid] = {
            **d,
            "reproducibility_shared_over_union": rate(d["shared"], d["union"]),
            "low_denominator": d["union"] < 10,
        }
    return out


# ------------------------------------------------------------------------------ paired analysis


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact binomial p for discordant pairs (b vs c)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = float(sum(math.comb(n, i) for i in range(k + 1))) / float(2**n)
    return min(1.0, 2.0 * p)


def bootstrap_ci(
    diffs: list[float], seed: int = BOOTSTRAP_SEED, n_boot: int = BOOTSTRAP_N
) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def paired_item_rows(
    item_ids: list[str],
    arms: dict[str, tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]],
) -> list[dict[str, Any]]:
    rows = []
    for i in item_ids:
        row: dict[str, Any] = {"item_id": i}
        union: dict[str, frozenset[str]] = {}
        for arm, (p1, p2) in arms.items():
            if i not in p1 or i not in p2:
                continue
            a, b = tagset(p1[i]), tagset(p2[i])
            union[arm] = a | b
            row[f"{arm}_status_p1"] = p1[i]["classification_status"]
            row[f"{arm}_status_p2"] = p2[i]["classification_status"]
            row[f"{arm}_tags_p1"] = ";".join(sorted(a))
            row[f"{arm}_tags_p2"] = ";".join(sorted(b))
            row[f"{arm}_exact"] = int(a == b)
            row[f"{arm}_jaccard"] = round(jaccard(a, b), 4)
            row[f"{arm}_n_tags_mean"] = (len(a) + len(b)) / 2
            row[f"{arm}_shared"] = ";".join(sorted(a & b))
        names = list(union)
        if len(names) >= 2:
            x, y = names[0], names[-1]
            row[f"only_{x}"] = ";".join(sorted(union[x] - union[y]))
            row[f"only_{y}"] = ";".join(sorted(union[y] - union[x]))
            row[f"jaccard_{x}_vs_{y}_union"] = round(jaccard(union[x], union[y]), 4)
        rows.append(row)
    return rows


def paired_summary(rows: list[dict[str, Any]], x: str, y: str) -> dict[str, Any]:
    ok = [r for r in rows if f"{x}_exact" in r and f"{y}_exact" in r]
    ex_x = [r[f"{x}_exact"] for r in ok]
    ex_y = [r[f"{y}_exact"] for r in ok]
    b = sum(1 for a, c in zip(ex_x, ex_y, strict=True) if a == 1 and c == 0)
    c_ = sum(1 for a, c in zip(ex_x, ex_y, strict=True) if a == 0 and c == 1)
    d_exact = [float(c - a) for a, c in zip(ex_x, ex_y, strict=True)]
    d_jac = [r[f"{y}_jaccard"] - r[f"{x}_jaccard"] for r in ok]
    d_tags = [r[f"{y}_n_tags_mean"] - r[f"{x}_n_tags_mean"] for r in ok]
    out: dict[str, Any] = {
        "n_pairs": len(ok),
        f"exact_{x}": mean(ex_x),
        f"exact_{y}": mean(ex_y),
        "exact_diff_y_minus_x": mean(d_exact),
        "exact_diff_ci95": bootstrap_ci(d_exact) if ok else None,
        f"discordant_{x}_stable_{y}_unstable": b,
        f"discordant_{y}_stable_{x}_unstable": c_,
        "mcnemar_exact_p": mcnemar_exact(b, c_),
        f"jaccard_{x}": mean(r[f"{x}_jaccard"] for r in ok),
        f"jaccard_{y}": mean(r[f"{y}_jaccard"] for r in ok),
        "jaccard_diff_y_minus_x": mean(d_jac),
        "jaccard_diff_ci95": bootstrap_ci(d_jac) if ok else None,
        f"mean_tags_{x}": mean(r[f"{x}_n_tags_mean"] for r in ok),
        f"mean_tags_{y}": mean(r[f"{y}_n_tags_mean"] for r in ok),
        "mean_tags_diff_y_minus_x": mean(d_tags),
        "mean_tags_diff_ci95": bootstrap_ci(d_tags) if ok else None,
    }
    return out


def tag_density(
    item_ids: list[str],
    arms: dict[str, tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for arm, (p1, p2) in arms.items():
        hist: Counter[int] = Counter()
        subj: Counter[str] = Counter()
        for i in item_ids:
            for p in (p1, p2):
                if i in p:
                    ts = tagset(p[i])
                    hist[len(ts)] += 1
                    subj.update(ts)
        out[arm] = {
            "tags_per_item_histogram": dict(sorted(hist.items())),
            "subject_counts_total_over_passes": dict(sorted(subj.items())),
        }
    return out


# ------------------------------------------------------------------------------------ sensitivity


def restricted_stats(
    item_ids: list[str],
    p1: dict[str, dict[str, Any]],
    p2: dict[str, dict[str, Any]],
    allowed: frozenset[str],
) -> dict[str, Any]:
    """Stability when tag sets are projected onto ``allowed`` subjects (status labels are ignored)."""
    ids = [i for i in item_ids if i in p1 and i in p2]
    a = {i: tagset(p1[i]) & allowed for i in ids}
    b = {i: tagset(p2[i]) & allowed for i in ids}
    exact = sum(a[i] == b[i] for i in ids)
    nonempty = [i for i in ids if a[i] | b[i]]
    return {
        "n_items": len(ids),
        "n_subjects_allowed": len(allowed),
        "tags_per_item_mean": rate(sum(len(a[i]) + len(b[i]) for i in ids), 2 * len(ids)),
        "exact_tagset_agreement": rate(exact, len(ids)),
        "jaccard_mean": mean(jaccard(a[i], b[i]) for i in ids),
        "n_both_empty": len(ids) - len(nonempty),
        "jaccard_mean_nonempty_only": mean(jaccard(a[i], b[i]) for i in nonempty),
        "exact_agreement_nonempty_only": rate(sum(a[i] == b[i] for i in nonempty), len(nonempty)),
    }
