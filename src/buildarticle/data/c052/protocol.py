"""Frozen C0.5.2 protocol: evidence adapters, Jev requests, response validation, decisions.

All question wording, thresholds and decision rules of the hierarchical (V3) protocol and its
flat ablation live in this module so that they can be audited in one place.

System One contract (verified against https://api.typesafe.ai/openapi.json): a request has exactly
``model``, ``state``, ``questions`` (optionally ``assets``). There is **no** ``context`` field and
``state`` is not persistent memory. The conceptual split "taxonomy as state, question as context"
is therefore serialised as follows: ``state`` carries only the item evidence, while the frozen
taxonomy snapshot (definitions, inclusion/exclusion rules, examples) travels inside each question's
``instructions`` and ``criteria``, where the SKILL guidance puts context needed by one question.
"""

import json
import math
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052.taxonomy import TAXONOMY_VERSION, Node, Taxonomy
from buildarticle.data.identity.canonicalization import sha256
from buildarticle.data.label_cache import Versions

MODEL = jev.MODEL
PRICE_NANO_USD_PER_INPUT_TOKEN = jev.PRICE_NANO_USD_PER_INPUT_TOKEN
PROTOCOL_V3 = "c0.5.2-jev-hier-choice-noul-v3"
PROTOCOL_FLAT = "c0.5.2-jev-noul-flat-v3tax-ablation"
V3 = Versions(TAXONOMY_VERSION, PROTOCOL_V3)
FLAT = Versions(TAXONOMY_VERSION, PROTOCOL_FLAT)
POSITIVE = 0.70
NEGATIVE = 0.30
CHOICE_CANDIDATE = 0.15
MAX_CANDIDATES = 3
ORDER_SALT = "c052-option-order-v1"
EXAMPLE_SAMPLE = 6
RESERVE_TOKENS_PER_BYTE = 0.4
ACTIVITY = {
    "reverse_translate": "The learner translates the prompt into the target language by typing.",
    "reverse_tap": (
        "The learner translates the prompt into the target language by assembling word tiles."
    ),
    "translation": (
        "The learner translates the prompt into the target language; several translations "
        "are accepted."
    ),
}
SLAM_TYPES = {"reverse_translate", "reverse_tap"}
Status = Literal[
    "classified", "out_of_taxonomy", "ambiguous_requires_review", "insufficient_source_evidence"
]


class MissingEvidence(ValueError):
    """The canonical payload lacks the prompt or the reference needed by the protocol."""


# ----------------------------------------------------------------------------- evidence adapters


def spaced_sample(values: list[str], k: int = EXAMPLE_SAMPLE) -> list[str]:
    """Evenly spaced, deterministic sample of an ordered list (no weights, no randomness)."""
    if len(values) <= k:
        return list(values)
    idx = sorted({round(i * (len(values) - 1) / (k - 1)) for i in range(k)})
    return [values[i] for i in idx]


def evidence_state(payload: str, dataset: Literal["slam", "staple"]) -> dict[str, Any]:
    """Dataset-specific evidence adapter. Questions, taxonomy and rules are identical."""
    item = json.loads(payload)
    prompt = item.get("prompt_normalized")
    reference = item.get("reference_material_normalized")
    if not prompt or not reference:
        raise MissingEvidence("missing prompt or reference")
    kind = item["exercise_type"]
    if dataset == "slam":
        if kind not in SLAM_TYPES or item["reference_kind"] != "ordered_reference_tokens":
            raise MissingEvidence("SLAM modality without observable written reference")
        target: dict[str, Any] = {"form": "ordered_words", "ordered_words": list(reference)}
    else:
        if kind != "translation" or item["reference_kind"] != "accepted_translations":
            raise MissingEvidence("STAPLE evidence must be a translation item")
        target = {
            "form": "accepted_translations",
            "accepted_translation_count": len(reference),
            "examples": spaced_sample(list(reference)),
        }
    return {
        "task": {
            "source_language": item["source_language"],
            "target_language": item["target_language"],
            "learner_activity": ACTIVITY[kind],
        },
        "prompt": prompt,
        "target_reference": target,
    }


def target_language(state: dict[str, Any]) -> str:
    language = state["task"]["target_language"]
    return str(language)


# ------------------------------------------------------------------------------ question wording


def ordered(options: list[str], item_hash: str, question_id: str) -> list[str]:
    """Deterministic per-item, per-question option permutation (Choice order bias mitigation)."""
    return sorted(options, key=lambda o: sha256(f"{ORDER_SALT}|{item_hash}|{question_id}|{o}"))


def option(node: Node) -> dict[str, Any]:
    return {
        "what": node.definition,
        "scope": node.linguistic_scope,
        "applies_when": " ".join(node.inclusion_rules),
        "not_for": " ".join(node.exclusion_rules),
        "examples": node.positive_examples,
    }


def applies(node: Node, label: str) -> dict[str, Any]:
    """Noul asking whether a competency is observably exercised, not merely present."""
    return {
        "type": "noul",
        "instructions": (
            f"Given the direction and format of this task, do `prompt` and `target_reference` "
            f"give observable evidence that the competency «{node.name}» is exercised or "
            f"assessable when the learner produces the target-language reference? "
            f"({label}: {node.definition})"
        ),
        "criteria": {
            "true": " ".join([*node.inclusion_rules, "Examples:", *node.positive_examples]),
            "false": " ".join(
                [
                    "The feature is incidental, already given without a relevant contrast, or "
                    "depends on context or distractors that were not observed.",
                    *node.exclusion_rules,
                    "Counter-examples:",
                    *node.negative_examples,
                ]
            ),
        },
    }


ANY_COMPETENCY = {
    "type": "noul",
    "instructions": (
        "Does `target_reference` exercise at least one identifiable language competency that a "
        "learner could be taught for this `prompt`, such as grammar, word choice, a fixed "
        "expression, a number or time form, or vocabulary?"
    ),
    "criteria": {
        "true": (
            "A well-formed language task in which some teachable competency is exercised, even "
            "if that competency is only topical vocabulary."
        ),
        "false": "The pair is empty, garbled or not interpretable as a language task.",
    },
}


def body(state: dict[str, Any], questions: dict[str, Any]) -> bytes:
    """Serialise in insertion order: sorted keys would undo the Choice option permutation."""
    return json.dumps(
        {"model": MODEL, "state": state, "questions": questions},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def domain_request(state: dict[str, Any], tax: Taxonomy, item_hash: str) -> bytes:
    domains = tax.domains_for(target_language(state))
    if not domains:
        raise ValueError("no domain applies to the target language")
    names = ordered([d.domain_id for d in domains], item_hash, "domain_choice")
    by_id = {d.domain_id: d for d in domains}
    questions: dict[str, Any] = {
        "domain_choice": {
            "type": "choice",
            "instructions": (
                "Which competency domain does the learner mainly need in order to produce "
                "`target_reference` from `prompt`, given the direction and format of this task?"
            ),
            "criteria": {n: option(by_id[n]) for n in names},
        },
        "any_competency": ANY_COMPETENCY,
    }
    for d in domains:
        questions[f"domain_applies__{d.domain_id}"] = applies(d, "domain")
    return body(state, questions)


def subdomain_request(
    state: dict[str, Any], tax: Taxonomy, item_hash: str, domain_ids: list[str]
) -> bytes:
    language = target_language(state)
    questions: dict[str, Any] = {}
    for domain_id in domain_ids:
        subs = tax.subdomains_for(domain_id, language)
        if not subs:
            raise ValueError(f"{domain_id} has no subdomain for {language}")
        if len(subs) > 1:  # a one-option Choice carries no information
            qid = f"sub_choice__{domain_id}"
            by_name = {s.short_name: s for s in subs}
            questions[qid] = {
                "type": "choice",
                "instructions": (
                    f"Within «{tax.domain(domain_id).name}», which competency does the learner "
                    "mainly need in order to produce `target_reference` from `prompt`?"
                ),
                "criteria": {n: option(by_name[n]) for n in ordered(list(by_name), item_hash, qid)},
            }
        for s in subs:
            questions[f"sub_applies__{s.subject_id}"] = applies(s, "subdomain")
    return body(state, questions)


def flat_request(state: dict[str, Any], tax: Taxonomy, item_hash: str) -> bytes:
    """Ablation: V2-style independent Noul per leaf, over the V3 taxonomy (no Choice, no gate)."""
    language = target_language(state)
    questions: dict[str, Any] = {"any_competency": ANY_COMPETENCY}
    for d in tax.domains_for(language):
        for s in tax.subdomains_for(d.domain_id, language):
            questions[f"flat_applies__{s.subject_id}"] = applies(s, "subdomain")
    if len(questions) == 1:
        raise ValueError("no subdomain applies to the target language")
    return body(state, questions)


def request_tokens_upper(request: bytes) -> int:
    """Pessimistic input tokens: 1.33x the largest tokens/byte ratio seen in C0.5/C0.5.1 (0.30)."""
    return min(jev.DEFAULT_CONTEXT_BOUND, math.ceil(len(request) * RESERVE_TOKENS_PER_BYTE) + 300)


def reserve_nano_usd(request: bytes) -> int:
    return request_tokens_upper(request) * PRICE_NANO_USD_PER_INPUT_TOKEN


# ---------------------------------------------------------------------------- response validation


class _Noul(BaseModel):
    model_config = ConfigDict(strict=True)
    type: Literal["noul"]
    noul: float = Field(ge=0, le=1, allow_inf_nan=False)


class _Choice(BaseModel):
    model_config = ConfigDict(strict=True)
    type: Literal["choice"]
    choice: str
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    probabilities: dict[str, float]


class _Usage(BaseModel):
    model_config = ConfigDict(strict=True)
    input_tokens: int = Field(gt=0, le=jev.DEFAULT_CONTEXT_BOUND)
    output_tokens: int = Field(ge=0)


class _Reply(BaseModel):
    model_config = ConfigDict(strict=True)
    model: Literal["jev-1.14.0"]
    answers: dict[str, Annotated[_Noul | _Choice, Field(discriminator="type")]]
    usage: _Usage


@dataclass(frozen=True)
class Parsed:
    answers: dict[str, Any]
    input_tokens: int
    output_tokens: int
    model: str


def parse_response(raw: bytes, request: bytes) -> Parsed:
    """Validate the provider answer against the exact request. Raises ValueError on any mismatch."""
    try:
        reply = TypeAdapter(_Reply).validate_json(raw)
    except ValidationError as error:
        raise ValueError("invalid_response") from error
    questions = json.loads(request)["questions"]
    if set(reply.answers) != set(questions):
        raise ValueError("unexpected_answer_ids")
    clean: dict[str, Any] = {}
    for qid, answer in reply.answers.items():
        spec = questions[qid]
        if spec["type"] != answer.type:
            raise ValueError("answer_type_mismatch")
        if isinstance(answer, _Noul):
            clean[qid] = answer.noul
            continue
        options = set(spec["criteria"])
        if (
            set(answer.probabilities) != options
            or answer.choice not in options
            or any(not 0 <= p <= 1 or math.isnan(p) for p in answer.probabilities.values())
            or abs(sum(answer.probabilities.values()) - 1) > 0.05
        ):
            raise ValueError("invalid_choice_distribution")
        clean[qid] = {
            "choice": answer.choice,
            "confidence": answer.confidence,
            "probabilities": answer.probabilities,
        }
    return Parsed(clean, reply.usage.input_tokens, reply.usage.output_tokens, reply.model)


# ------------------------------------------------------------------------------------- decisions


@dataclass(frozen=True)
class Decision:
    status: Status
    reason: str | None
    subdomain_tags: tuple[str, ...] = ()
    domain_tags: tuple[str, ...] = ()
    affirmed_domains: tuple[str, ...] = ()
    candidate_domains: tuple[str, ...] = ()
    noul_only: tuple[str, ...] = ()
    uncertain: tuple[str, ...] = ()
    out_of_taxonomy_level: Literal["domain", "subdomain"] | None = None
    parent_domain: str | None = None
    trace: dict[str, Any] = field(default_factory=dict)


def candidates(probabilities: dict[str, float]) -> list[str]:
    """Choice proposes: the top option plus every option with probability >= 0.15, at most 3."""
    ranked = sorted(probabilities, key=lambda k: (-probabilities[k], k))
    chosen = [k for k in ranked if probabilities[k] >= CHOICE_CANDIDATE or k == ranked[0]]
    return chosen[:MAX_CANDIDATES]


def _scores(answers: dict[str, Any], prefix: str) -> dict[str, float]:
    return {k[len(prefix) :]: v for k, v in answers.items() if k.startswith(prefix)}


def stage1(tax: Taxonomy, language: str, ans: dict[str, Any]) -> tuple[Decision | None, list[str]]:
    """Return (terminal decision, []) or (None, affirmed domains that require stage 2)."""
    noul = _scores(ans, "domain_applies__")
    probabilities = ans["domain_choice"]["probabilities"]
    cands = candidates(probabilities)
    affirmed = [d for d in cands if noul[d] >= POSITIVE]
    base: dict[str, Any] = {
        "candidate_domains": tuple(cands),
        "noul_only": tuple(sorted(d for d, n in noul.items() if n >= POSITIVE and d not in cands)),
        "trace": {
            "domain_choice": probabilities,
            "domain_noul": noul,
            "any": ans["any_competency"],
        },
    }
    if affirmed:
        return None, affirmed
    uncertain_c = tuple(d for d in cands if noul[d] > NEGATIVE)
    uncertain_n = tuple(sorted(d for d, n in noul.items() if d not in cands and n > NEGATIVE))
    if uncertain_c:
        return Decision(
            "ambiguous_requires_review", "domain_uncertain", uncertain=uncertain_c, **base
        ), []
    if base["noul_only"]:
        return Decision(
            "ambiguous_requires_review", "choice_noul_disagreement", uncertain=uncertain_n, **base
        ), []
    if uncertain_n:
        return Decision(
            "ambiguous_requires_review",
            "domain_uncertain_noncandidate",
            uncertain=uncertain_n,
            **base,
        ), []
    any_c = ans["any_competency"]
    if any_c >= POSITIVE:
        return Decision(
            "out_of_taxonomy",
            "no_domain_applies",
            out_of_taxonomy_level="domain",
            **base,
        ), []
    reason = "no_competency_signal" if any_c <= NEGATIVE else "competency_signal_uncertain"
    return Decision("ambiguous_requires_review", reason, **base), []


def stage2(
    tax: Taxonomy, language: str, ans1: dict[str, Any], ans2: dict[str, Any], affirmed: list[str]
) -> Decision:
    _, expected = stage1(tax, language, ans1)
    if expected != affirmed:
        raise ValueError("stage-2 domains differ from the stage-1 outcome")
    noul = _scores(ans2, "sub_applies__")
    validated: list[str] = []
    noul_only: list[str] = []
    uncertain: list[str] = []
    cand_by_domain: dict[str, list[str]] = {}
    for d in affirmed:
        subs = [s.subject_id for s in tax.subdomains_for(d, language)]
        choice = ans2.get(f"sub_choice__{d}")
        if choice is None:
            cands = subs
        else:
            probs = {f"{d}.{k}": v for k, v in choice["probabilities"].items()}
            cands = candidates(probs)
        cand_by_domain[d] = cands
        for s in subs:
            if noul[s] >= POSITIVE and s in cands:
                validated.append(s)
            elif noul[s] >= POSITIVE:
                noul_only.append(s)
            elif noul[s] > NEGATIVE:
                uncertain.append(s)
    domain_noul = _scores(ans1, "domain_applies__")
    domain_cands = candidates(ans1["domain_choice"]["probabilities"])
    domain_only = [d for d, n in domain_noul.items() if n >= POSITIVE and d not in domain_cands]
    first: dict[str, Any] = {
        "candidate_domains": tuple(domain_cands),
        "affirmed_domains": tuple(affirmed),
        "noul_only": tuple(sorted(domain_only + noul_only)),
        "trace": {
            "domain_choice": ans1["domain_choice"]["probabilities"],
            "domain_noul": _scores(ans1, "domain_applies__"),
            "any": ans1["any_competency"],
            "sub_candidates": cand_by_domain,
            "sub_noul": noul,
            "sub_choice": {k: v["probabilities"] for k, v in ans2.items() if isinstance(v, dict)},
        },
    }
    if validated:
        tags = tuple(sorted(set(validated)))
        return Decision(
            "classified",
            None,
            subdomain_tags=tags,
            domain_tags=tuple(sorted({tax.domain_of(t) for t in tags})),
            uncertain=tuple(sorted(uncertain)),
            **first,
        )
    if uncertain:
        return Decision(
            "ambiguous_requires_review",
            "subdomain_uncertain",
            uncertain=tuple(sorted(uncertain)),
            parent_domain=affirmed[0],
            **first,
        )
    if noul_only:
        return Decision(
            "ambiguous_requires_review",
            "choice_noul_disagreement_subdomain",
            parent_domain=affirmed[0],
            **first,
        )
    return Decision(
        "out_of_taxonomy",
        "no_subdomain_applies",
        out_of_taxonomy_level="subdomain",
        parent_domain=affirmed[0],
        **first,
    )


def flat(tax: Taxonomy, language: str, ans: dict[str, Any]) -> Decision:
    """Ablation decision: V2-style thresholds, independent Noul per V3 leaf."""
    noul = _scores(ans, "flat_applies__")
    tags = tuple(sorted(s for s, n in noul.items() if n >= POSITIVE))
    trace = {"flat_noul": noul, "any": ans["any_competency"]}
    if tags:
        return Decision(
            "classified",
            None,
            subdomain_tags=tags,
            domain_tags=tuple(sorted({tax.domain_of(t) for t in tags})),
            trace=trace,
        )
    uncertain = tuple(sorted(s for s, n in noul.items() if n > NEGATIVE))
    if uncertain:
        return Decision(
            "ambiguous_requires_review", "subdomain_uncertain", uncertain=uncertain, trace=trace
        )
    if ans["any_competency"] >= POSITIVE:
        return Decision(
            "out_of_taxonomy",
            "no_subdomain_applies",
            out_of_taxonomy_level="subdomain",
            trace=trace,
        )
    reason = "no_competency_signal" if ans["any_competency"] <= NEGATIVE else "competency_unclear"
    return Decision("ambiguous_requires_review", reason, trace=trace)


# ------------------------------------------------------------ operational policies (offline)


def operational_p1(decision: Decision) -> str | None:
    """Conservative leaf policy: one validated subdomain and no competitor above 0.30.

    Competitors are every other domain Noul of stage 1 and every other subdomain Noul of stage 2.
    The rule never reads a student outcome.
    """
    if decision.status != "classified" or len(decision.subdomain_tags) != 1:
        return None
    tag = decision.subdomain_tags[0]
    t = decision.trace
    rivals = [n for d, n in t.get("domain_noul", {}).items() if d != decision.domain_tags[0]]
    rivals += [n for s, n in t.get("sub_noul", {}).items() if s != tag]
    if "flat_noul" in t:
        rivals = [n for s, n in t["flat_noul"].items() if s != tag]
    return tag if all(n <= NEGATIVE for n in rivals) else None


def operational_p2(decision: Decision) -> str | None:
    """Domain-level policy: every validated tag lies in one domain and no other domain competes.

    Supervision is attached to the domain, so several subdomains of the same domain do not
    force an arbitrary leaf choice. Competing domains must be rejected (Noul <= 0.30).
    """
    if decision.status != "classified" or len(decision.domain_tags) != 1:
        return None
    domain = decision.domain_tags[0]
    t = decision.trace
    if "domain_noul" in t:
        rivals = [n for d, n in t["domain_noul"].items() if d != domain]
    else:  # flat ablation has no domain gate; use leaf Nouls of other domains
        rivals = [n for s, n in t["flat_noul"].items() if not s.startswith(domain + ".")]
    return domain if all(n <= NEGATIVE for n in rivals) else None


def operational_p3(decision: Decision) -> str | None:
    """Affirmed-domain dominance: tags confined to one domain and no OTHER domain affirmed.

    Less restrictive than P2: a competing domain that is merely uncertain (0.30 < Noul < 0.70)
    does not block the assignment, only an affirmed rival (Noul >= 0.70) does. The justification
    is that uncertainty is not evidence of a second competency; the risk is label noise from
    borderline rivals. It reads no outcome and is not promoted.
    """
    if decision.status != "classified" or len(decision.domain_tags) != 1:
        return None
    domain = decision.domain_tags[0]
    t = decision.trace
    if "domain_noul" in t:
        rivals = [n for d, n in t["domain_noul"].items() if d != domain]
    else:
        rivals = [n for s, n in t["flat_noul"].items() if not s.startswith(domain + ".")]
    return domain if all(n < POSITIVE for n in rivals) else None


def decision_from_json(data: dict[str, Any]) -> Decision:
    """Rebuild a stored decision so policies can be recomputed offline without a request."""
    level = data.get("out_of_taxonomy_level")
    return Decision(
        status=data["status"],
        reason=data.get("reason"),
        subdomain_tags=tuple(data.get("subdomain_tags", ())),
        domain_tags=tuple(data.get("domain_tags", ())),
        affirmed_domains=tuple(data.get("affirmed_domains", ())),
        candidate_domains=tuple(data.get("candidate_domains", ())),
        noul_only=tuple(data.get("noul_only", ())),
        uncertain=tuple(data.get("uncertain", ())),
        out_of_taxonomy_level=level,
        parent_domain=data.get("parent_domain"),
        trace=data.get("trace") or {},
    )


def encode(decision: Decision) -> dict[str, Any]:
    return {
        "status": decision.status,
        "reason": decision.reason,
        "subdomain_tags": list(decision.subdomain_tags),
        "domain_tags": list(decision.domain_tags),
        "affirmed_domains": list(decision.affirmed_domains),
        "candidate_domains": list(decision.candidate_domains),
        "noul_only": list(decision.noul_only),
        "uncertain": list(decision.uncertain),
        "out_of_taxonomy_level": decision.out_of_taxonomy_level,
        "parent_domain": decision.parent_domain,
        "trace": decision.trace,
    }
