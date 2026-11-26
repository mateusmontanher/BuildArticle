"""G5.2-R Phase 4 (Agent D): reconciliation of the G5.1-R.1 downstream stale register.

    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.stale

Reads the 55-row register ``data/processed/m1_1_c064_g51r1/sanitized/downstream_stale_register.csv``
(read only) and writes ``phase3/sanitized/stale_reconciliation_register.csv`` plus
``stale_reconciliation_summary.json``. Every row gets one disposition:

* ``REGENERATED``: a current replacement exists whose dependency fingerprints (annotation state,
  partition protocol, taxonomy) equal the live production store / approved protocol;
* ``SUPERSEDED``: replaced by a different current artefact (named in ``replacement_path``);
* ``HISTORICAL_ONLY``: a record of a past gate (bundles, manifests, historical narratives and
  verification records); valid for its time, never edited, never used for current values;
* ``DEFERRED_WITH_JUSTIFICATION``: not needed for the eligibility decision; justification given;
* ``STILL_STALE``: a planned replacement is missing or its dependency fingerprints do not match;
* ``PENDING_PHASE5``: eligibility/scenario/policy/matrix artefacts planned under
  ``phase5/sanitized/<name>``. Re-running this module after phase 5 flips them to
  ``REGENERATED`` when the file exists and ``phase5/sanitized/dependencies.json`` carries
  matching dependency fingerprints (keys listed in :data:`DEPENDENCY_KEYS`), or to
  ``STILL_STALE`` when it exists with mismatching fingerprints.

Sanitized output only (paths, hashes, statuses). Nothing outside ``phase3/`` is written.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g52r import common as c
from buildarticle.data.c064.g52r import recompute as rc

REGISTER = c.ROOT / "data/processed/m1_1_c064_g51r1/sanitized/downstream_stale_register.csv"
P3_SAN = c.PHASE_DIRS["phase3"] / "sanitized"
P5_SAN = c.PHASE_DIRS["phase5"] / "sanitized"
OUT_CSV = P3_SAN / "stale_reconciliation_register.csv"
OUT_JSON = P3_SAN / "stale_reconciliation_summary.json"
EXPECTED_ROWS = 55
EXPECTED_STALE = 41

DISPOSITIONS = (
    "REGENERATED",
    "SUPERSEDED",
    "HISTORICAL_ONLY",
    "DEFERRED_WITH_JUSTIFICATION",
    "STILL_STALE",
    "PENDING_PHASE5",
)
# Dotted keys of a ``dependencies.json`` that must be equal to the current state.
DEPENDENCY_KEYS = (
    "annotation_fingerprints.A1.record_fingerprint",
    "annotation_fingerprints.A1.subject_set_fingerprint",
    "annotation_fingerprints.A2.record_fingerprint",
    "annotation_fingerprints.A2.subject_set_fingerprint",
    "partition_protocol_fingerprint",
    "taxonomy.sha256",
)
G5_SAN_REL = "data/processed/m1_1_c064_g5/sanitized/"
G51R_SAN_REL = "data/processed/m1_1_c064_g51r/sanitized/"

# G5 tables regenerated in phase 3 (G5 name -> phase-3 name).
REGENERATED_IN_PHASE3 = {t: rc.RETROSPECTIVE_NAME.get(t, t) for t in rc.G5_TABLES}
# ... of which these are reliability tables re-derived retrospectively: listed as SUPERSEDED (the
# G5 originals stay the citable blinded estimate; the phase-3 files are retrospective).
RETROSPECTIVE = set(rc.RETROSPECTIVE_NAME)
PHASE5 = ("proposed_eligibility_scenarios.json", "subject_decision_matrix.csv")
A1_ONLY = {
    "student_subject_exposure_summary.csv", "exposure_concentration.csv", "temporal_support.csv",
    "horizon_exposure_support.csv", "cooccurrence_SLAM_event.csv", "cooccurrence_SLAM_exercise.csv",
    "cooccurrence_SLAM_prompt.csv", "multilabel_attribution_risk.csv", "subject_support_grid.csv",
    "longitudinal_meta.json",
}  # fmt: skip
A2_ONLY = {"cooccurrence_STAPLE_exercise.csv", "cooccurrence_STAPLE_prompt.csv"}
# SLAM tables built on the training-event population (therefore on the partition protocol).
NO_PARTITION = A2_ONLY | {
    "semantic_audit_aggregates.json", "semantic_audit_per_subject.csv", "subject_reliability.csv",
    "semantic_review_pairs_sanitized.csv", "semantic_divergences_sanitized.csv",
    "proposed_corrections_sanitized.csv", "semantic_pattern_exposure.csv",
}  # fmt: skip
EXPLICIT: dict[str, tuple[str, str | None, str]] = {
    # artefact (repo-relative) -> (disposition, replacement, justification)
    G5_SAN_REL + "semantic_review_pairs_sanitized.csv": (
        "HISTORICAL_ONLY",
        "data/processed/m1_1_c064_g52r/phase3/sanitized/reliability_reconciliation.json",
        "opaque per-prompt record of the blinded G5 review at G5 time; the production side of the changed "
        "pairs is reconciled in aggregate (reliability_reconciliation section 3); row-level retrospective pairs "
        "stay restricted (phase3/restricted/semantic_retrospective)",
    ),
    G5_SAN_REL + "semantic_divergences_sanitized.csv": (
        "HISTORICAL_ONLY",
        "data/processed/m1_1_c064_g52r/phase3/sanitized/reliability_reconciliation.json",
        "record of the G5 divergences and their adjudication; resolution by the remediation is summarised in "
        "reliability_reconciliation sections 2-3",
    ),
    G5_SAN_REL + "proposed_corrections_sanitized.csv": (
        "HISTORICAL_ONLY",
        "data/processed/m1_1_c064_g52r/phase3/sanitized/reliability_reconciliation.json",
        "proposal record (PROPOSED_NOT_APPLIED at G5 time); applied/not-applied status per proposal is "
        "reconciled in reliability_reconciliation section 2",
    ),
    G5_SAN_REL + "RELATORIO_G5_pt-BR.md": (
        "HISTORICAL_ONLY",
        None,
        "G5 narrative of a past gate; not edited; current figures are the phase-3 tables (the G5.2-R report "
        "is the orchestrator's document)",
    ),
    G5_SAN_REL + "figures": (
        "DEFERRED_WITH_JUSTIFICATION",
        None,
        "presentation only (fig01-fig09 drawn from the G5 tables); not an input of the eligibility decision; "
        "can be redrawn from the phase-3 tables when the G5.2-R report needs them",
    ),
    G5_SAN_REL + "semantic_reliability_rule.json": (
        "HISTORICAL_ONLY",
        None,
        "rule text unchanged; re-applied mechanically in phase 3",
    ),
    "data/processed/m1_1_c064_scale/final/analysis": (
        "SUPERSEDED",
        "data/processed/m1_1_c064_g52r/phase3/sanitized/subject_coverage.csv",
        "scale/G4 annotation analysis of a past gate (pre-remediation counts); current per-subject counts are "
        "the phase-3 subject_coverage/distribution_summary tables",
    ),
    G51R_SAN_REL + "before_after_statistics.json": (
        "SUPERSEDED",
        "data/processed/m1_1_c064_g51r1/sanitized/before_after_statistics.json",
        "G5.1-R after-state superseded by the G5.1-R.1 after-state (current) and the phase-3 G5-vs-G5.2-R "
        "comparison (before_after_summary.json)",
    ),
    G51R_SAN_REL + "before_after_subject_statistics.csv": (
        "SUPERSEDED",
        "data/processed/m1_1_c064_g51r1/sanitized/before_after_subject_statistics.csv",
        "G5.1-R per-subject after-state superseded by G5.1-R.1 (current; cross-checked in phase 3)",
    ),
    G51R_SAN_REL + "post_remediation_audit.json": (
        "SUPERSEDED",
        "data/processed/m1_1_c064_g51r1/sanitized/post_audit.json",
        "137-revision state superseded by the 145-revision G5.1-R.1 post audit",
    ),
    G51R_SAN_REL + "independent_qa_post_promotion.json": (
        "HISTORICAL_ONLY",
        "data/processed/m1_1_c064_g51r1/sanitized/independent_qa_post_promotion.json",
        "QA of the 137-revision state (true for its time); the 145-revision state has its own QA",
    ),
}


@dataclass(frozen=True)
class Plan:
    disposition: str
    replacement: str | None
    justification: str
    annotation_dependency: str
    partition_dependency: str


def _get(doc: Mapping[str, Any], dotted: str) -> Any:
    cur: Any = doc
    for part in dotted.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return None
        cur = cur[part]
    return cur


def dependency_mismatches(current: Mapping[str, Any], candidate: Mapping[str, Any],
                          keys: Sequence[str] = DEPENDENCY_KEYS) -> list[str]:  # fmt: skip
    """Keys whose value differs between the current state and a replacement's dependencies."""
    return [k for k in keys if _get(current, k) is None or _get(current, k) != _get(candidate, k)]


def annotation_dependency(name: str, depends: bool) -> str:
    if not depends:
        return "none"
    if name in A1_ONLY:
        return "A1 (SLAM)"
    if name in A2_ONLY:
        return "A2 (STAPLE)"
    return "A1+A2"


def plan_row(row: Mapping[str, str]) -> Plan:
    """Planned disposition of one register row (pure; existence/fingerprints are checked later)."""
    art = row["artefact"]
    name = art.rstrip("/").rsplit("/", 1)[-1]
    depends = row["depends_on_corrected_annotations"] == "true"
    ann = annotation_dependency(name, depends or name in REGENERATED_IN_PHASE3)
    part = "none"
    if art.startswith(G5_SAN_REL) and ann != "none" and name not in NO_PARTITION:
        part = "training-event population (partition protocol v1; Policy B, 0 moved)"
    if art in EXPLICIT:
        disp, repl, why = EXPLICIT[art]
        return Plan(disp, repl, why, ann, part)
    if art.startswith(G5_SAN_REL) and name in PHASE5:
        return Plan("PENDING_PHASE5", f"data/processed/m1_1_c064_g52r/phase5/sanitized/{name}",
                    "eligibility/scenario/matrix artefact: regenerated by Agent E (g5.policy.run with "
                    "recompute.evidence + redirect_g5_outputs) after Researcher Gate 2 inputs", ann, part)  # fmt: skip
    if art.startswith(G5_SAN_REL) and name in REGENERATED_IN_PHASE3:
        new = f"data/processed/m1_1_c064_g52r/phase3/sanitized/{REGENERATED_IN_PHASE3[name]}"
        if name in RETROSPECTIVE:
            return Plan("SUPERSEDED", new,
                        "retrospective re-derivation (frozen G5 review vs CURRENT production); the G5 original "
                        "remains the citable blinded estimate; see reliability_reconciliation", ann, part)  # fmt: skip
        return Plan("REGENERATED", new, "recomputed with the G5 implementation on the post-G5.1-R.1 store and "
                    "the protocol-v1 training population", ann, part)  # fmt: skip
    if art.startswith(("data/reports/", "data/manifests/")):
        return Plan("HISTORICAL_ONLY", None, "bundle/manifest of a past gate: immutable record of that gate; "
                    "the G5.2-R bundle/manifest are the orchestrator's", ann, part)  # fmt: skip
    if row["status"] == "VALID_HISTORICAL":
        return Plan(
            "HISTORICAL_ONLY", None, f"valid historical record ({row['dependency']})", ann, part
        )
    return Plan("STILL_STALE", None, "no replacement planned (unclassified)", ann, part)


def artefact_sha256(path: Path) -> str | None:
    """sha256 of a file, or a fingerprint of a directory (sorted relative path -> sha256)."""
    if path.is_file():
        return c.sha256_file(path)
    if path.is_dir():
        return rc.fp(sorted(rc.tree_hashes(path).items()))
    return None


def finalise(plan: Plan, row: Mapping[str, str], current: Mapping[str, Any] | None,
             phase3_deps: Mapping[str, Any] | None, phase5_deps: Mapping[str, Any] | None,
             root: Path = c.ROOT) -> dict[str, Any]:  # fmt: skip
    """Resolve the planned disposition against what exists on disk and the dependency fingerprints."""
    art = row["artefact"]
    disp = plan.disposition
    note = plan.justification
    new_sha = None
    deps_fp: dict[str, Any] = {}
    if plan.replacement:
        repl = root / plan.replacement
        new_sha = artefact_sha256(repl)
        in_p3 = plan.replacement.startswith("data/processed/m1_1_c064_g52r/phase3/")
        in_p5 = plan.replacement.startswith("data/processed/m1_1_c064_g52r/phase5/")
        deps = phase3_deps if in_p3 else phase5_deps if in_p5 else None
        if in_p3 or in_p5:
            mism = (["no current state"] if current is None else
                    ["no dependencies.json"] if deps is None else dependency_mismatches(current, deps))  # fmt: skip
            deps_fp = {k: _get(deps, k) for k in DEPENDENCY_KEYS} if deps else {}
            if disp == "PENDING_PHASE5":
                if new_sha is not None and not mism:
                    disp, note = (
                        "REGENERATED",
                        note + "; phase-5 file present with matching dependencies",
                    )
                elif new_sha is not None:
                    disp, note = (
                        "STILL_STALE",
                        note + f"; phase-5 file present but dependencies differ: {mism}",
                    )
            elif disp in ("REGENERATED", "SUPERSEDED") and (new_sha is None or mism):
                disp = "STILL_STALE"
                note += f"; replacement missing or dependencies differ: {mism if new_sha else 'missing'}"
    orig_sha = artefact_sha256(root / art)
    return {
        "original_artefact": art,
        "original_exists": orig_sha is not None,
        "original_status": row["status"],
        "registered_by": row["registered_by"],
        "reason": row["dependency"],
        "annotation_dependency": plan.annotation_dependency,
        "partition_dependency": plan.partition_dependency,
        "recompute_required": row["status"] == "STALE" and plan.annotation_dependency != "none",
        "replacement_path": plan.replacement,
        "original_sha256": orig_sha,
        "new_sha256": new_sha,
        "content_identical_to_original": (orig_sha == new_sha) if (orig_sha and new_sha) else None,
        "dependency_fingerprints": deps_fp,
        "disposition": disp,
        "justification": note,
    }


ELIGIBILITY_INPUTS = (
    "subject_coverage.csv", "student_subject_exposure_summary.csv", "temporal_support.csv",
    "exposure_concentration.csv", "horizon_exposure_support.csv", "subject_support_grid.csv",
    "sensitivity_analysis.csv", "sensitivity_monotonicity.json", "multilabel_attribution_risk.csv",
    "redundancy_flags.csv", "cross_corpus_compatibility.csv", "subject_reliability_retrospective.csv",
    "reliability_reconciliation.json", "special_subjects_reassessment.json",
)  # fmt: skip


def eligibility_inputs(current: Mapping[str, Any] | None, phase3_deps: Mapping[str, Any] | None,
                       phase5_deps: Mapping[str, Any] | None) -> list[dict[str, Any]]:  # fmt: skip
    p3_ok = bool(current and phase3_deps and not dependency_mismatches(current, phase3_deps))
    p5_ok = bool(current and phase5_deps and not dependency_mismatches(current, phase5_deps))
    out = [{"artefact": rc.rel(P3_SAN / n), "role": "phase-3 evidence",
            "currency": ("CURRENT" if p3_ok else "STALE_DEPENDENCIES") if (P3_SAN / n).exists() else "MISSING"}
           for n in ELIGIBILITY_INPUTS]  # fmt: skip
    out.append(
        {
            "artefact": "data/manifests/c064_g52r_partition_protocol_v1.json",
            "role": "partition protocol",
            "currency": "CURRENT (APPROVED_POLICY_B)" if current else "UNKNOWN",
        }
    )
    for n in PHASE5:
        p = P5_SAN / n
        out.append(
            {
                "artefact": rc.rel(p),
                "role": "phase-5 decision artefact",
                "currency": "PENDING_PHASE5"
                if not p.exists()
                else ("CURRENT" if p5_ok else "STALE_DEPENDENCIES"),
            }
        )
    return out


def current_state() -> dict[str, Any]:
    """Live dependency values: production store logical fingerprints, protocol fp, taxonomy sha."""
    from buildarticle.data.c064.g52r import partition as pt

    logical = rc.store_logical(c.STORE)
    man = c.read_json(pt.MANIFEST)
    return {
        "annotation_fingerprints": {"A1": logical["A1"], "A2": logical["A2"]},
        "partition_protocol_fingerprint": pt.semantic_fingerprint(man),
        "taxonomy": {"sha256": c.TAXONOMY_SHA256},
    }


def run() -> dict[str, Any]:
    rows = rc.read_csv(REGISTER)
    if len(rows) != EXPECTED_ROWS or sum(r["status"] == "STALE" for r in rows) != EXPECTED_STALE:
        raise RuntimeError("stale register is not the expected 55 rows / 41 STALE")
    current = current_state()
    p3 = P3_SAN / "dependencies.json"
    p5 = P5_SAN / "dependencies.json"
    p3_deps = c.read_json(p3) if p3.exists() else None
    p5_deps = c.read_json(p5) if p5.exists() else None
    out = [finalise(plan_row(r), r, current, p3_deps, p5_deps) for r in rows]
    g5c.write_csv(OUT_CSV, out)
    by_disp = Counter(r["disposition"] for r in out)
    by_orig = Counter(f"{r['original_status']}->{r['disposition']}" for r in out)
    summary = {
        "schema": "c064-g52r-stale-reconciliation-v1",
        "register": rc.rel(REGISTER),
        "register_sha256": c.sha256_file(REGISTER),
        "rows": len(out),
        "original_stale": sum(r["original_status"] == "STALE" for r in out),
        "by_disposition": {k: by_disp.get(k, 0) for k in DISPOSITIONS},
        "by_original_status_and_disposition": dict(sorted(by_orig.items())),
        "still_stale": [r["original_artefact"] for r in out if r["disposition"] == "STILL_STALE"],
        "pending_phase5": [r["replacement_path"] for r in out if r["disposition"] == "PENDING_PHASE5"],
        "dependency_keys_checked": list(DEPENDENCY_KEYS),
        "current_state": current,
        "phase3_dependencies_mismatches": dependency_mismatches(current, p3_deps) if p3_deps else ["missing"],
        "phase5_dependencies_present": p5_deps is not None,
        "eligibility_decision_inputs": eligibility_inputs(current, p3_deps, p5_deps),
        "rerun": "python -m buildarticle.data.c064.g52r.stale after phase 5 flips PENDING_PHASE5 rows whose "
                 "phase5/sanitized/<name> exists and whose phase5/sanitized/dependencies.json matches "
                 "DEPENDENCY_KEYS",
        "generated_at": c.utc_now(),
    }  # fmt: skip
    g5c.write_json(OUT_JSON, summary)
    return {"rows": out, "summary": summary}


def main(argv: list[str] | None = None) -> int:
    with outcome_guard.outcome_audit(), rc.write_guard():
        res = run()
        if (P3_SAN / "dependencies.json").exists():
            rc.refresh_dependencies()
    s = res["summary"]
    print(
        {"rows": s["rows"], "by_disposition": s["by_disposition"], "still_stale": s["still_stale"]}
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
