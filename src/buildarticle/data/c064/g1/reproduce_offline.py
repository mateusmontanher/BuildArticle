"""Offline reproduction of the G1 summaries from the BUNDLED evidence (stdlib only, no network).

    python -I code/reproduce_offline.py [bundle_root]

What this proves (exit code 0 only if every check passes):
  1. every member listed in ``manifest.json`` exists and has the declared SHA-256;
  2. split-level events, students, canonical exercises, content keys, unique prompts, the
     modality / session / provider-partition breakdowns and every cross-split overlap are
     RECOMPUTED from ``analysis/item_split_membership.csv``, ``analysis/events_cross_tab.csv``
     and ``analysis/student_event_count_distribution.csv`` and equal the shipped summary tables
     and the figures of ``g1_selection_manifest.json``;
  3. the exclusion funnel is monotone and closes on the eligible events; the G0 reconciliation
     has only zero deltas;
  4. the manifest semantic fingerprint is recomputed from the manifest itself.

What it does NOT prove: regenerating the production artifacts needs the repository and the local
``datasets/`` directory (``python -m buildarticle.data.c064.g1.run --root .``); the bundle holds
neither the corpora nor the event-level tables.
"""

from __future__ import annotations

import csv
import hashlib
import json
import socket
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SPLITS = ("train", "validation", "test")
SEMANTIC_EXCLUDED = (
    "semantic_fingerprint",
    "inputs_fingerprint",
    "source_file_sha256",
    "operational",
    "base_git_commit",
    "implementation_git_commit",
)


def _refuse(*_a: Any, **_k: Any) -> None:
    raise RuntimeError("network access is forbidden in the offline reproduction")


socket.socket = _refuse  # type: ignore[assignment,misc]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class Checker:
    def __init__(self) -> None:
        self.results: list[tuple[str, bool, str]] = []

    def eq(self, name: str, got: Any, want: Any) -> None:
        self.results.append((name, got == want, f"{got} vs {want}"))

    def ok(self, name: str, cond: bool, detail: str = "") -> None:
        self.results.append((name, bool(cond), detail))


def canonical_json(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    ck = Checker()
    # 1. members
    manifest_b = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    bad = []
    for rel, meta in manifest_b["members"].items():
        p = root / rel
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
            bad.append(rel)
    ck.ok("bundle members exist with declared SHA-256", not bad, ",".join(bad[:5]))

    man = json.loads((root / "g1_selection_manifest.json").read_text(encoding="utf-8"))
    a = root / "analysis"
    members = read_csv(a / "item_split_membership.csv")
    cross = read_csv(a / "events_cross_tab.csv")
    dist = read_csv(a / "student_event_count_distribution.csv")

    # 2. recomputation
    sets: dict[str, dict[str, set[str]]] = {
        s: {"items": set(), "content_keys": set(), "prompts": set()} for s in SPLITS
    }
    for r in members:
        for s in SPLITS:
            if int(r[f"events_{s}"]) > 0:
                sets[s]["items"].add(r["canonical_item_hash"])
                sets[s]["content_keys"].add(r["content_key"])
                sets[s]["prompts"].add(r["prompt_key"])
    union = {
        kind: set().union(*(sets[s][kind] for s in SPLITS))
        for kind in ("items", "content_keys", "prompts")
    }
    events_by_split: Counter[str] = Counter()
    modality: Counter[tuple[str, str]] = Counter()
    session: Counter[tuple[str, str]] = Counter()
    provider: Counter[tuple[str, str]] = Counter()
    for r in cross:
        n = int(r["events"])
        events_by_split[r["frozen_split"]] += n
        modality[(r["frozen_split"], r["modality"])] += n
        session[(r["frozen_split"], r["session_type"])] += n
        provider[(r["frozen_split"], r["provider_partition"])] += n
    students: Counter[str] = Counter()
    events_from_dist: Counter[str] = Counter()
    for r in dist:
        students[r["frozen_split"]] += int(r["students"])
        events_from_dist[r["frozen_split"]] += int(r["students"]) * int(r["events_per_student"])

    shipped = {r["split"]: r for r in read_csv(a / "split_counts.csv")}
    for s in SPLITS:
        row = shipped[s]
        ck.eq(f"{s}: events", events_by_split[s], int(row["metadata_eligible_events"]))
        ck.eq(f"{s}: events (student distribution)", events_from_dist[s], events_by_split[s])
        ck.eq(f"{s}: students", students[s], int(row["students"]))
        ck.eq(f"{s}: canonical exercises", len(sets[s]["items"]), int(row["canonical_exercises"]))
        ck.eq(f"{s}: content keys", len(sets[s]["content_keys"]), int(row["content_keys"]))
        ck.eq(f"{s}: unique prompts", len(sets[s]["prompts"]), int(row["unique_prompts"]))
        for m in ("reverse_translate", "reverse_tap"):
            ck.eq(f"{s}: {m} events", modality[(s, m)], int(row[f"{m}_events"]))
        for x in ("lesson", "practice", "test"):
            ck.eq(f"{s}: {x} session events", session[(s, x)], int(row[f"session_{x}_events"]))
        ck.eq(
            f"{s}: manifest events",
            int(man["counts_by_split"][s]["metadata_eligible_events"]),
            events_by_split[s],
        )
        ck.eq(f"{s}: manifest students", int(man["counts_by_split"][s]["students"]), students[s])
    u = man["union_counts"]
    ck.eq("union: events", sum(events_by_split.values()), int(u["metadata_eligible_events"]))
    ck.eq("union: students (student-disjoint splits)", sum(students.values()), int(u["students"]))
    ck.eq("union: canonical exercises", len(union["items"]), int(u["canonical_exercises"]))
    ck.eq("union: content keys", len(union["content_keys"]), int(u["content_keys"]))
    ck.eq("union: unique prompts", len(union["prompts"]), int(u["unique_prompts"]))
    ck.eq(
        "union: items are not the sum of splits",
        len(union["items"]) < sum(len(sets[s]["items"]) for s in SPLITS),
        True,
    )

    # overlaps
    shipped_overlap: dict[tuple[str, str, str], dict[str, str]] = {}
    for r in read_csv(a / "cross_split_overlap.csv"):
        shipped_overlap[(r["entity"], r["split_a"], r["split_b"])] = r
    names = {
        "items": "canonical_exercises",
        "content_keys": "content_keys",
        "prompts": "unique_prompts",
    }
    for kind, entity in names.items():
        for x, y in (("train", "validation"), ("train", "test"), ("validation", "test")):
            got = len(sets[x][kind] & sets[y][kind])
            ck.eq(f"overlap {entity} {x}/{y}", got, int(shipped_overlap[(entity, x, y)]["shared"]))
        triple = len(sets["train"][kind] & sets["validation"][kind] & sets["test"][kind])
        ck.eq(
            f"overlap {entity} all three",
            triple,
            int(shipped_overlap[(entity, "all_three", "")]["shared"]),
        )
    # provider-partition correspondence
    for r in read_csv(a / "provider_partition_correspondence.csv"):
        ck.eq(
            f"provider {r['frozen_split']}/{r['provider_partition']}",
            provider[(r["frozen_split"], r["provider_partition"])],
            int(r["events"]),
        )

    # 3. funnel and reconciliation
    funnel = read_csv(a / "exclusion_funnel.csv")
    totals = [int(r["total"]) for r in funnel]
    ck.ok(
        "funnel is monotone non-increasing",
        all(x >= y for x, y in zip(totals, totals[1:], strict=False)),
        str(totals),
    )
    ck.eq("funnel closes on eligible events", totals[-1], int(u["metadata_eligible_events"]))
    recon = read_csv(a / "g0_reconciliation.csv")
    ck.ok(
        "G0 reconciliation: every delta is zero",
        all(r["delta"] == "0" for r in recon),
        f"{len(recon)} metrics",
    )

    # 4. fingerprint
    body = {k: v for k, v in man.items() if k not in SEMANTIC_EXCLUDED}
    fp = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    ck.eq("manifest semantic fingerprint recomputes", fp, man["semantic_fingerprint"]["value"])
    arts = json.loads((root / "audit/artifact_fingerprints.json").read_text(encoding="utf-8"))
    ck.eq("artifact fingerprints equal the manifest", arts, man["artifact_semantic_fingerprints"])

    failed = [r for r in ck.results if not r[1]]
    for name, ok, detail in ck.results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  [{detail}]")
    print(f"\n{len(ck.results) - len(failed)}/{len(ck.results)} checks passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
