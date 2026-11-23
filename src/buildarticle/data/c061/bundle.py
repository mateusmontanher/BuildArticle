"""Self-contained, verifiable C0.6.1 review bundle (ZIP + manifest with SHA-256 per member)."""

import hashlib
import json
import subprocess
import sys
import zipfile
from typing import Any

from buildarticle.data.c06 import queue as q
from buildarticle.data.c06.cli import OUT, ROOT
from buildarticle.data.c061 import routing
from buildarticle.data.c061.artifacts import OUT61, VERDICTS

REPORTS = ROOT / "data/reports"
ZIP_PATH = REPORTS / "m1_1_c061_REVIEW_BUNDLE.zip"
README = """# C0.6.1 review bundle (Haiku + Jev V3 + Sonnet) — READ FIRST

Hybrid labeling experiment on the frozen taxonomy `pedagogical-hierarchical-c0.5.2-v1`. **No human
gold exists.** Agreement between models is not accuracy; Sonnet verdicts are AI adjudications.
**Zero new Jev requests were made and zero USD were spent** (`jev_requests.jsonl` is empty).

1. `report.md` — full report (pt-BR) with 18 diagnostic cases. `test_report.md` — QA evidence.
2. `equivalence_audit.csv` + `content_key_equivalence_manifest.json` — Gate G0 (all 32,558 hashes).
3. `production_v2_pass1_pass2.csv` — Gate G1 (200 content keys, two independent Haiku v2 passes).
4. `routing_policy.json` (frozen config + hash), `routed_vs_random_control.csv`,
   `routing_decisions_*.csv` — Gate G2.
5. `haiku_jev_paired.csv` — cached Jev V3 pairing (69 observations; only 4 production keys).
6. `adjudication_cases.csv`, `adjudication_verdicts.json`, `consolidated_labels.jsonl` — tag-level
   consolidation with provenance (`review_status` is provenance, not correctness).
7. `budget_plan.json` — unauthorized financial plans; `metrics.json` — every number in the report.
8. `pass2_raw_outputs/`, `pass2_queue_*.jsonl`, `checkpoint-full-v2-pass2.json`,
   `worker-instructions-v2.md`, `taxonomy-worker-view.md`, `taxonomy_frozen.json` — exact inputs.
`manifest.json` lists SHA-256 for every member; `experiment_manifest.json` lists versions and seeds.
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def build() -> dict[str, Any]:
    db = q.open_readonly(OUT / "c06-queue.sqlite3")
    members: dict[str, bytes] = {"README_FIRST.md": README.encode()}
    files = {
        "report.md": REPORTS / "m1_1_c061_report.md",
        "test_report.md": REPORTS / "m1_1_c061_test_report.md",
        "equivalence_audit.csv": OUT61 / "equivalence/equivalence_audit.csv",
        "content_key_equivalence_manifest.json": OUT61
        / "equivalence/content_key_equivalence_manifest.json",
        "production_v2_pass1_pass2.csv": OUT61 / "production_v2_pass1_pass2.csv",
        "haiku_jev_paired.csv": OUT61 / "haiku_jev_paired.csv",
        "routing_policy.json": OUT61 / "routing_policy.json",
        "routed_vs_random_control.csv": OUT61 / "routed_vs_random_control.csv",
        "routing_decisions_production.csv": OUT61 / "routing_decisions_production.csv",
        "routing_decisions_pilot.csv": OUT61 / "routing_decisions_pilot.csv",
        "adjudication_cases.csv": OUT61 / "adjudication_cases.csv",
        "adjudication_verdicts.json": VERDICTS,
        "consolidated_labels.jsonl": OUT61 / "consolidated_labels.jsonl",
        "taxonomy_frozen.json": OUT61 / "taxonomy_frozen.json",
        "metrics.json": OUT61 / "metrics.json",
        "budget_plan.json": OUT61 / "budget_plan.json",
        "jev_requests.jsonl": OUT61 / "jev_requests.jsonl",
        "checkpoint-full-v2-pass2.json": OUT / "checkpoint-full-v2-pass2.json",
        "worker-instructions-v2.md": ROOT / "configs/c06/worker-instructions-v2.md",
        "taxonomy-worker-view.md": OUT / "taxonomy-worker-view.md",
    }
    for name, path in files.items():
        members[name] = path.read_bytes()
    for f in sorted((OUT61 / "pass2-input").glob("*.jsonl")):
        members[f"pass2_inputs/{f.name}"] = f.read_bytes()
    for r in db.execute(
        "SELECT pass_id, shard, attempt, raw_text FROM raw_outputs WHERE pass_id='full-v2-pass2'"
    ):
        members[f"pass2_raw_outputs/{r[0]}__shard-{r[1]}__attempt-{r[2]}.jsonl"] = r[3].encode()
    res = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM results WHERE pass_id='full-v2-pass2' ORDER BY item_hash"
        )
    ]
    for d in res:
        d["record"] = json.loads(d.pop("record_json"))
    members["pass2_queue_results.jsonl"] = "".join(
        json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n" for d in res
    ).encode()
    members["pass2_queue_batches.jsonl"] = "".join(
        json.dumps({**dict(r), "usage": json.loads(r["usage_json"])}, sort_keys=True, default=str)
        + "\n"
        for r in db.execute("SELECT * FROM batches WHERE pass_id='full-v2-pass2' ORDER BY shard")
    ).encode()
    metrics = json.loads(members["metrics.json"])
    plans = json.loads(members["budget_plan.json"])["plans"]
    exp = {
        "experiment": "C0.6.1 hybrid pedagogical labeling",
        "git_head_before_commit": _git("rev-parse", "HEAD"),
        "python": sys.version.split()[0],
        "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
        "haiku_protocol": "c0.6-haiku-direct-v2",
        "jev_verifier": {
            "model": "jev-1.14.0",
            "protocol": "c0.5.2-jev-hier-choice-noul-v3",
            "mode": "cache-only",
            "new_requests": 0,
            "new_usd_spent": 0.0,
        },
        "model_identity": {
            "haiku": "self-reported claude-haiku-5-5; requested model=haiku, effort=high via the "
            "native Agent tool; harness did not confirm identity or effort (UNVERIFIED)",
            "sonnet": "claude-sonnet-5-5 (session model)",
            "t3_delegate_task": "unavailable: t3-code MCP failed to connect (InvalidHTTPResponse)",
        },
        "seeds": {
            "pass2_order_salt": "c061-pass2-order-v1",
            "control": routing.CONFIG["random_control"],
            "adjudication_order": "sha256('c061-adj-v1|unit_id') ascending",
        },
        "hashes": {
            "worker_instructions_v2_sha256": _sha(members["worker-instructions-v2.md"]),
            "taxonomy_worker_view_sha256": _sha(members["taxonomy-worker-view.md"]),
            "taxonomy_frozen_sha256": _sha(members["taxonomy_frozen.json"]),
            "routing_config_sha256": routing.CONFIG_SHA256,
            "routing_policy_file_sha256": _sha(members["routing_policy.json"]),
            "equivalence_manifest_sha256": _sha(members["content_key_equivalence_manifest.json"]),
            "pass2_input_sha256": {
                k: _sha(v) for k, v in sorted(members.items()) if k.startswith("pass2_inputs/")
            },
            "plan_fingerprints": {k: v["plan_fingerprint"] for k, v in plans.items()},
        },
        "denominators": {
            "hashes": 32558,
            "content_keys": 22484,
            "production_keys_two_passes": metrics["g1_production_pass1_pass2"]["overall"]["n"],
            "jev_paired_observations": metrics["g3_jev_cache"]["paired_observations"],
        },
        "preserved": "C0-C0.6 identity ledger, caches, V1-V4 labels and C0.6 queue rows untouched",
    }
    members["experiment_manifest.json"] = (json.dumps(exp, indent=1) + "\n").encode()
    manifest = {
        "bundle": "m1_1_c061_REVIEW_BUNDLE",
        "human_gold": False,
        "members": {k: {"sha256": _sha(v), "bytes": len(v)} for k, v in sorted(members.items())},
    }
    members["manifest.json"] = (json.dumps(manifest, indent=1) + "\n").encode()
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(members.items()):
            z.writestr(zipfile.ZipInfo(name, (2026, 11, 23, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return verify()


def verify() -> dict[str, Any]:
    with zipfile.ZipFile(ZIP_PATH) as z:
        manifest = json.loads(z.read("manifest.json"))
        bad = [n for n, m in manifest["members"].items() if _sha(z.read(n)) != m["sha256"]]
        names = set(z.namelist()) - {"manifest.json"}
    return {
        "zip": str(ZIP_PATH),
        "zip_sha256": _sha(ZIP_PATH.read_bytes()),
        "zip_bytes": ZIP_PATH.stat().st_size,
        "members": len(names),
        "hash_mismatches": bad,
        "undeclared_members": sorted(names - set(manifest["members"])),
    }


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
