"""G3.1-FC validation orchestration: two independent passes over 20 prompts, opaque run directories, strict+canonical
ingestion, technical-failure retries under the 4/44 ceiling, and a ledger. No cache is read or written.

A run is one worker invocation over a language-homogeneous batch (es 14, en 6 per pass => 4 runs). The run directory
holds only ``instructions.md`` (frozen taxonomy view + frozen prompt + schema) and ``input.jsonl`` (opaque item id,
language, prompt). Each pass uses its own opaque ids and ordering and sees no earlier prediction.
"""

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import protocol as pr
from buildarticle.data.c064.g31 import classifier as clf
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import design
from buildarticle.data.c064.g31 import licensing as lic

SEED = "c064-g31-validation-v1"
VAL = c.OUT / "validation"
EXECUTION_MECHANISM = "native Claude Code Agent tool (subscription), model=haiku"
REQUESTED_MODEL = "haiku (native Agent tool, model=haiku)"
PASSES = (1, 2)


def instructions_text(language: str, taxonomy: dict[str, Any]) -> str:
    prompt = (c.CONFIG / "source_only_prompt.txt").read_text(encoding="utf-8")
    return (
        f"# Classification task\n\n{prompt}\n\n# Output schema (JSON Schema, informative)\n\n"
        f"```json\n{pr.schema_text()}```\n\n{tx.render_language_view(taxonomy, language)}\n"
    )


def _opaque(pass_no: int, attempt: str, unit_id: str) -> str:
    return "x" + c.h(SEED, f"pass{pass_no}", attempt, unit_id)[:10]


def _gate(units: list[dict[str, Any]]) -> None:
    for u in units:
        lic.assert_permitted(u["dataset"] if u["dataset"] != "author_fixture" else "author_fixture")
        if u["dataset"] == "staple":
            raise PermissionError("STAPLE text is not transmitted in G3.1-FC")


def batches_for_pass(units: list[dict[str, Any]], pass_no: int) -> list[dict[str, Any]]:
    out = []
    for lang in ("es", "en"):
        pool = sorted(
            (u for u in units if u["language"] == lang),
            key=lambda u: c.h(SEED, f"pass{pass_no}", u["unit_id"]),
        )
        n_batches = max(1, -(-len(pool) // clf.BATCH_SIZE)) if pool else 0
        if not pool:
            continue
        size = -(-len(pool) // n_batches)
        for i in range(n_batches):
            out.append(
                {"language": lang, "units": [u["unit_id"] for u in pool[i * size : (i + 1) * size]]}
            )
    return out


def prepare_pass(
    pass_no: int, taxonomy: dict[str, Any], *, force: bool = False
) -> list[dict[str, Any]]:
    plan_path = VAL / f"plan_pass{pass_no}.json"
    if plan_path.exists() and not force:
        raise FileExistsError(f"{plan_path} exists; the pass is already prepared")
    units = design.all_units()
    _gate(units)
    by_id = {u["unit_id"]: u for u in units}
    plan = []
    for b in batches_for_pass(units, pass_no):
        run_id = "run-" + c.h(SEED, f"pass{pass_no}", "|".join(b["units"]))[:12]
        d = VAL / "runs" / run_id
        ids = {_opaque(pass_no, "a0", u): u for u in b["units"]}
        lines = []
        for oid, uid in ids.items():
            item = pr.worker_item(oid, by_id[uid]["language"], by_id[uid]["original_prompt"])
            pr.assert_clean_input(item)
            lines.append(json.dumps(item, ensure_ascii=False) + "\n")
        instr = instructions_text(b["language"], taxonomy)
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": 0,
                "language": b["language"],
                "batch_size": len(b["units"]),
                "item_map": ids,
                "instructions_sha256": c.sha256_text(instr),
                "input_sha256": c.sha256_text("".join(lines)),
            }
        )
    c.write_text(plan_path, json.dumps(plan, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return plan


def task_message(run_id: str) -> str:
    return clf.TASK_TEMPLATE.format(d=str((VAL / "runs" / run_id).resolve()))


def _load_plans() -> dict[str, dict[str, Any]]:
    plans: dict[str, dict[str, Any]] = {}
    for p in sorted(VAL.glob("plan_pass*.json")) + sorted(VAL.glob("plan_retry_pass*.json")):
        for r in json.loads(p.read_text(encoding="utf-8")):
            plans[r["run_id"]] = r
    return plans


def load_ledger() -> list[dict[str, Any]]:
    p = VAL / "ledger.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _save_ledger(rows: list[dict[str, Any]]) -> None:
    c.write_text(
        VAL / "ledger.json", json.dumps(rows, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    )


def ingest(
    run_id: str, taxonomy: dict[str, Any], *, observable_model: str, usage: dict[str, Any]
) -> dict[str, Any]:
    """Validate a worker output file (strict and canonical) and store raw + validated results. Once per run."""
    plan = _load_plans()[run_id]
    ledger = load_ledger()
    if any(r["run_id"] == run_id for r in ledger):
        raise FileExistsError(f"{run_id} is already ingested")
    units = {u["unit_id"]: u for u in design.all_units()}
    tax_sha = tx.taxonomy_sha256(taxonomy)
    all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(taxonomy))
    allowed = tx.subject_ids_for(taxonomy, plan["language"])
    out_path = VAL / "runs" / run_id / "output.jsonl"
    raw_lines = out_path.read_text(encoding="utf-8").splitlines() if out_path.exists() else []
    by_item: dict[str, tuple[Any, str]] = {}
    duplicates = 0
    unparsable = 0
    for ln in raw_lines:
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError:
            unparsable += 1
            continue
        iid = obj.get("item_id") if isinstance(obj, dict) else None
        if iid in by_item:
            duplicates += 1
            continue
        by_item[str(iid)] = (obj, ln)
    results = []
    for oid, uid in plan["item_map"].items():
        u = units[uid]
        item = pr.worker_item(oid, u["language"], u["original_prompt"])
        entry = {
            "unit_id": uid,
            "source_type": u["source_type"],
            "dataset": u["dataset"],
            "language": u["language"],
            "pass": plan["pass"],
            "attempt": plan["attempt"],
            "run_id": run_id,
            "opaque_item_id": oid,
        }
        if oid not in by_item:
            results.append(
                {
                    **entry,
                    "outcome": "execution_failure",
                    "valid": False,
                    "strict_valid": False,
                    "strict_kind": "execution_failure",
                    "canonicalized": False,
                    "merged_subject_ids": [],
                    "errors": ["no output line for this item"],
                    "strict_errors": ["no output line for this item"],
                    "record": None,
                    "raw": None,
                }
            )
            continue
        obj, raw = by_item[oid]
        v = pr.validate_item(
            obj,
            item,
            allowed,
            all_ids,
            taxonomy_version=taxonomy["taxonomy_version"],
            taxonomy_sha256=tax_sha,
        )
        results.append(
            {
                **entry,
                "outcome": v.record["status"] if v.ok and v.record else v.kind,
                "valid": v.ok,
                "strict_valid": v.strict_ok,
                "strict_kind": v.strict_kind,
                "canonicalized": v.canonicalized,
                "merged_subject_ids": list(v.merged_subjects),
                "errors": list(v.errors),
                "strict_errors": list(v.strict_errors),
                "record": v.record,
                "raw": None if v.strict_ok else raw,
            }
        )
    store = VAL / ("results_retry.jsonl" if plan["attempt"] else "results_initial.jsonl")
    with store.open("a", encoding="utf-8", newline="\n") as fh:
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    row = {
        "run_id": run_id,
        "pass": plan["pass"],
        "attempt": plan["attempt"],
        "language": plan["language"],
        "batch_size": plan["batch_size"],
        "outputs_expected": len(plan["item_map"]),
        "outputs_valid": sum(1 for r in results if r["valid"]),
        "outputs_strict_valid": sum(1 for r in results if r["strict_valid"]),
        "unparsable_lines": unparsable,
        "duplicate_lines": duplicates,
        "requested_model": REQUESTED_MODEL,
        "observable_model": observable_model,
        "observable_model_is_self_declared": True,
        "execution_mechanism": EXECUTION_MECHANISM,
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "tool_uses": usage.get("tool_uses"),
        "wall_clock_ms": usage.get("duration_ms"),
        "incremental_api_cost_usd": 0.0,
        "instructions_sha256": plan["instructions_sha256"],
        "input_sha256": plan["input_sha256"],
        "output_sha256": c.sha256_text("\n".join(raw_lines)),
    }
    ledger.append(row)
    _save_ledger(ledger)
    return row


def _results(name: str) -> list[dict[str, Any]]:
    p = VAL / name
    return c.jl_read(p) if p.exists() else []


def final_results(pass_no: int) -> dict[str, dict[str, Any]]:
    final: dict[str, dict[str, Any]] = {}
    for r in [*_results("results_initial.jsonl"), *_results("results_retry.jsonl")]:
        if r["pass"] != pass_no:
            continue
        cur = final.get(r["unit_id"])
        if cur is None or not cur["valid"]:
            final[r["unit_id"]] = r
    return final


def retries_used() -> int:
    return sum(r["batch_size"] for r in load_ledger() if r["attempt"] > 0)


def outputs_used() -> int:
    return sum(r["batch_size"] for r in load_ledger())


def check_budget(
    additional: int, *, retry: bool, ledger: list[dict[str, Any]] | None = None
) -> None:
    """Raise if dispatching ``additional`` outputs would break the frozen 4-retry / 44-output ceilings."""
    led = load_ledger() if ledger is None else ledger
    used = sum(r["batch_size"] for r in led)
    retried = sum(r["batch_size"] for r in led if r["attempt"] > 0)
    if used + additional > clf.TOTAL_BUDGET or (retry and retried + additional > clf.RETRY_BUDGET):
        raise RuntimeError(
            f"budget exceeded: {additional} more outputs on top of {used} used / {retried} retries "
            f"(ceilings {clf.TOTAL_BUDGET} total, {clf.RETRY_BUDGET} retries)"
        )


def plan_retries(pass_no: int, taxonomy: dict[str, Any]) -> list[dict[str, Any]]:
    """Retry only technical failures that stay failures after canonicalization; honour the 4/44 ceilings."""
    failed = [u for u, r in final_results(pass_no).items() if not r["valid"]]
    if not failed:
        return []
    check_budget(len(failed), retry=True)
    units = {u["unit_id"]: u for u in design.all_units()}
    n_prev = len(list(VAL.glob(f"plan_retry_pass{pass_no}_*.json")))
    plan = []
    for lang in ("es", "en"):
        ids = sorted(u for u in failed if units[u]["language"] == lang)
        if not ids:
            continue
        run_id = "run-" + c.h(SEED, f"retry{pass_no}", str(n_prev), lang, "|".join(ids))[:12]
        d = VAL / "runs" / run_id
        att = f"r{n_prev + 1}"
        item_map = {_opaque(pass_no, att, u): u for u in ids}
        lines = [
            json.dumps(pr.worker_item(o, lang, units[u]["original_prompt"]), ensure_ascii=False)
            + "\n"
            for o, u in item_map.items()
        ]
        instr = instructions_text(lang, taxonomy)
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": n_prev + 1,
                "language": lang,
                "batch_size": len(ids),
                "item_map": item_map,
                "instructions_sha256": c.sha256_text(instr),
                "input_sha256": c.sha256_text("".join(lines)),
            }
        )
    c.write_text(
        VAL / f"plan_retry_pass{pass_no}_{n_prev + 1}.json",
        json.dumps(plan, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
    )
    return plan


def assemble_pass(pass_no: int) -> list[dict[str, Any]]:
    final = final_results(pass_no)
    rows = []
    for u in sorted(design.all_units(), key=lambda x: x["unit_id"]):
        r = final.get(u["unit_id"])
        if r is None:
            rows.append(
                {
                    "unit_id": u["unit_id"], "source_type": u["source_type"], "language": u["language"],
                    "pass": pass_no, "outcome": "execution_failure", "valid": False, "strict_valid": False,
                    "canonicalized": False, "attempt": None, "record": None, "errors": ["not executed"],
                }
            )  # fmt: skip
        else:
            keys = (
                "unit_id",
                "source_type",
                "language",
                "pass",
                "outcome",
                "valid",
                "strict_valid",
                "canonicalized",
                "attempt",
                "record",
                "errors",
            )
            rows.append({k: r[k] for k in keys})
    return rows


def run_dir(run_id: str) -> Path:
    return VAL / "runs" / run_id
