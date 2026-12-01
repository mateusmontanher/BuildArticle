"""Analysis C: the C4 forgetting diagnostic and error by target gap.

Verdicts use the frozen ``c4_fse.c4_fse_verdict`` (short gap 1-3 days, long gap >= 4, >= 60
assessable outcomes per profile and gap cell, MET iff I >= 0.05, F_D >= 0.03 and stratified
interaction > 0; insufficient support gives the frozen ``NOT_EVALUABLE`` verdict). It runs on:

* observed outcomes (the scientific verdict);
* intended outcomes (same function, ``intended_y`` as the outcome; every exercise assessable),
  so the effect of rendering divergence is visible.

The latent contrast is DESCRIPTIVE only (no verdict rule exists for it): the mean latent error
probability ``1 - p_correct`` from the private traces, in the short and long gap cells defined on
the observed gaps (``c4_diagnostics_v2.c4_report``), giving F_latent per profile and
I_latent = F_D - F_A.

Runs: D-07 primary application (daily A1/D1, lessons 1..50, both replicas), the daily extension to
100 lessons, the irregular cells (A2/D2, all lessons), and each replicate separately. C4 horizons
are lesson-index prefixes, as in the frozen function.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis.inputs import Exposure
from buildarticle.fse.analysis.performance import outcome_records
from buildarticle.fse.stats import c4_fse
from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import (
    TargetAttempt,
    annotate_gaps,
    c4_report,
)

GAP_BINS: Final[tuple[str, ...]] = ("first", "1", "2-3", "4-7", "8+")


def _attempts(exposures: Sequence[Exposure], label_of: Any) -> list[TargetAttempt]:
    return [
        TargetAttempt(
            trajectory=e.trajectory_id,
            profile=label_of(e),
            lesson_index=e.lesson_index,
            elapsed_day=e.elapsed_day,
            target=e.subject_id,
            outcome=e.observed_y,
            expected_error=e.latent_error,
            intended_error=e.intended_y == 1,
        )
        for e in exposures
    ]


def gap_consistency(exposures: Sequence[Exposure]) -> dict[str, int]:
    """Agreement of the lesson-record ``target_gap`` with the frozen ``annotate_gaps``."""
    rows = annotate_gaps(_attempts(exposures, lambda e: e.profile))
    mismatches = sum(
        1 for e, r in zip(exposures, rows, strict=True) if e.target_gap != r.target_gap
    )
    return {"exposures": len(rows), "target_gap_mismatches": mismatches}


def _runs(exposures: Sequence[Exposure]) -> list[tuple[str, str, list[str], int]]:
    """(run name, scope note, trajectory ids, horizon in lessons)."""
    tids = sorted({e.trajectory_id for e in exposures})
    lessons = {t: max(e.lesson_index for e in exposures if e.trajectory_id == t) for t in tids}

    def pick(cells: Sequence[str], replicate: int | None = None) -> list[str]:
        return [
            t
            for t in tids
            if t.split("-R")[0] in cells and (replicate is None or t.endswith(f"-R{replicate}"))
        ]

    runs: list[tuple[str, str, list[str], int]] = [
        ("daily_H50", "D-07 primary: daily A1/D1, lessons 1-50", pick(("A1", "D1")), 50),
        ("daily_H100", "extension: daily A1/D1, lessons 1-100", pick(("A1", "D1")), 100),
    ]
    irregular = pick(("A2", "D2"))
    runs.append(
        (
            "irregular_all",
            "extension: irregular A2/D2, all lessons",
            irregular,
            max((lessons[t] for t in irregular), default=0),
        )
    )
    for r in c.ACTIVE_REPLICAS:
        runs.append(
            (f"daily_H50_R{r}", f"replicate {r}: daily, lessons 1-50", pick(("A1", "D1"), r), 50)
        )
        sub = pick(("A2", "D2"), r)
        runs.append(
            (
                f"irregular_all_R{r}",
                f"replicate {r}: irregular, all lessons",
                sub,
                max((lessons[t] for t in sub), default=0),
            )
        )
    return runs


def _verdict_row(
    run: str, note: str, source: str, horizon: int, result: c4_fse.C4Result | None, reason: str
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "run": run,
        "scope": note,
        "source": source,
        "horizon_lessons": horizon,
        "verdict": c4_fse.NOT_EVALUABLE if result is None else result.verdict,
        "branch": reason if result is None else result.branch,
        "interaction_I": None,
        "f_a": None,
        "f_d": None,
        "stratified_interaction": None,
        "support_ok": False,
    }
    if result is not None:
        row.update(
            {
                "interaction_I": result.interaction,
                "f_a": result.f_a,
                "f_d": result.f_d,
                "stratified_interaction": result.stratified_interaction,
                "support_ok": result.support_ok,
            }
        )
    return row


def c4_analysis(exposures: Sequence[Exposure], latent_available: bool) -> dict[str, Any]:
    verdicts: list[dict[str, Any]] = []
    support: list[dict[str, Any]] = []
    latent_rows: list[dict[str, Any]] = []
    config = c4_fse.C4Config()
    for run, note, tids, horizon in _runs(exposures):
        subset = [e for e in exposures if e.trajectory_id in tids and e.lesson_index <= horizon]
        for source in ("observed", "intended"):
            recs = outcome_records(subset, source=source)
            ra = [r for k, r in recs.items() if k[0].startswith("A")]
            rd = [r for k, r in recs.items() if k[0].startswith("D")]
            result: c4_fse.C4Result | None = None
            reason = ""
            if horizon < 2:
                reason = "NOT_EVALUABLE_HORIZON"
            elif not ra or not rd:
                reason = "NOT_EVALUABLE_NO_RECORDS"
            else:
                result = c4_fse.c4_fse_verdict(ra, rd, horizon_lessons=horizon, config=config)
            verdicts.append(_verdict_row(run, note, source, horizon, result, reason))
            if result is not None:
                for s in result.support:
                    support.append(
                        {
                            "run": run,
                            "source": source,
                            "profile": s.profile,
                            "short_outcomes": s.short_outcomes,
                            "long_outcomes": s.long_outcomes,
                            "first_outcomes": s.first_outcomes,
                            "short_rate": s.short_rate,
                            "long_rate": s.long_rate,
                            "f": s.f,
                            "min_outcomes_required": config.min_outcomes,
                            "sufficient": min(s.short_outcomes, s.long_outcomes)
                            >= config.min_outcomes,
                        }
                    )
        latent_rows.append(_latent_row(run, subset, latent_available))
    return {
        "config": config,
        "verdicts": verdicts,
        "support": support,
        "latent": latent_rows,
    }


def _latent_row(run: str, subset: Sequence[Exposure], available: bool) -> dict[str, Any]:
    row: dict[str, Any] = {
        "run": run,
        "status": "NOT_AVAILABLE",
        "f_a_latent": None,
        "f_d_latent": None,
        "interaction_latent": None,
    }
    if not available or not subset:
        return row
    report = c4_report(_attempts(subset, lambda e: e.profile))
    profiles = report["profiles"]
    f: dict[str, float | None] = {}
    for p in ("A", "D"):
        block = profiles.get(p)
        if not isinstance(block, dict):
            f[p] = None
            continue
        short, long_ = block["short"]["expected_error_rate"], block["long"]["expected_error_rate"]
        f[p] = None if short is None or long_ is None else float(long_) - float(short)
        row[f"short_count_{p}"] = block["short"]["expected_count"]
        row[f"long_count_{p}"] = block["long"]["expected_count"]
    fa, fd = f["A"], f["D"]
    row.update(
        {
            "status": "DESCRIPTIVE",
            "f_a_latent": fa,
            "f_d_latent": fd,
            "interaction_latent": None if fa is None or fd is None else fd - fa,
        }
    )
    return row


def gap_bin_rows(exposures: Sequence[Exposure]) -> list[dict[str, Any]]:
    """Observed, intended and latent error rates by gap bin for several groupings."""
    scopes: list[tuple[str, Any]] = [
        ("trajectory", lambda e: e.trajectory_id),
        ("cell", lambda e: e.cell),
        ("profile", lambda e: e.profile),
        ("calendar", lambda e: e.calendar),
        ("calendar_replicate", lambda e: f"{e.calendar}-R{e.replicate}"),
        ("profile_replicate", lambda e: f"{e.profile}-R{e.replicate}"),
    ]
    rows: list[dict[str, Any]] = []
    for scope, label_of in scopes:
        report = c4_report(_attempts(exposures, label_of))
        for group, block in sorted(report["profiles"].items()):
            bins = [(b, block["gap_bins"][b]) for b in GAP_BINS]
            bins += [("short_1_3", block["short"]), ("long_4plus", block["long"])]
            bins += [("all", block["overall"])]
            for name, s in bins:
                rows.append(
                    {
                        "scope": scope,
                        "group": group,
                        "gap_bin": name,
                        "attempts": s["attempts"],
                        "assessable": s["assessable"],
                        "errors": s["errors"],
                        "observed_error_rate": s["observed_error_rate"],
                        "intended_error_rate": s["intended_error_rate"],
                        "latent_error_rate": s["expected_error_rate"],
                        "latent_count": s["expected_count"],
                        "intended_observed_disagreements": s["intended_observed_disagreements"],
                    }
                )
    return rows
