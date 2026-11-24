"""G3 validation orchestration: opaque run directories, ingestion with strict+canonical validation, retries, ledger.

Three experiments are run with the same frozen taxonomy v2, protocol v2 and schema: ``targeted`` (<=24 G2 prompts),
``fresh`` (60 new prompts) and ``diagnostic`` (24 G2 diagnostic prompts), two independent passes each. A run is one
worker invocation over a language- and kind-homogeneous batch; its directory holds only ``instructions.md`` and
``input.jsonl`` (opaque ids, language, prompt). Validation passes never read or write any cache.
"""

import csv
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import subjects as sj2
from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import classifier as clf
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import protocol as pr

SEED = "c064-g3-validation-v1"
VAL = c.OUT / "validation"
KINDS = ("targeted", "fresh", "diagnostic")
EXECUTION_MECHANISM = "native Claude Code Agent tool (subscription), foreground"
REQUESTED_MODEL = "haiku (native Agent tool, model=haiku)"
_ = sj2  # keep import explicit for type checkers


def load_units() -> list[dict[str, Any]]:
    """All classification units: targeted (G2 prompts), fresh (new prompts) and the 24 diagnostic prompts."""
    units: list[dict[str, Any]] = []
    g2 = {u["pilot_id"]: u for u in c.jl_read(c.G2_PILOT / "sample/pilot_prompts.restricted.jsonl")}
    with (c.OUT / "targeted/targeted_sample_manifest.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            u = g2[r["pilot_id"]]
            units.append(
                {
                    "unit_id": f"tgt:{u['pilot_id']}",
                    "kind": "targeted",
                    "dataset": u["dataset"],
                    "prompt_key": u["prompt_key"],
                    "source_id": u["pilot_id"],
                    "language": u["prompt_language"],
                    "original_prompt": u["original_prompt"],
                }
            )
    for u in c.jl_read(c.OUT / "fresh/fresh_prompts.restricted.jsonl"):
        units.append(
            {
                "unit_id": f"fresh:{u['fresh_id']}",
                "kind": "fresh",
                "dataset": u["dataset"],
                "prompt_key": u["prompt_key"],
                "source_id": u["fresh_id"],
                "language": u["prompt_language"],
                "original_prompt": u["original_prompt"],
            }
        )
    for u in c.jl_read(c.G2_PILOT / "diagnostics/diagnostic_suite.jsonl"):
        units.append(
            {
                "unit_id": f"diag:{u['diagnostic_id']}",
                "kind": "diagnostic",
                "dataset": "diagnostic",
                "prompt_key": None,
                "source_id": u["diagnostic_id"],
                "language": u["prompt_language"],
                "original_prompt": u["original_prompt"],
            }
        )
    return units


def instructions_text(language: str, tax: dict[str, Any]) -> str:
    prompt = (c.CONFIG / "source_only_prompt.txt").read_text(encoding="utf-8")
    return (
        f"# Classification task\n\n{prompt}\n\n# Output schema (JSON Schema, informative)\n\n"
        f"```json\n{pr.schema_text()}```\n\n{tx.render_language_view(tax, language)}\n"
    )


def batches_for_pass(units: list[dict[str, Any]], pass_no: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for kind in KINDS:
        for lang in ("es", "en"):
            pool = sorted(
                (u for u in units if u["kind"] == kind and u["language"] == lang),
                key=lambda u: c.h(SEED, f"pass{pass_no}", u["unit_id"]),
            )
            if not pool:
                continue
            n_batches = max(1, -(-len(pool) // clf.BATCH_SIZE))
            size = -(-len(pool) // n_batches)
            for i in range(n_batches):
                chunk = pool[i * size : (i + 1) * size]
                out.append({"kind": kind, "language": lang, "units": [u["unit_id"] for u in chunk]})
    return out


def _opaque(pass_no: int, attempt: str, unit_id: str) -> str:
    return "x" + c.h(SEED, f"pass{pass_no}", attempt, unit_id)[:10]


def planned_outputs(units: list[dict[str, Any]]) -> int:
    return 2 * len(units)


def prepare_pass(pass_no: int, tax: dict[str, Any], *, force: bool = False) -> list[dict[str, Any]]:
    plan_path = VAL / f"plan_pass{pass_no}.json"
    if plan_path.exists() and not force:
        raise FileExistsError(f"{plan_path} exists; the pass is already prepared")
    units = {u["unit_id"]: u for u in load_units()}
    plan = []
    for b in batches_for_pass(list(units.values()), pass_no):
        run_id = "run-" + c.h(SEED, f"pass{pass_no}", "|".join(b["units"]))[:12]
        d = VAL / "runs" / run_id
        ids = {_opaque(pass_no, "a0", u): u for u in b["units"]}
        lines = []
        for oid, uid in ids.items():
            u = units[uid]
            item = pr.worker_item(oid, u["language"], u["original_prompt"])
            pr.assert_clean_input(item)
            lines.append(json.dumps(item, ensure_ascii=False) + "\n")
        instr = instructions_text(b["language"], tax)
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": 0,
                "kind": b["kind"],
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
    run_id: str, tax: dict[str, Any], *, observable_model: str, usage: dict[str, Any]
) -> dict[str, Any]:
    """Validate a worker output file (strict and canonical) and store raw + validated results. Once per run."""
    plan = _load_plans()[run_id]
    ledger = load_ledger()
    if any(r["run_id"] == run_id for r in ledger):
        raise FileExistsError(f"{run_id} is already ingested")
    units = {u["unit_id"]: u for u in load_units()}
    tax_sha = tx.taxonomy_sha256(tax)
    all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(tax))
    allowed = tx.subject_ids_for(tax, plan["language"])
    out_path = VAL / "runs" / run_id / "output.jsonl"
    raw_lines = out_path.read_text(encoding="utf-8").splitlines() if out_path.exists() else []
    by_item: dict[str, tuple[Any, str]] = {}
    unparsable: list[dict[str, Any]] = []
    duplicates = 0
    for ln in raw_lines:
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError as e:
            unparsable.append({"raw": ln[:2000], "error": str(e)})
            continue
        iid = obj.get("item_id") if isinstance(obj, dict) else None
        if iid in by_item:
            duplicates += 1
            continue
        by_item[str(iid)] = (obj, ln)
    results: list[dict[str, Any]] = []
    for oid, uid in plan["item_map"].items():
        u = units[uid]
        item = pr.worker_item(oid, u["language"], u["original_prompt"])
        entry = {
            "unit_id": uid,
            "kind": u["kind"],
            "dataset": u["dataset"],
            "prompt_key": u["prompt_key"],
            "source_id": u["source_id"],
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
            taxonomy_version=tax["taxonomy_version"],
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
        "kind": plan["kind"],
        "language": plan["language"],
        "batch_size": plan["batch_size"],
        "outputs_expected": len(plan["item_map"]),
        "outputs_valid": sum(1 for r in results if r["valid"]),
        "outputs_strict_valid": sum(1 for r in results if r["strict_valid"]),
        "unparsable_lines": len(unparsable),
        "duplicate_lines": duplicates,
        "requested_model": REQUESTED_MODEL,
        "observable_model": observable_model,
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
    """Per unit: the valid (canonical) result, initial attempt first, else retry; otherwise the last failed attempt."""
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


def plan_retries(pass_no: int, tax: dict[str, Any]) -> list[dict[str, Any]]:
    """Retry only technical failures that remain failures after canonicalization; honour the 12/228 budgets."""
    failed = [u for u, r in final_results(pass_no).items() if not r["valid"]]
    if not failed:
        return []
    if (
        retries_used() + len(failed) > clf.RETRY_BUDGET
        or outputs_used() + len(failed) > clf.TOTAL_BUDGET
    ):
        raise RuntimeError(
            f"retry budget exceeded: {len(failed)} retries requested, {retries_used()} used of "
            f"{clf.RETRY_BUDGET}; {outputs_used()} outputs used of {clf.TOTAL_BUDGET}. Report incomplete results."
        )
    units = {u["unit_id"]: u for u in load_units()}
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
        instr = instructions_text(lang, tax)
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": n_prev + 1,
                "kind": "retry",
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
    """Final per-unit rows of a pass in canonical order (never invents a valid empty set)."""
    final = final_results(pass_no)
    rows = []
    keys = (
        "unit_id", "kind", "dataset", "prompt_key", "source_id", "language", "pass", "outcome",
        "valid", "strict_valid", "strict_kind", "canonicalized", "attempt", "record", "errors",
    )  # fmt: skip
    for u in sorted(load_units(), key=lambda x: x["unit_id"]):
        r = final.get(u["unit_id"])
        if r is None:
            rows.append(
                {
                    "unit_id": u["unit_id"], "kind": u["kind"], "dataset": u["dataset"],
                    "prompt_key": u["prompt_key"], "source_id": u["source_id"], "language": u["language"],
                    "pass": pass_no, "outcome": "execution_failure", "valid": False, "strict_valid": False,
                    "strict_kind": "execution_failure", "canonicalized": False, "attempt": None, "record": None, "errors": ["not executed"],
                }
            )  # fmt: skip
        else:
            rows.append({k: r[k] for k in keys})
    return rows


def _unused(_: Path) -> None:
    return None
