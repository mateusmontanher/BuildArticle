"""Pilot orchestration: opaque run directories, ingestion with deterministic validation, retries and ledger.

A *run* is one worker invocation over a language-homogeneous batch. Its directory holds only
``instructions.md`` (prompt + schema + the language view of the frozen taxonomy) and ``input.jsonl``
(opaque item ids, ``prompt_language``, ``original_prompt``). The worker never sees the pass number, the dataset,
prompt keys, references, outcomes or any other run's output. Pilot passes never read or write the cache.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import protocol as pr
from buildarticle.data.c064.g2 import subjects as sj
from buildarticle.data.c064.g2 import taxonomy as tx

ROOT = Path(__file__).resolve().parents[5]
OUT = ROOT / "data/processed/m1_1_c064_g2"
PILOT = OUT / "pilot"
CONFIG = ROOT / "configs/c064/g2"
SEED = "c064-g2-pilot-v1"
BATCH_SIZE = 25
PLANNED_OUTPUTS = 248
RETRY_BUDGET = 12
TOTAL_BUDGET = 260
REQUESTED_MODEL = "haiku (native Agent tool, model=haiku)"

TASK_TEMPLATE = (
    "Read {d}/instructions.md and follow it exactly. Your only input is {d}/input.jsonl. Write your complete "
    "answer, one JSON object per input line, to {d}/output.jsonl in a single Write call. Do not open, search or "
    "modify any other file and do not run code. Reply with only: the output path, the number of lines written "
    "and the exact model name/ID you are running as, if you know it."
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def load_units() -> list[dict[str, Any]]:
    """All classification units: 100 real prompts (restricted text) + 24 diagnostic prompts."""
    units: list[dict[str, Any]] = []
    for line in (
        (PILOT / "sample/pilot_prompts.restricted.jsonl").read_text(encoding="utf-8").splitlines()
    ):
        r = json.loads(line)
        units.append(
            {
                "unit_id": r["pilot_id"],
                "kind": "real",
                "dataset": r["dataset"],
                "prompt_key": r["prompt_key"],
                "language": r["prompt_language"],
                "original_prompt": r["original_prompt"],
            }
        )
    for line in (
        (PILOT / "diagnostics/diagnostic_suite.jsonl").read_text(encoding="utf-8").splitlines()
    ):
        r = json.loads(line)
        units.append(
            {
                "unit_id": r["diagnostic_id"],
                "kind": "diagnostic",
                "dataset": "diagnostic",
                "prompt_key": None,
                "language": r["prompt_language"],
                "original_prompt": r["original_prompt"],
            }
        )
    return units


def instructions_text(language: str, tax: dict[str, Any] | None = None) -> str:
    tax = tax or tx.load_frozen()
    prompt = (CONFIG / "source_only_prompt.txt").read_text(encoding="utf-8")
    schema = pr.schema_text()
    return (
        f"# Classification task\n\n{prompt}\n\n# Output schema (JSON Schema, informative)\n\n```json\n{schema}```\n\n"
        f"{tx.render_language_view(tax, language)}\n"
    )


def batches_for_pass(units: list[dict[str, Any]], pass_no: int) -> list[dict[str, Any]]:
    """Language- and kind-homogeneous batches; membership/order differ between passes (hash-ordered by pass)."""
    out: list[dict[str, Any]] = []
    for kind in ("real", "diagnostic"):
        for lang in ("es", "en"):
            pool = sorted(
                (u for u in units if u["kind"] == kind and u["language"] == lang),
                key=lambda u: _h(SEED, f"pass{pass_no}", u["unit_id"]),
            )
            n_batches = max(1, -(-len(pool) // BATCH_SIZE))
            size = -(-len(pool) // n_batches)
            for i in range(n_batches):
                chunk = pool[i * size : (i + 1) * size]
                out.append({"kind": kind, "language": lang, "units": [u["unit_id"] for u in chunk]})
    return out


def _opaque(pass_no: int, attempt: str, unit_id: str) -> str:
    return "x" + _h(SEED, f"pass{pass_no}", attempt, unit_id)[:10]


def prepare_pass(pass_no: int, *, force: bool = False) -> list[dict[str, Any]]:
    """Create the run directories of a pass (idempotent refusal if already prepared)."""
    plan_path = PILOT / f"plan_pass{pass_no}.json"
    if plan_path.exists() and not force:
        raise FileExistsError(f"{plan_path} exists; the pass is already prepared")
    units = {u["unit_id"]: u for u in load_units()}
    tax = tx.load_frozen()
    plan = []
    for b in batches_for_pass(list(units.values()), pass_no):
        run_id = "run-" + _h(SEED, f"pass{pass_no}", "|".join(b["units"]))[:12]
        d = PILOT / "runs" / run_id
        d.mkdir(parents=True, exist_ok=True)
        ids = {_opaque(pass_no, "a0", u): u for u in b["units"]}
        lines = []
        for oid, uid in ids.items():
            u = units[uid]
            item = pr.worker_item(oid, u["language"], u["original_prompt"])
            pr.assert_clean_input(item)
            lines.append(json.dumps(item, ensure_ascii=False) + "\n")
        instr = instructions_text(b["language"], tax)
        (d / "instructions.md").write_text(instr, encoding="utf-8", newline="\n")
        (d / "input.jsonl").write_text("".join(lines), encoding="utf-8", newline="\n")
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": 0,
                "kind": b["kind"],
                "language": b["language"],
                "batch_size": len(b["units"]),
                "item_map": ids,
                "instructions_sha256": sha256_text(instr),
                "input_sha256": sha256_text("".join(lines)),
            }
        )
    plan_path.write_text(
        json.dumps(plan, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return plan


def task_message(run_id: str) -> str:
    return TASK_TEMPLATE.format(d=str((PILOT / "runs" / run_id).resolve()))


def _load_plans() -> dict[str, dict[str, Any]]:
    plans: dict[str, dict[str, Any]] = {}
    for p in sorted(PILOT.glob("plan_pass*.json")) + sorted(PILOT.glob("plan_retry_pass*.json")):
        for r in json.loads(p.read_text(encoding="utf-8")):
            plans[r["run_id"]] = r
    return plans


def _ledger_path() -> Path:
    return PILOT / "ledger.json"


def load_ledger() -> list[dict[str, Any]]:
    p = _ledger_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _save_ledger(rows: list[dict[str, Any]]) -> None:
    _ledger_path().write_text(
        json.dumps(rows, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def ingest(run_id: str, *, observable_model: str, usage: dict[str, Any]) -> dict[str, Any]:
    """Validate a worker's output file and store raw + validated results. A run is ingested at most once."""
    plans = _load_plans()
    plan = plans[run_id]
    ledger = load_ledger()
    if any(r["run_id"] == run_id for r in ledger):
        raise FileExistsError(f"{run_id} is already ingested")
    units = {u["unit_id"]: u for u in load_units()}
    tax = tx.load_frozen()
    tax_sha = tx.taxonomy_sha256(tax)
    all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(tax))
    allowed = tx.subject_ids_for(tax, plan["language"])
    out_path = PILOT / "runs" / run_id / "output.jsonl"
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
                    "errors": ["no output line for this item"],
                    "record": None,
                    "raw": None,
                }
            )
            continue
        obj, raw = by_item[oid]
        v = pr.validate_item(
            obj, item, allowed, all_ids, taxonomy_version=sj.VERSION, taxonomy_sha256=tax_sha
        )
        results.append(
            {
                **entry,
                "outcome": v.record["status"] if v.ok and v.record else v.kind,
                "valid": v.ok,
                "errors": list(v.errors),
                "record": v.record,
                "raw": None if v.ok else raw,
            }
        )
    store = PILOT / ("results_retry.jsonl" if plan["attempt"] else "results_initial.jsonl")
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
        "unparsable_lines": len(unparsable),
        "duplicate_lines": duplicates,
        "requested_model": REQUESTED_MODEL,
        "observable_model": observable_model,
        "execution_mechanism": "native Claude Code Agent tool (subscription), foreground",
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "tool_uses": usage.get("tool_uses"),
        "wall_clock_ms": usage.get("duration_ms"),
        "incremental_api_cost_usd": 0.0,
        "instructions_sha256": plan["instructions_sha256"],
        "input_sha256": plan["input_sha256"],
        "output_sha256": sha256_text("\n".join(raw_lines)),
    }
    ledger.append(row)
    _save_ledger(ledger)
    return row


def _results(attempt_file: str) -> list[dict[str, Any]]:
    p = PILOT / attempt_file
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def final_results(pass_no: int) -> dict[str, dict[str, Any]]:
    """Per unit: the valid result (initial first, else retry); otherwise the last failed attempt."""
    final: dict[str, dict[str, Any]] = {}
    for r in [*_results("results_initial.jsonl"), *_results("results_retry.jsonl")]:
        if r["pass"] != pass_no:
            continue
        cur = final.get(r["unit_id"])
        if cur is None or (not cur["valid"]):
            final[r["unit_id"]] = r
    return final


def retries_used() -> int:
    return sum(r["batch_size"] for r in load_ledger() if r["attempt"] > 0)


def outputs_used() -> int:
    return sum(r["batch_size"] for r in load_ledger())


def plan_retries(pass_no: int) -> list[dict[str, Any]]:
    """Retry only technical failures of this pass, honouring the 12-output retry and 260-output total budgets."""
    failed = [u for u, r in final_results(pass_no).items() if not r["valid"]]
    if not failed:
        return []
    if retries_used() + len(failed) > RETRY_BUDGET or outputs_used() + len(failed) > TOTAL_BUDGET:
        raise RuntimeError(
            f"retry budget exceeded: {len(failed)} retries requested, {retries_used()} used of {RETRY_BUDGET}; "
            f"{outputs_used()} outputs used of {TOTAL_BUDGET}. Report incomplete results."
        )
    units = {u["unit_id"]: u for u in load_units()}
    tax = tx.load_frozen()
    n_prev = len([p for p in PILOT.glob(f"plan_retry_pass{pass_no}_*.json")])
    plan = []
    for lang in ("es", "en"):
        ids = sorted(u for u in failed if units[u]["language"] == lang)
        if not ids:
            continue
        run_id = "run-" + _h(SEED, f"retry{pass_no}", str(n_prev), lang, "|".join(ids))[:12]
        d = PILOT / "runs" / run_id
        d.mkdir(parents=True, exist_ok=True)
        att = f"r{n_prev + 1}"
        item_map = {_opaque(pass_no, att, u): u for u in ids}
        lines = [
            json.dumps(pr.worker_item(o, lang, units[u]["original_prompt"]), ensure_ascii=False)
            + "\n"
            for o, u in item_map.items()
        ]
        instr = instructions_text(lang, tax)
        (d / "instructions.md").write_text(instr, encoding="utf-8", newline="\n")
        (d / "input.jsonl").write_text("".join(lines), encoding="utf-8", newline="\n")
        plan.append(
            {
                "run_id": run_id,
                "pass": pass_no,
                "attempt": n_prev + 1,
                "kind": "retry",
                "language": lang,
                "batch_size": len(ids),
                "item_map": item_map,
                "instructions_sha256": sha256_text(instr),
                "input_sha256": sha256_text("".join(lines)),
            }
        )
    (PILOT / f"plan_retry_pass{pass_no}_{n_prev + 1}.json").write_text(
        json.dumps(plan, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return plan


def assemble_pass(pass_no: int) -> list[dict[str, Any]]:
    """Final per-unit rows of a pass in canonical order (keeps failure statuses; never invents a valid empty set)."""
    final = final_results(pass_no)
    units = load_units()
    rows = []
    for u in sorted(units, key=lambda x: x["unit_id"]):
        r = final.get(u["unit_id"])
        if r is None:
            rows.append(
                {
                    "unit_id": u["unit_id"],
                    "kind": u["kind"],
                    "dataset": u["dataset"],
                    "prompt_key": u["prompt_key"],
                    "language": u["language"],
                    "pass": pass_no,
                    "outcome": "execution_failure",
                    "valid": False,
                    "attempt": None,
                    "record": None,
                    "errors": ["not executed"],
                }
            )
            continue
        rows.append(
            {
                k: r[k]
                for k in (
                    "unit_id",
                    "kind",
                    "dataset",
                    "prompt_key",
                    "language",
                    "pass",
                    "outcome",
                    "valid",
                    "attempt",
                    "record",
                    "errors",
                )
            }
        )
    return rows
