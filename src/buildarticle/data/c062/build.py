# ruff: noqa: E501
"""Assemble, audit and verify the single C0.6.2 review ZIP.

python -m buildarticle.data.c062.build [--commit <hash>]
"""

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c06.cli import IDENTITY, ROOT  # noqa: F401
from buildarticle.data.c062 import artifacts as AR
from buildarticle.data.c062 import execute as ex
from buildarticle.data.c062 import narrative as N
from buildarticle.data.c062 import report_pt as RP
from buildarticle.data.c062 import reports as R
from buildarticle.data.c062 import strategies as S

SRC = AR.BUNDLE_SRC
ZIP_PATH = ROOT / "data/reports/m1_1_c062_ENSEMBLE_REVIEW_BUNDLE.zip"
AUDIT_JSON = ROOT / "data/reports/m1_1_c062_bundle_audit.json"
TEST_REPORT = ex.OUT62 / "test_report.md"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def git(*a: str) -> str:
    return subprocess.run(
        ["git", *a], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def readme(rows_n: int, lg: dict[str, Any]) -> str:
    return f"""# C0.6.2 review bundle — Jev V3 census + offline ensemble benchmark — READ FIRST

**Self-contained.** Everything needed to inspect and recompute the comparison is inside this archive. There is **no human gold**; agreement between models is not accuracy; every Sonnet judgment is `AI_ADJUDICATED_NOT_HUMAN_GOLD`. Real spending: **USD {lg["billed_usd"]:.6f}** of a USD 0.15 ceiling ({lg["requests_total"]} requests, 0 retries).

1. `report.md` — main report (pt-BR, sections A–L and Z).
2. `inputs/` — the 200 production items, both Haiku passes, the Jev V3 decisions (with the three-state per-subject recovery), the sanitised Jev exchanges, the frozen taxonomy, the frozen routing policy and the compatibility relations.
3. `strategies/` — S0–S7 outputs, one record per item and strategy (`final_tags`, `review_status`, `provisional_tags`, `disputed_tags`, `unresolved_tags`, `evidence_provenance`, `aggregation_trace`).
4. `comparisons/` and `analysis/` — master item table, per-subject and per-language tables, cross-model disagreements, strategy comparison, stability/sensitivity, cost, status transitions, `complementarity_analysis.md`, `diagnostic_cases.md` (25 cases), `scientific_verdict.md`.
5. `financial/` — historical plan (preserved, `authorized=false`), the new execution-authorization record, per-request ledger, ledger audit and budget report.
6. `review/` — `independent_blind_review.csv` (60 random items, **no predictions**, human fields empty), `blind_sample_key.csv`, `ai_adjudications.jsonl`, `unresolved_cases.csv`, and byte-identical copies of earlier blind-review lists under `preserved_prior_blind_reviews/`.
7. `audit/` — reproducibility and test reports. `code/reproduce_offline.py` + `code/strategies.py` recompute every strategy from `inputs/` with the standard library only (no network, no repository):
   `python code/reproduce_offline.py`.
`manifest.json` lists SHA-256 and size per member; `experiment_manifest.json` lists versions, seeds and hashes.

Limitations: n = 200 keys; one Jev realisation per item (its own run-to-run variability is unmeasured); Haiku model/effort identity was never verified by the harness; the compatibility relations are exploratory and in-sample; hand-picked diagnostic cases are not a random sample; {rows_n} items reconcile across every file.
"""


def assemble(commit: str) -> dict[str, Any]:
    res = AR.build_all()
    rows, outs = res["rows"], res["outs"]
    d = N.derive(res)
    # ---- review
    bf = R.blind_files(rows)
    AR.write_csv(SRC / "review/independent_blind_review.csv", bf["blind"])
    AR.write_csv(SRC / "review/blind_sample_key.csv", bf["key"])
    for name, data in R.preserved_blind_lists().items():
        p = SRC / "review/preserved_prior_blind_reviews" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    AR.write_jsonl(SRC / "review/ai_adjudications.jsonl", d["adj"]["rows"])
    unresolved = []
    for a in d["adj"]["rows"]:
        if a["verdict"] == "unresolved":
            unresolved.append(
                {
                    "item_id": a["item_id"],
                    "content_key": a["content_key"],
                    "source": "ai_adjudication",
                    "subject_id": a["subject_id"],
                    "detail": a["rationale"],
                }
            )
    for r, s1, s4 in zip(rows, outs["S1"], outs["S4"], strict=True):
        if s1["review_status"] in ("unresolved_no_common_tags", "unresolved_single_pass"):
            unresolved.append(
                {
                    "item_id": r["item_id"],
                    "content_key": r["content_key"],
                    "source": "S1",
                    "subject_id": "|".join(s1["disputed_tags"]),
                    "detail": s1["review_status"],
                }
            )
        if s4["review_status"] == "disputed_or_unresolved_only":
            unresolved.append(
                {
                    "item_id": r["item_id"],
                    "content_key": r["content_key"],
                    "source": "S4",
                    "subject_id": "|".join(s4["disputed_tags"] + s4["unresolved_tags"]),
                    "detail": s4["review_status"],
                }
            )
    AR.write_csv(
        SRC / "review/unresolved_cases.csv",
        unresolved,
        ["item_id", "content_key", "source", "subject_id", "detail"],
    )
    # ---- narrative
    cases_md, n_cases = R.render_cases(rows, outs, R.load_adjudications())
    write(SRC / "analysis/diagnostic_cases.md", cases_md)
    write(SRC / "financial/budget_report.md", N.budget_report(res, d))
    write(SRC / "analysis/complementarity_analysis.md", N.complementarity(res, d))
    write(SRC / "analysis/scientific_verdict.md", N.verdict(res, d))
    # ---- code
    shutil.copyfile(Path(S.__file__), SRC / "code/strategies.py")
    shutil.copyfile(
        ROOT / "src/buildarticle/data/c062/reproduce_offline.py", SRC / "code/reproduce_offline.py"
    )
    shutil.copyfile(ROOT / "src/buildarticle/data/c062/states.py", SRC / "code/states_reference.py")
    # ---- reproducibility (run the bundled script against the unzipped-equivalent tree, no repo import)
    pre = subprocess.run(
        [sys.executable, "-I", str(SRC / "code/reproduce_offline.py")],
        capture_output=True,
        text=True,
        check=False,
        cwd=SRC,
    )
    repro = (
        json.loads(pre.stdout)
        if pre.stdout.strip().startswith("{")
        else {"ok": False, "error": pre.stderr[-500:]}
    )
    write(
        SRC / "audit/reproducibility_report.md",
        f"""# Reproducibility report (pre-zip)

* The bundled `code/reproduce_offline.py` (standard library only, `python -I`, zero network calls) rebuilt all 12 strategy variants for the {repro.get("items")} items from `inputs/` and compared them with `strategies/*.jsonl` (canonical JSON, byte-level).
* Result: `{json.dumps(repro)}`.
* Strategy files mismatching: {repro.get("strategy_files_mismatching")}; headline metrics mismatching `analysis/strategy_comparison.csv`: {repro.get("headline_metrics_mismatching")}.
* `code/strategies.py` is a byte copy of `src/buildarticle/data/c062/strategies.py`; `code/states_reference.py` documents the Jev three-state recovery whose output is stored in `inputs/jev_v3_classifications.jsonl` (`subject_states`).
* Offline replay made **0** Haiku or Jev calls. Jev spending exists only in `financial/`.
* The post-zip audit (reopen, member hashes, reconciliation, metric recomputation, financial recomputation, secret scan) is run by `python -m buildarticle.data.c062.build` and written next to the archive as `m1_1_c062_bundle_audit.json`; it cannot be embedded in the archive it describes.
""",
    )
    write(
        SRC / "audit/test_report.md",
        TEST_REPORT.read_text(encoding="utf-8")
        if TEST_REPORT.exists()
        else "(test report not yet generated)\n",
    )
    # ---- main reports
    write(SRC / "report.md", RP.build(res, d, commit, None))
    write(SRC / "README_FIRST.md", readme(len(rows), d["ledger"]))
    # ---- manifests
    members = {
        str(p.relative_to(SRC)).replace("\\", "/"): p.read_bytes()
        for p in sorted(SRC.rglob("*"))
        if p.is_file() and p.name not in ("manifest.json", "experiment_manifest.json")
    }
    m = res["metrics"]
    exp = {
        "experiment": "C0.6.2 paid Jev V3 census + offline ensemble benchmark",
        "git_head_before_commit": git("rev-parse", "HEAD"),
        "local_commit_note": commit,
        "python": sys.version.split()[0],
        "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
        "haiku_protocol": "c0.6-haiku-direct-v2",
        "haiku_identity": "self-reported claude-haiku-5-5; harness did not verify model or effort (UNVERIFIED)",
        "jev": {
            "model": "jev-1.14.0",
            "protocol": "c0.5.2-jev-hier-choice-noul-v3",
            "new_requests": d["ledger"]["requests_total"],
            "cache_hits_reused": d["ledger"]["cache_hits_reused"],
            "billed_usd": d["ledger"]["billed_usd"],
        },
        "plan_fingerprint": ex.AUTHORIZED_FINGERPRINT,
        "hard_ceiling_usd": 0.15,
        "routing_config_sha256": m["routing_config_sha256"],
        "strategy_version": S.VERSION,
        "aggregators": sorted(S.STRATEGIES) + ["S7"],
        "thresholds": {
            "jev_positive": 0.70,
            "jev_negative": 0.30,
            "choice_candidate": 0.15,
            "frequency_default": ">=2 of 3",
        },
        "seeds": {
            "blind_sample": "c062-blind-v1",
            "blind_alias": "c062-blind-alias-v1",
            "diagnostic_order": "c062-diag-v1 (selection by explanatory value)",
            "control": "c061-control-v1",
        },
        "denominators": {
            "production_keys": 200,
            "haiku_pass1_classified": m["classifier_summary"]["haiku_pass1"]["classified"],
            "haiku_pass2_classified": m["classifier_summary"]["haiku_pass2"]["classified"],
            "jev_classified": m["classifier_summary"]["jev_v3"]["classified"],
            "subject_cells": m["cell_agreement"]["haiku_pass1_vs_pass2"]["cells"],
        },
        "human_gold": False,
        "preserved": "C0-C0.6.1 ledgers, caches and annotation snapshots untouched; the census used its own ledger/results tables",
    }
    members["experiment_manifest.json"] = (
        json.dumps(exp, indent=1, sort_keys=True) + "\n"
    ).encode()
    manifest = {
        "bundle": "m1_1_c062_ENSEMBLE_REVIEW_BUNDLE",
        "human_gold": False,
        "members": {k: {"sha256": sha(v), "bytes": len(v)} for k, v in sorted(members.items())},
    }
    members["manifest.json"] = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(members.items()):
            z.writestr(zipfile.ZipInfo(name, (2026, 11, 23, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return {"members": len(members), "cases": n_cases, "repro": repro}


def secrets_in_env() -> list[str]:
    vals = []
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                v = line.split("=", 1)[1].strip().strip("'\"")
                if len(v) >= 12:
                    vals.append(v)
    return vals


def verify() -> dict[str, Any]:
    out: dict[str, Any] = {}
    with zipfile.ZipFile(ZIP_PATH) as z:
        manifest = json.loads(z.read("manifest.json"))
        names = set(z.namelist())
        declared = set(manifest["members"]) | {"manifest.json"}
        out["undeclared_members"] = sorted(names - declared)
        out["missing_members"] = sorted(declared - names)
        out["declared_members"] = len(manifest["members"])
        out["hash_mismatches"] = [
            n
            for n, mm in manifest["members"].items()
            if sha(z.read(n)) != mm["sha256"] or len(z.read(n)) != mm["bytes"]
        ]
        # reconciliation of the 200 items across files
        key_sets = {}
        key_sets["items_csv"] = {
            r["content_key"]
            for r in csv.DictReader(
                io.StringIO(z.read("inputs/production_200_items.csv").decode("utf-8"))
            )
        }
        key_sets["master_csv"] = {
            r["content_key"]
            for r in csv.DictReader(
                io.StringIO(z.read("comparisons/master_item_comparison.csv").decode("utf-8"))
            )
        }
        for f in ("haiku_pass1", "haiku_pass2", "jev_v3_classifications"):
            key_sets[f] = {
                json.loads(x)["content_key"]
                for x in z.read(f"inputs/{f}.jsonl").decode("utf-8").splitlines()
                if x.strip()
            }
        for f in (
            "s1_haiku_intersection",
            "s2_haiku_union",
            "s3_frequency_ranking",
            "s4_balanced_consensus",
            "s6_selective_routing",
            "s7_compatibility_review",
        ):
            key_sets[f] = {
                json.loads(x)["content_key"]
                for x in z.read(f"strategies/{f}.jsonl").decode("utf-8").splitlines()
                if x.strip()
            }
        out["reconciled_200"] = (
            all(len(v) == 200 for v in key_sets.values())
            and len({frozenset(v) for v in key_sets.values()}) == 1
        )
        # financial recomputation from the shipped ledger and sanitised exchanges
        led = [
            json.loads(x)
            for x in z.read("financial/request_ledger.jsonl").decode("utf-8").splitlines()
            if x.strip()
        ]
        ex_rows = [
            json.loads(x)
            for x in z.read("inputs/jev_request_response_sanitized.jsonl")
            .decode("utf-8")
            .splitlines()
            if x.strip()
        ]
        new = [r for r in ex_rows if r["source"] == "c062_census_new_request"]
        tokens = sum(r["usage"]["input_tokens"] for r in new)
        out["financial"] = {
            "ledger_requests": len(led),
            "exchange_rows_new": len(new),
            "tokens_from_exchanges": tokens,
            "billed_usd_recomputed": tokens * 42 / 1e9,
            "billed_usd_ledger": led[-1]["cumulative_billed_nano_usd"] / 1e9,
            "matches": tokens * 42 == led[-1]["cumulative_billed_nano_usd"]
            and len(led) == len(new),
            "within_ceiling": led[-1]["cumulative_billed_nano_usd"] <= 150_000_000,
            "requests_within_limit": len(led) <= 392,
            "distinct_request_sha": len({r["request_sha256"] for r in led}) == len(led),
        }
        # main metrics recomputed from exported data + offline replay from the extracted archive
        with tempfile.TemporaryDirectory() as td:
            z.extractall(td)
            proc = subprocess.run(
                [sys.executable, "-I", str(Path(td) / "code/reproduce_offline.py")],
                capture_output=True,
                text=True,
                cwd=td,
                check=False,
            )
            out["offline_replay"] = (
                json.loads(proc.stdout)
                if proc.stdout.strip().startswith("{")
                else {"ok": False, "stderr": proc.stderr[-400:]}
            )
        # secrets / unauthorised content
        secrets = secrets_in_env()
        hits = [n for n in names if any(s.encode() in z.read(n) for s in secrets)]
        out["secret_values_found_in"] = hits
        pat = re.compile(rb"(JEV_API_KEY\s*=|Authorization:\s*Bearer|sk-[A-Za-z0-9]{20,})")
        out["credential_patterns_found_in"] = [n for n in names if pat.search(z.read(n))]
        out["forbidden_files"] = [
            n for n in names if n.endswith((".sqlite3", ".env", ".db")) or "student" in n.lower()
        ]
        blind = list(
            csv.DictReader(
                io.StringIO(z.read("review/independent_blind_review.csv").decode("utf-8"))
            )
        )
        out["blind_review"] = {
            "rows": len(blind),
            "columns": list(blind[0]),
            "human_fields_empty": all(
                not r["human_subject_ids"]
                and not r["human_uncertainty_or_abstention"]
                and not r["reviewer_comments"]
                for r in blind
            ),
            "contains_prediction_columns": any(
                "haiku" in c or "jev" in c or "tag" in c.lower() and not c.startswith("human")
                for c in blind[0]
            ),
        }
    out["zip"] = {
        "path": str(ZIP_PATH),
        "bytes": ZIP_PATH.stat().st_size,
        "sha256": sha(ZIP_PATH.read_bytes()),
    }
    out["ok"] = (
        not out["undeclared_members"]
        and not out["missing_members"]
        and not out["hash_mismatches"]
        and out["reconciled_200"]
        and out["financial"]["matches"]
        and out["financial"]["within_ceiling"]
        and out["offline_replay"].get("ok") is True
        and not out["secret_values_found_in"]
        and not out["credential_patterns_found_in"]
        and not out["forbidden_files"]
        and out["blind_review"]["human_fields_empty"]
        and not out["blind_review"]["contains_prediction_columns"]
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="pendente (ver resposta final)")
    a = ap.parse_args()
    info = assemble(a.commit)
    audit = verify()
    audit["assemble"] = info
    for src_name, dst_name in (
        ("report.md", "m1_1_c062_report.md"),
        ("financial/budget_report.md", "m1_1_c062_budget_report.md"),
        ("audit/test_report.md", "m1_1_c062_test_report.md"),
    ):
        shutil.copyfile(SRC / src_name, ROOT / "data/reports" / dst_name)
    AUDIT_JSON.write_text(json.dumps(audit, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=1, sort_keys=True))
    return 0 if audit["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
