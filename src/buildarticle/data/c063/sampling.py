"""Deterministic sample selection for C0.6.3 (20 historical anchors + 80 new content keys).

No model label, student outcome or pass-result of the *new* protocols is read here. The anchors use
only the already-frozen C0.6.2 Haiku-v2 stability class (the predefined rule below); the 80 new keys use
only surface features of the prompt/reference pair and the exclusion of every key that already carries a
historical classification or calibration result.
"""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SALT = "c063-sample-v1"
DIRECTIONS = (("en", "es"), ("es", "en"), ("en", "fr"), ("en", "pt"))
PER_DIRECTION_ANCHORS = 5
PER_DIRECTION_NEW = 20
OLD_PASSES = ("full-v2-pass1", "full-v2-pass2")

# Lexical cue lists fixed BEFORE sampling (target-side surface forms only).
_NEG = re.compile(
    r"\b(not|n't|no|never|nobody|nothing|ne|pas|jamais|rien|personne|plus|não|nao|nunca|nadie|nada|"
    r"ningún|ninguno|ninguém|nenhum|tampoco)\b",
    re.IGNORECASE,
)
_SUB = re.compile(
    r"\b(because|although|when|while|if|that|who|which|whom|whose|so|que|qui|dont|où|quand|parce|si|"
    r"porque|aunque|cuando|mientras|quien|se|quando|embora|quem|enquanto)\b",
    re.IGNORECASE,
)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def order_key(*parts: str) -> str:
    return sha("|".join((SALT, *parts)))


def direction_of(item: dict[str, Any]) -> tuple[str, str]:
    return (item["source_language"], item["target_language"])


def dir_label(direction: tuple[str, str]) -> str:
    return f"{direction[0]}>{direction[1]}"


def features(item: dict[str, Any]) -> dict[str, Any]:
    """Surface features used for stratification. Pure function of the evidence shown to workers."""
    target = item["target_reference"]["text"]
    prompt = item["prompt"]
    n_tokens = len(target.split())
    if prompt.rstrip().endswith("?") or "¿" in target or "?" in target:
        cue = "question"
    elif _NEG.search(target):
        cue = "negation"
    elif _SUB.search(target):
        cue = "subordination"
    else:
        cue = "other"
    return {"n_target_tokens": n_tokens, "cue_class": cue}


def load_universe(queue_db: Path) -> list[dict[str, Any]]:
    db = sqlite3.connect(f"file:{queue_db.as_posix()}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT key_sha,item_id,dataset,track,position,shard,input_json,hashes_json FROM content_keys "
        "ORDER BY position"
    ).fetchall()
    db.close()
    out = []
    for key_sha, item_id, dataset, track, position, shard, input_json, hashes_json in rows:
        item = json.loads(input_json)
        out.append(
            {
                "content_key": key_sha,
                "item_id": item_id,
                "dataset": dataset,
                "track": track,
                "position": position,
                "c06_shard": shard,
                "item": item,
                "hashes": json.loads(hashes_json),
            }
        )
    return out


def used_hashes(identity_db: Path, queue_db: Path) -> set[str]:
    """Every canonical hash / content key that already carries any historical label or run row."""
    used: set[str] = set()
    idb = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    for table in (
        "label_cache",
        "c05_usage",
        "c051_usage",
        "c052_requests",
        "c052_results",
        "c053_requests",
        "c053_results",
        "c053_spacy_analysis",
    ):
        cols = [r[1] for r in idb.execute(f"PRAGMA table_info({table})")]
        if "item_hash" in cols:
            used.update(r[0] for r in idb.execute(f"SELECT DISTINCT item_hash FROM {table}"))
    idb.close()
    qdb = sqlite3.connect(f"file:{queue_db.as_posix()}?mode=ro", uri=True)
    # only rows that carry a stored result: the full-corpus pass1 queue lists every key as pending
    used.update(r[0] for r in qdb.execute("SELECT DISTINCT item_hash FROM results"))
    qdb.close()
    return used


def historical_stability(queue_db: Path) -> dict[str, dict[str, Any]]:
    db = sqlite3.connect(f"file:{queue_db.as_posix()}?mode=ro", uri=True)
    per: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = defaultdict(dict)
    for pass_id, key, status, ids in db.execute(
        "SELECT pass_id,item_hash,classification_status,subject_ids FROM results "
        f"WHERE pass_id IN ({','.join('?' * len(OLD_PASSES))})",
        OLD_PASSES,
    ):
        per[key][pass_id] = (status, tuple(sorted(json.loads(ids))))
    db.close()
    out: dict[str, dict[str, Any]] = {}
    for key, runs in per.items():
        if set(runs) != set(OLD_PASSES):
            continue
        a, b = runs[OLD_PASSES[0]], runs[OLD_PASSES[1]]
        if a[0] == "classified" and b[0] == "classified":
            cls = "stable_exact" if set(a[1]) == set(b[1]) else "unstable_classified"
        else:
            cls = "not_classified_in_both_passes"
        out[key] = {"stability_class": cls, "pass1": a, "pass2": b}
    return out


def select_anchors(
    universe: list[dict[str, Any]], stability: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Predefined rule per direction (5 anchors): 2 stable_exact + 2 unstable_classified + 1 not_classified
    (fill remaining slots from the unstable group, then stable). Within a group: ascending SHA-256 order."""
    by_dir: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for u in universe:
        s = stability.get(u["content_key"])
        if s:
            by_dir[direction_of(u["item"])][s["stability_class"]].append(u)
    quotas = (("stable_exact", 2), ("unstable_classified", 2), ("not_classified_in_both_passes", 1))
    chosen: list[dict[str, Any]] = []
    for direction in DIRECTIONS:
        groups = by_dir[direction]
        for g in groups.values():
            g.sort(key=lambda u: order_key("anchor", u["content_key"]))
        picked: list[dict[str, Any]] = []
        for cls, q in quotas:
            for u in groups[cls][:q]:
                picked.append({**u, "selection_reason": f"quota:{cls}"})
        for cls in ("unstable_classified", "stable_exact"):
            for u in groups[cls]:
                if len(picked) >= PER_DIRECTION_ANCHORS:
                    break
                if all(p["content_key"] != u["content_key"] for p in picked):
                    picked.append({**u, "selection_reason": f"fill:{cls}"})
        chosen.extend(picked[:PER_DIRECTION_ANCHORS])
    for u in chosen:
        u["stability"] = stability[u["content_key"]]
    return chosen


def select_new(
    universe: list[dict[str, Any]], excluded_hashes: set[str], excluded_keys: set[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """80 new keys: 20 per direction, round-robin over (length tertile x cue class) cells, balancing
    exercise_type inside a cell. Eligible = not used, not an anchor/production key."""
    eligible = [
        u
        for u in universe
        if u["content_key"] not in excluded_keys and not (set(u["hashes"]) & excluded_hashes)
    ]
    summary: dict[str, Any] = {
        "universe_keys": len(universe),
        "eligible_keys": len(eligible),
        "excluded_keys": len(universe) - len(eligible),
    }
    chosen: list[dict[str, Any]] = []
    cut_points: dict[str, list[int]] = {}
    for direction in DIRECTIONS:
        pool = [u for u in eligible if direction_of(u["item"]) == direction]
        lengths = sorted(features(u["item"])["n_target_tokens"] for u in pool)
        cuts = [lengths[len(lengths) // 3], lengths[(2 * len(lengths)) // 3]]
        cut_points[dir_label(direction)] = cuts
        cells: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
        for u in pool:
            f = features(u["item"])
            tert = (
                0 if f["n_target_tokens"] < cuts[0] else 1 if f["n_target_tokens"] < cuts[1] else 2
            )
            u["_f"] = {**f, "length_tertile": tert}
            cells[(tert, f["cue_class"])].append(u)
        for cell in cells.values():
            cell.sort(key=lambda u: order_key("new", u["content_key"]))
        cell_order = sorted(cells, key=lambda c: order_key("cell", dir_label(direction), str(c)))
        type_count: Counter[str] = Counter()
        picked: list[dict[str, Any]] = []
        while len(picked) < PER_DIRECTION_NEW and any(cells[c] for c in cell_order):
            for cell_key in cell_order:
                if len(picked) >= PER_DIRECTION_NEW:
                    break
                cell = cells[cell_key]
                if not cell:
                    continue
                ranks = [(type_count[c["item"]["exercise_type"]], i) for i, c in enumerate(cell)]
                u = cell.pop(min(ranks)[1])
                type_count[u["item"]["exercise_type"]] += 1
                picked.append({**u, "selection_reason": f"cell:{cell_key[0]}/{cell_key[1]}"})
        chosen.extend(picked)
    for u in chosen:
        u.update({k: v for k, v in u.pop("_f").items()})
    summary["length_tertile_cut_points"] = cut_points
    return chosen, summary


def assign_shards(items: list[dict[str, Any]], shard_size: int, label: str) -> None:
    """Deterministic shard membership: ascending SHA order, consecutive blocks of ``shard_size``."""
    ordered = sorted(items, key=lambda u: order_key("shard", label, u["content_key"]))
    for i, u in enumerate(ordered):
        u["shard"] = f"{label}-{i // shard_size:02d}"
        u["shard_position"] = i


def manifest_rows(items: list[dict[str, Any]], stage: str) -> list[dict[str, Any]]:
    rows = []
    for u in sorted(items, key=lambda u: u["item_id"]):
        it = u["item"]
        f = features(it)
        row = {
            "stage": stage,
            "item_id": u["item_id"],
            "content_key": u["content_key"],
            "dataset": u["dataset"],
            "direction": dir_label(direction_of(it)),
            "exercise_type": it["exercise_type"],
            "n_target_tokens": f["n_target_tokens"],
            "cue_class": f["cue_class"],
            "selection_reason": u.get("selection_reason", ""),
            "shard": u.get("shard", ""),
            "n_canonical_hashes": len(u["hashes"]),
            "prompt": it["prompt"],
            "target_reference": it["target_reference"]["text"],
        }
        if "stability" in u:
            row["historical_stability_class"] = u["stability"]["stability_class"]
        rows.append(row)
    return rows
