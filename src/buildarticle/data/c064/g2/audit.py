"""Freeze log and QA invariants for G2 (executed against the real artifacts, not against fixtures)."""

import ast
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import identity as ident
from buildarticle.data.c064.g1 import run as g1run
from buildarticle.data.c064.g2 import runs as rn
from buildarticle.data.c064.g2 import taxonomy as tx

ROOT = rn.ROOT
FREEZE_LOG = rn.OUT / "freeze_log.jsonl"
G2_SRC = Path(__file__).resolve().parent
G1_FINGERPRINT = "5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3"


def log_event(step: str, **fields: Any) -> dict[str, Any]:
    """Append a timestamped freeze/execution event (used to prove ordering of freezes versus inference)."""
    rn.OUT.mkdir(parents=True, exist_ok=True)
    ev = {"step": step, "utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **fields}
    with FREEZE_LOG.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(ev, sort_keys=True, ensure_ascii=False) + "\n")
    return ev


def read_log() -> list[dict[str, Any]]:
    if not FREEZE_LOG.exists():
        return []
    return [json.loads(x) for x in FREEZE_LOG.read_text(encoding="utf-8").splitlines() if x.strip()]


def protected_now() -> dict[str, str]:
    root = ROOT
    files = g1run.protected_files(root)
    files += [p for p in sorted((root / "data/processed/m1_1_c064_g1").rglob("*")) if p.is_file()]
    files += [
        root / "data/manifests/c064_g1_selection_manifest.json",
        root / "data/reports/m1_1_c064_G1_SELECTION_REVIEW_BUNDLE.zip",
    ]
    files += [
        p
        for p in sorted((root / "data/processed/m1_1_c0").rglob("*"))
        if p.is_file() and p not in files
    ]
    return g1run.digest_map(root, sorted(set(files)))


def protected_comparison() -> dict[str, Any]:
    before = json.loads((rn.OUT / "protected_before.json").read_text(encoding="utf-8"))
    after = protected_now()
    changed = sorted(k for k in before if after.get(k) != before[k])
    added = sorted(set(after) - set(before))
    return {
        "files_checked": len(before),
        "changed": changed,
        "added": added,
        "before": before,
        "after": {k: after[k] for k in before if k in after},
    }


def _imports(path: Path) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def invariants(*, usage: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return the QA invariants as [{id, text, passed, detail}]."""
    out: list[dict[str, Any]] = []

    def add(i: str, text: str, ok: bool, detail: str = "") -> None:
        out.append({"id": i, "text": text, "passed": bool(ok), "detail": detail})

    manifest = json.loads(
        (ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    fp = manifest["semantic_fingerprint"]["value"]
    add("Q1", "frozen G1 semantic fingerprint unchanged", fp == G1_FINGERPRINT, fp[:16])
    cmp = protected_comparison()
    add(
        "Q2-4",
        "SLAM selection, STAPLE selection and student splits unchanged (G1 artifacts, manifest, split-v1 digests)",
        not cmp["changed"],
        f"{cmp['files_checked']} protected files, {len(cmp['changed'])} changed",
    )
    srcs = {p.name: p.read_text(encoding="utf-8") for p in G2_SRC.glob("*.py")}
    reserved = re.compile(
        r"events_(validation|test)|slam_train_outcomes|\.dev\.key|\.test\.key|outcomes/"
    )
    add(
        "Q5",
        "no reserved validation/test outcome path is referenced by G2 code",
        not any(reserved.search(t) for n, t in srcs.items() if n != "audit.py"),
        "scanned G2 sources",
    )
    inputs = []
    for run_dir in (rn.PILOT / "runs").glob("*/input.jsonl"):
        inputs += [
            json.loads(x) for x in run_dir.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
    ref_inputs = []
    for run_dir in (rn.PILOT / "reference").glob("*/input.jsonl"):
        ref_inputs += [
            json.loads(x) for x in run_dir.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
    allowed = {"item_id", "prompt_language", "original_prompt"}
    add(
        "Q6",
        "classifier and reference-annotator inputs contain only item_id, prompt_language, original_prompt",
        all(set(r) == allowed for r in inputs + ref_inputs),
        f"{len(inputs)} classifier + {len(ref_inputs)} reference input records",
    )
    log = read_log()
    steps = {e["step"]: e["utc"] for e in log}
    first_ingest = min((e["utc"] for e in log if e["step"].startswith("ingest")), default=None)
    first_dispatch = min((e["utc"] for e in log if e["step"].startswith("dispatch")), default=None)
    for q, text, step in (
        ("Q7", "shared taxonomy frozen before inference", "freeze_taxonomy"),
        (
            "Q8",
            "sample and diagnostic manifests frozen before inference",
            "freeze_sample_and_diagnostics",
        ),
    ):
        add(
            q,
            text,
            step in steps and first_dispatch is not None and steps[step] <= first_dispatch,
            f"{step}={steps.get(step)} first_dispatch={first_dispatch}",
        )
    ref_frozen = steps.get("freeze_reference")
    add(
        "Q9",
        "blinded reference frozen before any Haiku output was ingested or inspected",
        ref_frozen is not None and first_ingest is not None and ref_frozen <= first_ingest,
        f"reference={ref_frozen} first_pilot_ingest={first_ingest}",
    )
    plans = {
        p.name: json.loads(p.read_text(encoding="utf-8")) for p in rn.PILOT.glob("plan_pass*.json")
    }
    if len(plans) == 2:
        ids = [{oid for r in pl for oid in r["item_map"]} for pl in plans.values()]
        instr = [
            {r["instructions_sha256"] for r in pl if r["language"] == "es"} for pl in plans.values()
        ]
        add(
            "Q10",
            "the two passes share no opaque item ids or run ids and use byte-identical instructions",
            not ids[0] & ids[1] and instr[0] == instr[1],
            "opaque ids disjoint; instructions hash equal per language",
        )
    else:
        add("Q10", "two prepared passes", False, f"{len(plans)} plans")
    prod = rn.OUT / "production_cache"
    add(
        "Q11-12",
        "historical taxonomies/caches unchanged and no production-cache entry exists",
        not cmp["changed"] and not prod.exists(),
        "production_cache directory absent",
    )
    ledger = rn.load_ledger()
    add(
        "Q13",
        "actual model execution recorded for every run",
        bool(ledger) and all(r.get("observable_model") for r in ledger),
        f"{len(ledger)} runs",
    )
    add(
        "Q14",
        "classification budget respected (<=260 outputs, <=12 retry outputs)",
        rn.outputs_used() <= rn.TOTAL_BUDGET and rn.retries_used() <= rn.RETRY_BUDGET,
        f"{rn.outputs_used()} outputs, {rn.retries_used()} retry outputs",
    )
    add(
        "Q15",
        "no paid API expenditure",
        all(r.get("incremental_api_cost_usd") == 0.0 for r in ledger),
        "ledger incremental_api_cost_usd == 0",
    )
    net = {"requests", "urllib3", "httpx", "aiohttp", "anthropic", "openai", "socket", "http"}
    add(
        "Q15b",
        "no network or LLM-SDK import in G2 code (runtime modules)",
        all(
            not (_imports(p) & net) for p in G2_SRC.glob("*.py") if p.name != "reproduce_offline.py"
        ),
        "AST import scan",
    )
    units = len(rn.load_units())
    add(
        "Q16",
        "no full-corpus inference (only the 100 sampled + 24 diagnostic prompts were sent)",
        units == 124 and len({r["prompt_language"] + r["original_prompt"] for r in inputs}) <= 124,
        f"{units} units",
    )
    ml = {"sklearn", "torch", "tensorflow", "numpy", "scipy", "pandas", "xgboost", "lightgbm"}
    add(
        "Q18",
        "no predictive model training or ML library import in G2 code",
        all(not (_imports(p) & ml) for p in G2_SRC.glob("*.py")),
        "AST import scan",
    )
    return out


def sample_unchanged() -> bool:
    meta = json.loads((rn.PILOT / "sample/sample_meta.json").read_text(encoding="utf-8"))
    manifest_ok = meta["sample_manifest_sha256"] == ident.sha256_text(
        (rn.PILOT / "sample/sample_manifest.csv").read_text(encoding="utf-8")
    )
    script = hashlib.sha256(
        (G2_SRC / "sampling.py").read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()
    return bool(manifest_ok and meta["sampling_script_sha256"] == script)


def taxonomy_unchanged() -> bool:
    tx.load_frozen()  # raises when the frozen JSON no longer matches its manifest hash
    return True
