"""Frozen semantic protocol and paired sampling rules for C0.5.1."""

import json
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.label_cache import Versions

V2 = Versions(jev.TAXONOMY, "c0.5.1-jev-noul-v2")
SEED = 20261123
POSITIVE = 0.70
NEGATIVE = 0.30


def request_body(payload: str, taxonomy: jev.Taxonomy) -> bytes:
    state = json.loads(jev.request_body(payload, taxonomy))["state"]
    questions = {
        s.subject_id: jev.question(
            f"Na modalidade e direção desta tarefa de tradução, o par enunciado/referência "
            f"oferece evidência observável de que a competência «{s.name}» é exercitada ou "
            "avaliável para produzir ou reconhecer a referência no idioma-alvo?",
            " ".join([s.pedagogical_definition, *s.inclusion_rules, *s.positive_examples]),
            " ".join(
                [
                    "O traço é incidental, já dado sem contraste relevante, ou depende de "
                    "contexto ou distratores que não foram observados.",
                    *s.exclusion_rules,
                    *s.negative_examples,
                ]
            ),
        )
        for s in taxonomy.subjects
        if state["target_language"] in s.applicable_languages
    }
    if not questions:
        raise ValueError("no subjects for the target language")
    return canonical_json({"model": jev.MODEL, "state": state, "questions": questions}).encode()


def decision(scores: dict[str, float]) -> jev.Decision:
    if not scores:
        raise ValueError("semantic decision requires validated answers")
    tags = tuple(sorted(tag for tag, score in scores.items() if score >= POSITIVE))
    if tags:
        return "classified", tags, None
    if all(score <= NEGATIVE for score in scores.values()):
        return "abstained", (), "no_applicable_subject"
    return "needs_review", (), "ambiguous_requires_review"


def operational(tags: tuple[str, ...], scores: dict[str, float]) -> str | None:
    # A competing undecided subject is sufficient reason to defer a single assignment.
    if len(tags) == 1 and all(p <= NEGATIVE for tag, p in scores.items() if tag not in tags):
        return tags[0]
    return None


def ordered(keys: Iterable[str], salt: str) -> list[str]:
    return sorted(keys, key=lambda key: sha256(f"{SEED}:{salt}:{key}"))


def stratum_order(groups: dict[str, list[str]], salt: str) -> list[str]:
    ranked = [ordered(group, salt) for _, group in sorted(groups.items())]
    return [
        group[i]
        for i in range(max(map(len, ranked), default=0))
        for group in ranked
        if i < len(group)
    ]


def short(payload: str) -> bool:
    return len((json.loads(payload)["prompt_normalized"] or "").split()) <= 2


def modality_groups(items: dict[str, tuple[str, list[dict[str, Any]]]]) -> list[list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for key, (payload, _) in items.items():
        state = json.loads(payload)
        mode = state.pop("exercise_type")
        if mode in {"reverse_tap", "reverse_translate"}:
            groups[canonical_json(state)].append(key)
    return [sorted(keys) for _, keys in sorted(groups.items()) if len(keys) == 2]


def old_sample(
    items: dict[str, tuple[str, list[dict[str, Any]]]],
    baseline: dict[str, dict[str, str]],
) -> dict[str, str]:
    chosen: dict[str, str] = {}
    by_track: dict[str, list[str]] = defaultdict(list)
    pairs = {}
    for pair in modality_groups(items):
        first, second = pair
        if first in baseline and second in baseline:
            pairs[first] = pair
            by_track[baseline[first]["track"]].append(first)
    for key in stratum_order(by_track, "old-modalities")[:5]:
        for item in pairs[key]:
            chosen[item] = "modality_pair"
    pools: dict[str, list[str]] = defaultdict(list)
    names = (
        "classified_single",
        "classified_multilabel",
        "insufficient_short",
        "insufficient_other",
        "no_clear_subject",
    )
    for key, row in baseline.items():
        if key in chosen:
            continue
        tags = json.loads(row["all_tags"])
        if row["classification_status"] == "classified":
            name = names[len(tags) > 1]
        elif row["reason"] == "insufficient_semantic_evidence":
            name = names[2] if short(items[key][0]) else names[3]
        else:
            name = names[4]
        pools[name].append(key)
    for name, pool in sorted(pools.items()):
        by_track = defaultdict(list)
        for key in pool:
            by_track[baseline[key]["track"]].append(key)
        for key in stratum_order(by_track, "old:" + name)[:6]:
            chosen[key] = name
    if not 30 <= len(chosen) <= 60:
        raise ValueError("old paired sample is outside the planned range")
    return chosen
