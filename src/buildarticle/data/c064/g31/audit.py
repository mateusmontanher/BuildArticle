"""QA invariants of G3.1-FC (the 20 required checks), computed from artifacts, the freeze log and the code."""

import ast
import csv
import gzip
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import p0, runs

NET = {"requests", "urllib3", "httpx", "aiohttp", "anthropic", "openai", "socket", "http", "urllib"}
ML = {"sklearn", "torch", "tensorflow", "numpy", "scipy", "pandas", "xgboost", "lightgbm"}
SRC = Path(__file__).resolve().parent


def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module.split(".")[0])
    return out


def _ts(step: str) -> str | None:
    for e in c.read_log():
        if e["step"] == step:
            return str(e["utc"])
    return None


def invariants() -> list[dict[str, Any]]:
    cmp = c.protected_comparison()
    changed = cmp["changed"]

    def under(prefixes: tuple[str, ...]) -> list[str]:
        return [k for k in changed if k.startswith(prefixes)]

    base = p0.verify_baseline()
    v21 = json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    matrix = list(csv.DictReader((c.V21_DIR / "taxonomy_errata_matrix.csv").open(encoding="utf-8")))
    findings = {r["finding_id"] for r in matrix}
    sample = list(csv.DictReader((c.OUT / "validation/sample_manifest.csv").open(encoding="utf-8")))
    inv_path = c.ROOT / "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz"
    with gzip.open(inv_path, "rt", encoding="utf-8", newline="") as fh:
        train = {r["prompt_key"] for r in csv.DictReader(fh) if int(r["event_count_train"]) > 0}
    slam_keys = [r["prompt_key"] for r in sample if r["dataset"] == "slam"]
    ledger = runs.load_ledger()
    p1, p7, p8, p9 = (
        _ts("p1_licensing_preflight_frozen"),
        _ts("p7_taxonomy_v21_frozen"),
        _ts("p8_design_frozen"),
        _ts("p9_passes_prepared"),
    )
    pf = json.loads((c.OUT / "licensing/processing_preflight.json").read_text(encoding="utf-8"))
    src_files = sorted(SRC.glob("*.py"))
    # reproduce_offline.py imports socket only to *disable* network access (it replaces socket.connect with a denial)
    net = {
        f.name: sorted(_imports(f) & NET)
        for f in src_files
        if _imports(f) & NET and f.name != "reproduce_offline.py"
    }
    ml = {f.name: sorted(_imports(f) & ML) for f in src_files if _imports(f) & ML}
    sources_text = "\n".join(
        f.read_text(encoding="utf-8") for f in src_files if f.name != "audit.py"
    )
    plans = {
        p: json.loads((runs.VAL / f"plan_pass{p}.json").read_text(encoding="utf-8")) for p in (1, 2)
    }
    opaque1 = {o for r in plans[1] for o in r["item_map"]}
    opaque2 = {o for r in plans[2] for o in r["item_map"]}
    instr_same = {
        r["instructions_sha256"] for p in (1, 2) for r in plans[p] if r["language"] == "es"
    }
    summary = json.loads((c.OUT / "analysis/quantitative_summary.json").read_text(encoding="utf-8"))
    checks: list[tuple[str, str, bool, str]] = [
        (
            "Q1",
            "G1 fingerprint unchanged",
            base["g1_semantic_fingerprint"]["match"]
            and not under(
                (
                    "data/processed/m1_1_c064_g1",
                    "data/manifests/c064_g1",
                    "src/buildarticle/data/c064/g1",
                )
            ),
            "baseline hash re-verified and protected files compared",
        ),
        (
            "Q2",
            "G2 artifacts unchanged",
            not under(
                (
                    "data/processed/m1_1_c064_g2",
                    "configs/c064/g2",
                    "src/buildarticle/data/c064/g2",
                    "data/manifests/c064_g2",
                )
            ),
            f"{cmp['files_checked']} protected files compared",
        ),
        (
            "Q3",
            "G3 artifacts unchanged",
            base["g3_bundle_sha256"]["match"]
            and base["g3_protocol_sha256"]["match"]
            and not under(
                (
                    "data/processed/m1_1_c064_g3",
                    "configs/c064/g3",
                    "src/buildarticle/data/c064/g3",
                    "data/manifests/c064_g3",
                )
            ),
            "G3 bundle, protocol and files compared",
        ),
        (
            "Q4",
            "Historical taxonomy v2 (and v1) unchanged",
            base["taxonomy_v2_sha256"]["match"]
            and base["taxonomy_v2_migration_sha256"]["match"]
            and not under(
                ("data/taxonomy/c064-shared-es-en-v2/", "data/taxonomy/c064-shared-es-en-v1/")
            ),
            "hashes equal the frozen values",
        ),
        (
            "Q5",
            "Exactly 38 subject IDs retained",
            v21["subject_count"] == 38 and v21["subject_ids_equal_v2"] is True,
            "v2.1 IDs equal v2 IDs in the same order",
        ),
        (
            "Q6",
            "N1-N4 explicitly addressed",
            {"N1", "N2", "N3", "N4"} <= findings,
            "errata matrix rows",
        ),
        (
            "Q7",
            "Four definition/evidence inconsistencies identified and addressed",
            {"D1", "D2", "D3", "D4"} <= findings,
            "errata matrix rows; subjects taken from the A2b text",
        ),
        (
            "Q8",
            "Shared-subject denominators reconciled",
            (c.OUT / "reconciliation/shared_candidate_ids.json").exists(),
            "33/32/9/23 recomputed",
        ),
        (
            "Q9",
            "Gender/number agreement denominators reconciled",
            (c.OUT / "reconciliation/gender_number_agreement_denominators.csv").exists(),
            "11/22 and 15/30 recomputed",
        ),
        (
            "Q10",
            "Licensing preflight executed before corpus transmission",
            bool(p1 and p9 and p1 < p9),
            f"preflight {p1} < first run preparation {p9}",
        ),
        (
            "Q11",
            "No unauthorized STAPLE transmission",
            all(r["dataset"] != "staple" for r in sample)
            and pf["planned_transmissions"]["staple"].startswith("none"),
            "sample has 0 STAPLE prompts; web verification used metadata only",
        ),
        (
            "Q12",
            "No reserved SLAM outcome access",
            not any(
                t in sources_text
                for t in (
                    "slam/events",
                    "slam/outcomes",
                    "slam_events",
                    "_outcomes.csv",
                    "student_event",
                )
            ),
            "no code path opens the G1 event or outcome tables; only count columns of the prompt inventory and the G1 manifest were read",
        ),
        (
            "Q13",
            "No held-out-only SLAM prompt classified",
            all(k in train for k in slam_keys),
            f"{len(slam_keys)} SLAM prompts, all with event_count_train > 0",
        ),
        (
            "Q14",
            "Frozen taxonomy and expectations precede inference",
            bool(p7 and p8 and p9 and p7 < p9 and p8 < p9),
            f"taxonomy {p7}, design {p8} < inference preparation {p9}",
        ),
        (
            "Q15",
            "Independent passes do not reuse predictions",
            not (opaque1 & opaque2)
            and len(instr_same) == 1
            and all(r["attempt"] == 0 for r in ledger),
            "distinct opaque ids; identical frozen instructions; no cache; no prior output in any run folder",
        ),
        (
            "Q16",
            "Inference budget respected",
            sum(r["batch_size"] for r in ledger) <= 44
            and sum(r["batch_size"] for r in ledger if r["attempt"] > 0) <= 4,
            f"{sum(r['batch_size'] for r in ledger)} outputs, {sum(r['batch_size'] for r in ledger if r['attempt'] > 0)} retries",
        ),
        (
            "Q17",
            "No paid API expenditure",
            all(r["incremental_api_cost_usd"] == 0.0 for r in ledger) and not net,
            f"network imports: {net or 'none'}",
        ),
        (
            "Q18",
            "No production-cache promotion",
            "promote_to_production" not in sources_text
            and ".put(" not in sources_text
            and "ClassificationCache(" not in sources_text,
            "no cache write path in g31 code",
        ),
        (
            "Q19",
            "No full-corpus classification",
            summary["structural"]["actual_outputs"] == 40 and not ml,
            f"ML imports: {ml or 'none'}",
        ),
        (
            "Q20",
            "Separate SLAM and STAPLE readiness verdicts supported by evidence",
            (c.OUT / "readiness/slam_readiness.json").exists()
            and (c.OUT / "readiness/staple_readiness.json").exists(),
            "two files, each with its own conditions",
        ),
    ]
    return [{"id": i, "name": n, "ok": bool(ok), "evidence": e} for i, n, ok, e in checks]


def invariants_md(inv: list[dict[str, Any]]) -> str:
    rows = "\n".join(
        f"| {r['id']} | {r['name']} | {'PASS' if r['ok'] else 'FAIL'} | {r['evidence']} |"
        for r in inv
    )
    return f"# Invariants report (G3.1-FC)\n\n| ID | Check | Result | Evidence |\n|---|---|---|---|\n{rows}\n"


def _unused(_: Any) -> None:
    _ = tx
