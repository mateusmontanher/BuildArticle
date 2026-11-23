"""Independent audit of the C0.6.1 review bundle (reads only the ZIP and the source taxonomy)."""

import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c06.cli import ROOT, TAXONOMY
from buildarticle.data.c061.bundle import ZIP_PATH


def audit(zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    checks: dict[str, bool] = {}
    with zipfile.ZipFile(zip_path) as z:
        read = z.read
        manifest = json.loads(read("manifest.json"))
        checks["member_hashes_match_manifest"] = all(
            hashlib.sha256(read(n)).hexdigest() == m["sha256"]
            for n, m in manifest["members"].items()
        )
        checks["no_human_gold"] = manifest["human_gold"] is False
        eq = list(csv.DictReader(io.StringIO(read("equivalence_audit.csv").decode("utf-8"))))
        checks["equivalence_rows_32558_unique_hashes"] = (
            len(eq) == 32558 and len({r["canonical_item_hash"] for r in eq}) == 32558
        )
        checks["equivalence_22484_keys_none_invalid"] = len(
            {r["content_key"] for r in eq}
        ) == 22484 and not {r["equivalence_status"] for r in eq} - {
            "singleton_no_merge",
            "equivalent_modality_only",
        }
        p12 = list(
            csv.DictReader(io.StringIO(read("production_v2_pass1_pass2.csv").decode("utf-8")))
        )
        checks["production_pair_table_has_200_unique_keys"] = (
            len(p12) == 200 and len({r["content_key"] for r in p12}) == 200
        )
        res = [json.loads(line) for line in read("pass2_queue_results.jsonl").decode().splitlines()]
        checks["pass2_200_results_valid_provenance"] = len(res) == 200 and {
            r["provenance"] for r in res
        } == {"haiku_independent_review"}
        checks["pass2_keys_equal_pass1_keys"] = {r["item_hash"] for r in res} == {
            r["content_key"] for r in p12
        }
        inputs = "".join(
            read(n).decode("utf-8") for n in z.namelist() if n.startswith("pass2_inputs/")
        )
        checks["pass2_inputs_have_no_labels"] = (
            "all_tags" not in inputs and "classification_status" not in inputs
        )
        checks["jev_requests_log_is_empty"] = read("jev_requests.jsonl") == b""
        plans = json.loads(read("budget_plan.json"))
        checks["no_spend_and_plans_unauthorized"] = (
            plans["new_usd_spent"] == 0.0
            and plans["new_jev_requests_executed"] == 0
            and not any(p["authorized"] for p in plans["plans"].values())
        )
        policy = json.loads(read("routing_policy.json"))
        exp = json.loads(read("experiment_manifest.json"))
        checks["routing_hash_consistent"] = (
            policy["config_sha256"] == exp["hashes"]["routing_config_sha256"]
            and policy["frozen_before_jev_comparison"] is True
        )
        checks["taxonomy_unchanged"] = (
            hashlib.sha256(read("taxonomy_frozen.json")).hexdigest()
            == hashlib.sha256(TAXONOMY.read_bytes()).hexdigest()
        )
        cons = [json.loads(x) for x in read("consolidated_labels.jsonl").decode().splitlines()]
        checks["consolidated_265_units_no_gold"] = len(cons) == 265 and not any(
            c["human_gold"] for c in cons
        )
        states = {t["review_status"] for c in cons for t in c["tags"]}
        checks["tag_states_in_vocabulary"] = states <= {
            "provisional_single_model",
            "interpass_stable",
            "cross_model_corroborated",
            "disputed",
            "adjudicated_provisional",
            "unresolved",
        }
        paired = list(csv.DictReader(io.StringIO(read("haiku_jev_paired.csv").decode("utf-8"))))
        checks["paired_rows_match_metrics"] = (
            len(paired) == json.loads(read("metrics.json"))["g3_jev_cache"]["paired_observations"]
        )
    return {
        "zip": str(zip_path.relative_to(ROOT)),
        "checks": checks,
        "all_pass": all(checks.values()),
    }


if __name__ == "__main__":
    out = audit()
    print(json.dumps(out, indent=1))
    raise SystemExit(0 if out["all_pass"] else 1)
