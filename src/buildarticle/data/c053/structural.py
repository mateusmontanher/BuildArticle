# ruff: noqa: E501
"""Open-set discovery from morphosyntactic signatures (H3) and its comparison with the V3 baseline.

Representation: hashed counts of UPOS unigrams/bigrams, dependency relations, selected FEATS
(tense, mood, voice, pronoun type, ...), and flags (negation, interrogative, agreement mismatch,
periphrasis), computed per role (source prompt, target reference). NO words or lemmas enter the
vector, so lexical topic cannot drive the structure. The clustering procedure (average linkage,
fixed cut, deterministic 80% subsamples) is exactly the V3 one (``c052.discovery``), so the only
change relative to the baseline is the representation.

A structural cluster is a hypothesis for review: identical morphosyntax does not imply the same
competency. States are ``candidate``/``proposed``; ``approved`` is not producible. Nothing changes
the frozen taxonomy. With few items the module reports the limitation instead of inventing groups.
"""

import math
from collections import Counter
from collections.abc import Sequence
from typing import Any

from buildarticle.data.c052 import discovery as disc
from buildarticle.data.identity.canonicalization import sha256

DIM = 512
FEATS = (
    "Tense",
    "Mood",
    "Aspect",
    "VerbForm",
    "Person",
    "Number",
    "Gender",
    "Voice",
    "PronType",
    "Poss",
    "Reflex",
    "Case",
    "Definite",
    "Polarity",
    "NumType",
)
SENSITIVITY_CUTS = (0.45, 0.62, 0.75)
TOPICAL_SHARE = 0.6
STATES = disc.STATES
HINTS = {
    "questions": "interrogative structure",
    "negation": "negation marker",
    "tense_aspect": "finite verb with tense",
    "modality_mood": "non-indicative mood or modal-like auxiliary",
    "verb_forms": "non-finite verb form without finite verb",
    "determiners": "determiner",
    "pronouns": "pronoun",
    "prepositions": "adposition",
    "noun_phrase": "noun with modifiers",
    "clause_structure": "coordination or subordination",
}


def _bucket(n: int) -> str:
    return "1" if n <= 1 else "2" if n == 2 else "3-4" if n <= 4 else "5+"


def role_features(role: str, analysis: dict[str, Any]) -> dict[str, float]:
    feats: Counter[str] = Counter()
    tokens = [t for t in analysis["tokens"] if t["pos"] not in {"PUNCT", "SPACE", "SYM"}]
    pos = ["<s>", *[t["pos"] for t in tokens], "</s>"]
    for a, b in zip(pos, pos[1:], strict=False):
        feats[f"pos2:{role}:{a}>{b}"] += 1
    for t in tokens:
        feats[f"pos1:{role}:{t['pos']}"] += 1
        feats[f"dep:{role}:{t['dep'].split(':')[0]}"] += 1
        for key in FEATS:
            if key in t["morph"]:
                feats[f"feat:{role}:{key}={t['morph'][key]}"] += 1
    s = analysis["signals"]
    feats[f"len:{role}:{_bucket(len(tokens))}"] += 1
    feats[f"neg:{role}"] += int(s["negation"]["observed"])
    feats[f"q:{role}"] += int(s["interrogative"]["observed"])
    for name in ("verbal_periphrasis", "subject_verb_agreement", "noun_phrases"):
        value = s[name]
        feats[f"{name}:{role}"] += int(isinstance(value, list))
    agreement = s["subject_verb_agreement"]
    if isinstance(agreement, list):
        feats[f"agree_mismatch:{role}"] += sum(
            "mismatch" in (a["number"], a["person"]) for a in agreement
        )
    return {k: float(v) for k, v in feats.items() if v}


def vector(analyses: dict[str, dict[str, Any]], direction: str) -> dict[int, float]:
    feats: dict[str, float] = {}
    for role in ("source_prompt", "target_reference"):
        feats.update(role_features(role[:3], analyses[role]))
    feats[f"dir:{direction}"] = 1.0
    raw: dict[int, float] = {}
    for key, value in feats.items():
        idx = int(sha256(key)[:8], 16) % DIM
        raw[idx] = raw.get(idx, 0.0) + (1 + math.log(value))
    return disc._norm(raw)  # noqa: SLF001 - same L2 normalisation as the baseline


def structural_matrix(vectors: Sequence[dict[int, float]]) -> list[list[float]]:
    n = len(vectors)
    matrix = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            matrix[i][j] = matrix[j][i] = disc.cosine_distance(vectors[i], vectors[j])
    return matrix


def presence_hints(analyses: dict[str, dict[str, Any]]) -> list[str]:
    """Weak hints: a closed-class word is merely present (almost every sentence has one)."""
    found: set[str] = set()
    for analysis in analyses.values():
        s = analysis["signals"]
        for name in ("determiners", "pronouns", "prepositions"):
            if isinstance(s[name], list):
                found.add(name)
    return sorted(found)


def hints(analyses: dict[str, dict[str, Any]]) -> list[str]:
    """EXISTING domains whose CONSTRUCTION the structure shows (diagnostic, not a label)."""
    found: set[str] = set()
    for analysis in analyses.values():
        s = analysis["signals"]
        if s["interrogative"]["observed"]:
            found.add("questions")
        if s["negation"]["observed"]:
            found.add("negation")
        verbs = s["verbs"] if isinstance(s["verbs"], list) else []
        finite = [v for v in verbs if v.get("verb_form") == "Fin"]
        if any("tense" in v for v in finite):
            found.add("tense_aspect")
        if any(v.get("mood") in {"Sub", "Imp", "Cnd"} for v in verbs):
            found.add("modality_mood")
        if verbs and not finite:
            found.add("verb_forms")
        if isinstance(s["noun_phrases"], list):
            found.add("noun_phrase")
        clause = s["clause_structure"]
        if isinstance(clause, dict) and (clause["coordination"] or clause["subordination_markers"]):
            found.add("clause_structure")
    return sorted(found)


def lemmas(analyses: dict[str, dict[str, Any]]) -> list[str]:
    return [
        t["lemma"].lower()
        for a in analyses.values()
        for t in a["tokens"]
        if t["pos"] not in {"PUNCT", "SPACE", "SYM", "DET", "ADP", "AUX", "PRON", "CCONJ", "SCONJ"}
    ]


# --------------------------------------------------------------------------------- evaluation


def pair_mean(matrix: list[list[float]], members: list[int]) -> float:
    return disc._mean_pair(matrix, members)  # noqa: SLF001


def cohesion(matrix: list[list[float]], members: list[int]) -> float | None:
    return round(1 - pair_mean(matrix, members), 4) if len(members) > 1 else None


def silhouette(matrix: list[list[float]], labels: list[int], accepted: set[int]) -> float | None:
    """Mean silhouette of items in accepted clusters; None when fewer than two clusters exist."""
    if len(accepted) < 2:
        return None
    scores: list[float] = []
    for i, lab in enumerate(labels):
        if lab not in accepted:
            continue
        own = [j for j, other in enumerate(labels) if other == lab and j != i]
        if not own:
            continue
        a = sum(matrix[i][j] for j in own) / len(own)
        b = min(
            sum(matrix[i][j] for j in [k for k, o in enumerate(labels) if o == c]) / labels.count(c)
            for c in accepted
            if c != lab
        )
        scores.append((b - a) / max(a, b) if max(a, b) else 0.0)
    return round(sum(scores) / len(scores), 4) if scores else None


def adjusted_rand(a: list[int], b: list[int]) -> float | None:
    """Adjusted Rand index; noise (-1) is treated as one singleton per item."""

    def relabel(labels: list[int]) -> list[int]:
        nxt = max(labels, default=0) + 1
        out = []
        for lab in labels:
            if lab == -1:
                out.append(nxt)
                nxt += 1
            else:
                out.append(lab)
        return out

    x, y = relabel(a), relabel(b)
    n = len(x)
    if n < 2:
        return None

    def comb(k: int) -> float:
        return k * (k - 1) / 2

    table = Counter(zip(x, y, strict=True))
    sum_ij = sum(comb(v) for v in table.values())
    sum_a = sum(comb(v) for v in Counter(x).values())
    sum_b = sum(comb(v) for v in Counter(y).values())
    expected = sum_a * sum_b / comb(n)
    maximum = (sum_a + sum_b) / 2
    return round((sum_ij - expected) / (maximum - expected), 4) if maximum != expected else None


def evaluate_partition(
    labels: list[int],
    accepted: set[int],
    structural: list[list[float]],
    lexical: list[list[float]],
    lemma_sets: list[list[str]],
) -> dict[str, Any]:
    clusters = []
    for cid in sorted(accepted):
        members = [i for i, lab in enumerate(labels) if lab == cid]
        pool = [lemma for i in members for lemma in lemma_sets[i]]
        counts = Counter(w for i in members for w in set(lemma_sets[i]))
        top = counts.most_common(1)
        share = top[0][1] / len(members) if top else 0.0
        clusters.append(
            {
                "cluster": cid,
                "size": len(members),
                "structural_cohesion": cohesion(structural, members),
                "lexical_cohesion": cohesion(lexical, members),
                "lexical_diversity_type_token": round(len(set(pool)) / len(pool), 4)
                if pool
                else None,
                "top_content_lemma_item_share": round(share, 4),
                "apparent_topic_only": share >= TOPICAL_SHARE and len(members) >= 3,
            }
        )
    return {
        "accepted_clusters": len(accepted),
        "items_in_accepted_clusters": sum(c["size"] for c in clusters),
        "silhouette_structural": silhouette(structural, labels, accepted),
        "silhouette_lexical": silhouette(lexical, labels, accepted),
        "clusters": clusters,
    }


def accepted_clusters(labels: list[int], stab: dict[int, float]) -> tuple[set[int], list[int]]:
    keep: set[int] = set()
    noise: list[int] = []
    for cid in sorted(set(labels)):
        members = [i for i, lab in enumerate(labels) if lab == cid]
        if len(members) >= disc.MIN_CLUSTER and stab.get(cid, 0.0) >= disc.STABLE:
            keep.add(cid)
        else:
            noise.extend(members)
    return keep, noise


def clusters_at(matrix: list[list[float]], cut: float) -> int:
    counts = Counter(disc.agglomerate(matrix, cut))
    return sum(1 for size in counts.values() if size >= disc.MIN_CLUSTER)


def discover_structural(
    records: Sequence[dict[str, Any]],
    pool_name: str,
) -> dict[str, Any]:
    """Cluster by structure and compare with the V3 lexical clustering of the SAME items.

    ``records`` need: item_alias, direction, analyses (two roles), and the V3 baseline fields
    accepted by ``discovery.discover`` (prompt, reference_text, languages, exercise_type, ...).
    """
    n = len(records)
    out: dict[str, Any] = {"pool": pool_name, "items": n}
    if n < disc.MIN_ITEMS:
        out.update(
            status="insufficient_candidates",
            minimum=disc.MIN_ITEMS,
            clusters=[],
            noise=[r["item_alias"] for r in records],
            limitation=f"Only {n} items (minimum {disc.MIN_ITEMS}); no clustering attempted.",
        )
        return out
    vectors = [vector(r["analyses"], r["direction"]) for r in records]
    structural = structural_matrix(vectors)
    labels = disc.agglomerate(structural)
    stab = disc.stability(structural, labels)
    keep, noise_idx = accepted_clusters(labels, stab)
    lexical = disc.distance_matrix_part(records, "lexical")
    lemma_sets = [lemmas(r["analyses"]) for r in records]
    # lexical baseline (exactly the V3 procedure) on the same items
    base = disc.discover(records)
    base_labels = [-1] * n
    alias_index = {r["item_alias"]: i for i, r in enumerate(records)}
    for c in base.get("clusters", []):
        for alias in c["members"]:
            base_labels[alias_index[alias]] = int(c["candidate_id"].split("-")[1])
    base_keep = {lab for lab in base_labels if lab != -1}
    structural_eval = evaluate_partition(labels, keep, structural, lexical, lemma_sets)
    eval_by_cid = {c["cluster"]: c for c in structural_eval["clusters"]}
    clusters: list[dict[str, Any]] = []
    for number, cid in enumerate(sorted(keep), 1):
        members = [i for i, lab in enumerate(labels) if lab == cid]
        medoid = min(members, key=lambda i: sum(structural[i][j] for j in members))
        nearest = sorted(members, key=lambda i: (structural[medoid][i], records[i]["item_alias"]))[
            :3
        ]
        pattern_counts = Counter(
            records[i]["analyses"]["target_reference"]["signals"]["pos_pattern"] for i in members
        )
        hint_counts = Counter(h for i in members for h in hints(records[i]["analyses"]))
        quality = eval_by_cid[cid]
        parents = Counter(records[i].get("parent_domain") or "unassigned" for i in members)
        proposed = stab[cid] >= disc.PROPOSED_STABLE and len(members) >= disc.PROPOSED_MIN_SIZE
        clusters.append(
            {
                "candidate_id": f"scand-{number:03d}",
                "members": [records[i]["item_alias"] for i in members],
                "size": len(members),
                "representative_items": [records[i]["item_alias"] for i in nearest],
                "stability": round(stab[cid], 4),
                "target_pos_patterns": pattern_counts.most_common(3),
                "existing_construction_hints": dict(hint_counts.most_common()),
                "structural_cohesion": quality["structural_cohesion"],
                "lexical_cohesion": quality["lexical_cohesion"],
                "lexical_diversity_type_token": quality["lexical_diversity_type_token"],
                "top_content_lemma_item_share": quality["top_content_lemma_item_share"],
                "apparent_topic_only": quality["apparent_topic_only"],
                "v3_parent_domain_hint": parents.most_common(1)[0][0],
                "review_status": "proposed" if proposed else "candidate",
                "definition": (
                    "UNREVIEWED: members share morphosyntactic signatures "
                    f"{pattern_counts.most_common(1)}; no competency is claimed. A human must "
                    "name the competency or reject the group."
                ),
            }
        )
    assert all(c["review_status"] in STATES for c in clusters)
    by_alias = {a: c["candidate_id"] for c in clusters for a in c["members"]}
    assigned_hints = [hints(r["analyses"]) for r in records]
    assigned_presence = [presence_hints(r["analyses"]) for r in records]
    out.update(
        status="clustered",
        method={
            "representation": "hashed UPOS uni/bigrams, dependency relations, FEATS, flags; no words or lemmas",
            "dim": DIM,
            "linkage": "average",
            "cut": disc.CUT,
            "stability": f"{disc.BOOTSTRAPS} subsamples of {disc.KEEP}",
            "shared_with_v3": "same agglomeration, cut, subsampling and acceptance thresholds",
        },
        clusters=clusters,
        noise=sorted(records[i]["item_alias"] for i in noise_idx),
        assignment={
            r["item_alias"]: by_alias.get(r["item_alias"], "noise_or_unclustered") for r in records
        },
        structural_evaluation=structural_eval,
        lexical_baseline_same_items={
            "status": base["status"],
            "clusters": [
                {
                    "candidate_id": c["candidate_id"],
                    "members": c["members"],
                    "size": c["size"],
                    "stability": c["stability"],
                    "review_status": c["review_status"],
                    "topical_cluster_risk": c["topical_cluster_risk"],
                }
                for c in base.get("clusters", [])
            ],
            "evaluation_in_structural_and_lexical_space": evaluate_partition(
                base_labels, base_keep, structural, lexical, lemma_sets
            ),
        },
        partition_agreement_adjusted_rand=adjusted_rand(
            [lab if lab in keep else -1 for lab in labels], base_labels
        ),
        sensitivity_to_cut={
            str(cut): {"clusters_ge_3": clusters_at(structural, cut)} for cut in SENSITIVITY_CUTS
        },
        items_with_existing_construction_hint=sum(bool(h) for h in assigned_hints),
        items_with_presence_hint_only=sum(
            not h and bool(pr) for h, pr in zip(assigned_hints, assigned_presence, strict=True)
        ),
        items_without_any_structural_hint=sum(
            not h and not pr for h, pr in zip(assigned_hints, assigned_presence, strict=True)
        ),
        existing_construction_hint_counts=dict(
            Counter(h for hs in assigned_hints for h in hs).most_common()
        ),
        limitation=(
            "Similar morphosyntax is not the same competency; groups are hypotheses for human "
            "review and never enter the taxonomy. Construction hints map signals to EXISTING "
            "domains for diagnosis only (they are not classifications) and presence-only hints "
            "(a determiner, pronoun or preposition merely occurs) are reported separately because "
            "almost every sentence has one. Small samples make cluster boundaries unstable."
        ),
    )
    return out
