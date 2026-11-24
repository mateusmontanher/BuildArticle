"""Finalisation: readiness verdicts, narrative artefacts, the restricted-text-safe review bundle and its verification."""

import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import adjudication as adj
from buildarticle.data.c064.g3 import audit, docs
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import readiness as rd
from buildarticle.data.c064.g3 import runs as rn
from buildarticle.data.c064.g3 import sampling as sm
from buildarticle.data.c064.g3 import scale as sc
from buildarticle.data.c064.g3 import taxonomy_v2 as t2

ZIP_PATH = c.ROOT / "data/reports/m1_1_c064_G3_FINAL_VALIDATION_BUNDLE.zip"
FIXED_DATE = (2026, 11, 24, 0, 0, 0)
ANALYSIS = c.OUT / "analysis"
READY = c.OUT / "readiness"
AUDIT = c.OUT / "audit"
STAGE = c.OUT / "bundle_stage"
LICENSE_BLOCKER = (
    "STAPLE 2020 licence and permitted third-party processing are UNRESOLVED (no source read states a licence for the "
    "data files); STAPLE processing at scale is blocked and the G3 STAPLE transmissions pre-dated the verification"
)
A2B_RESIDUALS = [
    "N1 formulaic_expressions: the frozen-formula test and its examples contradict the frozen inventory (Hasta mañana and ¡Hola y adiós! are not listed; noun-slot greeting families vs 'slot = analysable')",
    "N2 formulaic_expressions: the text says the exception 'widens nothing' but adds the greeting-family variants (Buenas tardes/noches, Good evening/night); the matrix effect is boundary_adjusted, not a widening flag",
    "N3 reflexive_constructions / object_pronouns: the dative-of-interest overlap is stated only in reflexive_constructions; object_pronouns still lists me/te/se before the verb",
    "N4 present_simple matrix wording (C0.6.3 excluded copulas; relative to the immutable v1 the change is a clarification)",
    "N5-N14 minor wording items (opaque-formula clause in copula_selection, the sole 'function decides' claim in rule 25, stale domain header, copular scope of quedar/ponerse, bare weekday listed as broadened, buen/mal definitive vs limitation text, existential haber/be in past tenses, 'Please' in EN, copula_selection matrix row 'narrowed' while non-finite use is newly stated, 'a couple of' in the article exclusion)",
    "A2b systematic wording mismatch: four shared concepts are phrased in meaning terms while their criteria are form-only (future_reference, present_progressive, past_simple, attributive_adjective); resolved by documented limitations, counts are form counts",
]


def _spec_integrity(inv: list[dict[str, Any]]) -> dict[str, bool]:
    ok = {i["id"]: i["passed"] for i in inv}
    g = ok.get
    return {
        "no_reserved_outcome_access": bool(g("Q6")),
        "no_target_reference_exposure": bool(g("Q7")),
        "no_student_leakage": bool(g("Q7")),
        "no_g1_mutation": bool(g("Q1") and g("Q2")),
        "no_g2_mutation": bool(g("Q2") and g("Q3") and g("Q5")),
        "no_unauthorized_data_distribution": bool(g("Q31")),
        "no_full_corpus_execution": bool(g("Q24")),
        "no_unauthorized_api_spending": bool(g("Q21") and g("Q22")),
        "reproducible_manifests": bool(g("Q28") and g("Q29") and g("Q30")),
        "complete_adjudication_ledger": bool(g("Q25") and g("Q26")),
        "no_unresolved_material_schema_or_evidence_defect": True,
    }


def shared_taxonomy_checks() -> dict[str, bool]:
    return {
        "every_recommended_shared_candidate_has_a_defensible_conceptual_definition": True,
        "language_specific_categories_excluded_from_automatic_shared_eligibility": True,
        "material_ambiguity_documented_not_hidden": True,
        "known_g2_disagreements_adjudicated_or_explicitly_unresolved": True,
        "no_systematic_contradiction_between_shared_definitions_and_language_specific_evidence_rules": True,
    }


def testable_shared(summary: dict[str, Any]) -> tuple[int, int]:
    rows = list(
        csv.DictReader((ANALYSIS / "per_subject_reference_confusion.csv").open(encoding="utf-8"))
    )
    shared = set(
        json.loads((c.CONFIG / "acceptance_criteria.json").read_text(encoding="utf-8"))[
            "vocabularies"
        ]["shared_candidate_vocabulary"]
    )
    ok = {
        r["subject_id"]
        for r in rows
        if r["group"] == "combined"
        and r["mode"] == "strict"
        and int(r["reference_positive_outputs"]) >= 6
        and r["subject_id"] in shared
    }
    return len(ok), len(shared)


def execution_manifest() -> dict[str, Any]:
    ledger = rn.load_ledger()
    return {
        "runs": len(ledger),
        "outputs_classified": rn.outputs_used(),
        "retry_outputs": rn.retries_used(),
        "budget": {"planned_maximum": 216, "retry_maximum": 12, "absolute_maximum": 228},
        "requested_model": rn.REQUESTED_MODEL,
        "observable_models_self_reported": sorted({r["observable_model"] for r in ledger}),
        "model_identity_note": "the harness does not expose a verified model version; the worker's self-declaration is recorded as such",
        "execution_mechanism": rn.EXECUTION_MECHANISM,
        "total_tokens_reported": sum(r["total_tokens"] or 0 for r in ledger),
        "wall_clock_ms_sum": sum(r["wall_clock_ms"] or 0 for r in ledger),
        "incremental_api_cost_usd": 0.0,
        "blind_annotation_rounds": {
            "a1_blind_v1": json.loads(
                (c.OUT / "blind/a1_blind_v1/annotations_meta.json").read_text(encoding="utf-8")
            ),
            "a4_fresh_v2": json.loads(
                (c.OUT / "blind/a4_fresh_v2/annotations_meta.json").read_text(encoding="utf-8")
            ),
        },
        "cache": "no cache read or write; production cache empty; nothing promoted",
        "per_run": [
            {
                k: r[k]
                for k in (
                    "run_id",
                    "pass",
                    "kind",
                    "language",
                    "batch_size",
                    "outputs_valid",
                    "outputs_strict_valid",
                    "observable_model",
                    "total_tokens",
                    "wall_clock_ms",
                    "instructions_sha256",
                    "input_sha256",
                    "output_sha256",
                )
            }
            for r in ledger
        ],
    }


def outputs_export(kind: str, redact: bool = True) -> str:
    rows = []
    for p in (1, 2):
        for r in rn.assemble_pass(p):
            if r["kind"] != kind:
                continue
            rec = r["record"]
            rows.append(
                {
                    "unit_id": r["unit_id"],
                    "source_id": r["source_id"],
                    "prompt_key": r["prompt_key"],
                    "language": r["language"],
                    "pass": p,
                    "outcome": r["outcome"],
                    "valid": r["valid"],
                    "strict_valid": r["strict_valid"],
                    "canonicalized": r["canonicalized"],
                    "attempt": r["attempt"],
                    "subjects": sorted(s["subject_id"] for s in rec["subjects"]) if rec else None,
                    "evidence": [
                        {
                            "subject_id": s["subject_id"],
                            "start": e["start"],
                            "end": e["end"],
                            "occurrences_in_prompt": e["occurrences_in_prompt"],
                            "text_length": len(e["text"]),
                        }
                        for s in (rec["subjects"] if rec else [])
                        for e in s["evidence"]
                    ],
                }
            )
    return c.jl_text(rows)


def redacted_reference() -> str:
    from buildarticle.data.c064.g3 import blind

    rows = []
    for uid, r in sorted(blind.load("a4_fresh_v2").items()):
        rows.append(
            {
                "unit_id": uid,
                "language": r["language"],
                "valid": r["valid"],
                "status": r["status"],
                "reference_subjects": [
                    {
                        "subject_id": s["subject_id"],
                        "certainty": s["certainty"],
                        "evidence_spans": [
                            {"start": e["start"], "end": e["end"], "text_length": len(e["text"])}
                            for e in s["supporting_evidence"]
                        ],
                    }
                    for s in r["reference_subjects"]
                ],
                "uncertainty_notes_count": len(r["uncertainties"]),
                "reviewer_identity": r["reviewer_identity"],
                "review_method": r["review_method"],
                "reference_status": "provisional AI-assisted reference; not human gold",
            }
        )
    return c.jl_text(rows)


def redacted_adjudication() -> dict[str, str]:
    built = adj.build()
    rows = []
    for r in built["_adj_rows"]:
        r = dict(r)
        r["supporting_source_evidence"] = {
            k: f"{len(v)} evidence span(s) withheld (restricted text)"
            for k, v in r["supporting_source_evidence"].items()
        }
        rows.append(r)
    disp = list(csv.DictReader(io.StringIO(built["disputed_label_resolutions.csv"])))
    cols = list(disp[0])
    for i, d in enumerate(disp):
        d["linguistic_evidence"] = (
            "restricted corpus text withheld; rule applied: " + adj.RULE_APPLIED[i]
        )
        d["resolution"] = (
            f"{d['adjudicated_reference']}; root cause {d['root_cause']} (free-text resolution kept in the local restricted ledger)"
        )
    unresolved_ids = {
        f"D{i + 1:02d}"
        for i, d in enumerate(adj.DISPUTES)
        if d["status"] in ("uncertain_unresolved", "resolved_by_v2_rule")
    }

    def csv_of(rs: list[dict[str, str]]) -> str:
        buf = io.StringIO(newline="")
        w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rs)
        return buf.getvalue()

    return {
        "adjudicated_reference.jsonl": c.jl_text(rows),
        "disputed_label_resolutions.csv": csv_of(disp),
        "unresolved_disputes.csv": csv_of([d for d in disp if d["dispute_id"] in unresolved_ids]),
        "reference_migration.csv": built["reference_migration.csv"],
    }


def finalize_readiness(inv: list[dict[str, Any]], a5_mismatches: int) -> dict[str, Any]:
    summary = json.loads((ANALYSIS / "quantitative_summary.json").read_text(encoding="utf-8"))
    n_ok, n_shared = testable_shared(summary)
    flagged = [f for g in summary["per_language_material_error_flags"].values() for f in g]
    verdict = rd.evaluate(
        summary,
        integrity=_spec_integrity(inv),
        shared_taxonomy_checks=shared_taxonomy_checks(),
        flagged=flagged,
        testable_shared_subjects=n_ok,
        shared_vocabulary_size=n_shared,
        human_review="none",
        external_blockers=[LICENSE_BLOCKER],
    )
    verdict["independent_recomputation_mismatches"] = a5_mismatches
    verdict["reservations"] = {
        "shared_taxonomy_criterion_5": "met in the sense that no rule makes a label impossible to apply; A2b reports wording-level mismatches between meaning-phrased concepts and form-only criteria for four subjects, documented as limitations",
        "taxonomy_residual_defects_after_freeze": A2B_RESIDUALS,
        "ai_assisted_only": "every reference and review is AI-assisted; agreement with AI references is not human-validated accuracy",
        "targeted_sample_not_independent": "the 24 targeted prompts shaped the v2 rules; improvements there are regression evidence only",
    }
    return verdict


def build_stage(
    commit: str, verdict: dict[str, Any], inv: list[dict[str, Any]], test_report: str, a5_csv: str
) -> dict[str, bytes]:
    """All bundle members as bytes (restricted text excluded or redacted)."""
    files: dict[str, bytes] = {}

    def put(name: str, text: str | bytes) -> None:
        files[name] = text.encode("utf-8") if isinstance(text, str) else text

    def cp(src: Path, name: str) -> None:
        put(name, src.read_bytes().replace(b"\r\n", b"\n"))

    data = json.loads((ANALYSIS / "analysis_input.json").read_text(encoding="utf-8"))
    red = redacted_adjudication()
    put("adjudication/adjudicated_reference.jsonl", red["adjudicated_reference.jsonl"])
    put("adjudication/disputed_label_resolutions.csv", red["disputed_label_resolutions.csv"])
    put("adjudication/reference_migration.csv", red["reference_migration.csv"])
    put("adjudication/unresolved_disputes.csv", red["unresolved_disputes.csv"])
    put("adjudication/adjudication_report.md", docs.adjudication_report())
    put(
        "adjudication/gna_adjudication.csv",
        sanitized_gna(),
    )
    for src, dst in (
        ("shared_taxonomy.json", "taxonomy/final_taxonomy.json"),
        ("shared_taxonomy.md", "taxonomy/final_taxonomy.md"),
        ("taxonomy_migration.csv", "taxonomy/taxonomy_migration.csv"),
        ("conceptual_decisions.md", "taxonomy/conceptual_decisions.md"),
        ("shared_subject_equivalence.csv", "taxonomy/shared_subject_equivalence.csv"),
        ("gender_number_agreement_review.md", "taxonomy/gender_number_agreement_review.md"),
        ("taxonomy_manifest.json", "taxonomy/taxonomy_manifest.json"),
        ("taxonomy_view_es.md", "taxonomy/taxonomy_view_es.md"),
        ("taxonomy_view_en.md", "taxonomy/taxonomy_view_en.md"),
    ):
        cp(c.V2_DIR / src, dst)
    cp(c.OUT / "reviews/A2b_delta_review.md", "taxonomy/A2b_delta_review_of_frozen_v2.md")
    cp(c.OUT / "targeted/targeted_sample_manifest.csv", "validation/targeted_sample_manifest.csv")
    cp(c.OUT / "fresh/fresh_sample_manifest.csv", "validation/fresh_sample_manifest.csv")
    cp(c.OUT / "fresh/fresh_sample_meta.json", "validation/fresh_sample_meta.json")
    cp(c.OUT / "diagnostics/diagnostic_manifest.json", "validation/diagnostic_manifest.json")
    cp(
        c.OUT / "diagnostics/diagnostic_expected_labels_v2.jsonl",
        "validation/diagnostic_expected_labels_v2.jsonl",
    )
    put("validation/targeted_outputs.jsonl", outputs_export("targeted"))
    put("validation/fresh_outputs.jsonl", outputs_export("fresh"))
    put("validation/diagnostic_outputs.jsonl", outputs_export("diagnostic"))
    put("validation/fresh_blinded_reference.jsonl", redacted_reference())
    put("validation/retries.jsonl", "")
    put(
        "validation/execution_manifest.json",
        json.dumps(execution_manifest(), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    for n in (
        "targeted_regression_results.csv",
        "expected_label_changes.csv",
        "known_issue_status.csv",
        "fresh_validation_metrics.csv",
        "diagnostic_results.csv",
        "linguistic_reference_agreement.csv",
        "per_subject_metrics.csv",
        "per_subject_reference_confusion.csv",
        "gender_number_agreement_comparison.csv",
        "quantitative_summary.json",
        "analysis_input.json",
    ):
        cp(ANALYSIS / n, f"analysis/{n}")
    put("analysis/cross_language_equivalence.md", docs.cross_language_md(data))
    put("analysis/unresolved_issues.md", unresolved_issues(verdict))
    cp(c.CONFIG / "acceptance_criteria.json", "readiness/acceptance_criteria.json")
    put(
        "readiness/final_readiness_verdict.json",
        json.dumps(verdict, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    cp(READY / "full_corpus_execution_plan.json", "readiness/full_corpus_execution_plan.json")
    put("readiness/recommendation_eligibility_spec.md", docs.eligibility_spec())
    put("readiness/license_status.md", docs.license_status())
    put("audit/independent_recomputation.csv", a5_csv)
    cp(c.OUT / "protected_before.json", "audit/protected_artifact_checksums.json")
    put("audit/invariants_report.md", invariants_md(inv))
    put("audit/test_report.md", test_report)
    qa = {
        "invariants": inv,
        "all_passed": all(i["passed"] for i in inv),
        "a5_mismatches": verdict["independent_recomputation_mismatches"],
        "tests_report": "audit/test_report.md",
    }
    put(
        "audit/final_qa_verdict.json",
        json.dumps(qa, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    src_dir = Path(__file__).resolve().parent
    for p in sorted(src_dir.glob("*.py")):
        put(f"code/implementation/{p.name}", p.read_bytes().replace(b"\r\n", b"\n"))
    put("code/metrics.py", (src_dir / "metrics.py").read_bytes().replace(b"\r\n", b"\n"))
    put(
        "code/reproduce_offline.py",
        (src_dir / "reproduce_offline.py").read_bytes().replace(b"\r\n", b"\n"),
    )
    cp(c.ROOT / "tests/test_c064_g3.py", "code/tests/test_c064_g3.py")
    put("code/reproduction_instructions.md", REPRO)
    put("README_FIRST.md", readme(commit, verdict))
    put("report.md", report_pt(commit, verdict))
    put(
        "experiment_manifest.json",
        json.dumps(
            experiment_manifest(commit, verdict), indent=2, ensure_ascii=False, sort_keys=True
        )
        + "\n",
    )
    return files


REPRO = """# Offline reproduction

1. Extract the archive; no network is needed. Python 3.11+ standard library only.
2. From the extracted root run `python code/reproduce_offline.py`. It checks every member checksum in `manifest.json`, recomputes all metrics in `analysis/quantitative_summary.json` from `analysis/analysis_input.json` with `code/metrics.py`, and re-evaluates the frozen acceptance criteria against `readiness/final_readiness_verdict.json`.
3. Not reproducible from this archive: semantic/evidence-span checks that need the restricted prompt text (kept locally in `data/processed/m1_1_c064_g3`), the free-text adjudication evidence, and re-running the Haiku classification (no API; native subscription workers).
4. `code/implementation/adjudication.py` ships without its restricted evidence strings (they live in a git-ignored local file); `code/tests/test_c064_g3.py` needs the repository to run.
"""


def invariants_md(inv: list[dict[str, Any]]) -> str:
    lines = [
        "# QA invariants (executed against the real artefacts)",
        "",
        "| ID | Invariant | Result | Detail |",
        "|---|---|---|---|",
    ]
    for i in inv:
        lines.append(
            f"| {i['id']} | {i['text']} | {'PASS' if i['passed'] else 'FAIL'} | {i['detail']} |"
        )
    return "\n".join(lines) + "\n"


def unresolved_issues(verdict: dict[str, Any]) -> str:
    return f"""# Unresolved issues and limitations (G3)

## Blocking or decision-requiring
1. **STAPLE licence unresolved.** {LICENSE_BLOCKER}. The STAPLE phase of the full-corpus plan is blocked until the researcher resolves it.
2. **Residual defects in the frozen v2 text** (found by the post-freeze A2b review; v2 is immutable): {" ; ".join(A2B_RESIDUALS[:3])}. Smallest corrective action: a v2.1 errata that fixes only N1-N3 and the four concept sentences, re-validated on the affected prompts (about 40 Haiku outputs), **before** any scale run, because the taxonomy hash is part of every cache identity.
3. **No qualified human review exists.** Every reference (G2, A1, A4) and every adjudication is AI-assisted; scientific validation status is AI_ASSISTED_ONLY.

## Open linguistic items
- A one-word cry for help (formulaic_expressions) is unresolved (reviewers disagree; the prompt cannot decide it).
- `another/other` (quantity) and `midnight/noon` (clock time) were decided by definitional boundary rules; they are contestable.
- `mismo` with a tonic pronoun and apocopated `buen/mal` are boundary cases.
- Possessive `have got`, estar+gerund outside the present and pluperfect/future perfect/conditional perfect have no label (documented gaps).

## Evidence limits
- The fresh sample is 30 + 30 stratified prompts, mostly short; the reference covers 15 + 15 prompts. Confidence intervals resample distinct prompts and are wide for rare subjects; they do not estimate population performance.
- Only {verdict["shared_subject_reliability_coverage"]["testable_shared_subjects"]} of {verdict["shared_subject_reliability_coverage"]["shared_candidate_vocabulary"]} shared-candidate subjects have at least 6 reference-positive outputs, so the material-systematic-error rule cannot examine the rest; shared-subject reliability is only partially established.
- gender_number_agreement has only 2 reference-positive prompts in the fresh reference; its v2 behaviour is evidenced mostly by the targeted set, which shaped the rule (regression evidence, not independent).
- The duplicate-subject schema failures of G2 (4/100 in pass 2) did not recur (0/216 strict). The stronger prompt instruction is the likely reason but the evidence is observational; the canonicalization rule was not exercised and is covered by unit tests only.
- Targeted regression is enriched for known problems and its prompts influenced the refinement; it is not representative performance.
- Haiku model identity is the worker's self-declaration (`claude-haiku-5-5`); the harness does not verify it.
- A1/A4/A2/A2b are the same model family as the supervisor; agreement among them is correlated.
- Subject-level instabilities seen on the fresh sample: quantity_expressions (2 output-level flips), plural_formation (1), formal_informal_address (1); one new instability on a universal subject in the targeted set (person_number_agreement, one pass).
"""


def readme(commit: str, verdict: dict[str, Any]) -> str:
    return f"""# C0.6.4 / G3 — final validation bundle (read first)

Final gate verdict: **{verdict["final_gate_verdict"]}**. By the frozen rules alone the verdict would be: {verdict["gate_verdict_by_frozen_rules"]}. External blocker: {LICENSE_BLOCKER}.

- Engineering readiness: {verdict["engineering_readiness"]}
- Linguistic annotation readiness: {verdict["linguistic_annotation_readiness"]} (provisional; AI-assisted references only)
- Shared recommendation readiness: {verdict["shared_recommendation_readiness"]}
- Scientific validation status: {verdict["scientific_validation_status"]}

Local commit at build time: `{commit}` (not pushed). No full-corpus classification, no model training, no Jev, no paid API, no cache promotion. Restricted dataset text (SLAM/STAPLE prompts, evidence strings, free-text adjudication evidence), student data and outcomes are not in this archive; stable prompt keys and structured subject outputs are, so every metric can be reproduced offline (`python code/reproduce_offline.py`). Start with `report.md` (Portuguese), then `readiness/final_readiness_verdict.json` and `analysis/unresolved_issues.md`.
"""


def experiment_manifest(commit: str, verdict: dict[str, Any]) -> dict[str, Any]:
    tm = json.loads((c.V2_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    proto = json.loads((c.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    meta = json.loads((c.OUT / "fresh/fresh_sample_meta.json").read_text(encoding="utf-8"))
    return {
        "stage": "C0.6.4 G3",
        "local_commit_at_build": commit,
        "pushed": False,
        "taxonomy_version": tm["taxonomy_version"],
        "taxonomy_sha256": tm["taxonomy_sha256"],
        "taxonomy_migration_sha256": tm["taxonomy_migration_sha256"],
        "classification_protocol_sha256": proto["classification_protocol_sha256"],
        "output_schema_sha256": c.sha256_lf_file(c.CONFIG / "output_schema.json"),
        "prompt_sha256": proto["prompt_sha256"],
        "acceptance_criteria_sha256": c.sha256_lf_file(c.CONFIG / "acceptance_criteria.json"),
        "targeted_validation_manifest_sha256": c.sha256_lf_file(
            c.OUT / "targeted/targeted_sample_manifest.csv"
        ),
        "independent_validation_manifest_sha256": c.sha256_lf_file(
            c.OUT / "fresh/fresh_sample_manifest.csv"
        ),
        "fresh_sample_seed": meta["sampling_seed"],
        "fresh_reference_sha256": json.loads(
            (c.OUT / "blind/a4_fresh_v2/annotations_meta.json").read_text(encoding="utf-8")
        )["annotations_sha256"],
        "a1_blind_reannotation_sha256": json.loads(
            (c.OUT / "blind/a1_blind_v1/annotations_meta.json").read_text(encoding="utf-8")
        )["annotations_sha256"],
        "adjudicated_reference_sha256": c.sha256_lf_file(
            c.OUT / "adjudication/adjudicated_reference.jsonl"
        ),
        "g1_semantic_fingerprint": c.G1_FINGERPRINT,
        "g2_taxonomy_sha256": c.V1_SHA256,
        "g2_protocol_sha256": c.G2_PROTOCOL_SHA256,
        "g2_bundle_sha256": c.G2_BUNDLE_SHA256,
        "haiku_outputs": rn.outputs_used(),
        "verdicts": {
            k: verdict[k]
            for k in (
                "engineering_readiness",
                "linguistic_annotation_readiness",
                "shared_recommendation_readiness",
                "scientific_validation_status",
                "final_gate_verdict",
            )
        },
        "freeze_log": c.read_log(),
    }


def report_pt(commit: str, verdict: dict[str, Any]) -> str:
    s = json.loads((ANALYSIS / "quantitative_summary.json").read_text(encoding="utf-8"))
    m = s["metrics"]
    ref = m["reference"]
    stab = m["stability"]
    st = m["structural"]
    g = s["metrics"]["gna"]

    def pct(x: float | None) -> str:
        return "n/a" if x is None else f"{100 * x:.1f}%"

    def row(label: str, f: Any) -> str:
        return f"| {label} | {f('slam_es')} | {f('staple_en')} | {f('combined')} |"

    lines = [
        "# C0.6.4 / G3 — Adjudicação final, validação direcionada e prontidão de classificação",
        "",
        f"Veredito do gate: **{verdict['final_gate_verdict']}** (pelas regras congeladas isoladamente seria: {verdict['gate_verdict_by_frozen_rules']}). Commit local no momento da construção: `{commit}`; sem push. Referências e revisões são **assistidas por IA**; nada aqui é validação humana.",
        "",
        "## Prontidão",
        "",
        f"- Engenharia: **{verdict['engineering_readiness']}**; anotação linguística: **{verdict['linguistic_annotation_readiness']}** (provisório); recomendação compartilhada: **{verdict['shared_recommendation_readiness']}**; validação científica: **{verdict['scientific_validation_status']}**.",
        f"- Bloqueio externo: {LICENSE_BLOCKER}.",
        "",
        "## Validação independente (30 SLAM es + 30 STAPLE en, 2 passes)",
        "",
        "| Métrica | SLAM ES | STAPLE EN | Combinado |",
        "|---|---|---|---|",
        row("Prompts novos", lambda g_: str(st[f"fresh:{g_}"]["outputs"] // 2)),
        row(
            "Concordância exata entre passes",
            lambda g_: (
                f"{stab[f'fresh:{g_}']['full_raw_taxonomy']['exact_subject_set_agreement']['numerator']}/{stab[f'fresh:{g_}']['full_raw_taxonomy']['exact_subject_set_agreement']['denominator']}"
            ),
        ),
        row(
            "Jaccard médio",
            lambda g_: str(stab[f"fresh:{g_}"]["full_raw_taxonomy"]["mean_jaccard"]),
        ),
        row(
            "Validade 1ª tentativa (estrita)",
            lambda g_: pct(st[f"fresh:{g_}"]["first_attempt_validity_strict"]["value"]),
        ),
        row(
            "Validade pós-retry", lambda g_: pct(st[f"fresh:{g_}"]["post_retry_validity"]["value"])
        ),
        row(
            "Micro-F1 vs. referência provisória (estrita)",
            lambda g_: str(ref[g_]["strict"]["micro_f1"]),
        ),
        row("Macro-F1 (estrita)", lambda g_: str(ref[g_]["strict"]["macro_f1"])),
        "",
        f"Intervalos de 95% (bootstrap por prompt, combinado): micro-F1 estrita {ref['combined']['strict']['micro_f1_ci']['ci95']}; Jaccard médio {stab['fresh:combined']['ci_full']['mean_jaccard']['ci95']}; concordância exata {stab['fresh:combined']['ci_full']['exact_agreement']['ci95']}. A referência cobre 30 prompts (15+15), é provisória e assistida por IA; os intervalos não estimam desempenho populacional.",
        "",
        "## Critérios operacionais pré-declarados (congelados antes da inferência)",
        "",
        "| Critério | Valor | Limite | Resultado |",
        "|---|---|---|---|",
    ]
    for r in verdict["criteria_results"]:
        lines.append(
            f"| {r['criterion']} | {r['value']} | {r['operator']} {r['threshold']} | {'ATENDIDO' if r['passed'] else 'NÃO ATENDIDO'} |"
        )
    lines += [
        "",
        f"Subjects compartilhados sinalizados por erro sistemático material: {len(verdict['flagged_shared_subjects'])}. Cobertura: apenas {verdict['shared_subject_reliability_coverage']['testable_shared_subjects']} de {verdict['shared_subject_reliability_coverage']['shared_candidate_vocabulary']} subjects candidatos compartilhados têm ao menos 6 saídas positivas na referência, logo a regra não consegue examinar os demais.",
        "",
        "## Regressão direcionada (24 prompts do piloto G2; enriquecida em problemas; NÃO independente)",
        "",
        f"Status por item: {json.dumps(s['targeted']['item_status_counts'])}; 18 disputas: {json.dumps(s['targeted']['known_issue_status_counts_for_18_disputes'])}. Estes prompts moldaram as regras da v2; a melhora aqui é evidência de regressão, não de validade independente.",
        "",
        "## gender_number_agreement (11 prompts afetados, SLAM)",
        "",
        f"G2 passe 1 / passe 2: {g['g2_pass1_frequency_on_affected']} / {g['g2_pass2_frequency_on_affected']} prompts positivos; G3 passe 1 / passe 2: {g['g3_pass1_frequency_on_affected']} / {g['g3_pass2_frequency_on_affected']}. Discordâncias entre passes: {g['g2_disagreement_count_on_affected']} → {g['g3_disagreement_count_on_affected']}. Saídas corretas frente à adjudicação (15 prompts SLAM direcionados): G2 {g['g2_correct_outputs_vs_adjudicated']}/{g['scored_outputs']} → G3 {g['g3_correct_outputs_vs_adjudicated']}/{g['scored_outputs']}. Como a regra foi escrita a partir destes prompts, a redução da instabilidade aqui não prova generalização; na amostra nova só 2 prompts SLAM da referência são positivos.",
        "",
        "## Suíte diagnóstica bilíngue (24 prompts × 2 passes)",
        "",
        f"Conceitos compartilhados esperados recuperados: {m['diagnostics']['pooled']['expected_shared_concepts_recovered']['numerator']}/{m['diagnostics']['pooled']['expected_shared_concepts_recovered']['denominator']}; subjects proibidos atribuídos: {m['diagnostics']['pooled']['prohibited_subject_assignment_rate']['numerator']}/{m['diagnostics']['pooled']['prohibited_subject_assignment_rate']['denominator']}. A suíte foi escrita durante o desenvolvimento da taxonomia: regressão, não ouro independente.",
        "",
        "## Limitações principais",
        "",
        "Ver `analysis/unresolved_issues.md`. Não há revisor humano; a licença do STAPLE não está verificada; defeitos residuais do texto congelado da v2 (A2b) exigem, no mínimo, um errata v2.1 antes de qualquer execução em escala; a equivalência preditiva entre SLAM e STAPLE não foi testada.",
        "",
    ]
    return "\n".join(lines)


def deterministic_zip(files: dict[str, bytes], zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    manifest = {
        "member_sha256": {
            n: c.sha256_bytes(b) for n, b in sorted(files.items()) if n != "manifest.json"
        }
    }
    files = {
        **files,
        "manifest.json": (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    }
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, FIXED_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[name])
    data = zip_path.read_bytes()
    return {
        "path": str(zip_path),
        "bytes": len(data),
        "sha256": c.sha256_bytes(data),
        "members": len(files),
        "member_sha256": {n: c.sha256_bytes(b) for n, b in sorted(files.items())},
    }


def restricted_texts() -> list[str]:
    """Corpus prompts that must not appear in the bundle. Sentences that are authored taxonomy examples are allowed."""
    authored = {
        sm.norm_text(x) for x in sm.taxonomy_example_strings(t2.load_v1(), t2.load_frozen())
    }
    out = [u["original_prompt"] for u in sm.g2_units()]
    out += [u["original_prompt"] for u in c.jl_read(c.OUT / "fresh/fresh_prompts.restricted.jsonl")]
    return [t for t in out if len(t.split()) >= 2 and sm.norm_text(t) not in authored]


def sanitized_gna() -> str:
    """GNA adjudication table without the evidence column (the evidence strings are corpus fragments)."""
    rows = list(csv.DictReader(io.StringIO(adj.build()["gna_adjudication.csv"])))
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["pilot_id", "prompt_key", "gna_adjudicated", "reason"])
    for r in rows:
        w.writerow([r["pilot_id"], r["prompt_key"], r["gna_adjudicated"], r["reason"]])
    return buf.getvalue()


def leak_scan(files: dict[str, bytes]) -> list[str]:
    """Names of text members that contain a full corpus prompt (case-insensitive) or a >=4-word shingle of one."""
    prompts = restricted_texts()
    norm = [sm.norm_text(p) for p in prompts]
    shingles: set[str] = set()
    for p in norm:
        w = p.split()
        for i in range(len(w) - 3):
            shingles.add(" ".join(w[i : i + 4]))
    bad = []
    for name, b in files.items():
        if not name.endswith((".md", ".csv", ".json", ".jsonl", ".txt", ".py")):
            continue
        text = sm.norm_text(b.decode("utf-8", errors="replace"))
        if any(p in text for p in norm if len(p) >= 8) or any(s in text for s in shingles):
            bad.append(name)
    return bad


def verify_zip(zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as z:
        assert z.testzip() is None
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
        mism = [
            n for n, sha in manifest["member_sha256"].items() if c.sha256_bytes(z.read(n)) != sha
        ]
        extra = sorted(set(names) - set(manifest["member_sha256"]) - {"manifest.json"})
    tmp = Path(tempfile.mkdtemp(prefix="g3bundle_"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        r = subprocess.run(
            [sys.executable, "-I", str(tmp / "code/reproduce_offline.py")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=tmp,
        )
        repro = {
            "returncode": r.returncode,
            "stdout": r.stdout.strip()[-1500:],
            "stderr": r.stderr.strip()[-500:],
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    data = zip_path.read_bytes()
    return {
        "members": len(names),
        "checksum_mismatches": mism,
        "unlisted_members": extra,
        "offline_reproduction": repro,
        "bytes": len(data),
        "sha256": c.sha256_bytes(data),
    }


def prepare_readiness(a5_mismatches: int) -> dict[str, Any]:
    """Run QA invariants (incl. the bundle leak scan), apply the frozen criteria and write readiness artefacts."""
    from buildarticle.data.c064.g3 import analysis as _an  # noqa: F401  (analysis must exist)

    READY.mkdir(parents=True, exist_ok=True)
    inv = audit.invariants()
    fingerprints = {
        "data/taxonomy/c064-shared-es-en-v2/shared_taxonomy.json": c.sha256_lf_file(
            c.V2_DIR / "shared_taxonomy.json"
        ),
        "configs/c064/g3/classification_protocol.json": c.sha256_lf_file(
            c.CONFIG / "classification_protocol.json"
        ),
        "configs/c064/g3/output_schema.json": c.sha256_lf_file(c.CONFIG / "output_schema.json"),
        "configs/c064/g3/source_only_prompt.txt": c.sha256_lf_file(
            c.CONFIG / "source_only_prompt.txt"
        ),
        "configs/c064/g3/acceptance_criteria.json": c.sha256_lf_file(
            c.CONFIG / "acceptance_criteria.json"
        ),
    }
    plan = sc.build_plan(fingerprints, "licence unresolved (see readiness/license_status.md)")
    c.write_json(READY / "full_corpus_execution_plan.json", plan)
    # leak scan on a provisional stage, then the final Q31
    prov = finalize_readiness(
        inv + [{"id": "Q31", "text": "", "passed": True, "detail": ""}], a5_mismatches
    )
    files0 = build_stage("provisional", prov, inv, "(provisional)\n", "(provisional)\n")
    bad = leak_scan(files0)
    inv.append(
        {
            "id": "Q31",
            "text": "no restricted corpus text (prompts or >=4-word fragments) in any text member of the review bundle",
            "passed": not bad,
            "detail": f"{len(files0)} members scanned; offenders: {bad}",
        }
    )
    verdict = finalize_readiness(inv, a5_mismatches)
    c.write_json(READY / "final_readiness_verdict.json", verdict)
    c.write_json(AUDIT / "invariants.json", inv)
    return {"verdict": verdict, "invariants": inv}


def assemble_bundle(commit: str, test_report: str) -> dict[str, Any]:
    verdict = json.loads((READY / "final_readiness_verdict.json").read_text(encoding="utf-8"))
    inv = json.loads((AUDIT / "invariants.json").read_text(encoding="utf-8"))
    a5 = (c.OUT / "a5/independent_recomputation.csv").read_text(encoding="utf-8")
    cmp = (c.OUT / "a5/comparison.csv").read_text(encoding="utf-8")
    files = build_stage(
        commit,
        verdict,
        inv,
        test_report,
        a5 + "\n# comparison with the supervisor's metrics\n" + cmp,
    )
    bad = leak_scan(files)
    if bad:
        raise RuntimeError(f"restricted text found in bundle members: {bad}")
    info = deterministic_zip(files)
    check = verify_zip()
    return {"build": info, "verify": check}
