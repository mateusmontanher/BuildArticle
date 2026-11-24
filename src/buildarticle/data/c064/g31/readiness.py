"""P12/P13: independent per-corpus readiness verdicts and the segregated, independently executable scale plan.

Nothing here classifies anything. The three phases (A1 SLAM training-present, A2 STAPLE, B SLAM held-out-only) have
separate ledgers and separate gates: a blocked phase never makes another one fail. All gates must pass *and* the
researcher must record an authorisation (and attest the common licensing conditions) before any phase can run; no such
authorisation exists in G3.1-FC.
"""

import csv
import gzip
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import scale as sc3
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import licensing as lic

SLAM_VERDICTS = (
    "READY_FOR_RESEARCHER_SCALE_DECISION",
    "BLOCKED_TAXONOMY",
    "BLOCKED_VALIDATION",
    "BLOCKED_LICENSE_OR_PROCESSING",
    "BLOCKED_ENGINEERING",
)
STAPLE_VERDICTS = (
    "READY_FOR_RESEARCHER_SCALE_DECISION",
    "BLOCKED_LICENSE_OR_PROCESSING",
    "BLOCKED_VALIDATION",
    "BLOCKED_ENGINEERING",
)
AUTHORISATION_FILE = c.OUT / "scale_authorisation.json"
FINGERPRINT_FILES = {
    "taxonomy_shared_taxonomy": "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json",
    "taxonomy_manifest": "data/taxonomy/c064-shared-es-en-v2.1/taxonomy_manifest.json",
    "protocol": "configs/c064/g31/classification_protocol.json",
    "output_schema": "configs/c064/g31/output_schema.json",
    "prompt": "configs/c064/g31/source_only_prompt.txt",
    "cache_contract": "configs/c064/g31/cache_contract.json",
}


def fingerprints() -> dict[str, str]:
    return {rel: c.sha256_lf_file(c.ROOT / rel) for rel in FINGERPRINT_FILES.values()}


def inventories() -> dict[str, Any]:
    def inv(path: Path) -> list[dict[str, str]]:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    g1 = c.ROOT / "data/processed/m1_1_c064_g1"
    slam = inv(g1 / "slam/slam_prompt_inventory.csv.gz")
    staple = inv(g1 / "staple/staple_prompt_inventory.csv.gz")
    man = json.loads(
        (c.ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    train = man["counts_by_split"]["train"]
    sel = man["selected_staple_subset"]["summary"]
    slam_train = sum(int(r["event_count_train"]) > 0 for r in slam)
    out = {
        "slam_unique_prompts": len(slam),
        "slam_training_present_prompts": slam_train,
        "slam_held_out_only_prompts": len(slam) - slam_train,
        "slam_training_events": train["metadata_eligible_events"],
        "slam_training_students": train["students"],
        "staple_unique_prompts": len(staple),
        "staple_canonical_exercises": sel["canonical_exercises"],
        "staple_accepted_translations": sel["accepted_translation_total"],
        "g1_semantic_fingerprint": man["semantic_fingerprint"]["value"],
    }
    expected = {
        "slam_training_present_prompts": 5098,
        "slam_held_out_only_prompts": 300,
        "slam_training_events": 535638,
        "slam_training_students": 1815,
        "staple_unique_prompts": 5000,
        "staple_canonical_exercises": 5000,
        "staple_accepted_translations": 654625,
    }
    out["verified_against_specification"] = {k: out[k] == v for k, v in expected.items()}
    return out


def gate_phase(
    phase: str, *, preflight: dict[str, Any], authorisation: dict[str, Any] | None
) -> list[str]:
    """Blockers of one phase (empty list = executable). Phases are evaluated independently of each other."""
    corpus = {"A1": "slam", "A2": "staple", "B": "slam"}[phase]
    blockers: list[str] = []
    rec = preflight["records"][corpus]
    if rec["license_verification_status"] != "VERIFIED":
        blockers.append(f"{corpus}: license not VERIFIED")
    if rec["external_processing_status"] != "PROCESSING_PERMITTED":
        blockers.append(f"{corpus}: external processing {rec['external_processing_status']}")
    if authorisation is None:
        blockers.append("no researcher scale authorisation recorded")
    else:
        if phase not in authorisation.get("authorised_phases", []):
            blockers.append(f"phase {phase} not authorised")
        if not authorisation.get("common_licensing_conditions_attested", False):
            blockers.append("researcher has not attested the common licensing conditions")
        if phase == "B" and not authorisation.get("held_out_only_processing_authorised", False):
            blockers.append("held-out-only processing needs a separate authorisation")
    return blockers


def load_authorisation() -> dict[str, Any] | None:
    return (
        json.loads(AUTHORISATION_FILE.read_text(encoding="utf-8"))
        if AUTHORISATION_FILE.exists()
        else None
    )


def run_phase(
    phase: str,
    unit_ids: list[str],
    language_of: dict[str, str],
    classify: Any,
    ledger: sc3.RunLedger,
    *,
    preflight: dict[str, Any],
    authorisation: dict[str, Any] | None,
    taxonomy_sha: str,
    protocol_sha: str,
    batch_size: int = 25,
    expected_fingerprints: dict[str, str] | None = None,
    root: Path = c.ROOT,
) -> dict[str, Any]:
    """Idempotent, resumable, failure-isolated execution of ONE phase with an injected classifier (mock in tests).

    Refuses to start when the phase's own gates fail, when any frozen fingerprint changed or when a batch mixes
    languages. A failing batch never affects another batch; units that fail twice are quarantined.
    """
    blockers = gate_phase(phase, preflight=preflight, authorisation=authorisation)
    if blockers:
        raise PermissionError(f"phase {phase} blocked: {blockers}")
    if expected_fingerprints is not None:
        bad = sc3.preflight(expected_fingerprints, root)
        if bad:
            raise RuntimeError(f"frozen fingerprints changed: {bad}")
    seed = f"c064-g31-scale-{phase}"
    plan = sc3.resume_plan(ledger, unit_ids, batch_size, seed, language_of=language_of)
    if plan["halt"]:
        raise RuntimeError("execution halted: validity floor breached")
    done_batches = 0
    for batch in [*plan["new_batches"], *plan["retry_batches"]]:
        langs = {language_of[u] for u in batch}
        if len(langs) != 1:
            raise ValueError("batch is not language-homogeneous")
        run_id = (
            f"{phase}-"
            + c.h(seed, "|".join(batch), str(sum(ledger.attempts(u) for u in batch)))[:12]
        )
        if ledger.has_run(run_id):
            continue
        try:
            outcome = classify(batch)
        except (
            Exception
        ):  # failure isolation: a crashed batch is recorded as all-invalid, never propagated
            outcome = dict.fromkeys(batch, False)
        ledger.record(run_id, outcome, taxonomy_sha=taxonomy_sha, protocol_sha=protocol_sha)
        done_batches += 1
    return {
        "batches_run": done_batches,
        "valid_units": len(ledger.valid_units()),
        "quarantined": ledger.quarantined(),
    }


def build_plan(preflight: dict[str, Any]) -> dict[str, Any]:
    inv = inventories()
    g3 = json.loads(
        (c.G3_OUT / "readiness/full_corpus_execution_plan.json").read_text(encoding="utf-8")
    )
    fps = fingerprints()
    auth = load_authorisation()
    batch = 25

    def phase(pid: str, scope: str, units: int, ledger_name: str, note: str) -> dict[str, Any]:
        blockers = gate_phase(pid, preflight=preflight, authorisation=auth)
        return {
            "phase": pid,
            "scope": scope,
            "units": units,
            "invocations_at_batch_25": -(-units // batch),
            "ledger": f"data/processed/m1_1_c064_g31/scale/{ledger_name}",
            "independent_ledger": True,
            "gates": [
                "frozen fingerprints verified",
                "corpus license VERIFIED and external processing PROCESSING_PERMITTED (per-corpus preflight)",
                "researcher scale authorisation recorded for this phase",
                "researcher attestation of the common licensing conditions",
            ],
            "current_blockers": blockers,
            "status": "NOT_EXECUTABLE_UNTIL_RESEARCHER_AUTHORISES" if blockers else "executable",
            "note": note,
        }

    return {
        "plan_version": "c064-g31-full-corpus-plan-v2",
        "status": "PROPOSAL ONLY: not executed; every phase needs the researcher's separate authorisation",
        "supersedes": "c064-g3-full-corpus-plan-v1 (historical, unchanged)",
        "taxonomy": {
            "version": c.V21_VERSION,
            "sha256": json.loads(
                (c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8")
            )["taxonomy_sha256"],
        },
        "frozen_fingerprints_to_verify_before_every_run": fps,
        "inventories_verified": inv,
        "phases": [
            phase(
                "A1",
                "SLAM training-present prompts",
                inv["slam_training_present_prompts"],
                "ledger_A1.json",
                "independent of A2 and B",
            ),
            phase(
                "A2",
                "STAPLE en_pt exercise-bank prompts",
                inv["staple_unique_prompts"],
                "ledger_A2.json",
                "license VERIFIED and processing permitted in the preflight; still gated by the researcher's authorisation and attestation; never required for A1",
            ),
            phase(
                "B",
                "SLAM validation/test-exclusive prompts",
                inv["slam_held_out_only_prompts"],
                "ledger_B.json",
                "DEFERRED: separate authorisation after the training-derived criteria are finalised; the held-out-only prompt distribution must not drive eligibility criteria",
            ),
        ],
        "independence_rule": "each phase has its own ledger, its own gate evaluation and its own failure isolation; a blocked or failed phase never makes another phase fail",
        "cache_identity": "six-field versioned key (taxonomy hash, protocol hash, schema hash, model identifier): no v2 prediction is a v2.1 cache entry; no experimental prediction is promoted",
        "retained_controls": [
            "idempotent processing (RunLedger)",
            "versioned cache identity",
            "checkpointing",
            "resume (resume_plan)",
            "failure isolation",
            "quarantine after 2 failed attempts",
            "duplicate prevention",
            "language-homogeneous batches",
            "frozen manifest verification (preflight)",
            "halt below 90% validity over 10 runs",
        ],
        "workload_estimates_preserved_from_g3": {
            "status": "ESTIMATES ONLY (not re-measured in G3.1-FC)",
            "estimated_token_usage": g3["estimated_token_usage"],
            "estimated_wall_clock": g3["estimated_wall_clock"],
            "expected_invocation_count_g3": g3["expected_invocation_count"],
            "caveat": "G3 figures are order-of-magnitude planning numbers from observed subagent totals; no exact token consumption or future duration is claimed",
        },
        "authorisation_on_record": auth,
        "not_done": [
            "no production cache entry written or promoted",
            "no v2 or G3.1 prediction promoted",
            "no held-out-only SLAM prompt classified",
            "no full-corpus classification executed",
        ],
    }


def slam_readiness(evidence: dict[str, Any]) -> dict[str, Any]:
    conds = {
        "license_verified_and_processing_permitted": evidence["license_slam"],
        "taxonomy_v21_frozen": evidence["taxonomy_frozen"],
        "errata_review_successful": evidence["review_ok"],
        "targeted_validation_criteria_met": evidence["validation_ok"],
        "g1_g2_g3_artifacts_preserved": evidence["protected_unchanged"],
        "scale_infrastructure_tested_with_mocks": evidence["scale_tests_ok"],
        "no_unresolved_material_slam_specific_defect": evidence["no_slam_defect"],
        "inventory_verified": evidence["inventory_ok"],
    }
    verdict = "READY_FOR_RESEARCHER_SCALE_DECISION"
    if not conds["license_verified_and_processing_permitted"]:
        verdict = "BLOCKED_LICENSE_OR_PROCESSING"
    elif not (conds["taxonomy_v21_frozen"] and conds["errata_review_successful"]):
        verdict = "BLOCKED_TAXONOMY"
    elif not conds["targeted_validation_criteria_met"]:
        verdict = "BLOCKED_VALIDATION"
    elif not (
        conds["g1_g2_g3_artifacts_preserved"]
        and conds["scale_infrastructure_tested_with_mocks"]
        and conds["inventory_verified"]
        and conds["no_unresolved_material_slam_specific_defect"]
    ):
        verdict = "BLOCKED_ENGINEERING"
    return {
        "corpus": "SLAM",
        "scope": "5,098 training-present prompts (535,638 historical training events, 1,815 training students)",
        "verdict": verdict,
        "conditions": conds,
        "remaining_conditions": [
            "researcher's separate scale authorisation (not given)",
            "researcher attestation that the use is NonCommercial and that provider-side handling of the text is acceptable",
            "all references and reviews remain AI_ASSISTED_ONLY (no human validation)",
            "targeted validation is an enriched regression sample, not population accuracy",
        ],
        "independent_of_staple": True,
    }


def staple_readiness(evidence: dict[str, Any]) -> dict[str, Any]:
    conds = {
        "license_verified_for_local_release_and_subset": evidence["license_staple"],
        "external_processing_permitted_by_licensor_sources": evidence["license_staple"],
        "taxonomy_v21_frozen": evidence["taxonomy_frozen"],
        "english_validation_evidence": evidence["english_validation_ok"],
        "no_unresolved_material_staple_specific_issue": evidence["no_staple_defect"],
        "inventory_verified": evidence["inventory_ok"],
    }
    verdict = "READY_FOR_RESEARCHER_SCALE_DECISION"
    if not conds["license_verified_for_local_release_and_subset"]:
        verdict = "BLOCKED_LICENSE_OR_PROCESSING"
    elif not conds["english_validation_evidence"]:
        verdict = "BLOCKED_VALIDATION"
    elif not (
        conds["taxonomy_v21_frozen"]
        and conds["inventory_verified"]
        and conds["no_unresolved_material_staple_specific_issue"]
    ):
        verdict = "BLOCKED_ENGINEERING"
    return {
        "corpus": "STAPLE",
        "scope": "5,000 en_pt exercise-bank prompts (5,000 canonical exercises, 654,625 accepted translations)",
        "verdict": verdict,
        "conditions": conds,
        "remaining_conditions": [
            "researcher's separate scale authorisation (not given)",
            "researcher attestation of NonCommercial purpose and provider-side data handling",
            "English validation of v2.1 rests on 6 author-created fixtures (all critical expectations met) plus the v2-era G3 STAPLE pilot; v2.1 was not run on real STAPLE prompts, so the first STAPLE batch should be a small monitored pilot",
            "byte-level identity of the local extracted files with the Dataverse tarballs was not verified (release/subset level only)",
            "the G3 pilot transmissions (39 prompts x 2 passes; 35 reference annotations) preceded verification: recorded procedural deviation, outputs kept with provenance, not promoted",
            "no predictive transfer between SLAM and STAPLE is demonstrated",
        ],
        "independent_of_slam": True,
        "not_a_failure_of_the_shared_taxonomy": True,
    }


def deferred_policy_md() -> str:
    return """# Deferred evaluation policy (G3.1-FC)

- Status of the 300 SLAM prompts that occur only in validation/test students: **DEFERRED**.
- G3.1-FC did not classify them, did not read their student outcomes and did not use their prompt distribution.
- They may be processed later only (a) under the frozen protocol and taxonomy fingerprints, (b) after the training-derived
  eligibility criteria are finalised, and (c) after the researcher separately authorises phase B.
- Their prompt distribution must never be used to tune subject eligibility or recommendation criteria.
"""


if __name__ == "__main__":
    print(json.dumps(inventories(), indent=1))
    _ = lic
