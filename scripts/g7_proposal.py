"""Integrate aggregate G7 analyses and prepare versioned, review-only masks."""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from g7_independent_qa import compare_support

REPORTS = Path("data/reports")
MANIFESTS = Path("data/manifests")
AXES = (
    "TRAIN_PRIMARY",
    "TRAIN_EXPLORATORY",
    "BANK_AVAILABLE",
    "DEMO_ELIGIBLE",
    "EVALUATION_CANDIDATE",
)
STATUS = "PROPOSED_NOT_FROZEN"


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def table(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len({r["subject_id"] for r in rows}) == 38, path
    return {r["subject_id"]: r for r in rows}


def integrate() -> dict[str, Any]:
    baseline_path = REPORTS / "c064_g7_canonical_baseline.json"
    baseline_hash = sha(baseline_path.read_bytes())
    assert baseline_hash == "428c451e9eb3315038e784316e0d3bcc105d7f70259f04271876a866ff5832e7"
    baseline = read(baseline_path)
    policy = read(MANIFESTS / "c064_g52r_preliminary_eligibility_policy_v1.json")
    qa = read(REPORTS / "c064_g7_independent_source_qa.json")
    compare_support(qa)
    supports = table(REPORTS / "c064_g7_support_matrix.csv")
    concentration = table(REPORTS / "c064_g7_concentration_diagnostics.csv")
    bank = table(REPORTS / "c064_g7_bank_compatibility.csv")
    ids = sorted(baseline["subjects"])
    assert set(ids) == supports.keys() == concentration.keys() == bank.keys()
    with (REPORTS / "c064_g7_support_sensitivity.csv").open(encoding="utf-8", newline="") as handle:
        grid = list(csv.DictReader(handle))
    assert len(grid) == len({(r["scenario_family"], r["k"]) for r in grid}) == 10
    for r in grid:
        independent = qa["grid"][r["k"]][r["scenario_family"]]
        assert len(independent["subjects"]) == int(r["subjects"])
        assert set(independent["subjects"]) == set(r["subject_ids"].split("|"))
        assert independent["correct"] == int(r["correct_events"])
        assert independent["error"] == int(r["error_events"])

    p30 = set(qa["grid"]["30"]["P"]["subjects"])
    e30 = set(qa["grid"]["30"]["E"]["subjects"])
    assert p30 < e30 and len(p30) == 22 and len(e30) == 26
    masks: dict[str, list[str]] = {axis: [] for axis in AXES}
    rows = []
    flags: list[str] = []
    for sid in ids:
        b = bank[sid]
        c = concentration[sid]
        assert b["TRAIN_PRIMARY"] == str(int(sid in p30))
        assert b["TRAIN_EXPLORATORY"] == str(int(sid in e30 - p30))
        assert b["EVALUATION_CANDIDATE"] == b["TRAIN_PRIMARY"]
        assert b["DEMO_ELIGIBLE"] == str(
            int(all(b[k] == "1" for k in ("TRAIN_PRIMARY", "BANK_AVAILABLE", "crosswalk_approved")))
        )
        assert (
            int(b["a2_validated_prompt_keys"])
            == baseline["subjects"][sid]["staple_validated_prompt_keys"]
        )
        assert bool(int(c["p30"])) == (sid in p30)
        assert bool(int(c["e30"])) == (sid in e30)
        assert (b["BANK_AVAILABLE"] == "1") == (
            b["language_applicable_en"] == "1"
            and int(b["a2_validated_prompt_keys"]) >= 25
            and b["staple_reliability"] != "SEMANTIC_REVIEW_REQUIRED"
        )
        flagged = any(
            float(c[f"{group}_effective_units_inverse_simpson"] or "inf") < 20
            or float(c[f"{group}_top_1_share"] or "0") > 0.25
            for group in ("errors_by_pattern", "errors_by_student")
        )
        assert c["error_concentration_flag"] == str(int(flagged))
        for axis in AXES:
            assert b[axis] in ("0", "1")
            if b[axis] == "1":
                masks[axis].append(sid)
        if c["error_concentration_flag"] == "1":
            flags.append(sid)
        row = dict(supports[sid])
        row.update({k: v for k, v in b.items() if k != "subject_id"})
        row.update({k: v for k, v in c.items() if k.startswith("error_concentration_")})
        for dataset, flag in sorted(baseline["subjects"][sid]["reliability"].items()):
            row[f"reliability_{dataset}"] = flag
        rows.append(row)
    adjective = "noun_phrase.attributive_adjective"
    assert adjective in p30 and adjective not in masks["DEMO_ELIGIBLE"]
    assert bank[adjective]["a2_validated_prompt_keys"] == "618"

    matrix = REPORTS / "c064_g7_subject_eligibility_matrix.csv"
    with matrix.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    mask_files = {}
    for axis, selected in masks.items():
        path = MANIFESTS / f"c064_g7_mask_{axis.lower()}_proposed_v1.json"
        path.write_bytes(
            json_bytes(
                {
                    "schema": "c064-g7-subject-mask-v1",
                    "axis": axis,
                    "status": STATUS,
                    "subject_universe_sha256": sha(json_bytes(ids)),
                    "included_subject_ids": selected,
                    "excluded_subject_ids": sorted(set(ids) - set(selected)),
                }
            )
        )
        mask_files[axis] = {
            "path": path.as_posix(),
            "sha256": sha(path.read_bytes()),
            "count": len(selected),
        }
    manifest: dict[str, Any] = {
        "schema": "c064-g7-eligibility-policy-proposed-v1",
        "status": STATUS,
        "researcher_approval": None,
        "recommended_scenario": "P30",
        "scope": "Restricted experimental Policy B project-train and source-only A2",
        "provider_training_authorization": "UNRESOLVED",
        "inputs": {
            "canonical_matrix_sha256": baseline_hash,
            "g68_manifest_fingerprint": baseline["g68_manifest"],
            "g52r_policy_fingerprint": baseline["g52r_policy"],
            "g67_database_logical_sha256": qa["database_logical_sha256"],
            "crosswalk_sha256": baseline["crosswalk_sha256"],
            "source_only_annotation_fingerprints": policy["dependencies"][
                "annotation_fingerprints"
            ],
        },
        "rules": {
            "P30": "G5.2-R training candidate AND all six primary metrics >= 30",
            "E30": "All six primary metrics >= 30; expansion requires explicit G5.2-R amendment",
            "TRAIN_PRIMARY": "P30; NP5 remains outside primary supervision",
            "TRAIN_EXPLORATORY": "E30 minus P30",
            "BANK_AVAILABLE": "Applicable in English, >=25 validated A2 canonical prompt keys "
            "and no STAPLE semantic-review block",
            "DEMO_ELIGIBLE": "TRAIN_PRIMARY AND approved crosswalk AND usable bank",
            "EVALUATION_CANDIDATE": "TRAIN_PRIMARY and G5.2-R evaluation candidacy; "
            "future protocol and reserved support pending",
            "primary_observability": "Apply existing G6 primary mask independently",
            "error_concentration_flag": "Pattern or student inverse Simpson <20 or top-1 >25%; "
            "descriptive only",
        },
        "support_metric_order": qa["support_order"],
        "scenarios": qa["grid"]["30"],
        "scenario_impact": qa["scenario_impact"],
        "concentration_flags": {
            "P30": sorted(p30.intersection(flags)),
            "E30": sorted(e30.intersection(flags)),
        },
        "masks": mask_files,
        "aggregate_reports_sha256": {
            p.as_posix(): sha(p.read_bytes())
            for p in sorted(
                [
                    matrix,
                    REPORTS / "c064_g7_support_matrix.csv",
                    REPORTS / "c064_g7_support_sensitivity.csv",
                    REPORTS / "c064_g7_bank_compatibility.csv",
                    REPORTS / "c064_g7_concentration_diagnostics.csv",
                    REPORTS / "c064_g7_independent_source_qa.json",
                ]
            )
        },
    }
    manifest["proposal_fingerprint"] = sha(json_bytes(manifest))
    (MANIFESTS / "c064_g7_eligibility_policy_proposed_v1.json").write_bytes(json_bytes(manifest))
    return manifest


def bundle() -> str:
    public_names = (
        "canonical_baseline",
        "subject_eligibility_matrix",
        "support_matrix",
        "support_sensitivity",
        "support_notes",
        "concentration_diagnostics",
        "concentration_notes",
        "bank_compatibility",
        "bank_notes",
        "independent_source_qa",
    )
    suffixes = {"canonical_baseline": ".json", "independent_source_qa": ".json"}
    paths = []
    for name in public_names:
        suffix = suffixes.get(name, ".md" if name.endswith("_notes") else ".csv")
        paths.append(REPORTS / f"c064_g7_{name}{suffix}")
    paths.extend(MANIFESTS / f"c064_g7_mask_{axis.lower()}_proposed_v1.json" for axis in AXES)
    paths.extend(
        [
            MANIFESTS / "c064_g7_eligibility_policy_proposed_v1.json",
            Path("docs/g7_execution_report_ptbr.md"),
            Path("docs/g7_independent_qa_ptbr.md"),
        ]
    )
    members = {p.as_posix(): p.read_bytes() for p in paths}
    inventory = {
        "status": STATUS,
        "scope": "Aggregate subject-only tables, subject masks and documentation",
        "members": {
            name: {"bytes": len(body), "sha256": sha(body)} for name, body in members.items()
        },
    }
    members["INVENTORY.json"] = json_bytes(inventory)
    target = REPORTS / "m1_1_c064_G7_PROPOSED_BUNDLE.zip"
    with ZipFile(target, "w") as archive:
        for name, body in sorted(members.items()):
            archive.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == members.keys()
        assert all(archive.read(name) == body for name, body in members.items())
    return sha(target.read_bytes())


if __name__ == "__main__":
    print(integrate()["proposal_fingerprint"])
