"""G5.2-R phase 1 (Agent B): provider-partition contract investigation and partition-policy comparison.

Read-only. Inputs, and nothing else:

* training-student event METADATA through ``g5.access.iter_train_events`` (allowlist projection; no outcome column);
* A1 effective subject sets through ``g5.access.effective_annotations`` (source-only labels, ``mode=ro`` store);
* the frozen taxonomy subject list (source-only);
* the AGGREGATES already recorded in ``data/manifests/c064_g1_selection_manifest.json`` and ``split-v1.json`` for the
  project validation/test students (no row-level held-out file is opened).

Never read: outcome values, token labels, ``.key`` files, raw SLAM files, answers, references, prompt text, the
validation/test event files or the training outcome file. No model call, no network, no population B.

Outputs (``data/processed/m1_1_c064_g52r/phase1/sanitized/``; aggregate only, no student id, no prompt key):
``partition_contract_reconciliation.json``, ``partition_contingency.csv``, ``partition_intersections.json``,
``temporal_ordering.json``, ``retention_by_policy.json``, ``subject_coverage_loss_policy_a.csv``,
``exposure_pathways.json``, ``partition_decision_package.md``.

Run: ``.venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.partition_audit``
"""

import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5.dataset import load_taxonomy
from buildarticle.data.c064.g52r import common as c

PHASE = c.PHASE_DIRS["phase1"]
SAN = PHASE / "sanitized"
PARTS = ("train", "dev", "test")
RANK = {p: i for i, p in enumerate(PARTS)}
SPLITS = ("train", "validation", "test")
QS = (0.0, 0.01, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99, 1.0)
LOSS_THRESHOLDS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)
OBS = "OBSERVED"
OBS_AGG = "OBSERVED_G1_MANIFEST_AGGREGATE"
PROJ = "PROJECTED"
NA = "NOT_AVAILABLE_WITHOUT_ROW_LEVEL_HELDOUT_METADATA"


# ------------------------------------------------------------------------------------------------ small helpers
def quantiles(values: Sequence[float], qs: Iterable[float] = QS) -> dict[str, float]:
    """Linear-interpolation quantiles (type 7), deterministic; empty input gives an empty dict."""
    xs = sorted(values)
    if not xs:
        return {}
    out: dict[str, float] = {}
    n = len(xs)
    for q in qs:
        pos = q * (n - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        v = xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
        out[f"p{round(q * 100):02d}"] = round(v, 6)
    return out


def share(num: float, den: float) -> float | None:
    return round(num / den, 6) if den else None


def combo_name(parts: Iterable[str]) -> str:
    return "+".join(sorted(parts, key=RANK.__getitem__))


def git_head() -> str:
    r = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=c.ROOT, capture_output=True, text=True, check=False
    )
    return r.stdout.strip() if r.returncode == 0 else ""


# ------------------------------------------------------------------------------------------------ data model
@dataclass
class Cell:
    events: int = 0
    students: set[str] = field(default_factory=set)
    items: set[str] = field(default_factory=set)
    prompts: set[str] = field(default_factory=set)
    sessions: Counter[str] = field(default_factory=Counter)

    def add(self, e: access.Event) -> None:
        self.events += 1
        self.students.add(e.student_id)
        self.items.add(e.item)
        self.prompts.add(e.prompt_key)
        self.sessions[e.session_type] += 1

    def summary(self) -> dict[str, Any]:
        return {
            "events": self.events,
            "students": len(self.students),
            "canonical_items": len(self.items),
            "unique_prompts": len(self.prompts),
            "session_lesson_events": self.sessions.get("lesson", 0),
            "session_practice_events": self.sessions.get("practice", 0),
            "session_test_events": self.sessions.get("test", 0),
        }


@dataclass
class Inputs:
    events: list[access.Event]
    g1: dict[str, Any]
    split_v1: dict[str, Any]
    subjects: dict[str, frozenset[str]]
    taxonomy_ids: list[str]
    taxonomy_sha256: str


def load_inputs() -> Inputs:
    events = list(access.iter_train_events())
    ann = access.effective_annotations("A1")
    tax = load_taxonomy()
    return Inputs(
        events=events,
        g1=c.read_json(c.G1_MANIFEST),
        split_v1=c.read_json(c.SPLIT_V1_JSON),
        subjects=dict(ann.subjects),
        taxonomy_ids=list(tax.ids),
        taxonomy_sha256=tax.sha256,
    )


# ------------------------------------------------------------------------------------------------ 2a contingency
def contingency(inp: Inputs) -> tuple[list[dict[str, Any]], dict[str, Cell]]:
    cells: dict[str, Cell] = {p: Cell() for p in PARTS}
    total = Cell()
    for e in inp.events:
        if e.original_split not in cells:
            raise ValueError(f"unexpected original_split {e.original_split!r}")
        cells[e.original_split].add(e)
        total.add(e)
    corr: dict[str, int] = inp.g1["provider_partition_correspondence"]
    by_split: dict[str, dict[str, Any]] = inp.g1["counts_by_split"]
    rows: list[dict[str, Any]] = []
    for split in SPLITS:
        for part in PARTS:
            key = f"{split}|{part}"
            if split == "train":
                s = cells[part].summary()
                status = OBS
                if s["events"] != corr[key]:
                    raise ValueError(
                        f"row-level count {s['events']} != G1 manifest {corr[key]} for {key}"
                    )
            else:
                s = {
                    "events": corr[key],
                    "students": None,
                    "canonical_items": None,
                    "unique_prompts": None,
                }
                status = OBS_AGG + " (events only; other columns " + NA + ")"
            rows.append({"project_split": split, "provider_partition": part, **s, "status": status})
        tot = by_split[split]
        rows.append(
            {
                "project_split": split,
                "provider_partition": "ALL",
                "events": tot["metadata_eligible_events"],
                "students": tot["students"],
                "canonical_items": tot["canonical_exercises"],
                "unique_prompts": tot["unique_prompts"],
                "session_lesson_events": tot["session_lesson_events"],
                "session_practice_events": tot["session_practice_events"],
                "session_test_events": tot["session_test_events"],
                "status": OBS if split == "train" else OBS_AGG,
            }
        )
    if total.summary()["events"] != by_split["train"]["metadata_eligible_events"]:
        raise ValueError("training events do not reconcile with the G1 manifest")
    if len(total.students) != by_split["train"]["students"]:
        raise ValueError("training students do not reconcile with the G1 manifest")
    for part in PARTS:
        tot_part = sum(corr[f"{s}|{part}"] for s in SPLITS)
        rows.append(
            {
                "project_split": "ALL",
                "provider_partition": part,
                "events": tot_part,
                "students": None,
                "canonical_items": None,
                "unique_prompts": None,
                "status": OBS_AGG + " (events only)",
            }
        )
    union: dict[str, Any] = inp.g1["union_counts"]
    rows.append(
        {
            "project_split": "ALL",
            "provider_partition": "ALL",
            "events": sum(corr.values()),
            "students": inp.g1["student_history_summary"]["union"]["students"],
            "canonical_items": union.get("canonical_exercises"),
            "unique_prompts": union.get("unique_prompts"),
            "status": OBS_AGG,
        }
    )
    return rows, cells


# ------------------------------------------------------------------------------------------------ 2b intersections
def venn(membership: dict[str, set[str]], weights: Counter[str]) -> dict[str, Any]:
    regions: Counter[str] = Counter()
    region_events: Counter[str] = Counter()
    for k, parts in membership.items():
        name = combo_name(parts)
        regions[name] += 1
        region_events[name] += weights[k]
    pair: dict[str, int] = {}
    for i, a in enumerate(PARTS):
        for b in PARTS[i:]:
            pair[f"{a}&{b}"] = sum(1 for parts in membership.values() if a in parts and b in parts)
    only_tail = {k for k, parts in membership.items() if "train" not in parts}
    return {
        "regions_entities": dict(sorted(regions.items())),
        "regions_events": dict(sorted(region_events.items())),
        "pairwise_intersection_matrix": pair,
        "entities_total": len(membership),
        "entities_absent_from_provider_train": len(only_tail),
        "events_of_entities_absent_from_provider_train": sum(weights[k] for k in only_tail),
    }


def intersections(inp: Inputs) -> dict[str, Any]:
    stu: dict[str, set[str]] = defaultdict(set)
    item: dict[str, set[str]] = defaultdict(set)
    prm: dict[str, set[str]] = defaultdict(set)
    stu_w: Counter[str] = Counter()
    item_w: Counter[str] = Counter()
    prm_w: Counter[str] = Counter()
    for e in inp.events:
        stu[e.student_id].add(e.original_split)
        item[e.item].add(e.original_split)
        prm[e.prompt_key].add(e.original_split)
        stu_w[e.student_id] += 1
        item_w[e.item] += 1
        prm_w[e.prompt_key] += 1
    students = venn(stu, stu_w)
    items = venn(item, item_w)
    prompts = venn(prm, prm_w)
    annotated_absent = sum(
        1 for k, parts in prm.items() if "train" not in parts and k in inp.subjects
    )
    prompts["annotated_A1_prompts_absent_from_provider_train"] = annotated_absent
    prompts["annotated_A1_prompts_total_in_training_population"] = sum(
        1 for k in prm if k in inp.subjects
    )
    held = inp.g1["counts_by_split"]
    union_prompts = int(inp.g1["union_counts"]["unique_prompts"])
    return {
        "scope": "project-train students only (row-level metadata); held-out cells are not row-level accessible",
        "students": students,
        "canonical_items": items,
        "unique_prompts": prompts,
        "missing_provider_partition_note": (
            "docs/slam-processing.md L96: en_es has 2,593 students, 2,592 in all three provider partitions and 1 with "
            "train and test only (RAW blocks, listen included). Among project-train students the presence pattern on "
            "ELIGIBLE events (reverse_translate/reverse_tap) is the 'students.regions_entities' table: students with "
            "no eligible dev (or test) event include students whose dev (test) blocks are all excluded formats. The "
            "allowlisted metadata carries no raw-block presence, so whether the raw-level user without dev is a "
            "training student cannot be decided here without the raw files or held-out metadata."
        ),
        "project_level_content_overlap_from_g1_manifest": {
            "unique_prompts_union": union_prompts,
            "unique_prompts_train_students": held["train"]["unique_prompts"],
            "unique_prompts_exclusive_to_heldout_students": union_prompts
            - held["train"]["unique_prompts"],
            "cross_split_overlap_rows": inp.g1["cross_split_overlap"],
        },
    }


# ------------------------------------------------------------------------------------------------ 2c temporal
def temporal(inp: Inputs) -> tuple[dict[str, Any], dict[str, list[access.Event]]]:
    per: dict[str, list[access.Event]] = defaultdict(list)
    for e in inp.events:
        per[e.student_id].append(e)
    bound: dict[str, Counter[str]] = {
        "train->dev": Counter(),
        "dev->test": Counter(),
        "train->test": Counter(),
    }
    order_bound: dict[str, Counter[str]] = {k: Counter() for k in bound}
    dup_order = days_decrease_students = days_decrease_events = rank_nonmono = 0
    first_tail_tie = 0
    tail_days: list[float] = []
    train_span_share: list[float] = []
    first_dev_day: list[float] = []
    first_test_day: list[float] = []
    last_day: list[float] = []
    for evs in per.values():
        evs.sort(key=lambda x: x.order)
        orders = [x.order for x in evs]
        if len(set(orders)) != len(orders):
            dup_order += 1
        dec = sum(1 for a, b in zip(evs, evs[1:], strict=False) if b.days < a.days)
        days_decrease_events += dec
        days_decrease_students += dec > 0
        ranks = [RANK[x.original_split] for x in evs]
        rank_nonmono += any(b < a for a, b in zip(ranks, ranks[1:], strict=False))
        seg: dict[str, list[access.Event]] = {
            p: [x for x in evs if x.original_split == p] for p in PARTS
        }
        for a, b in (("train", "dev"), ("dev", "test"), ("train", "test")):
            if not seg[a] or not seg[b]:
                bound[f"{a}->{b}"]["missing_segment"] += 1
                continue
            hi = max(x.days for x in seg[a])
            lo = min(x.days for x in seg[b])
            bound[f"{a}->{b}"][
                "strictly_before" if hi < lo else ("tie_at_boundary" if hi == lo else "overlap")
            ] += 1
            ohi = max(x.order for x in seg[a])
            olo = min(x.order for x in seg[b])
            order_bound[f"{a}->{b}"]["order_before" if ohi < olo else "order_interleaved"] += 1
        tail = [x for x in evs if x.original_split != "train"]
        if seg["train"] and tail:
            last_train = seg["train"][-1]
            first_tail = tail[0]
            first_tail_tie += first_tail.days == last_train.days
            tail_days.append(evs[-1].days - last_train.days)
            span = evs[-1].days - evs[0].days
            if span > 0:
                train_span_share.append((last_train.days - evs[0].days) / span)
        if seg["dev"]:
            first_dev_day.append(seg["dev"][0].days)
        if seg["test"]:
            first_test_day.append(seg["test"][0].days)
        last_day.append(evs[-1].days)
    out = {
        "scope": "project-train students (1,815), eligible events ordered by original_event_order",
        "students": len(per),
        "note_on_order": (
            "original_event_order is defined by G1 over the provider stream concatenated train->dev->test (file "
            "order), so order monotonicity across partitions holds BY CONSTRUCTION and is not independent evidence; "
            "the independent temporal evidence is the 'days' comparison at each boundary."
        ),
        "students_with_duplicate_order": dup_order,
        "students_with_days_decrease_along_order": days_decrease_students,
        "days_decreases_along_order": days_decrease_events,
        "students_with_partition_rank_not_monotone_along_order": rank_nonmono,
        "boundary_days": {k: dict(sorted(v.items())) for k, v in bound.items()},
        "boundary_order": {k: dict(sorted(v.items())) for k, v in order_bound.items()},
        "students_whose_first_tail_event_shares_days_with_last_train_event": first_tail_tie,
        "tail_length_days_after_last_provider_train_event": quantiles(tail_days),
        "share_of_student_days_span_covered_by_provider_train": quantiles(train_span_share),
        "first_provider_dev_day": quantiles(first_dev_day),
        "first_provider_test_day": quantiles(first_test_day),
        "last_observed_day": quantiles(last_day),
        "heldout_students": {
            "status": NA,
            "documented_evidence": (
                "docs/data-sources.md L167-175 and ADR-0011 L9-11 (Gate A, all en_es users, before the project split): "
                "train ends before dev starts for 2,526 of 2,592 users strictly, 66 equal on the boundary day, 0 "
                "overlapping; dev precedes test for 2,532 strictly, 60 boundary ties, 0 overlapping. G1 manifest "
                "chronology.ordering_rule: provider file order train->dev->test verified non-decreasing in days."
            ),
        },
    }
    return out, per


# ------------------------------------------------------------------------------------------------ 3 retention
def history_position(per: dict[str, list[access.Event]]) -> dict[str, Any]:
    """Prior-history length (number of earlier eligible events) of each event, by provider partition.

    Under Policy A the training examples are provider-train events only, while provider-test targets sit at the end of
    each trajectory. This is a PROJECTED proxy computed on training students (held-out students are not row-level
    accessible); partitions are per-user chronological slices with similar shares (docs/data-sources.md L173-174).
    """
    pos: dict[str, list[float]] = {p: [] for p in PARTS}
    for evs in per.values():
        for i, x in enumerate(evs):
            pos[x.original_split].append(float(i))
    train_q = quantiles(pos["train"])
    p95, p99, mx = train_q["p95"], train_q["p99"], train_q["p100"]
    out: dict[str, Any] = {p: quantiles(v) for p, v in pos.items()}
    out["provider_test_events_with_history_above_provider_train_p95"] = share(
        sum(1 for v in pos["test"] if v > p95), len(pos["test"])
    )
    out["provider_test_events_with_history_above_provider_train_p99"] = share(
        sum(1 for v in pos["test"] if v > p99), len(pos["test"])
    )
    out["provider_test_events_with_history_above_provider_train_max"] = share(
        sum(1 for v in pos["test"] if v > mx), len(pos["test"])
    )
    out["provider_train_events_with_history_lt_10"] = share(
        sum(1 for v in pos["train"] if v < 10), len(pos["train"])
    )
    out["provider_test_events_with_history_lt_10"] = share(
        sum(1 for v in pos["test"] if v < 10), len(pos["test"])
    )
    return out


def retention(
    inp: Inputs, per: dict[str, list[access.Event]], cells: dict[str, Cell]
) -> dict[str, Any]:
    frac: list[float] = []
    n_b: list[float] = []
    n_a: list[float] = []
    lost: list[float] = []
    for evs in per.values():
        nt = sum(1 for x in evs if x.original_split == "train")
        frac.append(nt / len(evs))
        lost.append(1 - nt / len(evs))
        n_b.append(float(len(evs)))
        n_a.append(float(nt))
    nstu = len(per)
    corr: dict[str, int] = inp.g1["provider_partition_correspondence"]
    cb: dict[str, dict[str, Any]] = inp.g1["counts_by_split"]
    union_items = len(cells["train"].items | cells["dev"].items | cells["test"].items)
    union_prompts = len(cells["train"].prompts | cells["dev"].prompts | cells["test"].prompts)

    def proj_row(
        role: str,
        events: int,
        status: str,
        students: int | None = None,
        items: int | None = None,
        prompts: int | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        return {
            "role": role,
            "events": events,
            "students": students,
            "canonical_items": items,
            "unique_prompts": prompts,
            "status": status,
            "note": note,
        }

    tr = cells["train"]
    policies: dict[str, Any] = {
        "B_student_disjoint_full_trajectory (split-v1 / ADR-0014, current materialisation)": [
            proj_row(
                "train", sum(len(v) for v in per.values()), OBS, nstu, union_items, union_prompts
            ),
            proj_row(
                "validation (prequential targets = all events)",
                cb["validation"]["metadata_eligible_events"],
                OBS_AGG,
                cb["validation"]["students"],
                cb["validation"]["canonical_exercises"],
                cb["validation"]["unique_prompts"],
            ),
            proj_row(
                "test (prequential targets = all events)",
                cb["test"]["metadata_eligible_events"],
                OBS_AGG,
                cb["test"]["students"],
                cb["test"]["canonical_exercises"],
                cb["test"]["unique_prompts"],
            ),
        ],
        "A1_strict_provider_preservation_with_student_disjoint_temporal_evaluation": [
            proj_row(
                "train (project-train x provider-train)",
                tr.events,
                OBS,
                len(tr.students),
                len(tr.items),
                len(tr.prompts),
            ),
            proj_row(
                "dropped from training (project-train x provider-dev/test)",
                corr["train|dev"] + corr["train|test"],
                OBS,
                note="114,688 events become unused (or a non-training diagnostic set)",
            ),
            proj_row(
                "validation targets (project-validation x provider-dev)",
                corr["validation|dev"],
                OBS_AGG,
                note="students/items/prompts " + NA,
            ),
            proj_row(
                "validation conditioning history only (project-validation x provider-train)",
                corr["validation|train"],
                OBS_AGG,
            ),
            proj_row(
                "validation events never scored (project-validation x provider-test)",
                corr["validation|test"],
                OBS_AGG,
                note="or used as a second temporal target; choice must be pre-registered",
            ),
            proj_row(
                "test targets (project-test x provider-test)",
                corr["test|test"],
                OBS_AGG,
                note="students/items/prompts " + NA,
            ),
            proj_row(
                "test conditioning history only (project-test x provider-train+dev)",
                corr["test|train"] + corr["test|dev"],
                OBS_AGG,
            ),
        ],
        "A2_within_student_temporal_holdout_on_project_train_students": [
            proj_row(
                "train (project-train x provider-train)",
                tr.events,
                OBS,
                len(tr.students),
                len(tr.items),
                len(tr.prompts),
            ),
            proj_row(
                "dev targets (project-train x provider-dev)",
                cells["dev"].events,
                OBS,
                len(cells["dev"].students),
                len(cells["dev"].items),
                len(cells["dev"].prompts),
                note="NOT student-disjoint; outcomes already decoded in G1",
            ),
            proj_row(
                "test targets (project-train x provider-test)",
                cells["test"].events,
                OBS,
                len(cells["test"].students),
                len(cells["test"].items),
                len(cells["test"].prompts),
                note="NOT student-disjoint; outcomes already decoded in G1",
            ),
        ],
        "A3_pure_provider_benchmark_all_students (rejected: breaks split-v1 isolation, needs population B)": [
            proj_row(
                "train (all students x provider-train)",
                sum(corr[f"{s}|train"] for s in SPLITS),
                PROJ,
                cb["train"]["students"] + cb["validation"]["students"] + cb["test"]["students"],
                prompts=None,
                note=f"prompts: at least {len(tr.prompts):,} (training students' provider-train prompts) and at "
                "most 5,398 (union); up to 300 prompts exclusive to held-out students would need annotation "
                "(population B, DEFERRED); exact count " + NA,
            ),
            proj_row(
                "dev (all students x provider-dev)", sum(corr[f"{s}|dev"] for s in SPLITS), PROJ
            ),
            proj_row(
                "test (all students x provider-test)", sum(corr[f"{s}|test"] for s in SPLITS), PROJ
            ),
        ],
        "C_B_primary_plus_provider_partition_stratification_and_training_sensitivity": [
            proj_row(
                "train primary (= B)",
                sum(len(v) for v in per.values()),
                OBS,
                nstu,
                union_items,
                union_prompts,
            ),
            proj_row(
                "train sensitivity variant (= A1 train)",
                tr.events,
                OBS,
                len(tr.students),
                len(tr.items),
                len(tr.prompts),
                note="evaluated on the SAME project-validation/test targets as B",
            ),
            proj_row("test stratum provider-train", corr["test|train"], OBS_AGG),
            proj_row("test stratum provider-dev", corr["test|dev"], OBS_AGG),
            proj_row("test stratum provider-test", corr["test|test"], OBS_AGG),
            proj_row("validation stratum provider-train", corr["validation|train"], OBS_AGG),
            proj_row("validation stratum provider-dev", corr["validation|dev"], OBS_AGG),
            proj_row("validation stratum provider-test", corr["validation|test"], OBS_AGG),
        ],
    }
    targets_b = (
        cb["validation"]["metadata_eligible_events"] + cb["test"]["metadata_eligible_events"]
    )
    targets_a1 = corr["validation|dev"] + corr["test|test"]
    return {
        "denominators": {
            "training_events_B": sum(len(v) for v in per.values()),
            "training_events_A": tr.events,
            "training_events_dropped_A": corr["train|dev"] + corr["train|test"],
            "training_students": nstu,
            "A1_validation_targets": corr["validation|dev"],
            "A1_test_targets": corr["test|test"],
            "A2_dev_targets": corr["train|dev"],
            "A2_test_targets": corr["train|test"],
            "A3_train_events": sum(corr[f"{s}|train"] for s in SPLITS),
            "A3_dev_events": sum(corr[f"{s}|dev"] for s in SPLITS),
            "A3_test_events": sum(corr[f"{s}|test"] for s in SPLITS),
            "B_validation_targets": cb["validation"]["metadata_eligible_events"],
            "B_test_targets": cb["test"]["metadata_eligible_events"],
            "evaluation_target_events_B": targets_b,
            "evaluation_target_events_A1": targets_a1,
            "evaluation_target_retention_A1_vs_B": share(targets_a1, targets_b),
            "test_target_retention_A1_vs_B": share(
                corr["test|test"], cb["test"]["metadata_eligible_events"]
            ),
            "training_event_retention_A_vs_B": share(tr.events, sum(len(v) for v in per.values())),
            "training_item_retention_A_vs_B": share(len(tr.items), union_items),
            "training_prompt_retention_A_vs_B": share(len(tr.prompts), union_prompts),
        },
        "per_student_share_of_events_in_provider_train (status OBSERVED, training students)": quantiles(
            frac
        ),
        "per_student_events_B": quantiles(n_b),
        "per_student_events_A": quantiles(n_a),
        "students_losing_at_least (share of own events dropped under A)": {
            f">={round(t * 100)}%": sum(1 for v in lost if v >= t - 1e-12) for t in LOSS_THRESHOLDS
        },
        "students_with_zero_provider_train_events": sum(1 for v in n_a if v == 0),
        "history_position_by_provider_partition (PROJECTED proxy for Policy A evaluation targets)": history_position(
            per
        ),
        "policies": policies,
    }


# ------------------------------------------------------------------------------------------------ annotation coverage
def coverage(
    inp: Inputs, per: dict[str, list[access.Event]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    prompt_parts: dict[str, set[str]] = defaultdict(set)
    for e in inp.events:
        prompt_parts[e.prompt_key].add(e.original_split)
    by_part = {
        p: {
            "prompts": sum(1 for parts in prompt_parts.values() if p in parts),
            "prompts_with_A1_annotation": sum(
                1 for k, parts in prompt_parts.items() if p in parts and k in inp.subjects
            ),
            "prompts_with_nonempty_A1_subject_set": sum(
                1 for k, parts in prompt_parts.items() if p in parts and inp.subjects.get(k)
            ),
        }
        for p in PARTS
    }
    missing = sorted(k for k in prompt_parts if k not in inp.subjects)
    # per subject, B (all provider partitions) vs A (provider-train only)
    sb: dict[str, dict[str, Any]] = {}
    for sid in inp.taxonomy_ids:
        sb[sid] = {
            "B": {"prompts": set(), "items": set(), "events": 0, "stu": Counter()},
            "A": {"prompts": set(), "items": set(), "events": 0, "stu": Counter()},
        }
    unknown: Counter[str] = Counter()
    for e in inp.events:
        for sid in inp.subjects.get(e.prompt_key, frozenset()):
            if sid not in sb:
                unknown[sid] += 1
                continue
            views = ("B", "A") if e.original_split == "train" else ("B",)
            for v in views:
                d = sb[sid][v]
                d["prompts"].add(e.prompt_key)
                d["items"].add(e.item)
                d["events"] += 1
                d["stu"][e.student_id] += 1
    if unknown:
        raise ValueError(f"A1 subjects outside the frozen taxonomy: {sorted(unknown)}")
    rows: list[dict[str, Any]] = []
    for sid in inp.taxonomy_ids:
        b, a = sb[sid]["B"], sb[sid]["A"]
        row: dict[str, Any] = {"subject_id": sid}
        for name, fb, fa in (
            ("prompts", len(b["prompts"]), len(a["prompts"])),
            ("items", len(b["items"]), len(a["items"])),
            ("events", b["events"], a["events"]),
            ("students_ge1", len(b["stu"]), len(a["stu"])),
            (
                "students_ge5",
                sum(1 for n in b["stu"].values() if n >= 5),
                sum(1 for n in a["stu"].values() if n >= 5),
            ),
            (
                "students_ge20",
                sum(1 for n in b["stu"].values() if n >= 20),
                sum(1 for n in a["stu"].values() if n >= 20),
            ),
        ):
            row[f"{name}_B"] = fb
            row[f"{name}_A"] = fa
            row[f"{name}_lost"] = fb - fa
            row[f"{name}_lost_share"] = share(fb - fa, fb)
        rows.append(row)
    summary = {
        "A1_prompts_by_provider_partition": by_part,
        "training_prompts_without_A1_record": len(missing),
        "subjects": len(rows),
        "subjects_with_any_B_support": sum(1 for r in rows if r["events_B"] > 0),
        "subjects_losing_all_support_under_A": [
            r["subject_id"] for r in rows if r["events_B"] > 0 and r["events_A"] == 0
        ],
        "subjects_losing_ge_25pct_events_under_A": [
            r["subject_id"] for r in rows if r["events_B"] and (r["events_lost_share"] or 0) >= 0.25
        ],
        "subjects_losing_ge_10pct_prompts_under_A": [
            r["subject_id"]
            for r in rows
            if r["prompts_B"] and (r["prompts_lost_share"] or 0) >= 0.10
        ],
        "max_event_loss_share": max((r["events_lost_share"] or 0.0) for r in rows),
        "max_prompt_loss_share": max((r["prompts_lost_share"] or 0.0) for r in rows),
        "max_students_ge5_loss_share": max((r["students_ge5_lost_share"] or 0.0) for r in rows),
        "note": "exposures (source-only presence of a subject in the prompt), never outcomes",
    }
    return rows, summary


# ------------------------------------------------------------------------------------------------ static evidence
CONTRACT_CLAUSES: list[dict[str, str]] = [
    {
        "id": "G1-9.1-splits",
        "source": "Notion G1 section 9.1 (scratchpad copy notion_c064.md L286)",
        "quote": "Preservar split-v1 congelado por estudante e proveniência do split original; sem resplit, sem "
        "mover alunos, sem usar labels de avaliação na seleção",
    },
    {
        "id": "G1-9.1-models",
        "source": "Notion G1 section 9.1 (L291)",
        "quote": "P central; KT V1 condicional; LLM comparativa planejada; benchmark usa mesmos exemplos/splits/"
        "snapshots para braços ativos",
    },
    {
        "id": "G1-9.3-outcomes",
        "source": "Notion G1 section 9.3 (L309)",
        "quote": "outcomes de treino em artefato separado com chave event_id, sem outcomes de avaliação nos índices, "
        "logs ou ZIP; não abrir/derivar/validar valores de validação/teste nesta etapa, inclusive se compartilharem "
        "arquivo com treino: parser deve selecionar por metadados antes de acessar/interpretar labels. Não "
        "reclassificar como treino alunos de partições reservadas do provedor. Se conflito entre partições ou labels "
        "de treino indisponíveis, reportar bloqueio em vez de mover alunos ou preencher;",
    },
    {
        "id": "G1-9.3-overlap",
        "source": "Notion G1 section 9.3 (L314)",
        "quote": "reportar união e interseções de itens/prompts entre splits (repetição de questão não implica "
        "automaticamente vazamento em teste por aluno; nenhuma informação de outcome cruzará splits). Metadados "
        "elegíveis nos splits reservados não equivalem a outcomes verificados. Nenhum limiar de cobertura de "
        "histórico/subject decidido pelo teste.",
    },
    {
        "id": "G1-9.4",
        "source": "Notion G1 section 9.4 (L318)",
        "quote": "Gerar manifesto imutável/versionado (g1-selection-v1) com ... política de outcome/holdout ... Não "
        "marcar G1 executado se houver discrepância material sem resolução, leakage ou falha de integridade.",
    },
    {
        "id": "G1-10.3-result",
        "source": "Notion G1 results section 10.3 (L363)",
        "quote": "A partição do provedor não coincide com o split congelado (ADR-0014): 114.688 eventos de estudantes "
        "de treino vêm dos arquivos dev/test do provedor e são eventos de treino do desenho congelado; original_split "
        'os distingue (filtrar original_split == "train" deixa 420.950). Interpretação a confirmar pelo '
        "pesquisador; nada foi movido.",
    },
    {
        "id": "G2-11.1-researcher",
        "source": "Notion G2 section 11.1 (L386-388), researcher decision, outside the immutable G1 artefacts",
        "quote": "O split de estudantes do BuildArticle (split-v1) é o protocolo experimental vigente. As partições "
        "originais do provedor representam outro desenho experimental. Os 535.638 eventos dos estudantes de treino "
        "(incluindo os 114.688 vindos dos arquivos dev/test do provedor) são preservados; nenhum aluno foi movido e o "
        "manifesto G1 (fingerprint 5942a942…) não foi alterado. Não se alega comparabilidade direta com o benchmark da "
        "competição SLAM.",
    },
    {
        "id": "Scale-15.2",
        "source": "Notion scale specification section 15.2 (L607)",
        "quote": "A1 inclui prompts compartilhados com outras partições apenas pela presença em treino; não acessar "
        "outcomes de qualquer split nesta etapa.",
    },
    {
        "id": "G5-20.1",
        "source": "Notion G5 results section 20.1 (L778)",
        "quote": "Discrepância G1 confirmada: 114.688 eventos de treino (21,4%) vêm de dev/test do provedor (dev 58.134, "
        "test 56.554; train 420.950); todos os 1.815 alunos têm cauda dev/test, sempre cronológica. ADR-0014 "
        "(partições seguem o aluno) diverge do contrato G1 (não reclassificar partições reservadas). Split "
        "inalterado; treino supervisionado BLOCKED até decisão do pesquisador.",
    },
    {
        "id": "G52R-20C.2",
        "source": "Notion G5.2-R section 20C.2 (L913)",
        "quote": "(B) particionamento por aluno com trajetória integral, somente se permitido pelo protocolo do "
        "provedor e aprovado como benchmark distinto, sem alegar comparabilidade com o benchmark original.",
    },
    {
        "id": "ADR-0014-D1",
        "source": "docs/adr/ADR-0014-student-split-algorithm-and-freeze-policy.md L17-21",
        "quote": "All rows of one group go to ONE split ... All official partitions of a student follow the student; "
        "the official partition stays event metadata.",
    },
    {
        "id": "ADR-0014-context",
        "source": "docs/adr/ADR-0014 L7-11, L54-55",
        "quote": "Spec 6 and 11.2 fix a 70/20/10 split BY STUDENT ... and say that the official SLAM challenge split is "
        "temporal and not equivalent to ours ... the official train/dev/test files are chronological slices of the "
        "SAME users. [Rejected alternative:] Using the official SLAM partitions as the split: temporal slices of the "
        "same users, not student-disjoint; rejected (spec 11.2).",
    },
    {
        "id": "splits.md-1",
        "source": "docs/splits.md L12-14",
        "quote": "Unit = student ... All of a student's official partitions (SLAM train/dev/test) and all of his or "
        "her exercises travel together; chronology inside a student is untouched.",
    },
    {
        "id": "splits.md-7",
        "source": "docs/splits.md L161-163",
        "quote": "The official SLAM train/dev/test files are temporal slices of the same users: the official test "
        "partition is NOT a held-out test for students of our train split. Any comparison with published SLAM "
        "results needs the official protocol, not this split.",
    },
    {
        "id": "SC-15",
        "source": "docs/spec-conflicts.md L250-253",
        "quote": "Real data: official train/dev/test are temporal slices of the SAME students (en_es: 2,592 of 2,593 "
        "users appear in all three). Consequence: the official dev/test files are NOT held-out students. The project "
        "assembles each student from the available partitions, keeps the official partition as metadata, and the "
        "split is by student (ADR-0014).",
    },
    {
        "id": "G1-manifest-known_limitations[6]",
        "source": "data/manifests/c064_g1_selection_manifest.json known_limitations",
        "quote": "the frozen split is student-level and is NOT the provider partition: events of frozen-train "
        "students from provider dev/test files are training events by the frozen design (ADR-0014)",
    },
    {
        "id": "G1-manifest-label_sources",
        "source": "data/manifests/c064_g1_selection_manifest.json outcome_contract.label_sources",
        "quote": "provider_dev_test_key_file: second column of the .key line (frozen-train students only); "
        "provider_train_file: 7th column of the token line (frozen-train students only)",
    },
    {
        "id": "split-v1.json-official",
        "source": "data/manifests/split-v1.json official_slam_split",
        "quote": "the official test partition is not a held-out test for students of this project's train split, and "
        "the official partition stays only as per-event metadata.",
    },
    {
        "id": "SLAM-README",
        "source": "datasets/README.md L23",
        "quote": "Note that we use `test` interchangeably for the dev and test sets because both are test sets.",
    },
    {
        "id": "SLAM-CHANGELOG",
        "source": "datasets/CHANGELOG.md L33-41",
        "quote": "3.0: Adds TEST set keys (answers) and citation details. 2.0: Adds blind TEST set data. 1.0: Initial "
        "TRAIN and DEV sets for SLAM Shared Task",
    },
    {
        "id": "SLAM-LICENSE",
        "source": "datasets/LICENSE.md L5",
        "quote": "This work is released under the Creative Commons Attribution-NonCommercial 4.0 International License "
        "(CC BY-NC 4.0).",
    },
]

QUESTIONS: list[dict[str, str]] = [
    {
        "q": "Are provider partitions chronological segments of the same trajectories?",
        "answer": "YES. Training students: verified here on eligible-event metadata (temporal_ordering.json: 0 days "
        "decreases, 0 overlaps at any boundary; ties at boundaries counted). All en_es users: documented by Gate A "
        "(docs/data-sources.md L167-175; ADR-0011 L9-11). Every training student has provider-train events and a "
        "dev and/or test tail: 1,805 have eligible events in all three partitions, 9 have no eligible dev event and "
        "1 has no eligible test event (partition_intersections.json; eligible = reverse_translate/reverse_tap, so "
        "raw presence incl. listen blocks can differ).",
    },
    {
        "q": "Are they mandatory holdouts for THIS project?",
        "answer": "NO, except for a claim of comparability with the SLAM 2018 shared task. The licence (CC BY-NC 4.0) "
        "carries no partition-use condition; the README calls dev and test 'test sets' of the shared task; the test "
        "keys are public since release 3.0. The research spec (sections 6 and 11.2, via ADR-0014 and splits.md) fixes "
        "a student-level split and states that the official split is temporal and not equivalent. The provider "
        "holdouts are therefore protocol-defining only for the shared-task benchmark, which the researcher already "
        "declined to claim (section 11.1).",
    },
    {
        "q": "Are project student partitions mutually exclusive?",
        "answer": "YES. split-v1 validator (student and group level), G1 cross_split_overlap: 0 shared students in "
        "every pair, 0 students in more than one split. Content (items/prompts) is shared across splits by design "
        "(student-disjoint, not exercise-disjoint).",
    },
    {
        "q": "Have provider dev/test events of project-train students been processed, annotated or had outcomes "
        "decoded?",
        "answer": "YES on all three counts. Processed: they are 114,688 of the 535,638 G1 training events. Annotated: "
        "their prompts are in A1 (A1 = all 5,098 prompts of training students; the prompts that occur ONLY in the "
        "tails are counted in partition_intersections.json). Outcomes decoded: G1 decoded Y_error from the provider "
        ".key files for frozen-train students (src/buildarticle/data/c064/g1/stream.py L302-320; manifest "
        "label_sources). Earlier, M1 decoded y_exercise for EVERY student and partition (docs/slam-processing.md L56, "
        "L73; data/interim/slam/exercises, data/processed/slam/events).",
    },
    {
        "q": "Did any data-dependent decision use held-out information?",
        "answer": "No modelling or selection decision is documented as using held-out OUTCOMES. Outcome aggregates "
        "were computed descriptively: Gate A Y=1 rates by provider partition over all users (data-sources.md "
        "L133-143), the M1 label-bias audit by provider partition (slam-processing.md L196-236), the M1 per-project-"
        "split outcome rate after the freeze (splits.md L214-216; split-coverage.md section 6), SC-17 drift note. The "
        "split algorithm cannot see outcomes (ADR-0014 decision 3). The only model fits (C0.5 smoke tests) used "
        "project-train x provider-train windows of 10 students, in-sample, weights discarded. Data-dependent "
        "decisions that DID use provider dev/test METADATA of training students: A1 annotation scope (section 15.2) "
        "and G5 exposure/longitudinal statistics and the proposed scenario thresholds (computed on all 535,638 "
        "events). G0/G1 direction and selection used per-split metadata counts of all students (allowed by the G0 "
        "contract). None used project validation/test outcomes.",
    },
    {
        "q": "Which experimental claims are compatible with the lineage?",
        "answer": "Compatible: (1) prequential, student-disjoint generalisation to unseen learners of the same course "
        "over complete trajectories (Policy B), with P, KT and LLM on identical snapshots; (2) descriptive "
        "sensitivity of results to the provider segment (Policy C strata). NOT compatible: comparability with SLAM "
        "2018 shared-task numbers; any claim that provider dev/test outcomes were never decoded by the project "
        "(M1 decoded all of them; G1 decoded the training students' tails); out-of-time generalisation for the SAME "
        "training students as a blind test (A2), because those tails were decoded and partly summarised. A claim "
        "that 'no model was trained or tuned on project validation/test students' outcomes' remains valid.",
    },
]

EXPOSURE_PATHWAYS: list[dict[str, Any]] = [
    {
        "id": "E1",
        "stage": "M1 parser and assembly",
        "what": "y_exercise decoded for ALL students of all tracks and ALL provider partitions (dev/test from .key) "
        "and stored row-level",
        "cells": "all project splits x all provider partitions",
        "kind": "row-level outcome decoding (stored on disk, unsealed)",
        "evidence": [
            "docs/slam-processing.md L56-58, L73, L113",
            "data/interim/slam/exercises/{en_es,es_en,fr_en}.jsonl.gz (exists)",
            "data/processed/slam/events/{en_es,es_en,fr_en}.jsonl.gz (exists)",
        ],
        "decision_impact": "none documented; it is a standing access risk for held-out students",
    },
    {
        "id": "E2",
        "stage": "Gate A source profile",
        "what": "Y=1 exercise rate per track x provider partition over all users (pre-split)",
        "cells": "pooled over project splits; per provider partition",
        "kind": "aggregate outcome statistic",
        "evidence": ["docs/data-sources.md L133-143"],
        "decision_impact": "descriptive",
    },
    {
        "id": "E3",
        "stage": "M1 label-bias audit and SC-17",
        "what": "length-band error rates per provider partition; temporal drift train->dev->test (en_es 27.8/32.2/33.4%)",
        "cells": "pooled over project splits; per provider partition",
        "kind": "aggregate outcome statistic",
        "evidence": [
            "docs/slam-processing.md L196-236, L307-308",
            "data/reports/slam-label-bias.md",
            "docs/spec-conflicts.md L260-263 (SC-17)",
        ],
        "decision_impact": "recorded as an M2/M3 calibration risk; explicitly 'not a reason to alter the split'",
    },
    {
        "id": "E4",
        "stage": "M1 split coverage report (after freeze)",
        "what": "outcome rate Y=1 per PROJECT split (train/validation/test) and track",
        "cells": "project train, validation, test (all provider partitions pooled)",
        "kind": "aggregate outcome statistic on held-out project students",
        "evidence": [
            "docs/splits.md L144-145, L214-216",
            "data/reports/split-coverage.md L144 (section 6)",
        ],
        "decision_impact": "descriptive; ADR-0014 decision 7 forbids feedback into the split",
    },
    {
        "id": "E5",
        "stage": "C0.5 micro-pilot smoke tests",
        "what": "P (logistic features) and Transformer KT fitted in-sample on 10 project-train students' provider-"
        "train windows; pi_train prior from project-train students' provider-train outcomes; weights discarded",
        "cells": "project train x provider train only",
        "kind": "model fit (integration smoke test, not an experiment)",
        "evidence": [
            "src/buildarticle/data/micro_pilot_sample.py L15-18, L96-101",
            "src/buildarticle/data/micro_pilot_ml.py L72-116, L200-216",
            "docs/m1_1_c0_5_implementation.md L7, L31-33",
        ],
        "decision_impact": "none on C0.6.4; it is the only model fit in the repository (grep: torch/sklearn only here)",
    },
    {
        "id": "E6",
        "stage": "C0.6.4 G0 census",
        "what": "label character well-formedness checked for project-train students; structural presence only for "
        "held-out; no value aggregated",
        "cells": "project train (well-formedness); held-out (structure only)",
        "kind": "label access without aggregation",
        "evidence": ["src/buildarticle/data/c064/slam_census.py L8-10"],
        "decision_impact": "direction selection used metadata counts of all splits (allowed by G0 contract)",
    },
    {
        "id": "E7",
        "stage": "C0.6.4 G1 materialisation",
        "what": "Y_error decoded for frozen-train students from the provider train file AND the provider dev/test .key "
        "files (535,638 supervised examples); pooled train outcome summary written",
        "cells": "project train x provider train/dev/test",
        "kind": "row-level outcome decoding (slam_train_outcomes) + one pooled aggregate",
        "evidence": [
            "src/buildarticle/data/c064/g1/stream.py L276, L302-326",
            "src/buildarticle/data/c064/g1/evidence.py L68-74 (train_outcome_summary, scope frozen_train_students_only)",
            "data/manifests/c064_g1_selection_manifest.json outcome_contract.label_sources",
            "Notion section 10.1 L351 (138,898 errors, 25.9%)",
        ],
        "decision_impact": "none (no model, no threshold)",
    },
    {
        "id": "E8",
        "stage": "Scale A1/A2 annotation, G4, G5.1-R, G5.1-R.1",
        "what": "source-only subject labels for all 5,098 training-student prompts (incl. prompts seen only in provider "
        "dev/test tails) and all 5,000 STAPLE prompts of all STAPLE partitions",
        "cells": "project train x all provider partitions (content only)",
        "kind": "source-only annotation (no outcome)",
        "evidence": [
            "Notion section 15.2 L604, L607",
            "data/processed/m1_1_c064_scale/production/production_store.sqlite",
        ],
        "decision_impact": "annotation scope; no outcome involved",
    },
    {
        "id": "E9",
        "stage": "G5 analyses",
        "what": "coverage, longitudinal support, concentration and proposed scenario thresholds computed on all "
        "535,638 training events; a sensitivity view on original_split == 'train' reported alongside",
        "cells": "project train x all provider partitions (exposures only)",
        "kind": "data-dependent proposal on metadata of training students",
        "evidence": [
            "src/buildarticle/data/c064/g5/baseline.py L107-158",
            "Notion section 20.1 L778, 20.5",
        ],
        "decision_impact": "scenario B thresholds are PROPOSED_NOT_FROZEN; they depend on the partition decision",
    },
    {
        "id": "E10",
        "stage": "G1 content overlap",
        "what": "items and prompts shared across project splits (3,971 prompts in more than one split)",
        "cells": "content across project splits",
        "kind": "expected content repetition, not outcome leakage",
        "evidence": [
            "data/manifests/c064_g1_selection_manifest.json cross_split_overlap",
            "Notion section 9.3 L314",
        ],
        "decision_impact": "student-disjoint (not exercise-disjoint) evaluation by design",
    },
]

CHECKS_REQUIRING_AUTHORIZATION: list[dict[str, str]] = [
    {
        "check": "students / items / prompts per (project validation|test x provider partition) cell",
        "why": "only event counts per cell are in the G1 manifest; needs row-level held-out metadata",
    },
    {
        "check": "temporal ordering (days at boundaries) re-verified for validation/test students",
        "why": "documented for all users by Gate A only; re-verification needs row-level held-out metadata",
    },
    {
        "check": "per-student retention and history-position distribution of validation/test students under Policy A",
        "why": "row-level held-out metadata; the training-student distribution is reported as a PROJECTED proxy",
    },
    {
        "check": "exact number of the 300 held-out-exclusive prompts that occur in provider-train segments of "
        "held-out students (annotation cost of the pure provider benchmark A3)",
        "why": "row-level held-out metadata; annotating them is population B (DEFERRED)",
    },
    {
        "check": "which project split holds the en_es user without a raw provider dev partition",
        "why": "9 training students have no ELIGIBLE dev event, but raw-block presence (incl. listen) is not in the "
        "allowlist; resolving it needs raw-file metadata or held-out metadata",
    },
    {
        "check": "any outcome-based diagnostic (label drift per cell, base rates for Policy A vs B)",
        "why": "outcome values are out of scope for G5.2-R",
    },
]


# ------------------------------------------------------------------------------------------------ markdown
def md_table(rows: list[dict[str, Any]], cols: list[str]) -> str:
    def fmt(v: Any) -> str:
        if v is None:
            return "n/a"
        if isinstance(v, float):
            return f"{v:.4f}".rstrip("0").rstrip(".")
        if isinstance(v, int):
            return f"{v:,}"
        return str(v).replace("|", "/")

    head = "| " + " | ".join(cols) + " |\n| " + " | ".join("---" for _ in cols) + " |\n"
    return head + "".join("| " + " | ".join(fmt(r.get(k)) for k in cols) + " |\n" for r in rows)


def package(
    cont: list[dict[str, Any]],
    inter: dict[str, Any],
    temp: dict[str, Any],
    ret: dict[str, Any],
    cov_rows: list[dict[str, Any]],
    cov: dict[str, Any],
) -> str:
    d = ret["denominators"]
    hp = ret[
        "history_position_by_provider_partition (PROJECTED proxy for Policy A evaluation targets)"
    ]
    frac = ret["per_student_share_of_events_in_provider_train (status OBSERVED, training students)"]
    worst = sorted(
        (r for r in cov_rows if r["events_B"]),
        key=lambda r: (-(r["events_lost_share"] or 0), r["subject_id"]),
    )[:10]
    s = inter["students"]["regions_entities"]
    it, pr = inter["canonical_items"], inter["unique_prompts"]
    bd = temp["boundary_days"]
    out = [
        "# G5.2-R phase 1: provider partition vs project split, decision package",
        "",
        "Agent B, read-only. Sources: training-student event metadata (allowlist), A1 source-only subject sets, G1 "
        "manifest aggregates for held-out students, docs and code. No outcome, label, .key, raw SLAM file, prompt "
        "text or held-out row was opened. Status labels: OBSERVED (row-level, training students), "
        "OBSERVED_G1_MANIFEST_AGGREGATE, PROJECTED, NOT_AVAILABLE.",
        "",
        "## 1. The contradiction",
        "",
        '* G1 section 9.3: "Não reclassificar como treino alunos de partições reservadas do provedor. Se conflito '
        'entre partições ... reportar bloqueio em vez de mover alunos".',
        '* ADR-0014 decision 1: "All official partitions of a student follow the student; the official partition '
        'stays event metadata." G1 manifest known_limitations: provider dev/test events of frozen-train students '
        '"are training events by the frozen design (ADR-0014)".',
        "* G5 section 20.1 read 9.3 at the EVENT level and blocked supervised training.",
        "",
        "Diagnosis: a contradiction of INTERPRETATION, not of text or implementation. The 9.3 clause speaks of "
        'students ("alunos de partições reservadas"). In SLAM en_es there are no provider-reserved students: the '
        "provider partitions are time slices of the same users and every training student has provider-train "
        "events (table 2), so the student-level reading is satisfied by split-v1. The same paragraph uses the "
        'PROJECT vocabulary ("valores de validação/teste ... inclusive se compartilharem arquivo com treino"), '
        "which only makes sense for project splits (the provider train file holds inline labels of project "
        "validation/test students). Section 9.1 asks to preserve split-v1, which by ADR-0014 includes all provider "
        "partitions of each student. The implementation (G1) followed ADR-0014 and disclosed it; the researcher's "
        "section 11.1 already declared split-v1 the effective protocol, keeping the 114,688 events, but the G1 "
        "contract text and ADR-0014 were never amended, so G5 re-opened the question.",
        "",
        "## 2. Contingency (provider x project)",
        "",
        md_table(
            cont,
            [
                "project_split",
                "provider_partition",
                "events",
                "students",
                "canonical_items",
                "unique_prompts",
                "status",
            ],
        ),
        "Training students by provider-partition presence: "
        + ", ".join(f"{k}: {v:,}" for k, v in s.items())
        + f". Items absent from provider train (only in tails): {it['entities_absent_from_provider_train']:,} "
        f"({it['events_of_entities_absent_from_provider_train']:,} events); prompts absent from provider train: "
        f"{pr['entities_absent_from_provider_train']:,} ({pr['events_of_entities_absent_from_provider_train']:,} "
        f"events), all annotated in A1: {pr['annotated_A1_prompts_absent_from_provider_train']:,}.",
        "",
        "## 3. Temporal ordering (training students)",
        "",
        f"* days decreases along the provider order: {temp['days_decreases_along_order']} "
        f"({temp['students_with_days_decrease_along_order']} students).",
        f"* train->dev boundary: {bd['train->dev']}; dev->test: {bd['dev->test']}.",
        f"* first tail event on the same day as the last provider-train event: "
        f"{temp['students_whose_first_tail_event_shares_days_with_last_train_event']} students.",
        f"* tail length after the last provider-train event (days): median "
        f"{temp['tail_length_days_after_last_provider_train_event'].get('p50')}, p90 "
        f"{temp['tail_length_days_after_last_provider_train_event'].get('p90')}.",
        "* Order monotonicity across partitions is by construction (G1 original_event_order); days is the "
        "independent evidence.",
        "",
        "## 4. Retention under Policy A (training students, OBSERVED)",
        "",
        f"* training events kept: {d['training_event_retention_A_vs_B']}; items: "
        f"{d['training_item_retention_A_vs_B']}; prompts: {d['training_prompt_retention_A_vs_B']}.",
        f"* per-student share kept: min {frac['p00']}, p05 {frac['p05']}, median {frac['p50']}, p95 {frac['p95']}, "
        f"max {frac['p100']}.",
        "* students losing at least X% of their events: "
        + ", ".join(
            f"{k}: {v:,}"
            for k, v in ret[
                "students_losing_at_least (share of own events dropped under A)"
            ].items()
        )
        + ".",
        f"* evaluation targets kept by A1 (validation x dev + test x test) vs B: {d['evaluation_target_events_A1']:,} "
        f"of {d['evaluation_target_events_B']:,} ({d['evaluation_target_retention_A1_vs_B']}); test only: "
        f"{d['test_target_retention_A1_vs_B']}.",
        f"* PROJECTED history-position shift: median prior history of provider-train events {hp['train'].get('p50')}, "
        f"of provider-test events {hp['test'].get('p50')}; share of provider-test events whose prior history exceeds "
        f"the p95 of provider-train events: {hp['provider_test_events_with_history_above_provider_train_p95']}; "
        f"provider-test events with fewer than 10 prior events: {hp['provider_test_events_with_history_lt_10']} "
        "(cold start is not evaluable under A1).",
        "",
        "## 5. Subject coverage lost under Policy A (source-only exposures)",
        "",
        f"Max event loss {cov['max_event_loss_share']}, max prompt loss {cov['max_prompt_loss_share']}, max loss of "
        f"students with >=5 exposures {cov['max_students_ge5_loss_share']}. Subjects losing all support: "
        f"{cov['subjects_losing_all_support_under_A'] or 'none'}. The losses are not uniform: subjects introduced "
        "late in the course (tense/aspect, modality, negative polarity) sit disproportionately in the provider dev/"
        "test tails, so Policy A removes curriculum-late content, not a random sample (overall event loss is "
        f"{1 - (d['training_event_retention_A_vs_B'] or 0):.1%}). Ten largest relative event losses:",
        "",
        md_table(
            worst,
            [
                "subject_id",
                "events_B",
                "events_A",
                "events_lost_share",
                "prompts_B",
                "prompts_A",
                "prompts_lost_share",
                "students_ge5_B",
                "students_ge5_A",
            ],
        ),
        "Full table: subject_coverage_loss_policy_a.csv.",
        "",
        "## 6. Policy comparison",
        "",
        "| criterion | A1 strict provider + student-disjoint temporal eval | A2 within-student temporal | "
        "A3 pure provider benchmark | B split-v1 full trajectory | C = B + provider strata + A-train sensitivity |",
        "| --- | --- | --- | --- | --- | --- |",
        f"| training events (status) | {d['training_events_A']:,} OBS | {d['training_events_A']:,} OBS "
        f"| {d['A3_train_events']:,} PROJ | {d['training_events_B']:,} OBS | {d['training_events_B']:,} OBS "
        f"(+ {d['training_events_A']:,} sensitivity) |",
        f"| evaluation targets | val {d['A1_validation_targets']:,} + test {d['A1_test_targets']:,} (AGG) | "
        f"{d['A2_dev_targets']:,} + {d['A2_test_targets']:,} OBS | {d['A3_dev_events']:,} + {d['A3_test_events']:,} "
        f"PROJ | val {d['B_validation_targets']:,} + test {d['B_test_targets']:,} (AGG) | as B, reported by provider "
        "stratum |",
        "| student isolation | yes | NO | NO (val/test students' provider-train becomes training) | yes | yes |",
        "| temporal evaluation | late tail only (no cold start) | late tail only | late tail only | full "
        "prequential trajectory incl. cold start | full + tail stratum |",
        "| contamination risk | tails of train students unused but decoded; none on targets | targets decoded in G1 "
        "and summarised in M1 | held-out prompts unannotated, val/test students trained on | none on targets beyond "
        "M1 descriptive rates | as B |",
        "| provider-benchmark compatibility | partial (same target slices, different training set) | partial "
        "(subset of users) | closest, still not identical (eligible formats only, Y_error not token-level) | none "
        "(declared) | none (declared), tail stratum descriptive |",
        "| P/KT/LLM comparison | possible, small test set | possible but leaky | needs population B | possible, "
        "identical snapshots | possible |",
        "| migration | new split version / filter, G5 recompute, A1 unchanged | new protocol | new split + B "
        "annotation | contract text + ADR amendment only | as B + one extra training run per arm |",
        "| remaining authorisations | researcher; held-out metadata for exact cells | researcher | population B, "
        "held-out metadata | researcher approval of ADR-0022 | as B |",
        "",
        "## 7. Recommendation",
        "",
        "Adopt C, i.e. B as the sole primary protocol (split-v1 unchanged, all 535,638 training events), with the "
        "provider partition retained as event metadata used for (i) stratified reporting of validation/test "
        "metrics and (ii) one pre-registered training-sensitivity run per active arm restricted to provider-train "
        "events and evaluated on the same B targets. Amend G1 section 9.3 and ADR-0014 through ADR-0022 (draft: "
        "ADR-0022-DRAFT.md), lift the G5 BLOCKED flag on approval, and keep all claims of SLAM shared-task "
        "comparability out of scope. Reject A3 (breaks isolation, needs population B). Do not adopt A1 as primary: "
        f"it keeps {d['training_event_retention_A_vs_B']:.1%} of training events but discards "
        f"{1 - (d['evaluation_target_retention_A1_vs_B'] or 0):.1%} of evaluation targets and every cold-start "
        "target, removes curriculum-late subject exposure, contradicts the prequential design, and gains no "
        "blindness (the tails were decoded in M1 and G1). Reject A2 as a test protocol (not student-disjoint; "
        "targets already decoded).",
        "",
        "## 8. Answers to the six questions",
        "",
        "".join(f"* **{x['q']}** {x['answer']}\n" for x in QUESTIONS),
        "## 9. Exposure and contamination lineage",
        "",
        md_table(
            [
                {
                    "id": p["id"],
                    "stage": p["stage"],
                    "cells": p["cells"],
                    "kind": p["kind"],
                    "evidence": "; ".join(p["evidence"]),
                }
                for p in EXPOSURE_PATHWAYS
            ],
            ["id", "stage", "cells", "kind", "evidence"],
        ),
        "## 10. Checks not run (need authorisation)",
        "",
        "".join(f"* {x['check']}: {x['why']}.\n" for x in CHECKS_REQUIRING_AUTHORIZATION),
    ]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ main
def run() -> dict[str, Any]:
    inp = load_inputs()
    cont, cells = contingency(inp)
    inter = intersections(inp)
    temp, per = temporal(inp)
    ret = retention(inp, per, cells)
    cov_rows, cov = coverage(inp, per)
    common = {
        "schema": "c064-g52r-phase1-v1",
        "agent": "B",
        "head_commit": git_head(),
        "taxonomy_sha256": inp.taxonomy_sha256,
        "g1_manifest_semantic_fingerprint": inp.g1.get("semantic_fingerprint"),
        "split_v1_csv_sha256": inp.split_v1.get("csv_sha256"),
    }
    reconc = {
        **common,
        "clauses": CONTRACT_CLAUSES,
        "contradiction": {
            "type": "interpretation (event-level vs student-level reading of G1 section 9.3); not textual within one "
            "document, not an implementation defect",
            "student_level_reading": "no student is reserved by the provider in SLAM en_es (all training students "
            "have provider-train events), so split-v1 satisfies the clause",
            "event_level_reading": "provider dev/test events are 'reserved'; under it the 114,688 tail events of "
            "training students must not be training events, contradicting ADR-0014 decision 1 and G1 section 9.1 "
            "(preserve split-v1)",
            "textual_evidence_for_student_level": [
                "9.3 says 'alunos' and 'mover alunos', not events",
                "9.3 uses project vocabulary 'validação/teste ... inclusive se compartilharem arquivo com treino' "
                "(only coherent for project splits)",
                "9.1 asks to preserve split-v1 frozen by student",
                "11.1 (researcher) keeps the 535,638 events incl. 114,688 as the effective protocol",
                "15.2 scale spec includes all prompts of training students regardless of provider partition",
            ],
            "status": "unresolved formally: 11.1 is outside the immutable G1 artefacts; ADR-0014 and 9.3 not amended",
        },
        "questions": QUESTIONS,
        "verified_numbers": {
            "training_events_by_provider_partition": {p: cells[p].events for p in PARTS},
            "training_students_by_provider_partition": {p: len(cells[p].students) for p in PARTS},
            "students_presence_regions": inter["students"]["regions_entities"],
        },
    }
    SAN.mkdir(parents=True, exist_ok=True)
    c.write_json(SAN / "partition_contract_reconciliation.json", reconc)
    c.write_csv(SAN / "partition_contingency.csv", cont)
    c.write_json(SAN / "partition_intersections.json", {**common, **inter})
    c.write_json(SAN / "temporal_ordering.json", {**common, **temp})
    c.write_json(
        SAN / "retention_by_policy.json", {**common, **ret, "annotation_coverage_summary": cov}
    )
    c.write_csv(SAN / "subject_coverage_loss_policy_a.csv", cov_rows)
    c.write_json(
        SAN / "exposure_pathways.json",
        {
            **common,
            "pathways": EXPOSURE_PATHWAYS,
            "checks_requiring_authorization": CHECKS_REQUIRING_AUTHORIZATION,
        },
    )
    c.write_text(
        SAN / "partition_decision_package.md", package(cont, inter, temp, ret, cov_rows, cov)
    )
    return {
        "contingency": cont,
        "intersections": inter,
        "temporal": temp,
        "retention": ret,
        "coverage": cov,
    }


def main() -> None:
    res = run()
    r = res["retention"]["denominators"]
    print("training events B / A:", r["training_events_B"], "/", r["training_events_A"])
    print("outputs:", SAN)


if __name__ == "__main__":
    main()
