"""QA invariants for G3, executed against the real artefacts (not fixtures)."""

import ast
import csv
import json
import re
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import runs as rn
from buildarticle.data.c064.g3 import sampling as sm
from buildarticle.data.c064.g3 import taxonomy_v2 as t2

G3_SRC = Path(__file__).resolve().parent
NET = {"requests", "urllib3", "httpx", "aiohttp", "anthropic", "openai", "socket", "http"}
ML = {"sklearn", "torch", "tensorflow", "numpy", "scipy", "pandas", "xgboost", "lightgbm"}


def _imports(path: Path) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def _first(log: list[dict[str, Any]], pred: Any) -> str | None:
    ts = [e["utc"] for e in log if pred(e["step"])]
    return min(ts) if ts else None


def invariants() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def add(i: str, text: str, ok: bool, detail: str = "") -> None:
        out.append({"id": i, "text": text, "passed": bool(ok), "detail": detail})

    log = c.read_log()
    steps = {e["step"]: e["utc"] for e in log}
    manifest = json.loads(
        (c.ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    fp = manifest["semantic_fingerprint"]["value"]
    add("Q1", "frozen G1 semantic fingerprint unchanged", fp == c.G1_FINGERPRINT, fp[:16])
    cmp = c.protected_comparison()
    add(
        "Q2",
        "G1 and G2 artefacts, v1 taxonomy, G2 configs, manifests and bundles unchanged (SHA-256 before/after)",
        not cmp["changed"] and not cmp["removed"],
        f"{cmp['files_checked']} protected files, {len(cmp['changed'])} changed, {len(cmp['removed'])} removed",
    )
    tax1 = json.loads((c.V1_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    add(
        "Q3",
        "G2 taxonomy v1 hash unchanged",
        tax1["taxonomy_sha256"] == c.V1_SHA256
        and c.sha256_lf_file(c.V1_DIR / "shared_taxonomy.json") == c.V1_SHA256,
        c.V1_SHA256[:12],
    )
    add(
        "Q4",
        "G2 provisional reference, predictions and pilot manifest unchanged (reference SHA-256 equals the frozen value; all G2 files digested in Q2)",
        c.sha256_lf_file(c.G2_PILOT / "reference/blinded_reference_annotations.jsonl")
        == c.G2_REFERENCE_SHA256,
        c.G2_REFERENCE_SHA256[:12],
    )
    bundle_sha = c.sha256_bytes(
        (c.ROOT / "data/reports/m1_1_c064_G2_SHARED_TAXONOMY_PILOT_BUNDLE.zip").read_bytes()
    )
    add(
        "Q5",
        "G2 review bundle SHA-256 equals the expected value",
        bundle_sha == c.G2_BUNDLE_SHA256,
        bundle_sha[:12],
    )
    srcs = {p.name: p.read_text(encoding="utf-8") for p in G3_SRC.glob("*.py")}
    reserved = re.compile(
        r"events_(validation|test)|slam_train_outcomes|\.dev\.key|\.test\.key|outcomes/"
    )
    add(
        "Q6",
        "no reserved validation/test outcome path is referenced by G3 code",
        not any(reserved.search(t) for n, t in srcs.items() if n != "audit.py"),
        "scanned G3 sources",
    )
    inputs: list[dict[str, Any]] = []
    for d in (rn.VAL / "runs").glob("*/input.jsonl"):
        inputs += c.jl_read(d)
    ref_inputs: list[dict[str, Any]] = []
    for d in (c.OUT / "blind").glob("*/*/input.jsonl"):
        ref_inputs += c.jl_read(d)
    allowed = {"item_id", "prompt_language", "original_prompt"}
    add(
        "Q7",
        "classifier and reference-annotator inputs contain only item_id, prompt_language, original_prompt (no target reference, translation, outcome, student, dataset or split field)",
        all(set(r) == allowed for r in inputs + ref_inputs),
        f"{len(inputs)} classifier + {len(ref_inputs)} annotator input records",
    )
    first_dispatch = _first(log, lambda s: s.startswith("dispatch_pass"))
    first_ingest = _first(log, lambda s: s.startswith("ingest_run"))
    for q, text, step in (
        ("Q8", "final taxonomy v2 frozen before any G3 classification", "freeze_taxonomy_v2"),
        (
            "Q9",
            "classification protocol v2 / schema frozen before any G3 classification",
            "freeze_classifier_protocol_v2",
        ),
        (
            "Q10",
            "acceptance criteria frozen before any G3 classification",
            "freeze_acceptance_criteria",
        ),
        (
            "Q11",
            "targeted and fresh validation manifests frozen before any G3 classification",
            "freeze_fresh_sample",
        ),
        (
            "Q12",
            "diagnostic expectations v2 frozen before any G3 classification",
            "freeze_diagnostic_expectations_v2",
        ),
    ):
        add(
            q,
            text,
            step in steps and first_dispatch is not None and steps[step] <= first_dispatch,
            f"{step}={steps.get(step)} first_dispatch={first_dispatch}",
        )
    add(
        "Q11b",
        "targeted manifest frozen before any G3 classification",
        "freeze_targeted_manifest" in steps
        and first_dispatch is not None
        and steps["freeze_targeted_manifest"] <= first_dispatch,
        steps.get("freeze_targeted_manifest", ""),
    )
    add(
        "Q13",
        "fresh blinded reference frozen before any Haiku output was ingested or inspected",
        "freeze_fresh_reference" in steps
        and first_ingest is not None
        and steps["freeze_fresh_reference"] <= first_ingest,
        f"reference={steps.get('freeze_fresh_reference')} first_ingest={first_ingest}",
    )
    add(
        "Q14",
        "A1 blinded re-annotation frozen before the adjudication ledger",
        "freeze_a1_blind_v1" in steps
        and steps["freeze_a1_blind_v1"] <= steps.get("freeze_adjudicated_reference", "9"),
        f"a1={steps.get('freeze_a1_blind_v1')} adjudication={steps.get('freeze_adjudicated_reference')}",
    )
    # fresh sample independence
    v1, v2 = t2.load_v1(), t2.load_frozen()
    ex_keys, ex_texts, _ = sm.exclusion_sets(sm.taxonomy_example_strings(v1, v2))
    fresh = c.jl_read(c.OUT / "fresh/fresh_prompts.restricted.jsonl")
    tgt_keys = {
        r["prompt_key"]
        for r in csv.DictReader(
            (c.OUT / "targeted/targeted_sample_manifest.csv").open(encoding="utf-8")
        )
    }
    bad = [
        u["fresh_id"]
        for u in fresh
        if u["prompt_key"] in ex_keys
        or u["prompt_key"] in tgt_keys
        or sm.norm_text(u["original_prompt"]) in ex_texts
    ]
    add(
        "Q15",
        "fresh sample disjoint from G2 pilot, targeted, diagnostic and taxonomy-example prompts",
        not bad and len(fresh) == 60,
        f"{len(fresh)} fresh prompts, {len(bad)} overlaps",
    )
    meta = json.loads((c.OUT / "fresh/fresh_sample_meta.json").read_text(encoding="utf-8"))
    add(
        "Q16",
        "fresh sample drawn from the frozen training-student prompt inventory only, with a recorded seed and no outcome",
        meta["sampling_seed"] == sm.SEED and meta["uses_student_outcomes"] is False,
        meta["sampling_seed"],
    )
    plans = {
        p.name: json.loads(p.read_text(encoding="utf-8")) for p in rn.VAL.glob("plan_pass*.json")
    }
    if len(plans) == 2:
        ids = [{oid for r in pl for oid in r["item_map"]} for pl in plans.values()]
        runs = [{r["run_id"] for r in pl} for pl in plans.values()]
        instr = [{(r["language"], r["instructions_sha256"]) for r in pl} for pl in plans.values()]
        add(
            "Q17",
            "the two passes share no opaque item ids or run ids and use byte-identical instructions",
            not ids[0] & ids[1] and not runs[0] & runs[1] and instr[0] == instr[1],
            "opaque ids disjoint; instruction hashes equal per language",
        )
    else:
        add("Q17", "two prepared passes", False, f"{len(plans)} plans")
    no_cache = not any(
        re.search(r"ClassificationCache|\.put\(|\.get\(identity", t)
        for n, t in srcs.items()
        if n not in ("audit.py", "scale.py")
    )
    prod = [
        p
        for p in c.ROOT.glob("data/**/*")
        if p.is_dir()
        and re.search(r"(production_cache|label_cache)", p.name)
        and "c064_g3" in str(p)
    ]
    add(
        "Q18",
        "no cache read/write by G3 validation code; no production-cache directory created",
        no_cache and not prod,
        "AST/regex scan; no production_cache under m1_1_c064_g3",
    )
    ledger = rn.load_ledger()
    add(
        "Q19",
        "actual model execution recorded for every run (requested and self-reported observable model)",
        bool(ledger)
        and all(r.get("observable_model") and r.get("requested_model") for r in ledger),
        f"{len(ledger)} runs",
    )
    add(
        "Q20",
        "Haiku output budget respected (<=216 planned, <=12 retry outputs, <=228 total)",
        rn.outputs_used() <= 228
        and rn.retries_used() <= 12
        and rn.outputs_used() - rn.retries_used() <= 216,
        f"{rn.outputs_used()} outputs, {rn.retries_used()} retry outputs",
    )
    add(
        "Q21",
        "no paid API expenditure (ledger incremental cost is zero)",
        all(r.get("incremental_api_cost_usd") == 0.0 for r in ledger),
        "ledger incremental_api_cost_usd == 0",
    )
    add(
        "Q22",
        "no network or LLM-SDK import in G3 runtime code",
        all(
            not (_imports(p) & NET) for p in G3_SRC.glob("*.py") if p.name != "reproduce_offline.py"
        ),
        "AST import scan",
    )
    add(
        "Q23",
        "no predictive model training or ML library import in G3 code",
        all(not (_imports(p) & ML) for p in G3_SRC.glob("*.py")),
        "AST import scan",
    )
    units = rn.load_units()
    add(
        "Q24",
        "no full-corpus classification (only 84 real prompts + 24 diagnostic prompts were sent)",
        len(units) == 108 and len({u["unit_id"] for u in units}) == 108,
        f"{len(units)} units",
    )
    disp = list(
        csv.DictReader(
            (c.OUT / "adjudication/disputed_label_resolutions.csv").open(encoding="utf-8")
        )
    )
    add(
        "Q25",
        "every one of the 18 G2 disputed-label records has an adjudication record",
        len(disp) == 18 and all(r["adjudicated_reference"] and r["root_cause"] for r in disp),
        f"{len(disp)} records",
    )
    adj = c.jl_read(c.OUT / "adjudication/adjudicated_reference.jsonl")
    add(
        "Q26",
        "all 40 G2 reference prompts have an adjudicated record",
        len(adj) == 40,
        f"{len(adj)} records",
    )
    mig = list(csv.DictReader((c.V2_DIR / "taxonomy_migration.csv").open(encoding="utf-8")))
    changed = [r for r in mig if r["change_types"] != "none"]
    add(
        "Q27",
        "every taxonomy change is traceable: migration row, change types, effect and adjudication evidence",
        len(mig) == 38
        and all(
            r["adjudication_evidence"] and r["effect_on_qualifying_set_vs_v1"] for r in changed
        ),
        f"{len(changed)} changed subjects of {len(mig)}",
    )
    tm = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    add(
        "Q28",
        "taxonomy v2 files match the frozen manifest hashes",
        all(c.sha256_lf_file(c.V2_DIR / n) == s for n, s in tm["files_sha256"].items())
        and tm["taxonomy_sha256"] == c.sha256_lf_file(c.V2_DIR / "shared_taxonomy.json"),
        f"{len(tm['files_sha256'])} files",
    )
    cfg = json.loads((c.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    add(
        "Q29",
        "protocol records the frozen taxonomy hash and the output schema hash is the G2 schema hash",
        cfg["taxonomy"]["sha256"] == tm["taxonomy_sha256"]
        and c.sha256_lf_file(c.CONFIG / "output_schema.json")
        == c.sha256_lf_file(c.G2_CONFIG / "output_schema.json"),
        "",
    )
    crit_ok = "freeze_acceptance_criteria" in steps
    frozen_sha = next(
        (
            e.get("acceptance_criteria_sha256")
            for e in log
            if e["step"] == "freeze_acceptance_criteria"
        ),
        None,
    )
    add(
        "Q30",
        "acceptance-criteria file unchanged since it was frozen",
        crit_ok and frozen_sha == c.sha256_lf_file(c.CONFIG / "acceptance_criteria.json"),
        str(frozen_sha)[:12],
    )
    return out
