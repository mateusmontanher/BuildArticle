"""Three-state recovery of the hierarchical Jev V3 decision, per taxonomy subject.

A subject absent from ``all_tags`` is *not* automatically a Jev rejection: the hierarchy only
asks the
subdomain Nouls of domains that stage 1 affirmed. States:

* ``positive``                    validated subdomain tag (Choice candidate and Noul >= 0.70);
* ``explicit_negative``           stored evidence rejects it: its own subdomain Noul <= 0.30 in an
                                  affirmed domain (level ``subdomain``), or its parent-domain Noul
                                  <= 0.30 in stage 1, so the subdomain was never asked (level
                                  ``domain``);
* ``not_evaluated_or_abstained``  everything else: Noul in the 0.30-0.70 band, Choice/Noul
                                  disagreement, subdomain not asked because the domain was only
                                  uncertain, or no result at all.
"""

from typing import Any

from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.taxonomy import Taxonomy

POS = "positive"
NEG = "explicit_negative"
UNK = "not_evaluated_or_abstained"
NA = "not_applicable"
STATES = (POS, NEG, UNK, NA)


def jev_subject_states(
    decision: dict[str, Any] | None, tax: Taxonomy, language: str
) -> dict[str, dict[str, Any]]:
    """subject_id -> {state, level, detail, noul} for every subject applicable to ``language``."""
    out: dict[str, dict[str, Any]] = {}
    trace = (decision or {}).get("trace") or {}
    dnoul: dict[str, float] = trace.get("domain_noul", {})
    snoul: dict[str, float] = trace.get("sub_noul", {})
    affirmed = set((decision or {}).get("affirmed_domains", []))
    tags = set((decision or {}).get("subdomain_tags", []))
    for dom in tax.domains_for(language):
        for sub in tax.subdomains_for(dom.domain_id, language):
            sid = sub.subject_id
            if decision is None:
                out[sid] = {"state": UNK, "level": None, "detail": "no_jev_result", "noul": None}
            elif sid in tags:
                out[sid] = {
                    "state": POS,
                    "level": "subdomain",
                    "detail": "validated_choice_and_noul",
                    "noul": snoul.get(sid),
                }
            elif dom.domain_id in affirmed and sid in snoul:
                n = snoul[sid]
                if n <= p.NEGATIVE:
                    st, det = NEG, "sub_noul_le_0.30"
                elif n >= p.POSITIVE:
                    st, det = UNK, "noul_positive_but_not_choice_candidate"
                else:
                    st, det = UNK, "sub_noul_uncertain_band"
                out[sid] = {"state": st, "level": "subdomain", "detail": det, "noul": n}
            else:
                n_d = dnoul.get(dom.domain_id)
                if n_d is None:
                    out[sid] = {
                        "state": UNK,
                        "level": "domain",
                        "detail": "domain_not_scored",
                        "noul": None,
                    }
                elif n_d <= p.NEGATIVE:
                    out[sid] = {
                        "state": NEG,
                        "level": "domain",
                        "detail": "parent_domain_noul_le_0.30_subdomain_not_asked",
                        "noul": n_d,
                    }
                elif n_d >= p.POSITIVE:
                    out[sid] = {
                        "state": UNK,
                        "level": "domain",
                        "detail": "domain_noul_positive_but_not_choice_candidate",
                        "noul": n_d,
                    }
                else:
                    out[sid] = {
                        "state": UNK,
                        "level": "domain",
                        "detail": "parent_domain_uncertain_subdomain_not_asked",
                        "noul": n_d,
                    }
    return out


def jev_summary_evidence(decision: dict[str, Any] | None) -> dict[str, Any]:
    """Compact, auditable Jev evidence: the numbers that produced the decision."""
    if decision is None:
        return {}
    t = decision.get("trace") or {}
    return {
        "reason": decision.get("reason"),
        "affirmed_domains": decision.get("affirmed_domains", []),
        "candidate_domains": decision.get("candidate_domains", []),
        "noul_only": decision.get("noul_only", []),
        "uncertain": decision.get("uncertain", []),
        "any_competency": t.get("any"),
        "domain_noul": t.get("domain_noul", {}),
        "domain_choice_probabilities": t.get("domain_choice", {}),
        "sub_noul": t.get("sub_noul", {}),
        "sub_candidates": t.get("sub_candidates", {}),
    }
