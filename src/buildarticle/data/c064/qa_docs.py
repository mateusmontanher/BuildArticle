"""Assemble the QA files, README_FIRST, report.md and the experiment manifest of the G0 bundle.

    python -m buildarticle.data.c064.qa_docs --root . --out data/processed/m1_1_c064 --tests-json tests.json
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import meta_docs, report_pt


def _w(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=Path("data/processed/m1_1_c064"))
    ap.add_argument("--tests-json", type=Path, required=True)
    ap.add_argument("--git-state", type=str, default="working tree with new c064 files")
    args = ap.parse_args()
    root = args.root.resolve()
    out = args.out if args.out.is_absolute() else (root / args.out).resolve()
    tests: dict[str, Any] = json.loads(args.tests_json.read_text(encoding="utf-8"))
    a5 = out / "audit/a5"
    verdict = json.loads((a5 / "a5_verdict.json").read_text(encoding="utf-8"))

    shutil.copyfile(a5 / "a5_independent_recomputation.csv", out / "audit/independent_recomputation.csv")
    resp = (
        "\n\n---\n\n## Supervisor responses (post-A5)\n\n"
        "* O1 stale summary: all tables and `slam_census_summary.json` were regenerated after the last code edit; "
        "the regenerated CSV tables are byte-identical to the ones A5 verified.\n"
        "* O2/O3: definitions of `unique_canonical_items` and `unique_content_keys` added to `slam/slam_quantity_report.md`; "
        "SLAM content keys 17,484 + STAPLE en_pt 5,000 = 22,484 (historical figure) reconciles exactly.\n"
        "* O4: tracked files modified by this run: `.gitignore` (ignore the review ZIP) and `pyproject.toml` (per-file E501 ignore for c064), "
        "both disclosed; no data, cache, taxonomy or split file was modified.\n"
        "* O5: `c06-queue.sqlite3`, `c062-ledger.sqlite3` and the STAPLE en_pt bank were added to the mutation watch list; "
        "`historical_files_mutated` stays false.\n"
        "* O6/O7/O8: reported as limitations (es_en mid-course histories; 2,097 identical-signature repeats kept; 636 English prompts shared by en>es and en>fr).\n"
        "* O9: the 'outcome values inspected = 0' figure is a by-design assertion (code path + unit test), now labelled as such in `longitudinal/split_integrity.json`.\n"
        "* Unresolved: `prompt_keys_with_more_than_one_reference` was not recomputed by A5 (term undefined in its brief); it is defined in "
        "`slam/prompt_deduplication_audit.csv` as prompt keys whose events carry more than one distinct reference word sequence.\n"
    )
    _w(out / "audit/discrepancies.md", (a5 / "a5_discrepancies.md").read_text(encoding="utf-8") + resp)
    _w(
        out / "audit/invariants_report.md",
        (a5 / "a5_invariants_report.md").read_text(encoding="utf-8")
        + "\n\n---\n\n## Supervisor invariants summary\n\n"
        "| Invariant | Status |\n|---|---|\n"
        "| No network / model / paid calls | PASS (0 calls; `reproduce_offline.py` blocks sockets) |\n"
        "| Historical files and caches unmodified | PASS (size+mtime_ns snapshots, 12 files; identity DB opened `mode=ro&immutable=1`) |\n"
        "| No outcome value stored or aggregated | PASS by design (train: 0/1 well-formedness; others: structural only) |\n"
        "| Existing taxonomy / splits unchanged | PASS (`split-v1.csv` hash recorded in `audit/input_checksums.json`) |\n"
        "| No synthetic prompts or translations | PASS |\n"
        "| Tracked files modified | `.gitignore`, `pyproject.toml` only (disclosed) |\n",
    )
    lines = [
        "# Test report (C0.6.4 / G0)",
        "",
        "Real results of the commands run on this tree (Windows, Python 3.12.10, `.venv`).",
        "",
        "| Check | Command | Result |",
        "|---|---|---|",
    ]
    for t in tests["checks"]:
        lines.append(f"| {t['name']} | `{t['command']}` | {t['result']} |")
    lines += [
        "",
        "Tests added by this gate: `tests/test_c064_census.py` (supervisor: direct vs reverse direction, unknown direction, "
        "missing prompt, provenance states, duplicate raw records, multi-token exercise, shared prompt, overlapping reasons, "
        "listening, invalid chronology, student split separation, outcome-value slots, exact vs partial compatibility, "
        "deterministic regeneration), `tests/test_c064_staple_audit.py` (agent A4: multiple accepted translations per question, "
        "duplicate release copies, blind prompts, weight ties, missing reference) and `tests/test_c064_independent.py` (agent A5).",
        "",
        f"Offline bundle reproduction and archive verification: see `bundle_verification.json` ({tests.get('bundle_note', 'pending')}).",
        "",
    ]
    _w(out / "audit/test_report.md", "\n".join(lines))
    qa = {
        "g0_status": tests["g0_status"],
        "verdict": verdict["verdict"],
        "a5_verdict_raw": verdict["verdict"],
        "metrics_checked": verdict["metrics_checked"],
        "metrics_agree": verdict["metrics_agree"],
        "metrics_disagree": verdict["metrics_disagree"],
        "cells_checked": verdict["cells_checked"],
        "cells_agree": verdict["cells_agree"],
        "cells_disagree": verdict["cells_disagree"],
        "groups_not_recomputed": verdict["groups_not_recomputed"],
        "unresolved": tests["unresolved"],
        "blockers": tests["blockers"],
        "tests_summary": tests["tests_summary"],
        "a5_summary": tests["a5_summary"],
        "limitations": verdict["limitations"],
        "supervisor_notes": "A5 notes O1-O9 addressed; see audit/discrepancies.md",
    }
    _w(out / "audit/final_qa_verdict.json", json.dumps(qa, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    _w(out / "code_reproduction_instructions.md", meta_docs.reproduction_instructions())
    _w(
        out / "experiment_manifest.json",
        json.dumps(meta_docs.experiment_manifest(root, out), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    report = report_pt.render(out, args.git_state)
    _w(out / "report.md", report)
    _w(
        out / "README_FIRST.md",
        "# README_FIRST - C0.6.4 / G0 (auditoria de direção e elegibilidade)\n\n"
        "Pacote de revisão do **G0**. G1 aguarda decisão do pesquisador; G2 e G3 não foram iniciados.\n\n"
        "1. Leia `report.md` (relatório final, PT-BR) e `analysis/decision_support.md`.\n"
        "2. Tabela mestre: `analysis/master_direction_comparison.csv`; rankings: `analysis/candidate_rankings.csv`.\n"
        "3. Evidência por tema: `provenance/` (enunciados e direções), `slam/` (censo e funil), `longitudinal/` (históricos), "
        "`staple/` (banco), `audit/` (QA independente, testes, checksums), `orchestration/` (agentes).\n"
        "4. Reprodução: `code/reproduction_instructions.md`. `python code/reproduce_offline.py` recomputa os resumos a partir das tabelas "
        "do pacote (stdlib, sem rede). Recontar o corpus exige o repositório e `datasets/`, que **não** estão incluídos.\n"
        "5. O pacote não contém dados brutos, IDs brutos de estudantes, credenciais nem bancos SQLite.\n\n"
        "O SHA-256 do próprio ZIP não pode estar dentro dele; consulte a mensagem final de entrega.\n",
    )
    print("qa docs ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
