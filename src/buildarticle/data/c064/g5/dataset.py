"""In-memory analysis dataset assembled from the read-only accessors (built once per run, never persisted whole)."""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import materialize as mz


@dataclass
class Taxonomy:
    raw: dict[str, Any]
    sha256: str
    ids: list[str]
    by_id: dict[str, dict[str, Any]]
    applicable: dict[str, frozenset[str]]  # language -> subject IDs
    shared_candidates: list[str]

    def is_applicable(self, sid: str, lang: str) -> bool:
        return sid in self.applicable[lang]


def load_taxonomy() -> Taxonomy:
    raw = t21.load_frozen()
    subs = tx.all_subjects(raw)
    by_id = {s["subject_id"]: s for s in subs}
    return Taxonomy(
        raw=raw,
        sha256=tx.taxonomy_sha256(raw),
        ids=sorted(by_id),
        by_id=by_id,
        applicable={lang: frozenset(tx.subject_ids_for(raw, lang)) for lang in ("es", "en")},
        shared_candidates=sorted(mz.shared_candidate_ids(raw)),
    )


@dataclass
class Slam:
    events: list[access.Event]
    students: list[str]
    item_to_prompt: dict[str, str]
    prompt_events: Counter[str]
    item_events: Counter[str]


def load_slam() -> Slam:
    events = list(access.iter_train_events())
    item_to_prompt: dict[str, str] = {}
    pe: Counter[str] = Counter()
    ie: Counter[str] = Counter()
    for e in events:
        if item_to_prompt.setdefault(e.item, e.prompt_key) != e.prompt_key:
            raise ValueError("canonical item maps to two prompt keys")
        pe[e.prompt_key] += 1
        ie[e.item] += 1
    return Slam(
        events=events,
        students=sorted({e.student_id for e in events}),
        item_to_prompt=item_to_prompt,
        prompt_events=pe,
        item_events=ie,
    )


@dataclass
class Data:
    tax: Taxonomy
    slam: Slam
    staple_items: dict[str, str]
    ann: dict[str, access.Annotations]


def load() -> Data:
    with access.connect_ro() as cx:
        ann = {ph: access.effective_annotations(ph, cx) for ph in ("A1", "A2")}
    return Data(tax=load_taxonomy(), slam=load_slam(), staple_items=access.staple_item_prompt(), ann=ann)
