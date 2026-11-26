"""G5.2-R Phase 3 (Agent D): recomputation of G5.2-G5.5 on the post-G5.1-R.1 annotations.

    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.recompute

What it does (spec section 8, tasks 1-3 of Agent D):

1. Re-runs the G5 statistical implementation (``g5.coverage``, ``g5.longitudinal``,
   ``g5.cooccurrence``, ``g5.semantic``, ``g5.policy.support_grid``) on the current production
   annotations (145 revisions) and the G1 training-student events, which are verified to be the
   training population of the approved partition protocol v1 (Policy B). Nothing is
   re-implemented: the G5 functions are called directly. The only G5 function with a write side
   effect that is called here is ``g5.semantic.run`` (it writes ``review_pairs.json`` and
   ``divergences.json`` to ``g5.common.RESTRICTED``); it runs inside :func:`redirect_g5_outputs`,
   which points ``g5.common.SANITIZED`` / ``RESTRICTED`` (and ``g5.analyze.S``) at phase-3
   directories and restores them afterwards. In addition, a process audit hook refuses every write
   (``open`` in a write mode, ``os.remove``/``rename``/``replace``/``mkdir``...) under the G5,
   G5.1-R, G5.1-R.1 and scale trees, the manifests, the reports and the other G5.2-R phases, and
   every file under ``data/processed/m1_1_c064_g5`` is hashed before and after the run.
2. Control reproduction: the same code is run on the pre-G5.1-R store snapshot (read-only) and its
   tables are compared byte-for-byte with the historical G5 tables. A byte-identical
   reproduction proves that code, inputs and population are unchanged, so every G5 -> G5.2-R delta
   is attributable to the 144 remediation revisions; :func:`before_after` attributes every
   changed cell (subject, pair or corpus aggregate) and reports anything else as UNEXPLAINED.
3. Reliability reconciliation (spec 8.5): original blinded G5 agreement, corrections, retrospective
   agreement (NOT independent), G5.1-R and G5.1-R.1 review evidence and residual uncertainty.

Outputs: ``data/processed/m1_1_c064_g52r/phase3/sanitized`` (subject IDs and counts only) and
``phase3/restricted`` (row-level: semantic pairs/divergences of the retrospective run, control
tables). No outcome, label, answer, reference, held-out row, population B, model or network.

Agent E API: :func:`evidence` returns an :class:`Evidence` whose fields include exactly the
arguments of ``g5.policy.run(d, ex, cov, summ, reliability, flags, attr)`` (see
:meth:`Evidence.policy_args`); run ``policy.run`` inside
``redirect_g5_outputs(phase5_sanitized, phase5_restricted)`` because it writes to
``g5.common.SANITIZED``. ``evidence(d)`` itself writes nothing persistent unless
``restricted_dir`` is given (``g5.semantic.run``'s two restricted files then go there; otherwise
to a temporary directory that is deleted).

Repair of the quarantined Agent-D draft (see ``phase3/sanitized/partial_draft_review.md``): the
whole computation now runs inside ``outcome_guard.outcome_audit()``; the 144-cell sensitivity grid
and its monotonicity check (``g5.policy.sensitivity``/``monotonicity``) are produced; the G5,
G5.1-R, G5.1-R.1 and scale trees are hashed before/after in full; a ``checkpoint.json`` is
written after each task.
"""

from __future__ import annotations

import contextlib
import csv
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from itertools import product
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access, analyze, dataset, policy, sampling, semantic
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g5 import cooccurrence as co
from buildarticle.data.c064.g5 import coverage as cv
from buildarticle.data.c064.g5 import longitudinal as lg
from buildarticle.data.c064.g5.dataset import Data
from buildarticle.data.c064.g51r import common as g51r
from buildarticle.data.c064.g52r import baseline as bl
from buildarticle.data.c064.g52r import common as c
from buildarticle.data.c064.g52r import partition as pt

PHASE3 = c.PHASE_DIRS["phase3"]
SAN = PHASE3 / "sanitized"
RES = PHASE3 / "restricted"
G5_SAN = c.G5_OUT / "sanitized"
G5_RESULTS = c.G5_OUT / "restricted/review_results.json"
G51R_OUT = c.ROOT / "data/processed/m1_1_c064_g51r"
G51R1_OUT = c.ROOT / "data/processed/m1_1_c064_g51r1"
G51R_SAN = G51R_OUT / "sanitized"
G51R1_SAN = G51R1_OUT / "sanitized"
CHECKPOINT = PHASE3 / "checkpoint.json"
# Trees hashed in full before and after the run (must be unchanged; SQLite -wal/-shm sidecars are
# reported separately because a read-only connection may touch the shared-memory index).
HASHED_TREES = {
    "g5": c.G5_OUT,
    "g51r": G51R_OUT,
    "g51r1": G51R1_OUT,
    "scale": g5c.SCALE_OUT,
}
SQLITE_SIDECARS = ("-wal", "-shm")
PRE_G51R_SNAPSHOT = g51r.SNAPSHOT
BASELINE = c.PHASE_DIRS["phase0"] / "sanitized/baseline_audit.json"
PNA = g51r.PNA
FIA = g51r.FIA
REMEDIATED = {"SLAM": FIA, "STAPLE": PNA}
EXPECTED_PHYSICAL = "c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303"
EXPECTED_PARTITION_FP = "82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d"
EXPECTED_BASELINE_FP_PREFIX = "52505f9d"
SCHEMA = "c064-g52r-phase3-v1"
NEFF_KIND = (
    "concentration index: inverse Simpson (sum n)^2 / sum n^2 over training students; NOT an "
    "inferential effective sample size"
)
RETRO_NATURE = (
    "RETROSPECTIVE: mechanical re-application of g5.semantic.RELIABILITY_RULE to the frozen G5 review vs the "
    "CURRENT production annotations; not an independent estimate; policy-level reassessment is phase 5"
)
PASSIVE = "clause_structure.passive_voice"
ATTRIBUTIVE = "noun_phrase.attributive_adjective"
SPECTRUM_LEVELS = ("SLAM_prompt", "SLAM_exercise", "STAPLE_prompt")

# Tables that G5 wrote and this phase regenerates under the same file name (canonical G5 names).
G5_TABLES = (
    "subject_coverage.csv",
    "distribution_summary.json",
    "student_subject_exposure_summary.csv",
    "temporal_support.csv",
    "exposure_concentration.csv",
    "horizon_exposure_support.csv",
    "longitudinal_meta.json",
    *(f"cooccurrence_{lvl}.csv" for lvl in co.LEVELS),
    "redundancy_flags.csv",
    "redundancy_threshold_sensitivity.csv",
    "incidence_spectrum.json",
    "multilabel_attribution_risk.csv",
    "cross_corpus_compatibility.csv",
    "cross_corpus_cooccurrence_comparison.json",
    "passive_voice_investigation.json",
    "semantic_pattern_exposure.csv",
    "subject_support_grid.csv",
    "sensitivity_analysis.csv",
    "subject_reliability.csv",
    "semantic_audit_aggregates.json",
    "semantic_audit_per_subject.csv",
)
# Semantic tables are written under a "retrospective" name: they compare the frozen G5 review with
# the CURRENT production side and are not an independent estimate.
RETROSPECTIVE_NAME = {
    "subject_reliability.csv": "subject_reliability_retrospective.csv",
    "semantic_audit_aggregates.json": "semantic_audit_aggregates_retrospective.json",
    "semantic_audit_per_subject.csv": "semantic_audit_per_subject_retrospective.csv",
}
# Tables compared cell by cell in before_after (the semantic audit is reconciled separately).
BEFORE_AFTER_TABLES = tuple(
    t
    for t in G5_TABLES
    if t not in ("semantic_audit_aggregates.json", "semantic_audit_per_subject.csv")
)
# Corpus-level aggregate tables whose non-subject cells may change with any revision of the corpus.
AGGREGATE_TABLES = (
    "distribution_summary.json",
    "incidence_spectrum.json",
    "redundancy_threshold_sensitivity.csv",
    "cross_corpus_cooccurrence_comparison.json",
    "semantic_pattern_exposure.csv",
)
ML_TOKENS = ("exclusive", "multilabel", "co_labels", "partner", "other_subjects", "risk")
SLAM_ONLY_TABLES = (
    "student_subject_exposure_summary.csv",
    "temporal_support.csv",
    "exposure_concentration.csv",
    "horizon_exposure_support.csv",
    "multilabel_attribution_risk.csv",
    "subject_support_grid.csv",
    "longitudinal_meta.json",
)
SENSITIVITY_KEY = (
    "min_students",
    "min_exposures_per_student",
    "min_active_days",
    "min_staple_exercises",
)


# ============================================================================== write guard
def protected_roots() -> tuple[str, ...]:
    roots = [
        c.G5_OUT,
        c.ROOT / "data/processed/m1_1_c064_g51r",
        c.ROOT / "data/processed/m1_1_c064_g51r1",
        g5c.SCALE_OUT,
        c.G1_OUT,
        c.ROOT / "data/manifests",
        c.ROOT / "data/reports",
        c.ROOT / "docs",
        *(p for k, p in c.PHASE_DIRS.items() if k != "phase3"),
    ]
    return tuple(str(p).replace("\\", "/").lower().rstrip("/") + "/" for p in roots)


_STATE: dict[str, Any] = {"hook": False, "armed": False, "opened": [], "blocked": [], "roots": ()}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _norm(target: Any) -> str | None:
    if isinstance(target, int):
        return None
    try:
        p = os.fsdecode(target)
    except TypeError:
        return None
    if p.startswith("file:"):
        p = p[len("file:") :].split("?", 1)[0]
    return os.path.abspath(p).replace("\\", "/")


def _is_write(event: str, args: tuple[Any, ...]) -> bool:
    if event in ("os.remove", "os.rename", "os.replace", "os.rmdir", "os.mkdir", "os.truncate",
                 "shutil.rmtree", "shutil.move", "shutil.copyfile"):  # fmt: skip
        return True
    if event != "open":
        return False
    mode = args[1] if len(args) > 1 else None
    flags = args[2] if len(args) > 2 else 0
    if isinstance(mode, str):
        return any(ch in mode for ch in "wax+")
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not _STATE["armed"] or not args:
        return
    if event not in ("open", "sqlite3.connect") and not event.startswith(("os.", "shutil.")):
        return
    targets = [args[0]]
    if event in ("os.rename", "os.replace", "shutil.move", "shutil.copyfile") and len(args) > 1:
        targets.append(args[1])
    data_root = str(c.ROOT / "data").replace("\\", "/").lower() + "/"
    for t in targets:
        p = _norm(t)
        if p is None:
            continue
        low = p.lower()
        if event in ("open", "sqlite3.connect") and low.startswith(data_root):
            rel = p[len(str(c.ROOT)) + 1 :]
            if rel not in _STATE["opened"]:
                _STATE["opened"].append(rel)
        if _is_write(event, args) and any(
            low.startswith(r) or low + "/" == r for r in _STATE["roots"]
        ):
            _STATE["blocked"].append(f"{event}:{p}")
            raise PermissionError(f"G5.2-R phase 3 may not write under a protected tree: {p}")


@contextlib.contextmanager
def write_guard() -> Iterator[dict[str, Any]]:
    """Arm the (process-wide, install-once) audit hook for the duration of the block."""
    if not _STATE["hook"]:
        sys.addaudithook(_hook)
        _STATE["hook"] = True
    _STATE["roots"] = protected_roots()
    _STATE["armed"] = True
    try:
        yield _STATE
    finally:
        _STATE["armed"] = False


@contextlib.contextmanager
def redirect_g5_outputs(sanitized: Path, restricted: Path) -> Iterator[dict[str, Any]]:
    """Point the G5 module-level output paths at ``sanitized`` / ``restricted``; always restore.

    Patches ``g5.common.SANITIZED``, ``g5.common.RESTRICTED`` and ``g5.analyze.S`` (the only
    module-level output paths read at call time by G5 functions). ``g5.semantic.ADJ_PATH`` is an
    input (the historical adjudication) and is deliberately left pointing at G5.
    """
    saved = (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)
    record: dict[str, Any] = {
        "redirected_to": {"sanitized": rel(sanitized), "restricted": rel(restricted)}
    }
    g5c.SANITIZED, g5c.RESTRICTED, analyze.S = sanitized, restricted, sanitized
    try:
        yield record
    finally:
        g5c.SANITIZED, g5c.RESTRICTED, analyze.S = saved
        record["restored"] = saved == (g5c.SANITIZED, g5c.RESTRICTED, analyze.S)
        if not record["restored"]:  # pragma: no cover - defensive
            raise RuntimeError("G5 output paths were not restored")


# ============================================================================== hashing helpers
def rel(p: Path) -> str:
    """Repository-relative POSIX path (``<outside-repo>/<name>`` for e.g. a temporary directory)."""
    try:
        return p.resolve().relative_to(c.ROOT.resolve()).as_posix()
    except ValueError:
        return f"<outside-repo>/{p.name}"


def fp(obj: Any) -> str:
    return c.sha256_text(c.canonical(obj))


def tree_hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {str(p.relative_to(root)).replace("\\", "/"): c.sha256_file(p)
            for p in sorted(root.rglob("*")) if p.is_file()}  # fmt: skip


def tree_diff(before: Mapping[str, str], after: Mapping[str, str]) -> dict[str, Any]:
    """Changed paths of one tree, SQLite ``-wal``/``-shm`` sidecars reported separately."""
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    side = [k for k in changed if k.endswith(SQLITE_SIDECARS)]
    core = [k for k in changed if k not in side]
    return {
        "files_before": len(before),
        "files_after": len(after),
        "fingerprint_before": fp(sorted(before.items())),
        "fingerprint_after": fp(sorted(after.items())),
        "changed_files": core,
        "changed_sqlite_sidecars_informational": side,
        "unchanged": not core,
    }


def checkpoint(done: str, **info: Any) -> None:
    """Append ``done`` to ``phase3/checkpoint.json`` (resume aid after an interruption)."""
    doc: dict[str, Any] = (
        c.read_json(CHECKPOINT) if CHECKPOINT.exists() else {"schema": SCHEMA, "tasks": {}}
    )
    doc["tasks"][done] = {"completed_at": c.utc_now(), **info}
    doc["updated_at"] = c.utc_now()
    g5c.write_json(CHECKPOINT, doc)


def physical(store: Path) -> dict[str, Any]:
    out: dict[str, Any] = {
        "path": rel(store),
        "sha256": c.sha256_file(store),
        "bytes": store.stat().st_size,
    }
    for suf in ("-wal", "-shm"):
        q = Path(str(store) + suf)
        out[f"{suf[1:]}_bytes"] = q.stat().st_size if q.exists() else None
    return out


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=c.ROOT, capture_output=True, text=True, check=False)
    return r.stdout.rstrip("\n") if r.returncode == 0 else f"<git error {r.returncode}>"


# ============================================================================== data loading
def load_annotations(store: Path) -> dict[str, access.Annotations]:
    with contextlib.closing(access.connect_ro(store)) as cx:
        cx.execute("PRAGMA query_only = ON")
        return {ph: access.effective_annotations(ph, cx) for ph in ("A1", "A2")}


def load_current() -> Data:
    """The G5 loader itself (``g5.dataset.load``): reads ``g5.common.STORE`` (= the production store)."""
    if g5c.STORE != c.STORE:
        raise RuntimeError("g5.common.STORE is not the G5.2-R production store")
    return dataset.load()


def with_store(base: Data, store: Path) -> Data:
    """Same taxonomy, events and bank as ``base``; annotations from another store (read-only)."""
    return replace(base, ann=load_annotations(store))


def store_logical(store: Path) -> dict[str, Any]:
    with contextlib.closing(access.connect_ro(store)) as cx:
        cx.execute("PRAGMA query_only = ON")
        lf = bl.logical_fingerprints(cx)
    return {k: lf[k] for k in ("A1", "A2", "record_revisions", "database_logical_fingerprint")}


def revision_scope(store: Path = c.STORE) -> dict[str, Any]:
    """Remediation revisions (G5.1-R + G5.1-R.1): added/removed subjects and co-labels per corpus.

    Prompt keys stay in memory (``keys``); the sanitized part has subject IDs and counts only.
    """
    with contextlib.closing(access.connect_ro(store)) as cx:
        cx.execute("PRAGMA query_only = ON")
        rows = cx.execute(
            "SELECT prompt_key, phase, original_subjects, corrected_subjects, reason FROM record_revisions"
        ).fetchall()
    by_prefix: Counter[str] = Counter()
    added: Counter[str] = Counter()
    removed: Counter[str] = Counter()
    co_sub: dict[str, set[str]] = {"SLAM": set(), "STAPLE": set()}
    keys: dict[str, set[str]] = {"A1": set(), "A2": set()}
    size_transitions: Counter[str] = Counter()
    for pk, ph, o, n, reason in rows:
        pre = bl.revision_prefix(reason)
        by_prefix[pre] += 1
        if pre == "G4":
            continue
        so, sn = set(json.loads(o)), set(json.loads(n))
        corpus = g5c.CORPUS[ph]
        for s in sn - so:
            added[f"{pre}|{corpus}|{s}"] += 1
        for s in so - sn:
            removed[f"{pre}|{corpus}|{s}"] += 1
        co_sub[corpus] |= so & sn
        keys[ph].add(pk)
        size_transitions[f"{corpus}:{len(so)}->{len(sn)}"] += 1
    return {
        "revisions_by_prefix": dict(sorted(by_prefix.items())),
        "remediation_revisions": sum(v for k, v in by_prefix.items() if k != "G4"),
        "added": dict(sorted(added.items())),
        "removed": dict(sorted(removed.items())),
        "revised_prompts": {g5c.CORPUS[ph]: len(v) for ph, v in keys.items()},
        "co_subjects_on_revised_prompts": {k: sorted(v) for k, v in co_sub.items()},
        "subject_count_transitions": dict(sorted(size_transitions.items())),
        "keys": keys,
    }


def population_check(d: Data) -> dict[str, Any]:
    """The G5 event population vs the approved partition protocol's training table (Policy B)."""
    man = c.read_json(pt.MANIFEST)
    recomputed = pt.semantic_fingerprint(man)
    rows = pt.parse_table(pt.read_bytes(pt.RESTRICTED_TABLE))
    ev = {e.event_id: e for e in d.slam.events}
    table_ids = sorted(r.event_id for r in rows)
    data_ids = sorted(ev)
    per: dict[str, list[access.Event]] = {}
    for e in d.slam.events:
        per.setdefault(e.student_id, []).append(e)
    rank: dict[str, int] = {}
    for evs in per.values():
        for i, e in enumerate(sorted(evs, key=lambda x: x.order), start=1):
            rank[e.event_id] = i
    return {
        "partition_manifest": rel(pt.MANIFEST),
        "partition_status": man["status"],
        "partition_semantic_fingerprint_recorded": man["semantic_fingerprint"]["value"],
        "partition_semantic_fingerprint_recomputed": recomputed,
        "partition_fingerprint_matches_approved": recomputed
        == man["semantic_fingerprint"]["value"]
        == EXPECTED_PARTITION_FP,
        "training_table": rel(pt.RESTRICTED_TABLE),
        "training_table_sha256": c.sha256_file(pt.RESTRICTED_TABLE),
        "events_g5_loader": len(d.slam.events),
        "events_partition_table": len(rows),
        "event_id_set_sha256_g5_loader": c.sha256_text("\n".join(data_ids)),
        "event_id_set_sha256_partition_table": c.sha256_text("\n".join(table_ids)),
        "event_sets_equal": table_ids == data_ids,
        "students_g5_loader": len(d.slam.students),
        "students_partition_table": len({r.student_ref for r in rows}),
        "student_sets_equal": sorted({r.student_ref for r in rows}) == d.slam.students,
        "all_project_split_train": all(r.project_split == "train" for r in rows),
        "provider_label_equals_original_split": all(
            r.event_id in ev and ev[r.event_id].original_split == r.provider_split for r in rows
        ),
        "student_ref_equals_event_student": all(
            r.event_id in ev and ev[r.event_id].student_id == r.student_ref for r in rows
        ),
        "replay_order_equals_g5_chronology_rank": all(
            rank.get(r.event_id) == r.replay_order for r in rows
        ),
        "manifest_train_events": man["counts"]["events_by_project_split"]["train"],
        "policy_b_population_change": "none (identical membership to split-v1 training students)",
    }


def inputs_identity() -> dict[str, Any]:
    g5b = c.read_json(G5_SAN / "baseline_integrity.json")
    ref = g5b.get("fingerprints", g5b)

    def find(o: Any, key: str) -> Any:
        if isinstance(o, dict):
            if key in o:
                return o[key]
            for v in o.values():
                x = find(v, key)
                if x is not None:
                    return x
        return None

    ev = c.sha256_file(g5c.G1_OUT / g5c.SLAM_TRAIN_EVENTS)
    bank = c.sha256_file(g5c.G1_OUT / g5c.STAPLE_BANK)
    return {
        "slam_train_events_sha256": ev,
        "slam_train_events_sha256_at_g5": find(ref, "slam_train_events_sha256"),
        "slam_train_events_unchanged_since_g5": ev == find(ref, "slam_train_events_sha256"),
        "staple_bank_sha256": bank,
        "staple_bank_sha256_at_g5": find(ref, "staple_bank_sha256"),
        "staple_bank_unchanged_since_g5": bank == find(ref, "staple_bank_sha256"),
        "g5_review_results_sha256": c.sha256_file(G5_RESULTS),
        "g5_adjudication_sha256": c.sha256_file(semantic.ADJ_PATH),
    }


# ============================================================================== evidence (Agent E API)
@dataclass
class Evidence:
    """In-memory G5 evidence on one annotation state.

    ``policy.run(ev.d, ev.ex, ev.cov, ev.summ, ev.reliability, ev.flags, ev.attr)`` reproduces the G5
    policy layer; ``ev.reliability`` is the MECHANICAL retrospective re-application of
    ``semantic.RELIABILITY_RULE`` (frozen G5 review vs current production), and
    ``ev.reliability_g5_original`` the historical G5 table (blinded, pre-remediation).
    """

    label: str
    d: Data
    ex: lg.Exposure
    cov: list[dict[str, Any]]
    dist: dict[str, Any]
    summ: dict[str, list[dict[str, Any]]]
    sem: dict[str, Any]
    reliability: list[dict[str, Any]]
    flags: list[dict[str, Any]]
    attr: list[dict[str, Any]]
    pairs: dict[str, list[dict[str, Any]]]
    cc: dict[str, Any]
    spectra: list[dict[str, Any]]
    limited: list[dict[str, Any]]
    patterns: list[dict[str, Any]]
    passive: dict[str, Any]
    grid: dict[str, dict[tuple[int, int], int]]
    sensitivity: list[dict[str, Any]]
    monotonicity: dict[str, Any]
    reliability_g5_original: list[dict[str, Any]] = field(default_factory=list)
    redirect: dict[str, Any] = field(default_factory=dict)

    def policy_args(self) -> tuple[Any, ...]:
        """``(d, ex, cov, summ, reliability, flags, attr)`` for ``g5.policy.run(*ev.policy_args())``."""
        return (self.d, self.ex, self.cov, self.summ, self.reliability, self.flags, self.attr)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def g5_original_reliability() -> list[dict[str, Any]]:
    """Historical G5 ``subject_reliability.csv`` with "NA" cells dropped (as the G5 rows had them absent)."""
    return [
        {k: v for k, v in r.items() if v != "NA"}
        for r in read_csv(G5_SAN / "subject_reliability.csv")
    ]


def prompt_texts(d: Data) -> dict[str, dict[str, str]]:
    """RESTRICTED, memory only: the G5 pattern-exposure and passive-voice heuristics need them."""
    return {ph: access.prompt_texts(ph, set(d.ann[ph].subjects)) for ph in ("A1", "A2")}


def passive_investigation(
    d: Data, sem: dict[str, Any], texts: dict[str, dict[str, str]]
) -> dict[str, Any]:
    """Verbatim from ``g5.analyze.run`` (no write)."""
    pv = PASSIVE
    a1_heur = [k for k, t in texts["A1"].items()
               if pv not in d.ann["A1"].subjects[k] and sampling.heuristic_match(pv, "es", t)]  # fmt: skip
    st_rows = [
        r
        for r in sem["rows"]
        if r["phase"] == "A2" and (pv in r["production"] or pv in r["reviewer"])
    ]
    sl_slot = [
        r
        for r in sem["rows"]
        if r["phase"] == "A1" and "B:risk_heur:passive_voice" in r["membership"]
    ]
    return {
        "slam_prompts_annotated": sum(1 for v in d.ann["A1"].subjects.values() if pv in v),
        "staple_prompts_annotated": sum(1 for v in d.ann["A2"].subjects.values() if pv in v),
        "slam_unannotated_heuristic_matches": len(a1_heur),
        "slam_heuristic_candidates_reviewed": len(sl_slot),
        "slam_heuristic_candidates_reviewer_positive": sum(
            1 for r in sl_slot if pv in r["reviewer"]
        ),
        "slam_heuristic_candidates_reviewer_ambiguous": sum(
            1 for r in sl_slot if pv in r["ambiguous"]
        ),
        "staple_reviewed_with_passive_either_side": len(st_rows),
        "staple_agreed": sum(1 for r in st_rows if pv in r["production"] and pv in r["reviewer"]),
        "staple_production_only": sum(
            1 for r in st_rows if pv in r["production"] and pv not in r["reviewer"]
        ),
        "staple_reviewer_only": sum(
            1 for r in st_rows if pv in r["reviewer"] and pv not in r["production"]
        ),
        "staple_flagged_ambiguous": sum(1 for r in st_rows if pv in r["ambiguous"]),
        "heuristic": sampling.HEURISTICS[pv]["es"],
    }


def evidence(
    d: Data | None = None,
    *,
    restricted_dir: Path | None = None,
    results: dict[str, Any] | None = None,
    texts: dict[str, dict[str, str]] | None = None,
    label: str = "current",
) -> Evidence:
    """Compute every G5.2-G5.5 object in memory with the G5 functions (no G5 file is written).

    ``semantic.run`` writes two restricted row-level files (``review_pairs.json``,
    ``divergences.json``); they go to ``restricted_dir`` when given, otherwise to a temporary
    directory deleted on return. ``g5.policy.run`` is NOT called (scenario/eligibility is phase 5).
    """
    d = d if d is not None else load_current()
    results = results if results is not None else c.read_json(G5_RESULTS)
    texts = texts if texts is not None else prompt_texts(d)
    with contextlib.ExitStack() as stack:
        rdir = restricted_dir or Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="g52r_sem_"))
        )
        with redirect_g5_outputs(rdir / "unused_sanitized", rdir) as red:
            sem = semantic.run(d, results)
    reliability = semantic.subject_reliability(d, sem)
    patterns = semantic.pattern_exposure(d, texts)
    cov = cv.subject_coverage(d)
    dist = cv.distribution(d, cov)
    ex = lg.build(d)
    summ = lg.summaries(d, ex)
    limited = lg.flag_limited_diversity(summ["concentration"])
    pairs = {lvl: co.pairwise(d, lvl) for lvl in co.LEVELS}
    flags = [f for lvl in co.LEVELS for f in co.redundancy_flags(pairs[lvl])]
    spectra = [co.incidence_spectrum(d, lvl) for lvl in SPECTRUM_LEVELS]
    attr = co.attribution_risk(d)
    cc = co.cross_corpus(d, cov, pairs["SLAM_prompt"], pairs["STAPLE_prompt"], reliability)
    # G5.6 sensitivity exactly as g5.policy.run builds it (without the scenario/matrix layer).
    grid = policy.support_grid(d, ex)
    sens = policy.sensitivity(d, grid, {r["subject_id"]: r for r in cov}, policy.Coverage(d, ex))
    return Evidence(
        label=label, d=d, ex=ex, cov=cov, dist=dist, summ=summ, sem=sem, reliability=reliability,
        flags=flags, attr=attr, pairs=pairs, cc=cc, spectra=spectra, limited=limited, patterns=patterns,
        passive=passive_investigation(d, sem, texts), grid=grid, sensitivity=sens,
        monotonicity=policy.monotonicity(sens),
        reliability_g5_original=g5_original_reliability(), redirect=red,
    )  # fmt: skip


def sem_tables(sem: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The two aggregate tables of ``g5.analyze._sem_sanitized`` (no opaque-prompt tables)."""
    aggs: list[dict[str, Any]] = []
    per_subject: list[dict[str, Any]] = []
    for phase, strata in sem["aggregates"].items():
        for name, a in strata.items():
            aggs.append({"corpus": g5c.CORPUS[phase], "stratum": name,
                         **{k: v for k, v in a.items() if k != "per_subject"}})  # fmt: skip
            for r in a["per_subject"]:
                if name in ("A_probabilistic", "B_targeted", "C_known_g4"):
                    per_subject.append({"corpus": g5c.CORPUS[phase], "stratum": name, **r})
    return {"summary": sem["summary"], "strata": aggs}, per_subject


def tables(ev: Evidence) -> dict[str, Any]:
    """Canonical G5 file name -> rows (``.csv``) or object (``.json``); same content as G5 wrote."""
    d = ev.d
    aggs, per_subject = sem_tables(ev.sem)
    out: dict[str, Any] = {
        "subject_coverage.csv": ev.cov,
        "distribution_summary.json": ev.dist,
        "student_subject_exposure_summary.csv": ev.summ["exposure"],
        "temporal_support.csv": ev.summ["temporal"],
        "exposure_concentration.csv": ev.summ["concentration"],
        "horizon_exposure_support.csv": ev.summ["horizon"],
        "longitudinal_meta.json": {
            "chronology": ev.ex.chronology,
            "student_distribution": lg.student_distribution(ev.ex),
            "large_count_limited_diversity": ev.limited,
        },  # fmt: skip
        **{f"cooccurrence_{lvl}.csv": rows for lvl, rows in ev.pairs.items()},
        "redundancy_flags.csv": ev.flags,
        "redundancy_threshold_sensitivity.csv": co.threshold_sensitivity(ev.pairs),
        "incidence_spectrum.json": ev.spectra,
        "multilabel_attribution_risk.csv": ev.attr,
        "cross_corpus_compatibility.csv": ev.cc["rows"],
        "cross_corpus_cooccurrence_comparison.json": ev.cc["cooccurrence_comparison"],
        "passive_voice_investigation.json": ev.passive,
        "semantic_pattern_exposure.csv": ev.patterns,
        "subject_support_grid.csv": [
            {
                "subject_id": s,
                **{
                    f"students_n_ge_{e}_days_ge_{dd}": ev.grid[s][(e, dd)]
                    for e in policy.E_LEVELS
                    for dd in policy.D_LEVELS
                },
            }
            for s in d.tax.ids
        ],  # fmt: skip
        "sensitivity_analysis.csv": ev.sensitivity,
        "subject_reliability.csv": ev.reliability,
        "semantic_audit_aggregates.json": aggs,
        "semantic_audit_per_subject.csv": per_subject,
    }
    if list(out) != list(G5_TABLES):  # pragma: no cover - defensive
        raise RuntimeError("table list drifted from G5_TABLES")
    return out


def write_tables(tabs: Mapping[str, Any], out_dir: Path, rename: Mapping[str, str] | None = None,
                 extra_columns: bool = False) -> dict[str, str]:  # fmt: skip
    """Write with the G5 writers (identical cell formatting); returns name -> sha256."""
    shas: dict[str, str] = {}
    for name, content in tabs.items():
        target = out_dir / (rename or {}).get(name, name)
        if name.endswith(".csv"):
            rows = content
            if extra_columns and name == "exposure_concentration.csv":
                rows = [{**r, "n_eff_kind": NEFF_KIND} for r in content]
            if extra_columns and name == "subject_reliability.csv":
                rows = [{**r, "nature": RETRO_NATURE} for r in content]
            g5c.write_csv(target, rows)
        else:
            g5c.write_json(target, content)
        shas[target.name] = c.sha256_file(target)
    return shas


# ============================================================================== additional sanitized tables
def incidence_patterns(d: Data) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for lvl in co.LEVELS:
        cnt: Counter[tuple[str, ...]] = Counter()
        for ss, w in co.units(d, lvl):
            cnt[tuple(sorted(ss))] += w
        total = sum(cnt.values())
        out[lvl] = {
            "units": total,
            "distinct_subject_set_patterns": len(cnt),
            "patterns_with_single_unit": sum(1 for v in cnt.values() if v == 1),
            "units_in_top10_patterns": sum(v for _, v in cnt.most_common(10)),
            "top10_patterns": [{"subjects": list(k), "units": v} for k, v in cnt.most_common(10)],
            "unit": "event (weighted by prompt event count)"
            if lvl == "SLAM_event"
            else lvl.split("_")[1],
        }
    return out


def cross_corpus_check(ev: Evidence) -> dict[str, Any]:
    rows = ev.cc["rows"]
    shared = [r for r in rows if r["applicable_es"] and r["applicable_en"]]
    cand = [r for r in rows if r["shared_recommendation_candidate"]]
    actual = {
        "subjects_total": len(rows),
        "conceptually_shared": len(shared),
        "provisional_shared_candidates": len(cand),
        "candidates_observed_in_both": sum(1 for r in cand if r["observed_in_both"]),
        "language_specific": sum(
            1 for r in rows if r["cross_language_equivalence_status"] == "language_specific"
        ),
    }
    exp = g5c.EXPECTED["taxonomy"]
    by_status = Counter(r["cross_language_equivalence_status"] for r in rows)
    return {
        "expected": exp,
        "actual": actual,
        "match": actual == exp,
        "by_cross_language_equivalence_status": dict(sorted(by_status.items())),
        "category_mapping": {
            "shared_equivalent": "shared_equivalent",
            "shared_with_limitations": "shared_with_defined_limitations",
            "language_specific": "language_specific",
        },
        "conceptually_shared_equals_equivalent_plus_limitations": len(shared)
        == by_status["shared_equivalent"] + by_status["shared_with_defined_limitations"],
        "observed_in_both_all_subjects": sum(1 for r in rows if r["observed_in_both"]),
        "conceptually_shared_not_observed_in_both": sorted(
            r["subject_id"] for r in shared if not r["observed_in_both"]),
        "shared_not_candidate": sorted(r["subject_id"] for r in shared if not r["shared_recommendation_candidate"]),
        "language_specific_subjects": sorted(
            r["subject_id"] for r in rows if r["cross_language_equivalence_status"] == "language_specific"),
    }  # fmt: skip


def special_subjects(ev: Evidence) -> dict[str, Any]:
    """Reassessment inputs for passive_voice (G5: bank-only proposal) and attributive_adjective."""
    cov = {r["subject_id"]: r for r in ev.cov}
    expo = {r["subject_id"]: r for r in ev.summ["exposure"]}
    temp = {r["subject_id"]: r for r in ev.summ["temporal"]}
    conc = {r["subject_id"]: r for r in ev.summ["concentration"]}
    att = {r["subject_id"]: r for r in ev.attr}
    cc = {r["subject_id"]: r for r in ev.cc["rows"]}
    rel_ = {r["subject_id"]: r for r in ev.reliability}
    g5m = {r["subject_id"]: r for r in read_csv(G5_SAN / "subject_decision_matrix.csv")}
    out: dict[str, Any] = {}
    for s in (PASSIVE, ATTRIBUTIVE):
        r = cov[s]
        out[s] = {
            "taxonomy": {k: r[k] for k in ("domain", "applicable_es", "applicable_en", "cross_language_equivalence_status",
                                             "shared_recommendation_candidate")},
            "recommendation_candidate_flag": cc[s]["recommendation_candidate_flag"],
            "coverage": {k: r[k] for k in ("slam_status", "slam_prompts", "slam_exercises", "slam_events", "slam_students",
                                             "staple_status", "staple_prompts", "staple_exercises")},
            "observed_in_both": cc[s]["observed_in_both"],
            "longitudinal": {"students_ge_5_exposures": expo[s]["students_ge_5_exposures"],
                             "students_ge_3_active_days": temp[s]["students_ge_3_active_days"],
                             "n_eff_concentration": conc[s]["n_eff_concentration"],
                             "top10pct_students_share": conc[s]["top10pct_students_share"]},
            "support_grid_n_ge_5_days_ge_3": ev.grid[s][(5, 3)],
            "attribution_risk": att[s]["risk"],
            "exclusive_event_share": att[s]["exclusive_event_share"],
            "reliability_retrospective": {k: v for k, v in rel_[s].items() if k.endswith("reliability_flag")},
            "g5_historical_matrix": {k: g5m[s][k] for k in (
                "B_intermediate_supervised_training", "B_intermediate_recommendation_bank",
                "B_intermediate_shared_operational", "proposed_status_recommended_scenario", "decision_rationale")},
            "is_remediated_subject": s in REMEDIATED.values(),
            "g5_vs_g52r_changed_cells": None,  # filled by run() from the before/after comparison
        }  # fmt: skip
    pv, at = out[PASSIVE], out[ATTRIBUTIVE]
    p = ev.passive
    pv["investigation"] = p
    pv["reassessment"] = (
        f"SLAM (es): {p['slam_prompts_annotated']} annotated prompts, {pv['coverage']['slam_events']} training "
        f"events; the G5 Spanish heuristic matches {p['slam_unannotated_heuristic_matches']} unannotated "
        f"prompts, of which {p['slam_heuristic_candidates_reviewed']} were reviewed in G5 "
        f"({p['slam_heuristic_candidates_reviewer_positive']} reviewer-positive, "
        f"{p['slam_heuristic_candidates_reviewer_ambiguous']} ambiguous). STAPLE (en): "
        f"{p['staple_prompts_annotated']} annotated prompts / {pv['coverage']['staple_exercises']} exercises. "
        "Without SLAM training exposure the subject cannot be a supervised-training candidate; whether the G5 "
        "BANK_ONLY proposal stands is a phase-5 (Agent E) policy decision. Not a remediated subject."
    )
    at["reassessment"] = (
        f"in the 38-subject taxonomy (applicable es={at['taxonomy']['applicable_es']}, "
        f"en={at['taxonomy']['applicable_en']}; observed in both corpora={at['observed_in_both']}); "
        f"shared_recommendation_candidate={at['taxonomy']['shared_recommendation_candidate']} by the frozen v2.1 "
        "decision (excluded from the 32 provisional shared candidates, NOT from the taxonomy). The exclusion is "
        "a taxonomy decision and is not reopened here. Not a remediated subject."
    )
    return out


def spec_checks(ev: Evidence, tabs: Mapping[str, Any]) -> dict[str, Any]:
    d = ev.d
    ids = set(d.tax.ids)
    subject_tables = {n: t for n, t in tabs.items() if n.endswith(".csv") and t and "subject_id" in t[0]
                      and n not in ("semantic_pattern_exposure.csv", "semantic_audit_per_subject.csv")}  # fmt: skip
    expo_cols = list(ev.summ["exposure"][0])
    temp_cols = list(ev.summ["temporal"][0])
    hor_cols = list(ev.summ["horizon"][0])
    conc_cols = list(ev.summ["concentration"][0])
    slam_status = Counter(r["slam_status"] for r in ev.cov)
    staple_status = Counter(r["staple_status"] for r in ev.cov)
    dens = ev.dist
    checks: dict[str, Any] = {
        "all_38_subjects_in_every_subject_table": {n: sorted({r["subject_id"] for r in t}) == sorted(ids)
                                                   and len(t) == 38 for n, t in subject_tables.items()},
        "coverage_status_counts": {"SLAM": dict(sorted(slam_status.items())),
                                   "STAPLE": dict(sorted(staple_status.items()))},
        "applicability_vs_observed_absence_distinct": all(
            (r["slam_status"] == "NOT_APPLICABLE") == (not r["applicable_es"])
            and (r["staple_status"] == "NOT_APPLICABLE") == (not r["applicable_en"]) for r in ev.cov),
        "valid_none_units_kept_separate": {k: dens[f"label_density_{k}"]["valid_none"] for k in
                                           ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt",
                                            "STAPLE_exercise")},
        "unit_denominators": {"SLAM_prompts": len(d.ann["A1"].subjects), "SLAM_exercises": len(d.slam.item_to_prompt),
                              "SLAM_events": len(d.slam.events), "SLAM_students": len(d.slam.students),
                              "STAPLE_prompts": len(d.ann["A2"].subjects), "STAPLE_exercises": len(d.staple_items)},
        "exposure_thresholds_present": {k: f"students_ge_{k}_exposures" in expo_cols for k in (2, 3, 5, 10, 20)},
        "active_day_thresholds_present": {k: f"students_ge_{k}_active_days" in temp_cols for k in (2, 3, 5)},
        "top_share_columns_present": {k: f"top{k}pct_students_share" in conc_cols for k in (1, 5, 10)},
        "n_eff_labelled_concentration_index": NEFF_KIND,
        "horizons_present": {h: f"H{h}_students_with_prior_and_future_exposure_position" in hor_cols
                             for h in (1, 5, 10)},
        "horizon_scope": ev.summ["horizon"][0]["scope"],
        "timestamp_ties": {k: ev.ex.chronology[k] for k in ("consecutive_equal_days_ties", "tie_share_of_events",
                                                            "days_decreasing_along_order")},
        "no_automatic_merge_or_removal": {"subjects_in_every_table": 38,
                                          "redundancy_flags_are_diagnostics_only": True,
                                          "redundancy_flags": len(ev.flags)},
        "unique_units_vs_multilabel_incidences": {
            k: {"unique_prompts": len(d.ann[ph].subjects),
                "subject_incidences": dens[f"subject_frequency_{k}"]["total_subject_incidences"],
                "incidence_note": dens[f"subject_frequency_{k}"]["incidence_note"]}
            for k, ph in (("SLAM", "A1"), ("STAPLE", "A2"))},
        "unique_slam_events_vs_event_incidences": {
            "unique_training_events": len(d.slam.events),
            "event_subject_incidences": sum(int(r["slam_events"]) for r in ev.cov),
            "union_coverage_basis": "policy.Coverage counts a unit once if it carries any retained subject"},
        "taxonomy_subjects": len(ids),
        "cross_corpus_counts_match_expected": cross_corpus_check(ev)["match"],
        "sensitivity_grid": {"rows": len(ev.sensitivity), "expected": 4 * 3 * 3 * 4,
                             "monotonicity": ev.monotonicity},
    }  # fmt: skip
    flat = [checks["applicability_vs_observed_absence_distinct"],
            len(ids) == 38, checks["cross_corpus_counts_match_expected"],
            len(ev.sensitivity) == 144, ev.monotonicity["violations"] == 0,
            *checks["all_38_subjects_in_every_subject_table"].values(),
            *checks["exposure_thresholds_present"].values(), *checks["active_day_thresholds_present"].values(),
            *checks["top_share_columns_present"].values(), *checks["horizons_present"].values(),
            checks["timestamp_ties"]["days_decreasing_along_order"] == 0]  # fmt: skip
    checks["all_pass"] = all(bool(x) for x in flat)
    return checks


# ============================================================================== before/after comparison
Cell = tuple[str, str | None, tuple[str, str] | None, Any]


def flatten(
    obj: Any, path: str = "", subj: str | None = None, pair: tuple[str, str] | None = None
) -> list[Cell]:
    out: list[Cell] = []
    if isinstance(obj, dict):
        for k in sorted(obj):
            out += flatten(obj[k], f"{path}.{k}" if path else str(k), subj, pair)
    elif isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        for i, x in enumerate(obj):
            s2, p2 = subj, pair
            if "subject_id" in x:
                tag = s2 = str(x["subject_id"])
            elif "subject_a" in x and "subject_b" in x:
                p2 = (str(x["subject_a"]), str(x["subject_b"]))
                tag = f"{p2[0]}|{p2[1]}"
            elif "level" in x:
                tag = str(x["level"])
            elif "corpus" in x and "stratum" in x:
                tag = f"{x['corpus']}|{x['stratum']}"
            else:
                tag = str(i)
            out += flatten(x, f"{path}[{tag}]", s2, p2)
    elif isinstance(obj, list) and all(
        isinstance(x, int | float) and not isinstance(x, bool) for x in obj
    ):
        out += [(f"{path}[{i}]", subj, pair, x) for i, x in enumerate(obj)]
        out.append((f"{path}.length", subj, pair, len(obj)))
    elif isinstance(obj, list):
        out.append((path, subj, pair, c.canonical(obj)))
    else:
        out.append((path, subj, pair, obj))
    return out


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _delta(a: Any, b: Any) -> float | None:
    x, y = _num(a), _num(b)
    return None if x is None or y is None else y - x


def corpus_of(table: str, key: str, column: str) -> str:
    if table in SLAM_ONLY_TABLES:
        return "SLAM"
    if table == "sensitivity_analysis.csv":
        if column.startswith("shared_staple") or column == "bank_subjects_retained":
            return "STAPLE"
        if column.startswith("shared_slam") or column.startswith(
            ("slam_", "training_", "rare_", "language_")
        ):
            return "SLAM"
        return "BOTH"
    probe = f"{key}|{column}"
    if table.startswith(("cooccurrence_", "redundancy_")) or table in (
        "incidence_spectrum.json",
        "distribution_summary.json",
    ):
        s, t = "SLAM" in probe, "STAPLE" in probe
        return "BOTH" if s == t else ("SLAM" if s else "STAPLE")
    if table == "semantic_pattern_exposure.csv":
        return "SLAM" if key.startswith("SLAM") else "STAPLE"
    low = column.lower()
    if low.startswith("staple_to_slam") or low == "observed_in_both":
        return "BOTH"
    if low.startswith("slam"):
        return "SLAM"
    if low.startswith("staple"):
        return "STAPLE"
    if table == "cross_corpus_cooccurrence_comparison.json":
        return "BOTH"
    return "NONE"


def attribute(table: str, key: str, column: str, subj: str | None, pair: tuple[str, str] | None,
              scope: Mapping[str, Any]) -> str:  # fmt: skip
    corpus = corpus_of(table, key, column)
    corpora = ["SLAM", "STAPLE"] if corpus == "BOTH" else ([corpus] if corpus in REMEDIATED else [])
    if not corpora:
        return "UNEXPLAINED"
    rem = {REMEDIATED[k] for k in corpora}
    if table == "sensitivity_analysis.csv":
        # Union coverage of a retained set moves when revised prompts gain a retained subject; a change
        # in a retained/excluded COUNT would be a threshold crossing and is left for investigation.
        return (
            "CORPUS_AGGREGATE_OF_REVISED_ANNOTATIONS"
            if column.endswith("_coverage")
            else "UNEXPLAINED"
        )
    if table == "subject_reliability.csv" or column.endswith("review_flag"):
        return "RETROSPECTIVE_RELIABILITY_OF_REMEDIATED_SUBJECT" if subj in rem else "UNEXPLAINED"
    if pair is not None:
        return "PAIR_WITH_REMEDIATED_SUBJECT" if rem & set(pair) else "UNEXPLAINED"
    if subj is not None:
        if subj in rem:
            return "DIRECT_REMEDIATED_SUBJECT"
        co_sub = {s for k in corpora for s in scope["co_subjects_on_revised_prompts"][k]}
        if subj in co_sub and any(t in column.lower() for t in ML_TOKENS):
            return "CO_LABEL_ON_REVISED_PROMPT"
        return "UNEXPLAINED"
    if table in AGGREGATE_TABLES:
        return "CORPUS_AGGREGATE_OF_REVISED_ANNOTATIONS"
    return "UNEXPLAINED"


def _csv_key(table: str, r: Mapping[str, str]) -> tuple[str, str | None, tuple[str, str] | None]:
    if all(k in r for k in SENSITIVITY_KEY):
        return "|".join(str(r[k]) for k in SENSITIVITY_KEY), None, None
    if "subject_a" in r:
        return (
            f"{r.get('level', '')}|{r['subject_a']}|{r['subject_b']}",
            None,
            (r["subject_a"], r["subject_b"]),
        )
    if "threshold" in r:
        return f"{r['level']}|{r['threshold']}", None, None
    if "pattern" in r:
        return r["pattern"], r.get("subject_id"), None
    return r["subject_id"], r["subject_id"], None


def compare_table(
    table: str, old_path: Path, new_path: Path, scope: Mapping[str, Any]
) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    added_rows: list[str] = []
    removed_rows: list[str] = []
    added_cols: list[str] = []
    removed_cols: list[str] = []
    keep_unchanged = not table.startswith("cooccurrence_")
    compared = 0

    def emit(
        key: str, column: str, subj: str | None, pair: tuple[str, str] | None, a: Any, b: Any
    ) -> None:
        nonlocal compared
        compared += 1
        changed = a != b
        if not changed and not keep_unchanged:
            return
        cells.append({
            "table": table, "corpus": corpus_of(table, key, column), "key": key,
            "subject_id": subj if subj is not None else (pair[0] if pair else None),
            "subject_b": pair[1] if pair else None, "metric": column,
            "g5_value": a, "g52r_value": b, "delta": _delta(a, b) if changed else (0.0 if _num(a) is not None else None),
            "changed": changed,
            "attribution": attribute(table, key, column, subj, pair, scope) if changed else "UNCHANGED",
        })  # fmt: skip

    if table.endswith(".csv"):
        old, new = read_csv(old_path), read_csv(new_path)
        oc = list(old[0]) if old else []
        nc = list(new[0]) if new else []
        added_cols = [k for k in nc if k not in oc]
        removed_cols = [k for k in oc if k not in nc]
        om = {_csv_key(table, r)[0]: r for r in old}
        nm = {_csv_key(table, r)[0]: r for r in new}
        for k in sorted(set(om) | set(nm)):
            if k not in nm:
                removed_rows.append(k)
            if k not in om:
                added_rows.append(k)
            if k not in om or k not in nm:
                _, subj, pair = _csv_key(table, om.get(k) or nm[k])
                cells.append({"table": table, "corpus": corpus_of(table, k, ""), "key": k,
                              "subject_id": subj if subj else (pair[0] if pair else None),
                              "subject_b": pair[1] if pair else None, "metric": "<row>",
                              "g5_value": "present" if k in om else "absent",
                              "g52r_value": "present" if k in nm else "absent", "delta": None, "changed": True,
                              "attribution": attribute(table, k, "", subj, pair, scope)})  # fmt: skip
                continue
            _, subj, pair = _csv_key(table, om[k])
            for col in oc:
                if col in nm[k]:
                    emit(k, col, subj, pair, om[k][col], nm[k][col])
    else:
        old_f = {p: (s, pr, v) for p, s, pr, v in flatten(c.read_json(old_path))}
        new_f = {p: (s, pr, v) for p, s, pr, v in flatten(c.read_json(new_path))}
        for p in sorted(set(old_f) | set(new_f)):
            s, pr, _ = old_f.get(p) or new_f[p]
            a = old_f[p][2] if p in old_f else "<absent>"
            b = new_f[p][2] if p in new_f else "<absent>"
            if p not in old_f:
                added_rows.append(p)
            if p not in new_f:
                removed_rows.append(p)
            emit(p, p, s, pr, a, b)
    changed = [x for x in cells if x["changed"]]
    return {
        "cells": cells,
        "summary": {
            "cells_compared": compared,
            "cells_changed": len(changed),
            "rows_or_paths_added": added_rows,
            "rows_or_paths_removed": removed_rows,
            "columns_added": added_cols,
            "columns_removed": removed_cols,
            "by_attribution": dict(sorted(Counter(x["attribution"] for x in changed).items())),
            "subjects_with_changes": sorted(
                {str(x["subject_id"]) for x in changed if x["subject_id"]}
            ),
        },
    }


def before_after(
    scope: Mapping[str, Any], current_dir: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    per_table: dict[str, Any] = {}
    for t in BEFORE_AFTER_TABLES:
        new_name = RETROSPECTIVE_NAME.get(t, t)
        res = compare_table(t, G5_SAN / t, current_dir / new_name, scope)
        rows += res["cells"]
        per_table[t] = res["summary"] | {
            "g5_file": rel(G5_SAN / t),
            "g52r_file": rel(current_dir / new_name),
        }
    unexplained = [r for r in rows if r["attribution"] == "UNEXPLAINED"]
    removed_cols = {t: s["columns_removed"] for t, s in per_table.items() if s["columns_removed"]}
    return rows, {
        "tables_compared": len(per_table),
        "cells_compared": sum(s["cells_compared"] for s in per_table.values()),
        "cells_changed": sum(s["cells_changed"] for s in per_table.values()),
        "by_attribution": dict(sorted(Counter(r["attribution"] for r in rows if r["changed"]).items())),
        "unexplained_cells": len(unexplained),
        "unexplained": unexplained[:200],
        "columns_removed": removed_cols,
        "subjects_with_any_change": sorted({str(r["subject_id"]) for r in rows if r["changed"] and r["subject_id"]
                                            and r["metric"] != "<row>" and r["attribution"] in (
                                                "DIRECT_REMEDIATED_SUBJECT",
                                                "RETROSPECTIVE_RELIABILITY_OF_REMEDIATED_SUBJECT")}),
        "co_label_subjects_with_changes": sorted({str(r["subject_id"]) for r in rows
                                                  if r["attribution"] == "CO_LABEL_ON_REVISED_PROMPT"}),
        "per_table": per_table,
    }  # fmt: skip


def cross_check_g51r(cov_now: list[dict[str, Any]]) -> dict[str, Any]:
    """Cumulative G5.1-R + G5.1-R.1 deltas vs (current - G5) of subject_coverage."""
    g5 = {r["subject_id"]: r for r in read_csv(G5_SAN / "subject_coverage.csv")}
    now = {r["subject_id"]: r for r in cov_now}
    deltas: dict[tuple[str, str, str], int] = {}
    before: dict[str, dict[tuple[str, str, str], int]] = {}
    after: dict[str, dict[tuple[str, str, str], int]] = {}
    for tag, path in (("g51r", G51R_SAN), ("g51r1", G51R1_SAN)):
        before[tag], after[tag] = {}, {}
        for r in read_csv(path / "before_after_subject_statistics.csv"):
            for lvl in ("prompts", "items", "events", "students"):
                if r.get(f"{lvl}_delta", "NA") in ("NA", ""):
                    continue
                k = (r["corpus"], r["subject_id"], lvl)
                deltas[k] = deltas.get(k, 0) + int(r[f"{lvl}_delta"])
                before[tag][k] = int(r[f"{lvl}_before"])
                after[tag][k] = int(r[f"{lvl}_after"])
    col = {("SLAM", "prompts"): "slam_prompts", ("SLAM", "items"): "slam_exercises",
           ("SLAM", "events"): "slam_events", ("SLAM", "students"): "slam_students",
           ("STAPLE", "prompts"): "staple_prompts", ("STAPLE", "items"): "staple_exercises"}  # fmt: skip
    mism: list[dict[str, Any]] = []
    checked = 0
    for (corpus, s, lvl), dl in sorted(deltas.items()):
        cname = col.get((corpus, lvl))
        if cname is None or s not in g5:
            continue
        checked += 1
        mine = int(now[s][cname]) - int(g5[s][cname])
        ok = (mine == dl and before["g51r"].get((corpus, s, lvl)) == int(g5[s][cname])
              and after["g51r1"].get((corpus, s, lvl)) == int(now[s][cname]))  # fmt: skip
        if not ok:
            mism.append({"corpus": corpus, "subject_id": s, "level": lvl, "g52r_minus_g5": mine,
                         "g51r_plus_g51r1_delta": dl, "g51r_before": before["g51r"].get((corpus, s, lvl)),
                         "g5_value": g5[s][cname], "g51r1_after": after["g51r1"].get((corpus, s, lvl)),
                         "g52r_value": now[s][cname]})  # fmt: skip
    nonzero = {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(deltas.items()) if v}
    return {"cells_checked": checked, "mismatches": mism, "consistent": not mism,
            "cumulative_nonzero_deltas_g51r_plus_g51r1": nonzero,
            "definition": "for every (corpus, subject, level): G5.2-R - G5 == G5.1-R delta + G5.1-R.1 delta, "
                          "G5.1-R before == G5 and G5.1-R.1 after == G5.2-R"}  # fmt: skip


# ============================================================================== control reproduction
def control_reproduction(ctl_dir: Path, shas: Mapping[str, str]) -> dict[str, Any]:
    per: dict[str, Any] = {}
    for t in G5_TABLES:
        g5f = G5_SAN / t
        g5sha = c.sha256_file(g5f) if g5f.exists() else None
        per[t] = {
            "g5_sha256": g5sha,
            "control_sha256": shas.get(t),
            "byte_identical": g5sha == shas.get(t),
        }
        if g5sha != shas.get(t):
            res = compare_table(
                t, g5f, ctl_dir / t, {"co_subjects_on_revised_prompts": {"SLAM": [], "STAPLE": []}}
            )
            per[t]["cells_changed"] = res["summary"]["cells_changed"]
            per[t]["examples"] = [x for x in res["cells"] if x["changed"]][:5]
    return {
        "store": "pre-G5.1-R snapshot (read-only), i.e. the annotation state G5 analysed",
        "tables": per,
        "byte_identical": sum(1 for v in per.values() if v["byte_identical"]),
        "total": len(per),
        "all_byte_identical": all(v["byte_identical"] for v in per.values()),
    }


# ============================================================================== reliability reconciliation
def _agg(doc: Mapping[str, Any], corpus: str, stratum: str) -> dict[str, Any]:
    for s in doc["strata"]:
        if s["corpus"] == corpus and s["stratum"] == stratum:
            return dict(s)
    raise KeyError(f"{corpus}/{stratum}")


AGG_KEYS = ("n_prompts", "exact_set_agreement_count", "exact_set_agreement", "exact_set_agreement_ci95_wilson",
            "mean_jaccard", "mean_jaccard_ci95_bootstrap", "micro_positive_agreement", "macro_positive_agreement",
            "production_labels_confirmed_by_reviewer", "reviewer_relative_coverage_of_reviewer_labels",
            "divergences_adjudicated")  # fmt: skip


def reliability_reconciliation(ev: Evidence, ctl: Evidence | None) -> dict[str, Any]:
    g5_agg = c.read_json(G5_SAN / "semantic_audit_aggregates.json")
    now_agg, _ = sem_tables(ev.sem)
    g51r_adj = c.read_json(G51R_SAN / "adjudication_summary.json")
    g51r_post = c.read_json(G51R_SAN / "post_remediation_audit.json")
    g51r_auth = c.read_json(G51R_SAN / "review_authorisation_record.json")
    g51r_scope = c.read_json(G51R_SAN / "scope_extension_diagnostics.json")
    r1_adj = c.read_json(G51R1_SAN / "adjudication_summary.json")
    r1_case = c.read_json(G51R1_SAN / "case_manifest_summary.json")
    r1_post = c.read_json(G51R1_SAN / "post_audit.json")
    r1_auth = c.read_json(G51R1_SAN / "review_authorisation_record.json")
    ga = read_csv(G51R1_SAN / "group_a_dispositions_sanitized.csv")
    gc = read_csv(G51R1_SAN / "group_c_controls_results.csv")
    props = read_csv(G5_SAN / "proposed_corrections_sanitized.csv")

    original = {f"{cp}|{st}": {k: _agg(g5_agg, cp, st).get(k) for k in AGG_KEYS}
                for cp in ("SLAM", "STAPLE") for st in ("A_probabilistic", "B_targeted", "C_known_g4")}  # fmt: skip
    retro = {f"{cp}|{st}": {k: _agg(now_agg, cp, st).get(k) for k in AGG_KEYS}
             for cp in ("SLAM", "STAPLE") for st in ("A_probabilistic", "B_targeted", "C_known_g4")}  # fmt: skip
    # Pairs whose production side changed between the G5 state (control) and now.
    changed_pairs: dict[str, Any] = {}
    if ctl is not None:
        before = {r["request"]: r for r in ctl.sem["rows"]}
        for r in ev.sem["rows"]:
            b = before[r["request"]]
            if b["production"] != r["production"]:
                k = g5c.CORPUS[r["phase"]]
                x = changed_pairs.setdefault(k, {"pairs": 0, "exact_before": 0, "exact_after": 0, "added": Counter(),
                                                 "strata": Counter()})  # fmt: skip
                x["pairs"] += 1
                x["exact_before"] += b["exact"]
                x["exact_after"] += r["exact"]
                for s in set(r["production"]) - set(b["production"]):
                    x["added"][s] += 1
                for m in r["membership"]:
                    x["strata"][m.split(":")[0]] += 1
        for x in changed_pairs.values():
            x["added"] = dict(sorted(x["added"].items()))
            x["strata"] = dict(sorted(x["strata"].items()))

    def divs(sem: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for corpus, s in REMEDIATED.items():
            dv = [
                v
                for v in sem["divergences"]
                if g5c.CORPUS[v["phase"]] == corpus and v["subject_id"] == s
            ]
            out[f"{s}@{corpus}"] = {
                "total": len(dv),
                "by_side": dict(sorted(Counter(v["side"] for v in dv).items())),
                "by_adjudication": dict(sorted(Counter(v["adjudication"] for v in dv).items())),
            }
        return out

    rel_g5 = {r["subject_id"]: r for r in ev.reliability_g5_original}
    rel_now = {r["subject_id"]: r for r in ev.reliability}
    flag_changes = []
    for s in ev.d.tax.ids:
        for p in ("SLAM", "STAPLE"):
            a, b = rel_g5[s].get(f"{p}_reliability_flag"), rel_now[s].get(f"{p}_reliability_flag")
            if a != b:
                flag_changes.append(
                    {"subject_id": s, "corpus": p, "g5_flag": a, "retrospective_flag": b}
                )
    flag_counts = {p: dict(sorted(Counter(r.get(f"{p}_reliability_flag", "NOT_APPLICABLE")
                                          for r in ev.reliability).items())) for p in ("SLAM", "STAPLE")}  # fmt: skip
    ga_counts = Counter(f"{r['corpus']}|{r['decision']}" for r in ga)
    # subject IDs and counts only (no opaque prompt id in the sanitized output)
    ambiguous_cases = [{"corpus": r["corpus"], "subject_id": r["subject_id"], "decision": r["decision"],
                        "approved_for_correction": r["approved_for_correction"]}
                       for r in ga if r["decision"] == "AMBIGUOUS"]  # fmt: skip
    g51r_rows = read_csv(G51R_SAN / "adjudication_sanitized.csv")
    src_dec = Counter(f"{r['defect']}|{r['source']}|{r['decision']}" for r in g51r_rows)
    gc_sum: dict[str, Any] = {}
    for r in gc:
        k = f"{r['corpus_stratum']}|{r['kind']}"
        x = gc_sum.setdefault(k, {"n": 0, "strict_pass": 0, "lenient_pass": 0, "failures": 0,
                                  "decisions": Counter()})  # fmt: skip
        x["n"] += 1
        x["strict_pass"] += r["strict_pass"] == "true"
        x["lenient_pass"] += r["lenient_pass"] == "true"
        x["failures"] += r["failure"] == "true"
        x["decisions"][r["decision"]] += 1
    for x in gc_sum.values():
        x["decisions"] = dict(sorted(x["decisions"].items()))
    calib = g51r_adj["calibration"]
    g51r_counts = g51r_adj["counts"]
    reviewed = sum(v["by_source"].get("g51r_review", 0) for v in g51r_counts.values())
    controls = sum(v["controls"] for v in calib.values())
    confirmed = sum(v["by_decision"]["CONFIRMED_OMISSION"] for v in g51r_counts.values())
    reused = sum(v["by_source"].get("g5_adjudication_reuse", 0) for v in g51r_counts.values())
    confirmed_new = sum(
        n for k, n in src_dec.items() if k.endswith("|g51r_review|CONFIRMED_OMISSION")
    )
    confirmed_reuse = sum(n for k, n in src_dec.items()
                          if k.endswith("|g5_adjudication_reuse|CONFIRMED_OMISSION"))  # fmt: skip

    applied_from_g5 = {
        k: v["by_source"].get("g5_adjudication_reuse", 0) for k, v in g51r_counts.items()
    }
    prop_counts = Counter(f"{r['corpus']}|{r['subject_id']}|{r['proposal']}" for r in props)
    rem_set = {f"SLAM|{FIA}|add", f"STAPLE|{PNA}|add"}
    return {
        "schema": "c064-g52r-reliability-reconciliation-v1",
        "1_original_blinded_g5_agreement": {
            "status": "VALID INDEPENDENT (blinded AI-vs-AI) ESTIMATE of the pre-remediation production state; "
            "AI-assisted agreement, not accuracy (no human gold)",
            "source": rel(G5_SAN / "semantic_audit_aggregates.json"),
            "reproduced_byte_identical_from_pre_g51r_snapshot": None,
            "headline": {
                cp: {
                    "exact": original[f"{cp}|A_probabilistic"]["exact_set_agreement"],
                    "exact_count": original[f"{cp}|A_probabilistic"]["exact_set_agreement_count"],
                    "n": original[f"{cp}|A_probabilistic"]["n_prompts"],
                    "ci95_wilson": original[f"{cp}|A_probabilistic"][
                        "exact_set_agreement_ci95_wilson"
                    ],
                    "mean_jaccard": original[f"{cp}|A_probabilistic"]["mean_jaccard"],
                    "mean_jaccard_ci95_bootstrap": original[f"{cp}|A_probabilistic"][
                        "mean_jaccard_ci95_bootstrap"
                    ],
                }
                for cp in ("SLAM", "STAPLE")
            },
            "strata": original,
            "review_summary": g5_agg["summary"],
        },
        "2_corrections_derived_from_original_g5_review": {
            "applied": sum(applied_from_g5.values()),
            "by_defect": applied_from_g5,
            "mechanism": "G5.1-R rule R1 reused the G5 adjudication (category production_omission) for the "
            "defect subject; promoted as record_revisions",
            "g5_proposals_total": len(props),
            "g5_proposals_by_corpus_subject_kind": dict(sorted(prop_counts.items())),
            "g5_proposals_within_remediated_scope": sum(
                v for k, v in prop_counts.items() if k in rem_set
            ),
            "g5_proposals_outside_remediated_scope_untouched": sum(
                v for k, v in prop_counts.items() if k not in rem_set
            ),
        },  # fmt: skip
        "3_retrospective_agreement_after_correction": {
            "status": "RETROSPECTIVE, NOT AN INDEPENDENT ACCURACY OR AGREEMENT ESTIMATE: the production side of "
            "the reviewed prompts was corrected using the review itself, so agreement on those prompts "
            "rises mechanically. Cite the original blinded estimate (section 1) as the agreement figure.",
            "headline": {
                cp: {
                    "exact": retro[f"{cp}|A_probabilistic"]["exact_set_agreement"],
                    "exact_count": retro[f"{cp}|A_probabilistic"]["exact_set_agreement_count"],
                    "n": retro[f"{cp}|A_probabilistic"]["n_prompts"],
                    "mean_jaccard": retro[f"{cp}|A_probabilistic"]["mean_jaccard"],
                }
                for cp in ("SLAM", "STAPLE")
            },
            "strata": retro,
            "reviewed_prompts_with_production_change": changed_pairs,
            "g51r_reported_after_137_revisions": g51r_post.get("g5_agreement_recomputed"),
            "remediated_subject_divergences": {
                "g5_original": divs(ctl.sem) if ctl else None,
                "retrospective": divs(ev.sem),
            },
            "subject_reliability_retrospective": {
                "file": "phase3/sanitized/subject_reliability_retrospective.csv",
                "flag_counts": flag_counts,
                "flag_changes_vs_g5": flag_changes,
                "nature": "MECHANICAL re-application of semantic.RELIABILITY_RULE to the frozen G5 review vs the "
                "current production side; the policy-level reassessment of SEMANTIC_REVIEW_REQUIRED "
                "for FIA@SLAM and PNA@STAPLE belongs to Agent E (phase 5)",
                "rule": semantic.RELIABILITY_RULE,
            },
        },  # fmt: skip
        "4_g51r_blinded_targeted_review": {
            "reviews": reviewed + controls,
            "candidate_reviews": reviewed,
            "calibration_controls": controls,
            "calibration_agreeing": sum(v["agreeing"] for v in calib.values()),
            "authorised_scope": g51r_auth["statement"],
            "confirmed_omissions_total": confirmed,
            "confirmed_from_new_reviews": confirmed_new,
            "confirmed_from_g5_adjudication_reuse": confirmed_reuse,
            "decisions_by_defect_source_decision": dict(sorted(src_dec.items())),
            "candidate_decisions_from_g5_adjudication_reuse": reused,
            "by_defect": {
                k: {
                    "candidates": v["candidates"],
                    "confirmed": v["by_decision"]["CONFIRMED_OMISSION"],
                    "by_decision": v["by_decision"],
                    "by_source": v["by_source"],
                }
                for k, v in g51r_counts.items()
            },
            "calibration": calib,
            "reviewer": g51r_auth["reviewer"],
            "nature": "blinded (reviewer saw prompt + one frozen definition, never production labels), "
            "targeted (regex-retrieved population), AI-assisted; confirms omissions within the "
            "retrieved population only",
        },  # fmt: skip
        "5_g51r1_same_model_consistency": {
            "group_b_sampled_g51r_corrections": r1_adj["group_b"],
            "group_b_supported": f"{sum(v['supported'] for v in r1_adj['group_b'].values())}/"
            f"{sum(v['n'] for v in r1_adj['group_b'].values())}",
            "group_a_residual_outcomes": r1_adj["group_a_counts"],
            "group_a_dispositions_by_corpus_decision": dict(sorted(ga_counts.items())),
            "group_a_applied": r1_adj["group_a_approved"],
            "pending_researcher_adjudication": ambiguous_cases,
            "pending_note": f"{len(ambiguous_cases)} Group-A residual case(s) decided AMBIGUOUS "
            f"({', '.join(sorted({x['corpus'] + ':' + x['subject_id'] for x in ambiguous_cases}))}) "
            "were not applied and remain pending researcher adjudication (named in the "
            "G5.1-R.1 closure; the prompt word is not reproduced in sanitized output)",
            "reviewer": r1_auth["reviewer"],
            "nature": "SAME MODEL (Sonnet) as the G5.1-R reviewer: Group B measures same-model consistency, not "
            "independent cross-model or human validation",
        },  # fmt: skip
        "6_difficult_controls_group_c": {
            "by_corpus_kind": gc_sum,
            "calibration_gate": {
                k: v["calibration_gate"] for k, v in r1_adj["calibration"].items()
            },
            "staple_ambiguous_controls": gc_sum.get("STAPLE|ambiguous"),
            "provenance": r1_case["group_c"]["provenance"],
            "scoring": r1_case["group_c"]["scoring"],
        },
        "7_remaining_semantic_uncertainty": {
            "no_human_validation": True,
            "no_cross_family_validation": True,
            "same_model_reviewer_g51r_and_g51r1": True,
            "single_discovery_heuristic_per_defect": {
                "D1_STAPLE_PNA": "G5 regex (auxiliaries/contractions) + one spaCy-sm VBZ/contraction heuristic",
                "D2_SLAM_FIA": "G5 strict tu-marker regex + one spaCy-sm 2sg verb heuristic",
            },
            "residual_out_of_scope_patterns_found_by_spacy": {
                "g51r_reported": {
                    k: {"flagged": v["flagged_prompts"], "by_kind": v["by_kind"]}
                    for k, v in g51r_scope.items()
                    if isinstance(v, dict) and "flagged_prompts" in v
                },
                "g51r1_reproduction": r1_case["reproduction"],
                "after_g51r1": {
                    "STAPLE_PNA_lexical_3sg_s": {
                        "reviewed": ga_counts.get("STAPLE|CONFIRMED_OMISSION", 0)
                        + ga_counts.get("STAPLE|ALREADY_CORRECT", 0)
                        + ga_counts.get("STAPLE|AMBIGUOUS", 0),
                        "confirmed_and_applied": ga_counts.get("STAPLE|CONFIRMED_OMISSION", 0),
                        "already_correct": ga_counts.get("STAPLE|ALREADY_CORRECT", 0),
                        "unresolved": ga_counts.get("STAPLE|AMBIGUOUS", 0),
                    },
                    "SLAM_FIA_2sg_without_tu": {
                        "reviewed": sum(v for k, v in ga_counts.items() if k.startswith("SLAM|")),
                        "confirmed_and_applied": ga_counts.get("SLAM|CONFIRMED_OMISSION", 0),
                        "already_correct": ga_counts.get("SLAM|ALREADY_CORRECT", 0),
                        "unresolved": ga_counts.get("SLAM|AMBIGUOUS", 0),
                    },
                },
            },
            "residual_semantic_status": {
                k: {"recommendation": v["recommendation"], "limitations": v["limitations"]}
                for k, v in r1_post["semantic_status"].items()
            },
            "unknown": "prompts retrieved by neither the regex nor the spaCy heuristic were never reviewed; "
            "corpus-wide omission rates for FIA/PNA are unknown",
            "other_subjects": "the 8 G5 proposals outside the remediated scope were not applied; other subjects keep "
            "the original G5 blinded evidence only",
        },  # fmt: skip
    }


def reliability_md(rr: Mapping[str, Any]) -> str:
    o = rr["1_original_blinded_g5_agreement"]
    r = rr["3_retrospective_agreement_after_correction"]
    g = rr["4_g51r_blinded_targeted_review"]
    b = rr["5_g51r1_same_model_consistency"]
    gc = rr["6_difficult_controls_group_c"]
    u = rr["7_remaining_semantic_uncertainty"]

    def pct(x: Any) -> str:
        return "NA" if x is None else f"{100 * float(x):.1f}%"

    def ci(x: Any) -> str:
        return "NA" if not x else f"[{pct(x[0])}, {pct(x[1])}]"

    lines = [
        "# G5.2-R reliability evidence reconciliation (spec 8.5)",
        "",
        "Sanitized: subject IDs and counts only. All agreement figures are AI-vs-AI agreement, never accuracy.",
        "",
        "## 1. Original blinded G5 agreement (the citable estimate)",
        "",
        "| corpus | exact set agreement | 95% CI (Wilson) | mean Jaccard | 95% CI (bootstrap) |",
        "|---|---|---|---|---|",
    ]
    for cp, h in o["headline"].items():
        lines.append(f"| {cp} | {h['exact_count']}/{h['n']} = {pct(h['exact'])} | {ci(h['ci95_wilson'])} | "
                     f"{pct(h['mean_jaccard'])} | {ci(h['mean_jaccard_ci95_bootstrap'])} |")  # fmt: skip
    lines += [
        "",
        f"Reproduced byte-identically from the pre-G5.1-R snapshot: "
        f"{o['reproduced_byte_identical_from_pre_g51r_snapshot']}.",
        "",
        "## 2. Corrections derived from the original G5 review",
        "",
        f"{rr['2_corrections_derived_from_original_g5_review']['applied']} corrections (rule R1, G5 adjudication "
        f"reuse): {rr['2_corrections_derived_from_original_g5_review']['by_defect']}. Of the "
        f"{rr['2_corrections_derived_from_original_g5_review']['g5_proposals_total']} G5 proposals, "
        f"{rr['2_corrections_derived_from_original_g5_review']['g5_proposals_outside_remediated_scope_untouched']} "
        "outside the two remediated subject/corpus pairs were not applied.",
        "",
        "## 3. Retrospective agreement after correction (NOT an independent estimate)",
        "",
        r["status"],
        "",
        "| corpus | retrospective exact | mean Jaccard |",
        "|---|---|---|",
    ]
    for cp, h in r["headline"].items():
        lines.append(
            f"| {cp} | {h['exact_count']}/{h['n']} = {pct(h['exact'])} | {pct(h['mean_jaccard'])} |"
        )
    lines += [
        "",
        f"Reviewed prompts whose production side changed: {json.dumps(r['reviewed_prompts_with_production_change'])}.",
        "",
        f"Mechanical subject_reliability flag changes vs G5: "
        f"{json.dumps(r['subject_reliability_retrospective']['flag_changes_vs_g5'])}. "
        + r["subject_reliability_retrospective"]["nature"]
        + ".",
        "",
        "## 4. G5.1-R blinded targeted review",
        "",
        f"{g['reviews']} reviews ({g['candidate_reviews']} candidates + {g['calibration_controls']} calibration "
        f"controls; calibration {g['calibration_agreeing']}/{g['calibration_controls']}). Confirmed omissions: "
        f"{g['confirmed_omissions_total']} ({g['confirmed_from_new_reviews']} from new reviews + "
        f"{g['confirmed_from_g5_adjudication_reuse']} from G5 adjudication reuse). {g['nature']}.",
        "",
        "## 5. G5.1-R.1 same-model consistency",
        "",
        f"Group B (sampled G5.1-R corrections upheld): {b['group_b_supported']}. Group A residual outcomes: "
        f"{json.dumps(b['group_a_residual_outcomes'])}; applied {json.dumps(b['group_a_applied'])}. "
        f"{b['pending_note']}. {b['nature']}.",
        "",
        "## 6. Difficult controls (Group C)",
        "",
        "| corpus/kind | n | strict pass | lenient pass | failures |",
        "|---|---|---|---|---|",
    ]
    for k, x in sorted(gc["by_corpus_kind"].items()):
        lines.append(
            f"| {k.replace('|', ' / ')} | {x['n']} | {x['strict_pass']} | {x['lenient_pass']} | {x['failures']} |"
        )
    lines += [
        "",
        f"Provenance: {gc['provenance']}.",
        "",
        "## 7. Remaining semantic uncertainty",
        "",
        "- No human validation; no cross-family model validation; G5.1-R and G5.1-R.1 used the same reviewer model.",
        "- One discovery heuristic per defect beyond the G5 regex (spaCy-sm); "
        + u["unknown"]
        + ".",
        f"- Residual spaCy-found patterns after G5.1-R.1: {json.dumps(u['residual_out_of_scope_patterns_found_by_spacy']['after_g51r1'])}.",  # noqa: E501
        "- " + u["other_subjects"] + ".",
        "",
    ]
    return "\n".join(lines)


# ============================================================================== sensitivity documentation
def sensitivity_documentation(ev: Evidence) -> dict[str, Any]:
    """Threshold definitions as implemented by ``g5.policy`` (read from the code, not redefined)."""
    g = g5c.CONFIG["sensitivity_grid"]
    spec = {"min_students": [25, 50, 100, 200], "min_exposures_per_student": [2, 5, 10],
            "min_active_days": [2, 3, 5], "min_staple_exercises": [10, 25, 50, 100]}  # fmt: skip
    g5_hist = c.read_json(G5_SAN / "proposed_eligibility_scenarios.json").get("monotonicity")
    rows = ev.sensitivity
    bank_viol = 0
    idx = {tuple(r[k] for k in SENSITIVITY_KEY): r for r in rows}
    for key, r in idx.items():
        xs = g["min_staple_exercises"]
        i = xs.index(key[3])
        if (
            i + 1 < len(xs)
            and idx[(*key[:3], xs[i + 1])]["bank_subjects_retained"] > r["bank_subjects_retained"]
        ):
            bank_viol += 1
    return {
        "schema": "c064-g52r-sensitivity-definitions-v1",
        "grid_from_g5_config": g,
        "grid_equals_specification": g == spec,
        "cells": len(rows),
        "expected_cells": len(list(product(*spec.values()))),
        "definitions_from_code": {
            "training_retained": "g5.policy._passes: support_grid[s][(e, d)] >= min_students, where "
            "support_grid[s][(e, d)] = number of training students with BOTH n >= e SLAM training exposures "
            "to s AND >= d distinct active days (joint per-student condition, inclusive >=)",
            "exposure": "one SLAM training event whose prompt carries s (a multilabel event counts once for "
            "each of its subjects; never a unique-event count)",
            "active_day": "distinct floor(days) values of the student's exposures to s (g5.longitudinal.build; "
            "day boundary = floor of the provider's fractional 'days' since the learner's first event)",
            "bank_retained": "applicable_en and staple_exercises >= min_staple_exercises, where staple_exercises "
            "= distinct STAPLE canonical exercises whose prompt carries s; independent of the SLAM axes",
            "shared_retained": "training_retained AND bank_retained AND s in the 32 provisional shared candidates",
            "coverage": "union over unique units (g5.policy.Coverage): a prompt/exercise/event/student counts "
            "once if it carries any retained subject",
            "rare": "slam_prompt_prevalence < 0.01",
            "language_specific": "not applicable to en (5 subjects)",
        },
        "documented_ambiguities": [
            "shared_candidates_retained_of_32 is the same value as shared_subjects_retained (G5 kept both "
            "columns; not a different quantity)",
            "support_grid (subject_support_grid.csv) is computed on E_LEVELS (1,2,5,10) x D_LEVELS (1,2,3,5), a "
            "superset of the sensitivity axes; the sensitivity grid reads only the (2|5|10) x (2|3|5) cells",
            "g5.policy.monotonicity checks training_subjects_retained and shared_subjects_retained only; the "
            "bank count is reported here as an EXTRA check (it depends only on min_staple_exercises), the G5 "
            "definition is not changed",
            "G5 policy scenarios use the provider label nowhere; provider_train_only_* columns of the exposure "
            "summary are provenance diagnostics only (Policy B)",
        ],
        "monotonicity_g5_definition": ev.monotonicity,
        "monotonicity_g5_historical": g5_hist,
        "extra_bank_monotonicity_violations": bank_viol,
        "status": "ANALYTICAL PROBES; no scenario or eligibility decision is made in phase 3",
    }


# ============================================================================== run
def files_fingerprint(d: Path, exclude: tuple[str, ...] = ("dependencies.json",)) -> dict[str, Any]:
    files = {
        p.name: c.sha256_file(p)
        for p in sorted(d.iterdir())
        if p.is_file() and p.name not in exclude
    }
    return {"files": files, "count": len(files), "fingerprint": fp(sorted(files.items()))}


def refresh_dependencies() -> dict[str, Any]:
    """Re-hash every phase-3 sanitized file into ``dependencies.json`` (after the stale register)."""
    path = SAN / "dependencies.json"
    deps: dict[str, Any] = c.read_json(path)
    deps["sanitized_files"] = files_fingerprint(SAN)
    deps["sanitized_files_refreshed_at"] = c.utc_now()
    g5c.write_json(path, deps)
    return deps


def _changed_cells_by_subject(rows: list[dict[str, Any]]) -> Counter[str]:
    out: Counter[str] = Counter()
    for r in rows:
        if r["changed"]:
            for s in (r["subject_id"], r["subject_b"]):
                if s:
                    out[str(s)] += 1
    return out


def run() -> dict[str, Any]:
    started = c.utc_now()
    trees_before = {k: tree_hashes(p) for k, p in HASHED_TREES.items()}
    phys_before = physical(c.STORE)
    snap_before = physical(PRE_G51R_SNAPSHOT)
    checkpoint("task0_trees_hashed_before", trees={k: len(v) for k, v in trees_before.items()},
               store_sha256=phys_before["sha256"])  # fmt: skip
    with outcome_guard.outcome_audit(), write_guard() as guard:
        # ---------------------------------------------------------------- task 1: recompute G5.2-G5.5
        logical_now = store_logical(c.STORE)
        logical_snap = store_logical(PRE_G51R_SNAPSHOT)
        scope = revision_scope(c.STORE)
        d = load_current()
        pop = population_check(d)
        if not (pop["event_sets_equal"] and pop["partition_fingerprint_matches_approved"]
                and pop["student_sets_equal"] and pop["all_project_split_train"]):  # fmt: skip
            raise RuntimeError(
                "G5 event population differs from the approved partition protocol v1"
            )
        ident = inputs_identity()
        results = c.read_json(G5_RESULTS)
        texts = prompt_texts(d)
        ev = evidence(
            d, restricted_dir=RES / "semantic_retrospective", results=results, texts=texts
        )
        ctl = evidence(with_store(d, PRE_G51R_SNAPSHOT), restricted_dir=RES / "control_pre_g51r/semantic",
                       results=results, texts=texts, label="control_pre_g51r")  # fmt: skip
        del texts
        tabs = tables(ev)
        shas = write_tables(tabs, SAN, RETROSPECTIVE_NAME, extra_columns=True)
        g5c.write_json(SAN / "incidence_patterns.json", incidence_patterns(d))
        g5c.write_json(SAN / "cross_corpus_category_check.json", cross_corpus_check(ev))
        sens_doc = sensitivity_documentation(ev)
        g5c.write_json(SAN / "sensitivity_monotonicity.json", sens_doc)
        checks = spec_checks(ev, tabs)
        g5c.write_json(SAN / "spec_checks.json", checks)
        g5c.write_json(SAN / "population_check.json", pop)
        checkpoint("task1_recompute", tables=sorted(shas), spec_checks_all_pass=checks["all_pass"],
                   sensitivity_cells=len(ev.sensitivity), monotonicity=ev.monotonicity)  # fmt: skip

        # ---------------------------------------------------------------- task 2: control + before/after
        ctl_dir = RES / "control_pre_g51r/tables"
        ctl_shas = write_tables(tables(ctl), ctl_dir)
        control = control_reproduction(ctl_dir, ctl_shas)
        g5c.write_json(SAN / "control_reproduction.json", control)
        rows, summ = before_after(scope, SAN)
        g5c.write_csv(SAN / "before_after_g5_vs_g52r.csv", rows,
                      ["table", "corpus", "key", "subject_id", "subject_b", "metric", "g5_value", "g52r_value",
                       "delta", "changed", "attribution"])  # fmt: skip
        xchk = cross_check_g51r(ev.cov)
        diff = c.read_json(c.PHASE_DIRS["phase2"] / "sanitized/partition_migration_diff.json")
        sanitized_scope = {k: v for k, v in scope.items() if k != "keys"}
        summary_doc = {
            "schema": "c064-g52r-before-after-v1",
            "comparison": "historical G5 tables (pre-remediation, data/processed/m1_1_c064_g5/sanitized, read only) "
                          "vs G5.2-R phase-3 tables (post-G5.1-R.1 annotations, partition protocol v1)",
            "partition_attribution": {
                "policy": "B (split-v1 is the only experimental partition; identical membership)",
                "students_moved": diff["students"]["moved"],
                "training_events_moved": diff["training_events"]["moved_project_split"],
                "training_events_before_after": [diff["training_events"]["before"], diff["training_events"]["after"]],
                "population_check_event_sets_equal": pop["event_sets_equal"],
                "slam_train_events_unchanged_since_g5": ident["slam_train_events_unchanged_since_g5"],
                "staple_bank_unchanged_since_g5": ident["staple_bank_unchanged_since_g5"],
                "partition_contribution_to_deltas": "null",
            },
            "annotation_attribution": {
                "revision_scope": sanitized_scope,
                "remediated_subject_by_corpus": REMEDIATED,
                "note": "the G4 revision predates G5 and is already in the G5 baseline (control reproduction); "
                        "all deltas must come from the G5.1-R (136) + G5.1-R.1 (8) remediation revisions",
            },
            "control_reproduction": {k: control[k] for k in ("byte_identical", "total", "all_byte_identical")},
            **summ,
            "verdict": "ALL_DELTAS_EXPLAINED" if summ["unexplained_cells"] == 0 and not summ["columns_removed"]
                       else "UNEXPLAINED_DELTAS_PRESENT",
            "g51r_g51r1_cross_check": xchk,
        }  # fmt: skip
        g5c.write_json(SAN / "before_after_summary.json", summary_doc)
        special = special_subjects(ev)
        by_subj = _changed_cells_by_subject(rows)
        for s in special:
            special[s]["g5_vs_g52r_changed_cells"] = by_subj.get(s, 0)
        g5c.write_json(SAN / "special_subjects_reassessment.json", special)
        checkpoint("task2_before_after", control_all_byte_identical=control["all_byte_identical"],
                   verdict=summary_doc["verdict"], cells_changed=summ["cells_changed"],
                   unexplained=summ["unexplained_cells"])  # fmt: skip

        # ---------------------------------------------------------------- task 3: reliability
        rr = reliability_reconciliation(ev, ctl)
        rr["1_original_blinded_g5_agreement"][
            "reproduced_byte_identical_from_pre_g51r_snapshot"
        ] = control["tables"]["semantic_audit_aggregates.json"]["byte_identical"]
        g5c.write_json(SAN / "reliability_reconciliation.json", rr)
        g5c.write_text(SAN / "reliability_reconciliation.md", reliability_md(rr))
        checkpoint("task3_reliability")
        opened = list(guard["opened"])
        blocked = list(guard["blocked"])
    refused = list(outcome_guard.refused_events())
    phys_after = physical(c.STORE)
    snap_after = physical(PRE_G51R_SNAPSHOT)
    trees_after = {k: tree_hashes(p) for k, p in HASHED_TREES.items()}
    trees = {
        k: {"path": rel(HASHED_TREES[k]), **tree_diff(trees_before[k], trees_after[k])}
        for k in HASHED_TREES
    }
    integrity: dict[str, Any] = {
        "trees": trees,
        "all_trees_unchanged": all(t["unchanged"] for t in trees.values()),
        "g5_directory_unchanged": trees["g5"]["unchanged"],
        "redirect": {"current": ev.redirect, "control": ctl.redirect,
                     "g5_paths_now": {"SANITIZED": rel(g5c.SANITIZED), "RESTRICTED": rel(g5c.RESTRICTED),
                                      "analyze.S": rel(analyze.S)},
                     "g5_paths_restored": g5c.SANITIZED == c.G5_OUT / "sanitized"
                     and g5c.RESTRICTED == c.G5_OUT / "restricted" and analyze.S == g5c.SANITIZED,
                     "semantic_restricted_outputs_landed_in_phase3": all(
                         (RES / sub / n).exists() for sub in ("semantic_retrospective", "control_pre_g51r/semantic")
                         for n in ("review_pairs.json", "divergences.json"))},
        "write_guard": {"protected_roots": len(protected_roots()), "blocked_write_attempts": blocked},
        "outcome_audit": {"wrapped": True, "refused_events": refused},
        "store": {"before": phys_before, "after": phys_after, "unchanged": phys_before == phys_after,
                  "expected_sha256": EXPECTED_PHYSICAL, "matches_expected": phys_before["sha256"] == EXPECTED_PHYSICAL},
        "snapshot_pre_g51r": {"before": snap_before, "after": snap_after,
                              "unchanged": snap_before["sha256"] == snap_after["sha256"]},
        "files_opened_under_data": opened,
        "forbidden_files_opened": [p for p in opened if bl.forbidden(p)],
    }  # fmt: skip
    g5c.write_json(SAN / "g5_directory_integrity.json", integrity)
    baseline = c.read_json(BASELINE)
    tax_sha = ev.d.tax.sha256
    deps = {
        "schema": SCHEMA,
        "phase": "phase3",
        "agent": "D (statistical recomputation + stale-artifact reconciliation)",
        "annotation_fingerprints": {"A1": logical_now["A1"], "A2": logical_now["A2"],
                                    "database_logical_fingerprint": logical_now["database_logical_fingerprint"],
                                    "record_revisions": logical_now["record_revisions"]},
        "store_physical_sha256": phys_before["sha256"],
        "control_snapshot_logical": logical_snap,
        "taxonomy": {"version": c.TAXONOMY_VERSION, "sha256": tax_sha, "matches_frozen": tax_sha == c.TAXONOMY_SHA256},
        "partition_protocol_fingerprint": pop["partition_semantic_fingerprint_recomputed"],
        "partition_protocol_status": pop["partition_status"],
        "baseline_fingerprint": baseline["baseline_fingerprint"],
        "baseline_fingerprint_matches_expected_prefix": str(baseline["baseline_fingerprint"]).startswith(
            EXPECTED_BASELINE_FP_PREFIX),
        "g5_config_fingerprint": g5c.config_fingerprint(),
        "inputs": ident | {"partition_training_table_sha256": pop["training_table_sha256"]},
        "code": {"head": git("rev-parse", "HEAD"),
                 "recompute_py_sha256": c.sha256_file(Path(__file__)),
                 "g52r_dir_status": git("status", "--short", "--", "src/buildarticle/data/c064/g52r").splitlines(),
                 "g5_code_status": git("status", "--short", "--", "src/buildarticle/data/c064/g5").splitlines()},
        "run": {"started_at": started, "finished_at": c.utc_now(), "python": sys.version.split()[0]},
    }  # fmt: skip
    deps["sanitized_files"] = files_fingerprint(SAN)
    g5c.write_json(SAN / "dependencies.json", deps)
    failures = [n for n, bad in (
        ("forbidden files opened", integrity["forbidden_files_opened"]),
        ("outcome audit refusals", refused),
        ("blocked writes", blocked),
        ("protected tree changed", not integrity["all_trees_unchanged"]),
        ("production store changed", not integrity["store"]["unchanged"]),
        ("production store not the expected file", not integrity["store"]["matches_expected"]),
        ("G5 output paths not restored", not integrity["redirect"]["g5_paths_restored"]),
    ) if bad]  # fmt: skip
    if failures:
        raise RuntimeError(
            f"phase-3 integrity failure ({'; '.join(failures)}); see g5_directory_integrity.json"
        )
    checkpoint("phase3_integrity_and_dependencies", all_trees_unchanged=True,
               store_sha256=phys_after["sha256"])  # fmt: skip

    # -------------------------------------------------------------------- task 4: stale reconciliation
    from buildarticle.data.c064.g52r import stale

    with outcome_guard.outcome_audit():
        stale_out = stale.run()
    deps = refresh_dependencies()
    checkpoint("task4_stale", dispositions=stale_out["summary"]["by_disposition"])
    return {"evidence": ev, "summary": summary_doc, "control": control, "integrity": integrity, "deps": deps,
            "checks": checks, "reliability": rr, "shas": shas, "stale": stale_out["summary"],
            "sensitivity": sens_doc}  # fmt: skip


def headline(out: Mapping[str, Any]) -> dict[str, Any]:
    ev: Evidence = out["evidence"]
    cov = {r["subject_id"]: r for r in ev.cov}
    conc = {r["subject_id"]: r for r in ev.summ["concentration"]}
    tense = sorted(s for s in ev.d.tax.ids if s.startswith("tense_aspect."))
    dens = ev.dist
    s = out["summary"]
    return {
        "label_density_mean": {k: dens[f"label_density_{k}"]["mean"] for k in
                               ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt", "STAPLE_exercise")},
        "multilabel_share": {k: dens[f"label_density_{k}"]["multilabel_share"] for k in
                             ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt", "STAPLE_exercise")},
        "remediated": {f"{FIA}@SLAM": {k: cov[FIA][k] for k in ("slam_prompts", "slam_exercises", "slam_events",
                                                               "slam_students")},
                       f"{PNA}@STAPLE": {k: cov[PNA][k] for k in ("staple_prompts", "staple_exercises")}},
        "tense_concentration": {t: {"n_eff": conc[t]["n_eff_concentration"], "top10": conc[t]["top10pct_students_share"]}
                                for t in tense},
        "redundancy_flags": len(ev.flags),
        "limited_diversity": [x["subject_id"] for x in ev.limited],
        "rank": {x["level"]: [x["rank"], x["observed_columns"]] for x in ev.spectra},
        "cross_corpus": cross_corpus_check(ev)["actual"],
        "sensitivity": {"cells": len(ev.sensitivity), "monotonicity": ev.monotonicity},
        "before_after": {k: s[k] for k in ("cells_compared", "cells_changed", "by_attribution", "unexplained_cells",
                                            "verdict")},
        "control_all_byte_identical": out["control"]["all_byte_identical"],
        "trees_unchanged": out["integrity"]["all_trees_unchanged"],
        "store_unchanged": out["integrity"]["store"]["unchanged"],
        "spec_checks_all_pass": out["checks"]["all_pass"],
        "stale": out["stale"],
        "sanitized_files_fingerprint": out["deps"]["sanitized_files"]["fingerprint"],
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    out = run()
    print(json.dumps(headline(out), indent=1, default=str))
    ok = (out["summary"]["verdict"] == "ALL_DELTAS_EXPLAINED" and out["control"]["all_byte_identical"]
          and out["checks"]["all_pass"])  # fmt: skip
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
