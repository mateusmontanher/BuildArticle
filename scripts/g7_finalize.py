"""Materialize the approved P30 policy with separate statuses for unresolved axes."""

import csv
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from g7_proposal import AXES, MANIFESTS, REPORTS, json_bytes, read, sha, table

FINAL = MANIFESTS / "c064_g7_eligibility_policy_v1.json"
MATRIX = REPORTS / "c064_g7_subject_eligibility_matrix_final_v1.csv"
PROPOSAL = MANIFESTS / "c064_g7_eligibility_policy_proposed_v1.json"
APPROVAL = MANIFESTS / "c064_g7_researcher_approval_v1.json"


def mask_rows(row: dict[str, str]) -> dict[str, tuple[str, str]]:
    train = row["p30"] == "1"
    exploratory = row["e30"] == "1" and not train
    evidence = int(row["a2_validated_prompt_keys"])
    if evidence:
        bank = ("AVAILABLE", "VALIDATED_SOURCE_ONLY_KEYS_PRESENT")
    elif row["language_applicable_en"] == "0":
        bank = ("UNAVAILABLE", "NOT_APPLICABLE")
    else:
        bank = ("UNAVAILABLE", "NO_VALIDATED_KEYS")
    demo_reason = row["demo_reason"]
    if row["DEMO_ELIGIBLE"] == "1":
        demo = ("CONDITIONAL", "PENDING_BANK_CRITERION_AND_PEDAGOGICAL_REVIEW")
    elif demo_reason == "USABLE_BANK_REQUIRED" and evidence:
        demo = ("PENDING", "BANK_USABILITY_UNDECIDED")
    else:
        demo = ("INELIGIBLE", demo_reason)
    evaluation = (
        ("CONDITIONAL_CANDIDATE", "FUTURE_EVALUATION_PROTOCOL_REQUIRED")
        if row["EVALUATION_CANDIDATE"] == "1"
        else ("NOT_CANDIDATE", row["p30_reason"] if not train else "G52R_EVALUATION_GATE")
    )
    return {
        "TRAIN_PRIMARY": ("ELIGIBLE" if train else "INELIGIBLE", row["p30_reason"]),
        "TRAIN_EXPLORATORY": (
            ("EXPLORATORY_CANDIDATE", "E30_DELTA_REVIEW_ONLY")
            if exploratory
            else ("NOT_CANDIDATE", "ALREADY_P30" if train else row["e30_reason"])
        ),
        "BANK_AVAILABLE": bank,
        "DEMO_ELIGIBLE": demo,
        "EVALUATION_CANDIDATE": evaluation,
    }


def write_json(path: Path, value: object) -> str:
    body = json_bytes(value)
    path.write_bytes(body)
    return sha(body)


def finalize() -> dict[str, Any]:
    proposal = read(PROPOSAL)
    approval = read(APPROVAL)
    assert approval["approved_proposal_fingerprint"] == proposal["proposal_fingerprint"]
    canonical = {k: v for k, v in proposal.items() if k != "proposal_fingerprint"}
    assert sha(json_bytes(canonical)) == proposal["proposal_fingerprint"]
    assert approval["decision"] == "A_P30" and approval["concentration"] == "DESCRIPTIVE_ONLY"
    for name, expected in proposal["aggregate_reports_sha256"].items():
        assert sha(Path(name).read_bytes()) == expected, name
    rows = table(REPORTS / "c064_g7_subject_eligibility_matrix.csv")
    dispositions: dict[str, dict[str, dict[str, str]]] = {axis: {} for axis in AXES}
    final_rows = []
    for sid, row in sorted(rows.items()):
        final_row = {k: v for k, v in row.items() if k not in AXES}
        final_row["DEMO_SCENARIO_25_PROPOSED"] = row["DEMO_ELIGIBLE"]
        for axis, (status, reason) in mask_rows(row).items():
            dispositions[axis][sid] = {"status": status, "reason": reason}
            final_row[axis] = status
            final_row[f"{axis}_reason"] = reason
        final_rows.append(final_row)
    with MATRIX.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(final_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(final_rows)

    positive = {
        "TRAIN_PRIMARY": "ELIGIBLE",
        "TRAIN_EXPLORATORY": "EXPLORATORY_CANDIDATE",
        "BANK_AVAILABLE": "AVAILABLE",
        "DEMO_ELIGIBLE": "ELIGIBLE",
        "EVALUATION_CANDIDATE": "CONDITIONAL_CANDIDATE",
    }
    masks = {}
    for axis, subjects in dispositions.items():
        included = [sid for sid, v in subjects.items() if v["status"] == positive[axis]]
        conditional = [sid for sid, v in subjects.items() if v["status"].startswith("CONDITIONAL")]
        path = MANIFESTS / f"c064_g7_mask_{axis.lower()}_v1.json"
        mask_sha = write_json(
            path,
            {
                "schema": "c064-g7-final-subject-mask-v1",
                "axis": axis,
                "selected_status": positive[axis],
                "included_subject_ids": included,
                "conditional_subject_ids": conditional,
                "subjects": subjects,
            },
        )
        masks[axis] = {
            "path": path.as_posix(),
            "sha256": mask_sha,
            "included": len(included),
            "conditional": len(conditional),
        }
    p30 = proposal["scenarios"]["P"]
    manifest = {
        "schema": "c064-g7-eligibility-policy-v1",
        "primary_policy_status": "FROZEN",
        "researcher_approval": approval,
        "researcher_approval_sha256": sha(APPROVAL.read_bytes()),
        "inputs": proposal["inputs"]
        | {
            "proposal_fingerprint": proposal["proposal_fingerprint"],
            "proposal_sha256": sha(PROPOSAL.read_bytes()),
            "aggregate_reports_sha256": proposal["aggregate_reports_sha256"],
        },
        "policy": {
            "id": "P30",
            "preliminary_training_gate": "G5.2-R",
            "thresholds_inclusive": dict.fromkeys(proposal["support_metric_order"], 30),
            "existing_primary_observability_mask_required": True,
            "np5_primary_excluded": True,
            "train_primary": p30["subjects"],
            "excluded_from_train_primary": {
                sid: row["reason"]
                for sid, row in dispositions["TRAIN_PRIMARY"].items()
                if row["status"] == "INELIGIBLE"
            },
            "e30_exploratory": [
                sid
                for sid, row in dispositions["TRAIN_EXPLORATORY"].items()
                if row["status"] == "EXPLORATORY_CANDIDATE"
            ],
            "concentration": {
                "use": "DESCRIPTIVE_ONLY",
                "subjects": proposal["concentration_flags"]["P30"],
            },
        },
        "impact": {
            "correct": p30["correct"],
            "error": p30["error"],
            "retained_primary": p30["correct"] + p30["error"],
            "baseline_primary": 1302828,
            "preserved_outside_mask": 11639,
            "students_in_inventory": 1815,
            "events_in_inventory": 535638,
        }
        | proposal["scenario_impact"]["P30"],
        "independent_axes": {
            "bank": "Observed validated A2 keys present; no minimum-size policy applied",
            "minimum_25_a2_keys": "PROPOSED_PENDING_EXPLICIT_APPROVAL",
            "demo": "Conditional candidates only; semantic crosswalk and bank usability required",
            "evaluation": "Conditional candidates; future protocol and reserved support pending",
        },
        "restricted_dataset_status": "LOCAL_EXPERIMENTAL",
        "provider_training_authorization": "UNRESOLVED",
        "matrix": {"path": MATRIX.as_posix(), "sha256": sha(MATRIX.read_bytes())},
        "masks": masks,
    }
    manifest["policy_fingerprint"] = sha(json_bytes(manifest))
    write_json(FINAL, manifest)
    return manifest


def bundle() -> str:
    policy = read(FINAL)
    names = {
        FINAL.as_posix(),
        MATRIX.as_posix(),
        APPROVAL.as_posix(),
        PROPOSAL.as_posix(),
        *(v["path"] for v in policy["masks"].values()),
        *policy["inputs"]["aggregate_reports_sha256"],
        "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json",
        "data/manifests/c064_g68_closure_manifest.json",
        "data/reports/c064_g68_g7_decision.json",
        "data/reports/c064_g68_longitudinal.json",
        "data/reports/c064_g68_population.json",
        "data/reports/c064_g68_format_exception.json",
        "data/reports/c064_g7_canonical_baseline.json",
        "data/reports/c064_g7_final_qa.json",
        "data/reports/c064_g7_final_quality_gates.json",
        "docs/g7_final_closure_ptbr.md",
        "docs/g7_bank_final_ptbr.md",
        "docs/g7_concentration_final_ptbr.md",
        "data/reports/c064_g7_bank_notes.md",
        "data/reports/c064_g7_concentration_notes.md",
    }
    members = {name: Path(name).read_bytes() for name in sorted(names)}
    manifest = {
        "scope": "Subject-level aggregate evidence and independent masks",
        "policy_fingerprint": policy["policy_fingerprint"],
        "members": {n: {"bytes": len(b), "sha256": sha(b)} for n, b in members.items()},
    }
    target = REPORTS / "m1_1_c064_G7_FINAL_CLOSURE_BUNDLE.zip"
    with ZipFile(target, "w") as archive:
        for name, body in members.items():
            archive.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
        archive.writestr(
            ZipInfo("INVENTORY.json"), json_bytes(manifest), compress_type=ZIP_DEFLATED
        )
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == names | {"INVENTORY.json"}
        index = json.loads(archive.read("INVENTORY.json"))
        for name, body in members.items():
            assert archive.read(name) == body
            assert index["members"][name] == {"bytes": len(body), "sha256": sha(body)}
    return sha(target.read_bytes())


if __name__ == "__main__":
    print(finalize()["policy_fingerprint"])
