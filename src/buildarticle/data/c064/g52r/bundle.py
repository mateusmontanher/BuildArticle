"""G5.2-R sanitized execution manifest and reproducibility bundle (Agent G).

    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.bundle manifest
    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.bundle bundle --final-commit <commit>

``manifest`` writes the tracked, sanitized execution manifest
``data/manifests/c064_g52r_partition_and_eligibility_manifest.json``: statuses, researcher decisions,
fingerprints and counts read from the phase outputs, the two frozen manifests and the independent QA
(no student id, prompt key, event id or outcome). Its semantic fingerprint covers everything except
``semantic_fingerprint``, ``operational`` and ``bundle``.

``bundle`` stages the sanitized phase outputs (``phase0``, ``phase1``, ``phase2``, ``phase3``,
``phase5``, ``residual``; never ``restricted/``; the sanitized C0.6.3 replacement ZIP is referenced
by sha256 only), the QA outputs, the two researcher gate records, the orchestration manifest, the
two frozen manifests, ADR-0022, the implementation doc and the pt-BR report, plus ``README_FIRST.md``
and a ``manifest.json`` listing every member's sha256 and the final commit. Before anything is
written it scans every member against the actual restricted values (production-store prompt keys,
split-v1 student refs and group keys, C0.6.3 slice student-ref prefixes, SLAM event ids, absolute
paths, outcome-like CSV columns) and refuses on any hit. The ZIP is deterministic (fixed timestamp,
sorted members, fixed compression) and is built twice in memory to prove it. The result is recorded
in the tracked manifest's ``bundle`` block. The whole run executes inside
``outcome_guard.outcome_audit()``; the production store is opened ``mode=ro`` and its sha256 is
checked before and after.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g52r import common as c

MANIFEST = c.ROOT / "data/manifests/c064_g52r_partition_and_eligibility_manifest.json"
PROTOCOL = c.ROOT / "data/manifests/c064_g52r_partition_protocol_v1.json"
POLICY = c.ROOT / "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json"
ADR = c.ROOT / "docs/adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md"
ADR_INDEX = c.ROOT / "docs/adr/README.md"
IMPL_DOC = c.ROOT / "docs/m1_1_c064_g52r_implementation.md"
REPORT = c.ROOT / "data/reports/m1_1_c064_G52R_RELATORIO_pt-BR.md"
RESULT = c.OUT / "bundle_result.json"
GATE1 = c.OUT / "phase1" / "researcher_gate1_answer.txt"
GATE2 = c.OUT / "phase5" / "researcher_gate2_answer.txt"
C063_SANITIZED = c.OUT / "residual/sanitized/m1_1_c063_PRESENCE_REVIEW_BUNDLE_SANITIZED.zip"
C063_SLICE_REFS = c.OUT / "residual/restricted/c063_slice_students.csv"
SANITIZED_PHASES = ("phase0", "phase1", "phase2", "phase3", "phase5", "residual")
QA_FILES = ("independent_qa.json", "independent_qa.md", "quality_gates.txt")
ZIP_TIME = (2026, 11, 26, 0, 0, 0)
FP_EXCLUDED = ("semantic_fingerprint", "operational", "bundle")
FP_SERIALIZATION = (
    "sha256 over UTF-8 json.dumps(manifest without ['semantic_fingerprint', 'operational', "
    "'bundle'], sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)"
)
COMMITS = [
    {"commit": "766a7c2", "scope": "phases 0-2 (baseline, partition reconciliation, protocol v1); "
     "PARTIAL checkpoint after the usage-limit interruption"},
    {"commit": "a0a2623", "scope": "residual outcome-access remediation (R2, R3)"},
    {"commit": "0e5bad3", "scope": "phases 3-4 (G5 recomputation under Policy B, stale register)"},
    {"commit": "17c60f3", "scope": "phase 5 (preliminary eligibility, PROPOSED_NOT_FROZEN)"},
    {"commit": "a09f921", "scope": "Researcher Gate 2 freeze (PRELIMINARY_FROZEN)"},
    {"commit": "e013b45", "scope": "phase 6 independent QA verifier (126/126 PASS)"},
]  # fmt: skip

# Restricted-value patterns (same ideas as the G5.2-R QA SAN.01 check).
HEX64 = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
HEX32 = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
HEX8 = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}(?![0-9a-f])")
EVENT_ID = re.compile(r"slam\.[a-z]{2}_[a-z]{2}\.a\.[A-Za-z0-9_\-]{4,}")
ABS_PATH = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]:(?:\\\\|\\|/)(?=[A-Za-z])|(?<![A-Za-z0-9.])/(?:Users|home)/"
)
OUTCOME_COLUMN_WORDS = ("outcome", "label", "correct", "answer")
ANNOTATION_VOCABULARY = ("multilabel", "label_tier", "label_density", "single_label", "co_labels")


# ----------------------------------------------------------------------------------- helpers
def rel(p: Path) -> str:
    return p.relative_to(c.ROOT).as_posix()


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def semantic_fingerprint(doc: dict[str, Any]) -> str:
    body = {k: v for k, v in doc.items() if k not in FP_EXCLUDED}
    text = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return c.sha256_text(text)


def git_head() -> str:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=c.ROOT, capture_output=True, text=True,
                       check=False)  # fmt: skip
    return r.stdout.strip()


class Sources:
    """Every sanitized input of the manifest, read once."""

    def __init__(self) -> None:
        o = c.OUT
        self.orch = c.read_json(c.ORCHESTRATION_MANIFEST)
        self.baseline = c.read_json(o / "phase0/sanitized/baseline_audit.json")
        self.reconciliation = c.read_json(
            o / "phase1/sanitized/partition_contract_reconciliation.json"
        )
        self.access_audit = c.read_json(o / "phase1/sanitized/outcome_access_audit.json")
        self.diff = c.read_json(o / "phase2/sanitized/partition_migration_diff.json")
        self.invariants = c.read_json(o / "phase2/sanitized/partition_invariants.json")
        self.rollback = c.read_json(o / "phase2/sanitized/partition_rollback_check.json")
        self.before_after = c.read_json(o / "phase3/sanitized/before_after_summary.json")
        self.sensitivity = c.read_json(o / "phase3/sanitized/sensitivity_monotonicity.json")
        self.stale = c.read_json(o / "phase3/sanitized/stale_reconciliation_summary.json")
        self.p3deps = c.read_json(o / "phase3/sanitized/dependencies.json")
        self.p5deps = c.read_json(o / "phase5/sanitized/dependencies.json")
        self.membership = c.read_json(
            o / "phase5/sanitized/scenario_membership_by_reliability_input.json"
        )
        self.inventory = c.read_json(o / "residual/sanitized/outcome_source_inventory.json")
        self.c063 = c.read_json(o / "residual/sanitized/c063_bundle_investigation.json")
        self.qa = c.read_json(o / "qa/independent_qa.json")
        self.protocol = c.read_json(PROTOCOL)
        self.policy = c.read_json(POLICY)
        self.qa_status = {x["id"]: x["status"] for x in self.qa["checks"]}

    def qa_pass(self, *prefixes: str) -> dict[str, Any]:
        ids = sorted(i for i in self.qa_status if any(i == p or i.startswith(p + ".") or
                                                      (p.endswith("*") and i.startswith(p[:-1]))
                                                      for p in prefixes))  # fmt: skip
        return {
            "checks": ids,
            "all_pass": bool(ids) and all(self.qa_status[i] == "PASS" for i in ids),
        }


# ----------------------------------------------------------------------------------- manifest
def dod(s: Sources, gate1_sha: str, gate2_sha: str) -> dict[str, dict[str, Any]]:
    """Definition-of-Done items: direct checks on the sources plus the QA checks that cover them."""
    appr = s.policy["researcher_approval"]
    stale = s.stale["by_disposition"]
    adr_row = next((ln for ln in ADR_INDEX.read_text(encoding="utf-8").splitlines()
                    if ADR.name in ln), "")  # fmt: skip
    docs = [p for p in (IMPL_DOC, REPORT) if p.exists()]
    docs_text = "\n".join(p.read_text(encoding="utf-8") for p in docs)
    items: dict[str, tuple[dict[str, bool], tuple[str, ...]]] = {
        "01_partition_contradiction_investigated": ({
            "reconciliation_has_contradiction": "contradiction" in s.reconciliation,
            "outcome_access_audit_rows_14": len(s.access_audit["rows"]) == 14,
            "residual_risks_listed": len(s.access_audit["residual_risks"]) == 7,
        }, ()),
        "02_partition_policy_approved": ({
            "protocol_status_APPROVED_POLICY_B": s.protocol["status"] == "APPROVED_POLICY_B",
            "gate1_record_sha_matches_protocol": gate1_sha == s.protocol["researcher_decision"]["sha256"],
            "gate1_decision_POLICY_B": s.orch["phases"]["researcher_gate_1"]["decision"] == "POLICY_B_APPROVED",
        }, ("P.20",)),
        "03_partition_implemented_and_independently_verified": ({
            "invariants_14_of_14": s.invariants["summary"] == {"fail": 0, "pass": 14, "total": 14},
            "rollback_check_PASS": s.rollback["status"] == "PASS",
            "students_moved_0": s.diff["students"]["moved"] == 0,
            "training_events_moved_0": s.diff["training_events"]["moved_project_split"] == 0,
        }, ("P.*",)),
        "04_g5_evidence_recomputed": ({
            "all_deltas_explained": s.before_after["verdict"] == "ALL_DELTAS_EXPLAINED",
            "unexplained_cells_0": s.before_after["unexplained_cells"] == 0,
            "control_25_byte_identical": s.before_after["control_reproduction"]["all_byte_identical"],
        }, ("ST.*", "R.20", "R.21")),
        "05_eligibility_artefacts_current": ({
            "still_stale_0": stale["STILL_STALE"] == 0,
            "pending_phase5_0": stale["PENDING_PHASE5"] == 0,
            "phase5_protocol_fp_current": s.p5deps["partition_protocol_fingerprint"]
            == s.protocol["semantic_fingerprint"]["value"],
        }, ("R.01", "R.02", "R.03", "R.04", "R.05", "R.06", "R.07", "R.10", "R.19")),
        "06_all_38_subjects_have_dispositions": ({
            "dispositions_38": len(s.policy["dispositions"]) == 38,
            "categories_partition_38": sum(s.policy["counts"][k] for k in (
                "shared", "slam_only", "bank_only", "review", "insufficient")) == 38,
        }, ("R.16",)),
        "07_preliminary_policy_approved": ({
            "approval_APPROVED": appr["decision"] == "APPROVED",
            "approved_fp_equals_draft_fp": appr["approved_semantic_fingerprint"]
            == s.policy["semantic_fingerprint"]["draft_value"],
            "gate2_record_sha_matches": gate2_sha == appr["verbatim_answer_sha256"],
        }, ("R.14", "R.15")),
        "08_policy_versioned_and_frozen": ({
            "status_PRELIMINARY_FROZEN": s.policy["status"] == "PRELIMINARY_FROZEN",
            "non_definitive_framing": len(s.policy["does_not_establish"]) == 3,
        }, ("R.12", "R.13", "R.18", "SCI.05")),
        "09_independent_qa_pass": ({
            "verdict_PASS": s.qa["summary"]["verdict"] == "PASS",
            "126_of_126": s.qa["summary"] == {"checks": 126, "pass": 126, "fail": 0, "verdict": "PASS"},
        }, ()),
        "10_quality_gates_pass": ({
            name: g["exit"] == 0 for name, g in s.qa["meta"]["quality_gates"].items()
            if isinstance(g, dict)
        }, ("QG.*",)),
        "11_documentation_reflects_decisions": ({
            "adr_0022_accepted": "Accepted" in ADR.read_text(encoding="utf-8").split("\n", 4)[2],
            "adr_index_row_accepted": "Accepted" in adr_row,
            "implementation_doc_and_report_present": len(docs) == 2,
            "docs_state_policy_b_and_scenario_b": "Policy B" in docs_text and "B_intermediate" in docs_text,
        }, ()),
        "12_population_b_and_outcomes_untouched": ({
            "population_b_deferred": s.protocol["contract"]["invariants"]["I6_population_b"].startswith(
                "DEFERRED"),
            "no_outcome_values_read_by_residual": "no outcome value read" in s.inventory["method"],
        }, ("A.10", "S0.03", "SCI.01", "SCI.02", "SCI.03", "SCI.04", "SCI.06", "RES.*", "C63.*")),
    }  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for name, (direct, qa_ids) in items.items():
        q = s.qa_pass(*qa_ids) if qa_ids else {"checks": [], "all_pass": True}
        out[name] = {"direct": direct, "qa": q, "holds": all(direct.values()) and q["all_pass"]}
    return out


def build_manifest() -> dict[str, Any]:
    s = Sources()
    gate1_sha, gate2_sha = c.sha256_file(GATE1), c.sha256_file(GATE2)
    items = dod(s, gate1_sha, gate2_sha)
    complete = all(v["holds"] for v in items.values())
    p = s.policy
    appr = p["researcher_approval"]
    deps = p["dependencies"]
    ba = s.before_after
    inv = s.inventory["summary"]
    c063 = s.c063
    qmeta = s.qa["meta"]["quality_gates"]
    doc: dict[str, Any] = {
        "schema": "c064-g52r-partition-and-eligibility-manifest-v1",
        "gate": "C0.6.4 G5.2-R",
        "title": "Partition resolution and preliminary subject eligibility (source-only, outcome-free)",
        "status": "COMPLETE" if complete else "PARTIAL",
        "definition_of_done": items,
        "phases": {
            "phase0_baseline": {"status": "COMPLETE", "checks": s.orch["phases"]["phase0_baseline"]["checks"],
                                "baseline_fingerprint": s.baseline["baseline_fingerprint"]},
            "phase1_partition_investigation": {"status": "COMPLETE", "recommendation":
                                               "C (B + provider strata + provider-train-only sensitivity run)",
                                               "outcome_access_audit_rows": 14},
            "phase2_partition_implementation": {"status": "COMPLETE", "invariants": "14/14 PASS",
                                                "rollback_check": s.rollback["status"]},
            "residual_outcome_access_remediation": {"status": "COMPLETE",
                                                    "enforcement": "application-level only; filesystem-level "
                                                    "not applied (out of scope)"},
            "phase3_recompute": {"status": "COMPLETE", "interrupted_draft_decision": "REPAIR (16 findings)"},
            "phase4_stale_reconciliation": {"status": "COMPLETE"},
            "phase5_eligibility": {"status": p["status"]},
            "phase6_independent_qa": {"status": s.qa["summary"]["verdict"]},
            "phase7_documentation": {"status": "COMPLETE" if items[
                "11_documentation_reflects_decisions"]["holds"] else "RUNNING"},
        },
        "interruption": {
            "cause": "account weekly usage limit (HTTP 429) during phase 3 of the first run",
            "checkpoint_commit": "766a7c2",
            "partial_draft": "data/processed/m1_1_c064_g52r/recompute_PARTIAL_agentD.py.txt (quarantined, "
                             "not importable, kept unchanged as evidence)",
            "resume_review": "REPAIR (16 findings, phase3/sanitized/partial_draft_review.md)",
        },
        "decisions": {
            "researcher_gate_1": {
                "decision": "POLICY_B_APPROVED",
                "policy": "B: project-defined student-disjoint longitudinal benchmark (split-v1 only)",
                "agent_recommendation": "C (B + provider strata + provider-train-only sensitivity run)",
                "not_adopted_from_C": s.protocol["contract"]["decision"]["not_adopted_from_C"],
                "m1_outcome_guard": "APPROVED",
                "decided_utc": s.orch["phases"]["researcher_gate_1"]["decided_utc"],
                "record": rel(GATE1), "record_sha256": gate1_sha,
                "adr": "docs/adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md (Accepted)",
            },
            "researcher_gate_2": {
                "decision": appr["decision"],
                "decisions": appr["decisions"],
                "approved_at": appr["approved_at"],
                "approved_semantic_fingerprint": appr["approved_semantic_fingerprint"],
                "record": rel(GATE2), "record_sha256": gate2_sha,
            },
            "c063_exposure_adjudication": {
                "finding": c063["heldout_exposure"]["statement"],
                "students_by_split": c063["split_mapping"]["students_by_split"],
                "events_by_split": c063["split_mapping"]["events_by_split"],
                "heldout_in_c064_slam_track": c063["heldout_exposure"]["heldout_in_c064_slam_track"],
                "decision": "disclose and keep the en_es validation student (1/519 students, 6/147,804 "
                            "events); Policy B and partitions unchanged (Gate 2)",
                "original_bundle_sha256_unchanged": c063["bundle"]["unchanged"],
            },
            "habias": {
                "decision": appr["decisions"]["habias"],
                "record_revisions": 145,
                "membership_consequence": "none (1 of 597 FIA prompts; no threshold or scenario moves)",
            },
        },
        "fingerprints": {
            "baseline": s.baseline["baseline_fingerprint"],
            "store_physical_sha256": deps["store_physical_sha256"],
            "store_logical": deps["annotation_fingerprints"],
            "taxonomy": deps["taxonomy"],
            "split_v1": {k: s.protocol["references"]["split_v1"][k] for k in (
                "csv_sha256", "json_sha256", "assignment_table_sha256", "parameters_sha256", "seed")},
            "g1_manifest": {k: s.protocol["references"]["g1_manifest"][k] for k in (
                "semantic_fingerprint", "file_sha256")},
            "partition_protocol": {"path": rel(PROTOCOL), "status": s.protocol["status"],
                                   "semantic_fingerprint": s.protocol["semantic_fingerprint"]["value"],
                                   "file_sha256": c.sha256_file(PROTOCOL)},
            "restricted_training_partition_table_sha256": s.protocol["restricted_table"]["sha256"],
            "partition_migration_diff": s.diff["diff_fingerprint"]["value"],
            "preliminary_policy": {"path": rel(POLICY), "status": p["status"],
                                   "semantic_fingerprint": p["semantic_fingerprint"]["value"],
                                   "draft_semantic_fingerprint": p["semantic_fingerprint"]["draft_value"],
                                   "file_sha256": c.sha256_file(POLICY)},
            "g5_config": deps["g5_config_fingerprint"],
            "phase3": {"evidence": deps["phase3_evidence_fingerprint"],
                       "sanitized": deps["phase3_sanitized_fingerprint"],
                       "sanitized_files": s.p3deps["sanitized_files"]["count"]},
            "phase5": {"membership_sha256": deps["phase5_membership_sha256"],
                       "variants": s.p5deps["variants"]["fingerprint"],
                       "sanitized_files": s.p5deps["sanitized_files"]["count"]},
            "c063_bundle": {"original_sha256": c063["bundle"]["sha256_after"],
                            "sanitized_replacement_sha256": c.sha256_file(C063_SANITIZED)},
            "independent_qa": {"json_sha256": c.sha256_file(c.OUT / "qa/independent_qa.json"),
                               "git_head_at_run": s.qa["meta"]["git_head"]},
        },
        "counts": {
            "partition": {
                "students_by_project_split": s.protocol["counts"]["students_by_project_split"],
                "events_by_project_split": s.protocol["counts"]["events_by_project_split"],
                "training_events_by_provider_split": s.diff["conservation"]["train_by_provider"],
                "events_total": s.protocol["counts"]["provider_x_project"]["events_total"],
                "students_moved": s.diff["students"]["moved"],
                "events_moved": s.diff["training_events"]["moved_project_split"],
                "invariants": s.invariants["summary"],
            },
            "before_after": {k: ba[k] for k in ("tables_compared", "cells_compared", "cells_changed",
                                                "unexplained_cells", "by_attribution")}
            | {"subjects_with_any_change": ba["subjects_with_any_change"],
               "remediation_revisions": ba["annotation_attribution"]["revision_scope"][
                   "remediation_revisions"],
               "partition_contribution_to_deltas": 0,
               "control_reproduction": {k: ba["control_reproduction"][k] for k in ("byte_identical",
                                                                                   "total")}},
            "sensitivity": {"cells": s.sensitivity["cells"],
                            "monotonicity": s.sensitivity["monotonicity_g5_definition"]},
            "stale_register": {"rows": s.stale["rows"], "original_stale": s.stale["original_stale"],
                               "dispositions": s.stale["by_disposition"]},
            "scenario_membership": {"g5_historical": s.membership["g5_historical"],
                                    **{k: s.membership["g52r"][k] for k in sorted(s.membership["g52r"])}},
            "membership_changes_vs_g5_attributable_to_remediation_alone": 0,
            "frozen_policy": p["counts"],
            "residual_inventory": inv,
            "independent_qa": s.qa["summary"],
        },
        "quality_gates": {
            **{k: {"exit": v["exit"], "summary": v["summary"]} for k, v in qmeta.items()
               if isinstance(v, dict)},
            "mypy_scope": "pyproject [tool.mypy] files = src, tests, scripts; plain `mypy --strict` checks "
                          "409 files (408 before the QA verifier; 393 at G5.1-R.1); the 310 reported by "
                          "the interrupted run came from passing `src` explicitly",
        },
        "cost": {"incremental_usd": 0.0, "paid_api_calls": 0, "model_classification_calls": 0,
                 "external_transmission": False,
                 "agent_work": "Claude Code agents on the researcher subscription"},
        "commits": COMMITS,
        "start_commit": s.orch["start_commit"],
        "limitations": [
            "outcome guard is application-level (Python checks and an audit-hook tripwire); no "
            "filesystem-level isolation of held-out outcomes",
            "held-out outcome aggregates already seen in M1/Gate A (R1) cannot be withdrawn",
            "semantic reliability evidence for the two remediated pairs is AI-only, same model "
            "(Sonnet) for G5.1-R and G5.1-R.1, single heuristic, retrieval-bounded",
            "no human and no cross-family model validation",
            "'Habías' kept unlabelled (pluperfect exclusion); definition clarification only",
            "C0.6.3 bundle exposed row-level outcomes of 3 held-out students (1 en_es validation "
            "student, 6 events); disclosed, student kept, row viewing UNKNOWN",
            "provider-partition and held-out exposures are descriptive; no outcome was read in G5.2-R",
        ],
        "not_established": p["does_not_establish"] + [
            "that the Policy B protocol is leakage-free (prior decoding is disclosed, not excluded)",
            "comparability with the SLAM 2018 shared task",
        ],
        "remaining": {
            "G6": "NOT_STARTED; G5.2-R prerequisites met; needs its own researcher authorisation for "
                  "outcome access and any external semantic processing",
            "G7": "NOT_STARTED",
            "population_B": "DEFERRED",
            "eligibility_policy": "PRELIMINARY_FROZEN (subject to G6/G7 evidence)",
            "filesystem_level_isolation": "NOT_APPLIED",
        },
        "privacy": "no student_ref, group_key, student_id, event_id, prompt key, prompt text or outcome",
        "semantic_fingerprint_serialization": FP_SERIALIZATION,
    }  # fmt: skip
    doc["semantic_fingerprint"] = {"algorithm": "sha256", "value": semantic_fingerprint(doc)}
    doc["operational"] = {"generator": "buildarticle.data.c064.g52r.bundle", "git_head": git_head(),
                          "generated_at": c.utc_now()}  # fmt: skip
    if MANIFEST.exists():
        old = c.read_json(MANIFEST)
        if "bundle" in old:
            doc["bundle"] = old["bundle"]
    return doc


def cmd_manifest() -> dict[str, Any]:
    doc = build_manifest()
    c.write_json(MANIFEST, doc)
    return {"manifest": rel(MANIFEST), "status": doc["status"],
            "semantic_fingerprint": doc["semantic_fingerprint"]["value"],
            "file_sha256": c.sha256_file(MANIFEST),
            "dod_failing": [k for k, v in doc["definition_of_done"].items() if not v["holds"]]}  # fmt: skip


# ----------------------------------------------------------------------------------- bundle
def members() -> dict[str, Path]:
    """Archive name -> source file (sorted). Only sanitized/, QA, gate records and documents."""
    out: dict[str, Path] = {}
    for ph in SANITIZED_PHASES:
        for p in sorted((c.OUT / ph / "sanitized").rglob("*")):
            if p.is_file() and p != C063_SANITIZED:
                out[p.relative_to(c.OUT).as_posix()] = p
    for n in QA_FILES:
        out[f"qa/{n}"] = c.OUT / "qa" / n
    for g in (GATE1, GATE2):
        out[g.relative_to(c.OUT).as_posix()] = g
    out["orchestration_manifest.json"] = c.ORCHESTRATION_MANIFEST
    out[f"manifests/{PROTOCOL.name}"] = PROTOCOL
    out[f"manifests/{POLICY.name}"] = POLICY
    out[f"docs/adr/{ADR.name}"] = ADR
    out[f"docs/{IMPL_DOC.name}"] = IMPL_DOC
    out["RELATORIO_G52R_pt-BR.md"] = REPORT
    bad = [a for a in out if "restricted" in a.split("/")]
    if bad:
        raise RuntimeError(f"restricted path selected for the bundle: {bad}")
    return dict(sorted(out.items()))


def restricted_values() -> dict[str, set[str]]:
    with contextlib.closing(access.connect_ro()) as cx:
        keys = {str(k) for (k,) in cx.execute("SELECT DISTINCT prompt_key FROM units")}
    with c.SPLIT_V1_CSV.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    with C063_SLICE_REFS.open(encoding="utf-8", newline="") as fh:
        ref8 = {r["student_ref8"] for r in csv.DictReader(fh)}
    return {"prompt_keys": keys, "student_refs": {r["student_ref"] for r in rows},
            "group_keys": {r["group_key"] for r in rows}, "c063_student_ref8": ref8}  # fmt: skip


def outcome_like(col: str) -> bool:
    low = col.lower()
    stripped = low
    for tok in ANNOTATION_VOCABULARY:
        stripped = stripped.replace(tok, "")
    return any(w in stripped for w in OUTCOME_COLUMN_WORDS)


def scan(files: dict[str, bytes], needles: dict[str, set[str]]) -> dict[str, list[str]]:
    """Findings by kind (empty dict = clean). Never prints a matched value."""
    ids32 = needles["student_refs"] | needles["group_keys"]
    found: dict[str, list[str]] = {}

    def hit(kind: str, name: str) -> None:
        found.setdefault(kind, []).append(name)

    for name, data in files.items():
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            hit("undecodable", name)
            continue
        if any(m in needles["prompt_keys"] for m in HEX64.findall(text)):
            hit("prompt_key_64hex", name)
        if any(m in ids32 for m in HEX32.findall(text)):
            hit("student_ref_or_group_key", name)
        if any(m in needles["c063_student_ref8"] for m in HEX8.findall(text)):
            hit("c063_student_ref_prefix", name)
        if EVENT_ID.search(text):
            hit("event_id", name)
        if ABS_PATH.search(text):
            hit("absolute_path", name)
        if name.endswith(".csv"):
            header = next(csv.reader(io.StringIO(text)), [])
            cols = [col for col in header if outcome_like(col)]
            if cols:
                hit("outcome_like_column", f"{name}:{','.join(cols)}")
        if "restricted/" in name:
            hit("restricted_member", name)
    return found


README = """# C0.6.4 G5.2-R - Partition and Eligibility Bundle

Comece por `RELATORIO_G52R_pt-BR.md`. Codigo: commit local `{commit}`
(pacote `src/buildarticle/data/c064/g52r/`, nao incluido; este bundle so tem saidas sanitizadas).

- `phase0|1|2|3|5|residual/sanitized/`: saidas sanitizadas de cada fase (IDs de subject, contagens,
  impressoes digitais). Nenhum ID de aluno, chave de prompt, ID de evento, texto de prompt, outcome,
  label, resposta ou traducao de referencia. Nada de `restricted/`.
- O ZIP sanitizado do C0.6.3 (`residual/sanitized/m1_1_c063_PRESENCE_REVIEW_BUNDLE_SANITIZED.zip`)
  nao esta incluido; `manifest.json` o referencia por sha256.
- `phase1/researcher_gate1_answer.txt`, `phase5/researcher_gate2_answer.txt`: registros literais dos
  portoes do pesquisador. `orchestration_manifest.json`: estado do orquestrador.
- `manifests/`: protocolo de particao v1 (APPROVED_POLICY_B) e politica preliminar v1
  (PRELIMINARY_FROZEN). `docs/`: ADR-0022 e documento de implementacao.
- `qa/`: verificacao independente (Agent F, stdlib, 126/126 PASS) e portoes de qualidade.
- `manifest.json`: sha256 e tamanho de cada membro, commit final, resultado da varredura de dados
  restritos e a impressao digital semantica do manifesto rastreado
  `data/manifests/c064_g52r_partition_and_eligibility_manifest.json`.

Politica preliminar nao estabelece elegibilidade supervisionada definitiva, suporte de outcomes nem
autorizacao de treino. Populacao B: DEFERRED. G6/G7: NAO INICIADOS.
"""


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            z.writestr(info, files[name], compresslevel=9)
    return buf.getvalue()


def cmd_bundle(final_commit: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{7,40}", final_commit):
        raise SystemExit("--final-commit must be a git commit hash")
    store_before = c.sha256_file(c.STORE)
    with outcome_guard.outcome_audit():
        man = build_manifest()
        if man["status"] != "COMPLETE":
            failing = [k for k, v in man["definition_of_done"].items() if not v["holds"]]
            raise RuntimeError(f"execution manifest is not COMPLETE: {failing}")
        src = members()
        files = {a: p.read_bytes() for a, p in src.items()}
        files["README_FIRST.md"] = README.format(commit=final_commit).encode("utf-8")
        needles = restricted_values()
        bundle_manifest: dict[str, Any] = {
            "schema": "c064-g52r-bundle-manifest-v1",
            "gate": "C0.6.4 G5.2-R",
            "final_commit": final_commit,
            "execution_manifest": {"path": rel(MANIFEST), "status": man["status"],
                                   "semantic_fingerprint": man["semantic_fingerprint"]["value"]},
            "members": {a: {"sha256": sha_bytes(b), "bytes": len(b),
                            "source": rel(src[a]) if a in src else "generated (bundle.py)"}
                        for a, b in sorted(files.items())},
            "member_count_excluding_this_file": len(files),
            "referenced_not_included": {
                rel(C063_SANITIZED): {"sha256": c.sha256_file(C063_SANITIZED),
                                      "bytes": C063_SANITIZED.stat().st_size,
                                      "reason": "nested ZIP of the C0.6.3 review bundle (sanitized "
                                                "replacement); reference only"},
                rel(MANIFEST): {"reason": "tracked execution manifest; it records this bundle's "
                                          "sha256, so it cannot be a member"},
            },
            "excluded": ["every restricted/ tree", "phase3/checkpoint.json", "phase5/checkpoint.json",
                         "recompute_PARTIAL_agentD.py.txt (quarantined interrupted draft)",
                         "source code (see final_commit)"],
            "zip": {"timestamp": "2026-11-26T00:00:00", "compression": "deflate, level 9",
                    "order": "sorted by member name", "create_system": "unix, mode 0644"},
            "restricted_scan": {
                "needle_counts": {k: len(v) for k, v in sorted(needles.items())},
                "checks": ["store prompt keys (64-hex)", "split-v1 student_ref / group_key (32-hex)",
                           "C0.6.3 slice student_ref prefixes (8-hex)", "SLAM event ids",
                           "absolute paths", "outcome-like CSV columns", "restricted/ members"],
                "annotation_vocabulary_allowlist": list(ANNOTATION_VOCABULARY),
                "result": "PASS",
            },
        }  # fmt: skip
        files["manifest.json"] = (json.dumps(bundle_manifest, indent=1, ensure_ascii=False,
                                             sort_keys=True) + "\n").encode("utf-8")  # fmt: skip
        findings = scan(files, needles)
        if findings:
            raise RuntimeError(f"restricted content found; bundle refused: {findings}")
        first, second = zip_bytes(files), zip_bytes(files)
        if first != second:
            raise RuntimeError("ZIP build is not deterministic")
        tmp = c.BUNDLE.with_suffix(".tmp")
        tmp.write_bytes(first)
        tmp.replace(c.BUNDLE)
        with zipfile.ZipFile(c.BUNDLE) as z:
            names = z.namelist()
            bad = z.testzip()
            reread = {n: sha_bytes(z.read(n)) for n in names}
        store_after = c.sha256_file(c.STORE)
        refused = outcome_guard.refused_events()
    checks = {
        "zip_test_ok": bad is None,
        "members_sorted": names == sorted(names),
        "members_equal_staged": sorted(names) == sorted(files),
        "member_hashes_equal_manifest": all(reread[n] == bundle_manifest["members"][n]["sha256"]
                                            for n in names if n != "manifest.json"),
        "deterministic_rebuild_identical": True,
        "restricted_scan_clean": not findings,
        "store_sha256_unchanged": store_before == store_after,
        "outcome_audit_refusals_0": not refused,
    }  # fmt: skip
    result = {
        "path": rel(c.BUNDLE),
        "bytes": c.BUNDLE.stat().st_size,
        "sha256": c.sha256_file(c.BUNDLE),
        "members": len(names),
        "final_commit": final_commit,
        "restricted_scan": "PASS",
        "checks": checks,
        "store_sha256": store_after,
    }
    if not all(checks.values()):
        raise RuntimeError(f"bundle checks failed: {checks}")
    man["bundle"] = {k: result[k] for k in ("path", "bytes", "sha256", "members", "final_commit",
                                            "restricted_scan")}  # fmt: skip
    c.write_json(MANIFEST, man)
    c.write_json(RESULT, result)
    return result | {"manifest_semantic_fingerprint": man["semantic_fingerprint"]["value"],
                     "manifest_file_sha256": c.sha256_file(MANIFEST)}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c064-g52r-bundle")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("manifest")
    b = sub.add_parser("bundle")
    b.add_argument("--final-commit", required=True)
    a = ap.parse_args(argv)
    out = cmd_manifest() if a.cmd == "manifest" else cmd_bundle(a.final_commit)
    print(json.dumps(out, indent=1, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
