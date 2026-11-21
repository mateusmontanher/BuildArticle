"""Gate B evaluation: classifier versus AI-assisted independent reviewers.

The verdict is one of ``met``, ``not met`` or ``incomplete`` and is only produced from reviewer
files that exist and validate. Gates come from the project config
(``needs_empirical_validation.tag_audit``); they are *proposed* gates (spec 11.2), not measured
results, and every statement here is about an AI-assisted review, never human ground truth.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from buildarticle.data.taxonomy import metrics as M
from buildarticle.data.taxonomy.models import TRACK_LANGUAGE, AnnotationRow, Taxonomy
from buildarticle.data.taxonomy.pilot import PilotSample, ReviewRow

Verdict = Literal["met", "not met", "incomplete"]


@dataclass(frozen=True)
class Gates:
    micro_f1_min: float
    exact_match_min: float
    pilot_per_track: int
    review_fraction: float


@dataclass
class Comparison:
    name: str
    n_items: int
    micro_f1: M.Interval
    exact: M.Interval
    note: str = ""


@dataclass
class GateBResult:
    verdict: Verdict
    reasons: list[str]
    comparisons: list[Comparison] = field(default_factory=list)
    per_track: dict[str, tuple[int, float | None, float | None]] = field(default_factory=dict)
    subject_stats: list[M.SubjectStats] = field(default_factory=list)
    kappa: dict[str, float | None] = field(default_factory=dict)
    classifier_unclassifiable: tuple[int, int] = (0, 0)
    reviewer_unclassifiable: dict[str, tuple[int, int]] = field(default_factory=dict)
    low_confidence: tuple[int, int] = (0, 0)
    weighted: Comparison | None = None
    unclassifiable_confusion: dict[str, int] = field(default_factory=dict)
    by_pool: dict[str, tuple[int, float | None, float | None]] = field(default_factory=dict)
    by_status: dict[str, tuple[int, float | None, float | None]] = field(default_factory=dict)
    coverage: dict[str, str] = field(default_factory=dict)
    gates: Gates | None = None


def _sets(rows: dict[str, ReviewRow]) -> dict[str, M.LabelSet]:
    return {k: frozenset(r.tags) for k, r in rows.items()}


def _clf_sets(annotations: dict[str, AnnotationRow], keys: list[str]) -> dict[str, M.LabelSet]:
    return {k: frozenset(t.subject for t in annotations[k].tags) for k in keys}


def evaluate_gate_b(
    taxonomy: Taxonomy,
    sample: PilotSample,
    annotations: dict[str, AnnotationRow],
    reviews: dict[str, dict[str, ReviewRow]],
    review_problems: dict[str, list[str]],
    gates: Gates,
    *,
    seed: int,
    resamples: int = M.BOOTSTRAP_RESAMPLES,
) -> GateBResult:
    result = GateBResult(verdict="incomplete", reasons=[], gates=gates)
    track_of = {p.item_key: p.track for p in sample.items}
    weights = {p.item_key: p.weight for p in sample.items}
    pool_of = {p.item_key: p.pool for p in sample.items}
    b_keys = {p.item_key for p in sample.items if p.reviewer_b}
    tracks = sorted({p.track for p in sample.items})

    # ---- completeness
    sample_per_track = Counter(p.track for p in sample.items)
    for t in sorted(TRACK_LANGUAGE):
        if sample_per_track.get(t, 0) < gates.pilot_per_track:
            result.reasons.append(
                f"pilot sample has {sample_per_track.get(t, 0)} items for {t}, "
                f"fewer than the required {gates.pilot_per_track}"
            )
    missing_annotation = [k for k in track_of if k not in annotations]
    if missing_annotation:
        result.reasons.append(f"{len(missing_annotation)} sampled items have no annotation row")
    for reviewer in ("A", "B"):
        if reviewer not in reviews:
            result.reasons.append(f"reviewer {reviewer} file is missing")
            continue
        for problem in review_problems.get(reviewer, []):
            result.reasons.append(f"reviewer {reviewer}: {problem}")
        expected = set(track_of) if reviewer == "A" else b_keys
        got = set(reviews[reviewer])
        if expected - got:
            result.reasons.append(
                f"reviewer {reviewer} did not review {len(expected - got)} of "
                f"{len(expected)} expected items"
            )
        result.coverage[reviewer] = f"{len(got & expected)}/{len(expected)} items reviewed"
    if result.reasons:
        result.verdict = "incomplete"
        return result

    # ---- metrics
    rev_a, rev_b = _sets(reviews["A"]), _sets(reviews["B"])
    keys_a = sorted(rev_a)
    clf_all = _clf_sets(annotations, sorted(track_of))

    def compare(
        name: str,
        reference: dict[str, M.LabelSet],
        keys: list[str],
        weighted: bool = False,
        note: str = "",
    ) -> Comparison:
        w = weights if weighted else None
        f1 = M.bootstrap(
            keys, M.micro_f1_resampled(reference, clf_all, w), seed=seed, resamples=resamples
        )
        em = M.bootstrap(
            keys, M.exact_resampled(reference, clf_all, w), seed=seed + 1, resamples=resamples
        )
        return Comparison(name, len(keys), f1, em, note)

    c_a = compare("classifier vs reviewer A (all pilot items)", rev_a, keys_a)
    keys_b = sorted(set(rev_b) & set(rev_a))
    c_b = compare("classifier vs reviewer B (B subset)", rev_b, keys_b)
    c_a_on_b = compare("classifier vs reviewer A (restricted to the B subset)", rev_a, keys_b)
    ab_f1 = M.bootstrap(
        keys_b, M.micro_f1_resampled(rev_a, rev_b), seed=seed + 2, resamples=resamples
    )
    ab_em = M.bootstrap(keys_b, M.exact_resampled(rev_a, rev_b), seed=seed + 3, resamples=resamples)
    c_ab = Comparison(
        "reviewer A vs reviewer B (inter-reviewer agreement)", len(keys_b), ab_f1, ab_em
    )
    agree_keys = [k for k in keys_b if rev_a[k] == rev_b[k]]
    c_cons = compare(
        "classifier vs consensus (items where A and B give identical tag sets)",
        rev_a,
        agree_keys,
        note=f"{len(agree_keys)} of {len(keys_b)} B-subset items",
    )
    result.comparisons = [c_a, c_b, c_a_on_b, c_ab, c_cons]
    result.weighted = compare(
        "classifier vs reviewer A, population-weighted (stratum weights N/n)",
        rev_a,
        keys_a,
        weighted=True,
        note="estimates the full distinct-sentence population, not the over-sampled pilot",
    )

    for t in tracks:
        tk = [k for k in keys_a if track_of[k] == t]
        result.per_track[t] = (
            len(tk),
            M.pair_counts(rev_a, clf_all, tk).f1,
            M.exact_match(rev_a, clf_all, tk),
        )
    for pool in ("flagged", "contested", "dense", "plain"):
        pk = [k for k in keys_a if pool_of[k] == pool]
        result.by_pool[pool] = (
            len(pk),
            M.pair_counts(rev_a, clf_all, pk).f1,
            M.exact_match(rev_a, clf_all, pk),
        )
    for status in ("tagged", "low_confidence", "unclassifiable"):
        sk = [k for k in keys_a if annotations[k].status == status]
        result.by_status[status] = (
            len(sk),
            M.pair_counts(rev_a, clf_all, sk).f1,
            M.exact_match(rev_a, clf_all, sk),
        )

    lang_of = {k: TRACK_LANGUAGE[track_of[k]] for k in track_of}
    by_id = taxonomy.by_id()

    def applicable(subject: str, key: str) -> bool:
        return lang_of[key] in by_id[subject].languages

    ids = [s.id for s in sorted(taxonomy.subjects, key=lambda s: s.rank)]
    result.subject_stats = M.per_subject(rev_a, clf_all, ids, applicable)
    result.kappa = M.kappa_per_subject(rev_a, rev_b, ids, applicable)

    n_unclass = sum(1 for k in track_of if annotations[k].status == "unclassifiable")
    result.classifier_unclassifiable = (n_unclass, len(track_of))
    result.low_confidence = (
        sum(1 for k in track_of if annotations[k].status != "tagged"),
        len(track_of),
    )
    result.reviewer_unclassifiable = {
        "A": (sum(1 for r in reviews["A"].values() if r.unclassifiable), len(reviews["A"])),
        "B": (sum(1 for r in reviews["B"].values() if r.unclassifiable), len(reviews["B"])),
    }
    conf: Counter[str] = Counter()
    for k in keys_a:
        conf[
            f"classifier={'unclass' if not clf_all[k] else 'tagged'}, "
            f"reviewer A={'unclass' if not rev_a[k] else 'tagged'}"
        ] += 1
    result.unclassifiable_confusion = dict(sorted(conf.items()))

    # ---- verdict
    def meets(c: Comparison) -> bool:
        return (
            c.micro_f1.point is not None
            and c.exact.point is not None
            and c.micro_f1.point >= gates.micro_f1_min
            and c.exact.point >= gates.exact_match_min
        )

    fails = [c.name for c in (c_a, c_b) if not meets(c)]
    reviewed_fraction = len(set(rev_a) | set(rev_b)) / max(1, len(track_of))
    if reviewed_fraction < gates.review_fraction:
        result.reasons.append(
            f"only {reviewed_fraction:.0%} of the pilot items were reviewed "
            f"(< {gates.review_fraction:.0%})"
        )
        result.verdict = "incomplete"
    elif fails:
        result.verdict = "not met"
        result.reasons.extend(f"gate not reached: {name}" for name in fails)
    else:
        result.verdict = "met"
        result.reasons.append("point estimates reach both gates against A and against B")
    non_est = [s.subject for s in result.subject_stats if not s.estimable]
    if non_est:
        result.reasons.append(
            f"{len(non_est)} subjects are non-estimable (fewer than {M.MIN_SUPPORT} reference or "
            "predicted positives): the aggregate verdict does not validate them individually"
        )
    if ab_f1.point is not None and ab_f1.point < gates.micro_f1_min:
        result.reasons.append(
            f"inter-reviewer micro-F1 {ab_f1.point:.3f} is below the gate "
            f"{gates.micro_f1_min}: the reference is itself noisier than the gate"
        )
    return result


def _f(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def _ci(i: M.Interval) -> str:
    if i.point is None:
        return "n/a"
    if i.low is None or i.high is None:
        return f"{i.point:.3f}"
    return f"{i.point:.3f} [{i.low:.3f}, {i.high:.3f}]"


def render_report(result: GateBResult, taxonomy: Taxonomy, sample: PilotSample | None) -> str:
    g = result.gates
    lines = [
        "# Taxonomy Gate B (pilot audit) report",
        "",
        "**All reference labels in this report come from AI-assisted independent review "
        "(separate AI agents, blind, no human reviewer). They are not human ground truth.** "
        "Gates are the *proposed* gates of spec 11.2, not measured results.",
        "",
        f"**Verdict: {result.verdict.upper()}**",
        "",
    ]
    if g is not None:
        lines += [
            f"Gates (config `needs_empirical_validation.tag_audit`): micro-F1 >= {g.micro_f1_min}, "
            f"exact match >= {g.exact_match_min}, {g.pilot_per_track} items per track, "
            f">= {g.review_fraction:.0%} independently reviewed.",
            "",
        ]
    lines += ["Reasons and caveats:", ""]
    lines += [f"- {r}" for r in result.reasons] or ["- none"]
    lines.append("")
    if sample is not None:
        lines += [
            f"Taxonomy {sample.taxonomy_version}, annotator `{sample.annotator_id}`, sample seed "
            f"{sample.seed}, salt `{sample.salt}`.",
            "",
        ]
    if result.coverage:
        lines += [
            "Review coverage: " + ", ".join(f"{k}: {v}" for k, v in result.coverage.items()),
            "",
        ]
    if not result.comparisons:
        lines += ["No metrics were computed (inputs incomplete).", ""]
        return "\n".join(lines) + "\n"
    lines += [
        "## 1. Aggregate agreement (95% bootstrap CI over items, 2000 resamples unless stated)",
        "",
        "| comparison | items | micro-F1 | exact match |",
        "| --- | --- | --- | --- |",
    ]
    for c in result.comparisons + ([result.weighted] if result.weighted else []):
        suffix = f" ({c.note})" if c.note else ""
        lines.append(f"| {c.name}{suffix} | {c.n_items} | {_ci(c.micro_f1)} | {_ci(c.exact)} |")
    lines += [
        "",
        "Sample-size limit: with 100 items per track and 300 items in total the CI half-width of "
        "an aggregate metric is a few points; per-subject statistics for rare subjects are "
        "non-estimable (below). The pilot over-samples multi-tag, low-confidence and contested "
        "items on purpose, so the raw pilot metrics are not population estimates; the weighted "
        "row is.",
        "",
        "## 2. Per track (classifier vs reviewer A)",
        "",
        "| track | items | micro-F1 | exact match |",
        "| --- | --- | --- | --- |",
    ]
    for t, (n, f1, em) in sorted(result.per_track.items()):
        lines.append(f"| {t} | {n} | {_f(f1)} | {_f(em)} |")
    lines += [
        "",
        "## 3. By sampling pool and by classifier status (vs reviewer A)",
        "",
        "| group | items | micro-F1 | exact match |",
        "| --- | --- | --- | --- |",
    ]
    for name, (n, f1, em) in result.by_pool.items():
        lines.append(f"| pool {name} | {n} | {_f(f1)} | {_f(em)} |")
    for name, (n, f1, em) in result.by_status.items():
        lines.append(f"| status {name} | {n} | {_f(f1)} | {_f(em)} |")
    uc = result.classifier_unclassifiable
    lc = result.low_confidence
    lines += [
        "",
        "## 4. Unclassifiable and low-confidence frequency",
        "",
        f"- Classifier unclassifiable in the pilot: {uc[0]} of {uc[1]} items; "
        f"non-tagged (low-confidence or unclassifiable): {lc[0]} of {lc[1]} (over-sampled on "
        "purpose).",
        "- Reviewer-declared unclassifiable: "
        + ", ".join(f"{k}: {v[0]} of {v[1]}" for k, v in result.reviewer_unclassifiable.items()),
        "",
        "Unclassifiable confusion (classifier vs reviewer A):",
        "",
    ]
    lines += [f"- {k}: {v}" for k, v in result.unclassifiable_confusion.items()]
    lines += [
        "",
        "## 5. Per subject (classifier vs reviewer A; kappa A vs B on the B subset)",
        "",
        f"A statistic is non-estimable (`n/a`) with fewer than {M.MIN_SUPPORT} reference (recall) "
        "or predicted (precision) positives.",
        "",
        "| subject | ref positives | predicted | precision | recall | F1 | kappa A-B | estimable |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in result.subject_stats:
        lines.append(
            f"| `{s.subject}` | {s.support} | {s.predicted} | {_f(s.precision)} | {_f(s.recall)} | "
            f"{_f(s.f1)} | {_f(result.kappa.get(s.subject))} | {'yes' if s.estimable else 'NO'} |"
        )
    lines += [
        "",
        "## 6. Interpretation limits",
        "",
        "- The reviewers are AI agents reading the same noisy UD annotation: their errors can be "
        "correlated with the classifier's and with each other's; agreement does not prove "
        "linguistic correctness.",
        "- The full-dataset annotation stays **provisional** until this gate is met and the "
        "non-estimable subjects have been audited with a larger sample.",
        "- Tags mean construct presence, never a cause of student errors.",
        "",
    ]
    return "\n".join(lines) + "\n"
