"""Assemble, verify and zip the C0.6.3 review bundle. Offline: no network, no paid calls.

python -m buildarticle.data.c063.build            # needs data/processed/m1_1_c063/test_report.md
"""

import csv
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c063 import compute, diagnostics, export, jevplan, operational, runs
from buildarticle.data.c063 import narrative as nv
from buildarticle.data.c063 import narrative_docs as nd
from buildarticle.data.c063 import protocol as pr
from buildarticle.data.c063 import taxonomy as tx

ROOT = runs.ROOT
STAGE = runs.OUT / "bundle_src"
ZIP_PATH = ROOT / "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip"
AUDIT_JSON = ROOT / "data/reports/m1_1_c063_bundle_audit.json"
ZIP_DATE = (2026, 11, 23, 0, 0, 0)

# Sonnet review of the C-only (item, subject) assignments: everything not listed is "supported".
DEFINITION_DEPENDENT = {
    ("C005533", "verb_forms.copula_auxiliary_selection"),
    ("C012016", "verb_forms.copula_auxiliary_selection"),
    ("C014234", "verb_forms.copula_auxiliary_selection"),
    ("C021269", "verb_forms.copula_auxiliary_selection"),
    ("C021498", "verb_forms.copula_auxiliary_selection"),
    ("C011462", "verb_forms.copula_auxiliary_selection"),
    ("C018242", "verb_forms.copula_auxiliary_selection"),
    ("C019343", "verb_forms.copula_auxiliary_selection"),
}
BOUNDARY = {
    ("C001654", "clause_structure.infinitive_gerund_complements"),
    ("C010250", "clause_structure.infinitive_gerund_complements"),
    ("C018614", "clause_structure.infinitive_gerund_complements"),
    ("C022233", "prepositions.verb_governed"),
    ("C017629", "determiners.quantity_expressions"),
}
WEAK = {
    ("C003447", "tense_aspect.present_simple"),
    ("C013255", "noun_phrase.gender_number_agreement"),
}


# Sonnet review of the 17 assignments only arm A made (item, subject) -> category.
A_ONLY_REVIEW = {
    ("C003406", "noun_phrase.gender_number_agreement"): "provisional_definition_decision",
    ("C005490", "noun_phrase.gender_number_agreement"): "provisional_definition_decision",
    ("C019565", "noun_phrase.gender_number_agreement"): "provisional_definition_decision",
    ("C008600", "pronouns.formal_informal_address"): "provisional_definition_decision",
    ("C011111", "pronouns.subject_pronouns"): "provisional_definition_decision",
    ("C013155", "pronouns.subject_pronouns"): "provisional_definition_decision",
    ("C022114", "pronouns.subject_pronouns"): "provisional_definition_decision",
    ("C001654", "questions.wh_questions"): "arm_a_error_or_source_leak",
    ("C010250", "questions.wh_questions"): "arm_a_error_or_source_leak",
    ("C016097", "pronouns.subject_pronouns"): "arm_a_error_or_source_leak",
    ("C001654", "pronouns.formal_informal_address"): "arguable_arm_c_omission",
    ("C010250", "pronouns.formal_informal_address"): "arguable_arm_c_omission",
    ("C020310", "pronouns.formal_informal_address"): "arguable_arm_c_omission",
    ("C003447", "tense_aspect.past_simple"): "arguable_arm_c_omission",
    ("C021710", "prepositions.verb_governed"): "arguable_arm_c_omission",
    ("C013255", "clause_structure.infinitive_gerund_complements"): "arguable_arm_c_omission",
    ("C012689", "verb_forms.copula_auxiliary_selection"): "arguable_arm_c_omission",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _w(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def c_only_review(stage: Path, sample: dict[str, Any]) -> dict[str, int]:
    def load(f: str) -> dict[str, set[str]]:
        rows = (
            json.loads(ln)
            for ln in (stage / "outputs" / f).read_text(encoding="utf-8").splitlines()
        )
        return {r["item_id"]: {t["subject_id"] for t in r["all_tags"]} for r in rows}

    a1, a2, c1, c2 = (
        load(f"stage2_{x}_pass{p}.jsonl") for x, p in (("A", 1), ("A", 2), ("C", 1), ("C", 2))
    )
    c_only = {(i, s) for i in c1 for s in (c1[i] | c2[i]) - (a1[i] | a2[i])}
    a_only = {(i, s) for i in a1 for s in (a1[i] | a2[i]) - (c1[i] | c2[i])}
    flagged = DEFINITION_DEPENDENT | BOUNDARY | WEAK
    if set(A_ONLY_REVIEW) != a_only:
        raise ValueError("A-only review does not match the computed A-only assignments")
    a_cats = {c: sum(v == c for v in A_ONLY_REVIEW.values()) for c in set(A_ONLY_REVIEW.values())}
    if not flagged <= c_only:
        raise ValueError(f"reviewed pairs not in the C-only set: {sorted(flagged - c_only)}")
    return {
        "c_only": len(c_only),
        "a_only": len(a_only),
        "supported": len(c_only) - len(flagged),
        "definition_dependent": len(DEFINITION_DEPENDENT),
        "boundary": len(BOUNDARY),
        "weak": len(WEAK),
        **{f"a_only_{k}": v for k, v in a_cats.items()},
    }


def usage_batches() -> list[dict[str, Any]]:
    db = sqlite3.connect(f"file:{runs.QUEUE.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    out = [
        {**dict(r), "usage": json.loads(r["usage_json"])}
        for r in db.execute("SELECT * FROM batches ORDER BY pass_id,shard,attempt")
    ]
    db.close()
    return out


def report_md(
    m: dict[str, Any],
    dens: dict[str, int],
    plan: dict[str, Any],
    jev: dict[str, Any],
    tax: dict[str, Any],
    op: dict[str, Any],
    batches: list[dict[str, Any]],
    cases: list[dict[str, Any]],
) -> str:
    a, c = m["stage2"]["A"]["overall"], m["stage2"]["C"]["overall"]
    p = m["stage2"]["paired"]["C_vs_A"]
    st = tx.status_counts(tax)
    flagged = [
        s["subject_id"]
        for d in tax["domains"]
        for s in d["subdomains"]
        if s["representability_status"] == "requires_definition_decision"
    ]
    tok = sum(b["usage"].get("subagent_tokens", 0) for b in batches)
    o1 = {x: m["stage1"][x]["overall"] for x in "ABC"}
    return f"""# C0.6.3 — Rotulação linguística por presença: relatório (gerado)

> Resumo da execução; as análises completas estão em `analysis/`. Todos os números vêm de `analysis/metrics.json`.

## A. Execução
Plano `{plan["plan_fingerprint"][:12]}…`, 12 runs Haiku + 2 retentativas, 400 classificações-item (80 Estágio 1 + 320 Estágio 2), {tok:,} subagent_tokens, 0 chamadas Jev, 0 US$. Modelo auto-relatado `claude-haiku-5-5` (não verificado).

## B. Taxonomia
`{tax["taxonomy_version"]}`: 38 IDs e 11 domínios idênticos aos da taxonomia original; status de representabilidade: {st}. Definições que exigem decisão: {", ".join(flagged)}.

## C. Estágio 1 (20 âncoras, exploratório)
Exato A/B/C: {pct_(o1["A"])} / {pct_(o1["B"])} / {pct_(o1["C"])}; Jaccard {nv.f3(o1["A"]["jaccard_mean"])} / {nv.f3(o1["B"]["jaccard_mean"])} / {nv.f3(o1["C"]["jaccard_mean"])}; tags/item {nv.f3(o1["A"]["mean_tags_per_item"])} / {nv.f3(o1["B"]["mean_tags_per_item"])} / {nv.f3(o1["C"]["mean_tags_per_item"])}.

## D. Estágio 2 (80 itens novos; A vs C)
Exato {nv.pct(a["exact_tagset_agreement"])} → {nv.pct(c["exact_tagset_agreement"])} (Δ {100 * p["exact_diff_y_minus_x"]:+.1f} pp, IC {nv.ci(p["exact_diff_ci95"], 100, 1)}, McNemar p={p["mcnemar_exact_p"]:.4f}); Jaccard {nv.f3(a["jaccard_mean"])} → {nv.f3(c["jaccard_mean"])}; tags/item {nv.f3(a["mean_tags_per_item"])} → {nv.f3(c["mean_tags_per_item"])}; `none`/`out_of_taxonomy` p1/p2: A {a["zero_tag_pass1"]}/{a["zero_tag_pass2"]}, C {c["zero_tag_pass1"]}/{c["zero_tag_pass2"]}.

## E. Hipótese principal
Ver `analysis/scientific_verdict.md`: reprodutibilidade claramente maior (demonstrada, exploratória, sem ouro humano), densidade ×{c["mean_tags_per_item"] / a["mean_tags_per_item"]:.2f}; defensabilidade não medida por humano.

## F. Diagnóstico linguístico
{len(cases)} casos com saídas brutas em `review/ai_diagnostic_cases.jsonl` e `analysis/linguistic_diagnostics.md`.

## H. Operacional
{op["slice_events"]} eventos / {op["slice_projection_rows"]} linhas de índice em {op["slice_students"]} alunos; todos os invariantes OK = {all(op["checks"].values())}.

## I. Custos
Haiku: assinatura, sem custo de API; Jev: 0 chamadas. Plano Noul-flat (não executado): {jev["n_items"]} itens, US$ {jev["expected_usd"]:.4f} esperado / {jev["pessimistic_usd"]:.4f} pessimista, teto proposto US$ {jev["hard_budget_proposal_usd"]:.2f}.

## J. Recomendação
Revisar as 6 definições `requires_definition_decision` e rodar um pequeno teste adicional, em paralelo à anotação humana cega (`review/blind_human_review.csv`) antes de qualquer decisão de escala. Não aprovar classificação do corpus completo.
"""


def pct_(o: dict[str, Any]) -> str:
    return nv.pct(o["exact_tagset_agreement"])


def readme_first() -> str:
    return """# README_FIRST — bundle C0.6.3 (presença linguística)

1. `report.md` e `analysis/scientific_verdict.md` — o que foi feito e o que se conclui (exploratório, sem ouro humano).
2. `analysis/paired_comparison.md` — tabelas A/B/C (20 âncoras) e A vs C (80 itens novos).
3. `protocols/` — instruções do worker antigo e novo, taxonomias antiga e nova, delta dos 38 subjects, fingerprints.
4. `samples/` — manifestos das 20 âncoras e dos 80 itens novos + método de amostragem.
5. `outputs/` — saídas brutas normalizadas por braço/passe e os arquivos originais de cada run (`raw_worker_files/`).
6. `comparisons/` — CSVs recalculáveis. `code/reproduce_offline.py` recalcula tudo sem rede.
7. `review/` — `blind_human_review.csv` (campos humanos em branco, sem predições), casos de diagnóstico (IA, não ouro).
8. `jev/` — plano Noul-flat (apenas proposta; nenhuma chamada). `audit/` — testes, reprodutibilidade, custos.

Reprodução: `python code/reproduce_offline.py` (somente biblioteca padrão; sockets bloqueados).
Nenhum segredo de provedor nem identificador bruto de aluno está neste ZIP.
"""


def build() -> dict[str, Any]:
    test_report = runs.OUT / "test_report.md"
    if not test_report.exists():
        raise FileNotFoundError("run the QA step first (test_report.md missing)")
    if STAGE.exists():
        shutil.rmtree(STAGE)
    for sub in (
        "protocols",
        "samples",
        "outputs/raw_worker_files",
        "comparisons",
        "analysis",
        "review",
        "jev",
        "audit",
        "code",
    ):
        (STAGE / sub).mkdir(parents=True, exist_ok=True)
    plan = runs.load_plan()
    sample = json.loads((runs.OUT / "sample.json").read_text(encoding="utf-8"))
    tax = tx.load()

    # protocols -------------------------------------------------------------------------------
    shutil.copy(pr.INSTRUCTIONS_OLD, STAGE / "protocols/old_worker_v2.md")
    shutil.copy(pr.INSTRUCTIONS_PRESENCE, STAGE / "protocols/presence_worker_v1.md")
    shutil.copy(tx.OLD_PATH, STAGE / "protocols/taxonomy_old.json")
    shutil.copy(tx.PRESENCE_PATH, STAGE / "protocols/taxonomy_presence.json")
    shutil.copy(tx.DELTA_PATH, STAGE / "protocols/taxonomy_delta_38.csv")
    _w(STAGE / "protocols/taxonomy_view_old_for_workers.md", tx.render_old())
    _w(STAGE / "protocols/taxonomy_view_presence_for_workers.md", tx.render_presence(tax))
    fingerprints = {
        "plan_fingerprint": plan["plan_fingerprint"],
        "taxonomy_old": {"version": tx.OLD_VERSION, "sha256": sha256_file(tx.OLD_PATH)},
        "taxonomy_presence": {
            "version": tx.PRESENCE_VERSION,
            "sha256": sha256_file(tx.PRESENCE_PATH),
        },
        "worker_instructions_old_v2": {
            "protocol": pr.OLD_PROTOCOL_VERSION,
            "sha256": sha256_file(pr.INSTRUCTIONS_OLD),
        },
        "worker_instructions_presence_v1": {
            "protocol": pr.PROTOCOL_VERSION,
            "sha256": sha256_file(pr.INSTRUCTIONS_PRESENCE),
        },
        "worker_view_old": sha256_file(STAGE / "protocols/taxonomy_view_old_for_workers.md"),
        "worker_view_presence": sha256_file(
            STAGE / "protocols/taxonomy_view_presence_for_workers.md"
        ),
        "taxonomy_status_counts": tx.status_counts(tax),
        "frozen_before_inference": True,
    }
    _w(STAGE / "protocols/protocol_fingerprints.json", json.dumps(fingerprints, indent=1) + "\n")

    # samples ---------------------------------------------------------------------------------
    for n in ("historical_20_manifest.csv", "new_80_manifest.csv"):
        shutil.copy(runs.OUT / n, STAGE / "samples" / n)
    _w(STAGE / "samples/sampling_method.md", nd.sampling_method(plan, sample))

    # outputs ---------------------------------------------------------------------------------
    export_info = export.export_all(STAGE / "outputs")
    for r in [*plan["runs"], *runs._retries()]:
        rd = runs.OUT / "runs" / r["run_id"]
        shutil.copy(
            rd / "input.jsonl", STAGE / "outputs/raw_worker_files" / f"{r['run_id']}.input.jsonl"
        )
        shutil.copy(
            rd / "output.jsonl", STAGE / "outputs/raw_worker_files" / f"{r['run_id']}.output.jsonl"
        )

    # comparisons + analysis ------------------------------------------------------------------
    m = compute.compute_all(STAGE, STAGE)
    subj_rows = list(
        csv.DictReader((STAGE / "comparisons/per_subject_stability.csv").open(encoding="utf-8"))
    )
    dens = c_only_review(STAGE, sample)
    cases = diagnostics.build_cases(STAGE / "outputs", sample, tax)
    _w(
        STAGE / "review/ai_diagnostic_cases.jsonl",
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases),
    )
    n_blind = diagnostics.blind_review(sample, STAGE / "review")
    _w(STAGE / "analysis/paired_comparison.md", nv.paired_comparison(m, subj_rows))
    _w(STAGE / "analysis/scientific_verdict.md", nd.scientific_verdict(m, dens))
    _w(STAGE / "analysis/linguistic_diagnostics.md", nd.linguistic_diagnostics(m, cases, dens))
    op = operational.build(
        sample,
        STAGE / "outputs",
        runs.IDENTITY,
        ROOT / "data/processed/slam/events",
        STAGE / "analysis",
        ROOT / "data/manifests/split-v1.csv",
    )
    _w(STAGE / "analysis/operational_compatibility.md", nd.operational(op))

    # jev (proposal only) ---------------------------------------------------------------------
    jplan = jevplan.build_plan(sample, tax)
    _w(STAGE / "jev/proposed_budget.json", json.dumps(jplan, indent=1, ensure_ascii=False) + "\n")
    _w(STAGE / "jev/noul_flat_feasibility.md", nd.jev_feasibility(jplan))

    # audit -----------------------------------------------------------------------------------
    batches = usage_batches()
    _w(STAGE / "audit/cost_and_quota_report.md", nd.cost_report(batches))
    shutil.copy(test_report, STAGE / "audit/test_report.md")
    shutil.copy(runs.OUT / "repairs.md", STAGE / "audit/repair_log.md")
    shutil.copy(runs.OUT / "plan-addendum-hashes.json", STAGE / "audit/plan_addendum_hashes.json")
    shutil.copy(runs.OUT / "run-plan.json", STAGE / "audit/run_plan.json")

    # code ------------------------------------------------------------------------------------
    pkg = Path(__file__).resolve().parent
    for src, dst in (
        ("reproduce_offline.py", "reproduce_offline.py"),
        ("compute.py", "compute.py"),
        ("metrics_core.py", "metrics_core.py"),
    ):
        shutil.copy(pkg / src, STAGE / "code" / dst)

    # narrative + manifests ---------------------------------------------------------------------
    _w(STAGE / "README_FIRST.md", readme_first())
    _w(STAGE / "report.md", report_md(m, dens, plan, jplan, tax, op, batches, cases))
    exp = {
        "experiment": plan["experiment"],
        "plan_fingerprint": plan["plan_fingerprint"],
        "model_configuration": plan["model_configuration"],
        "model_identity": "worker self-reported claude-haiku-5-5; not verifiable from the harness",
        "runs": [
            {k: r[k] for k in r if k != "item_ids"} | {"item_ids_in_order": sorted(r["item_ids"])}
            for r in [*plan["runs"], *runs._retries()]
        ],
        "usage_batches": [
            {
                k: b[k]
                for k in (
                    "pass_id",
                    "shard",
                    "attempt",
                    "n_items",
                    "n_valid",
                    "n_invalid",
                    "worker_model",
                    "usage",
                )
            }
            for b in batches
        ],
        "export": export_info,
        "blind_review_items": n_blind,
        "c_only_review": dens,
        "new_paid_calls": {"jev": 0, "anthropic_api": 0},
    }
    _w(STAGE / "experiment_manifest.json", json.dumps(exp, indent=1, ensure_ascii=False) + "\n")
    _write_manifest(STAGE)
    rep = _run_repro(STAGE)
    _w(
        STAGE / "audit/reproducibility_report.md",
        "# Reprodutibilidade offline (pré-ZIP)\n\n```\n" + rep["stdout"] + "```\n",
    )
    _write_manifest(STAGE)
    return {
        "stage": str(STAGE),
        "repro_ok": rep["ok"],
        "dens": dens,
        "files": len(list(STAGE.rglob("*"))),
    }


def _write_manifest(stage: Path) -> None:
    files = sorted(
        p
        for p in stage.rglob("*")
        if p.is_file() and p.name != "manifest.json" and "__pycache__" not in p.parts
    )
    entries = [
        {
            "path": p.relative_to(stage).as_posix(),
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
        }
        for p in files
    ]
    _w(
        stage / "manifest.json",
        json.dumps({"bundle": "m1_1_c063_PRESENCE_REVIEW_BUNDLE", "files": entries}, indent=1)
        + "\n",
    )


def _run_repro(root: Path) -> dict[str, Any]:
    res = subprocess.run(
        [sys.executable, "-I", str(root / "code/reproduce_offline.py"), str(root)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return {"ok": res.returncode == 0, "stdout": res.stdout + res.stderr}


def make_zip() -> dict[str, Any]:
    files = sorted(p for p in STAGE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = ZIP_PATH.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            info = zipfile.ZipInfo(p.relative_to(STAGE).as_posix(), date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    tmp.replace(ZIP_PATH)
    # reopen and verify every member independently
    check_dir = runs.OUT / "zip_check"
    if check_dir.exists():
        shutil.rmtree(check_dir)
    with zipfile.ZipFile(ZIP_PATH) as z:
        bad = z.testzip()
        z.extractall(check_dir)
        names = z.namelist()
    manifest = json.loads((check_dir / "manifest.json").read_text(encoding="utf-8"))
    mismatches = [
        f["path"] for f in manifest["files"] if sha256_file(check_dir / f["path"]) != f["sha256"]
    ]
    missing = [f["path"] for f in manifest["files"] if f["path"] not in names]
    required = [
        "README_FIRST.md",
        "manifest.json",
        "experiment_manifest.json",
        "report.md",
        "code/reproduce_offline.py",
        "outputs/stage1_A_cached.jsonl",
        "outputs/stage2_C_pass2.jsonl",
        "analysis/metrics.json",
        "review/blind_human_review.csv",
        "jev/proposed_budget.json",
        "audit/test_report.md",
    ]
    missing_required = [r for r in required if r not in names]
    rep = _run_repro(check_dir)
    audit = {
        "zip": str(ZIP_PATH.relative_to(ROOT)),
        "bytes": ZIP_PATH.stat().st_size,
        "sha256": sha256_file(ZIP_PATH),
        "members": len(names),
        "testzip": bad,
        "checksum_mismatches": mismatches,
        "missing_from_zip": missing,
        "missing_required": missing_required,
        "duplicate_member_names": len(names) - len(set(names)),
        "offline_reproduction_ok": rep["ok"],
        "offline_reproduction_output": rep["stdout"],
    }
    AUDIT_JSON.write_text(json.dumps(audit, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return audit


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
    print(
        json.dumps(
            {k: v for k, v in make_zip().items() if k != "offline_reproduction_output"}, indent=1
        )
    )
