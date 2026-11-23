"""Deterministic, versioned offline aggregators S0-S7 over STORED predictions only.

No function here can call Haiku or Jev. Every aggregator maps one :class:`Obs` (two Haiku passes and
one Jev V3 observation for a content key) to the same record schema::

    strategy_id, strategy_version, content_key, final_tags, review_status, provisional_tags,
    disputed_tags, unresolved_tags, evidence_provenance, aggregation_trace

Conventions that every strategy shares:

* a source that is not ``classified`` contributes no positive tag; it is *unassessed*, not negative;
* the two Haiku passes come from one model family and are correlated observations, never two
  independent experts; Jev is the only heterogeneous source;
* a Jev subject absent from its final tags is an explicit negative only when ``Source.states`` says
  so (see :mod:`buildarticle.data.c062.states`); otherwise it is unassessed;
* nothing here modifies a stored prediction or invents a tag that no source proposed.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Any

VERSION = "c062-v1"
CLASSIFIED = "classified"
MISSING = "missing"
J_POS, J_NEG, J_UNK = "positive", "explicit_negative", "unassessed"


@dataclass(frozen=True)
class Source:
    name: str
    status: str
    tags: frozenset[str] = frozenset()
    states: Mapping[str, str] = field(default_factory=dict)  # Jev only: subject -> state
    uncertain: frozenset[str] = frozenset()

    @property
    def positives(self) -> frozenset[str]:
        return self.tags if self.status == CLASSIFIED else frozenset()

    @property
    def classified(self) -> bool:
        return self.status == CLASSIFIED

    def jev_state(self, subject: str) -> str:
        if subject in self.positives:
            return J_POS
        st = self.states.get(subject)
        return J_NEG if st == "explicit_negative" else J_UNK


@dataclass(frozen=True)
class Obs:
    content_key: str
    h1: Source
    h2: Source
    jev: Source
    routing: Mapping[str, Any] | None = None


def missing(name: str) -> Source:
    return Source(name, MISSING)


def _record(
    sid: str,
    ck: str,
    final: set[str] | frozenset[str],
    review: str,
    *,
    provisional: set[str] | frozenset[str] = frozenset(),
    disputed: set[str] | frozenset[str] = frozenset(),
    unresolved: set[str] | frozenset[str] = frozenset(),
    provenance: dict[str, Any] | None = None,
    trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "strategy_id": sid,
        "strategy_version": VERSION,
        "content_key": ck,
        "final_tags": sorted(final),
        "review_status": review,
        "provisional_tags": sorted(provisional),
        "disputed_tags": sorted(disputed),
        "unresolved_tags": sorted(unresolved),
        "evidence_provenance": provenance or {},
        "aggregation_trace": trace or {},
    }


def _sources(o: Obs, tags: set[str] | frozenset[str]) -> dict[str, list[str]]:
    srcs = (("H1", o.h1), ("H2", o.h2), ("JEV", o.jev))
    return {t: [n for n, s in srcs if t in s.positives] for t in sorted(tags)}


def _status_trace(o: Obs) -> dict[str, str]:
    return {"H1": o.h1.status, "H2": o.h2.status, "JEV": o.jev.status}


# ------------------------------------------------------------------------------------------ S0


def _baseline(sid: str, pick: Callable[[Obs], Source]) -> Callable[[Obs], dict[str, Any]]:
    def run(o: Obs) -> dict[str, Any]:
        src = pick(o)
        review = "classified" if src.classified and src.tags else f"unresolved_{src.status}"
        return _record(
            sid,
            o.content_key,
            src.positives,
            review,
            unresolved=set(src.uncertain) if not src.classified else set(),
            provenance=_sources(o, src.positives),
            trace={"source": src.name, "status": src.status},
        )

    return run


# ------------------------------------------------------------------------------------- S1 / S2


def s1_intersection(o: Obs) -> dict[str, Any]:
    a, b = o.h1.positives, o.h2.positives
    both = o.h1.classified and o.h2.classified
    final = a & b
    union = a | b
    if both and final:
        review = "accepted_interpass_intersection"
    elif both:
        review = "unresolved_no_common_tags"
    elif o.h1.classified or o.h2.classified:
        review = "unresolved_single_pass"
    else:
        review = "abstained_both_passes"
    return _record(
        "S1",
        o.content_key,
        final,
        review,
        disputed=union - final,
        provenance=_sources(o, union),
        trace={
            "rule": "H1 ∩ H2",
            "pass_exclusive_tags_kept_in_disputed": sorted(union - final),
            "statuses": _status_trace(o),
        },
    )


def s2_union(o: Obs) -> dict[str, Any]:
    union = o.h1.positives | o.h2.positives
    review = "exploratory_union" if union else "abstained_both_passes"
    return _record(
        "S2",
        o.content_key,
        union,
        review,
        provenance=_sources(o, union),
        trace={
            "rule": "H1 ∪ H2 (exploratory high-coverage baseline)",
            "intersection": sorted(o.h1.positives & o.h2.positives),
            "statuses": _status_trace(o),
        },
    )


# ------------------------------------------------------------------------------------------ S3


def s3_frequency(o: Obs) -> dict[str, Any]:
    """Raw positive support over (H1, H2, JEV); thresholds are candidate rules."""
    universe = o.h1.positives | o.h2.positives | o.jev.positives
    ranking: list[dict[str, Any]] = []
    for t in sorted(universe):
        srcs = [n for n, s in (("H1", o.h1), ("H2", o.h2), ("JEV", o.jev)) if t in s.positives]
        ranking.append(
            {
                "subject_id": t,
                "positive_count": len(srcs),
                "sources": srcs,
                "haiku_count": sum(n != "JEV" for n in srcs),
                "jev_state": o.jev.jev_state(t),
            }
        )
    ranking.sort(key=lambda r: (-r["positive_count"], r["jev_state"] != J_POS, r["subject_id"]))
    t2 = {r["subject_id"] for r in ranking if r["positive_count"] >= 2}
    t3 = {r["subject_id"] for r in ranking if r["positive_count"] >= 3}
    single = [r for r in ranking if r["positive_count"] == 1]
    rejected = {r["subject_id"] for r in single if r["jev_state"] == J_NEG}
    provisional = {r["subject_id"] for r in single} - rejected
    if t2:
        review = "accepted_at_least_2_of_3"
    elif single:
        review = "unresolved_single_support_only"
    else:
        review = "no_candidate_tags"
    return _record(
        "S3",
        o.content_key,
        t2,
        review,
        provisional=provisional,
        disputed=rejected,
        provenance=_sources(o, universe),
        trace={
            "default_threshold": ">=2 of 3 positive proposals (candidate rule, not calibrated)",
            "ranking": ranking,
            "final_tags_at_threshold_1": sorted(universe),
            "final_tags_at_threshold_2": sorted(t2),
            "final_tags_at_threshold_3": sorted(t3),
            "note": "H1 and H2 are correlated realisations of one model family; a 2-of-3 pair "
            "made only of H1+H2 is Haiku-only support",
            "statuses": _status_trace(o),
        },
    )


# ------------------------------------------------------------------------------------------ S4

TIERS = {
    "T1_corroborated_stable": 1,
    "T2_cross_model_partial": 2,
    "T3u_haiku_stable_jev_unassessed": 3,
    "T5_jev_only": 4,
    "T4u_single_haiku_jev_unassessed": 5,
    "T3n_haiku_stable_jev_rejected": 6,
    "T4n_single_haiku_jev_rejected": 7,
}


def tier_of(o: Obs, t: str) -> str:
    n_h = (t in o.h1.positives) + (t in o.h2.positives)
    j = o.jev.jev_state(t)
    if j == J_POS:
        return {2: "T1_corroborated_stable", 1: "T2_cross_model_partial", 0: "T5_jev_only"}[n_h]
    rejected = j == J_NEG
    if n_h == 2:
        return "T3n_haiku_stable_jev_rejected" if rejected else "T3u_haiku_stable_jev_unassessed"
    return "T4n_single_haiku_jev_rejected" if rejected else "T4u_single_haiku_jev_unassessed"


def s4_balanced(o: Obs, sid: str = "S4") -> dict[str, Any]:
    universe = o.h1.positives | o.h2.positives | o.jev.positives
    tiers = {t: tier_of(o, t) for t in sorted(universe)}
    final = {
        t for t, k in tiers.items() if k in ("T1_corroborated_stable", "T2_cross_model_partial")
    }
    prov = {t for t, k in tiers.items() if k in ("T3u_haiku_stable_jev_unassessed", "T5_jev_only")}
    disp = {
        t
        for t, k in tiers.items()
        if k in ("T3n_haiku_stable_jev_rejected", "T4n_single_haiku_jev_rejected")
    }
    unres = {t for t, k in tiers.items() if k == "T4u_single_haiku_jev_unassessed"}
    open_q = prov | disp | unres
    if final and not open_q:
        review = "accepted_corroborated"
    elif final:
        review = "accepted_with_open_questions"
    elif prov:
        review = "provisional_only"
    elif disp or unres:
        review = "disputed_or_unresolved_only"
    else:
        review = "no_candidate_tags"
    ranking = sorted(tiers.items(), key=lambda kv: (TIERS[kv[1]], kv[0]))
    return _record(
        sid,
        o.content_key,
        final,
        review,
        provisional=prov,
        disputed=disp,
        unresolved=unres,
        provenance={
            t: {
                "tier": k,
                "tier_rank": TIERS[k],
                "sources": _sources(o, {t})[t],
                "jev_state": o.jev.jev_state(t),
            }
            for t, k in tiers.items()
        },
        trace={
            "rule": "final = T1 ∪ T2 (Jev plus >=1 Haiku pass); T3u/T5 provisional; T3n/T4n "
            "disputed (Jev explicit negative); T4u unresolved",
            "corroboration_ranking": [
                {"subject_id": t, "tier": k, "rank": TIERS[k]} for t, k in ranking
            ],
            "statuses": _status_trace(o),
        },
    )


# ------------------------------------------------------------------------------------------ S5


def _fallback(o: Obs, sid: str, rule: str) -> dict[str, Any]:
    if o.jev.classified and o.jev.tags:
        haiku = o.h1.positives | o.h2.positives
        return _record(
            sid,
            o.content_key,
            o.jev.positives,
            "jev_primary",
            provenance=_sources(o, o.jev.positives),
            trace={
                "used": "jev",
                "haiku_tags_not_in_jev_kept_for_audit": sorted(haiku - o.jev.positives),
                "statuses": _status_trace(o),
            },
        )
    a, b = o.h1.positives, o.h2.positives
    both = o.h1.classified and o.h2.classified
    union, inter = a | b, a & b
    trace: dict[str, Any] = {
        "used": f"haiku_fallback_{rule}",
        "jev_status": o.jev.status,
        "statuses": _status_trace(o),
    }
    if rule == "union":
        final: set[str] | frozenset[str] = union
        review = "fallback_haiku_union" if union else "fallback_abstained"
        disputed: set[str] | frozenset[str] = frozenset()
    elif rule == "intersection":
        final = inter
        review = (
            "fallback_haiku_intersection"
            if inter
            else ("fallback_unresolved" if union else "fallback_abstained")
        )
        disputed = union - inter
    else:  # stable_plus_disputed
        final = inter
        review = (
            "fallback_haiku_stable_plus_disputed"
            if inter
            else ("fallback_unresolved" if union else "fallback_abstained")
        )
        disputed = union - inter
    trace["both_haiku_passes_classified"] = both
    return _record(
        sid,
        o.content_key,
        final,
        review,
        disputed=disputed,
        provenance=_sources(o, union),
        trace=trace,
    )


def s5a(o: Obs) -> dict[str, Any]:
    return _fallback(o, "S5a", "intersection")


def s5b(o: Obs) -> dict[str, Any]:
    return _fallback(o, "S5b", "union")


def s5c(o: Obs) -> dict[str, Any]:
    return _fallback(o, "S5c", "stable_plus_disputed")


# ------------------------------------------------------------------------------------------ S6


def s6_selective(o: Obs) -> dict[str, Any]:
    """Frozen C0.6.1 router: only routed items (risk tiers + stratified controls) get Jev."""
    r = o.routing or {}
    if r.get("selected_for_review"):
        rec = s4_balanced(o, "S6")
        rec["aggregation_trace"]["regime"] = "routed: Jev verification, S4 evidence tiers"
        rec["aggregation_trace"]["routing"] = dict(r)
        return rec
    a, b = o.h1.positives, o.h2.positives
    inter = a & b
    rec = _record(
        "S6",
        o.content_key,
        inter,
        "haiku_low_risk_unverified" if inter else "unresolved_no_common_tags",
        disputed=(a | b) - inter,
        provenance=_sources(replace(o, jev=missing("JEV")), a | b),
        trace={
            "regime": "not routed: Haiku H1 ∩ H2, no Jev request",
            "routing": dict(r),
            "jev_not_requested": True,
            "statuses": {"H1": o.h1.status, "H2": o.h2.status, "JEV": "not_requested"},
        },
    )
    return rec


# ------------------------------------------------------------------------------------------ S7


def relation_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def s7_compat(o: Obs, relations: Mapping[tuple[str, str], Mapping[str, Any]]) -> dict[str, Any]:
    """S4 plus compatibility review flags. Tags are NEVER changed or added by this layer."""
    base = s4_balanced(o, "S7")
    held = set(base["final_tags"]) | set(base["provisional_tags"])
    proposed = held | set(base["disputed_tags"]) | set(base["unresolved_tags"])
    haiku = o.h1.positives | o.h2.positives
    suspicious, compatible, explained = [], [], []
    for a, b in combinations(sorted(proposed), 2):
        rel = relations.get(relation_key(a, b))
        if rel is None:
            continue
        entry = {
            "pair": [a, b],
            "relation": rel["relation"],
            "both_held_in_final_or_provisional": a in held and b in held,
        }
        if rel["relation"] in ("conditionally_conflicting", "potentially_redundant"):
            suspicious.append(entry)
        elif rel["relation"] in ("compatible", "partial_overlap") and a in held and b in held:
            compatible.append(entry)
    for a in sorted(haiku - o.jev.positives):
        for b in sorted(o.jev.positives - haiku):
            rel = relations.get(relation_key(a, b))
            if rel and rel["relation"] in ("partial_overlap", "potentially_redundant"):
                explained.append({"haiku_only": a, "jev_only": b, "relation": rel["relation"]})
    flagged = bool(suspicious or explained)
    base["review_status"] = base["review_status"] + ("+compat_flagged" if flagged else "")
    base["aggregation_trace"]["compatibility_review"] = {
        "status": "exploratory_in_sample",
        "tags_modified": False,
        "suspicious_pairs": suspicious,
        "consistent_overlap_pairs": compatible,
        "disagreements_explainable_by_overlap": explained,
        "held_tags": sorted(held),
        "all_proposed_tags": sorted(proposed),
    }
    return base


# ----------------------------------------------------------------------------------- registry

STRATEGIES: dict[str, Callable[[Obs], dict[str, Any]]] = {
    "S0a_haiku_pass1": _baseline("S0a_haiku_pass1", lambda o: o.h1),
    "S0b_haiku_pass2": _baseline("S0b_haiku_pass2", lambda o: o.h2),
    "S0c_jev_v3": _baseline("S0c_jev_v3", lambda o: o.jev),
    "S1": s1_intersection,
    "S2": s2_union,
    "S3": s3_frequency,
    "S4": s4_balanced,
    "S5a": s5a,
    "S5b": s5b,
    "S5c": s5c,
    "S6": s6_selective,
}


def run_all(
    o: Obs, relations: Mapping[tuple[str, str], Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    out = {sid: fn(o) for sid, fn in STRATEGIES.items()}
    out["S7"] = s7_compat(o, relations)
    return out


# ------------------------------------------------------------------------------- perturbations

PERTURBATIONS: dict[str, Callable[[Obs], Obs]] = {
    "haiku_pass1_only": lambda o: replace(o, h2=replace(o.h1, name="H2")),
    "haiku_pass2_only": lambda o: replace(o, h1=replace(o.h2, name="H1")),
    "drop_h1": lambda o: replace(o, h1=missing("H1")),
    "drop_h2": lambda o: replace(o, h2=missing("H2")),
    "drop_jev": lambda o: replace(o, jev=missing("JEV")),
}


def jaccard(a: set[str] | frozenset[str], b: set[str] | frozenset[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)
