"""Before/after descriptive statistics of the effective annotations (prompt, item and event level).

Only permitted metadata are used: subject sets from the store, the SLAM training-student event projection (G5
allowlist; no outcome column exists or is read) and the STAPLE bank item map. Exposure means "a training event on a
prompt that carries the subject" and says nothing about learning or correctness.
"""

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5.dataset import Data
from buildarticle.data.c064.g51r import common as c
from buildarticle.data.c064.g51r import remediation as rm


def subject_sets(store: Path) -> dict[str, dict[str, list[str]]]:
    return {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(store, ph).items()}
            for ph in ("A1", "A2")}  # fmt: skip


def corpus_stats(d: Data, sets: dict[str, list[str]], phase: str) -> dict[str, Any]:
    n = len(sets)
    sizes = [len(v) for v in sets.values()]
    per_subject: Counter[str] = Counter(s for v in sets.values() for s in v)
    out: dict[str, Any] = {
        "prompts": n,
        "none_prompts": sum(1 for v in sets.values() if not v),
        "subject_incidences": sum(sizes),
        "density_mean_subjects_per_prompt": c.ratio(sum(sizes), n),
        "multilabel_prompts_ge2": sum(1 for x in sizes if x >= 2),
        "multilabel_share": c.ratio(sum(1 for x in sizes if x >= 2), n),
        "subjects_observed": len(per_subject),
        # string keys: the self-fingerprint must be identical before and after a JSON round trip
        "size_distribution": {str(k): v for k, v in sorted(Counter(sizes).items())},
        "per_subject_prompts": dict(sorted(per_subject.items())),
    }
    if phase == "A1":
        items_per_prompt = Counter(d.slam.item_to_prompt.values())
        item_inc: Counter[str] = Counter()
        ev_inc: Counter[str] = Counter()
        for pk, subs in sets.items():
            for s in subs:
                item_inc[s] += items_per_prompt.get(pk, 0)
                ev_inc[s] += d.slam.prompt_events.get(pk, 0)
        students: dict[str, set[str]] = defaultdict(set)
        for e in d.slam.events:
            for s in sets.get(e.prompt_key, ()):
                students[s].add(e.student_id)
        out |= {
            "canonical_items": len(d.slam.item_to_prompt),
            "none_items": sum(items_per_prompt.get(pk, 0) for pk, v in sets.items() if not v),
            "training_events": len(d.slam.events),
            "none_events": sum(d.slam.prompt_events.get(pk, 0) for pk, v in sets.items() if not v),
            "event_density_mean_subjects_per_event": c.ratio(
                sum(len(sets.get(e.prompt_key, ())) for e in d.slam.events), len(d.slam.events)),
            "multilabel_event_share": c.ratio(
                sum(1 for e in d.slam.events if len(sets.get(e.prompt_key, ())) >= 2), len(d.slam.events)),
            "per_subject_items": dict(sorted(item_inc.items())),
            "per_subject_events": dict(sorted(ev_inc.items())),
            "per_subject_students": {s: len(v) for s, v in sorted(students.items())},
        }  # fmt: skip
    else:
        out |= {"canonical_items": len(d.staple_items), "none_items": out["none_prompts"],
                "per_subject_items": out["per_subject_prompts"]}  # fmt: skip
    return out


def compare(d: Data, before: Path, after: Path, after_state: str = "") -> dict[str, Any]:
    """Self-fingerprint = fp(document without ``fingerprint``)."""
    sb, sa = subject_sets(before), subject_sets(after)
    res: dict[str, Any] = {"schema": "c064-g51r-before-after-v1", "after_state": after_state, "corpora": {}}
    rows = []
    for ph in ("A1", "A2"):
        b, a = corpus_stats(d, sb[ph], ph), corpus_stats(d, sa[ph], ph)
        scalar = {k: {"before": b[k], "after": a[k], "delta": _delta(b[k], a[k])}
                  for k in b if not isinstance(b[k], dict)}  # fmt: skip
        res["corpora"][c.CORPUS[ph]] = {"scalar": scalar, "size_distribution": {
            "before": b["size_distribution"], "after": a["size_distribution"]}}  # fmt: skip
        subjects = sorted(set(b["per_subject_prompts"]) | set(a["per_subject_prompts"]))
        for s in subjects:
            row: dict[str, Any] = {"corpus": c.CORPUS[ph], "subject_id": s}
            for lvl in ("prompts", "items", "events", "students"):
                kb, ka = b.get(f"per_subject_{lvl}"), a.get(f"per_subject_{lvl}")
                if kb is None:
                    continue
                row[f"{lvl}_before"] = kb.get(s, 0)
                row[f"{lvl}_after"] = ka.get(s, 0) if ka is not None else 0
                row[f"{lvl}_delta"] = row[f"{lvl}_after"] - row[f"{lvl}_before"]
            rows.append(row)
    res["per_subject"] = rows
    res["changed_subjects"] = [r for r in rows if any(r.get(f"{lv}_delta") for lv in ("prompts", "items", "events",
                                                                                      "students"))]  # fmt: skip
    res["fingerprint"] = c.fp({k: v for k, v in res.items() if k != "fingerprint"})
    return res


def _delta(b: Any, a: Any) -> Any:
    if isinstance(b, int | float) and isinstance(a, int | float):
        return a - b
    return None
