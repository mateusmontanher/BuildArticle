"""Lightweight, reproducible discovery of candidate competencies among out_of_taxonomy items.

No neural embeddings and no LLM call are used. Items are described by (a) hashed character
trigram TF-IDF vectors of prompt plus reference, a purely lexical proxy, and (b) verifiable
linguistic attributes (language direction, modality, length, closed-class and suffix cues). A
fixed blend of both distances feeds average-linkage agglomerative clustering. Cluster stability is
checked by deterministic subsampling. Unstable or small groups remain noise and nothing is forced
into a cluster. Output states are only 'candidate' or 'proposed'; nothing is ever 'approved'.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from buildarticle.data.identity.canonicalization import sha256

DIM = 512
W_LEXICAL = 0.5
W_ATTRIBUTE = 0.5
CUT = 0.62
MIN_ITEMS = 12
MIN_CLUSTER = 3
PROPOSED_MIN_SIZE = 5
STABLE = 0.60
PROPOSED_STABLE = 0.75
BOOTSTRAPS = 20
KEEP = 0.8
SEED = 20261124
STATES = ("candidate", "proposed")  # 'approved' is deliberately not producible here
TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?|\d+", re.UNICODE)

CLOSED = {
    "determiner": {
        "the",
        "a",
        "an",
        "this",
        "that",
        "these",
        "those",
        "my",
        "your",
        "his",
        "her",
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "mi",
        "tu",
        "su",
        "le",
        "les",
        "des",
        "du",
        "mon",
        "ma",
        "mes",
        "o",
        "os",
        "as",
        "um",
        "uma",
        "meu",
        "minha",
    },
    "preposition": {
        "in",
        "on",
        "at",
        "to",
        "of",
        "for",
        "with",
        "from",
        "by",
        "en",
        "de",
        "a",
        "con",
        "por",
        "para",
        "dans",
        "sur",
        "avec",
        "pour",
        "em",
        "no",
        "na",
    },
    "pronoun": {
        "i",
        "you",
        "he",
        "she",
        "we",
        "they",
        "it",
        "me",
        "him",
        "us",
        "them",
        "yo",
        "tú",
        "él",
        "ella",
        "je",
        "tu",
        "il",
        "elle",
        "nous",
        "vous",
        "eu",
        "ele",
        "ela",
    },
    "auxiliary": {
        "is",
        "are",
        "am",
        "was",
        "were",
        "be",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "can",
        "est",
        "sont",
        "ai",
        "a",
        "es",
        "son",
        "está",
        "é",
        "são",
        "estou",
        "foi",
    },
    "negator": {"not", "no", "never", "n't", "non", "pas", "ne", "nunca", "não", "nada"},
}
SUFFIXES = ("ing", "ed", "ly", "ment", "tion", "ción", "ção", "eur", "ité", "dad", "mente")


def words(text: str) -> list[str]:
    return [w.lower() for w in TOKEN.findall(text)]


def _norm(vec: dict[int, float]) -> dict[int, float]:
    length = math.sqrt(sum(v * v for v in vec.values()))
    return {k: v / length for k, v in vec.items()} if length else vec


def lexical_vectors(texts: Sequence[str]) -> list[dict[int, float]]:
    grams: list[Counter[int]] = []
    for text in texts:
        t = f"  {' '.join(words(text))}  "
        c: Counter[int] = Counter()
        for i in range(len(t) - 2):
            c[int(sha256(t[i : i + 3])[:8], 16) % DIM] += 1
        grams.append(c)
    df: Counter[int] = Counter(k for c in grams for k in c)
    n = len(texts)
    return [
        _norm({k: (1 + math.log(v)) * (math.log((1 + n) / (1 + df[k])) + 1) for k, v in c.items()})
        for c in grams
    ]


def attributes(item: dict[str, Any]) -> dict[str, float]:
    ref = words(item["reference_text"])
    prompt = item["prompt"]
    attrs: dict[str, float] = {
        f"dir:{item['source_language']}>{item['target_language']}": 1.0,
        f"mode:{item['exercise_type']}": 1.0,
        f"len:{min(len(ref) // 3, 4)}": 1.0,
        "question": float("?" in prompt),
        "digit": float(any(ch.isdigit() for ch in prompt + item["reference_text"])),
        "apostrophe": float("'" in item["reference_text"] or "’" in item["reference_text"]),
        "capital_inside": float(any(w[:1].isupper() for w in prompt.split()[1:])),
    }
    for name, lexicon in CLOSED.items():
        attrs[f"closed:{name}"] = sum(w in lexicon for w in ref) / max(len(ref), 1)
    for suffix in SUFFIXES:
        attrs[f"suffix:{suffix}"] = sum(w.endswith(suffix) for w in ref) / max(len(ref), 1)
    return attrs


def attribute_vectors(items: Sequence[dict[str, Any]]) -> list[dict[int, float]]:
    out = []
    for item in items:
        vec = {int(sha256(k)[:8], 16) % DIM: v for k, v in attributes(item).items() if v}
        out.append(_norm(vec))
    return out


def cosine_distance(a: dict[int, float], b: dict[int, float]) -> float:
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    return max(0.0, 1.0 - dot)


def distance_matrix(items: Sequence[dict[str, Any]]) -> list[list[float]]:
    lex = lexical_vectors([f"{i['prompt']} {i['reference_text']}" for i in items])
    attr = attribute_vectors(items)
    n = len(items)
    matrix = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = W_LEXICAL * cosine_distance(lex[i], lex[j]) + W_ATTRIBUTE * cosine_distance(
                attr[i], attr[j]
            )
            matrix[i][j] = matrix[j][i] = d
    return matrix


def agglomerate(matrix: list[list[float]], cut: float = CUT) -> list[int]:
    """Average-linkage agglomerative clustering with a fixed distance cut. Deterministic."""
    clusters: dict[int, list[int]] = {i: [i] for i in range(len(matrix))}
    while len(clusters) > 1:
        best: tuple[float, int, int] | None = None
        keys = sorted(clusters)
        for x, a in enumerate(keys):
            for b in keys[x + 1 :]:
                d = sum(matrix[i][j] for i in clusters[a] for j in clusters[b]) / (
                    len(clusters[a]) * len(clusters[b])
                )
                if best is None or (d, a, b) < best:
                    best = (d, a, b)
        assert best is not None
        if best[0] > cut:
            break
        clusters[best[1]].extend(clusters.pop(best[2]))
    labels = [-1] * len(matrix)
    for cid, (_, members) in enumerate(sorted(clusters.items(), key=lambda kv: min(kv[1]))):
        for m in members:
            labels[m] = cid
    return labels


def stability(matrix: list[list[float]], labels: list[int]) -> dict[int, float]:
    """Mean co-clustering frequency of member pairs across deterministic 80% subsamples."""
    n = len(matrix)
    together: Counter[tuple[int, int]] = Counter()
    present: Counter[tuple[int, int]] = Counter()
    for b in range(BOOTSTRAPS):
        keep = sorted(
            sorted(range(n), key=lambda i: sha256(f"{SEED}:{b}:{i}"))[: max(2, round(KEEP * n))]
        )
        sub = [[matrix[i][j] for j in keep] for i in keep]
        sub_labels = agglomerate(sub)
        for x, i in enumerate(keep):
            for y in range(x + 1, len(keep)):
                j = keep[y]
                present[(i, j)] += 1
                together[(i, j)] += sub_labels[x] == sub_labels[y]
    result: dict[int, float] = {}
    for cid in sorted(set(labels) - {-1}):
        members = [i for i, lab in enumerate(labels) if lab == cid]
        freqs = [
            together[(i, j)] / present[(i, j)]
            for x, i in enumerate(members)
            for j in members[x + 1 :]
            if present[(i, j)]
        ]
        result[cid] = sum(freqs) / len(freqs) if freqs else 0.0
    return result


def _mean_pair(matrix: list[list[float]], members: list[int]) -> float:
    pairs = [matrix[i][j] for x, i in enumerate(members) for j in members[x + 1 :]]
    return sum(pairs) / len(pairs) if pairs else 0.0


def discover(
    items: Sequence[dict[str, Any]], taxonomy_subdomains: dict[str, list[str]] | None = None
) -> dict[str, Any]:
    """Cluster out_of_taxonomy items. Returns clusters, noise and the stated limitations."""
    n = len(items)
    if n < MIN_ITEMS:
        return {
            "status": "insufficient_candidates",
            "candidates": n,
            "minimum": MIN_ITEMS,
            "clusters": [],
            "noise": [i["item_alias"] for i in items],
            "limitation": (
                f"Only {n} valid out_of_taxonomy items (minimum {MIN_ITEMS}); clustering was not "
                "attempted and no class was proposed."
            ),
        }
    matrix = distance_matrix(items)
    raw = agglomerate(matrix)
    stab = stability(matrix, raw)
    lex = distance_matrix_part(items, "lexical")
    clusters: list[dict[str, Any]] = []
    noise: list[str] = []
    accepted = 0
    for cid in sorted(set(raw)):
        members = [i for i, lab in enumerate(raw) if lab == cid]
        if len(members) < MIN_CLUSTER or stab.get(cid, 0.0) < STABLE:
            noise.extend(items[i]["item_alias"] for i in members)
            continue
        accepted += 1
        lex_c = 1 - _mean_pair(lex, members)
        total_c = 1 - _mean_pair(matrix, members)
        attr_c = max(0.0, 2 * total_c - lex_c)  # recover attribute cohesion from the blend
        medoid = min(members, key=lambda i: sum(matrix[i][j] for j in members))
        nearest = sorted(members, key=lambda i: (matrix[medoid][i], items[i]["item_alias"]))[:3]
        parents = Counter(items[i].get("parent_domain") or "unassigned" for i in members)
        parent = sorted(parents.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        datasets = sorted({items[i]["dataset"] for i in members})
        shared = sorted(
            name for name, v in _shared_attributes([items[i] for i in members]).items() if v >= 0.8
        )
        terms = _top_terms([items[i] for i in members])
        stable_enough = stab[cid] >= PROPOSED_STABLE and len(members) >= PROPOSED_MIN_SIZE
        clusters.append(
            {
                "candidate_id": f"cand-{accepted:03d}",
                "proposed_parent_domain": parent,
                "representative_items": [items[i]["item_alias"] for i in nearest],
                "members": [items[i]["item_alias"] for i in members],
                "size": len(members),
                "candidate_definition": (
                    "UNREVIEWED description derived mechanically from shared surface features: "
                    f"items sharing attributes {shared or ['none']} and frequent terms {terms}. "
                    "A human must name and define the competency, or reject the cluster."
                ),
                "linguistic_evidence": {"shared_attributes": shared, "top_terms": terms},
                "possible_existing_overlap": (taxonomy_subdomains or {}).get(parent, []),
                "source_datasets": datasets,
                "stability": round(stab[cid], 4),
                "lexical_cohesion": round(lex_c, 4),
                "attribute_cohesion": round(attr_c, 4),
                "topical_cluster_risk": lex_c >= 0.5 and attr_c < 0.5,
                "review_status": "proposed" if stable_enough else "candidate",
            }
        )
    assert all(c["review_status"] in STATES for c in clusters)
    return {
        "status": "clustered",
        "candidates": n,
        "method": {
            "lexical": f"hashed char-3gram TF-IDF, dim {DIM}",
            "attributes": "direction, modality, length, closed-class and suffix cues",
            "blend": [W_LEXICAL, W_ATTRIBUTE],
            "linkage": "average",
            "cut": CUT,
            "stability": f"{BOOTSTRAPS} subsamples of {KEEP}",
        },
        "clusters": clusters,
        "noise": sorted(noise),
        "limitation": (
            "Lexical vectors capture surface similarity, not competencies: topical clusters are "
            "flagged. Clusters are hypotheses for human review and never enter the taxonomy."
        ),
    }


def distance_matrix_part(items: Sequence[dict[str, Any]], part: str) -> list[list[float]]:
    if part != "lexical":
        raise ValueError(part)
    lex = lexical_vectors([f"{i['prompt']} {i['reference_text']}" for i in items])
    n = len(items)
    return [
        [0.0 if i == j else cosine_distance(lex[i], lex[j]) for j in range(n)] for i in range(n)
    ]


def _shared_attributes(items: Sequence[dict[str, Any]]) -> dict[str, float]:
    counts: Counter[str] = Counter()
    for item in items:
        counts.update(
            k for k, v in attributes(item).items() if k.split(":")[0] in {"dir", "mode"} and v
        )
        counts.update(k for k in ("question", "digit", "apostrophe") if attributes(item)[k])
    return {k: v / len(items) for k, v in counts.items()}


def _top_terms(items: Sequence[dict[str, Any]], k: int = 5) -> list[str]:
    df: Counter[str] = Counter()
    for item in items:
        df.update(set(words(f"{item['prompt']} {item['reference_text']}")))
    ranked = sorted(df.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, c in ranked if c >= 2 and len(w) > 2][:k]


def estimated_coverage_gain(
    result: dict[str, Any], events_per_item: dict[str, int], total_items: int, total_events: int
) -> dict[str, Any]:
    """Share of items/events covered IF every candidate were approved (hypothetical)."""
    members = {a for c in result["clusters"] for a in c["members"]}
    return {
        "items_in_clusters": len(members),
        "item_share_pct": round(100 * len(members) / total_items, 4) if total_items else None,
        "events_in_clusters": sum(events_per_item.get(a, 0) for a in members),
        "event_share_pct": (
            round(100 * sum(events_per_item.get(a, 0) for a in members) / total_events, 4)
            if total_events
            else None
        ),
        "note": "Hypothetical upper bound: no candidate is approved or active.",
    }


def group_by_parent(items: Sequence[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for item in items:
        out[item.get("parent_domain") or "unassigned"] += 1
    return dict(out)
