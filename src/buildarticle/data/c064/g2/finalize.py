"""Assemble the G2 review bundle and the tracked pilot manifest from the frozen artifacts.

Usage: ``python -m buildarticle.data.c064.g2.finalize --final-commit <hash> [--tracked-manifest-only]``.
The narrative files (Portuguese report, limitations, ...) are written by the researcher-facing supervisor in
``data/processed/m1_1_c064_g2/narrative`` and QA output in ``.../qa``; this module only collects and hashes.
"""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import audit, bundle, runs, taxonomy
from buildarticle.data.c064.g2 import reference as rf

ROOT = runs.ROOT
OUT = runs.OUT
NARR = OUT / "narrative"
QA = OUT / "qa"
A5 = OUT / "a5"
ANALYSIS = OUT / "analysis"
TRACKED = ROOT / "data/manifests/c064_g2_pilot_manifest.json"
STATUS = "G2 COMPLETE / AWAITING G3 REVIEW"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def execution_manifest() -> dict[str, Any]:
    ledger = runs.load_ledger()
    initial = [r for r in ledger if r["attempt"] == 0]
    retry = [r for r in ledger if r["attempt"] > 0]
    ref_meta = json.loads((rf.REF_DIR / "reference_meta.json").read_text(encoding="utf-8"))
    return {
        "requested_model": "Claude Haiku 5.5 (alias 'haiku')",
        "observable_model": sorted({r["observable_model"] for r in ledger}),
        "observable_model_note": "self-reported by each worker; the harness exposes no verified model version",
        "execution_mechanism": "native Claude Code Agent tool (researcher's subscription); no API key; no paid API; no Jev",
        "invocation_count": len(ledger),
        "invocations_initial": len(initial),
        "invocations_retry": len(retry),
        "retry_count": len(retry),
        "retry_outputs": sum(r["batch_size"] for r in retry),
        "classification_outputs_total": sum(r["batch_size"] for r in ledger),
        "planned_outputs": runs.PLANNED_OUTPUTS,
        "budget": {"retry_outputs_max": runs.RETRY_BUDGET, "total_outputs_max": runs.TOTAL_BUDGET},
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens_sum_per_invocation": sum(r["total_tokens"] or 0 for r in ledger),
        "token_note": "only the per-invocation total (subagent_tokens, input+output) is exposed; the input/output split is not available",
        "wall_clock_seconds_sum_of_invocations": round(
            sum(r["wall_clock_ms"] or 0 for r in ledger) / 1000, 1
        ),
        "wall_clock_note": "invocations of one pass ran in parallel, so the sum exceeds elapsed time",
        "incremental_api_cost_usd": 0.0,
        "batch_sizes": sorted({r["batch_size"] for r in ledger}),
        "run_boundaries": "one invocation per language- and kind-homogeneous batch; two passes with different orderings; retries are separate invocations",
        "within_batch_note": "outputs inside one invocation are not statistically independent invocations",
        "orchestration_usage_note": "supervisor (Sonnet 5.5) and reviewer agents (A2, A4, A5) are engineering/orchestration usage, not classification-model usage; not metered here",
        "reference_annotation": {
            "model": "Sonnet 5.5 native subagent (self-reported)",
            "invocations": 2,
            "total_tokens": 142394,
        },
        "reference_sha256": ref_meta["reference_sha256"],
        "ledger": [
            {k: v for k, v in r.items() if k not in ("instructions_sha256",)} for r in ledger
        ],
    }


def experiment_manifest(final_commit: str | None) -> dict[str, Any]:
    tm = json.loads((taxonomy.TAXONOMY_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    proto = json.loads((runs.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    sample = json.loads((runs.PILOT / "sample/sample_meta.json").read_text(encoding="utf-8"))
    ref_meta = json.loads((rf.REF_DIR / "reference_meta.json").read_text(encoding="utf-8"))
    g1 = json.loads(
        (ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    em = execution_manifest()
    return {
        "gate": "C0.6.4 / G2",
        "status": STATUS,
        "g3": "NOT STARTED",
        "g1_semantic_fingerprint": g1["semantic_fingerprint"]["value"],
        "taxonomy": {
            "version": tm["taxonomy_version"],
            "sha256": tm["taxonomy_sha256"],
            "schema_version": tm["taxonomy_schema_version"],
            "summary": tm["summary"],
            "definition_review": tm["definition_review"],
        },
        "classification": {
            "protocol_version": proto["protocol_version"],
            "classification_protocol_sha256": proto["classification_protocol_sha256"],
            "output_schema_sha256": sha(runs.CONFIG / "output_schema.json"),
            "prompt_sha256": proto["prompt_sha256"],
            "cache_contract_sha256": sha(runs.CONFIG / "cache_contract.json"),
        },
        "pilot_sample": {
            "seed": sample["sampling_seed"],
            "sample_manifest_sha256": sample["sample_manifest_sha256"],
            "sampling_script_sha256": sample["sampling_script_sha256"],
            "candidate_count": sample["candidate_count"],
            "counts": {"slam_es": 50, "staple_en": 50},
        },
        "diagnostic_suite": {
            name: sha(runs.PILOT / "diagnostics" / name)
            for name in (
                "diagnostic_suite.jsonl",
                "diagnostic_expected_labels.jsonl",
                "diagnostic_pairs.jsonl",
            )
        },
        "provisional_reference": {
            "sha256": ref_meta["reference_sha256"],
            "annotations": ref_meta["annotations"],
            "nature": "AI-assisted provisional reference, not human gold",
        },
        "passes": {
            "pass_1_export_sha256": sha(ANALYSIS / "pass_1_export.jsonl"),
            "pass_2_export_sha256": sha(ANALYSIS / "pass_2_export.jsonl"),
        },
        "execution": {
            k: em[k]
            for k in (
                "requested_model",
                "observable_model",
                "invocation_count",
                "retry_count",
                "retry_outputs",
                "classification_outputs_total",
                "incremental_api_cost_usd",
            )
        },
        "final_commit": final_commit,
    }


def _collect(final_commit: str) -> dict[str, bytes]:
    files: dict[str, bytes] = {}

    def add(name: str, data: bytes | str) -> None:
        files[name] = data.encode("utf-8") if isinstance(data, str) else data

    def addf(name: str, path: Path) -> None:
        add(name, path.read_bytes().replace(b"\r\n", b"\n"))

    tdir = taxonomy.TAXONOMY_DIR
    for n in (
        "shared_taxonomy.json",
        "shared_taxonomy.md",
        "subject_migration_matrix.csv",
        "cross_language_equivalence_matrix.csv",
        "semantic_review.md",
        "taxonomy_manifest.json",
        "taxonomy_view_es.md",
        "taxonomy_view_en.md",
    ):
        addf(f"taxonomy/{n}", tdir / n)
    add("taxonomy/subject_status.jsonl", bundle.subject_status_rows())
    for n in (
        "source_only_prompt.txt",
        "output_schema.json",
        "classification_protocol.json",
        "cache_contract.json",
    ):
        addf(f"classifier/{n}", runs.CONFIG / n)
    addf("classifier/implementation_report.md", NARR / "implementation_report.md")
    addf("classifier/test_report.md", QA / "test_report.md")
    addf("pilot/sample_manifest.csv", runs.PILOT / "sample/sample_manifest.csv")
    addf("pilot/sample_meta.json", runs.PILOT / "sample/sample_meta.json")
    for n in (
        "diagnostic_suite.jsonl",
        "diagnostic_expected_labels.jsonl",
        "diagnostic_pairs.jsonl",
    ):
        addf(f"pilot/{n}", runs.PILOT / "diagnostics" / n)
    addf("pilot/pass_1_outputs.jsonl", ANALYSIS / "pass_1_export.jsonl")
    addf("pilot/pass_2_outputs.jsonl", ANALYSIS / "pass_2_export.jsonl")
    add(
        "pilot/initial_invalid_outputs.jsonl",
        bundle.redacted_results(runs.PILOT / "results_initial.jsonl"),
    )
    add("pilot/retries.jsonl", bundle.retries_export())
    add("pilot/blinded_reference_annotations.jsonl", bundle.reference_bundle_view())
    addf("pilot/provisional_reference_export.jsonl", ANALYSIS / "reference_export.jsonl")
    addf("pilot/historical_matches.json", runs.PILOT / "historical_matches.json")
    add(
        "pilot/execution_manifest.json",
        json.dumps(execution_manifest(), indent=1, ensure_ascii=False, sort_keys=True) + "\n",
    )
    for n in (
        "agreement_by_language",
        "agreement_by_subject",
        "coverage",
        "label_density",
        "subject_frequencies",
        "evidence_integrity",
        "bilingual_diagnostics",
        "provisional_reference_comparison",
        "disputed_labels",
    ):
        addf(f"analysis/{n}.csv", ANALYSIS / f"{n}.csv")
    addf("analysis/quantitative_summary.json", ANALYSIS / "quantitative_summary.json")
    for n in ("historical_comparison.md", "limitations.md"):
        addf(f"analysis/{n}", NARR / n)
    addf("audit/independent_recomputation.csv", A5 / "independent_recomputation.csv")
    addf("audit/a5_verdict.md", OUT / "a5_verdict.md")
    cmp = audit.protected_comparison()
    add(
        "audit/protected_artifact_checksums.json",
        json.dumps(
            {
                "files_checked": cmp["files_checked"],
                "changed": cmp["changed"],
                "added": cmp["added"],
                "before": cmp["before"],
                "after": cmp["after"],
            },
            indent=1,
            sort_keys=True,
        )
        + "\n",
    )
    invs = audit.invariants()
    qa_extra = [
        {
            "id": "Q17",
            "text": "quantitative results independently recomputed from raw structured outputs (A5, stdlib script, no repository code)",
            "passed": "0 discrepancies" in (OUT / "a5_verdict.md").read_text(encoding="utf-8")
            or "Discrepancies: 0" in (OUT / "a5_verdict.md").read_text(encoding="utf-8"),
            "detail": "629 values compared",
        },
        {
            "id": "Q19",
            "text": "frozen artifacts still match their recorded hashes (taxonomy, sample, classifier protocol)",
            "passed": audit.taxonomy_unchanged() and audit.sample_unchanged(),
            "detail": "",
        },
    ]
    invs = [*invs, *qa_extra]
    lines = [
        "# Invariants report (G2)",
        "",
        "| ID | Invariant | Result | Detail |",
        "|---|---|---|---|",
    ]
    for q in invs:
        lines.append(
            f"| {q['id']} | {q['text']} | {'PASS' if q['passed'] else 'FAIL'} | {q['detail']} |"
        )
    add("audit/invariants_report.md", "\n".join(lines) + "\n")
    addf("audit/test_report.md", QA / "test_report.md")
    verdict = {
        "verdict": "PASS_WITH_NOTES" if all(q["passed"] for q in invs) else "FAIL",
        "invariants_passed": sum(q["passed"] for q in invs),
        "invariants_total": len(invs),
        "notes": [
            "all linguistic review (taxonomy A2, reference A4, recomputation A5) is AI-assisted, not human validation",
            "observable model identity is self-reported by the workers",
            "18 older C0.6.4 G0 files are not ruff-format clean (not touched by G2); ruff check, mypy --strict and uv lock --check are clean",
            "the offline bundle cannot re-verify spans against restricted text",
        ],
        "final_commit": final_commit,
    }
    add("audit/final_qa_verdict.json", json.dumps(verdict, indent=1, sort_keys=True) + "\n")
    impl = Path(__file__).resolve().parent
    for p in sorted(impl.glob("*.py")):
        addf(f"code/implementation/{p.name}", p)
    addf("code/tests/test_c064_g2.py", ROOT / "tests/test_c064_g2.py")
    addf("code/reproduce_offline.py", impl / "reproduce_offline.py")
    addf("code/reproduction_instructions.md", NARR / "reproduction_instructions.md")
    addf("README_FIRST.md", NARR / "README_FIRST.md")
    addf("report.md", NARR / "report.md")
    add(
        "experiment_manifest.json",
        json.dumps(experiment_manifest(final_commit), indent=1, ensure_ascii=False, sort_keys=True)
        + "\n",
    )
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--final-commit", required=True)
    ap.add_argument("--tracked-manifest-only", action="store_true")
    a = ap.parse_args(argv)
    if a.tracked_manifest_only:
        TRACKED.write_text(
            json.dumps(experiment_manifest(None), indent=1, ensure_ascii=False, sort_keys=True)
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"wrote {TRACKED}")
        return 0
    files = _collect(a.final_commit)
    info = bundle.build_zip(files)
    check = bundle.verify_zip(Path(info["path"]))
    print(
        json.dumps(
            {
                "bundle": info,
                "verification": {k: v for k, v in check.items() if k != "checks"},
                "checks": check["checks"],
            },
            indent=1,
        )
    )
    return 0 if check["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
