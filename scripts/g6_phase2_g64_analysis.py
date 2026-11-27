"""G6.4/G6.5 analysis over the completed G6.3 semantic audit (aggregate output only).

Reads the historical Opus ledger, the GPT V3.5 ledger, both classifier ledgers, the frozen
sample manifest and the restricted causal S0 snapshots. Adjudicator provenance is kept for
every unit: Opus and GPT results are reported separately and the combined audit is always
labelled with its composition. All adjudicator judgments are AI judgments; none is a
human-validated label. No model is called and nothing individual is written: the report
contains counts, rates and intervals keyed by segment, stratum and taxonomy subject only.

    python scripts/g6_phase2_g64_analysis.py            # refuses unless the audit is complete
    python scripts/g6_phase2_g64_analysis.py --interim  # print-only smoke run, never saved
    python scripts/g6_phase2_g64_analysis.py --partial  # non-final report over adjudicated units
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import g6_phase2_codex_calibration_summary as calibration_summary
from g6_phase2_codex_audit import APPROVED, read
from g6_phase2_g63_adjudication import ADJ, DB, RATINGS, ROOT, R, _outputs
from g6_phase2_protocol_v3_4 import canonical_fp

from buildarticle.data.c064.g6.aggregation import EventSubject, Occurrence
from buildarticle.data.c064.g6.estimation import (
    cluster_bootstrap,
    mcnemar_exact,
    wilson_interval,
)
from buildarticle.data.c064.g6.evidence import HistoricalProbability
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project
from buildarticle.data.c064.g6.ranking import NORMALIZATION_VERSION
from buildarticle.data.c064.g6.reconciliation import (
    EventInput,
    compare_conditions,
    condition_rows,
    sensitivity_analysis,
)

OUTPUT = ROOT / "data/reports/c064_g6_phase2_g64_g65_analysis.json"
PARTIAL_OUTPUT = ROOT / "data/reports/c064_g6_phase2_g64_g65_partial_analysis.json"
SNAPSHOTS = R / "g64" / "s0_pre_event_snapshots.json"
SCHEMA = "c064-g6-phase2-g64-g65-analysis-v1"
ARMS = ("haiku", "jev")
ADJUDICATORS = ("opus", "gpt")
SEED = 6401
REPLICATES = 2000
AFFECTED_CANDIDATES = (
    "verb_forms.copula_selection",
    "noun_phrase.gender_number_agreement",
    "pronouns.formal_informal_address",
    "prepositions.preposition_article_contraction",
)
INDICATORS: dict[str, Callable[[Iterable[str]], bool]] = {
    "all_supported": lambda r: all(x == "SUPPORTED" for x in r),
    "all_supported_other_as_supported": lambda r: all(
        x in ("SUPPORTED", "OTHER_UNSUPPORTED") for x in r
    ),
    "any_unsupported_attribution": lambda r: "UNSUPPORTED_ATTRIBUTION" in r,
    "any_unsupported_correctness": lambda r: "UNSUPPORTED_CORRECTNESS" in r,
    "any_missed_supported_attribution": lambda r: "MISSED_SUPPORTED_ATTRIBUTION" in r,
    "any_incorrect_cross_language_projection": lambda r: "INCORRECT_CROSS_LANGUAGE_PROJECTION" in r,
    "any_unrecognized_ambiguity": lambda r: "UNRECOGNIZED_AMBIGUITY" in r,
    "any_other_unsupported": lambda r: "OTHER_UNSUPPORTED" in r,
}


@dataclass
class Unit:
    uid: str
    segment: str
    pattern_id: str
    payload_fp: str
    kind: str
    stratum: str | None
    weight: float | None  # N_h / n_h for probability patterns
    events: int
    adjudicator: str
    effort: str
    escalated: bool
    stage1: dict[str, dict[str, Any]]
    ratings: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def probability(self) -> bool:
        return self.weight is not None


def _ratings(stage2: dict[str, Any], a_is: str) -> dict[str, dict[str, str]]:
    b_is = "jev" if a_is == "haiku" else "haiku"
    return {
        arm: {item["subject_id"]: item["rating"] for item in stage2[side]}
        for side, arm in (("A", a_is), ("B", b_is))
    }


def _gpt_results() -> dict[str, tuple[str, bool, dict[str, Any], dict[str, Any], Counter[str]]]:
    """Final validated GPT stages per completed unit: effort, escalated, stage1, stage2."""
    db = sqlite3.connect((ADJ / "v3_5_audit.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    done = {
        uid
        for uid, status in db.execute(
            "SELECT unit, status FROM outcomes WHERE protocol=?", (APPROVED,)
        )
        if status == "done"
    }
    stages: dict[tuple[str, str, int], dict[str, Any]] = {}
    usage: dict[str, Counter[str]] = defaultdict(Counter)
    for uid, effort, stage, answer, raw_usage in db.execute(
        "SELECT unit, effort, stage, answer, usage FROM attempts WHERE protocol=? "
        "AND answer IS NOT NULL",
        (APPROVED,),
    ):
        stages[uid, effort, stage] = json.loads(answer)
        if raw_usage and (meter := json.loads(raw_usage)):
            usage[uid].update({k: v for k, v in meter["last"].items() if isinstance(v, int)})
    result = {}
    for uid in done:
        effort = "medium" if (uid, "medium", 2) in stages else "low"
        escalated = effort == "medium" and bool(stages.get((uid, "low", 1), {}).get("escalate"))
        result[uid] = (
            effort,
            escalated,
            stages[uid, effort, 1],
            stages[uid, effort, 2],
            usage[uid],
        )
    return result


def load(
    interim: bool,
) -> tuple[list[Unit], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    protocol = read(ROOT / "data/manifests/c064_g6_phase2_protocol_v3_5_execution.json")
    roster = read(ADJ / "v3_5_roster.json")
    if canonical_fp(protocol["protocol"]) != APPROVED:
        raise ValueError("Invalid frozen protocol")
    if canonical_fp(roster) != protocol["protocol"]["restricted_roster_sha256"]:
        raise ValueError("Invalid frozen roster")
    manifest, haiku, jev = _outputs()
    entries = {e["payload_fp"]: e for e in manifest["entries"] if e["split"] == "audit"}
    snapshots = json.loads(SNAPSHOTS.read_text(encoding="utf-8"))
    if snapshots["sample_fingerprint"] != manifest["sample_fingerprint"]:
        raise ValueError("S0 snapshots do not belong to the frozen sample")
    gpt = _gpt_results()
    remaining = {row[0] for row in roster["remaining"]}
    missing = remaining - gpt.keys()
    if missing and not interim:
        raise SystemExit(f"Semantic audit incomplete: {len(missing)} GPT units pending")
    history = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    units: list[Unit] = []
    counts: Counter[str] = Counter()
    usage: dict[str, Counter[str]] = {name: Counter() for name in ADJUDICATORS}
    for row in history.execute(
        "SELECT unit_id, segment, payload_fp, kind, a_is, effort, status, stage1, stage2, "
        "escalate, cache_creation, cache_read, input_uncached, output_tokens FROM units "
        "WHERE segment IN ('S-AUD-P','S-AUD-D') ORDER BY unit_id"
    ):
        uid, segment, pfp, kind, a_is, effort, status, s1, s2, esc, cc, cr, inp, out = row
        if status == "no_subjects":
            counts[f"{segment}:no_candidate_subjects"] += 1
            continue
        if status == "done":
            adjudicator, stage1, stage2, escalated = (
                "opus",
                json.loads(s1),
                json.loads(s2),
                bool(esc),
            )
            usage["opus"].update(
                units=1,
                cache_creation=cc or 0,
                cache_read=cr or 0,
                input=inp or 0,
                output=out or 0,
            )
        elif uid in gpt:
            effort, escalated, stage1, stage2, meter = gpt[uid]
            adjudicator = "gpt"
            usage["gpt"].update(meter)
            usage["gpt"]["units"] += 1
        else:
            counts[f"{segment}:pending"] += 1
            continue
        if uid in remaining and adjudicator != "gpt":
            raise ValueError("Roster unit adjudicated outside the GPT ledger")
        entry = entries[pfp]
        probability = [s for s in entry["selections"] if s["selection"] == "probability"]
        if (segment == "S-AUD-P") != bool(probability):
            raise ValueError("Segment and selection disagree")
        units.append(
            Unit(
                uid,
                segment,
                entry["pattern_id"],
                pfp,
                kind,
                probability[0]["stratum"] if probability else None,
                probability[0]["N"] / probability[0]["n"] if probability else None,
                len(snapshots["patterns"][entry["pattern_id"]]),
                adjudicator,
                effort,
                escalated,
                {item["subject_id"]: item for item in stage1["subjects"]},
                _ratings(stage2, a_is),
            )
        )
        counts[f"{segment}:{adjudicator}:{effort}"] += 1
    if missing:
        counts.update(_reweight_partial(units, entries))
    return units, {"haiku": haiku, "jev": jev}, snapshots, dict(counts), usage


def _reweight_partial(units: list[Unit], entries: dict[str, Any]) -> dict[str, Any]:
    """Partial audit: let adjudicated domain units represent their stratum's domain units.

    Within a stratum the adjudicated units are a hash-ordered prefix of the frozen sample,
    so the factor (domain units sampled / domain units adjudicated) keeps the stratum's
    domain total. Strata with domain units but no adjudication stay uncovered and are
    reported; estimates are then conditional on the covered strata.
    """
    domain: Counter[str] = Counter()
    population: dict[str, float] = {}
    for entry in entries.values():
        for selection in entry["selections"]:
            if selection["selection"] != "probability":
                continue
            payload = read(R / "payloads" / f"{entry['payload_fp']}.json")
            stratum = selection["stratum"]
            population[stratum] = selection["N"] / selection["n"]
            domain[stratum] += bool(payload["candidate_subjects"])
    adjudicated = Counter(u.stratum for u in units if u.probability)
    for u in units:
        if u.probability and u.stratum is not None:
            u.weight = population[u.stratum] * domain[u.stratum] / adjudicated[u.stratum]
    uncovered = {s for s, n in domain.items() if n and not adjudicated[s]}
    total = sum(population[s] * domain[s] for s in domain)
    return {
        "partial:probability_strata_with_domain_units": sum(1 for n in domain.values() if n),
        "partial:probability_strata_covered": len(adjudicated),
        "partial:uncovered_domain_population_share": sum(
            population[s] * domain[s] for s in uncovered
        )
        / total,
    }


# ------------------------------------------------------------------------- estimators


def _proportion(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson_interval(k, n) if n else (None, None)
    return {"k": k, "n": n, "rate": k / n if n else None, "wilson95": [lo, hi]}


def _ht_ratio(
    units: Sequence[Unit], value: Callable[[Unit], float], by_events: bool
) -> dict[str, Any] | None:
    """Design-weighted ratio over probability patterns with stratified bootstrap (no FPC)."""
    sample = [u for u in units if u.probability]
    if not sample:
        return None

    def statistic(items: Sequence[Unit]) -> float | None:
        mass = [(u.weight or 0.0) * (u.events if by_events else 1) for u in items]
        den = sum(mass)
        num = sum(m * value(u) for m, u in zip(mass, items, strict=True))
        return num / den if den else None

    result = cluster_bootstrap(
        sample,
        cluster=lambda u: u.uid,
        stratum=lambda u: str(u.stratum),
        statistic=statistic,
        seed=SEED,
        replicates=REPLICATES,
    )
    return {
        "estimate": result.estimate,
        "bootstrap95": [result.lower, result.upper],
        "patterns": len(sample),
        "strata": result.strata,
        "weighting": "events" if by_events else "patterns",
    }


def _indicator(unit: Unit, arm: str, name: str) -> int:
    if name == "any_non_supported":
        return 1 - _indicator(unit, arm, "all_supported")
    return int(INDICATORS[name](unit.ratings[arm].values()))


def _value(arm: str, name: str, unit: Unit) -> float:
    return float(_indicator(unit, arm, name))


def _difference(name: str, unit: Unit) -> float:
    return float(_indicator(unit, "haiku", name) - _indicator(unit, "jev", name))


def arm_metrics(units: list[Unit]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    subsets = {
        "opus": [u for u in units if u.adjudicator == "opus"],
        "gpt": [u for u in units if u.adjudicator == "gpt"],
        "combined_with_provenance": units,
    }
    for name, subset in subsets.items():
        block: dict[str, Any] = {}
        for segment in ("S-AUD-P", "S-AUD-D"):
            seg = [u for u in subset if u.segment == segment]
            block[segment] = {
                arm: {
                    "subject_ratings": dict(
                        Counter(r for u in seg for r in u.ratings[arm].values())
                    ),
                    "pattern_indicators_unweighted": {
                        ind: _proportion(sum(_indicator(u, arm, ind) for u in seg), len(seg))
                        for ind in INDICATORS
                    },
                }
                for arm in ARMS
            }
        out[name] = block
    probability = [u for u in units if u.probability]
    out["combined_design_weighted_probability"] = {
        arm: {
            ind: {
                weighting: _ht_ratio(probability, partial(_value, arm, ind), weighting == "events")
                for weighting in ("patterns", "events")
            }
            for ind in INDICATORS
        }
        for arm in ARMS
    }
    return out


def paired(units: list[Unit]) -> dict[str, Any]:
    """Haiku vs Jev on the same patterns; McNemar per adjudicator, design difference combined."""
    out: dict[str, Any] = {}
    for ind in (
        "all_supported",
        "all_supported_other_as_supported",
        "any_unsupported_attribution",
        "any_missed_supported_attribution",
        "any_other_unsupported",
    ):
        block: dict[str, Any] = {}
        for name, subset in (
            ("opus", [u for u in units if u.adjudicator == "opus" and u.probability]),
            ("gpt", [u for u in units if u.adjudicator == "gpt" and u.probability]),
            ("combined_with_provenance", [u for u in units if u.probability]),
        ):
            pairs = [(_indicator(u, "haiku", ind), _indicator(u, "jev", ind)) for u in subset]
            haiku_only = sum(a > b for a, b in pairs)
            jev_only = sum(b > a for a, b in pairs)
            block[name] = {
                "patterns": len(pairs),
                "both": sum(a and b for a, b in pairs),
                "haiku_only": haiku_only,
                "jev_only": jev_only,
                "neither": sum(not a and not b for a, b in pairs),
                "mcnemar_exact_p_unweighted": mcnemar_exact(haiku_only, jev_only),
            }
        block["combined_design_weighted_difference_haiku_minus_jev"] = _ht_ratio(
            units,
            partial(_difference, ind),
            False,
        )
        out[ind] = block
    return out


def composition(units: list[Unit]) -> dict[str, Any]:
    """Sample composition by adjudicator and a direct standardization over shared strata."""
    strata: dict[str, Counter[str]] = defaultdict(Counter)
    for u in units:
        strata[u.adjudicator][u.stratum or f"directed|{u.kind}"] += 1
    shared = sorted(
        s for s in strata["opus"].keys() & strata["gpt"].keys() if not s.startswith("directed")
    )
    weights = {
        s: next(
            u.weight * strata["opus"][s] + u.weight * strata["gpt"][s]  # type: ignore[operator]
            for u in units
            if u.stratum == s
        )
        for s in shared
    }
    standardized: dict[str, dict[str, Any]] = {}
    for adjudicator in ADJUDICATORS:
        standardized[adjudicator] = {}
        for arm in ARMS:
            for ind in ("all_supported", "any_other_unsupported"):
                num = den = 0.0
                for s in shared:
                    cell = [u for u in units if u.adjudicator == adjudicator and u.stratum == s]
                    num += weights[s] * sum(_indicator(u, arm, ind) for u in cell) / len(cell)
                    den += weights[s]
                standardized[adjudicator][f"{arm}:{ind}"] = num / den if den else None
    return {
        "by_adjudicator_stratum": {k: dict(sorted(v.items())) for k, v in strata.items()},
        "kinds": {
            a: dict(Counter(u.kind for u in units if u.adjudicator == a)) for a in ADJUDICATORS
        },
        "shared_probability_strata": len(shared),
        "standardized_over_shared_strata": standardized,
        "note": "Opus adjudicated the first units of the seeded order; GPT the rest. Order is "
        "hash-based, so composition differences are chance-driven but not stratified; "
        "adjudicator identity remains confounded with the units each adjudicated.",
    }


def other_unsupported(units: list[Unit], outputs: dict[str, Any]) -> dict[str, Any]:
    """Where OTHER_UNSUPPORTED falls, by classifier decision and adjudicator stage-1 judgment."""
    out: dict[str, Any] = {}
    for adjudicator in ADJUDICATORS:
        block: dict[str, Any] = {}
        for arm in ARMS:
            by_assess: dict[str, Counter[str]] = defaultdict(Counter)
            relation: Counter[str] = Counter()
            transitions: Counter[str] = Counter()
            neutral: Counter[str] = Counter()
            for u in units:
                if u.adjudicator != adjudicator:
                    continue
                for raw in outputs[arm][u.payload_fp]["subjects"]:
                    sid = raw["subject_id"]
                    rating = u.ratings[arm][sid]
                    cell = by_assess[f"{raw['assessability']}|{raw['state']}"]
                    cell["decisions"] += 1
                    cell["other_unsupported"] += rating == "OTHER_UNSUPPORTED"
                    if rating == "OTHER_UNSUPPORTED":
                        ref = u.stage1[sid]
                        transitions[
                            f"{raw['assessability']}->{ref['assessability']}"
                            f"|{raw['state']}->{ref['state']}"
                        ] += 1
                        neutral[
                            "projection_neutral"
                            if all(
                                project(_observation(raw), p, event_has_errors=u.kind == "error")
                                == project(_observation(ref), p, event_has_errors=u.kind == "error")
                                for p in Policy
                            )
                            else "projection_changing"
                        ] += 1
                        relation[
                            "assessability_"
                            + (
                                "same"
                                if ref["assessability"] == raw["assessability"]
                                else "differs"
                            )
                            + "|state_"
                            + ("same" if ref["state"] == raw["state"] else "differs")
                        ] += 1
            block[arm] = {
                "by_classifier_assessability_state": {
                    k: {**dict(v), "rate": v["other_unsupported"] / v["decisions"]}
                    for k, v in sorted(by_assess.items())
                },
                "relation_to_adjudicator_stage1": dict(sorted(relation.items())),
                "classifier_to_adjudicator_stage1_transitions": dict(sorted(transitions.items())),
                "same_projection_under_all_five_policies": dict(sorted(neutral.items())),
                "classifier_assessability_usage": dict(
                    Counter(
                        raw["assessability"]
                        for u in units
                        if u.adjudicator == adjudicator
                        for raw in outputs[arm][u.payload_fp]["subjects"]
                    )
                ),
            }
        block["stage1_assessability_usage"] = dict(
            Counter(
                r["assessability"]
                for u in units
                if u.adjudicator == adjudicator
                for r in u.stage1.values()
            )
        )
        out[adjudicator] = block
    return out


def cross_language(units: list[Unit], outputs: dict[str, Any]) -> dict[str, Any]:
    prior: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    affected: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    for u in units:
        payload = read(R / "payloads" / f"{u.payload_fp}.json")
        priors = {
            s["subject_id"]: s["correspondence_prior"].split(":", 1)[0]
            for s in payload["candidate_subjects"]
        }
        for sid, ref in u.stage1.items():
            klass = priors[sid]
            groups = [prior[klass]] + ([affected[sid]] if sid in AFFECTED_CANDIDATES else [])
            for group in groups:
                group[f"{u.adjudicator}:stage1_assessability"][ref["assessability"]] += 1
                group[f"{u.adjudicator}:stage1_state"][ref["state"]] += 1
                for arm in ARMS:
                    raw = next(
                        s for s in outputs[arm][u.payload_fp]["subjects"] if s["subject_id"] == sid
                    )
                    group[f"{arm}:assessability"][raw["assessability"]] += 1
                    group[f"{arm}:{u.adjudicator}:rating"][u.ratings[arm][sid]] += 1

    def plain(d: dict[str, dict[str, Counter[str]]]) -> dict[str, Any]:
        return {k: {kk: dict(vv) for kk, vv in sorted(v.items())} for k, v in sorted(d.items())}

    return {
        "by_correspondence_prior_class": plain(prior),
        "affected_spanish_only_candidates": plain(affected),
        "caveat": "The prior is part of every payload; conformity with it is not independent "
        "validation of assessability.",
    }


def _observation(item: dict[str, Any]) -> Observation:
    return Observation(
        item["subject_id"], State(item["state"]), item["assessability"] in ("ASSESSABLE", "PARTIAL")
    )


def policies(units: list[Unit], outputs: dict[str, Any]) -> dict[str, Any]:
    """Each policy applied to classifier and to adjudicator stage-1 states (AI reference)."""
    out: dict[str, Any] = {}
    for segment in ("S-AUD-P", "S-AUD-D"):
        seg_block: dict[str, Any] = {}
        for arm in ARMS:
            arm_block: dict[str, Any] = {}
            for policy in Policy:
                cells: dict[str, Counter[str]] = defaultdict(Counter)
                weighted: Counter[str] = Counter()
                for u in units:
                    if u.segment != segment:
                        continue
                    errors = u.kind == "error"
                    for raw in outputs[arm][u.payload_fp]["subjects"]:
                        mine = project(_observation(raw), policy, event_has_errors=errors)
                        ref = project(
                            _observation(u.stage1[raw["subject_id"]]),
                            policy,
                            event_has_errors=errors,
                        )
                        key = (
                            "both"
                            if mine is not None and ref is not None
                            else "classifier_only"
                            if mine is not None
                            else "reference_only"
                            if ref is not None
                            else "neither"
                        )
                        for name in (u.adjudicator, "combined"):
                            c = cells[name]
                            c["rows"] += 1
                            c[key] += 1
                            c["classifier_errors"] += mine == 1
                            c["reference_errors"] += ref == 1
                            c["agree_when_both"] += key == "both" and mine == ref
                        if u.probability:
                            w = u.weight or 0.0
                            weighted["rows"] += w  # type: ignore[assignment]
                            weighted[key] += w  # type: ignore[assignment]
                            weighted["agree_when_both"] += w * (key == "both" and mine == ref)  # type: ignore[assignment]
                arm_block[policy.value] = {
                    name: {
                        **dict(c),
                        "classifier_coverage": (c["both"] + c["classifier_only"]) / c["rows"],
                        "reference_coverage": (c["both"] + c["reference_only"]) / c["rows"],
                        "agreement_when_both": c["agree_when_both"] / c["both"]
                        if c["both"]
                        else None,
                    }
                    for name, c in sorted(cells.items())
                    if c["rows"]
                }
                if weighted["rows"]:
                    arm_block[policy.value]["combined_design_weighted"] = {
                        "classifier_coverage": (weighted["both"] + weighted["classifier_only"])
                        / weighted["rows"],
                        "reference_coverage": (weighted["both"] + weighted["reference_only"])
                        / weighted["rows"],
                        "agreement_when_both": weighted["agree_when_both"] / weighted["both"]
                        if weighted["both"]
                        else None,
                    }
            seg_block[arm] = arm_block
        out[segment] = seg_block
    return out


def classifier_agreement(units: list[Unit], outputs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for segment in ("S-AUD-P", "S-AUD-D"):
        c: Counter[str] = Counter()
        for u in units:
            if u.segment != segment:
                continue
            h = {s["subject_id"]: s for s in outputs["haiku"][u.payload_fp]["subjects"]}
            j = {s["subject_id"]: s for s in outputs["jev"][u.payload_fp]["subjects"]}
            c["patterns"] += 1
            c["error_set_match"] += {
                k for k, v in h.items() if v["state"] == "ERROR_SUPPORTED"
            } == {k for k, v in j.items() if v["state"] == "ERROR_SUPPORTED"}
            c["all_states_and_assessability_match"] += all(
                (h[k]["state"], h[k]["assessability"]) == (j[k]["state"], j[k]["assessability"])
                for k in h
            )
            for k in h:
                c["subjects"] += 1
                c["state_match"] += h[k]["state"] == j[k]["state"]
                c["assessability_match"] += h[k]["assessability"] == j[k]["assessability"]
        out[segment] = dict(c)
    return out


# ------------------------------------------------------------------------------ S0 (G6.4)


def _event_subjects(event_id: str, subjects: list[dict[str, Any]]) -> tuple[EventSubject, ...]:
    result = []
    for s in subjects:
        state = State(s["state"])
        assessable = s["assessability"] in ("ASSESSABLE", "PARTIAL")
        occurrence = Occurrence(
            s["subject_id"],
            state,
            assessable,
            tuple(s["direct_positions"]),
            tuple(s["relational_positions"]),
        )
        result.append(
            EventSubject(event_id, s["subject_id"], True, state, assessable, (occurrence,), False)
        )
    return tuple(result)


def s0(units: list[Unit], outputs: dict[str, Any], snapshots: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for segment in ("S-AUD-P", "S-AUD-D"):
        seg: dict[str, Any] = {}
        for arm in ARMS:
            events: list[EventInput] = []
            owner: dict[str, Unit] = {}
            for u in units:
                if u.segment != segment:
                    continue
                subjects = outputs[arm][u.payload_fp]["subjects"]
                for k, snap in enumerate(snapshots["patterns"][u.pattern_id]):
                    event_id = f"{u.uid}#{k}"
                    owner[event_id] = u
                    history = tuple(
                        HistoricalProbability(
                            i,
                            c,
                            f,
                            (c + 1) / (c + f + 2),
                            "S0",
                            NORMALIZATION_VERSION,
                            f"pre_event:{event_id}",
                        )
                        for i, (c, f) in enumerate(snap["support"])
                    )
                    events.append(
                        EventInput(
                            _event_subjects(event_id, subjects), history, snap["event_has_errors"]
                        )
                    )
            rows = condition_rows(events)
            summary = compare_conditions(rows)
            # AI-reference check: soft labels and contradictions against the adjudicator.
            soft: dict[str, list[float]] = defaultdict(list)
            contradictions: Counter[str] = Counter()
            baseline: Counter[str] = Counter()
            for row in rows:
                u = owner[row.subject.event_id]
                sid = row.subject.subject_id
                aux = row.auxiliary
                reference = u.stage1[sid]["state"]
                if aux.experimental_soft_label is not None:
                    soft[f"{u.adjudicator}:{reference}"].append(aux.experimental_soft_label)
                    soft[f"combined:{reference}"].append(aux.experimental_soft_label)
                if row.subject.state in (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED):
                    supported = u.ratings[arm][sid] == "SUPPORTED"
                    target = contradictions if aux.contradiction else baseline
                    target[f"{u.adjudicator}:{'supported' if supported else 'not_supported'}"] += 1
                    target[f"combined:{'supported' if supported else 'not_supported'}"] += 1
            seg[arm] = {
                "events": len(events),
                "overall": summary["overall"],
                "contradiction_kinds": summary["contradiction_kinds"],
                "by_support_band": summary["by_support_band"],
                "sensitivity_k_min": {
                    k: v["overall"] for k, v in sensitivity_analysis(events)["grid"].items()
                },
                "soft_label_by_adjudicator_stage1_state": {
                    k: {"event_rows": len(v), "mean": sum(v) / len(v)}
                    for k, v in sorted(soft.items())
                },
                "contradiction_rows_by_adjudicator_rating": dict(sorted(contradictions.items())),
                "non_contradiction_supported_rows_by_adjudicator_rating": dict(
                    sorted(baseline.items())
                ),
            }
        out[segment] = seg
    out["unit_of_analysis"] = (
        "event-subject rows; all events of an exact pattern share the "
        "classifier state and differ only in their causal S0 snapshot"
    )
    return out


# ---------------------------------------------------------------------- workload (G6.5)


def _disagree(outputs: dict[str, Any], payload_fp: str) -> float:
    haiku, jev = (
        sorted(outputs[arm][payload_fp]["subjects"], key=lambda s: s["subject_id"]) for arm in ARMS
    )
    return float(
        any(
            (h["state"], h["assessability"]) != (j["state"], j["assessability"])
            for h, j in zip(haiku, jev, strict=True)
        )
    )


def opus_retest() -> dict[str, Any]:
    """Opus test-retest on the five development units adjudicated twice (exploratory)."""
    db = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    rows = {
        uid: (pfp, json.loads(s1), json.loads(s2), a_is)
        for uid, pfp, s1, s2, a_is in db.execute(
            "SELECT unit_id, payload_fp, stage1, stage2, a_is FROM units "
            "WHERE segment IN ('S-CAL','S-RETEST') AND status='done'"
        )
    }
    result: Counter[str] = Counter()
    for k in range(1, 6):
        first, second = rows[f"C{k:02d}"], rows[f"R{k:02d}"]
        if first[0] != second[0]:
            raise ValueError("Retest unit does not repeat its calibration payload")
        a = {s["subject_id"]: s for s in first[1]["subjects"]}
        b = {s["subject_id"]: s for s in second[1]["subjects"]}
        result["pairs"] += 1
        result["supported_error_set_matches"] += {
            k for k, v in a.items() if v["state"] == "ERROR_SUPPORTED"
        } == {k for k, v in b.items() if v["state"] == "ERROR_SUPPORTED"}
        for sid in a:
            result["subjects"] += 1
            result["state_matches"] += a[sid]["state"] == b[sid]["state"]
            result["assessability_matches"] += a[sid]["assessability"] == b[sid]["assessability"]
        ra, rb = _ratings(first[2], first[3]), _ratings(second[2], second[3])
        for arm in ARMS:
            for sid, rating in ra[arm].items():
                result["ratings"] += 1
                result["rating_matches"] += rating == rb[arm][sid]
    return {**dict(result), "note": "Five development pairs; exploratory reliability only."}


def _quota_per_unit(progress_quota: dict[str, Any]) -> dict[str, Any]:
    """Measured quota points per adjudicated unit from batches without an intervening reset."""
    short = weekly = 0.0
    units = 0
    lines: list[str] = []
    for log in (ADJ / "v3_5_batch_log.jsonl", ADJ / "v3_5_batch_loop_log.jsonl"):
        if log.is_file():
            lines += log.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines:
        try:
            record = json.loads(line.replace("\x00", "")) if "{" in line else {}
        except json.JSONDecodeError:
            continue  # partial or re-encoded console lines are not batch records
        first, last = record.get("quota_first"), record.get("quota_last")
        if record.get("event") != "batch" or not record.get("units") or not first or not last:
            continue
        start = first["used_percent"]
        if last[0] < start[0] or last[1] < start[1]:
            continue  # a window renewed inside the batch; the delta is not interpretable
        short += last[0] - start[0]
        weekly += last[1] - start[1]
        units += record["units"]
    first_session = progress_quota.get("latest_used_percent_5h", 0) - progress_quota.get(
        "start_used_percent_5h", 0
    )
    first_weekly = progress_quota.get("latest_used_percent_weekly", 0) - progress_quota.get(
        "start_used_percent_weekly", 0
    )
    return {
        "logged_batches_units": units,
        "short_window_points_per_unit": short / units if units else first_session / 26,
        "weekly_points_per_unit": weekly / units if units else first_weekly / 26,
        "source": "logged batches" if units else "first audit session (26 units)",
        "first_session_short_window_points": first_session,
        "first_session_units": 26,
        "note": "Integer percentages reported by the account; per-unit values are coarse.",
    }


def workload(
    units: list[Unit],
    outputs: dict[str, Any],
    counts: dict[str, Any],
    usage: dict[str, Counter[str]],
    preparation: dict[str, Any],
    quota: dict[str, Any],
) -> dict[str, Any]:
    aggregate = read(ROOT / "data/reports/c064_g6_pilot_population_aggregate.json")
    population = {
        "error": aggregate["unique_error_patterns"],
        "correct": aggregate["unique_correct_patterns"],
    }
    rates: dict[str, Any] = {}
    projected: dict[str, Any] = {}
    for kind, size in population.items():
        subset = [u for u in units if u.kind == kind]
        block = {
            f"review_{arm}": _ht_ratio(subset, partial(_value, arm, "any_non_supported"), False)
            for arm in ARMS
        }
        block["classifier_disagreement"] = _ht_ratio(
            subset, lambda u: _disagree(outputs, u.payload_fp), False
        )
        rates[kind] = block
        projected[kind] = {
            name: None if value is None else round(value["estimate"] * size)
            for name, value in block.items()
        }
    per_unit = {
        name: {k: v / meter["units"] for k, v in meter.items() if k != "units"}
        for name, meter in usage.items()
        if meter["units"]
    }
    escalations = Counter((u.adjudicator, u.escalated) for u in units)
    quota_rates = _quota_per_unit(quota)
    windows = None
    if quota_rates["short_window_points_per_unit"]:
        per_window = 73 / quota_rates["short_window_points_per_unit"]
        windows = {
            "units_per_short_window_at_73pct": per_window,
            "short_windows_for_projected_error_disagreements": None
            if projected["error"]["classifier_disagreement"] is None
            else projected["error"]["classifier_disagreement"] / per_window,
        }
    return {
        "status": "MEASURED_PILOT_RATES_WITH_PLANNING_EXTRAPOLATION",
        "population_patterns": population,
        "usable_error_events": aggregate["counts"]["usable_error_events"],
        "no_candidate_subject_patterns_in_audit": {
            k: v for k, v in counts.items() if "no_candidate" in k
        },
        "design_weighted_rates_by_kind": rates,
        "projected_patterns_by_kind": projected,
        "projection_note": "Pilot design-weighted rates times population pattern counts. "
        "Patterns without candidate subjects are outside the domain. Planning orders of "
        "magnitude only; AI-adjudicated, not human-validated.",
        "adjudicator_tokens_per_unit": per_unit,
        "adjudicator_escalations": {f"{a}:{e}": n for (a, e), n in sorted(escalations.items())},
        "gpt_quota_per_unit": quota_rates,
        "gpt_subscription_capacity": windows,
        "gpt_quota_first_session": quota,
        "planning_projection": preparation.get("production_projection_planning_only"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interim", action="store_true")
    mode.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    units, outputs, snapshots, counts, usage = load(args.interim or args.partial)
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        calibration_summary.main()
    calibration = json.loads(buffer.getvalue())
    preparation = read(ROOT / "data/reports/c064_g6_phase2_audit_preparation.json")
    progress = read(ROOT / "data/reports/c064_g6_phase2_audit_progress.json")
    for u in units:
        for arm in ARMS:
            if set(u.ratings[arm]) != set(u.stage1):
                raise ValueError("Ratings do not cover every candidate subject")
    report = {
        "schema": SCHEMA,
        "status": "INTERIM_NOT_FOR_REPORTING"
        if args.interim
        else "PARTIAL_AUDIT_NOT_FINAL"
        if args.partial
        else "COMPLETE_AI_ADJUDICATED",
        "protocol_fingerprint": APPROVED,
        "ratings_vocabulary": list(RATINGS),
        "human_validation": "NONE: every reference here is an AI adjudication; agreement with "
        "it is AI agreement, not human-validated accuracy.",
        "provenance": counts,
        "composition": composition(units),
        "arm_metrics": arm_metrics(units),
        "paired_haiku_vs_jev": paired(units),
        "other_unsupported_investigation": other_unsupported(units, outputs),
        "calibration_gpt_vs_opus_exploratory": calibration,
        "opus_test_retest_exploratory": opus_retest(),
        "cross_language_assessability": cross_language(units, outputs),
        "classifier_agreement": classifier_agreement(units, outputs),
        "policies": policies(units, outputs),
        "s0_reconciliation": s0(units, outputs, snapshots),
        "workload": workload(units, outputs, counts, usage, preparation, progress.get("quota", {})),
    }
    text = json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    if args.interim:
        print(text)
        return
    target = PARTIAL_OUTPUT if args.partial else OUTPUT
    target.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"written": target.relative_to(ROOT).as_posix(), "units": len(units)}))


if __name__ == "__main__":
    main()
