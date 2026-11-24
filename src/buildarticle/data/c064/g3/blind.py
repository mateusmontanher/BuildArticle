"""Blinded AI-assisted annotation rounds (G3.1 re-annotation of the 40 G2 reference prompts; G3.3 fresh reference).

The annotator receives ``{item_id (opaque), prompt_language, original_prompt}`` and the frozen language-specific
taxonomy view only: no Haiku prediction, no earlier reference, no translation, no outcome, no dataset or key.
The result is a provisional AI-assisted annotation, never human gold.
"""

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import reference as ref2
from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import protocol as pr

EXTRA_SUBJECT_KEYS = {"certainty", "note"}
EXTRA_RECORD_KEYS = {"uncertainties"}
INSTRUCTIONS = ref2.REF_INSTRUCTIONS
TASK = ref2.TASK


def _opaque(round_name: str, unit_id: str) -> str:
    return "r" + c.h("g3-blind", round_name, unit_id)[:10]


def prepare(
    round_name: str, units: list[dict[str, Any]], tax: dict[str, Any], *, force: bool = False
) -> list[dict[str, Any]]:
    """Create one run directory per language for the round. Units: {unit_id, language, original_prompt}."""
    base = c.OUT / "blind" / round_name
    plan_path = base / "plan.json"
    if plan_path.exists() and not force:
        raise FileExistsError(f"round {round_name} already prepared")
    plan = []
    for lang in ("es", "en"):
        us = sorted(
            (u for u in units if u["language"] == lang),
            key=lambda u: c.h("g3-order", round_name, u["unit_id"]),
        )
        if not us:
            continue
        run_id = "ref-" + c.h("g3-run", round_name, lang)[:10]
        d = base / run_id
        ids = {_opaque(round_name, u["unit_id"]): u["unit_id"] for u in us}
        lines = []
        for oid, uid in ids.items():
            u = next(x for x in us if x["unit_id"] == uid)
            item = pr.worker_item(oid, lang, u["original_prompt"])
            pr.assert_clean_input(item)
            lines.append(json.dumps(item, ensure_ascii=False) + "\n")
        instr = INSTRUCTIONS + tx.render_language_view(tax, lang) + "\n"
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan.append(
            {
                "run_id": run_id,
                "language": lang,
                "item_map": ids,
                "n": len(ids),
                "taxonomy_version": tax["taxonomy_version"],
                "instructions_sha256": c.sha256_text(instr),
                "input_sha256": c.sha256_text("".join(lines)),
            }
        )
    c.write_text(plan_path, json.dumps(plan, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    return plan


def task_message(round_name: str, run_id: str) -> str:
    return TASK.format(d=str((c.OUT / "blind" / round_name / run_id).resolve()))


def ingest(
    round_name: str,
    units: dict[str, dict[str, Any]],
    tax: dict[str, Any],
    *,
    reviewer_identity: str,
    method: str,
    usage: dict[str, Any],
) -> dict[str, Any]:
    """Validate the annotations and write the frozen annotation file (refuses to overwrite)."""
    base = c.OUT / "blind" / round_name
    out_path = base / "annotations.jsonl"
    if out_path.exists():
        raise FileExistsError(f"round {round_name} already ingested and frozen")
    tax_sha = tx.taxonomy_sha256(tax)
    all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(tax))
    plan = json.loads((base / "plan.json").read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for run in plan:
        allowed = tx.subject_ids_for(tax, run["language"])
        raw_by_id: dict[str, dict[str, Any]] = {}
        for ln in (base / run["run_id"] / "output.jsonl").read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    obj = json.loads(ln)
                    raw_by_id.setdefault(obj.get("item_id"), obj)
                except json.JSONDecodeError:
                    continue
        for oid, uid in run["item_map"].items():
            u = units[uid]
            obj = raw_by_id.get(oid)
            meta: dict[str, dict[str, Any]] = {}
            uncertainties: list[str] = []
            clean: Any = None
            if isinstance(obj, dict):
                uncertainties = [str(x) for x in obj.get("uncertainties", []) if isinstance(x, str)]
                subs = []
                for s in obj.get("subjects", []) if isinstance(obj.get("subjects"), list) else []:
                    if isinstance(s, dict):
                        meta.setdefault(
                            str(s.get("subject_id")),
                            {"certainty": s.get("certainty"), "note": s.get("note")},
                        )
                        subs.append({k: v for k, v in s.items() if k not in EXTRA_SUBJECT_KEYS})
                    else:
                        subs.append(s)
                clean = {k: v for k, v in obj.items() if k not in EXTRA_RECORD_KEYS}
                clean["subjects"] = subs
            v = pr.validate_item(
                clean,
                pr.worker_item(oid, run["language"], u["original_prompt"]),
                allowed,
                all_ids,
                taxonomy_version=tax["taxonomy_version"],
                taxonomy_sha256=tax_sha,
            )
            cands = []
            if v.ok and v.record:
                for s in v.record["subjects"]:
                    m = meta.get(s["subject_id"], {})
                    cands.append(
                        {
                            "subject_id": s["subject_id"],
                            "certainty": m.get("certainty")
                            if m.get("certainty") in ("confident", "uncertain")
                            else "uncertain",
                            "supporting_evidence": s["evidence"],
                            "note": m.get("note"),
                        }
                    )
            rows.append(
                {
                    "unit_id": uid,
                    "prompt_key": u.get("prompt_key"),
                    "language": run["language"],
                    "valid": v.ok,
                    "errors": list(v.errors),
                    "status": v.record["status"] if v.ok and v.record else None,
                    "reference_subjects": cands,
                    "uncertainties": uncertainties,
                    "reviewer_identity": reviewer_identity,
                    "review_method": method,
                }
            )
    rows.sort(key=lambda r: r["unit_id"])
    text = c.jl_text(rows)
    c.write_text(out_path, text)
    meta_out = {
        "round": round_name,
        "taxonomy_version": tax["taxonomy_version"],
        "taxonomy_sha256": tax_sha,
        "reviewer_identity": reviewer_identity,
        "review_method": method,
        "usage": usage,
        "annotations": len(rows),
        "valid": sum(r["valid"] for r in rows),
        "annotations_sha256": c.sha256_text(text),
    }
    c.write_json(base / "annotations_meta.json", meta_out)
    return meta_out


def load(round_name: str) -> dict[str, dict[str, Any]]:
    p: Path = c.OUT / "blind" / round_name / "annotations.jsonl"
    return {r["unit_id"]: r for r in c.jl_read(p)}
