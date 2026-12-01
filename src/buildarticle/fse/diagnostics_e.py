"""Offline diagnostics of the FSE profiles A, D and E (T1.4).

No predictor, no competitor, no model call, no network. Outcomes come from the frozen mock
renderer ``buildarticle.longitudinal.simulator.mock.MockSimulator`` (the intended outcome is
rendered exactly and the frozen correction contract decides the observed outcome), with
target-only-v2 attribution. The lesson loop mirrors ``scripts/lpr_simulator_diagnostics.py``
(``simulate_pair``, read only) but runs 200 lessons on the FSE agenda and the FSE calendars.

Populations: replicas 1, 2, 3 crossed with diagnostic master seeds 1..20
(``derive_seed(..., master_seed=m)``). The MASTER_SEED populations are reported separately as
information only and never enter a decision.

Plausibility criteria (``configs/fse/design_v1.json``, profiles.E.plausibility_criteria_offline),
with definitions fixed before the first run:

* mean initial mastery: |mean over populations of E's 21-subject mean - the same for A| <= 0.02;
* total logit sd: mean over populations of the sample sd (ddof = 1) of logit(initial mastery)
  for E lies in [0.9, 1.2];
* offline mean error: |mean over populations of E's overall error - A's| <= 0.03, for the daily
  and for the irregular calendar (both must pass);
* informative heterogeneity: mean over populations of Spearman(initial mastery, per-subject
  error over lessons 101-200) <= -0.5, for the daily and for the irregular calendar (both pass).

Decision rule (pre-declared): run 1 uses the design values. A run 2 (one minimal change) is
adopted only if it passes every criterion while run 1 does not; otherwise run 1 stays and its
failures are recorded.

Command line:

    python -m buildarticle.fse.diagnostics_e --out runs/fse-v1/diagnostics/e_profile_offline.json \
        --outcomes D:/BuildArticle_FSE/t1/e_profile_outcomes_offline.jsonl.gz
"""

from __future__ import annotations

import argparse
import copy
import gzip
import json
import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.agenda import Agenda, build_agenda, load_bank_and_check_hash
from buildarticle.fse.calendars import daily_elapsed_days, irregular_elapsed_days
from buildarticle.fse.profiles import (
    FSE_PROFILES_PATH,
    LONGITUDINAL_PROFILES_PATH,
    REPO_ROOT,
    EParams,
    build_profile_set,
    e_base_logit,
    expected_constant_base_logit,
    expected_mean_a_initial_mastery,
    initial_state_fse,
    load_fse_config,
    pinned_subjects,
    sha256_file,
)
from buildarticle.longitudinal.contracts import (
    ExerciseBank,
    ExerciseSlot,
    LessonPlan,
    LessonSimulationRequest,
    canonical_json,
    fingerprint,
)
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.lesson import trace_from_state
from buildarticle.longitudinal.simulator.mock import MockSimulator
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.staple import StapleExerciseBank

DESIGN_PATH: Final = REPO_ROOT / "configs" / "fse" / "design_v1.json"
DIAGNOSTIC_SEEDS: Final[tuple[int, ...]] = tuple(range(1, 21))
REPLICAS: Final[tuple[int, ...]] = c.REPLICAS
CALENDARS: Final[tuple[str, ...]] = c.CALENDARS
PROFILES: Final[tuple[str, ...]] = c.PROFILES
GAP_BINS: Final[tuple[str, ...]] = ("first", "1", "2-3", "4-7", "8+")
LATE_FIRST: Final = 101  # informative-heterogeneity window: lessons 101..200
LATE_LAST: Final = 200
RENDERER: Final = (
    "MOCK deterministic: intended outcome rendered exactly; observed by the frozen corrector"
)
ATTRIBUTION: Final = "target-only-v2"
FORMAT: Final = "fse-e-profile-offline-v1"
SPEARMAN_MIN: Final = 0.5
RUN1_LABEL: Final = "run1_design_values"

FIRST_RUN_E_PARAMS: Final = EParams(
    offset_strong=1.20,
    offset_intermediate=0.00,
    offset_weak=-1.20,
    noise_sd=0.35,
    clip_min=0.2,
    clip_max=0.95,
    target_mean=0.70,
)


# --------------------------------------------------------------------------------------------
# Statistics helpers (pure Python)
# --------------------------------------------------------------------------------------------


def _average_ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        average = (start + end) / 2.0 + 1.0
        for position in range(start, end + 1):
            ranks[order[position]] = average
        start = end + 1
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman rank correlation with average ranks for ties; raises when undefined."""
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("Spearman needs two equal-length samples of at least two values")
    rx = _average_ranks(x)
    ry = _average_ranks(y)
    mx = statistics.fmean(rx)
    my = statistics.fmean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0.0 or vy == 0.0:
        raise ValueError("Spearman undefined: a sample has no rank variation")
    return cov / math.sqrt(vx * vy)


def logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def gap_bin(first_exposure: bool, gap_days: int | None) -> str:
    """Bin of a target exposure: first exposure, or the elapsed-day gap since the last practice."""
    if first_exposure:
        return "first"
    if gap_days is None or gap_days < 1:
        raise ValueError("a non-first exposure needs a positive gap")
    if gap_days == 1:
        return "1"
    if gap_days <= 3:
        return "2-3"
    if gap_days <= 7:
        return "4-7"
    return "8+"


def _quartiles(values: Sequence[float]) -> dict[str, float]:
    p25, median, p75 = statistics.quantiles(values, n=4, method="inclusive")
    return {"p25": p25, "median": median, "p75": p75}


# --------------------------------------------------------------------------------------------
# One trajectory
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class TrajectoryMetrics:
    run: str
    replica: int
    master_seed: int
    profile: str
    calendar: str
    trajectory_id: str
    initial_mastery: dict[str, float]
    subject_n: dict[str, int] = field(default_factory=dict)
    subject_errors: dict[str, int] = field(default_factory=dict)
    subject_n_late: dict[str, int] = field(default_factory=dict)
    subject_errors_late: dict[str, int] = field(default_factory=dict)
    bin_n: dict[str, int] = field(default_factory=dict)
    bin_errors: dict[str, int] = field(default_factory=dict)
    outcomes: int = 0
    errors: int = 0
    disagreements: int = 0

    def add(self, subject: str, lesson: int, y: int, bin_label: str) -> None:
        self.outcomes += 1
        self.errors += y
        self.subject_n[subject] = self.subject_n.get(subject, 0) + 1
        self.subject_errors[subject] = self.subject_errors.get(subject, 0) + y
        if LATE_FIRST <= lesson <= LATE_LAST:
            self.subject_n_late[subject] = self.subject_n_late.get(subject, 0) + 1
            self.subject_errors_late[subject] = self.subject_errors_late.get(subject, 0) + y
        self.bin_n[bin_label] = self.bin_n.get(bin_label, 0) + 1
        self.bin_errors[bin_label] = self.bin_errors.get(bin_label, 0) + y


RowWriter = Callable[[list[Any]], None]


def simulate_trajectory(
    profile_set: ProfileSet,
    bank: ExerciseBank,
    agenda: Agenda,
    *,
    run: str,
    profile: str,
    calendar: str,
    replica: int,
    master_seed: int,
    elapsed_days: Sequence[int],
    e_params: EParams | None = None,
    writer: RowWriter | None = None,
) -> TrajectoryMetrics:
    """Simulate the 200 lessons of one trajectory with the frozen mock renderer."""
    subjects = pinned_subjects(profile_set.document)
    state = initial_state_fse(
        profile_set,
        profile,
        replica=replica,
        calendar=calendar,
        master_seed=master_seed,
        subjects=subjects,
        e_params=e_params,
    )
    trajectory = state.trajectory_id
    metrics = TrajectoryMetrics(
        run=run,
        replica=replica,
        master_seed=master_seed,
        profile=profile,
        calendar=calendar,
        trajectory_id=trajectory,
        initial_mastery={s: state.subjects[s].mastery for s in subjects},
    )
    mapping: dict[str, Any] = dict(state.to_mapping())
    mapping["attribution_version"] = ATTRIBUTION
    mock = MockSimulator(profile_set, AcceptedAnswerCorrector(), attribution_version=ATTRIBUTION)
    if len(elapsed_days) != c.N_LESSONS or len(agenda.lessons) != c.N_LESSONS:
        raise ValueError("calendar and agenda must both cover 200 lessons")
    for lesson in agenda.lessons:
        k = lesson.lesson
        day_elapsed = elapsed_days[k - 1]
        slots = tuple(
            ExerciseSlot(
                position=position,
                target_subject=subject,
                exercise_id=eid,
                all_tags=bank.item(eid).all_tags,
            )
            for position, (subject, eid) in enumerate(lesson.draws)
        )
        plan = LessonPlan(
            trajectory_id=trajectory,
            day=k,
            lesson_id=f"{trajectory}/k{k:03d}",
            sampled_subjects=lesson.subjects,
            slots=slots,
        )
        request = LessonSimulationRequest(
            trajectory_id=trajectory,
            profile_id=profile,
            day=k,
            plan=plan,
            items=tuple(bank.item(eid) for _, eid in lesson.draws),
            private_state=mapping,
            own_history=(),
            elapsed_day=day_elapsed,
        )
        result = mock.simulate(request)
        after = dict(result.private_state_after)
        for trace in trace_from_state(after):
            if trace.y is None:
                raise ValueError("the mock renderer must not produce NOT_ASSESSABLE outcomes")
            if trace.y != int(not trace.intended_correct):
                metrics.disagreements += 1
            bin_label = gap_bin(trace.first_exposure, trace.gap_days)
            metrics.add(trace.target_subject, k, trace.y, bin_label)
            if writer is not None:
                writer(
                    [
                        run,
                        profile,
                        calendar,
                        replica,
                        master_seed,
                        k,
                        day_elapsed,
                        trace.position,
                        trace.target_subject,
                        trace.y,
                        trace.first_exposure,
                        None if trace.first_exposure else trace.gap_days,
                        round(trace.p_correct, 6),
                        trace.intended_correct,
                    ]
                )
        mapping = {key: value for key, value in after.items() if key != "last_lesson_trace"}
    return metrics


# --------------------------------------------------------------------------------------------
# Populations and runs
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class PopulationRecord:
    replica: int
    master_seed: int
    agenda_sha256: str
    trajectories: dict[tuple[str, str], TrajectoryMetrics]
    e_base_logit: float
    e_base_residual: float


def profile_set_with(params: EParams) -> ProfileSet:
    """Profile set of the FSE configuration with E's rule replaced by ``params``."""
    document = copy.deepcopy(load_fse_config())
    rule = document["profiles"]["E"]["initial_mastery_rule"]
    rule["group_logit_offsets"] = {
        "strong": params.offset_strong,
        "intermediate": params.offset_intermediate,
        "weak": params.offset_weak,
    }
    rule["subject_noise_sd_logit"] = params.noise_sd
    rule["clip"] = {"min": params.clip_min, "max": params.clip_max}
    rule["target_mean"] = params.target_mean
    return build_profile_set(document)


def _simulate_population(
    bank: StapleExerciseBank,
    replica: int,
    master_seed: int,
    runs: Mapping[str, EParams],
    collect_rows: bool,
) -> tuple[dict[str, PopulationRecord], list[list[Any]]]:
    """All runs on one population. A and D are simulated once (first run) and reused."""
    subjects = pinned_subjects(load_fse_config())
    agenda = build_agenda(replica, master_seed=master_seed, bank=bank)
    calendars = {
        "daily": daily_elapsed_days(),
        "irregular": irregular_elapsed_days(replica, master_seed=master_seed),
    }
    rows: list[list[Any]] = []
    writer: RowWriter | None = rows.append if collect_rows else None
    first_label = next(iter(runs))
    reference: dict[tuple[str, str], TrajectoryMetrics] = {}
    records: dict[str, PopulationRecord] = {}
    for label, params in runs.items():
        profile_set = profile_set_with(params)
        trajectories: dict[tuple[str, str], TrajectoryMetrics] = {}
        for profile in PROFILES:
            for calendar in CALENDARS:
                if label != first_label and profile != "E":
                    trajectories[(profile, calendar)] = reference[(profile, calendar)]
                    continue
                trajectories[(profile, calendar)] = simulate_trajectory(
                    profile_set,
                    bank,
                    agenda,
                    run=label,
                    profile=profile,
                    calendar=calendar,
                    replica=replica,
                    master_seed=master_seed,
                    elapsed_days=calendars[calendar],
                    e_params=params,
                    writer=writer,
                )
        if label == first_label:
            reference = dict(trajectories)
        base, residual = e_base_logit(
            replica, master_seed=master_seed, params=params, subjects=subjects
        )
        records[label] = PopulationRecord(
            replica=replica,
            master_seed=master_seed,
            agenda_sha256=agenda.sha256(),
            trajectories=trajectories,
            e_base_logit=base,
            e_base_residual=residual,
        )
    return records, rows


_POOL_BANK: StapleExerciseBank | None = None


def _pool_initialise() -> None:
    global _POOL_BANK
    _POOL_BANK = load_bank_and_check_hash()


def _pool_population(
    task: tuple[int, int, dict[str, EParams], bool],
) -> tuple[dict[str, PopulationRecord], list[list[Any]]]:
    if _POOL_BANK is None:
        raise RuntimeError("worker bank not initialised")
    replica, master_seed, runs, collect_rows = task
    return _simulate_population(_POOL_BANK, replica, master_seed, runs, collect_rows)


def run_populations(
    runs: Mapping[str, EParams],
    *,
    bank: StapleExerciseBank,
    populations: Sequence[tuple[int, int]],
    writer: RowWriter | None = None,
    workers: int = 1,
) -> dict[str, list[PopulationRecord]]:
    """Simulate every run on every population, optionally in worker processes.

    Results are collected in population order, so the outcome table and the summaries do not
    depend on the number of workers. Each worker loads the frozen bank once.
    """
    out: dict[str, list[PopulationRecord]] = {label: [] for label in runs}
    collect = writer is not None

    def _consume(results: Iterable[tuple[dict[str, PopulationRecord], list[list[Any]]]]) -> None:
        for records, rows in results:
            if writer is not None:
                for row in rows:
                    writer(row)
            for label in runs:
                out[label].append(records[label])

    if workers <= 1:
        _consume(
            _simulate_population(bank, replica, master_seed, runs, collect)
            for replica, master_seed in populations
        )
    else:
        tasks = [
            (replica, master_seed, dict(runs), collect) for replica, master_seed in populations
        ]
        with ProcessPoolExecutor(max_workers=workers, initializer=_pool_initialise) as pool:
            _consume(pool.map(_pool_population, tasks))
    return out


def summarize_run(records: Sequence[PopulationRecord], subjects: Sequence[str]) -> dict[str, Any]:
    """Aggregates and the four plausibility criteria for one run."""
    summary: dict[str, Any] = {"populations": len(records)}
    # Initial states must not depend on the calendar (pairing invariant).
    initial: dict[str, list[float]] = {p: [] for p in PROFILES}
    logit_sd: dict[str, list[float]] = {p: [] for p in PROFILES}
    for record in records:
        for profile in PROFILES:
            daily = record.trajectories[(profile, "daily")]
            irregular = record.trajectories[(profile, "irregular")]
            if daily.initial_mastery != irregular.initial_mastery:
                raise ValueError(f"{profile} initial states differ between calendars")
            values = [daily.initial_mastery[s] for s in subjects]
            initial[profile].append(statistics.fmean(values))
            logit_sd[profile].append(statistics.stdev([logit(v) for v in values]))
    summary["initial_mastery"] = {
        profile: {
            "mean_over_populations": statistics.fmean(initial[profile]),
            "min_population_mean": min(initial[profile]),
            "max_population_mean": max(initial[profile]),
            "population_means": initial[profile],
            "mean_logit_sd_over_populations": statistics.fmean(logit_sd[profile]),
            "min_logit_sd": min(logit_sd[profile]),
            "max_logit_sd": max(logit_sd[profile]),
            "population_logit_sds": logit_sd[profile],
        }
        for profile in PROFILES
    }
    by_cell: dict[str, Any] = {}
    total_disagreements = 0
    for profile in PROFILES:
        for calendar in CALENDARS:
            overall: list[float] = []
            per_subject: list[float] = []
            spearman_values: list[float] = []
            bins_n = dict.fromkeys(GAP_BINS, 0)
            bins_e = dict.fromkeys(GAP_BINS, 0)
            outcomes = 0
            errors = 0
            for record in records:
                trajectory = record.trajectories[(profile, calendar)]
                total_disagreements += trajectory.disagreements
                overall.append(trajectory.errors / trajectory.outcomes)
                outcomes += trajectory.outcomes
                errors += trajectory.errors
                per_subject.extend(
                    trajectory.subject_errors[s] / trajectory.subject_n[s] for s in subjects
                )
                for label in GAP_BINS:
                    bins_n[label] += trajectory.bin_n.get(label, 0)
                    bins_e[label] += trajectory.bin_errors.get(label, 0)
                late: list[float] = []
                for s in subjects:
                    n_late = trajectory.subject_n_late.get(s, 0)
                    if n_late == 0:
                        raise ValueError(f"subject {s} has no outcome in lessons 101-200")
                    late.append(trajectory.subject_errors_late[s] / n_late)
                spearman_values.append(
                    spearman([trajectory.initial_mastery[s] for s in subjects], late)
                )
            by_cell[f"{profile}-{calendar}"] = {
                "outcomes": outcomes,
                "pooled_error_rate": errors / outcomes,
                "mean_error_rate_over_populations": statistics.fmean(overall),
                "sd_error_rate_over_populations": statistics.stdev(overall),
                "error_rate_by_population": overall,
                "per_subject_error_quartiles": _quartiles(per_subject),
                "error_by_gap_bin": {
                    label: {
                        "outcomes": bins_n[label],
                        "error_rate": bins_e[label] / bins_n[label] if bins_n[label] else None,
                    }
                    for label in GAP_BINS
                },
                "spearman_initial_vs_late_error": {
                    "mean": statistics.fmean(spearman_values),
                    "min": min(spearman_values),
                    "max": max(spearman_values),
                    "by_population": spearman_values,
                },
            }
    summary["by_profile_calendar"] = by_cell
    summary["trajectory_disagreements_mock"] = total_disagreements
    summary["e_base_logit_by_population"] = [
        {
            "replica": r.replica,
            "master_seed": r.master_seed,
            "base_logit": r.e_base_logit,
            "residual": r.e_base_residual,
        }
        for r in records
    ]
    summary["agenda_sha256_by_population"] = {
        f"R{r.replica}-M{r.master_seed}": r.agenda_sha256 for r in records
    }
    summary["criteria"] = evaluate_criteria(summary, len(records))
    return summary


def evaluate_criteria(summary: Mapping[str, Any], population_count: int) -> dict[str, Any]:
    """The four criteria of design_v1.json, with the definitions fixed in the module docstring."""
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    rules = design["profiles"]["E"]["plausibility_criteria_offline"]
    cells = summary["by_profile_calendar"]
    init = summary["initial_mastery"]
    mean_gap = abs(init["E"]["mean_over_populations"] - init["A"]["mean_over_populations"])
    logit_sd_e = init["E"]["mean_logit_sd_over_populations"]
    sd_lo, sd_hi = rules["total_logit_sd_range"]
    error_gap_limit = rules["offline_mean_error_abs_diff_from_A_max"]
    error_gaps = {
        cal: abs(
            cells[f"E-{cal}"]["mean_error_rate_over_populations"]
            - cells[f"A-{cal}"]["mean_error_rate_over_populations"]
        )
        for cal in CALENDARS
    }
    spearman_means = {
        cal: cells[f"E-{cal}"]["spearman_initial_vs_late_error"]["mean"] for cal in CALENDARS
    }
    # Researcher decision D-21 corrected the original documented sign before freeze.
    # Preserve the former positive-sign reading as historical evidence, not as a decision rule.
    expected_direction = {cal: -value for cal, value in spearman_means.items()}
    return {
        "mean_initial_mastery_abs_diff_from_A": {
            "value": mean_gap,
            "limit": rules["mean_initial_mastery_abs_diff_from_A_max"],
            "pass": mean_gap <= rules["mean_initial_mastery_abs_diff_from_A_max"],
            "used_in_decision": True,
        },
        "total_logit_sd_range": {
            "value": logit_sd_e,
            "limit": [sd_lo, sd_hi],
            "pass": sd_lo <= logit_sd_e <= sd_hi,
            "used_in_decision": True,
        },
        "offline_mean_error_abs_diff_from_A": {
            "value": error_gaps,
            "limit": error_gap_limit,
            "pass": all(gap <= error_gap_limit for gap in error_gaps.values()),
            "used_in_decision": True,
        },
        "informative_heterogeneity": {
            "value": expected_direction,
            "value_definition": "-Spearman(initial mastery, late error) per calendar",
            "limit": SPEARMAN_MIN,
            "pass": all(v >= SPEARMAN_MIN for v in expected_direction.values()),
            "used_in_decision": True,
        },
        "informative_heterogeneity_as_written": {
            "value": spearman_means,
            "value_definition": "Spearman(initial mastery, late error), historical positive-sign documentation error (D-21)",  # noqa: E501
            "limit": SPEARMAN_MIN,
            "pass": all(v >= SPEARMAN_MIN for v in spearman_means.values()),
            "used_in_decision": False,
        },
        "_population_count": population_count,
    }


def criteria_pass_map(criteria: Mapping[str, Any]) -> dict[str, bool]:
    return {
        name: bool(value["pass"])
        for name, value in criteria.items()
        if not name.startswith("_") and value.get("used_in_decision", False)
    }


def decide(runs: Sequence[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Pre-declared rule: keep run 1 unless a later run passes everything and run 1 does not."""
    first_label, first = runs[0]
    first_pass = criteria_pass_map(first["criteria"])
    failed_first = [name for name, ok in first_pass.items() if not ok]
    if not failed_first:
        return {
            "final_run": first_label,
            "changed_after_first_run": False,
            "reason": "all four criteria pass at run 1 with the design values; no change",
        }
    for label, candidate in runs[1:]:
        if all(criteria_pass_map(candidate["criteria"]).values()):
            return {
                "final_run": label,
                "changed_after_first_run": True,
                "reason": "one minimal change passes all four criteria; run 1 failed: "
                + ", ".join(failed_first),
            }
    return {
        "final_run": first_label,
        "changed_after_first_run": False,
        "reason": "no run passes all four criteria; run 1 stays; failures: "
        + ", ".join(failed_first),
    }


def compute_report(
    *,
    alt: EParams | None,
    alt_label: str | None,
    outcomes_path: Path | None,
    bank: StapleExerciseBank | None = None,
    workers: int = 1,
) -> dict[str, Any]:
    loaded = bank if bank is not None else load_bank_and_check_hash()
    subjects = pinned_subjects(load_fse_config())
    runs: dict[str, EParams] = {RUN1_LABEL: FIRST_RUN_E_PARAMS}
    if alt is not None:
        runs[alt_label or "run2_alternative"] = alt
    diagnostic_populations = [(r, m) for m in DIAGNOSTIC_SEEDS for r in REPLICAS]
    if outcomes_path is None:
        records = run_populations(
            runs, bank=loaded, populations=diagnostic_populations, workers=workers
        )
    else:
        outcomes_path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(outcomes_path, "wt", encoding="utf-8", compresslevel=6) as handle:

            def _write(row: list[Any]) -> None:
                handle.write(canonical_json(row) + "\n")

            records = run_populations(
                runs,
                bank=loaded,
                populations=diagnostic_populations,
                writer=_write,
                workers=workers,
            )
    information = run_populations(
        runs,
        bank=loaded,
        populations=[(r, c.MASTER_SEED) for r in REPLICAS],
        writer=None,
        workers=workers,
    )
    summaries: list[tuple[str, dict[str, Any]]] = []
    info: list[dict[str, Any]] = []
    for label in runs:
        summaries.append((label, summarize_run(records[label], subjects)))
        info.append({"label": label, **summarize_run(information[label], subjects)})
    decision = decide(summaries)
    e_constant, e_constant_residual = expected_constant_base_logit(FIRST_RUN_E_PARAMS)
    a_profile = build_profile_set(load_fse_config()).profiles["A"]
    report: dict[str, Any] = {
        "format": FORMAT,
        "contract_version": c.CONTRACT_VERSION,
        "renderer": RENDERER,
        "attribution": ATTRIBUTION,
        "lessons_per_trajectory": c.N_LESSONS,
        "populations": {
            "diagnostic": {"replicas": list(REPLICAS), "master_seeds": list(DIAGNOSTIC_SEEDS)},
            "information_only": {"replicas": list(REPLICAS), "master_seed": c.MASTER_SEED},
        },
        "master_seed_seed_purposes": [
            "agenda",
            "calendar_irregular",
            "profile_subject_draw (E assignment, E noise, A/D/E initial draws)",
            "outcome_draw (per cell)",
        ],
        "config_sha256": sha256_file(FSE_PROFILES_PATH),
        "source_profiles_sha256": sha256_file(LONGITUDINAL_PROFILES_PATH),
        "design_sha256": sha256_file(DESIGN_PATH),
        "bank_items_sha256": loaded.items_sha256,
        "bank_fingerprint": loaded.bank_fingerprint,
        "reference_values_not_used_for_generation": {
            "A_expected_arithmetic_mean_initial_mastery": (
                expected_mean_a_initial_mastery(a_profile)
            ),
            "E_expected_constant_base_logit": e_constant,
            "E_expected_constant_base_logit_residual": e_constant_residual,
        },
        "runs": [
            {"label": label, "params": params.as_json(), **summary}
            for (label, params), (_, summary) in zip(runs.items(), summaries, strict=True)
        ],
        "information_only_master_seed_populations": info,
        "decision": decision,
        "changes_after_first_run": (
            decision["reason"]
            if decision["changed_after_first_run"]
            else "NO change after the first run: the design values are kept"
        ),
    }
    if outcomes_path is not None:
        report["outcome_table"] = {
            "path": str(outcomes_path),
            "sha256": sha256_file(outcomes_path),
            "bytes": outcomes_path.stat().st_size,
            "format": "gzip JSON lines: [run, profile, calendar, replica, master_seed, lesson, "
            "elapsed_day, position, subject, y, first_exposure, gap_days, p_correct, "
            "intended_correct]",
        }
    report["content_sha256"] = fingerprint(report)
    return report


def _alt_params(args: argparse.Namespace) -> EParams:
    base = FIRST_RUN_E_PARAMS
    overrides = {
        "offset_strong": args.alt_offset_strong,
        "offset_intermediate": args.alt_offset_intermediate,
        "offset_weak": args.alt_offset_weak,
        "noise_sd": args.alt_noise_sd,
    }
    values = {
        name: getattr(base, name) if override is None else override
        for name, override in overrides.items()
    }
    return EParams(
        offset_strong=values["offset_strong"],
        offset_intermediate=values["offset_intermediate"],
        offset_weak=values["offset_weak"],
        noise_sd=values["noise_sd"],
        clip_min=base.clip_min,
        clip_max=base.clip_max,
        target_mean=base.target_mean,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FSE T1.4 offline profile-E diagnostics.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, default=None)
    parser.add_argument("--alt-label", type=str, default=None)
    parser.add_argument("--alt-offset-strong", type=float, default=None)
    parser.add_argument("--alt-offset-intermediate", type=float, default=None)
    parser.add_argument("--alt-offset-weak", type=float, default=None)
    parser.add_argument("--alt-noise-sd", type=float, default=None)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    alt = _alt_params(args) if args.alt_label is not None else None
    report = compute_report(
        alt=alt, alt_label=args.alt_label, outcomes_path=args.outcomes, workers=args.workers
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for run in report["runs"]:
        passes = criteria_pass_map(run["criteria"])
        print(run["label"], passes)
    print("decision:", report["decision"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
