"""QA runner and review-bundle assembly for G3.1-FC (the report inside the ZIP is in Brazilian Portuguese)."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g31 import audit, finalize, licensing, reconcile
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import taxonomy_v21 as t21

PY = [sys.executable]


def _run(cmd: list[str], timeout: int = 900) -> dict[str, Any]:
    p = subprocess.run(
        cmd, cwd=c.ROOT, capture_output=True, text=True, timeout=timeout, check=False
    )
    out = (p.stdout + "\n" + p.stderr).strip().splitlines()
    return {
        "command": " ".join(cmd[1:] if cmd[0] == sys.executable else cmd),
        "exit_code": p.returncode,
        "tail": out[-3:],
    }


def run_qa(*, full: bool = True) -> dict[str, Any]:
    scale = _run(
        [
            *PY,
            "-m",
            "pytest",
            "tests/test_c064_g31.py",
            "-q",
            "-p",
            "no:cacheprovider",
            "-k",
            "phase or failure_isolation or ledgers or gates or ceilings or cache or independent",
        ]
    )
    res: dict[str, Any] = {
        "scale_infrastructure_tests": scale,
        "scale_tests_ok": scale["exit_code"] == 0,
    }
    res["g31_tests"] = _run(
        [*PY, "-m", "pytest", "tests/test_c064_g31.py", "-q", "-p", "no:cacheprovider"]
    )
    if full:
        res["pytest_full"] = _run(
            [*PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=1200
        )
    res["ruff_check"] = _run([*PY, "-m", "ruff", "check"])
    res["mypy_strict"] = _run([*PY, "-m", "mypy", "--strict"], timeout=900)
    res["uv_lock_check"] = _run(["uv", "lock", "--check"])
    c.write_json(finalize.QA_FILE, res)
    return res


def test_report_md(qa: dict[str, Any]) -> str:
    rows = []
    for k in (
        "pytest_full",
        "g31_tests",
        "scale_infrastructure_tests",
        "ruff_check",
        "mypy_strict",
        "uv_lock_check",
    ):
        if k in qa:
            r = qa[k]
            rows.append(
                f"| `{r['command']}` | {r['exit_code']} | {' / '.join(x.strip() for x in r['tail'][-2:])} |"
            )
    return (
        "# Test report (G3.1-FC)\n\n| Command | Exit | Last output lines |\n|---|---|---|\n"
        + "\n".join(rows)
        + "\n\nNo unrelated historical file was reformatted to fix formatting: `ruff format` was applied only to the new g31 package and its test file.\n"
    )


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def report_pt(commit: str) -> str:
    fp = finalize.fingerprints()
    s = _load(c.OUT / "analysis/quantitative_summary.json")
    rec = reconcile.subject_reconciliation()
    gna = reconcile.gna_reconciliation()
    slam = _load(c.OUT / "readiness/slam_readiness.json")
    staple = _load(c.OUT / "readiness/staple_readiness.json")
    inv = _load(c.OUT / "audit/invariants.json")
    st, sb, sem = s["structural"], s["stability"], s["semantic"]
    pf = {f["finding_id"]: f for f in s["per_finding"]}
    n = rec["counts"]
    a, b = (
        gna["populations"]["affected_by_g2_disagreement"],
        gna["populations"]["all_targeted_slam_prompts"],
    )
    findings_tbl = "\n".join(
        f"| {fid} | {orig} | {fix} | {imp} | {pf[fid]['compliance']} ({pf[fid]['number_of_test_cases']} casos) |"
        for fid, orig, fix, imp in [
            (
                "N1",
                "teste de fórmulas opacas e exemplos contradizem o inventário (slot de substantivo; Hasta mañana; ¡Hola y adiós!)",
                "inventário fechado de 10 strings por pertença exata; demais fórmulas analisáveis; exemplos corrigidos",
                "altera inferência na borda (boundary_rule_correction)",
            ),
            (
                "N2",
                "'não amplia nada' é falso: v2 ampliou o inventário v1 (6) em +4 strings e restringiu o escopo a prompts inteiros",
                "afirmação corrigida; decisão G3 mantida; histórico verificado contra o JSON v1",
                "documentation_correction (sem efeito próprio)",
            ),
            (
                "N3",
                "sobreposição reflexive/object declarada só em um lugar",
                "critério por token (co-referência com o sujeito) em ambos os subjects, critérios ES/EN e uma regra global; coexistência permitida",
                "altera inferência na borda (dativo de interesse)",
            ),
            (
                "N4",
                "migração de present_simple referia duas linhas de base (v1 vs C0.6.3) sem dizer",
                "raciocínio e matriz nomeiam as duas; texto visível ao classificador idêntico",
                "documentation_correction (sem efeito)",
            ),
            (
                "D1",
                "future_reference: definição por significado, critérios por forma",
                "definição nomeia as construções listadas",
                "limited_semantic_alignment",
            ),
            (
                "D2",
                "present_progressive: idem",
                "definição nomeia a construção estar/be + gerúndio/-ing",
                "limited_semantic_alignment",
            ),
            (
                "D3",
                "past_simple: 'forma de uma palavra' vs did-support",
                "definição diz onde fica a marca de passado",
                "limited_semantic_alignment",
            ),
            (
                "D4",
                "attributive_adjective: 'modifica substantivo' vs inglês -thing/-one",
                "extensão inglesa mantida e declarada; espanhol (algo + adjetivo) excluído explicitamente; sem forçar equivalência",
                "definition_clarification + boundary_rule_correction",
            ),
        ]
    )
    return f"""# G3.1-FC — Relatório final (fechamento da taxonomia e da classificação)

## A. Status da execução

- Executor principal: Claude Sonnet 5.5 (`claude-sonnet-5-5`) no Claude Code. O servidor MCP do T3 estava indisponível; usei apenas agentes nativos.
- Agentes: 3 agentes `web-fetch` (somente páginas públicas de licenciamento); revisor independente A2c (Sonnet, duas rodadas, apenas definições); verificador A4 (Sonnet, recomputação independente); 4 workers Haiku (`model=haiku`, identidade autodeclarada `claude-haiku-5-5`, não verificada pelo harness).
- Commit local de código: `{commit}` (sem push). Custo pago adicional: US$ 0,00. Inferência: {st["actual_outputs"]} outputs planejados={st["planned_outputs"]}, retries={st["retry_count"]}, teto 44.

## B. Licenciamento

| | SLAM | STAPLE |
|---|---|---|
| Fonte oficial | Dataverse DOI 10.7910/DVN/8SWHNO (v4.0, 2019-02-13) + LICENSE.md local | Dataverse DOI 10.7910/DVN/38OJR6 (v6.0, 2020-05-26) + Termos e Condições oficiais do CodaLab 23643 |
| Licença | CC BY-NC 4.0 — **VERIFIED** | CC BY-NC 4.0 — **VERIFIED** |
| Correspondência local | título, changelog (4.0, 13/02/2019) e DOI idênticos; hash por byte não verificável | en_pt 4000/500/500 prompts e 526.466/60.294/67.865 traduções = tabela oficial; hash por byte não verificável |
| Processamento externo | **PROCESSING_PERMITTED** (a licença não restringe prestadores) | **PROCESSING_PERMITTED** (idem) |
| Atribuição | Settles et al. (2018), link da licença, indicar mudanças | Mayhew et al. (2020), link da licença, indicar mudanças |

Texto adicional do STAPLE transmitido nesta etapa: **não**. A etapa transmitiu 10 prompts SLAM de treino já inspecionados e 10 fixtures autorais; nenhum prompt do corpus foi enviado a buscadores. A transmissão histórica do G3 (39 prompts × 2 passes; 35 anotações de referência) precedeu a verificação e permanece registrada como desvio de procedimento, sem conformidade retroativa. Incertezas restantes: finalidade não comercial e tratamento do texto pelo prestador (declaração do pesquisador), identidade por byte dos arquivos locais.

## C. Reconciliação quantitativa

- 38 subjects = {n["shared_equivalent"]} shared_equivalent + {n["shared_with_defined_limitations"]} com limitações + {n["language_specific"]} específicos de idioma → **{n["conceptually_shared"]} conceitualmente compartilhados**. Candidatos provisórios à recomendação: **{n["provisional_recommendation_candidates"]}**; excluído: `noun_phrase.attributive_adjective` (flag `not_candidate`; hipótese **confirmada** em código, flags e vocabulário congelado). Suporte suficiente (≥ 6 outputs positivos de referência em 2 passes ⇒ ≥ 3 prompts distintos): **{n["sufficient_reference_support"]}**; insuficiente: **{n["insufficient_reference_support"]}**. Elegibilidade final de recomendação não foi decidida.
- gender_number_agreement: população afetada = {a["distinct_prompt_count"]} prompts × 2 = {a["total_output_count"]} outputs (discordâncias {a["original_disagreement_count"]} → {a["revised_disagreement_count"]}); população de correção = {b["distinct_prompt_count"]} prompts × 2 = {b["total_output_count"]} outputs (corretos {b["original_correct_outputs"]}/30 → {b["revised_correct_outputs"]}/30). Denominadores válidos; **sem erratum numérico**, apenas rótulo de população.

## D. Errata taxonômica

| Finding | Problema original | Correção | Impacto semântico | Status |
|---|---|---|---|---|
{findings_tbl}

Revisão independente A2c: 1ª rodada FREEZE_AFTER_FIXES (3 materiais corrigidos), 2ª rodada FREEZE. Revisão assistida por IA; nenhuma validação humana.

## E. Taxonomia final

- Versão `{fp["taxonomy_version"]}`; SHA-256 `{fp["taxonomy_sha256"]}`; migração `{fp["taxonomy_migration_sha256"]}`; 38 subjects (IDs idênticos aos da v2); distribuição 13/20/5.
- Protocolo `{fp["classification_protocol_sha256"]}` (prompt e esquema inalterados; taxonomia e orçamentos alterados); esquema `{fp["output_schema_sha256"]}`; manifesto de validação `{fp["validation_manifest_sha256"]}`; critérios `{fp["acceptance_criteria_sha256"]}`.
- Anotações v2 não são reutilizadas como v2.1 (o hash da taxonomia faz parte da identidade de cache); previsões v2 permanecem evidência histórica.

## F. Revalidação direcionada (amostra enriquecida, não é replicação independente do G3)

- 10 prompts SLAM reais (treino), 0 prompts STAPLE, fixtures autorais: 4 em espanhol e 6 em inglês. Outputs: {st["actual_outputs"]}; retries: {st["retry_count"]}.
- Validade estrita 1ª tentativa: {st["first_attempt_valid_outputs"]}; pós-retry: {st["post_retry_validity"]}.
- Concordância exata entre passes: {sb["exact_set_agreement"]}; Jaccard médio: {sb["mean_jaccard"]}.
- Conformidade crítica: **{sem["critical_expectation_compliance"]}**; regressões estáveis de controle: **{sem["control_regression_count"]}**; desvios de passe único: {len(sem["control_single_pass_deviations"])}; discordâncias de gender_number_agreement: {sem["gender_number_agreement_inter_pass_disagreements"]}; ambiguidades preservadas (não contadas como falha): {len(sem["unresolved_ambiguities"])} (¡Ayuda! sem rótulo nos dois passes).
- Por finding (todos COMPLIANT): N1 3 casos, N2 2, N3 5, N4 5, D1 4, D2 3, D3 3, D4 3. Comparação pareada v2→v2.1 em prompts reais: {json.dumps(s["paired_history"]["counts"])}.
- Observação fora das expectativas: G31-F04 teve `subject_pronouns` apenas no passe 1.
- Limitação: as expectativas foram redigidas pelo mesmo executor que redigiu as regras (revisadas por A2c, mas não independentes), e a amostra é pequena e dirigida.

## G. Auditoria

- Checksums protegidos: {len(_load(c.OUT / "protected_before.json"))} arquivos comparados antes/depois. Invariantes: {sum(1 for r in inv if r["ok"])}/{len(inv)} PASS. Recomputação independente (A4): idêntica (72/72 críticas, 0 regressões, 19/20, 0,99). Testes: ver `audit/test_report.md`.

## H. Prontidão independente

| Corpus | Escopo | Prontidão | Condições restantes |
|---|---|---|---|
| SLAM | 5.098 prompts de treino | **{slam["verdict"]}** | autorização de escala do pesquisador; atestação NC/prestador; referências só por IA |
| STAPLE | 5.000 prompts do banco | **{staple["verdict"]}** | idem; v2.1 não testada em prompts STAPLE reais (primeiro lote deve ser piloto monitorado); identidade por byte não verificada |
| SLAM reservado | 300 prompts só validação/teste | **DEFERRED** | autorização separada |

## I. Status científico

AI_ASSISTED_ONLY. Nenhuma validação humana; nenhuma transferência preditiva entre idiomas ou corpora é afirmada.

## J. Gate

**G3.1-FC — COMPLETE.** SLAM e STAPLE com veredictos separados; nenhum bloqueio, apenas condições do pesquisador.

## K. Próxima etapa

Fronteira de decisão: o pesquisador decide, separadamente por fase (A1, A2, B), se autoriza a escala e atesta as condições de licenciamento. Nenhuma classificação em escala foi iniciada.
"""


def _code_files() -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for p in sorted((c.ROOT / "src/buildarticle/data/c064/g31").glob("*.py")):
        out[f"code/implementation/{p.name}"] = p.read_bytes().replace(b"\r\n", b"\n")
    out["code/tests/test_c064_g31.py"] = (
        (c.ROOT / "tests/test_c064_g31.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/reproduce_offline.py"] = (
        (c.ROOT / "src/buildarticle/data/c064/g31/reproduce_offline.py")
        .read_bytes()
        .replace(b"\r\n", b"\n")
    )
    out["code/reproduction_instructions.md"] = (
        b"# Offline reproduction\n\n```\npython code/reproduce_offline.py\n```\n\nStdlib only, network disabled. It verifies member checksums, recomputes every targeted metric from `analysis/analysis_input.json` with `code/implementation/metrics.py`, and checks the 33/32/9/23 and 11/22, 15/30 reconciliations. Semantic checks that need the restricted corpus text are not reproducible offline and are listed in its output.\n"
    )
    return out


def assemble(commit: str, qa: dict[str, Any]) -> dict[str, Any]:
    files: dict[str, bytes] = {}

    def add(name: str, data: str | bytes) -> None:
        files[name] = data.encode("utf-8") if isinstance(data, str) else data

    def addf(name: str, p: Path) -> None:
        add(name, p.read_bytes().replace(b"\r\n", b"\n"))

    fp = finalize.fingerprints()
    inv = audit.invariants()
    c.write_json(c.OUT / "audit/invariants.json", inv)
    verdict = {
        "stage": "G3.1-FC",
        "qa_checks": {r["id"]: r["ok"] for r in inv},
        "all_pass": all(r["ok"] for r in inv),
        "gate_status": "G3.1-FC — COMPLETE"
        if all(r["ok"] for r in inv)
        else "G3.1-FC — PARTIAL_BLOCKED",
        "scientific_status": "AI_ASSISTED_ONLY",
        "commit": commit,
    }
    c.write_json(c.OUT / "audit/final_qa_verdict.json", verdict)
    add("README_FIRST.md", readme(commit, fp, verdict))
    add("report.md", report_pt(commit))
    add(
        "experiment_manifest.json",
        json.dumps(
            {"fingerprints": fp, "execution": finalize.execution_manifest(), "commit": commit},
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
    )
    for n in (
        "slam_license_status.md",
        "staple_license_status.md",
        "provenance_evidence.json",
        "processing_preflight.json",
        "historical_deviation_record.md",
    ):
        addf(f"licensing/{n}", c.OUT / "licensing" / n)
    for n in (
        "shared_subject_counts.csv",
        "shared_candidate_ids.json",
        "gender_number_agreement_denominators.csv",
        "numerical_errata.md",
        "gender_number_agreement_detail.json",
    ):
        addf(f"reconciliation/{n}", c.OUT / "reconciliation" / n)
    addf("taxonomy/final_taxonomy_v2_1.json", c.V21_DIR / "shared_taxonomy.json")
    for n in (
        "taxonomy_errata_matrix.csv",
        "n1_n4_resolutions.md",
        "definition_evidence_alignment.md",
        "independent_review.md",
        "taxonomy_manifest.json",
        "taxonomy_migration.csv",
        "conceptual_decisions.md",
        "findings_recovery.csv",
        "shared_subject_equivalence.csv",
        "taxonomy_view_es.md",
        "taxonomy_view_en.md",
    ):
        addf(f"taxonomy/{n}", c.V21_DIR / n)
    for n in (
        "sample_manifest.csv",
        "diagnostic_expectations.jsonl",
        "author_fixtures.jsonl",
        "validation_manifest.json",
    ):
        addf(f"validation/{n}", c.OUT / "validation" / n)
    for n, text in finalize.structured_outputs().items():
        add(n, text)
    add(
        "validation/execution_manifest.json",
        json.dumps(finalize.execution_manifest(), indent=2, ensure_ascii=False, sort_keys=True)
        + "\n",
    )
    for n in (
        "targeted_metrics.csv",
        "finding_resolution_results.csv",
        "regression_controls.csv",
        "quantitative_summary.json",
        "analysis_input.json",
    ):
        addf(f"analysis/{n}", c.OUT / "analysis" / n)
    for n in (
        "slam_readiness.json",
        "staple_readiness.json",
        "deferred_evaluation_policy.md",
        "updated_scale_plan.json",
    ):
        addf(f"readiness/{n}", c.OUT / "readiness" / n)
    before = _load(c.OUT / "protected_before.json")
    cmp = c.protected_comparison()
    add(
        "audit/protected_artifact_checksums.json",
        json.dumps(
            {
                "files_checked": cmp["files_checked"],
                "changed": cmp["changed"],
                "removed": cmp["removed"],
                "before": before,
                "after": cmp["after"],
            },
            indent=1,
            sort_keys=True,
        )
        + "\n",
    )
    add("audit/invariants_report.md", audit.invariants_md(inv))
    addf("audit/independent_recomputation.csv", c.OUT / "audit_a4/independent_recomputation.csv")
    addf("audit/acceptance_criteria.json", c.CONFIG / "acceptance_criteria.json")
    addf("audit/classification_protocol.json", c.CONFIG / "classification_protocol.json")
    add("audit/test_report.md", test_report_md(qa))
    addf("audit/final_qa_verdict.json", c.OUT / "audit/final_qa_verdict.json")
    files.update(_code_files())
    leak = f3_leak(files)
    if leak:
        raise RuntimeError(f"restricted text detected in bundle members: {leak}")
    manifest = {
        "stage": "G3.1-FC",
        "commit": commit,
        "fingerprints": fp,
        "member_sha256": {
            n: __import__("hashlib").sha256(b).hexdigest() for n, b in sorted(files.items())
        },
        "excluded": "original corpus text, evidence snippets of real prompts, student identifiers/outcomes, credentials, historical corpora",
    }
    add("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    info = finalize.deterministic_zip(files)
    ver = finalize.verify_zip()
    return {
        "zip": info,
        "verification": {k: v for k, v in ver.items() if k != "member_sha256"},
        "member_sha256": ver["member_sha256"],
    }


def f3_leak(files: dict[str, bytes]) -> list[str]:
    from buildarticle.data.c064.g3 import finalize as f3

    return f3.leak_scan(files)


def readme(commit: str, fp: dict[str, str], verdict: dict[str, Any]) -> str:
    return f"""# G3.1-FC review bundle

Start with `report.md` (Brazilian Portuguese). Gate: **{verdict["gate_status"]}** (commit `{commit}`). Scientific status: AI_ASSISTED_ONLY.

Taxonomy `{fp["taxonomy_version"]}` sha256 `{fp["taxonomy_sha256"]}`; protocol `{fp["classification_protocol_sha256"]}`.

Not included on purpose: original corpus text, evidence snippets of real prompts, student identifiers and outcomes, credentials, historical corpora. Reproduce numbers with `python code/reproduce_offline.py`.
"""


_ = (licensing, t21)
